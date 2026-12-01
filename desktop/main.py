"""LungAI Desktop patient registry — research prototype only."""
import sqlite3
import sys

from PySide6.QtCore import Qt, QDate
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)
from desktop import db

WARNING = "BẢN NGHIÊN CỨU — KHÔNG NHẬP DỮ LIỆU BỆNH NHÂN THẬT"

class PatientDialog(QDialog):
    def __init__(self, parent=None, patient=None):
        super().__init__(parent)
        self.setWindowTitle("Sửa hồ sơ" if patient else "Thêm bệnh nhân")
        self.resize(460, 480)
        layout = QFormLayout(self)
        self.fields = {}
        for key, label in [
            ("code", "Mã bệnh nhân *"), ("full_name", "Họ và tên *"),
            ("birth_date", "Ngày sinh (YYYY-MM-DD)"), ("phone", "Điện thoại"),
            ("smoking_history", "Tiền sử hút thuốc"),
        ]:
            widget = QLineEdit()
            widget.setText(str(patient[key] or "") if patient else "")
            layout.addRow(label, widget)
            self.fields[key] = widget
        sex = QComboBox()
        sex.addItems(["", "Nam", "Nữ", "Khác"])
        if patient:
            sex.setCurrentText(patient["sex"])
        layout.addRow("Giới tính", sex)
        self.fields["sex"] = sex
        notes = QTextEdit()
        notes.setMaximumHeight(90)
        if patient:
            notes.setPlainText(patient["notes"])
        layout.addRow("Ghi chú", notes)
        self.fields["notes"] = notes
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def values(self):
        result = {}
        for key, widget in self.fields.items():
            result[key] = (
                widget.currentText() if isinstance(widget, QComboBox)
                else widget.toPlainText() if isinstance(widget, QTextEdit)
                else widget.text()
            )
        return result

    def accept(self):
        values = self.values()
        if not values["code"].strip() or not values["full_name"].strip():
            QMessageBox.warning(self, "Thiếu thông tin", "Điền mã bệnh nhân và họ tên.")
            return
        birth = values["birth_date"].strip()
        if birth and QDate.fromString(birth, "yyyy-MM-dd").isValid() is False:
            QMessageBox.warning(self, "Ngày sinh", "Sử dụng định dạng YYYY-MM-DD.")
            return
        super().accept()

class VisitDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Thêm lần khám")
        layout = QFormLayout(self)
        self.date = QDateEdit()
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setCalendarPopup(True)
        self.date.setDate(QDate.currentDate())
        self.reason = QLineEdit()
        self.clinician = QLineEdit()
        self.notes = QTextEdit()
        self.notes.setMaximumHeight(90)
        for title, widget in [
            ("Ngày khám", self.date), ("Lý do khám", self.reason),
            ("Bác sĩ", self.clinician), ("Ghi chú", self.notes),
        ]:
            layout.addRow(title, widget)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

class PatientPage(QWidget):
    def __init__(self):
        super().__init__()
        self.records = []
        self.selected_id = None
        layout = QVBoxLayout(self)
        title = QLabel("Hồ sơ bệnh nhân")
        title.setStyleSheet("font-size: 24px; font-weight: 600;")
        layout.addWidget(title)
        warning = QLabel(WARNING)
        warning.setStyleSheet("color: #a24a00; font-weight: bold;")
        layout.addWidget(warning)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm mã, họ tên hoặc số điện thoại...")
        self.search.textChanged.connect(self.refresh)
        bar.addWidget(self.search, 1)
        add = QPushButton("+ Thêm bệnh nhân")
        add.clicked.connect(self.create_patient)
        bar.addWidget(add)
        edit = QPushButton("Sửa hồ sơ")
        edit.clicked.connect(self.edit_patient)
        bar.addWidget(edit)
        layout.addLayout(bar)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Mã BN", "Họ tên", "Ngày sinh", "Giới tính", "Điện thoại"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        layout.addWidget(self.table, 3)
        self.details = QLabel("Chọn một bệnh nhân để xem hồ sơ và lịch sử khám.")
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        visits_bar = QHBoxLayout()
        visits_bar.addWidget(QLabel("Lịch sử khám"))
        visit_button = QPushButton("+ Thêm lần khám")
        visit_button.clicked.connect(self.create_visit)
        visits_bar.addWidget(visit_button)
        layout.addLayout(visits_bar)
        self.visits = QTableWidget(0, 4)
        self.visits.setHorizontalHeaderLabels(["Ngày", "Lý do", "Bác sĩ", "Ghi chú"])
        self.visits.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.visits.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.visits, 2)
        self.refresh()

    def refresh(self, *_):
        current = self.selected_id
        self.records = db.list_patients(self.search.text())
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.records))
        row_to_select = None
        for i, record in enumerate(self.records):
            for j, field in enumerate(("code", "full_name", "birth_date", "sex", "phone")):
                self.table.setItem(i, j, QTableWidgetItem(record[field] or ""))
            if record["id"] == current:
                row_to_select = i
        self.table.clearSelection()
        if row_to_select is not None:
            self.table.selectRow(row_to_select)
        self.table.blockSignals(False)
        self.selection_changed()

    def selected_patient(self):
        rows = self.table.selectionModel().selectedRows()
        return self.records[rows[0].row()] if rows else None

    def selection_changed(self):
        patient = self.selected_patient()
        self.selected_id = patient["id"] if patient else None
        self.visits.setRowCount(0)
        if patient is None:
            self.details.setText("Chọn một bệnh nhân để xem hồ sơ và lịch sử khám.")
            return
        self.details.setText(
            f"Mã: {patient['code']}    Tên: {patient['full_name']}\n"
            f"Tiền sử hút thuốc: {patient['smoking_history'] or 'Chưa ghi'}\n"
            f"Ghi chú: {patient['notes'] or 'Chưa ghi'}"
        )
        visits = db.visits_for(patient["id"])
        self.visits.setRowCount(len(visits))
        for i, visit in enumerate(visits):
            for j, field in enumerate(("visit_date", "reason", "clinician", "notes")):
                self.visits.setItem(i, j, QTableWidgetItem(visit[field] or ""))

    def create_patient(self):
        dialog = PatientDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.selected_id = db.save_patient(dialog.values())
                self.search.clear()
                self.refresh()
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Trùng mã", "Mã bệnh nhân đã tồn tại.")

    def edit_patient(self):
        patient = self.selected_patient()
        if patient is None:
            QMessageBox.information(self, "Chọn hồ sơ", "Hãy chọn bệnh nhân cần sửa.")
            return
        dialog = PatientDialog(self, patient)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                db.save_patient(dialog.values(), patient["id"])
                self.refresh()
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Trùng mã", "Mã bệnh nhân đã tồn tại.")

    def create_visit(self):
        patient = self.selected_patient()
        if patient is None:
            QMessageBox.information(self, "Chọn hồ sơ", "Hãy chọn bệnh nhân trước.")
            return
        dialog = VisitDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            db.add_visit(
                patient["id"], dialog.date.date().toString("yyyy-MM-dd"),
                dialog.reason.text(), dialog.clinician.text(), dialog.notes.toPlainText(),
            )
            self.selection_changed()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LungAI Desktop — Hồ sơ bệnh nhân (Research)")
        self.resize(1200, 800)
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        self.nav = QListWidget()
        self.nav.setFixedWidth(200)
        self.pages = QStackedWidget()
        pages = [
            ("Tổng quan", None, "LungAI Desktop — hệ thống nghiên cứu"),
            ("Hồ sơ bệnh nhân", PatientPage(), ""),
            ("Lịch sử chụp CT", None, "DICOM Viewer: chưa triển khai"),
            ("Phân tích AI", None, "RED-CNN / Detector / Sybil: chưa có checkpoint"),
            ("Báo cáo", None, "Báo cáo bác sĩ: chưa triển khai"),
            ("Cài đặt", None, f"Dữ liệu nghiên cứu cục bộ: {db.database_path()}"),
        ]
        for name, page, message in pages:
            self.nav.addItem(name)
            if page is None:
                page = QWidget()
                content = QVBoxLayout(page)
                heading = QLabel(name)
                heading.setStyleSheet("font-size: 24px; font-weight: 600;")
                content.addWidget(heading)
                content.addWidget(QLabel(message))
                content.addWidget(QLabel(WARNING))
                content.addStretch()
            self.pages.addWidget(page)
        layout.addWidget(self.nav)
        layout.addWidget(self.pages, 1)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(1)

def main():
    db.initialize()
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
