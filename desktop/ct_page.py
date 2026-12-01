"""Qt viewer for locally stored, anonymized single-frame CT DICOM series."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
    QLabel, QMessageBox, QPushButton, QSlider, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView,
)

from desktop import db, dicom_store

WARNING = "NGHIÊN CỨU: Chỉ nhập CT DICOM đã ẩn danh. Chưa có bảo mật dữ liệu bệnh nhân."

class CtPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.records = []
        self.file_list = []
        self.pixmap = None
        self._active_id = None
        root = QVBoxLayout(self)
        heading = QLabel("Lịch sử chụp CT / DICOM Viewer")
        heading.setStyleSheet("font-size: 23px; font-weight: bold;")
        root.addWidget(heading)
        warn = QLabel(WARNING)
        warn.setStyleSheet("color: #a24a00; font-weight: bold;")
        root.addWidget(warn)

        top = QHBoxLayout()
        top.addWidget(QLabel("Bệnh nhân:"))
        self.patient_box = QComboBox()
        self.patient_box.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.patient_box, 1)
        self.import_button = QPushButton("+ Nhập series CT từ thư mục")
        self.import_button.clicked.connect(self.import_folder)
        top.addWidget(self.import_button)
        refresh_button = QPushButton("Làm mới")
        refresh_button.clicked.connect(self.reload_patients)
        top.addWidget(refresh_button)
        root.addLayout(top)

        self.series_table = QTableWidget(0, 4)
        self.series_table.setHorizontalHeaderLabels(
            ["Ngày chụp", "Mô tả series", "Số lát", "Ngày nhập"]
        )
        self.series_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.series_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.series_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.series_table.itemSelectionChanged.connect(self.open_selected_series)
        root.addWidget(self.series_table, 2)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Lát cắt:"))
        self.slice_slider = QSlider(Qt.Orientation.Horizontal)
        self.slice_slider.setRange(0, 0)
        self.slice_slider.valueChanged.connect(self.update_image)
        controls.addWidget(self.slice_slider, 1)
        self.slice_label = QLabel("0/0")
        controls.addWidget(self.slice_label)
        root.addLayout(controls)

        windows = QHBoxLayout()
        windows.addWidget(QLabel("Window center (HU)"))
        self.center = QSpinBox()
        self.center.setRange(-1500, 2000)
        self.center.setValue(-600)
        self.center.valueChanged.connect(self.update_image)
        windows.addWidget(self.center)
        windows.addWidget(QLabel("Width"))
        self.width = QSpinBox()
        self.width.setRange(1, 4000)
        self.width.setValue(1500)
        self.width.valueChanged.connect(self.update_image)
        windows.addWidget(self.width)
        preset = QPushButton("Cửa sổ phổi")
        preset.clicked.connect(self.lung_preset)
        windows.addWidget(preset)
        root.addLayout(windows)

        self.image_label = QLabel("Chọn một series để xem ảnh DICOM.")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet("background: #15191e; color: #dadada;")
        self.image_label.setMinimumHeight(260)
        root.addWidget(self.image_label, 5)
        self.status = QLabel("Đầu vào: classic single-frame CT DICOM; không hỗ trợ Enhanced CT đa khung.")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.reload_patients()

    def reload_patients(self):
        previous = self.patient_box.currentData()
        self.patient_box.blockSignals(True)
        self.patient_box.clear()
        for patient in db.list_patients():
            self.patient_box.addItem(
                f"{patient['code']} — {patient['full_name']}", patient["id"]
            )
        if previous is not None:
            for index in range(self.patient_box.count()):
                if self.patient_box.itemData(index) == previous:
                    self.patient_box.setCurrentIndex(index)
                    break
        self.patient_box.blockSignals(False)
        self.refresh()

    def select_patient(self, patient_id):
        for index in range(self.patient_box.count()):
            if self.patient_box.itemData(index) == patient_id:
                self.patient_box.setCurrentIndex(index)
                self.refresh()
                return
        self.reload_patients()
        for index in range(self.patient_box.count()):
            if self.patient_box.itemData(index) == patient_id:
                self.patient_box.setCurrentIndex(index)
                self.refresh()
                return

    def refresh(self, *_):
        self.records = []
        self.file_list = []
        self.pixmap = None
        self.series_table.blockSignals(True)
        self.series_table.setRowCount(0)
        patient_id = self.patient_box.currentData()
        if patient_id is not None:
            self.records = db.list_ct_series(patient_id)
        self.series_table.setRowCount(len(self.records))
        for index, record in enumerate(self.records):
            date = record["study_date"] or ""
            if len(date) == 8 and date.isdigit():
                date = f"{date[6:8]}/{date[4:6]}/{date[:4]}"
            for col, value in enumerate((
                date, record["description"], str(record["slice_count"]),
                record["imported_at"]
            )):
                self.series_table.setItem(index, col, QTableWidgetItem(value or ""))
        self.series_table.blockSignals(False)
        self.image_label.setText("Chọn một series để xem ảnh DICOM.")
        self.slice_label.setText("0/0")
        self.status.setText(f"{len(self.records)} series CT đã lưu cho bệnh nhân.")
        if self.records:
            self.series_table.selectRow(0)

    def import_folder(self):
        patient_id = self.patient_box.currentData()
        if patient_id is None:
            QMessageBox.information(self, "Chưa có bệnh nhân", "Tạo hồ sơ bệnh nhân trước.")
            return
        confirm = QMessageBox.question(
            self, "Xác nhận DICOM đã ẩn danh",
            "Chỉ nhập dữ liệu CT đã ẩn danh. DICOM có thể chứa tên, mã và thông tin nhận dạng. "
            "Bạn xác nhận các file đã được ẩn danh trước khi nhập?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục chứa CT DICOM")
        if not folder:
            return
        try:
            candidates = dicom_store.scan_ct_folder(folder)
            if not candidates:
                raise ValueError("Không tìm thấy CT DICOM classic single-frame hợp lệ.")
            labels = [
                f"{index+1}. {x.description or 'Không mô tả'} — "
                f"{x.slice_count} lát — {x.series_uid[-12:]}"
                for index, x in enumerate(candidates)
            ]
            if len(candidates) > 1:
                chosen, accepted = QInputDialog.getItem(
                    self, "Chọn series CT", "Series muốn nhập:", labels, 0, False
                )
                if not accepted:
                    return
                selection = labels.index(chosen)
            else:
                selection = 0
            visits = db.patient_visits(patient_id)
            options = ["Không liên kết lần khám"] + [
                f"{v['visit_date']} — {v['reason']} (#{v['id']})" for v in visits
            ]
            chosen_visit, accepted = QInputDialog.getItem(
                self, "Liên kết lần khám", "Chọn lần khám:", options, 0, False
            )
            if not accepted:
                return
            visit_pos = options.index(chosen_visit)
            visit_id = visits[visit_pos - 1]["id"] if visit_pos else None
            dicom_store.import_series(candidates[selection], patient_id, visit_id)
        except Exception as exc:
            QMessageBox.warning(self, "Không thể nhập CT", str(exc))
            return
        self.refresh()
        QMessageBox.information(self, "Đã nhập CT", "Đã lưu bản sao DICOM và liên kết hồ sơ bệnh nhân.")

    def open_selected_series(self):
        rows = self.series_table.selectionModel().selectedRows()
        if not rows:
            return
        record = self.records[rows[0].row()]
        try:
            self.file_list = dicom_store.stored_files(record)
        except (ValueError, FileNotFoundError) as exc:
            self.file_list = []
            QMessageBox.warning(self, "Không mở được series", str(exc))
            return
        self._active_id = record["id"]
        self.slice_slider.setRange(0, len(self.file_list) - 1)
        self.slice_slider.setValue(len(self.file_list) // 2)
        self.update_image()

    def lung_preset(self):
        self.center.setValue(-600)
        self.width.setValue(1500)
        self.update_image()

    def update_image(self, *_):
        if not self.file_list:
            return
        position = self.slice_slider.value()
        if not 0 <= position < len(self.file_list):
            return
        try:
            gray = dicom_store.render_slice(
                self.file_list[position], self.center.value(), self.width.value()
            )
            height, width = gray.shape
            image = QImage(
                gray.data, width, height, gray.strides[0],
                QImage.Format.Format_Grayscale8
            ).copy()
            self.pixmap = QPixmap.fromImage(image)
            self.display_pixmap()
            self.slice_label.setText(f"{position + 1}/{len(self.file_list)}")
        except Exception as exc:
            self.image_label.setText("Không thể hiển thị ảnh.")
            self.status.setText(
                f"Lỗi giải mã lát cắt: {exc}. Có thể cần cài plugin DICOM nén."
            )

    def display_pixmap(self):
        if self.pixmap is not None:
            self.image_label.setPixmap(
                self.pixmap.scaled(
                    self.image_label.size(), Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.display_pixmap()
