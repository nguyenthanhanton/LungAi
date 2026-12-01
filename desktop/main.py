"""LungAI Desktop patient registry — research prototype only."""
import sqlite3
import sys

from PySide6.QtCore import Qt, QDate, Signal
from PySide6.QtWidgets import (
    QApplication, QCalendarWidget, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTextEdit, QSpinBox, QVBoxLayout, QWidget,
)
from desktop import db
from desktop.ct_page import CtPage
from desktop.ai_page import AIPage
from desktop.validators import normalize_vn_mobile

WARNING = "BẢN NGHIÊN CỨU — KHÔNG NHẬP DỮ LIỆU BỆNH NHÂN THẬT"

class PatientDialog(QDialog):
    """Date mask, date-picker and structured smoking questionnaire."""

    def __init__(self, parent=None, patient=None):
        super().__init__(parent)
        self.setWindowTitle("Sửa hồ sơ" if patient else "Thêm bệnh nhân")
        self._legacy_smoking_history = patient["smoking_history"] if patient else ""
        self.resize(530, 640)
        layout = QFormLayout(self)
        self.fields = {}

        for key, label in (
            ("code", "Mã bệnh nhân *"),
            ("full_name", "Họ và tên *"),
            ("phone", "Điện thoại"),
        ):
            widget = QLineEdit()
            widget.setText(str(patient[key] or "") if patient else "")
            layout.addRow(label, widget)
            self.fields[key] = widget

        # Input mask automatically displays slashes during numeric input.
        self.birth = QLineEdit()
        self.birth.setInputMask("00/00/0000;_")
        self.birth.setPlaceholderText("DD/MM/YYYY")
        old_birth = str(patient["birth_date"] or "") if patient else ""
        if old_birth:
            parsed = QDate.fromString(old_birth, "yyyy-MM-dd")
            if not parsed.isValid():
                parsed = QDate.fromString(old_birth, "dd/MM/yyyy")
            if parsed.isValid():
                self.birth.setText(parsed.toString("dd/MM/yyyy"))
        birth_row = QHBoxLayout()
        birth_row.addWidget(self.birth, 1)
        calendar_button = QPushButton("📅 Chọn ngày")
        calendar_button.clicked.connect(self.pick_birth_date)
        birth_row.addWidget(calendar_button)
        layout.addRow("Ngày sinh (DD/MM/YYYY)", birth_row)

        sex = QComboBox()
        sex.addItems(["", "Nam", "Nữ", "Khác"])
        if patient:
            sex.setCurrentText(patient["sex"])
        layout.addRow("Giới tính", sex)
        self.fields["sex"] = sex

        smoking = QComboBox()
        smoking.addItems(["Chưa xác định", "Không bao giờ hút", "Đang hút", "Đã bỏ"])
        previous_status = str(patient["smoking_status"] or "") if patient else ""
        if previous_status and smoking.findText(previous_status) >= 0:
            smoking.setCurrentText(previous_status)
        layout.addRow("Tình trạng hút thuốc", smoking)
        self.fields["smoking_status"] = smoking

        years = QSpinBox()
        years.setRange(0, 100)
        years.setSpecialValueText("Chưa rõ")
        years.setValue(int(patient["smoking_years"]) if patient and str(patient["smoking_years"] or "").isdigit() else 0)
        layout.addRow("Thời gian đã hút (năm)", years)
        self.fields["smoking_years"] = years

        frequency = QComboBox()
        frequency.addItems(["Chưa rõ", "Hằng ngày", "Thỉnh thoảng", "Hiếm khi"])
        if patient and patient["smoking_frequency"]:
            frequency.setCurrentText(patient["smoking_frequency"])
        layout.addRow("Tần suất hút", frequency)
        self.fields["smoking_frequency"] = frequency

        cigarettes = QSpinBox()
        cigarettes.setRange(0, 200)
        cigarettes.setSpecialValueText("Chưa rõ")
        cigarettes.setValue(int(patient["cigarettes_per_day"]) if patient and str(patient["cigarettes_per_day"] or "").isdigit() else 0)
        layout.addRow("Số điếu/ngày (ước tính)", cigarettes)
        self.fields["cigarettes_per_day"] = cigarettes

        quit_years = QSpinBox()
        quit_years.setRange(0, 100)
        quit_years.setSpecialValueText("Chưa rõ")
        quit_years.setValue(int(patient["years_since_quit"]) if patient and str(patient["years_since_quit"] or "").isdigit() else 0)
        layout.addRow("Đã bỏ được (năm)", quit_years)
        self.fields["years_since_quit"] = quit_years

        # Keep legacy smoking_history in the database; do not show the obsolete field.
        notes = QTextEdit()
        notes.setMaximumHeight(80)
        if patient:
            notes.setPlainText(patient["notes"])
        layout.addRow("Ghi chú khác", notes)
        self.fields["notes"] = notes

        self.smoking_detail_widgets = [years, frequency, cigarettes, quit_years]
        smoking.currentTextChanged.connect(self.update_smoking_fields)
        self.update_smoking_fields(smoking.currentText())
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def update_smoking_fields(self, status):
        has_smoked = status in ("Đang hút", "Đã bỏ")
        for widget in self.smoking_detail_widgets:
            widget.setEnabled(has_smoked)
        self.fields["years_since_quit"].setEnabled(status == "Đã bỏ")
        if status == "Không bao giờ hút":
            for key in ("smoking_years", "cigarettes_per_day", "years_since_quit"):
                self.fields[key].setValue(0)
            self.fields["smoking_frequency"].setCurrentIndex(0)

    def pick_birth_date(self):
        picker = QDialog(self)
        picker.setWindowTitle("Chọn ngày sinh")
        layout = QVBoxLayout(picker)
        calendar = QCalendarWidget()
        calendar.setGridVisible(True)
        calendar.setMaximumDate(QDate.currentDate())
        entered = QDate.fromString(self.birth.text(), "dd/MM/yyyy")
        calendar.setSelectedDate(entered if entered.isValid() else QDate.currentDate().addYears(-30))
        layout.addWidget(calendar)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(picker.accept)
        buttons.rejected.connect(picker.reject)
        layout.addWidget(buttons)
        if picker.exec() == QDialog.DialogCode.Accepted:
            self.birth.setText(calendar.selectedDate().toString("dd/MM/yyyy"))

    def values(self):
        result = {}
        for key, widget in self.fields.items():
            result[key] = (
                widget.currentText() if isinstance(widget, QComboBox)
                else (str(widget.value()) if widget.value() else "") if isinstance(widget, QSpinBox)
                else widget.toPlainText() if isinstance(widget, QTextEdit)
                else widget.text()
            )
        date_text = self.birth.text().replace("_", "").strip()
        if not any(ch.isdigit() for ch in date_text):
            date_text = ""
        birth = QDate.fromString(date_text, "dd/MM/yyyy")
        result["birth_date"] = birth.toString("yyyy-MM-dd") if birth.isValid() else ""
        result["phone"] = normalize_vn_mobile(result["phone"])
        result["smoking_history"] = self._legacy_smoking_history
        status = result["smoking_status"]
        if status not in ("Đang hút", "Đã bỏ"):
            for field in ("smoking_years", "cigarettes_per_day", "years_since_quit"):
                result[field] = ""
            result["smoking_frequency"] = ""
        elif status != "Đã bỏ":
            result["years_since_quit"] = ""
        return result

    def accept(self):
        if not self.fields["code"].text().strip() or not self.fields["full_name"].text().strip():
            QMessageBox.warning(self, "Thiếu thông tin", "Điền mã bệnh nhân và họ tên.")
            return
        date_text = self.birth.text().replace("_", "").strip()
        if not any(ch.isdigit() for ch in date_text):
            date_text = ""
        if date_text:
            birth = QDate.fromString(date_text, "dd/MM/yyyy")
            if not birth.isValid() or birth > QDate.currentDate():
                QMessageBox.warning(self, "Ngày sinh", "Nhập ngày hợp lệ theo DD/MM/YYYY và không được ở tương lai.")
                return
        try:
            normalized = normalize_vn_mobile(self.fields["phone"].text())
        except ValueError as exc:
            QMessageBox.warning(self, "Số điện thoại", str(exc))
            return
        self.fields["phone"].setText(normalized)
        super().accept()

class VisitDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Thêm lần khám")
        layout = QFormLayout(self)
        self.date = QDateEdit()
        self.date.setDisplayFormat("dd/MM/yyyy")
        self.date.setCalendarPopup(True)
        self.date.setDate(QDate.currentDate())
        self.reason = QLineEdit()
        self.clinician = QComboBox()
        self.clinician.addItem("— Chọn bác sĩ từ danh mục —", None)
        for doctor in db.list_doctors(active_only=True):
            self.clinician.addItem(
                f"{doctor['full_name']} ({doctor['code']}) — {doctor['specialty']}",
                doctor["id"],
            )
        self.notes = QTextEdit()
        self.notes.setMaximumHeight(90)
        for title, widget in [
            ("Ngày khám", self.date), ("Lý do khám", self.reason),
            ("Bác sĩ phụ trách *", self.clinician), ("Ghi chú", self.notes),
        ]:
            layout.addRow(title, widget)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def accept(self):
        if self.clinician.currentData() is None:
            QMessageBox.warning(
                self, "Chưa chọn bác sĩ",
                "Thêm bác sĩ ở mục Danh mục bác sĩ, sau đó chọn bác sĩ phụ trách.",
            )
            return
        super().accept()


class DoctorDialog(QDialog):
    def __init__(self, parent=None, doctor=None):
        super().__init__(parent)
        self.setWindowTitle("Sửa thông tin bác sĩ" if doctor else "Thêm bác sĩ")
        layout = QFormLayout(self)
        self.code = QLineEdit(doctor["code"] if doctor else "")
        self.name = QLineEdit(doctor["full_name"] if doctor else "")
        self.specialty = QLineEdit(doctor["specialty"] if doctor else "")
        self.phone = QLineEdit(doctor["phone"] if doctor else "")
        self.active = QComboBox()
        self.active.addItems(["Đang làm việc", "Ngừng hoạt động"])
        if doctor and doctor["active"] == 0:
            self.active.setCurrentIndex(1)
        for label, widget in [
            ("Mã bác sĩ *", self.code), ("Họ và tên *", self.name),
            ("Chuyên khoa", self.specialty), ("Điện thoại", self.phone),
            ("Trạng thái", self.active),
        ]:
            layout.addRow(label, widget)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def accept(self):
        if not self.code.text().strip() or not self.name.text().strip():
            QMessageBox.warning(self, "Thiếu thông tin", "Điền mã và họ tên bác sĩ.")
            return
        try:
            self.phone.setText(normalize_vn_mobile(self.phone.text()))
        except ValueError as exc:
            QMessageBox.warning(self, "Số điện thoại bác sĩ", str(exc))
            return
        super().accept()

    def values(self):
        return {
            "code": self.code.text(),
            "full_name": self.name.text(),
            "specialty": self.specialty.text(),
            "phone": self.phone.text(),
            "active": self.active.currentIndex() == 0,
        }


class DoctorPage(QWidget):
    def __init__(self):
        super().__init__()
        self.records = []
        layout = QVBoxLayout(self)
        title = QLabel("Danh mục bác sĩ")
        title.setStyleSheet("font-size: 24px; font-weight: 600;")
        layout.addWidget(title)
        layout.addWidget(QLabel(WARNING))
        buttons = QHBoxLayout()
        create = QPushButton("+ Thêm bác sĩ")
        create.clicked.connect(self.create_doctor)
        edit = QPushButton("Sửa bác sĩ")
        edit.clicked.connect(self.edit_doctor)
        buttons.addWidget(create)
        buttons.addWidget(edit)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Mã bác sĩ", "Họ và tên", "Chuyên khoa", "Điện thoại", "Trạng thái"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)
        self.refresh()

    def refresh(self):
        self.records = db.list_doctors()
        self.table.setRowCount(len(self.records))
        for i, doctor in enumerate(self.records):
            values = [
                doctor["code"], doctor["full_name"], doctor["specialty"],
                doctor["phone"], "Đang làm việc" if doctor["active"] else "Ngừng hoạt động",
            ]
            for j, value in enumerate(values):
                self.table.setItem(i, j, QTableWidgetItem(str(value or "")))

    def selected_doctor(self):
        rows = self.table.selectionModel().selectedRows()
        return self.records[rows[0].row()] if rows else None

    def create_doctor(self):
        dialog = DoctorDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                db.save_doctor(dialog.values())
                self.refresh()
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Trùng mã", "Mã bác sĩ đã tồn tại.")

    def edit_doctor(self):
        doctor = self.selected_doctor()
        if doctor is None:
            QMessageBox.information(self, "Chọn bác sĩ", "Hãy chọn bác sĩ muốn sửa.")
            return
        dialog = DoctorDialog(self, doctor)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                db.save_doctor(dialog.values(), doctor["id"])
                self.refresh()
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Trùng mã", "Mã bác sĩ đã tồn tại.")


class PatientPage(QWidget):
    open_ct_requested = Signal(int)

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
        view_ct = QPushButton("Xem CT bệnh nhân")
        view_ct.clicked.connect(self.open_ct)
        bar.addWidget(view_ct)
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
                value = record[field] or ""
                if field == "birth_date" and value:
                    parsed = QDate.fromString(value, "yyyy-MM-dd")
                    value = parsed.toString("dd/MM/yyyy") if parsed.isValid() else value
                self.table.setItem(i, j, QTableWidgetItem(value))
            if record["id"] == current:
                row_to_select = i
        self.table.clearSelection()
        if row_to_select is None and self.records:
            row_to_select = 0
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
            f"Hút thuốc: {patient['smoking_status'] or 'Chưa xác định'}; "
            f"Thời gian hút: {patient['smoking_years'] or 'Chưa rõ'} năm; "
            f"Tần suất: {patient['smoking_frequency'] or 'Chưa rõ'}; "
            f"Số điếu/ngày: {patient['cigarettes_per_day'] or 'Chưa rõ'}; "
            f"Đã bỏ: {patient['years_since_quit'] or 'Chưa rõ'} năm\n"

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

    def open_ct(self):
        patient = self.selected_patient()
        if patient is None:
            QMessageBox.information(self, "Chọn hồ sơ", "Chọn bệnh nhân trước khi xem CT.")
            return
        self.open_ct_requested.emit(patient["id"])

    def create_visit(self):
        patient = self.selected_patient()
        if patient is None:
            QMessageBox.information(self, "Chọn hồ sơ", "Hãy chọn bệnh nhân trước.")
            return
        dialog = VisitDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            db.add_visit(
                patient["id"], dialog.date.date().toString("yyyy-MM-dd"),
                dialog.reason.text(), dialog.clinician.currentData(), dialog.notes.toPlainText(),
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
        self.patient_page = PatientPage()
        self.ct_page = CtPage()
        self.ai_page = AIPage()
        pages = [
            ("Tổng quan", None, "LungAI Desktop — hệ thống nghiên cứu"),
            ("Hồ sơ bệnh nhân", self.patient_page, ""),
            ("Danh mục bác sĩ", DoctorPage(), ""),
            ("Lịch sử chụp CT", self.ct_page, ""),
            ("Phân tích AI", self.ai_page, ""),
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
        self.nav.currentRowChanged.connect(self.on_page_changed)
        self.patient_page.open_ct_requested.connect(self.open_patient_ct)
        self.nav.setCurrentRow(1)

    def open_patient_ct(self, patient_id):
        for index in range(self.nav.count()):
            if self.nav.item(index).text() == "Lịch sử chụp CT":
                self.nav.setCurrentRow(index)
                self.ct_page.select_patient(patient_id)
                break

    def on_page_changed(self, index):
        page = self.pages.widget(index)
        if isinstance(page, CtPage):
            page.reload_patients()
        if isinstance(page, AIPage):
            page.reload()

def main():
    db.initialize()
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
