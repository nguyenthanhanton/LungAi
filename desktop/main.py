"""Initial LungAI Qt desktop shell. No clinical AI or patient storage yet."""

import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QListWidget,
    QMainWindow, QStackedWidget, QVBoxLayout, QWidget,
)

PAGES = [
    ("Tổng quan", "LungAI Desktop — bản khung phát triển"),
    ("Hồ sơ bệnh nhân", "Chức năng quản lý hồ sơ: chưa triển khai"),
    ("Lịch sử chụp CT", "Kho DICOM và truy vấn theo bệnh nhân: chưa triển khai"),
    ("Phân tích AI", "RED-CNN, nodule detector và Sybil: chưa cấu hình checkpoint"),
    ("Báo cáo", "Báo cáo bác sĩ duyệt: chưa triển khai"),
    ("Cài đặt", "Cấu hình Conda, AI services và cơ sở dữ liệu: chưa triển khai"),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LungAI Desktop — Research Prototype")
        self.resize(1080, 700)
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        self.nav = QListWidget()
        self.nav.setFixedWidth(220)
        self.pages = QStackedWidget()
        for name, message in PAGES:
            self.nav.addItem(name)
            page = QWidget()
            vbox = QVBoxLayout(page)
            title = QLabel(name)
            title.setStyleSheet("font-size: 23px; font-weight: 600;")
            description = QLabel(message)
            description.setWordWrap(True)
            description.setAlignment(Qt.AlignmentFlag.AlignTop)
            note = QLabel("NGHIÊN CỨU — chưa dùng cho chẩn đoán lâm sàng")
            note.setStyleSheet("color: #a24a00;")
            vbox.addWidget(title)
            vbox.addWidget(description)
            vbox.addWidget(note)
            vbox.addStretch()
            self.pages.addWidget(page)
        layout.addWidget(self.nav)
        layout.addWidget(self.pages, 1)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(0)


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
