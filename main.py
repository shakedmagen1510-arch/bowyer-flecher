import sys

from PySide6.QtWidgets import (
    QApplication,
    QGroupBox,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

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

        geometry_button = QPushButton("Bow Geometry & Cross-Section")
        geometry_button.clicked.connect(self.bow_geometry_window.show)

        tillering_button = QPushButton("Bow Tillering & Stress Tree")
        tillering_button.clicked.connect(self._open_bow_tillering)

        save_bow_button = QPushButton("Save Bow to Library...")
        save_bow_button.clicked.connect(self._save_bow_to_library)

        bowyer_group = QGroupBox("Bowyer Workshop")
        bowyer_layout = QVBoxLayout()
        bowyer_layout.addWidget(geometry_button)
        bowyer_layout.addWidget(tillering_button)
        bowyer_layout.addWidget(save_bow_button)
        bowyer_group.setLayout(bowyer_layout)

        arrow_button = QPushButton("Arrow Builder & Spine Library")
        arrow_button.clicked.connect(self.arrow_window.show)
        fletcher_group = QGroupBox("Fletcher Workshop")
        fletcher_layout = QVBoxLayout()
        fletcher_layout.addWidget(arrow_button)
        fletcher_group.setLayout(fletcher_layout)

        flight_button = QPushButton("Flight Archery")
        flight_button.clicked.connect(self.flight_window.show)

        target_button = QPushButton("Target & Shooting Simulator")
        target_button.clicked.connect(self._open_target_window)
        shooting_group = QGroupBox("Shooting Range")
        shooting_layout = QVBoxLayout()
        shooting_layout.addWidget(target_button)
        shooting_layout.addWidget(flight_button)
        shooting_group.setLayout(shooting_layout)

        layout = QVBoxLayout()
        layout.addWidget(bowyer_group)
        layout.addWidget(fletcher_group)
        layout.addWidget(shooting_group)
        layout.addStretch()

        central_widget = QWidget()
        central_widget.setLayout(layout)
        self.setCentralWidget(central_widget)

    def _open_bow_tillering(self):
        self.bow_tillering_window.recalculate_all()
        self.bow_tillering_window.show()
        self.bow_tillering_window.raise_()
        self.bow_tillering_window.activateWindow()

    def _save_bow_to_library(self):
        self._open_bow_tillering()
        self.bow_tillering_window._save_bow_design()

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