import sys

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arrow_dimensions import ArrowDimensionsWindow
from flight_archery import FlightArcheryWindow
from target_dimensions import TargetShootingWindow


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bowyer & Fletcher")

        self.arrow_window = ArrowDimensionsWindow()
        self.flight_window = FlightArcheryWindow(arrow_window=self.arrow_window)
        self.target_window = TargetShootingWindow(arrow_window=self.arrow_window)
        self.arrow_window.set_target_window(self.target_window)

        arrow_button = QPushButton("Arrow Dimensions")
        arrow_button.clicked.connect(self.arrow_window.show)

        flight_button = QPushButton("Flight Archery")
        flight_button.clicked.connect(self.flight_window.show)

        target_button = QPushButton("Target & Shooting")
        target_button.clicked.connect(self.target_window.show)

        layout = QVBoxLayout()
        layout.addWidget(arrow_button)
        layout.addWidget(flight_button)
        layout.addWidget(target_button)

        central_widget = QWidget()
        central_widget.setLayout(layout)
        self.setCentralWidget(central_widget)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())