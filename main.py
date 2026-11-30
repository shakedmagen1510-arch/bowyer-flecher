import sys

from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton, QVBoxLayout, QWidget

from arrow_dimensions import ArrowDimensionsWindow
from bow_geometry import BowGeometryWindow
from bow_tillering import BowTilleringWindow
from flight_archery import FlightArcheryWindow
from target_dimensions import TargetShootingWindow


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bowyer & Fletcher")

        self.bow_geometry_window = BowGeometryWindow()
        self.bow_tillering_window = BowTilleringWindow(
            geometry_window=self.bow_geometry_window
        )
        self.bow_geometry_window.set_tillering_window(
            self.bow_tillering_window
        )

        self.arrow_window = ArrowDimensionsWindow()
        self.flight_window = FlightArcheryWindow(arrow_window=self.arrow_window)
        self.target_window = TargetShootingWindow(arrow_window=self.arrow_window)
        self.arrow_window.set_target_window(self.target_window)
        self.bow_tillering_window.set_target_window(self.target_window)

        geometry_button = QPushButton("1. Bow Builder & Tuning")
        geometry_button.clicked.connect(self.bow_geometry_window.show)

        arrow_button = QPushButton("2. Arrow Builder & Bow-Arrow Matcher")
        arrow_button.clicked.connect(self.arrow_window.show)

        target_button = QPushButton("3. Shooting Range")
        target_button.clicked.connect(self._open_target_window)

        flight_button = QPushButton("Flight Archery (optional)")
        flight_button.clicked.connect(self.flight_window.show)
        flight_button.setFlat(True)
        flight_button.setStyleSheet(
            "QPushButton { color: #1565c0; text-align: left; padding: 4px; }"
        )

        layout = QVBoxLayout()
        layout.addWidget(geometry_button)
        layout.addWidget(arrow_button)
        layout.addWidget(target_button)
        layout.addWidget(flight_button)
        layout.addStretch()

        central_widget = QWidget()
        central_widget.setLayout(layout)
        self.setCentralWidget(central_widget)
        self.setMinimumSize(420, 300)

    def _open_target_window(self):
        self.target_window.reload_gear_libraries()
        self.target_window.show()
        self.target_window.raise_()
        self.target_window.activateWindow()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())