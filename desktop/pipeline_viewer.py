"""Research-only visual comparison of CT / RED-CNN and provisional MONAI marks.

No clinical or spatial validation is claimed. Image and box mapping are always
shown with an explicit UNVALIDATED warning. Original DICOM is never changed.
"""
import json
from pathlib import Path

import numpy as np
import pydicom
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget,
)
from desktop import db, dicom_store


def sort_and_geometry(files):
    ordered = []
    ref_series = None
    for path in files:
        ds = pydicom.dcmread(str(path), stop_before_pixels=True)
        orient = np.asarray(ds.ImageOrientationPatient, dtype=float)
        row_vec, col_vec = orient[:3], orient[3:]
        normal = np.cross(row_vec, col_vec)
        pos = np.asarray(ds.ImagePositionPatient, dtype=float)
        series = str(ds.SeriesInstanceUID)
        if ref_series is None:
            ref_series = series
            baseline = orient
            baseline_normal = normal
        if series != ref_series or not np.allclose(orient, baseline, atol=1e-4):
            raise ValueError("Mixed DICOM orientation or series; overlay disabled.")
        ordered.append((float(np.dot(pos, baseline_normal)), path, pos, row_vec, col_vec,
                        [float(x) for x in ds.PixelSpacing], int(ds.Rows), int(ds.Columns)))
    ordered.sort(key=lambda a: a[0])
    return ordered


def candidate_location(box, series):
    """Provisional LPS interpretation: return slice index, column, row."""
    xyz = np.asarray(box[:3], dtype=float)
    item = min(enumerate(series), key=lambda pair: abs(float(np.dot(
        xyz - pair[1][2], np.cross(pair[1][3], pair[1][4])))))[0]
    _, _, position, row_vec, col_vec, spacing, rows, cols = series[item]
    delta = xyz - position
    col = float(np.dot(delta, row_vec) / spacing[1])
    row = float(np.dot(delta, col_vec) / spacing[0])
    if not 0 <= col < cols or not 0 <= row < rows:
        raise ValueError("Candidate center outside DICOM image; overlay disabled.")
    return item, col, row


def render(path, window_center=-600, window_width=1500):
    gray = dicom_store.render_slice(path, window_center, window_width)
    h, w = gray.shape
    return QPixmap.fromImage(QImage(gray.data, w, h, gray.strides[0],
                                    QImage.Format.Format_Grayscale8).copy())


class ComparisonDialog(QDialog):
    def __init__(self, series_id, result, parent=None):
        super().__init__(parent)
        self.setWindowTitle("LungAI — Kết quả tổng hợp (nghiên cứu)")
        self.resize(1250, 850)
        self.result = result
        self.red_files = []
        self.boxes = []
        source_record = next((r for r in db.list_ct_series() if r["id"] == series_id), None)
        if source_record is None:
            raise ValueError("Không tìm thấy CT series.")
        self.series = sort_and_geometry(dicom_store.stored_files(source_record))
        self.original = [row[1] for row in self.series]
        red_data = result["steps"]["redcnn_v1"]
        self.red_files = sorted(Path(red_data["derived_dicom_directory"]).glob("*.dcm"))
        if len(self.red_files) != len(self.original):
            raise ValueError("RED-CNN DICOM slice count differs from original.")
        # RED-CNN file order comes from original sorted imported 00000.dcm sequence.
        # Only enable visual paired comparison when source file order matches anatomical order.
        if [p.name for p in self.original] != sorted(p.name for p in self.original):
            raise ValueError("Original file order differs from anatomical order; cannot align enhanced images.")
        self.boxes = result["steps"]["monai"].get("world_boxes", [])
        self.locations = []
        for box in self.boxes:
            try:
                self.locations.append(candidate_location(box["box_world_cccwhd"], self.series))
            except (ValueError, KeyError, IndexError, TypeError):
                self.locations.append(None)

        root = QVBoxLayout(self)
        header = QLabel("CT gốc  |  CT tăng cường RED-CNN v1  |  Ứng viên MONAI")
        header.setStyleSheet("font-size: 19px; font-weight: bold")
        root.addWidget(header)
        warning = QLabel(
            "NGHIÊN CỨU — KHÔNG CHẨN ĐOÁN. Khung đỏ là ƯỚC LƯỢNG THEO GIẢ THUYẾT LPS, "
            "CHƯA KIỂM ĐỊNH với chú thích bác sĩ. Điểm MONAI là độ tin cậy phát hiện, "
            "KHÔNG PHẢI nguy cơ ung thư."
        )
        warning.setWordWrap(True)
        warning.setStyleSheet("color: #c27b25; font-weight: bold")
        root.addWidget(warning)

        risks = QHBoxLayout()
        for name, key in (("Sybil — CT gốc", "sybil_original"),
                          ("Sybil — CT tăng cường", "sybil_v1")):
            vals = result["steps"][key]["risk_1_to_6_years"]
            label = QLabel(name + "\n" + "    ".join(
                f"Năm {i+1}: {100*float(v):.2f}%" for i, v in enumerate(vals)))
            label.setWordWrap(True)
            label.setStyleSheet("font-size: 13px; font-weight: bold")
            risks.addWidget(label, 1)
        root.addLayout(risks)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Vùng ứng viên:"))
        self.pick = QComboBox()
        self.pick.addItem("Xem lát tùy chọn", None)
        for i, (box, location) in enumerate(zip(self.boxes, self.locations), 1):
            where = f"lát {location[0]+1}" if location is not None else "tọa độ chưa hợp lệ"
            self.pick.addItem(f"#{i} — {float(box['score'])*100:.1f}% độ tin cậy — {where}", i-1)
        self.pick.currentIndexChanged.connect(self.choose_box)
        bar.addWidget(self.pick, 2)
        bar.addWidget(QLabel("Lát CT:"))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, len(self.original)-1)
        self.slider.setValue(len(self.original)//2)
        self.slider.valueChanged.connect(self.update_images)
        bar.addWidget(self.slider, 2)
        self.slice_text = QLabel()
        bar.addWidget(self.slice_text)
        root.addLayout(bar)

        panes = QHBoxLayout()
        self.images = []
        for title in ("CT gốc", "RED-CNN v1", "MONAI — khoanh vùng dự kiến"):
            column = QVBoxLayout()
            label = QLabel(title)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(label)
            frame = QLabel()
            frame.setAlignment(Qt.AlignmentFlag.AlignCenter)
            frame.setMinimumSize(260, 260)
            frame.setStyleSheet("background: #15191e;")
            column.addWidget(frame, 1)
            panes.addLayout(column, 1)
            self.images.append(frame)
        root.addLayout(panes, 1)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        root.addWidget(self.detail)
        self.pixmaps = []
        self.update_images()

    def choose_box(self, *_):
        selected = self.pick.currentData()
        if selected is not None and self.locations[selected] is not None:
            self.slider.setValue(self.locations[selected][0])
        self.update_images()

    def update_images(self, *_):
        i = self.slider.value()
        self.slice_text.setText(f"{i+1}/{len(self.original)}")
        original = render(self.original[i])
        enhanced = render(self.red_files[i])
        annotated = QPixmap(original)
        painter = QPainter(annotated)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        active = self.pick.currentData()
        descriptions = []
        for j, (box, loc) in enumerate(zip(self.boxes, self.locations)):
            if loc is None:
                continue
            index, col, row = loc
            dims = box["box_world_cccwhd"][3:]
            # Each center is shown on the nearest slice only. No claim of
            # validated 3D extent is made until full coordinate calibration.
            if index != i:
                continue
            spacing = self.series[index][5]
            diameter = max(float(dims[0])/spacing[1], float(dims[1])/spacing[0], 8)
            pen = QPen(QColor("#ff5151") if active in (None, j) else QColor("#f9ad50"))
            pen.setWidth(3)
            painter.setPen(pen)
            painter.drawEllipse(int(col-diameter/2), int(row-diameter/2),
                                int(diameter), int(diameter))
            painter.setFont(QFont("Arial", 13, QFont.Weight.Bold))
            painter.drawText(int(col+diameter/2+4), int(row),
                             f"#{j+1} {100*float(box['score']):.1f}%")
            descriptions.append(f"#{j+1}: {100*float(box['score']):.1f}% độ tin cậy phát hiện")
        painter.end()
        self.pixmaps = [original, enhanced, annotated]
        self.detail.setText(" | ".join(descriptions) if descriptions else
                            "Lát này không có tâm ứng viên dự đoán. Chọn một vùng trong danh sách.")
        self.display()

    def display(self):
        for frame, pix in zip(self.images, self.pixmaps):
            frame.setPixmap(pix.scaled(frame.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.pixmaps:
            self.display()
