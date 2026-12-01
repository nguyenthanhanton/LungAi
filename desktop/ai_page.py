"""Run real AI workers in isolated Conda environments without blocking Qt UI."""
import json
import os
from pathlib import Path
import sys

from PySide6.QtCore import QProcess, QProcessEnvironment, Signal, QTimer
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView,
    QPlainTextEdit, QApplication,
)
from desktop import db, dicom_store
from desktop import ai_runtime

class AIPage(QWidget):
    updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.run_id = None
        self.rows = []
        self.stdout = b""
        self.stderr = b""
        self.current_program = None
        self.active_series_id = None
        layout = QVBoxLayout(self)
        title = QLabel("Phân tích AI — checkpoint thật")
        title.setStyleSheet("font-size: 23px; font-weight: bold;")
        layout.addWidget(title)
        warning = QLabel(
            "NGHIÊN CỨU — chưa dùng để chẩn đoán. "
            "Chỉ chạy trên CT đã ẩn danh. Thiếu checkpoint sẽ báo lỗi."
        )
        warning.setWordWrap(True)
        layout.addWidget(warning)

        top = QHBoxLayout()
        self.series = QComboBox()
        self.series.currentIndexChanged.connect(self.refresh_runs)
        top.addWidget(QLabel("CT series:"))
        top.addWidget(self.series, 1)
        reload_button = QPushButton("Làm mới CT")
        reload_button.clicked.connect(self.reload)
        top.addWidget(reload_button)
        layout.addLayout(top)

        main_actions = QHBoxLayout()
        self.run_all_button = QPushButton("▶ PHÂN TÍCH TOÀN BỘ — 1 NÚT")
        self.run_all_button.setStyleSheet("font-size: 16px; font-weight: bold; padding: 12px;")
        self.run_all_button.clicked.connect(lambda: self.start("full_pipeline"))
        main_actions.addWidget(self.run_all_button, 2)
        self.show_pipeline_button = QPushButton("Xem ảnh + kết quả tổng hợp")
        self.show_pipeline_button.clicked.connect(self.show_full_results)
        main_actions.addWidget(self.show_pipeline_button, 1)
        layout.addLayout(main_actions)

        buttons = QHBoxLayout()
        self.run_buttons = [self.run_all_button]
        for label, kind in [
            ("RED-CNN v1", "redcnn_v1"),
            ("RED-CNN v2", "redcnn_v2"),
            ("Sybil — CT gốc", "sybil"),
            ("Sybil — RED v1", "sybil_v1"),
            ("Sybil — RED v2", "sybil_v2"),
            ("MONAI Detector 3D (thử nghiệm)", "detector"),
        ]:
            button = QPushButton(label)
            button.clicked.connect(lambda _=False, kind=kind: self.start(kind))
            buttons.addWidget(button)
            self.run_buttons.append(button)
        self.manual_panel = QWidget()
        self.manual_panel.setLayout(buttons)
        self.manual_panel.hide()
        toggle_manual = QPushButton("Tùy chọn nâng cao — chạy từng mô hình")
        toggle_manual.setCheckable(True)
        toggle_manual.toggled.connect(self.manual_panel.setVisible)
        layout.addWidget(toggle_manual)
        layout.addWidget(self.manual_panel)
        self.detector_status = QLabel(
            "MONAI Detector 3D: worker thử nghiệm từ bundle chính thức. "
            "Overlay thử nghiệm được đánh dấu CHƯA KIỂM ĐỊNH; không dùng lâm sàng."
        )
        self.detector_status.setWordWrap(True)
        layout.addWidget(self.detector_status)

        self.status = QLabel("Chọn CT và mô hình để chạy.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Mô hình", "Biến thể", "Trạng thái", "Kết quả / lỗi"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 2)

        log_bar = QHBoxLayout()
        log_bar.addWidget(QLabel("Nhật ký chạy AI (lưu trên máy):"))
        self.show_log_button = QPushButton("Xem log được chọn")
        self.show_log_button.clicked.connect(self.show_selected_log)
        log_bar.addWidget(self.show_log_button)
        self.copy_log_button = QPushButton("Sao chép log")
        self.copy_log_button.clicked.connect(self.copy_log)
        log_bar.addWidget(self.copy_log_button)
        diagnostics = QPushButton("Kiểm tra môi trường Conda")
        diagnostics.clicked.connect(self.show_diagnostics)
        log_bar.addWidget(diagnostics)
        interrupted = QPushButton("Đánh dấu tác vụ treo")
        interrupted.clicked.connect(self.mark_interrupted)
        log_bar.addWidget(interrupted)
        root_log = QVBoxLayout()
        layout.addLayout(log_bar)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setPlaceholderText("Chọn bản ghi chạy AI để xem log chi tiết...")
        self.log_view.setMaximumBlockCount(1500)
        layout.addWidget(self.log_view, 1)
        self.table.itemSelectionChanged.connect(self.show_selected_log)
        self.reload()

    def reload(self):
        current = self.series.currentData()
        self.series.blockSignals(True)
        self.series.clear()
        for row in db.list_ct_series():
            self.series.addItem(
                f"{row['patient_code']} — {row['description'] or 'CT'} "
                f"({row['slice_count']} lát; #{row['id']})",
                row["id"],
            )
        if current:
            for i in range(self.series.count()):
                if self.series.itemData(i) == current:
                    self.series.setCurrentIndex(i)
                    break
        self.series.blockSignals(False)
        self.refresh_runs()

    def refresh_runs(self, *_):
        self.table.setRowCount(0)
        self.rows = []
        series_id = self.series.currentData()
        if series_id is None:
            return
        rows = db.list_ai_runs(series_id)
        self.rows = rows
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            preview = row["error"]
            if row["status"] == "completed":
                try:
                    result = json.loads(row["result_json"])
                    if result.get("pipeline") and result.get("steps"):
                        preview = "Tổng hợp: RED-CNN v1 + 2 Sybil + MONAI — xem ảnh và kết quả"
                    elif "nodule_count" in result:
                        preview = (
                            f"{result['nodule_count']} vùng nghi ngờ (tọa độ 3D "
                            "CHƯA kiểm định; không dùng lâm sàng)"
                        )
                    elif "risk_1_to_6_years" in result:
                        preview = " | ".join(
                            f"Năm {j+1}: {x*100:.2f}%"
                            for j, x in enumerate(result["risk_1_to_6_years"])
                        )
                    else:
                        preview = f"Đã xuất {result.get('slice_count', '?')} lát: {result.get('output_directory', '')}"
                except (ValueError, TypeError):
                    preview = "Kết quả không đọc được"
            for j, value in enumerate((
                row["model"], row["variant"], row["status"], preview
            )):
                self.table.setItem(i, j, QTableWidgetItem(str(value or "")))
        if rows:
            self.table.selectRow(0)

    def start(self, kind):
        if self.process is not None:
            QMessageBox.information(self, "Đang chạy", "Chỉ chạy một mô hình tại một thời điểm.")
            return
        series_id = self.series.currentData()
        if series_id is None:
            QMessageBox.warning(self, "Chưa có CT", "Nhập DICOM series ở Lịch sử chụp CT trước.")
            return
        record = next((r for r in db.list_ct_series() if r["id"] == series_id), None)
        if record is None:
            return
        try:
            files = dicom_store.stored_files(record)
        except (FileNotFoundError, ValueError) as exc:
            QMessageBox.warning(self, "Thiếu DICOM", str(exc))
            return
        folder = str(files[0].parent)
        run = None
        if kind == "full_pipeline":
            checkpoint = os.environ.get("LUNGAI_REDCNN_V1_CKPT", "") or str(
                Path(__file__).resolve().parent.parent / "external" /
                "RED-CNN" / "save" / "REDCNN_100000iter.ckpt")
            bundle = Path(os.environ.get(
                "LUNGAI_MONAI_BUNDLE",
                str(Path(__file__).resolve().parent.parent / "external" / "monai_lung_nodule")))
            if not Path(checkpoint).is_file() or not (bundle / "models" / "model.pt").is_file() or not (
                bundle / "configs" / "inference.json").is_file():
                QMessageBox.warning(
                    self, "Thiếu checkpoint",
                    "Phân tích toàn bộ cần checkpoint RED-CNN v1 và bundle MONAI đã cài.")
                return
            run = db.create_ai_run(series_id, "Full-Pipeline", "v1", str(checkpoint))
            output = dicom_store.storage_root().parent / "ai_outputs" / f"run_{run}"
            args = ["-m", "desktop.full_pipeline_worker",
                    "--input", folder, "--checkpoint", checkpoint,
                    "--bundle", str(bundle), "--output", str(output),
                    "--sybil-env", os.environ.get("LUNGAI_SYBIL_ENV", "lungai-sybil-clean"),
                    "--detector-env", os.environ.get("LUNGAI_DETECTOR_ENV", "lungai-detector-clean")]
            environment = "lungai-app"
        elif kind.startswith("redcnn"):
            variant = kind[-2:]
            checkpoint = os.environ.get("LUNGAI_REDCNN_" + variant.upper() + "_CKPT", "")
            if not checkpoint and variant == "v1":
                official = (
                    Path(__file__).resolve().parent.parent / "external" /
                    "RED-CNN" / "save" / "REDCNN_100000iter.ckpt"
                )
                if official.is_file():
                    checkpoint = str(official)
            run = db.create_ai_run(series_id, "RED-CNN", variant, checkpoint)
            if not checkpoint or not Path(checkpoint).is_file():
                message = (
                    f"Chưa cấu hình checkpoint {variant}. "
                    f"Đặt biến LUNGAI_REDCNN_{variant.upper()}_CKPT "
                    "trỏ tới file state_dict thực đã huấn luyện."
                )
                db.finish_ai_run(run, "unavailable", error=message)
                ai_runtime.append_log(run, message, stream="ERROR")
                self.refresh_runs()
                return
            output = dicom_store.storage_root().parent / "ai_outputs" / f"run_{run}"
            args = [
                "-m", "desktop.redcnn_worker", "--input", folder,
                "--checkpoint", checkpoint, "--output", str(output),
                "--variant", variant,
            ]
            environment = "lungai-redcnn"
        elif kind.startswith("sybil"):
            branch = "original" if kind == "sybil" else kind.replace("sybil_", "")
            if branch != "original":
                candidates = db.list_ai_runs(series_id)
                completed = next((
                    item for item in candidates
                    if item["model"] == "RED-CNN"
                    and item["variant"] == branch
                    and item["status"] == "completed"
                ), None)
                if completed is None:
                    QMessageBox.warning(
                        self, "Chưa có RED-CNN",
                        f"Cần chạy RED-CNN {branch} thành công trước.",
                    )
                    return
                try:
                    result = json.loads(completed["result_json"])
                    folder = result["derived_dicom_directory"]
                    if len(list(Path(folder).glob("*.dcm"))) != record["slice_count"]:
                        raise ValueError("Thiếu DICOM đã khử nhiễu.")
                except (ValueError, KeyError, TypeError) as exc:
                    QMessageBox.warning(self, "DICOM RED-CNN không hợp lệ", str(exc))
                    return
            run = db.create_ai_run(series_id, "Sybil", branch)
            args = ["-m", "desktop.sybil_worker", "--input", folder, "--input-variant", branch]
            environment = os.environ.get("LUNGAI_SYBIL_ENV", "lungai-sybil")
        elif kind == "detector":
            bundle = Path(
                os.environ.get(
                    "LUNGAI_MONAI_BUNDLE",
                    str(Path(__file__).resolve().parent.parent / "external" / "monai_lung_nodule"),
                )
            )
            run = db.create_ai_run(series_id, "MONAI-Detector", "3D", str(bundle))
            if not (bundle / "models" / "model.pt").is_file() or not (
                bundle / "configs" / "inference.json"
            ).is_file():
                db.finish_ai_run(
                    run, "unavailable",
                    error="Thiếu bundle MONAI chính thức: cần models/model.pt và configs/inference.json.",
                )
                self.refresh_runs()
                return
            answer = QMessageBox.question(
                self, "Detector thử nghiệm",
                "MONAI 3D có thể cần GPU 16 GB+ và thời gian chạy dài. "
                "World coordinates chưa được kiểm định để vẽ lên CT. "
                "Chỉ thử trên CT DICOM đã ẩn danh?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                db.finish_ai_run(run, "unavailable", error="Người dùng hủy suy luận MONAI.")
                self.refresh_runs()
                return
            output = dicom_store.storage_root().parent / "ai_outputs" / f"run_{run}"
            args = [
                "-m", "desktop.detector_worker", "--input", folder,
                "--bundle", str(bundle), "--output", str(output),
            ]
            environment = os.environ.get("LUNGAI_DETECTOR_ENV", "lungai-detector-clean")
        else:
            return
        self.run_id = run
        self.active_series_id = series_id
        ai_runtime.append_log(run, "Run created: model=" + kind + ", series_id=" + str(series_id))
        ai_runtime.append_log(run, "Target Conda environment: " + environment)
        try:
            python_exe = ai_runtime.resolve_python(environment)
        except Exception as exc:
            self._fail_start(str(exc))
            return
        self.current_program = str(python_exe)
        ai_runtime.append_log(run, "Resolved worker Python: " + self.current_program)
        ai_runtime.append_log(run, "Worker module: " + str(args[1]))
        self.stdout = b""
        self.stderr = b""
        self.process = QProcess(self)
        proc_env = QProcessEnvironment.systemEnvironment()
        env_path = Path(self.current_program).parent
        env_root = env_path if sys.platform == "win32" else env_path.parent
        if sys.platform == "win32":
            extra_paths = [
                env_root, env_root / "Scripts", env_root / "Library" / "bin",
            ]
        else:
            extra_paths = [env_root / "bin"]
        proc_env.insert(
            "PATH",
            os.pathsep.join(str(p) for p in extra_paths)
            + os.pathsep + proc_env.value("PATH"),
        )
        proc_env.insert("CONDA_PREFIX", str(env_root))
        self.process.setProcessEnvironment(proc_env)
        self.process.setWorkingDirectory(str(Path(__file__).resolve().parent.parent))
        self.process.readyReadStandardOutput.connect(
            lambda: self.capture_output(False)
        )
        self.process.readyReadStandardError.connect(
            lambda: self.capture_output(True)
        )
        self.process.finished.connect(self.finish)
        self.process.errorOccurred.connect(self.process_error)
        db.finish_ai_run(run, "running")
        for button in self.run_buttons:
            button.setEnabled(False)
        self.show_pipeline_button.setEnabled(False)
        self.status.setText(f"Đang chạy {kind} trong Conda {environment}...")
        self.process.start(self.current_program, args)
        self.refresh_runs()

    def capture_output(self, is_error):
        if not self.process:
            return
        chunk = bytes(
            self.process.readAllStandardError() if is_error
            else self.process.readAllStandardOutput()
        )
        if is_error:
            self.stderr += chunk
        else:
            self.stdout += chunk
        if chunk and self.run_id is not None:
            if not is_error:
                for line in self.stdout.decode("utf-8", errors="replace").splitlines():
                    try:
                        stage = json.loads(line)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(stage, dict) and "progress" in stage:
                        self.status.setText("Phân tích toàn bộ: " + str(stage["progress"]))
            message = chunk.decode("utf-8", errors="replace")
            ai_runtime.append_log(
                self.run_id, message, stream="STDERR" if is_error else "STDOUT"
            )
            self.log_view.setPlainText(ai_runtime.log_path(self.run_id).read_text(
                encoding="utf-8", errors="replace"
            )[-25000:])

    def _fail_start(self, reason):
        if self.run_id is not None:
            ai_runtime.append_log(self.run_id, reason, stream="ERROR")
            db.finish_ai_run(self.run_id, "failed", error=reason)
        self.status.setText("Không chạy được AI: " + reason)
        self._reset_process()
        self.refresh_runs()

    def _reset_process(self):
        if self.process is not None:
            self.process.deleteLater()
            self.process = None
        self.run_id = None
        for button in self.run_buttons:
            button.setEnabled(True)
        self.show_pipeline_button.setEnabled(True)

    def process_error(self, error):
        if self.process is None:
            return
        reason = f"QProcess error={error}: {self.process.errorString()} | executable={self.current_program}"
        # FailedToStart doesn't reliably emit finished() on Windows.
        if error == QProcess.ProcessError.FailedToStart:
            self._fail_start(reason)
        elif self.run_id is not None:
            ai_runtime.append_log(self.run_id, reason, stream="ERROR")
            self.status.setText(reason)

    def _open_pipeline_result(self, series_id, result):
        from desktop.pipeline_viewer import ComparisonDialog
        try:
            dialog = ComparisonDialog(series_id, result, self)
            dialog.exec()
        except Exception as exc:
            QMessageBox.warning(self, "Không thể hiển thị kết quả", str(exc))

    def show_full_results(self):
        series_id = self.series.currentData()
        if series_id is None:
            return
        completed = next((
            row for row in db.list_ai_runs(series_id)
            if row["model"] == "Full-Pipeline" and row["status"] == "completed"
        ), None)
        if completed is None:
            QMessageBox.information(self, "Chưa có kết quả tổng hợp",
                                    "Bấm PHÂN TÍCH TOÀN BỘ để tạo kết quả trước.")
            return
        self._open_pipeline_result(series_id, json.loads(completed["result_json"]))

    def show_selected_log(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows or rows[0].row() >= len(self.rows):
            return
        run = self.rows[rows[0].row()]
        path = ai_runtime.log_path(run["id"])
        if path.exists():
            self.log_view.setPlainText(
                path.read_text(encoding="utf-8", errors="replace")[-50000:]
            )
        else:
            self.log_view.setPlainText(
                f"Chưa có log file cho run #{run['id']} (được tạo bằng bản cũ)."
                f"\nTrạng thái: {run['status']}\nChi tiết: {run['error'] or '-'}"
            )

    def mark_interrupted(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows or rows[0].row() >= len(self.rows):
            QMessageBox.information(self, "Chọn lần chạy", "Chọn một bản ghi running/queued.")
            return
        run = self.rows[rows[0].row()]
        if run["status"] not in ("queued", "running"):
            QMessageBox.information(self, "Không cần sửa", "Bản ghi không ở trạng thái treo.")
            return
        if self.run_id == run["id"]:
            QMessageBox.warning(self, "Đang chạy", "Không đánh dấu tác vụ đang thực thi.")
            return
        response = QMessageBox.question(
            self, "Xác nhận tác vụ treo",
            "Chỉ chọn Có khi chắc chắn tiến trình AI này đã dừng. "
            "Giữ nguyên lịch sử, chuyển trạng thái sang failed?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if response == QMessageBox.StandardButton.Yes:
            if db.mark_interrupted_ai_run(run["id"]):
                ai_runtime.append_log(
                    run["id"], "User marked stale queued/running task as failed",
                    stream="WARNING",
                )
                self.status.setText("Đã sửa bản ghi tác vụ bị treo.")
            self.refresh_runs()

    def copy_log(self):
        QApplication.clipboard().setText(self.log_view.toPlainText())
        self.status.setText("Đã sao chép log. Xóa thông tin nhạy cảm trước khi chia sẻ.")

    def show_diagnostics(self):
        self.log_view.setPlainText(ai_runtime.diagnostic_summary())
        self.status.setText("Đã hiển thị tình trạng môi trường Conda.")


    def finish(self, exit_code, exit_status):
        self.capture_output(False)
        self.capture_output(True)
        try:
            if self.run_id is None:
                return
            ai_runtime.append_log(
                self.run_id,
                f"Worker finished: code={exit_code}; exit_status={exit_status}",
            )
            if exit_code != 0 or exit_status != QProcess.ExitStatus.NormalExit:
                error = self.stderr.decode("utf-8", errors="replace")[-1600:]
                if not error:
                    error = self.stdout.decode("utf-8", errors="replace")[-1600:]
                db.finish_ai_run(self.run_id, "failed", error=error or "Worker dừng bất thường.")
                self.status.setText(f"AI chạy thất bại (exit={exit_code}).")
            else:
                lines = self.stdout.decode("utf-8", errors="replace").splitlines()
                parsed = None
                for line in reversed(lines):
                    try:
                        value = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(value, dict):
                        parsed = value
                        break
                if not parsed:
                    raise ValueError("Worker không trả về JSON kết quả.")
                db.finish_ai_run(self.run_id, "completed", result=parsed)
                self.status.setText("Đã chạy AI thật; xem kết quả trong bảng.")
                if parsed.get("pipeline") and parsed.get("status") == "completed":
                    series_id = self.active_series_id
                    QTimer.singleShot(
                        100, lambda sid=series_id, result=parsed:
                        self._open_pipeline_result(sid, result)
                    )
        except Exception as exc:
            db.finish_ai_run(self.run_id, "failed", error=str(exc))
            self.status.setText(f"Không ghi được kết quả: {exc}")
        finally:
            self._reset_process()
            self.refresh_runs()
            self.updated.emit()
