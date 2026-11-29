"""
arrow_dimensions.py
Arrow geometry, fletching sizes, total arrow weight, and drag coefficient (Cd) calculation.
"""

import math
import json
from pathlib import Path
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from arrow_material import ARROW_MATERIALS, get_arrow_material
from flight_archery import calculate_static_spine

GRAINS_PER_GRAM = 15.4323584
SAVED_ARROWS_FILE = Path("saved_arrows.json")

# טווחי קוטר (מ"מ) ועובי דופן ברירת מחדל (מ"מ) לפי חומר
MATERIAL_GEOMETRY_LIMITS = {
    "Cedar": {"min_od": 6.0, "max_od": 12.0, "default_od": 8.0, "default_wall": None},
    "Bamboo": {"min_od": 6.0, "max_od": 9.0, "default_od": 8.0, "default_wall": 2.0},
    "Fiberglass": {"min_od": 5.0, "max_od": 9.0, "default_od": 7.0, "default_wall": 1.2},
    "Carbon": {"min_od": 5.0, "max_od": 9.0, "default_od": 6.5, "default_wall": 0.8},
}

# 5 מידות סטנדרטיות של סנפירים/נוצות (עבור סט של 3 נוצות)
FLETCHING_SIZES = {
    "XS": {
        "label": 'XS (3.0" × 0.45" - Target)',
        "length_in": 3.0,
        "height_in": 0.45,
        "weight_grains": 7.5,
        "base_fletch_cd": 0.50,
    },
    "S": {
        "label": 'S (3.5" × 0.55" - Field)',
        "length_in": 3.5,
        "height_in": 0.55,
        "weight_grains": 10.5,
        "base_fletch_cd": 0.70,
    },
    "M": {
        "label": 'M (4.5" × 0.65" - Standard)',
        "length_in": 4.5,
        "height_in": 0.65,
        "weight_grains": 14.0,
        "base_fletch_cd": 1.00,
    },
    "L": {
        "label": 'L (5.0" × 0.80" - Heavy)',
        "length_in": 5.0,
        "height_in": 0.80,
        "weight_grains": 18.0,
        "base_fletch_cd": 1.35,
    },
    "XL": {
        "label": 'XL (6.0" × 1.00" - Flu-Flu)',
        "length_in": 6.0,
        "height_in": 1.00,
        "weight_grains": 24.0,
        "base_fletch_cd": 1.90,
    },
}


def calculate_arrow_properties(
    material_key: str,
    length_cm: float,
    outer_diameter_mm: float,
    wall_thickness_mm: float | None,
    point_weight_grains: float,
    fletch_key: str,
) -> dict:
    """
    Calculate total arrow weight (shaft + point + fletching) and aerodynamic
    drag parameters (Cd and frontal reference area) for the trajectory ODE.
    """
    material = get_arrow_material(material_key)
    fletch = FLETCHING_SIZES[fletch_key]
    density = material["density_kg_m3"]

    d_out_m = outer_diameter_mm / 1000.0
    length_m = length_cm / 100.0

    if material["structure"] == "Solid" or wall_thickness_mm is None:
        d_in_m = 0.0
    else:
        max_wall = outer_diameter_mm / 2.0
        effective_wall = min(wall_thickness_mm, max_wall)
        d_in_m = (outer_diameter_mm - 2.0 * effective_wall) / 1000.0

    # 1. חישוב מסת מוט, ראש וסנפירים
    cross_area_m2 = (math.pi / 4.0) * (d_out_m**2 - d_in_m**2)
    volume_m3 = cross_area_m2 * length_m

    shaft_mass_g = density * volume_m3 * 1000.0
    shaft_mass_grains = shaft_mass_g * GRAINS_PER_GRAM

    fletch_mass_grains = fletch["weight_grains"]
    total_mass_grains = shaft_mass_grains + point_weight_grains + fletch_mass_grains
    total_mass_g = total_mass_grains / GRAINS_PER_GRAM
    total_mass_kg = total_mass_g / 1000.0

    length_inches = length_cm / 2.54
    gpi = shaft_mass_grains / length_inches

    # 2. חישוב מקדם גרר אווירודינמי (Cd) ושטח חתך ייחוס (A_ref)
    # שטח חתך קדמי של החץ (לשימוש במשוואה: F_d = 0.5 * rho * Cd * A_ref * v^2)
    frontal_area_m2 = (math.pi / 4.0) * (d_out_m**2)

    # גרר בסיסי של ראש + חיכוך שטחי לאורך המוט (תלות קלה ביחס אורך/קוטר)
    fineness_ratio = length_m / d_out_m
    cd_shaft_and_point = 0.25 + 0.006 * fineness_ratio

    # תרומת הסנפירים (ליניארית לגודל הסנפירים, מנורמלת יחסית לקוטר סטנדרטי של 8 מ"מ)
    diameter_scale = (8.0 / outer_diameter_mm) ** 2
    cd_fletching = fletch["base_fletch_cd"] * diameter_scale

    cd_total = cd_shaft_and_point + cd_fletching

    return {
        "shaft_mass_g": shaft_mass_g,
        "shaft_mass_grains": shaft_mass_grains,
        "fletch_mass_grains": fletch_mass_grains,
        "total_mass_g": total_mass_g,
        "total_mass_grains": total_mass_grains,
        "total_mass_kg": total_mass_kg,
        "gpi": gpi,
        "frontal_area_m2": frontal_area_m2,
        "cd_total": cd_total,
    }


class ArrowDimensionsWindow(QWidget):
    def __init__(self, target_window=None):
        super().__init__()
        self.setWindowTitle("Arrow Dimensions, Fletching & Drag")
        self.setMinimumWidth(400)
        self.target_window = None
        self.editing_locked = False

        # 1. בחירת חומר
        self.material_combo = QComboBox()
        self.material_combo.addItems(list(ARROW_MATERIALS.keys()))

        # 2. אורך החץ (55 עד 95 ס"מ)
        self.length_spin = QDoubleSpinBox()
        self.length_spin.setRange(55.0, 95.0)
        self.length_spin.setSingleStep(0.5)
        self.length_spin.setValue(76.0)
        self.length_spin.setSuffix(" cm")

        # 3. קוטר חיצוני
        self.od_spin = QDoubleSpinBox()
        self.od_spin.setSingleStep(0.1)
        self.od_spin.setSuffix(" mm")

        # 4. עובי דופן
        self.wall_spin = QDoubleSpinBox()
        self.wall_spin.setSingleStep(0.1)
        self.wall_spin.setSuffix(" mm")

        # 5. משקל ראש (75 עד 250 גריין)
        self.point_spin = QDoubleSpinBox()
        self.point_spin.setRange(75.0, 250.0)
        self.point_spin.setSingleStep(5.0)
        self.point_spin.setValue(125.0)
        self.point_spin.setSuffix(" gr")

        # 6. גודל סנפירים (XS, S, M, L, XL)
        self.fletch_combo = QComboBox()
        for key, data in FLETCHING_SIZES.items():
            self.fletch_combo.addItem(data["label"], userData=key)
        self.fletch_combo.setCurrentIndex(2)  # ברירת מחדל: M

        # תוויות פלט
        self.structure_label = QLabel()
        self.fletch_dims_label = QLabel()
        self.shaft_weight_label = QLabel()
        self.gpi_label = QLabel()
        self.total_weight_label = QLabel()
        self.cd_label = QLabel()

        form = QFormLayout()
        form.addRow("Shaft Material:", self.material_combo)
        form.addRow("Structure:", self.structure_label)
        form.addRow("Arrow Length:", self.length_spin)
        form.addRow("Outer Diameter:", self.od_spin)
        form.addRow("Wall Thickness:", self.wall_spin)
        form.addRow("Point Weight:", self.point_spin)
        form.addRow("Fletching Size:", self.fletch_combo)
        form.addRow("Fletching Specs:", self.fletch_dims_label)
        form.addRow("Shaft Mass:", self.shaft_weight_label)
        form.addRow("Shaft GPI:", self.gpi_label)
        form.addRow("Total Arrow Weight:", self.total_weight_label)
        form.addRow("Drag Coefficient (Cd):", self.cd_label)

        layout = QVBoxLayout()
        layout.addLayout(form)
        self.save_arrow_button = QPushButton("Save Arrow to Library...")
        self.save_arrow_button.clicked.connect(self._save_arrow_to_library)
        layout.addWidget(self.save_arrow_button)
        self.confirm_target_button = QPushButton(
            "Confirm Arrow & Open Target Shooting"
        )
        self.confirm_target_button.clicked.connect(self._open_target_shooting)
        layout.addWidget(self.confirm_target_button)
        self.setLayout(layout)
        self.set_target_window(target_window)

        # חיבור אירועים
        self.material_combo.currentTextChanged.connect(self._on_material_changed)
        self.length_spin.valueChanged.connect(self._update_calculations)
        self.od_spin.valueChanged.connect(self._on_od_changed)
        self.wall_spin.valueChanged.connect(self._update_calculations)
        self.point_spin.valueChanged.connect(self._update_calculations)
        self.fletch_combo.currentIndexChanged.connect(self._update_calculations)

        # אתחול ראשוני
        self._on_material_changed(self.material_combo.currentText())

    def set_target_window(self, target_window):
        self.target_window = target_window
        self.confirm_target_button.setEnabled(
            target_window is not None and not self.editing_locked
        )

    def set_editing_locked(self, locked: bool):
        self.editing_locked = locked
        for control in (
            self.material_combo,
            self.length_spin,
            self.od_spin,
            self.point_spin,
            self.fletch_combo,
        ):
            control.setEnabled(not locked)

        material = get_arrow_material(self.material_combo.currentText())
        self.wall_spin.setEnabled(
            not locked and material["structure"] != "Solid"
        )
        self.confirm_target_button.setEnabled(
            self.target_window is not None and not locked
        )

    def _open_target_shooting(self):
        if self.target_window is not None:
            if hasattr(self.target_window, "reload_gear_libraries"):
                self.target_window.reload_gear_libraries()
            self.target_window.show()
            self.target_window.raise_()
            self.target_window.activateWindow()

    def _save_arrow_to_library(self):
        state = self.get_current_arrow_state()
        material_key = self.material_combo.currentText()
        material = get_arrow_material(material_key)
        wall = None if material["structure"] == "Solid" else self.wall_spin.value()
        fletch_key = self.fletch_combo.currentData()
        spine = calculate_static_spine(
            material_key=material_key,
            outer_diameter_mm=self.od_spin.value(),
            wall_thickness_mm=wall,
        )["static_spine"]
        default_name = f"{material_key} {spine:.0f} spine arrow"
        name, accepted = QInputDialog.getText(
            self,
            "Save Arrow to Library",
            "Enter a name for this arrow:",
            text=default_name,
        )
        if not accepted or not name.strip():
            return

        fletch = FLETCHING_SIZES[fletch_key]
        arrow_record = {
            "name": name.strip(),
            "spine": spine,
            "static_spine": spine,
            "total_weight_g": state["total_mass_g"],
            "total_weight_grains": state["total_mass_grains"],
            "total_mass_g": state["total_mass_g"],
            "total_mass_grains": state["total_mass_grains"],
            "total_mass_kg": state["total_mass_kg"],
            "point_weight_grains": self.point_spin.value(),
            "shaft_length_cm": self.length_spin.value(),
            "length_cm": self.length_spin.value(),
            "shaft_diameter_mm": self.od_spin.value(),
            "outer_diameter_mm": self.od_spin.value(),
            "material_key": material_key,
            "wall_thickness_mm": wall,
            "fletching_type": fletch_key,
            "fletch_key": fletch_key,
            "fletching_label": fletch["label"],
            "fletching_length_in": fletch["length_in"],
            "fletching_height_in": fletch["height_in"],
            "fletching_weight_grains": fletch["weight_grains"],
            "fletch_cd": fletch["base_fletch_cd"],
            "cd_total": state["cd_total"],
            "frontal_area_m2": state["frontal_area_m2"],
            "shaft_mass_g": state["shaft_mass_g"],
            "shaft_mass_grains": state["shaft_mass_grains"],
            "gpi": state["gpi"],
        }

        existing = []
        if SAVED_ARROWS_FILE.exists():
            try:
                existing = json.loads(
                    SAVED_ARROWS_FILE.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError) as exc:
                QMessageBox.critical(
                    self,
                    "Could Not Save Arrow",
                    f"Could not read the arrow library:\n{exc}",
                )
                return
        if not isinstance(existing, list):
            QMessageBox.critical(
                self,
                "Could Not Save Arrow",
                "The arrow library must contain a JSON list.",
            )
            return
        if any(not isinstance(record, dict) for record in existing):
            QMessageBox.critical(
                self,
                "Could Not Save Arrow",
                "The arrow library contains an invalid record.",
            )
            return

        existing = [record for record in existing if record.get("name") != name.strip()]
        existing.append(arrow_record)
        try:
            SAVED_ARROWS_FILE.write_text(
                json.dumps(existing, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Could Not Save Arrow",
                f"Could not write the arrow library:\n{exc}",
            )
            return

        if (
            self.target_window is not None
            and hasattr(self.target_window, "reload_gear_libraries")
        ):
            self.target_window.reload_gear_libraries()
        QMessageBox.information(
            self,
            "Arrow Saved",
            f"Saved '{arrow_record['name']}' to {SAVED_ARROWS_FILE}.",
        )

    def _on_material_changed(self, material_key: str):
        limits = MATERIAL_GEOMETRY_LIMITS[material_key]
        material = get_arrow_material(material_key)

        self.od_spin.blockSignals(True)
        self.od_spin.setRange(limits["min_od"], limits["max_od"])
        self.od_spin.setValue(limits["default_od"])
        self.od_spin.blockSignals(False)

        self.wall_spin.blockSignals(True)
        if material["structure"] == "Solid":
            self.wall_spin.setEnabled(False)
            self.wall_spin.setRange(0.0, limits["max_od"] / 2.0)
            self.wall_spin.setValue(limits["default_od"] / 2.0)
        else:
            self.wall_spin.setEnabled(True)
            self.wall_spin.setRange(0.3, (limits["default_od"] / 2.0) - 0.1)
            self.wall_spin.setValue(limits["default_wall"])
        self.wall_spin.blockSignals(False)

        self._update_calculations()

    def _on_od_changed(self, new_od: float):
        material_key = self.material_combo.currentText()
        material = get_arrow_material(material_key)

        self.wall_spin.blockSignals(True)
        if material["structure"] == "Solid":
            self.wall_spin.setRange(0.0, new_od / 2.0)
            self.wall_spin.setValue(new_od / 2.0)
        else:
            self.wall_spin.setRange(0.3, (new_od / 2.0) - 0.1)
        self.wall_spin.blockSignals(False)

        self._update_calculations()

    def _update_calculations(self):
        material_key = self.material_combo.currentText()
        material = get_arrow_material(material_key)
        wall = None if material["structure"] == "Solid" else self.wall_spin.value()
        fletch_key = self.fletch_combo.currentData()
        fletch = FLETCHING_SIZES[fletch_key]

        res = calculate_arrow_properties(
            material_key=material_key,
            length_cm=self.length_spin.value(),
            outer_diameter_mm=self.od_spin.value(),
            wall_thickness_mm=wall,
            point_weight_grains=self.point_spin.value(),
            fletch_key=fletch_key,
        )

        self.structure_label.setText(material["structure"])
        self.fletch_dims_label.setText(
            f'{fletch["length_in"]}" L × {fletch["height_in"]}" H  ({fletch["weight_grains"]} gr)'
        )
        self.shaft_weight_label.setText(
            f"{res['shaft_mass_g']:.2f} g  ({res['shaft_mass_grains']:.1f} gr)"
        )
        self.gpi_label.setText(f"{res['gpi']:.2f} gr/in")
        self.total_weight_label.setText(
            f"<b>{res['total_mass_g']:.2f} g  ({res['total_mass_grains']:.1f} gr)</b>"
        )
        self.cd_label.setText(
            f"<b>{res['cd_total']:.2f}</b>  (A_ref = {res['frontal_area_m2']*1e6:.1f} mm²)"
        )

    def get_current_arrow_state(self) -> dict:
        """Return current arrow parameters so other windows (Flight/Target) can read them."""
        material_key = self.material_combo.currentText()
        material = get_arrow_material(material_key)
        wall = None if material["structure"] == "Solid" else self.wall_spin.value()
        return calculate_arrow_properties(
            material_key=material_key,
            length_cm=self.length_spin.value(),
            outer_diameter_mm=self.od_spin.value(),
            wall_thickness_mm=wall,
            point_weight_grains=self.point_spin.value(),
            fletch_key=self.fletch_combo.currentData(),
        )