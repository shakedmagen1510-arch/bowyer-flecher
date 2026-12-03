import sys

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arrow_dimensions import (
    ArrowDimensionsWindow,
    create_default_arrow_configuration,
)
from bow_geometry import BowGeometryWindow
from bow_tillering import BowTilleringWindow
from flight_archery import FlightArcheryWindow
from gallery_window import GalleryWindow
from target_dimensions import MAX_SHOTS, TargetShootingWindow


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

        self.default_arrow_data = create_default_arrow_configuration()
        self.arrow_window = ArrowDimensionsWindow()
        self.active_bow_record = None
        self.active_arrow_record = None
        self.gallery_window = None
        self.flight_window = FlightArcheryWindow(arrow_window=self.arrow_window)
        self.target_window = TargetShootingWindow(
            arrow_window=self.arrow_window,
            arrow_data=self.default_arrow_data,
        )
        self.target_window.bow_select_combo.currentIndexChanged.connect(
            self._sync_active_equipment_from_target
        )
        self.target_window.arrow_select_combo.currentIndexChanged.connect(
            self._sync_active_equipment_from_target
        )
        self._sync_active_equipment_from_target()
        self.arrow_window.set_target_window(self.target_window)
        self.bow_tillering_window.set_target_window(self.target_window)

        geometry_button = QPushButton("1. Bow Builder & Tuning")
        geometry_button.clicked.connect(self._open_bow_builder)

        arrow_button = QPushButton("2. Arrow Builder & Bow-Arrow Matcher")
        arrow_button.clicked.connect(self._open_arrow_builder)

        target_button = QPushButton("3. Shooting Range")
        target_button.clicked.connect(self._open_target_window)

        gallery_button = QPushButton("4. Arsenal Gallery")
        gallery_button.clicked.connect(self._open_gallery_window)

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
        layout.addWidget(gallery_button)
        layout.addWidget(flight_button)
        layout.addStretch()

        central_widget = QWidget()
        central_widget.setLayout(layout)
        self.setCentralWidget(central_widget)
        self.setMinimumSize(420, 300)

    def _open_target_window(self):
        self.target_window.reload_gear_libraries()
        self._sync_active_equipment_from_target()
        self.target_window.show()
        self.target_window.raise_()
        self.target_window.activateWindow()

    def _open_bow_builder(self):
        self.bow_tillering_window.start_new_bow_design()
        self.bow_geometry_window.show()
        self.bow_geometry_window.raise_()
        self.bow_geometry_window.activateWindow()

    def _open_arrow_builder(self):
        self.arrow_window.start_new_arrow_design()
        self.arrow_window.show()
        self.arrow_window.raise_()
        self.arrow_window.activateWindow()

    def _open_gallery_window(self):
        if self.gallery_window is None:
            self.gallery_window = GalleryWindow(
                on_pair_selected=self._on_gallery_pair_selected,
                on_edit_bow=self._on_gallery_edit_bow,
                on_edit_arrow=self._on_gallery_edit_arrow,
                parent=self,
            )
        else:
            self.gallery_window.reload_bows()
            self.gallery_window.reload_arrows()
        self.gallery_window.reload_combinations()
        self.gallery_window.set_active_equipment(
            self.active_bow_record,
            self.active_arrow_record,
        )
        self.gallery_window.show()
        self.gallery_window.raise_()
        self.gallery_window.activateWindow()

    def _on_gallery_edit_bow(self, bow_record):
        self.gallery_window.accept()
        self.bow_geometry_window.load_saved_bow_record(
            bow_record, edit_mode=True
        )
        self.bow_geometry_window.show()
        self.bow_geometry_window.raise_()
        self.bow_geometry_window.activateWindow()
        self.bow_tillering_window.show()
        self.bow_tillering_window.raise_()
        self.bow_tillering_window.activateWindow()

    def _on_gallery_edit_arrow(self, arrow_record):
        self.gallery_window.accept()
        self.arrow_window.begin_edit_arrow_record(arrow_record)
        self.arrow_window.show()
        self.arrow_window.raise_()
        self.arrow_window.activateWindow()

    def _on_gallery_pair_selected(self, bow_record, arrow_record):
        shots_fired = len(self.target_window.shot_history)
        if 0 < shots_fired < MAX_SHOTS:
            QMessageBox.information(
                self,
                "Finish the Current Round",
                "Complete the current shooting round before changing equipment.",
            )
            return

        self.target_window.reload_gear_libraries()
        if not self.target_window.select_saved_bow(bow_record):
            QMessageBox.warning(
                self,
                "Bow Could Not Be Loaded",
                "The bow in this combination is no longer available.",
            )
            return
        if not self.target_window.select_saved_arrow(arrow_record):
            QMessageBox.warning(
                self,
                "Arrow Could Not Be Loaded",
                "The arrow in this combination is no longer available.",
            )
            return

        self.bow_geometry_window.load_saved_bow_record(bow_record)
        self.arrow_window.load_arrow_record(arrow_record)
        self.active_bow_record = dict(bow_record)
        self.active_arrow_record = dict(arrow_record)
        self._sync_active_equipment_from_target()
        self.gallery_window.set_active_equipment(
            self.active_bow_record,
            self.active_arrow_record,
        )
        self.gallery_window.accept()
        self.target_window.show()
        self.target_window.raise_()
        self.target_window.activateWindow()

    def _sync_active_equipment_from_target(self, *_):
        bow_record = self.target_window._selected_bow_record()
        arrow_record = self.target_window._selected_arrow_record()
        self.active_bow_record = (
            dict(bow_record) if isinstance(bow_record, dict) else None
        )
        self.active_arrow_record = (
            dict(arrow_record) if isinstance(arrow_record, dict) else None
        )
        if self.gallery_window is not None:
            self.gallery_window.set_active_equipment(
                self.active_bow_record,
                self.active_arrow_record,
            )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())