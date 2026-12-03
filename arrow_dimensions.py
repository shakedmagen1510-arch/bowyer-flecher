"""
arrow_dimensions.py
Arrow geometry, fletching sizes, total arrow weight, and drag coefficient (Cd) calculation.
"""

import math
import json
import uuid
from pathlib import Path
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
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
    "Sitka Spruce": {"min_od": 6.0, "max_od": 12.0, "default_od": 8.0, "default_wall": None},
    "Ash": {"min_od": 6.0, "max_od": 12.0, "default_od": 8.0, "default_wall": None},
    "Birch": {"min_od": 6.0, "max_od": 12.0, "default_od": 8.0, "default_wall": None},
    "Oak": {"min_od": 6.0, "max_od": 12.0, "default_od": 8.0, "default_wall": None},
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


class ArrowPreviewCanvas(QWidget):
    """Proportional side-view preview of the currently configured arrow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(620, 175)
        self._arrow = None

    def set_arrow(
        self,
        shaft_length_cm,
        shaft_diameter_mm,
        fletching_length_cm,
        fletching_height_mm,
        point_weight_grains,
        material_key,
        fletching_type,
        static_spine,
        foc_percent,
        scale_reference_cm=None,
    ):
        self._arrow = {
            "shaft_length_cm": shaft_length_cm,
            "shaft_diameter_mm": shaft_diameter_mm,
            "fletching_length_cm": fletching_length_cm,
            "fletching_height_mm": fletching_height_mm,
            "point_weight_grains": point_weight_grains,
            "material_key": material_key,
            "fletching_type": fletching_type,
            "static_spine": static_spine,
            "foc_percent": foc_percent,
            "scale_reference_cm": scale_reference_cm,
        }
        self.update()

    @staticmethod
    def _point_length_mm(weight_grains):
        if weight_grains <= 175.0:
            return 14.0 + (max(70.0, weight_grains) - 70.0) * (20.0 / 105.0)
        return 34.0 + (min(weight_grains, 250.0) - 175.0) * (21.0 / 75.0)

    @staticmethod
    def _feather_colors(fletching_type):
        key = str(fletching_type or "").upper()
        if key == "XL" or "FLU" in key:
            return (QColor("#e53935"),)
        if key in {"S", "XS"} or "TARGET" in key:
            return (QColor("#f4c430"),)
        if key == "M":
            return QColor("#1e1e1e"), QColor("#6e472b")
        if key == "L":
            return QColor("#4e3219"), QColor("#b5835a")
        return QColor("#1e1e1e"), QColor("#f5f5f5")

    def _draw_feather(
        self, painter, x_start, x_end, center_y, height_px, radius_px, colors, upper
    ):
        sign = -1.0 if upper else 1.0
        root_y = center_y + sign * radius_px * 0.55
        feather_path = QPainterPath()
        feather_path.moveTo(x_start, root_y)
        feather_path.lineTo(
            x_start + (x_end - x_start) * 0.12,
            center_y + sign * height_px * 0.64,
        )
        feather_path.lineTo(
            x_start + (x_end - x_start) * 0.38,
            center_y + sign * height_px,
        )
        feather_path.lineTo(x_end, center_y + sign * height_px * 0.25)
        feather_path.lineTo(x_end, center_y + sign * radius_px * 0.3)
        feather_path.closeSubpath()

        painter.save()
        painter.setPen(QPen(QColor("#5d4037"), 0.8))
        painter.setBrush(QBrush(colors[0]))
        painter.drawPath(feather_path)
        if len(colors) > 1:
            painter.setClipPath(feather_path)
            bounds = feather_path.boundingRect()
            stripe_index = 0
            x = int(bounds.left() - bounds.height())
            while x < bounds.right() + bounds.height():
                painter.setPen(QPen(colors[(stripe_index + 1) % len(colors)], 2.2))
                painter.drawLine(
                    QPointF(x, bounds.bottom() + 2.0),
                    QPointF(x + bounds.height(), bounds.top() - 2.0),
                )
                stripe_index += 1
                x += 7
        painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#fbfcfd"))
        painter.setPen(QPen(QColor("#d6dde2"), 1.0))
        painter.drawRoundedRect(self.rect().adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0)
        if self._arrow is None:
            painter.setPen(QPen(QColor("#546e7a")))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Arrow preview")
            painter.end()
            return

        arrow = self._arrow
        shaft_length_mm = float(arrow["shaft_length_cm"]) * 10.0
        shaft_diameter_mm = float(arrow["shaft_diameter_mm"])
        fletch_length_mm = min(
            shaft_length_mm * 0.45,
            float(arrow["fletching_length_cm"]) * 10.0,
        )
        fletch_height_mm = float(arrow["fletching_height_mm"])
        point_weight = float(arrow["point_weight_grains"])
        point_length_mm = self._point_length_mm(point_weight)
        point_width_mm = shaft_diameter_mm

        if point_weight > 175.0:
            point_width_mm += (min(point_weight, 250.0) - 175.0) * 0.20

        total_length_mm = shaft_length_mm + point_length_mm
        scale_reference_cm = arrow.get("scale_reference_cm")
        is_gallery_scale = scale_reference_cm is not None
        margin_x = 32.0 if is_gallery_scale else 28.0
        axis_y = min(64.0, self.height() * 0.34 if is_gallery_scale else self.height() * 0.38)
        ruler_y = self.height() - (62.0 if is_gallery_scale else 42.0)
        vertical_extent_mm = max(
            fletch_height_mm,
            point_width_mm / 2.0,
            shaft_diameter_mm / 2.0,
        )
        scale_length_mm = (
            max(float(scale_reference_cm) * 10.0, total_length_mm)
            if is_gallery_scale
            else total_length_mm
        )
        scale_x = (self.width() - 2.0 * margin_x) / scale_length_mm
        scale_y = max(1.0, (ruler_y - axis_y - 18.0) / vertical_extent_mm)
        scale = min(scale_x, scale_y)
        shaft_start_x = margin_x
        shaft_end_x = shaft_start_x + shaft_length_mm * scale
        point_tip_x = shaft_end_x + point_length_mm * scale
        center = axis_y
        shaft_radius = max(0.8, shaft_diameter_mm * scale / 2.0)
        if is_gallery_scale:
            painter.setPen(QPen(QColor("#546e7a")))
            painter.drawText(
                QRectF(margin_x, 3.0, self.width() - 2.0 * margin_x, 17.0),
                Qt.AlignmentFlag.AlignCenter,
                "Proportional scale: 0–90 cm / 35.4 in",
            )

        material_key = str(arrow["material_key"])
        if "carbon" in material_key.lower():
            shaft_color = QColor("#1b1e23")
        elif "fiberglass" in material_key.lower():
            shaft_color = QColor("#8a929a")
        elif "bamboo" in material_key.lower():
            shaft_color = QColor("#5c3a21")
        else:
            shaft_color = QColor("#c89666")

        shaft_rect = QRectF(
            shaft_start_x,
            center - shaft_radius,
            shaft_end_x - shaft_start_x,
            shaft_radius * 2.0,
        )
        painter.setPen(QPen(QColor("#343a40"), 0.8))
        painter.setBrush(QBrush(shaft_color))
        painter.drawRoundedRect(shaft_rect, shaft_radius, shaft_radius)
        if "carbon" in material_key.lower():
            painter.save()
            painter.setClipRect(shaft_rect)
            for weave_x in range(
                int(shaft_start_x - shaft_radius),
                int(shaft_end_x + shaft_radius),
                max(4, int(5.0 * scale)),
            ):
                painter.setPen(QPen(QColor("#737981"), max(0.5, shaft_radius * 0.2)))
                painter.drawLine(
                    QPointF(weave_x, center + shaft_radius),
                    QPointF(weave_x + shaft_radius * 2.0, center - shaft_radius),
                )
                painter.setPen(QPen(QColor("#111418"), max(0.5, shaft_radius * 0.2)))
                painter.drawLine(
                    QPointF(weave_x, center - shaft_radius),
                    QPointF(weave_x + shaft_radius * 2.0, center + shaft_radius),
                )
            painter.restore()
        elif "bamboo" in material_key.lower():
            painter.setPen(QPen(QColor("#392414"), max(1.0, shaft_radius * 0.35)))
            for node_cm in range(8, int(float(arrow["shaft_length_cm"])), 8):
                node_x = shaft_start_x + node_cm * 10.0 * scale
                painter.drawLine(
                    QPointF(node_x, center - shaft_radius),
                    QPointF(node_x, center + shaft_radius),
                )
                painter.setPen(QPen(QColor("#b9904d"), max(0.5, shaft_radius * 0.13)))
                painter.drawLine(
                    QPointF(node_x + 1.0, center - shaft_radius * 0.75),
                    QPointF(node_x + 1.0, center + shaft_radius * 0.75),
                )
                painter.setPen(QPen(QColor("#392414"), max(1.0, shaft_radius * 0.35)))
        elif "fiberglass" not in material_key.lower():
            painter.save()
            painter.setClipRect(shaft_rect)
            for grain_index, fraction in enumerate((0.25, 0.5, 0.74)):
                grain_color = (
                    QColor("#6f4528")
                    if grain_index != 1
                    else QColor("#f0d09a")
                )
                painter.setPen(QPen(grain_color, max(0.45, shaft_radius * 0.12)))
                grain_y = center - shaft_radius + shaft_radius * 2.0 * fraction
                painter.drawLine(
                    QPointF(shaft_start_x + 3.0 * scale, grain_y),
                    QPointF(shaft_end_x - 3.0 * scale, grain_y),
                )
            painter.restore()
        else:
            painter.setPen(QPen(QColor("#dce2e7"), max(0.6, shaft_radius * 0.18)))
            painter.drawLine(
                QPointF(shaft_start_x + 4.0 * scale, center - shaft_radius * 0.35),
                QPointF(shaft_end_x - 3.0 * scale, center - shaft_radius * 0.35),
            )

        fletch_start_x = shaft_start_x + 6.0 * scale
        fletch_end_x = min(shaft_end_x, fletch_start_x + fletch_length_mm * scale)
        if fletch_end_x > fletch_start_x:
            feather_height_px = fletch_height_mm * scale
            colors = self._feather_colors(arrow["fletching_type"])
            self._draw_feather(
                painter,
                fletch_start_x,
                fletch_end_x,
                center,
                feather_height_px,
                shaft_radius,
                colors,
                upper=True,
            )
            self._draw_feather(
                painter,
                fletch_start_x,
                fletch_end_x,
                center,
                feather_height_px,
                shaft_radius,
                colors,
                upper=False,
            )

        nock_width = 5.0 * scale
        nock_path = QPainterPath()
        nock_path.moveTo(shaft_start_x, center - shaft_radius * 1.15)
        nock_path.lineTo(shaft_start_x + nock_width, center - shaft_radius * 0.75)
        nock_path.lineTo(shaft_start_x + nock_width, center + shaft_radius * 0.75)
        nock_path.lineTo(shaft_start_x, center + shaft_radius * 1.15)
        nock_path.closeSubpath()
        painter.setPen(QPen(QColor("#455a64"), 0.8))
        painter.setBrush(QBrush(QColor("#dce3e8")))
        painter.drawPath(nock_path)

        point_fill = QColor("#cfd8dc")
        point_outline = QPen(QColor("#607d8b"), 1.2)
        painter.setPen(point_outline)
        painter.setBrush(QBrush(point_fill))
        if point_weight <= 175.0:
            point_polygon = QPolygonF(
                [
                    QPointF(shaft_end_x, center - shaft_radius),
                    QPointF(point_tip_x, center),
                    QPointF(shaft_end_x, center + shaft_radius),
                ]
            )
        else:
            flare_x = shaft_end_x + point_length_mm * scale * 0.38
            flare_half_width = point_width_mm * scale / 2.0
            point_polygon = QPolygonF(
                [
                    QPointF(shaft_end_x, center - shaft_radius),
                    QPointF(flare_x, center - flare_half_width),
                    QPointF(point_tip_x, center),
                    QPointF(flare_x, center + flare_half_width),
                    QPointF(shaft_end_x, center + shaft_radius),
                ]
            )
        painter.drawPolygon(point_polygon)
        painter.setPen(QPen(QColor("#ffffff"), 0.8))
        painter.drawLine(
            QPointF(shaft_end_x + 1.0 * scale, center - shaft_radius * 0.4),
            QPointF(point_tip_x - 2.0 * scale, center),
        )

        foc_percent = float(arrow["foc_percent"])
        static_spine = float(arrow["static_spine"])
        foc_x = shaft_start_x + shaft_length_mm * (0.5 + foc_percent / 100.0) * scale
        painter.setPen(QPen(QColor("#c62828"), 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(foc_x, center + shaft_radius + 1.0), QPointF(foc_x, ruler_y))
        painter.setPen(QPen(QColor("#c62828")))
        painter.setBrush(QBrush(QColor("#e53935")))
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(foc_x, ruler_y - 23.0),
                    QPointF(foc_x - 5.0, ruler_y - 15.0),
                    QPointF(foc_x + 5.0, ruler_y - 15.0),
                ]
            )
        )
        painter.drawText(
            QRectF(foc_x - 28.0, ruler_y - 15.0, 56.0, 15.0),
            Qt.AlignmentFlag.AlignCenter,
            "▲ FOC",
        )

        if is_gallery_scale:
            ruler_end_x = shaft_start_x + float(scale_reference_cm) * 10.0 * scale
            painter.setPen(QPen(QColor("#263238"), 1.1))
            painter.drawLine(QPointF(shaft_start_x, ruler_y), QPointF(ruler_end_x, ruler_y))
            for centimeter in range(int(float(scale_reference_cm)) + 1):
                tick_x = shaft_start_x + centimeter * 10.0 * scale
                tick_height = 14.0 if centimeter % 10 == 0 else (
                    9.0 if centimeter % 5 == 0 else 4.0
                )
                painter.setPen(QPen(QColor("#37474f"), 0.9 if centimeter % 5 == 0 else 0.6))
                painter.drawLine(
                    QPointF(tick_x, ruler_y - tick_height / 2.0),
                    QPointF(tick_x, ruler_y + tick_height / 2.0),
                )
                if centimeter % 10 == 0:
                    painter.setPen(QPen(QColor("#37474f")))
                    painter.drawText(
                        QRectF(tick_x - 18.0, ruler_y + 7.0, 36.0, 30.0),
                        Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                        f"{centimeter} cm\n{centimeter / 2.54:.1f} in",
                    )
        else:
            painter.setPen(QPen(QColor("#546e7a"), 1.0))
            painter.drawLine(QPointF(shaft_start_x, ruler_y), QPointF(point_tip_x, ruler_y))
            for endpoint_x, direction in ((shaft_start_x, 1.0), (point_tip_x, -1.0)):
                painter.drawLine(
                    QPointF(endpoint_x, ruler_y),
                    QPointF(endpoint_x + direction * 5.0, ruler_y - 3.0),
                )
                painter.drawLine(
                    QPointF(endpoint_x, ruler_y),
                    QPointF(endpoint_x + direction * 5.0, ruler_y + 3.0),
                )

        total_length_cm = total_length_mm / 10.0
        readout = (
            f"Total {total_length_cm:.1f} cm | Ø {shaft_diameter_mm:.1f} mm | "
            f"Spine {static_spine:.0f} | ▲ FOC {foc_percent:.1f}% | "
            f"Point {point_weight:.0f} gr"
        )
        painter.setPen(QPen(QColor("#37474f")))
        readout_rect = QRectF(
            8.0,
            ruler_y + (34.0 if is_gallery_scale else 5.0),
            self.width() - 16.0,
            27.0,
        )
        readout_font = painter.font()
        readout_width = QFontMetricsF(readout_font).horizontalAdvance(readout)
        if readout_width > readout_rect.width() and readout_font.pointSizeF() > 0.0:
            readout_font.setPointSizeF(
                max(
                    7.0,
                    readout_font.pointSizeF() * readout_rect.width() / readout_width,
                )
            )
            painter.setFont(readout_font)
        if not is_gallery_scale:
            painter.drawText(
                readout_rect,
                Qt.AlignmentFlag.AlignCenter,
                readout,
            )
        painter.end()


def calculate_arrow_properties(
    material_key: str,
    length_cm: float,
    outer_diameter_mm: float,
    wall_thickness_mm: float | None,
    point_weight_grains: float,
    fletch_key: str,
    fletching_length_in: float | None = None,
    fletching_height_in: float | None = None,
    helical_angle_deg: float = 0.0,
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

    fletch_length_in = (
        fletch["length_in"]
        if fletching_length_in is None
        else fletching_length_in
    )
    fletch_height_in = (
        fletch["height_in"]
        if fletching_height_in is None
        else fletching_height_in
    )
    fletch_area_ratio = (
        fletch_length_in * fletch_height_in
        / (fletch["length_in"] * fletch["height_in"])
    )
    fletch_mass_grains = fletch["weight_grains"] * fletch_area_ratio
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
    helix_drag_factor = math.sqrt(
        1.0 + math.tan(math.radians(helical_angle_deg)) ** 2
    )
    cd_fletching = (
        fletch["base_fletch_cd"]
        * diameter_scale
        * fletch_area_ratio
        * helix_drag_factor
    )

    cd_total = cd_shaft_and_point + cd_fletching

    return {
        "shaft_mass_g": shaft_mass_g,
        "shaft_mass_grains": shaft_mass_grains,
        "fletch_mass_grains": fletch_mass_grains,
        "fletch_mass_grains": fletch_mass_grains,
        "total_mass_g": total_mass_g,
        "total_mass_grains": total_mass_grains,
        "total_mass_kg": total_mass_kg,
        "gpi": gpi,
        "frontal_area_m2": frontal_area_m2,
        "fletch_cd": cd_fletching,
        "cd_total": cd_total,
    }


def calculate_dynamic_spine(
    static_spine: float,
    length_cm: float,
    point_weight_grains: float,
    fletch_cd: float,
    draw_length_in: float | None = None,
) -> tuple[float, float, float]:
    length_in = length_cm / 2.54
    if (
        not all(
            math.isfinite(value)
            for value in (static_spine, length_in, point_weight_grains, fletch_cd)
        )
        or static_spine <= 0.0
        or length_in <= 0.0
    ):
        raise ValueError(
            "Dynamic spine inputs must be finite, with positive spine and length."
        )

    draw_center = (
        28.0
        + 0.25 * max(0.0, length_in - 28.0)
        - 0.004 * (point_weight_grains - 125.0)
        + 0.4 * (fletch_cd - 1.0)
    )
    draw_max = max(18.0, min(36.0, length_in - 0.5))
    draw_center = max(16.0, min(draw_max, draw_center))
    draw_min = max(16.0, draw_center - 1.0)
    draw_max = max(draw_min, min(draw_max, draw_center + 1.0))
    if draw_length_in is None:
        draw_length_in = draw_center
    elif not math.isfinite(draw_length_in) or draw_length_in <= 0.0:
        raise ValueError("Draw length must be a positive finite value.")
    dynamic_spine = (
        static_spine
        * ((draw_length_in / 28.0) ** 2.0)
        * (1.0 + 0.0025 * (point_weight_grains - 125.0))
    )
    return dynamic_spine, draw_min, draw_max


def recalculate_arrow_record(record: dict) -> dict:
    """Rebuild saved-arrow derived values from its current geometry and components."""
    material_key = record["material_key"]
    material = get_arrow_material(material_key)
    length_cm = float(record.get("shaft_length_cm", record.get("length_cm")))
    outer_diameter_mm = float(
        record.get("shaft_diameter_mm", record.get("outer_diameter_mm"))
    )
    wall_thickness_mm = record.get("wall_thickness_mm")
    if material["structure"] == "Solid":
        wall_thickness_mm = None

    fletch_key = record.get("fletching_type", record.get("fletch_key", "M"))
    fletch = FLETCHING_SIZES[fletch_key]
    fletching_length_in = float(
        record.get("fletching_length_in", fletch["length_in"])
    )
    fletching_height_in = float(
        record.get("fletching_height_in", fletch["height_in"])
    )
    point_weight_grains = float(record["point_weight_grains"])
    properties = calculate_arrow_properties(
        material_key=material_key,
        length_cm=length_cm,
        outer_diameter_mm=outer_diameter_mm,
        wall_thickness_mm=wall_thickness_mm,
        point_weight_grains=point_weight_grains,
        fletch_key=fletch_key,
        fletching_length_in=fletching_length_in,
        fletching_height_in=fletching_height_in,
        helical_angle_deg=float(record.get("fletching_helix_angle_deg", 0.0)),
    )
    spine = calculate_static_spine(
        material_key=material_key,
        outer_diameter_mm=outer_diameter_mm,
        wall_thickness_mm=wall_thickness_mm,
    )
    length_in = length_cm / 2.54
    balance_from_nock_in = (
        properties["shaft_mass_grains"] * (length_in / 2.0)
        + point_weight_grains * length_in
        + properties["fletch_mass_grains"] * (fletching_length_in / 2.0)
    ) / properties["total_mass_grains"]
    foc_percent = (
        (balance_from_nock_in - length_in / 2.0) / length_in * 100.0
    )
    dynamic_spine, _, _ = calculate_dynamic_spine(
        static_spine=spine["static_spine"],
        length_cm=length_cm,
        point_weight_grains=point_weight_grains,
        fletch_cd=properties["fletch_cd"],
    )

    updated_record = dict(record)
    updated_record.update(
        {
            "ei_nm2": spine["ei_nm2"],
            "spine": spine["static_spine"],
            "static_spine": spine["static_spine"],
            "dynamic_spine": dynamic_spine,
            "total_weight_g": properties["total_mass_g"],
            "total_weight_grains": properties["total_mass_grains"],
            "total_mass_g": properties["total_mass_g"],
            "total_mass_grains": properties["total_mass_grains"],
            "total_mass_kg": properties["total_mass_kg"],
            "shaft_mass_g": properties["shaft_mass_g"],
            "shaft_mass_grains": properties["shaft_mass_grains"],
            "fletching_weight_grains": properties["fletch_mass_grains"],
            "foc_percent": foc_percent,
            "fletch_cd": properties["fletch_cd"],
            "cd_total": properties["cd_total"],
            "frontal_area_m2": properties["frontal_area_m2"],
            "gpi": properties["gpi"],
        }
    )
    return updated_record


def create_default_arrow_configuration() -> dict:
    """Build a complete default arrow record using the standard calculations."""
    material_key = "Cedar"
    length_cm = 76.0
    outer_diameter_mm = MATERIAL_GEOMETRY_LIMITS[material_key]["default_od"]
    wall_thickness_mm = None
    point_weight_grains = 125.0
    fletch_key = "M"
    fletching_length_in = FLETCHING_SIZES[fletch_key]["length_in"]
    fletching_height_in = FLETCHING_SIZES[fletch_key]["height_in"]
    properties = calculate_arrow_properties(
        material_key=material_key,
        length_cm=length_cm,
        outer_diameter_mm=outer_diameter_mm,
        wall_thickness_mm=wall_thickness_mm,
        point_weight_grains=point_weight_grains,
        fletch_key=fletch_key,
        fletching_length_in=fletching_length_in,
        fletching_height_in=fletching_height_in,
    )
    spine = calculate_static_spine(
        material_key=material_key,
        outer_diameter_mm=outer_diameter_mm,
        wall_thickness_mm=wall_thickness_mm,
    )["static_spine"]
    length_in = length_cm / 2.54
    foc_percent = (
        (
            properties["shaft_mass_grains"] * (length_in / 2.0)
            + point_weight_grains * length_in
            + properties["fletch_mass_grains"] * (fletching_length_in / 2.0)
        )
        / properties["total_mass_grains"]
        - length_in / 2.0
    ) / length_in * 100.0
    return {
        "name": "Default Arrow",
        "spine": spine,
        "static_spine": spine,
        "total_weight_g": properties["total_mass_g"],
        "total_weight_grains": properties["total_mass_grains"],
        "total_mass_g": properties["total_mass_g"],
        "total_mass_grains": properties["total_mass_grains"],
        "total_mass_kg": properties["total_mass_kg"],
        "point_weight_grains": point_weight_grains,
        "shaft_length_cm": length_cm,
        "length_cm": length_cm,
        "shaft_diameter_mm": outer_diameter_mm,
        "outer_diameter_mm": outer_diameter_mm,
        "material_key": material_key,
        "wall_thickness_mm": wall_thickness_mm,
        "fletching_type": fletch_key,
        "fletch_key": fletch_key,
        "fletching_label": FLETCHING_SIZES[fletch_key]["label"],
        "fletching_length_in": fletching_length_in,
        "fletching_height_in": fletching_height_in,
        "fletching_helix_angle_deg": 0.0,
        "fletching_weight_grains": properties["fletch_mass_grains"],
        "fletch_cd": properties["fletch_cd"],
        "cd_total": properties["cd_total"],
        "frontal_area_m2": properties["frontal_area_m2"],
        "shaft_mass_g": properties["shaft_mass_g"],
        "shaft_mass_grains": properties["shaft_mass_grains"],
        "gpi": properties["gpi"],
        "foc_percent": foc_percent,
    }


class ArrowDimensionsWindow(QWidget):
    def __init__(
        self,
        target_window=None,
        temporary_mode=False,
        on_temporary_arrow_updated=None,
    ):
        super().__init__()
        self.setWindowTitle("Arrow Builder & Bow-Arrow Matcher")
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowMinimizeButtonHint
        )
        self.target_window = None
        self.temporary_mode = temporary_mode
        self.on_temporary_arrow_updated = on_temporary_arrow_updated
        self.editing_arrow_name = None
        self.editing_arrow_id = None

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
        self.wall_na_label = QLabel("N/A (Solid Shaft)")
        wall_value_widget = QWidget()
        wall_value_layout = QHBoxLayout(wall_value_widget)
        wall_value_layout.setContentsMargins(0, 0, 0, 0)
        wall_value_layout.addWidget(self.wall_spin)
        wall_value_layout.addWidget(self.wall_na_label)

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
        self.fletch_length_spin = QDoubleSpinBox()
        self.fletch_length_spin.setRange(1.0, 8.0)
        self.fletch_length_spin.setSingleStep(0.1)
        self.fletch_length_spin.setSuffix(" in")
        self.fletch_height_spin = QDoubleSpinBox()
        self.fletch_height_spin.setRange(0.2, 2.0)
        self.fletch_height_spin.setSingleStep(0.05)
        self.fletch_height_spin.setSuffix(" in")
        self.helical_angle_spin = QDoubleSpinBox()
        self.helical_angle_spin.setRange(-15.0, 15.0)
        self.helical_angle_spin.setSingleStep(0.5)
        self.helical_angle_spin.setSuffix("°")

        # תוויות פלט
        self.structure_label = QLabel()
        self.fletch_dims_label = QLabel()
        self.shaft_weight_label = QLabel()
        self.gpi_label = QLabel()
        self.total_weight_label = QLabel()
        self.cd_label = QLabel()
        self.foc_label = QLabel()
        self.spine_label = QLabel()
        self.spine_label.setWordWrap(True)
        self.arrow_preview = ArrowPreviewCanvas()

        form = QFormLayout()
        form.addRow("Shaft Material:", self.material_combo)
        form.addRow("Structure:", self.structure_label)
        form.addRow("Arrow Length:", self.length_spin)
        form.addRow("Outer Diameter:", self.od_spin)
        form.addRow("Wall Thickness:", wall_value_widget)
        form.addRow("Point Weight:", self.point_spin)
        form.addRow("Fletching Size:", self.fletch_combo)
        form.addRow("Fletching Length:", self.fletch_length_spin)
        form.addRow("Fletching Height:", self.fletch_height_spin)
        form.addRow("Helical Angle:", self.helical_angle_spin)
        form.addRow("Fletching Specs:", self.fletch_dims_label)
        form.addRow("Shaft Mass:", self.shaft_weight_label)
        form.addRow("Shaft GPI:", self.gpi_label)
        form.addRow("Total Arrow Weight:", self.total_weight_label)
        form.addRow("Front of Center (FOC):", self.foc_label)
        form.addRow("Drag Coefficient (Cd):", self.cd_label)
        form.addRow("Spine:", self.spine_label)

        layout = QVBoxLayout()
        layout.setContentsMargins(16, 12, 16, 12)
        layout.addWidget(self.arrow_preview)
        layout.addLayout(form)
        self.matching_group = QGroupBox(
            "Bow-Arrow Compatibility & Matching Analyzer"
        )
        matching_layout = QVBoxLayout()
        self.gpp_match_label = QLabel()
        self.gpp_match_label.setWordWrap(True)
        self.spine_match_label = QLabel()
        self.spine_match_label.setWordWrap(True)
        matching_layout.addWidget(self.gpp_match_label)
        matching_layout.addWidget(self.spine_match_label)
        self.matching_group.setLayout(matching_layout)
        layout.addWidget(self.matching_group)

        content_widget = QWidget()
        content_widget.setLayout(layout)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setWidget(content_widget)

        window_layout = QVBoxLayout()
        window_layout.addWidget(scroll_area, 1)
        self.save_arrow_button = QPushButton("Save Arrow to Library...")
        self.save_arrow_button.clicked.connect(self._save_arrow_to_library)
        self.save_arrow_button.setVisible(not temporary_mode)
        window_layout.addWidget(self.save_arrow_button)
        self.use_temporary_arrow_button = QPushButton(
            "Use Temporary Arrow & Return"
        )
        self.use_temporary_arrow_button.clicked.connect(
            self._apply_temporary_arrow
        )
        self.use_temporary_arrow_button.setVisible(temporary_mode)
        window_layout.addWidget(self.use_temporary_arrow_button)
        self.confirm_target_button = QPushButton(
            "Confirm Arrow & Open Target Shooting"
        )
        self.confirm_target_button.clicked.connect(self._open_target_shooting)
        self.confirm_target_button.setVisible(not temporary_mode)
        window_layout.addWidget(self.confirm_target_button)
        self.setLayout(window_layout)
        self.setMinimumSize(680, 520)
        self.resize(820, 720)
        self.set_target_window(target_window)
        self._position_on_primary_screen()

        # חיבור אירועים
        self.material_combo.currentTextChanged.connect(self._on_material_changed)
        self.length_spin.valueChanged.connect(self._update_calculations)
        self.od_spin.valueChanged.connect(self._on_od_changed)
        self.wall_spin.valueChanged.connect(self._update_calculations)
        self.point_spin.valueChanged.connect(self._update_calculations)
        self.fletch_combo.currentIndexChanged.connect(self._on_fletch_changed)
        self.fletch_length_spin.valueChanged.connect(self._update_calculations)
        self.fletch_height_spin.valueChanged.connect(self._update_calculations)
        self.helical_angle_spin.valueChanged.connect(self._update_calculations)

        # אתחול ראשוני
        self._on_material_changed(self.material_combo.currentText())
        self._on_fletch_changed()

    def _position_on_primary_screen(self):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.center().x() - self.width() // 2
        y = max(
            available.top() + 24,
            available.center().y() - self.height() // 2,
        )
        x = max(available.left(), min(x, available.right() - self.width() + 1))
        y = max(
            available.top() + 24,
            min(y, available.bottom() - self.height() + 1),
        )
        self.move(x, y)

    def showEvent(self, event):
        for control in (
            self.material_combo,
            self.length_spin,
            self.od_spin,
            self.point_spin,
            self.fletch_combo,
            self.fletch_length_spin,
            self.fletch_height_spin,
            self.helical_angle_spin,
            self.confirm_target_button,
        ):
            control.setEnabled(True)
        self._position_on_primary_screen()
        super().showEvent(event)

    def set_target_window(self, target_window):
        self.target_window = target_window
        self.confirm_target_button.setEnabled(True)

    def _open_target_shooting(self):
        if self.target_window is not None:
            if hasattr(self.target_window, "reload_gear_libraries"):
                self.target_window.reload_gear_libraries()
            self.target_window.show()
            self.target_window.raise_()
            self.target_window.activateWindow()

    def _save_arrow_to_library(self):
        material_key = self.material_combo.currentText()
        material = get_arrow_material(material_key)
        wall = None if material["structure"] == "Solid" else self.wall_spin.value()
        spine = calculate_static_spine(
            material_key=material_key,
            outer_diameter_mm=self.od_spin.value(),
            wall_thickness_mm=wall,
        )["static_spine"]
        default_name = self.editing_arrow_name or (
            f"{material_key} {spine:.0f} spine arrow"
        )
        overwrite = False
        if self.editing_arrow_id is not None or self.editing_arrow_name is not None:
            save_choice = QMessageBox(self)
            save_choice.setWindowTitle("Save Arrow")
            save_choice.setText("Save changes to the edited arrow or create a copy?")
            overwrite_button = save_choice.addButton(
                "Save Changes (Overwrite)", QMessageBox.ButtonRole.AcceptRole
            )
            copy_button = save_choice.addButton(
                "Save as New Copy", QMessageBox.ButtonRole.ActionRole
            )
            save_choice.addButton(QMessageBox.StandardButton.Cancel)
            save_choice.exec()
            if save_choice.clickedButton() not in (overwrite_button, copy_button):
                return
            overwrite = save_choice.clickedButton() is overwrite_button

        name, accepted = QInputDialog.getText(
            self,
            "Save Arrow to Library",
            "Enter a name for this arrow:",
            text=(
                self.editing_arrow_name
                if overwrite and self.editing_arrow_name
                else (
                    f"{default_name} Copy"
                    if not overwrite and self.editing_arrow_name is not None
                    else default_name
                )
            ),
        )
        if not accepted or not name.strip():
            return

        arrow_record = self.get_current_arrow_record(name.strip())
        arrow_record["id"] = (
            self.editing_arrow_id
            if overwrite and self.editing_arrow_id
            else uuid.uuid4().hex
        )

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

        if not overwrite:
            existing_ids = {
                str(record["id"])
                for record in existing
                if record.get("id")
            }
            while arrow_record["id"] in existing_ids:
                arrow_record["id"] = uuid.uuid4().hex

        if overwrite:
            edit_index = next(
                (
                    index
                    for index, record in enumerate(existing)
                    if self.editing_arrow_id
                    and record.get("id") == self.editing_arrow_id
                ),
                None,
            )
            if (
                edit_index is None
                and self.editing_arrow_id is None
                and self.editing_arrow_name is not None
            ):
                edit_index = next(
                    (
                        index
                        for index, record in enumerate(existing)
                        if record.get("name") == self.editing_arrow_name
                    ),
                    None,
                )
            if edit_index is None:
                QMessageBox.warning(
                    self,
                    "Arrow Not Found",
                    "The arrow being edited is no longer in the library. "
                    "Choose Save as New Copy to keep this arrow.",
                )
                return
            arrow_record["id"] = (
                existing[edit_index].get("id") or uuid.uuid4().hex
            )
            existing[edit_index] = arrow_record
        else:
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

        if overwrite:
            self.editing_arrow_name = arrow_record["name"]
            self.editing_arrow_id = arrow_record["id"]
        else:
            self.editing_arrow_name = None
            self.editing_arrow_id = None
        self.save_arrow_button.setText("Save Arrow to Library...")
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
            self.wall_spin.setVisible(False)
            self.wall_na_label.setVisible(True)
            self.wall_spin.setRange(0.0, limits["max_od"] / 2.0)
            self.wall_spin.setValue(limits["default_od"] / 2.0)
        else:
            self.wall_spin.setEnabled(True)
            self.wall_spin.setVisible(True)
            self.wall_na_label.setVisible(False)
            self.wall_spin.setRange(0.3, (limits["default_od"] / 2.0) - 0.1)
            self.wall_spin.setValue(limits["default_wall"])
        self.wall_spin.blockSignals(False)

        self._update_calculations()

    def _on_fletch_changed(self, *_):
        fletch = FLETCHING_SIZES[self.fletch_combo.currentData()]
        self.fletch_length_spin.setValue(fletch["length_in"])
        self.fletch_height_spin.setValue(fletch["height_in"])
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

        res = calculate_arrow_properties(
            material_key=material_key,
            length_cm=self.length_spin.value(),
            outer_diameter_mm=self.od_spin.value(),
            wall_thickness_mm=wall,
            point_weight_grains=self.point_spin.value(),
            fletch_key=self.fletch_combo.currentData(),
            fletching_length_in=self.fletch_length_spin.value(),
            fletching_height_in=self.fletch_height_spin.value(),
            helical_angle_deg=self.helical_angle_spin.value(),
        )

        self.structure_label.setText(material["structure"])
        self.fletch_dims_label.setText(
            f'{self.fletch_length_spin.value():.1f}" L × '
            f'{self.fletch_height_spin.value():.2f}" H  '
            f'({res["fletch_mass_grains"]:.1f} gr)'
        )
        self.shaft_weight_label.setText(
            f"{res['shaft_mass_g']:.2f} g  ({res['shaft_mass_grains']:.1f} gr)"
        )
        self.gpi_label.setText(f"{res['gpi']:.2f} gr/in")
        self.total_weight_label.setText(
            f"<b>{res['total_mass_g']:.2f} g  ({res['total_mass_grains']:.1f} gr)</b>"
        )
        self.foc_label.setText(f"{self._calculate_foc_percent(res):.1f}%")
        self.cd_label.setText(
            f"<b>{res['cd_total']:.2f}</b>  (A_ref = {res['frontal_area_m2']*1e6:.1f} mm²)"
        )
        spine_result, dynamic_spine = self._update_matching_analyzer(res)
        self.spine_label.setText(
            f"Static: {spine_result['static_spine']:.0f} | "
            f"Dynamic: {dynamic_spine:.0f} "
            f"(EI = {spine_result['ei_nm2']:.3f} N·m²)"
        )
        self.arrow_preview.set_arrow(
            shaft_length_cm=self.length_spin.value(),
            shaft_diameter_mm=self.od_spin.value(),
            fletching_length_cm=self.fletch_length_spin.value() * 2.54,
            fletching_height_mm=self.fletch_height_spin.value() * 25.4,
            point_weight_grains=self.point_spin.value(),
            material_key=material_key,
            fletching_type=self.fletch_combo.currentData(),
            static_spine=spine_result["static_spine"],
            foc_percent=self._calculate_foc_percent(res),
        )

    def _calculate_foc_percent(self, state):
        length_in = self.length_spin.value() / 2.54
        point_grains = self.point_spin.value()
        shaft_grains = state["shaft_mass_grains"]
        fletch_grains = state["fletch_mass_grains"]
        total_grains = state["total_mass_grains"]
        balance_from_nock_in = (
            shaft_grains * (length_in / 2.0)
            + point_grains * length_in
            + fletch_grains * (self.fletch_length_spin.value() / 2.0)
        ) / total_grains
        return (balance_from_nock_in - length_in / 2.0) / length_in * 100.0

    def _update_matching_analyzer(self, state):
        total_grains = state["total_mass_grains"]
        minimum_lbs = total_grains / 13.0
        maximum_lbs = total_grains / 8.0
        self.gpp_match_label.setText(
            "Safe & Efficient Bow Weight (8–13 gr/lb): "
            f"{minimum_lbs:.1f} – {maximum_lbs:.1f} lbs"
        )

        material_key = self.material_combo.currentText()
        material = get_arrow_material(material_key)
        wall = None if material["structure"] == "Solid" else self.wall_spin.value()
        spine = calculate_static_spine(
            material_key=material_key,
            outer_diameter_mm=self.od_spin.value(),
            wall_thickness_mm=wall,
        )
        dynamic_spine, draw_min, draw_max = calculate_dynamic_spine(
            static_spine=spine["static_spine"],
            length_cm=self.length_spin.value(),
            point_weight_grains=self.point_spin.value(),
            fletch_cd=state["fletch_cd"],
        )
        matched_lbs = 22500.0 / max(1.0, dynamic_spine)
        self.spine_match_label.setText(
            f"Best Matched Bow Weight for Spine: {matched_lbs:.1f} lbs | "
            f'Optimal Draw Length: {draw_min:.1f}" – {draw_max:.1f}" '
            f"(arrow overhang, point weight & fletching stabilization included)"
        )
        return spine, dynamic_spine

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
            fletching_length_in=self.fletch_length_spin.value(),
            fletching_height_in=self.fletch_height_spin.value(),
            helical_angle_deg=self.helical_angle_spin.value(),
        )

    def get_current_arrow_record(self, name="Temporary Arrow") -> dict:
        state = self.get_current_arrow_state()
        material_key = self.material_combo.currentText()
        material = get_arrow_material(material_key)
        wall = None if material["structure"] == "Solid" else self.wall_spin.value()
        fletch_key = self.fletch_combo.currentData()
        fletch = FLETCHING_SIZES[fletch_key]
        spine = calculate_static_spine(
            material_key=material_key,
            outer_diameter_mm=self.od_spin.value(),
            wall_thickness_mm=wall,
        )["static_spine"]
        dynamic_spine, _, _ = calculate_dynamic_spine(
            static_spine=spine,
            length_cm=self.length_spin.value(),
            point_weight_grains=self.point_spin.value(),
            fletch_cd=state["fletch_cd"],
        )
        return {
            "name": name,
            "spine": spine,
            "static_spine": spine,
            "dynamic_spine": dynamic_spine,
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
            "fletching_length_in": self.fletch_length_spin.value(),
            "fletching_height_in": self.fletch_height_spin.value(),
            "fletching_helix_angle_deg": self.helical_angle_spin.value(),
            "fletching_weight_grains": state["fletch_mass_grains"],
            "fletch_cd": state["fletch_cd"],
            "cd_total": state["cd_total"],
            "frontal_area_m2": state["frontal_area_m2"],
            "shaft_mass_g": state["shaft_mass_g"],
            "shaft_mass_grains": state["shaft_mass_grains"],
            "gpi": state["gpi"],
            "foc_percent": self._calculate_foc_percent(state),
        }

    def load_arrow_record(self, record):
        self.editing_arrow_name = None
        self.editing_arrow_id = None
        self.save_arrow_button.setText("Save Arrow to Library...")
        self.material_combo.setCurrentText(record["material_key"])
        self.length_spin.setValue(
            float(record.get("shaft_length_cm", record.get("length_cm")))
        )
        self.od_spin.setValue(
            float(
                record.get(
                    "shaft_diameter_mm", record.get("outer_diameter_mm")
                )
            )
        )
        if record.get("wall_thickness_mm") is not None:
            self.wall_spin.setValue(float(record["wall_thickness_mm"]))
        self.point_spin.setValue(float(record["point_weight_grains"]))
        fletch_key = record.get("fletching_type", record.get("fletch_key", "M"))
        index = self.fletch_combo.findData(fletch_key)
        if index >= 0:
            self.fletch_combo.setCurrentIndex(index)
        self.fletch_length_spin.setValue(
            float(record.get("fletching_length_in", FLETCHING_SIZES[fletch_key]["length_in"]))
        )
        self.fletch_height_spin.setValue(
            float(record.get("fletching_height_in", FLETCHING_SIZES[fletch_key]["height_in"]))
        )
        self.helical_angle_spin.setValue(
            float(record.get("fletching_helix_angle_deg", 0.0))
        )

    def begin_edit_arrow_record(self, record):
        self.load_arrow_record(record)
        self.editing_arrow_name = str(record["name"])
        self.editing_arrow_id = record.get("id")
        self.save_arrow_button.setText("Save Arrow to Library...")

    def start_new_arrow_design(self):
        self.editing_arrow_name = None
        self.editing_arrow_id = None
        self.save_arrow_button.setText("Save Arrow to Library...")

    def _apply_temporary_arrow(self):
        if self.on_temporary_arrow_updated is None:
            return
        self.on_temporary_arrow_updated(
            self.get_current_arrow_record("Temporary Arrow")
        )
        self.hide()