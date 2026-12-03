import json
import math
import uuid
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRegion,
)
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arrow_dimensions import (
    ArrowPreviewCanvas,
    FLETCHING_SIZES,
    SAVED_ARROWS_FILE,
    calculate_arrow_properties,
    calculate_dynamic_spine,
    recalculate_arrow_record,
)
from arrow_material import ARROW_MATERIALS, get_arrow_material
from bow_geometry import (
    BOW_STYLES,
    build_bow_from_10cm_stations,
    compute_exact_cross_section,
    with_comanche_five_cm_station,
)
from bow_material import BOW_BACKINGS, BOW_BELLY_LAMINATES, BOW_MATERIALS
from bow_tillering import SAVED_BOWS_FILE
from flight_archery import (
    calculate_static_spine,
    compute_launch_velocity,
    evaluate_spine_and_centershot,
)
from test_bow_engine import simulate_full_draw_curve_fiber
from target_dimensions import saved_bow_arrow_energy

SAVED_COMBINATIONS_FILE = Path("saved_combinations.json")


class BowProfileCanvas(QWidget):
    def __init__(self, bow_model, brace_state, full_draw_state, draw_length_inches):
        super().__init__()
        self.setMinimumHeight(210)
        self.bow_model = bow_model
        self.brace_state = brace_state
        self.full_draw_state = full_draw_state
        self.draw_length_inches = draw_length_inches

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f8fafc"))

        panel_width = self.width() / 3.0
        for panel in (1, 2):
            x = panel * panel_width
            painter.setPen(QPen(QColor("#d9e1e8"), 1.0))
            painter.drawLine(QPointF(x, 8), QPointF(x, self.height() - 8))
        self._draw_front_profile(painter, QRectF(0, 0, panel_width, self.height()))
        self._draw_profile(
            painter,
            QRectF(panel_width, 0, panel_width, self.height()),
            self.brace_state,
            "Strung (Brace)",
        )
        self._draw_profile(
            painter,
            QRectF(panel_width * 2.0, 0, panel_width, self.height()),
            self.full_draw_state,
            f'Full Draw ({self.draw_length_inches:.1f}")',
        )
        painter.end()

    def _draw_front_profile(self, painter, bounds):
        stations = self.bow_model["stations"]
        half_length = self.bow_model["half_length_m"]
        chart = bounds.adjusted(6, 28, -6, -12)
        center_x = chart.center().x()
        center_y = chart.center().y()
        scale = min(
            (chart.height() - 8.0) / max(2.0 * half_length, 1e-6),
            (chart.width() - 10.0)
            / max(max(station["width_m"] for station in stations), 1e-6),
        )
        colors = self.bow_model.get("material_colors", {})
        back_color = QColor(colors.get("back_hex", "#b88856"))
        outline = (
            [
                QPointF(center_x + station["width_m"] * scale / 2.0,
                        center_y - station["x0_m"] * scale)
                for station in reversed(stations)
            ]
            + [
                QPointF(center_x + station["width_m"] * scale / 2.0,
                        center_y + station["x0_m"] * scale)
                for station in stations
            ]
            + [
                QPointF(center_x - station["width_m"] * scale / 2.0,
                        center_y + station["x0_m"] * scale)
                for station in reversed(stations)
            ]
            + [
                QPointF(center_x - station["width_m"] * scale / 2.0,
                        center_y - station["x0_m"] * scale)
                for station in stations
            ]
        )
        face_path = QPainterPath()
        face_path.addPolygon(QPolygonF(outline))
        face_path.closeSubpath()
        grain = QLinearGradient(
            center_x - chart.width() / 2.0,
            center_y,
            center_x + chart.width() / 2.0,
            center_y,
        )
        grain.setColorAt(0.0, back_color.lighter(108))
        grain.setColorAt(0.5, back_color)
        grain.setColorAt(1.0, back_color.darker(108))
        painter.setPen(QPen(QColor("#5d4037"), 0.8))
        painter.setBrush(QBrush(grain))
        painter.drawPath(face_path)
        painter.save()
        painter.setClipPath(face_path)
        painter.setPen(QPen(QColor(90, 62, 35, 40), 0.6))
        for offset in (-0.25, 0.0, 0.25):
            x_grain = center_x + offset * chart.width()
            painter.drawLine(
                QPointF(x_grain, chart.top()),
                QPointF(x_grain + 3.0, chart.bottom()),
            )
        backing = self.bow_model.get("backing_key", "")
        backing_color = {
            "Rawhide Backing": QColor("#b78c67"),
            "Sinew Backing": QColor("#ead9b8"),
        }.get(backing)
        if backing_color is not None:
            tint = QColor(backing_color)
            tint.setAlpha(42)
            painter.fillPath(face_path, QBrush(tint))
        painter.restore()
        riser_length_cm = float(self.bow_model.get("riser_length_cm", 0.0))
        if riser_length_cm > 0.0:
            belly_color = QColor(colors.get("belly_hex", "#a97849"))
            grip_height = riser_length_cm / 100.0 * scale
            grip_width = max(4.0, stations[0]["width_m"] * scale * 0.72)
            painter.setPen(QPen(QColor("#4e342e"), 0.8))
            painter.setBrush(QBrush(belly_color.darker(112)))
            painter.drawRoundedRect(
                QRectF(
                    center_x - grip_width / 2.0,
                    center_y - grip_height / 2.0,
                    grip_width,
                    grip_height,
                ),
                2.0,
                2.0,
            )
        painter.setPen(QPen(QColor("#37474f")))
        painter.drawText(
            QRectF(bounds.left() + 2, bounds.top() + 4, bounds.width() - 4, 20),
            Qt.AlignmentFlag.AlignCenter,
            "Front / Face",
        )

    def _draw_profile(self, painter, bounds, state, title):
        painter.setPen(QPen(QColor("#37474f")))
        painter.drawText(
            QRectF(bounds.left() + 4, bounds.top() + 4, bounds.width() - 8, 20),
            Qt.AlignmentFlag.AlignCenter,
            title,
        )

        stations = self.bow_model["stations"]
        half_length = self.bow_model["half_length_m"]
        chart = bounds.adjusted(12, 28, -12, -8)
        draw_y = float(state["draw_y_m"])
        scale = min(
            (chart.height() - 12) / max(2.0 * half_length, 1e-6),
            (chart.width() - 28) / max(draw_y + 0.12, 0.25),
        )
        center_x = chart.left() + 12
        center_y = chart.center().y()
        xs = state["xs_m"]
        ys = state["ys_m"]

        painter.setPen(QPen(QColor("#cfd8dc"), 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(
            QPointF(center_x, chart.top()),
            QPointF(center_x, chart.bottom()),
        )

        material_colors = BOW_MATERIALS[self.bow_model["material_key"]].get(
            "colors", {}
        )
        limb_color = QColor(material_colors.get("belly_hex", "#9b6b43"))
        highlight_color = QColor(material_colors.get("back_hex", "#d0ad7a"))
        backing_color = {
            "Rawhide Backing": QColor("#b78c67"),
            "Sinew Backing": QColor("#ead9b8"),
        }.get(self.bow_model.get("backing_key", ""))
        horn_color = (
            QColor("#262629")
            if "horn" in self.bow_model.get("belly_key", "").lower()
            else None
        )
        for index, station in enumerate(stations):
            thickness = float(station["thickness_m"])
            line_width = max(2.2, min(7.0, thickness * scale * 1.7))
            segment_color = (
                limb_color.darker(118)
                if station.get("is_recurve_arc", False)
                else limb_color
            )
            upper_start = QPointF(
                center_x + ys[index] * scale,
                center_y - xs[index] * scale,
            )
            upper_end = QPointF(
                center_x + ys[index + 1] * scale,
                center_y - xs[index + 1] * scale,
            )
            lower_start = QPointF(
                center_x + ys[index] * scale,
                center_y + xs[index] * scale,
            )
            lower_end = QPointF(
                center_x + ys[index + 1] * scale,
                center_y + xs[index + 1] * scale,
            )
            painter.setPen(
                QPen(
                    segment_color,
                    line_width,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(upper_start, upper_end)
            painter.drawLine(lower_start, lower_end)
            painter.setPen(
                QPen(
                    highlight_color,
                    max(1.0, line_width * 0.24),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(upper_start, upper_end)
            painter.drawLine(lower_start, lower_end)
            if backing_color is not None:
                painter.setPen(
                    QPen(backing_color, max(1.0, line_width * 0.22))
                )
                painter.drawLine(upper_start, upper_end)
                painter.drawLine(lower_start, lower_end)
            if horn_color is not None and station.get("has_horn", False):
                painter.setPen(QPen(horn_color, max(1.0, line_width * 0.18)))
                painter.drawLine(upper_start, upper_end)
                painter.drawLine(lower_start, lower_end)

        upper_tip = QPointF(center_x + ys[-1] * scale, center_y - xs[-1] * scale)
        lower_tip = QPointF(center_x + ys[-1] * scale, center_y + xs[-1] * scale)
        nock = QPointF(center_x + draw_y * scale, center_y)
        painter.setPen(QPen(QColor("#3e2723"), 1.8))
        painter.drawLine(upper_tip, nock)
        painter.drawLine(nock, lower_tip)

        grip_half_length = max(
            7.0,
            self.bow_model.get("riser_length_cm", 0.0) / 200.0 * scale,
        )
        painter.setPen(QPen(QColor("#4e342e"), 1.0))
        painter.setBrush(QBrush(QColor("#795548")))
        painter.drawRoundedRect(
            QRectF(center_x - 4.0, center_y - grip_half_length, 8.0, 2 * grip_half_length),
            3.0,
            3.0,
        )


def build_bow_profile(record, num_draw_steps=18):
    draw_length_inches = float(record["draw_length_inches"])
    bow_model = build_bow_from_10cm_stations(
        style_key=record["style_key"],
        material_key=record["material_key"],
        backing_key=record["backing_key"],
        ntn_length_cm=float(record["ntn_length_cm"]),
        riser_length_cm=float(record.get("riser_length_cm", 0.0)),
        user_stations=record["user_stations"],
        recurve_len_cm=float(record.get("recurve_len_cm", 0.0)),
        recurve_angle_deg=float(record.get("recurve_angle_deg", 0.0)),
        belly_key=record.get("belly_key", "None (Wood Belly)"),
        off_center_mm=float(record.get("off_center_mm", 0.0)),
    )
    simulation = simulate_full_draw_curve_fiber(
        bow_model=bow_model,
        brace_height_cm=float(record["brace_height_cm"]),
        max_draw_inches=draw_length_inches,
        arrow_mass_g=30.0,
        num_draw_steps=num_draw_steps,
    )
    profile = BowProfileCanvas(
        bow_model=bow_model,
        brace_state=simulation["brace_state"],
        full_draw_state=simulation["full_draw_state"],
        draw_length_inches=draw_length_inches,
    )
    return profile, simulation


class BowCard(QFrame):
    def __init__(self, record, on_selected, parent=None):
        super().__init__(parent)
        self.record = dict(record)
        self.on_selected = on_selected
        self.setObjectName("BowCard")
        self.setMinimumWidth(420)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._normal_style = (
            "QFrame#BowCard { background: white; border: 1px solid #d5dde5; "
            "border-radius: 8px; }"
            "QFrame#BowCard QLabel { color: #263238; border: none; }"
            "QLabel#StyleBadge { background: #e8f1fb; color: #174a75; "
            "border-radius: 10px; padding: 4px 10px; font-weight: bold; }"
            "QLabel#MatchBadge { background: #dcfce7; color: #166534; "
            "border-radius: 10px; padding: 5px 10px; font-weight: bold; }"
            "QPushButton { background: #1565c0; color: white; font-weight: bold; "
            "padding: 8px 12px; border: none; border-radius: 4px; }"
            "QPushButton:hover { background: #0d47a1; }"
        )
        self._match_style = self._normal_style.replace(
            "border: 1px solid #d5dde5;",
            "border: 2px solid #22c55e;",
        )
        self.setStyleSheet(self._normal_style)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        name_label = QLabel(str(record["name"]))
        name_label.setStyleSheet("font-size: 16px; font-weight: bold;")
        name_label.setWordWrap(True)
        style_badge = QLabel(str(record["style_key"]))
        style_badge.setObjectName("StyleBadge")
        style_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(name_label, 1)
        header.addWidget(style_badge)
        layout.addLayout(header)

        self.match_badge = QLabel()
        self.match_badge.setObjectName("MatchBadge")
        self.match_badge.hide()
        layout.addWidget(self.match_badge)

        draw_length_inches = float(record["draw_length_inches"])
        try:
            bow_model = build_bow_from_10cm_stations(
                style_key=record["style_key"],
                material_key=record["material_key"],
                backing_key=record["backing_key"],
                ntn_length_cm=float(record["ntn_length_cm"]),
                riser_length_cm=float(record.get("riser_length_cm", 0.0)),
                user_stations=record["user_stations"],
                recurve_len_cm=float(record.get("recurve_len_cm", 0.0)),
                recurve_angle_deg=float(record.get("recurve_angle_deg", 0.0)),
                belly_key=record.get("belly_key", "None (Wood Belly)"),
                off_center_mm=float(record.get("off_center_mm", 0.0)),
            )
            simulation = simulate_full_draw_curve_fiber(
                bow_model=bow_model,
                brace_height_cm=float(record["brace_height_cm"]),
                max_draw_inches=draw_length_inches,
                arrow_mass_g=30.0,
                num_draw_steps=12,
            )
            profile = BowProfileCanvas(
                bow_model=bow_model,
                brace_state=simulation["brace_state"],
                full_draw_state=simulation["full_draw_state"],
                draw_length_inches=draw_length_inches,
            )
            profile.setMinimumWidth(360)
            layout.addWidget(profile)
            energy_j = simulation["stored_energy_j"]
            speed_mps = simulation["predicted_v0_mps"]
            speed_fps = simulation["predicted_v0_fps"]
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            preview_error = QLabel(f"Could not calculate bow profile: {exc}")
            preview_error.setWordWrap(True)
            layout.addWidget(preview_error)
            energy_j = float(record.get("stored_energy_j", 0.0))
            speed_mps = None
            speed_fps = None

        material_name = BOW_MATERIALS[record["material_key"]]["name"]
        backing = record.get("backing_key", "None (Self-Bow)")
        belly = record.get("belly_key", "None (Wood Belly)")
        ntn_cm = float(record["ntn_length_cm"])
        draw_weight = float(record.get("draw_weight_lbs", 0.0))
        speed_text = (
            f"{speed_mps:.1f} m/s ({speed_fps:.0f} fps)"
            if speed_mps is not None
            else "Unavailable"
        )
        specs = QLabel(
            f'<b>Draw:</b> {draw_weight:.1f} lbs @ {draw_length_inches:.1f}"'
            f'&nbsp;&nbsp; <b>NTN:</b> {ntn_cm:.1f} cm / {ntn_cm / 2.54:.1f} in<br>'
            f"<b>Materials:</b> {material_name}; {backing}; {belly}<br>"
            f"<b>Stored Energy:</b> {energy_j:.1f} J"
            f"&nbsp;&nbsp; <b>Estimated Speed (30 g):</b> {speed_text}"
        )
        specs.setWordWrap(True)
        layout.addWidget(specs)

        select_button = QPushButton("View Details")
        select_button.setEnabled(on_selected is not None)
        if on_selected is not None:
            select_button.clicked.connect(
                lambda: on_selected(dict(record))
            )
        layout.addWidget(select_button)
        self._make_card_contents_click_through()

    def _make_card_contents_click_through(self):
        for child in self.findChildren(QWidget):
            if not isinstance(child, QPushButton):
                child.setAttribute(
                    Qt.WidgetAttribute.WA_TransparentForMouseEvents
                )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.on_selected is not None
        ):
            self.on_selected(dict(self.record))
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def set_match_status(self, is_match, badge_text):
        self.match_badge.setText(badge_text)
        self.match_badge.setVisible(is_match)
        self.setStyleSheet(
            self._match_style if is_match else self._normal_style
        )


class _LegacyArrowScalePreviewWidget(QWidget):
    REFERENCE_LENGTH_CM = 90.0
    SCALE_LENGTH_CM = 100.0

    def __init__(self, arrow_data, parent=None):
        super().__init__(parent)
        self.arrow_data = arrow_data
        self.setMinimumHeight(210)

    @staticmethod
    def _draw_striped_fletching(painter, points, base_color, stripe_color):
        feather_path = QPainterPath()
        feather_path.addPolygon(QPolygonF(points))
        painter.save()
        painter.setPen(QPen(QColor("#4e342e"), 0.7))
        painter.setBrush(QBrush(base_color))
        painter.drawPath(feather_path)
        painter.setClipPath(feather_path)
        bounds = feather_path.boundingRect()
        stripe_step = max(4.0, min(8.0, bounds.height() * 0.6))
        stripe_x = bounds.left() - bounds.height()
        while stripe_x < bounds.right():
            painter.setPen(QPen(stripe_color, 1.0))
            painter.drawLine(
                QPointF(stripe_x, bounds.bottom()),
                QPointF(stripe_x + bounds.height(), bounds.top()),
            )
            stripe_x += stripe_step
        painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f8fafc"))

        data = self.arrow_data
        left = 32.0
        right = 18.0
        scale_width = max(1.0, self.width() - left - right)
        pixels_per_cm = scale_width / self.SCALE_LENGTH_CM
        x_at = lambda distance_cm: left + distance_cm * pixels_per_cm
        shaft_y = 68.0
        ruler_y = 137.0
        arrow_length = data["length_cm"]
        end_x = x_at(arrow_length)
        shaft_height = max(
            1.2,
            data["outer_diameter_mm"] / 10.0 * pixels_per_cm,
        )

        painter.setPen(QPen(QColor("#263238"), 1.0))
        painter.drawText(
            QRectF(left, 4, scale_width, 18),
            Qt.AlignmentFlag.AlignCenter,
            "Proportional scale: 0–90 cm / 35.4 in",
        )

        foc_x = x_at(data["balance_from_nock_cm"])
        painter.setPen(QPen(QColor("#c62828"), 1.5, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(foc_x, 27), QPointF(foc_x, ruler_y + 3))
        badge_width = 66.0
        badge_x = max(
            2.0,
            min(self.width() - badge_width - 2.0, foc_x - badge_width / 2.0),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#ffebee")))
        painter.drawRoundedRect(QRectF(badge_x, 25, badge_width, 20), 8, 8)
        painter.setPen(QPen(QColor("#b71c1c")))
        painter.drawText(
            QRectF(badge_x, 25, badge_width, 20),
            Qt.AlignmentFlag.AlignCenter,
            f'FOC {data["foc_percent"]:.1f}%',
        )

        fletch_start_cm = min(4.0, arrow_length * 0.08)
        fletch_end_cm = fletch_start_cm + data["fletching_length_cm"]
        fletch_height_px = data["fletching_height_cm"] * pixels_per_cm
        fletch_start_x = x_at(fletch_start_cm)
        fletch_end_x = x_at(fletch_end_cm)
        fletch_color = QColor("#2e7d32")
        self._draw_striped_fletching(
            painter,
            [
                QPointF(fletch_start_x, shaft_y),
                QPointF(
                    fletch_start_x + (fletch_end_x - fletch_start_x) * 0.18,
                    shaft_y - fletch_height_px,
                ),
                QPointF(fletch_end_x, shaft_y - fletch_height_px * 0.12),
                QPointF(fletch_end_x, shaft_y),
            ],
            fletch_color,
            QColor("#dce8b4"),
        )
        self._draw_striped_fletching(
            painter,
            [
                QPointF(fletch_start_x, shaft_y),
                QPointF(
                    fletch_start_x + (fletch_end_x - fletch_start_x) * 0.18,
                    shaft_y + fletch_height_px,
                ),
                QPointF(fletch_end_x, shaft_y + fletch_height_px * 0.12),
                QPointF(fletch_end_x, shaft_y),
            ],
            QColor("#66bb6a"),
            QColor("#1b5e20"),
        )

        point_length_cm = min(3.0, arrow_length * 0.08)
        point_base_x = x_at(arrow_length - point_length_cm)
        shaft_start_x = x_at(0.7)
        material_key = str(data["material_key"]).lower()
        if "carbon" in material_key:
            outline = QColor("#20252b")
            top_color = QColor("#414850")
            bottom_color = QColor("#171a1f")
        elif "bamboo" in material_key:
            outline = QColor("#75501f")
            top_color = QColor("#e0bd68")
            bottom_color = QColor("#a97832")
        elif "fiberglass" in material_key or "glass" in material_key:
            outline = QColor("#303840")
            top_color = QColor("#68727c")
            bottom_color = QColor("#343b43")
        else:
            outline = QColor("#81532b")
            top_color = QColor("#e6bd78")
            bottom_color = QColor("#a96e38")

        shaft_rect = QRectF(
            shaft_start_x,
            shaft_y - shaft_height / 2.0,
            point_base_x - shaft_start_x,
            shaft_height,
        )
        shaft_path = QPainterPath()
        shaft_path.addRoundedRect(shaft_rect, shaft_height / 2.0, shaft_height / 2.0)
        shaft_gradient = QLinearGradient(
            shaft_rect.left(), shaft_rect.top(), shaft_rect.left(), shaft_rect.bottom()
        )
        shaft_gradient.setColorAt(0.0, top_color)
        shaft_gradient.setColorAt(0.5, top_color.lighter(108))
        shaft_gradient.setColorAt(1.0, bottom_color)
        painter.save()
        painter.setPen(QPen(outline, 0.7))
        painter.setBrush(QBrush(shaft_gradient))
        painter.drawPath(shaft_path)
        painter.setClipPath(shaft_path)
        if "carbon" in material_key:
            for weave_x in range(
                int(shaft_rect.left() - shaft_height),
                int(shaft_rect.right()),
                5,
            ):
                painter.setPen(QPen(QColor("#7d858d"), 0.55))
                painter.drawLine(
                    QPointF(weave_x, shaft_rect.bottom()),
                    QPointF(weave_x + shaft_height, shaft_rect.top()),
                )
                painter.setPen(QPen(QColor("#16191d"), 0.55))
                painter.drawLine(
                    QPointF(weave_x, shaft_rect.top()),
                    QPointF(weave_x + shaft_height, shaft_rect.bottom()),
                )
        elif "bamboo" in material_key:
            for node_cm in range(8, int(arrow_length), 8):
                node_x = x_at(float(node_cm))
                if shaft_rect.left() < node_x < shaft_rect.right():
                    painter.setPen(QPen(QColor("#765022"), 1.1))
                    painter.drawLine(
                        QPointF(node_x, shaft_rect.top() - 0.4),
                        QPointF(node_x, shaft_rect.bottom() + 0.4),
                    )
                    painter.setPen(QPen(QColor("#f0d48b"), 0.55))
                    painter.drawLine(
                        QPointF(node_x + 1.2, shaft_rect.top()),
                        QPointF(node_x + 1.2, shaft_rect.bottom()),
                    )
        elif "fiberglass" in material_key or "glass" in material_key:
            painter.setPen(QPen(QColor("#aeb6bd"), 0.7))
            painter.drawLine(
                QPointF(shaft_rect.left() + 2.0, shaft_y - shaft_height * 0.2),
                QPointF(shaft_rect.right() - 2.0, shaft_y - shaft_height * 0.2),
            )
        else:
            for grain_index, fraction in enumerate((0.2, 0.5, 0.78)):
                grain_color = (
                    QColor("#8b592d")
                    if grain_index != 1
                    else QColor("#f2d29a")
                )
                painter.setPen(QPen(grain_color, 0.55))
                grain_y = shaft_rect.top() + shaft_height * fraction
                painter.drawLine(
                    QPointF(shaft_rect.left() + 3.0, grain_y),
                    QPointF(shaft_rect.right() - 3.0, grain_y),
                )
        painter.restore()

        painter.setPen(QPen(QColor("#455a64"), 1.0))
        painter.setBrush(QBrush(QColor("#90a4ae")))
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(point_base_x, shaft_y - shaft_height * 1.5),
                    QPointF(end_x, shaft_y),
                    QPointF(point_base_x, shaft_y + shaft_height * 1.5),
                ]
            )
        )

        nock_x = x_at(0.0)
        painter.setPen(QPen(QColor("#37474f"), 2.0))
        painter.drawLine(
            QPointF(nock_x, shaft_y - shaft_height * 1.8),
            QPointF(nock_x, shaft_y + shaft_height * 1.8),
        )
        painter.drawLine(
            QPointF(nock_x, shaft_y),
            QPointF(x_at(1.4), shaft_y),
        )

        ruler_end_x = x_at(self.REFERENCE_LENGTH_CM)
        painter.setPen(QPen(QColor("#263238"), 1.1))
        painter.drawLine(QPointF(left, ruler_y), QPointF(ruler_end_x, ruler_y))
        for centimeter in range(int(self.REFERENCE_LENGTH_CM) + 1):
            tick_x = x_at(centimeter)
            if centimeter % 10 == 0:
                tick_height = 15.0
                tick_width = 1.2
            elif centimeter % 5 == 0:
                tick_height = 10.0
                tick_width = 0.9
            else:
                tick_height = 5.0
                tick_width = 0.65
            painter.setPen(QPen(QColor("#37474f"), tick_width))
            painter.drawLine(
                QPointF(tick_x, ruler_y - tick_height / 2.0),
                QPointF(tick_x, ruler_y + tick_height / 2.0),
            )
            if centimeter % 10 == 0:
                label_font = painter.font()
                label_font.setPointSize(7)
                painter.setFont(label_font)
                label_width = 36.0
                label_x = max(
                    0.0,
                    min(self.width() - label_width, tick_x - label_width / 2.0),
                )
                painter.drawText(
                    QRectF(label_x, ruler_y + 8, label_width, 30),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    f"{centimeter} cm\n{centimeter / 2.54:.1f} in",
                )
        painter.end()


class ArrowScalePreviewWidget(ArrowPreviewCanvas):
    """Gallery arrow preview using the detailed builder renderer and a 90 cm ruler."""

    def __init__(self, arrow_data, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.set_arrow(
            shaft_length_cm=arrow_data["length_cm"],
            shaft_diameter_mm=arrow_data["outer_diameter_mm"],
            fletching_length_cm=arrow_data["fletching_length_cm"],
            fletching_height_mm=arrow_data["fletching_height_cm"] * 10.0,
            point_weight_grains=arrow_data["point_weight_grains"],
            material_key=arrow_data["material_key"],
            fletching_type=arrow_data["fletching_type"],
            static_spine=arrow_data["static_spine"],
            foc_percent=arrow_data["foc_percent"],
            scale_reference_cm=90.0,
        )


class ArrowCard(QFrame):
    def __init__(self, record, on_selected, parent=None):
        super().__init__(parent)
        self.record = dict(record)
        self.on_selected = on_selected
        self.setObjectName("ArrowCard")
        self.setMinimumWidth(420)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._normal_style = (
            "QFrame#ArrowCard { background: white; border: 1px solid #d5dde5; "
            "border-radius: 8px; }"
            "QFrame#ArrowCard QLabel { color: #263238; border: none; }"
            "QLabel#MaterialBadge { background: #e8f1fb; color: #174a75; "
            "border-radius: 10px; padding: 4px 10px; font-weight: bold; }"
            "QLabel#MatchBadge { background: #dcfce7; color: #166534; "
            "border-radius: 10px; padding: 5px 10px; font-weight: bold; }"
            "QPushButton { background: #1565c0; color: white; font-weight: bold; "
            "padding: 8px 12px; border: none; border-radius: 4px; }"
            "QPushButton:hover { background: #0d47a1; }"
        )
        self._match_style = self._normal_style.replace(
            "border: 1px solid #d5dde5;",
            "border: 2px solid #22c55e;",
        )
        self.setStyleSheet(self._normal_style)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        data = self._arrow_data(record)
        header = QHBoxLayout()
        name_label = QLabel(data["name"])
        name_label.setStyleSheet("font-size: 16px; font-weight: bold;")
        name_label.setWordWrap(True)
        material_badge = QLabel(data["material_name"])
        material_badge.setObjectName("MaterialBadge")
        material_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(name_label, 1)
        header.addWidget(material_badge)
        layout.addLayout(header)

        self.match_badge = QLabel()
        self.match_badge.setObjectName("MatchBadge")
        self.match_badge.hide()
        layout.addWidget(self.match_badge)

        layout.addWidget(ArrowScalePreviewWidget(data))
        fletch_specs = (
            f'{data["fletching_label"]} — '
            f'{data["fletching_length_in"]:.1f}" × '
            f'{data["fletching_height_in"]:.2f}"'
        )
        specs = QLabel(
            f'<b>Arrow:</b> {data["name"]}<br>'
            f'<b>Shaft Material:</b> {data["material_name"]}<br>'
            f'<b>Total Length:</b> {data["length_cm"]:.1f} cm / '
            f'{data["length_cm"] / 2.54:.1f} in'
            f'&nbsp;&nbsp; <b>Outer Diameter:</b> {data["outer_diameter_mm"]:.2f} mm<br>'
            f'<b>Total Weight:</b> {data["total_weight_grains"]:.1f} gr / '
            f'{data["total_weight_g"]:.2f} g'
            f'&nbsp;&nbsp; <b>Static / Dynamic Spine:</b> '
            f'{data["static_spine"]:.0f} / {data["dynamic_spine"]:.0f}<br>'
            f'<b>FOC:</b> {data["foc_percent"]:.1f}%'
            f'&nbsp;&nbsp; <b>Fletching:</b> {fletch_specs}'
        )
        specs.setWordWrap(True)
        layout.addWidget(specs)

        select_button = QPushButton("View Details")
        select_button.setEnabled(on_selected is not None)
        if on_selected is not None:
            select_button.clicked.connect(
                lambda: on_selected(dict(record))
            )
        layout.addWidget(select_button)
        self._make_card_contents_click_through()

    def _make_card_contents_click_through(self):
        for child in self.findChildren(QWidget):
            if not isinstance(child, QPushButton):
                child.setAttribute(
                    Qt.WidgetAttribute.WA_TransparentForMouseEvents
                )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.on_selected is not None
        ):
            self.on_selected(dict(self.record))
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def set_match_status(self, is_match, badge_text):
        self.match_badge.setText(badge_text)
        self.match_badge.setVisible(is_match)
        self.setStyleSheet(
            self._match_style if is_match else self._normal_style
        )

    @staticmethod
    def _arrow_data(record):
        record = recalculate_arrow_record(record)
        material_key = record["material_key"]
        material = get_arrow_material(material_key)
        length_cm = float(
            record.get("shaft_length_cm", record.get("length_cm"))
        )
        outer_diameter_mm = float(
            record.get("shaft_diameter_mm", record.get("outer_diameter_mm"))
        )
        wall_thickness_mm = record.get("wall_thickness_mm")
        if material["structure"] == "Solid":
            wall_thickness_mm = None

        fletch_key = record.get(
            "fletching_type", record.get("fletch_key", "M")
        )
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
            helical_angle_deg=float(
                record.get("fletching_helix_angle_deg", 0.0)
            ),
        )

        total_weight_g = float(
            record.get(
                "total_weight_g",
                record.get("total_mass_g", properties["total_mass_g"]),
            )
        )
        total_weight_grains = float(
            record.get(
                "total_weight_grains",
                record.get(
                    "total_mass_grains", properties["total_mass_grains"]
                ),
            )
        )
        shaft_grains = float(
            record.get("shaft_mass_grains", properties["shaft_mass_grains"])
        )
        fletch_grains = float(
            record.get(
                "fletching_weight_grains", properties["fletch_mass_grains"]
            )
        )
        balance_from_nock_cm = (
            shaft_grains * (length_cm / 2.0)
            + point_weight_grains * length_cm
            + fletch_grains * (fletching_length_in * 2.54 / 2.0)
        ) / total_weight_grains
        foc_percent = (
            balance_from_nock_cm / length_cm - 0.5
        ) * 100.0
        static_spine_value = record.get(
            "static_spine", record.get("spine")
        )
        if static_spine_value is None:
            static_spine_value = calculate_static_spine(
                material_key=material_key,
                outer_diameter_mm=outer_diameter_mm,
                wall_thickness_mm=wall_thickness_mm,
            )["static_spine"]
        static_spine = float(static_spine_value)
        dynamic_spine_value = record.get("dynamic_spine")
        if dynamic_spine_value is None:
            dynamic_spine_value = calculate_dynamic_spine(
                static_spine=static_spine,
                length_cm=length_cm,
                point_weight_grains=point_weight_grains,
                fletch_cd=properties["fletch_cd"],
            )[0]
        return {
            "name": str(record["name"]),
            "material_key": material_key,
            "material_name": material["name"],
            "fletching_type": fletch_key,
            "point_weight_grains": point_weight_grains,
            "length_cm": length_cm,
            "outer_diameter_mm": outer_diameter_mm,
            "total_weight_g": total_weight_g,
            "total_weight_grains": total_weight_grains,
            "static_spine": static_spine,
            "dynamic_spine": float(dynamic_spine_value),
            "foc_percent": foc_percent,
            "balance_from_nock_cm": balance_from_nock_cm,
            "fletching_label": str(
                record.get("fletching_label", fletch["label"])
            ),
            "fletching_length_in": fletching_length_in,
            "fletching_height_in": fletching_height_in,
            "fletching_length_cm": fletching_length_in * 2.54,
            "fletching_height_cm": fletching_height_in * 2.54,
            "gpi": float(properties["gpi"]),
            "cd_total": float(properties["cd_total"]),
        }


def center_detail_dialog(dialog):
    screen = dialog.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        return
    available = screen.availableGeometry()
    dialog.resize(
        min(dialog.width(), max(640, available.width() - 32)),
        min(dialog.height(), max(520, available.height() - 48)),
    )
    dialog.move(
        available.center().x() - dialog.width() // 2,
        available.center().y() - dialog.height() // 2,
    )


class BlueprintDiagramWidget(QWidget):
    def __init__(self, record, bow_model, parent=None):
        super().__init__(parent)
        self.record = record
        self.bow_model = bow_model
        self.setMinimumHeight(300)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        half_width = self.width() / 2.0
        self._draw_width_profile(
            painter, QRectF(0, 0, half_width, self.height())
        )
        painter.setPen(QPen(QColor("#cbd5e1"), 1.0))
        painter.drawLine(QPointF(half_width, 8), QPointF(half_width, self.height() - 8))
        self._draw_side_profile(
            painter,
            QRectF(half_width, 0, self.width() - half_width, self.height()),
        )

    def _draw_width_profile(self, painter, panel):
        painter.save()
        painter.setPen(QPen(QColor("#1f2937"), 1.0))
        painter.drawText(
            panel.adjusted(14, 8, -8, 0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            "TOP / FRONT — WIDTH TAPER",
        )
        stations = self.record["user_stations"]
        half_length = max(float(stations[-1]["s_cm"]), 1.0)
        max_width = max(float(station["width_mm"]) for station in stations)
        plot = panel.adjusted(20, 42, -20, -32)
        center_y = plot.center().y()
        scale_x = plot.width() / half_length
        scale_y = (plot.height() * 0.42) / max(max_width / 2.0, 1.0)
        upper = []
        lower = []
        for station in stations:
            x = plot.left() + float(station["s_cm"]) * scale_x
            half_w = float(station["width_mm"]) * scale_y / 2.0
            upper.append(QPointF(x, center_y - half_w))
            lower.append(QPointF(x, center_y + half_w))
        painter.setBrush(QColor("#e9c78b"))
        painter.setPen(QPen(QColor("#684b2d"), 1.8))
        painter.drawPolygon(QPolygonF(upper + list(reversed(lower))))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#475569"), 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(plot.left(), center_y), QPointF(plot.right(), center_y))
        painter.setPen(QPen(QColor("#334155"), 1.0))
        for station in stations:
            s_cm = float(station["s_cm"])
            x = plot.left() + s_cm * scale_x
            painter.drawLine(
                QPointF(x, center_y - 4), QPointF(x, center_y + 4)
            )
            if s_cm == 0.0 or s_cm == 5.0 or s_cm % 20.0 == 0.0 or s_cm == half_length:
                painter.drawText(
                    QPointF(x - 15, plot.bottom() + 16), f"{s_cm:g} cm"
                )
        painter.setPen(QPen(QColor("#334155"), 1.0))
        painter.drawText(
            QRectF(plot.left(), panel.bottom() - 24, plot.width(), 18),
            Qt.AlignmentFlag.AlignCenter,
            f'Grip W: {float(stations[0]["width_mm"]):.1f} mm  |  '
            f'Tip W: {float(stations[-1]["width_mm"]):.1f} mm  |  '
            f"Limb: {half_length:.1f} cm",
        )
        painter.restore()

    def _draw_side_profile(self, painter, panel):
        painter.save()
        painter.setPen(QPen(QColor("#1f2937"), 1.0))
        painter.drawText(
            panel.adjusted(14, 8, -8, 0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            "SIDE ELEVATION — THICKNESS / REFLEX",
        )
        plot = panel.adjusted(20, 42, -20, -32)
        if not self.bow_model:
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, "Profile unavailable")
            painter.restore()
            return

        model_stations = self.bow_model["stations"]
        half_length_m = float(self.bow_model["half_length_m"])
        max_y = max(
            abs(float(station["y0_m"]))
            + float(station["thickness_m"]) / 2.0
            for station in model_stations
        )
        max_y = max(max_y, 0.001)
        center_y = plot.center().y()
        scale_x = plot.width() / max(half_length_m, 0.001)
        scale_y = (plot.height() * 0.42) / max_y
        upper = []
        lower = []
        for station in model_stations:
            x = plot.left() + float(station["x0_m"]) * scale_x
            y0 = float(station["y0_m"])
            half_t = float(station["thickness_m"]) / 2.0
            upper.append(QPointF(x, center_y - (y0 + half_t) * scale_y))
            lower.append(QPointF(x, center_y - (y0 - half_t) * scale_y))
        painter.setBrush(QColor("#e9c78b"))
        painter.setPen(QPen(QColor("#684b2d"), 1.8))
        painter.drawPolygon(QPolygonF(upper + list(reversed(lower))))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#475569"), 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(plot.left(), center_y), QPointF(plot.right(), center_y))
        painter.setPen(QPen(QColor("#334155"), 1.0))
        painter.drawText(
            QRectF(plot.left(), panel.bottom() - 24, plot.width(), 18),
            Qt.AlignmentFlag.AlignCenter,
            f'Thickness: {float(self.record["user_stations"][0]["thickness_mm"]):.1f} '
            f'to {float(self.record["user_stations"][-1]["thickness_mm"]):.1f} mm  |  '
            f'Tip offset: {float(self.bow_model["unstrung_tip_y_m"]) * 1000.0:+.1f} mm '
            "(vertical scale exaggerated)",
        )
        painter.restore()


class BowBlueprintDialog(QDialog):
    def __init__(self, record, parent=None):
        super().__init__(parent)
        self.record = dict(record)
        self.setWindowTitle(f'Blueprint / Print Sheet — {record["name"]}')
        self.resize(1040, 820)
        self.setMinimumSize(820, 620)

        station_records = with_comanche_five_cm_station(
            record["style_key"], record["user_stations"]
        )
        self.record["user_stations"] = station_records
        self.bow_model = None
        speed_text = "Unavailable"
        energy_j = float(record.get("stored_energy_j", 0.0))
        try:
            self.bow_model = build_bow_from_10cm_stations(
                style_key=record["style_key"],
                material_key=record["material_key"],
                backing_key=record["backing_key"],
                ntn_length_cm=float(record["ntn_length_cm"]),
                riser_length_cm=float(record.get("riser_length_cm", 0.0)),
                user_stations=station_records,
                recurve_len_cm=float(record.get("recurve_len_cm", 0.0)),
                recurve_angle_deg=float(record.get("recurve_angle_deg", 0.0)),
                belly_key=record.get("belly_key", "None (Wood Belly)"),
                off_center_mm=float(record.get("off_center_mm", 0.0)),
            )
            simulation = simulate_full_draw_curve_fiber(
                bow_model=self.bow_model,
                brace_height_cm=float(record["brace_height_cm"]),
                max_draw_inches=float(record["draw_length_inches"]),
                arrow_mass_g=30.0,
                num_draw_steps=12,
            )
            energy_j = float(simulation["stored_energy_j"])
            speed_text = (
                f'{simulation["predicted_v0_mps"]:.1f} m/s '
                f'({simulation["predicted_v0_fps"]:.0f} fps, 30 g arrow)'
            )
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            speed_text = f"Unavailable ({exc})"

        self.sheet = QWidget()
        sheet_layout = QVBoxLayout(self.sheet)
        sheet_layout.setContentsMargins(22, 18, 22, 20)
        sheet_layout.setSpacing(12)
        title = QLabel(str(record["name"]))
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #172554;")
        sheet_layout.addWidget(title)
        style_line = QLabel(
            f'{record["style_key"]}  |  '
            f'{BOW_MATERIALS[record["material_key"]]["name"]}'
        )
        style_line.setStyleSheet("font-size: 14px; font-weight: bold;")
        sheet_layout.addWidget(style_line)

        spec_grid = QGridLayout()
        self._add_spec(spec_grid, 0, "Backing", record.get("backing_key", "None"))
        self._add_spec(
            spec_grid, 1, "Belly", record.get("belly_key", "None")
        )
        ntn_cm = float(record["ntn_length_cm"])
        self._add_spec(
            spec_grid, 2, "Nock-to-nock",
            f"{ntn_cm:.1f} cm ({ntn_cm / 2.54:.1f} in)",
        )
        self._add_spec(
            spec_grid, 3, "Brace height",
            f'{float(record["brace_height_cm"]):.1f} cm',
        )
        self._add_spec(
            spec_grid, 4, "Target draw",
            f'{float(record.get("draw_weight_lbs", 0.0)):.1f} lb @ '
            f'{float(record["draw_length_inches"]):.1f} in',
        )
        self._add_spec(spec_grid, 5, "Stored energy", f"{energy_j:.1f} J")
        self._add_spec(
            spec_grid, 6, "Estimated efficiency",
            f'{float(record.get("bow_efficiency_pct", 0.0)):.1f}%',
        )
        self._add_spec(spec_grid, 7, "Estimated arrow speed", speed_text)
        sheet_layout.addLayout(spec_grid)

        diagrams_heading = QLabel("Workshop profiles — half-limb, grip to nock")
        diagrams_heading.setStyleSheet("font-size: 16px; font-weight: bold;")
        sheet_layout.addWidget(diagrams_heading)
        self.diagram = BlueprintDiagramWidget(
            self.record, self.bow_model, self.sheet
        )
        sheet_layout.addWidget(self.diagram)

        table_heading = QLabel("Full station dimensions")
        table_heading.setStyleSheet("font-size: 16px; font-weight: bold;")
        sheet_layout.addWidget(table_heading)
        self.station_table = self._build_station_table(station_records)
        sheet_layout.addWidget(self.station_table)
        note = QLabel(
            "EI is an estimate from the listed core section inertia and wood "
            "modulus; laminate/composite effects may vary. Verify dimensions "
            "and tiller on the physical bow before use."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #475569; font-size: 11px;")
        sheet_layout.addWidget(note)
        self.sheet.setMinimumWidth(980)
        self.sheet.adjustSize()
        self.sheet.layout().activate()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.sheet)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        actions = QHBoxLayout()
        actions.addStretch()
        export_button = QPushButton("Export PDF…")
        export_button.clicked.connect(self._export_pdf)
        actions.addWidget(export_button)
        print_button = QPushButton("Print…")
        print_button.clicked.connect(self._print)
        actions.addWidget(print_button)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        actions.addWidget(close_button)
        layout.addLayout(actions)

    @staticmethod
    def _add_spec(grid, row, label, value):
        heading = QLabel(f"{label}:")
        heading.setStyleSheet("font-weight: bold;")
        value_label = QLabel(str(value))
        value_label.setWordWrap(True)
        grid.addWidget(heading, row // 2, (row % 2) * 2)
        grid.addWidget(value_label, row // 2, (row % 2) * 2 + 1)

    def _build_station_table(self, stations):
        columns = [
            "Position (cm)",
            "Position (in)",
            "Width (mm)",
            "Thickness (mm)",
            "Cross-section",
            "Area (mm²)",
            "Estimated EI (N·m²)",
        ]
        table = QTableWidget(len(stations), len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        section_type = BOW_STYLES[self.record["style_key"]]["section_type"]
        material = BOW_MATERIALS[self.record["material_key"]]
        backing = BOW_BACKINGS[self.record["backing_key"]]
        belly = BOW_BELLY_LAMINATES[
            self.record.get("belly_key", "None (Wood Belly)")
        ]
        modulus_pa = material.get(
            "E_tension_pa", material["youngs_modulus_pa"]
        )
        ei_multiplier = (
            backing["stiffness_multiplier"] * belly["stiffness_multiplier"]
        )
        section_name = {
            "D-Section (Longbow)": "D-Section",
            "Filleted Rectangle (Flatbow/Recurve)": "Rounded flat",
            "Stadium (Plains Elliptical-Flat)": "Elliptical / lenticular",
        }.get(section_type, section_type)
        for row, station in enumerate(stations):
            width_mm = float(station["width_mm"])
            thickness_mm = float(station["thickness_mm"])
            section = compute_exact_cross_section(
                width_mm / 1000.0,
                thickness_mm / 1000.0,
                section_type,
            )
            ei = section["inertia_m4"] * modulus_pa * ei_multiplier
            values = (
                f'{float(station["s_cm"]):.1f}',
                f'{float(station["s_cm"]) / 2.54:.2f}',
                f"{width_mm:.1f}",
                f"{thickness_mm:.1f}",
                section_name,
                f'{section["area_m2"] * 1e6:.1f}',
                f"{ei:.2f}",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, column, item)
        table.setFixedHeight(
            table.horizontalHeader().height()
            + sum(table.rowHeight(row) for row in range(table.rowCount()))
            + 4
        )
        return table

    def _export_pdf(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Bow Blueprint",
            f'{self.record["name"]} - Blueprint.pdf',
            "PDF files (*.pdf)",
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(path)
        if not self._render_to_printer(printer):
            QMessageBox.critical(
                self, "PDF Export Failed", "Could not render the blueprint."
            )
            return
        QMessageBox.information(self, "PDF Exported", f"Saved blueprint to:\n{path}")

    def _print(self):
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        dialog = QPrintDialog(printer, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if not self._render_to_printer(printer):
                QMessageBox.critical(
                    self, "Print Failed", "Could not render the blueprint."
                )

    def _render_to_printer(self, printer):
        self.sheet.layout().activate()
        page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)
        if page_rect.width() <= 0 or page_rect.height() <= 0:
            return False
        scale = page_rect.width() / max(self.sheet.width(), 1)
        page_height = max(1, int(page_rect.height() / scale))
        content_height = self.sheet.height()
        painter = QPainter()
        if not painter.begin(printer):
            return False
        top = 0
        while top < content_height:
            painter.save()
            painter.translate(page_rect.left(), page_rect.top())
            painter.scale(scale, scale)
            painter.translate(0, -top)
            source_height = min(page_height, content_height - top)
            self.sheet.render(
                painter,
                QPoint(0, 0),
                QRegion(0, top, self.sheet.width(), source_height),
            )
            painter.restore()
            top += page_height
            if top < content_height:
                printer.newPage()
        painter.end()
        return True


class BowDetailDialog(QDialog):
    def __init__(
        self,
        record,
        matched_arrows,
        on_edit,
        on_match_arrow,
        parent=None,
        on_delete=None,
    ):
        super().__init__(parent)
        self.record = dict(record)
        self.on_edit = on_edit
        self.on_match_arrow = on_match_arrow
        self.on_delete = on_delete
        self.setWindowTitle(f'Bow Details — {record["name"]}')
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowMinimizeButtonHint
        )
        self.resize(1280, 860)
        self.setMinimumSize(900, 640)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        try:
            profile, _ = build_bow_profile(record, num_draw_steps=24)
            profile.setMinimumHeight(390)
            content_layout.addWidget(profile)
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            error_label = QLabel(f"Could not calculate the bow profile: {exc}")
            error_label.setWordWrap(True)
            content_layout.addWidget(error_label)

        stations = record.get("user_stations", [])
        if stations:
            first = stations[0]
            last = stations[-1]
            station_summary = (
                f'{len(stations)} stations; width {float(first["width_mm"]):.1f} '
                f'→ {float(last["width_mm"]):.1f} mm; thickness '
                f'{float(first["thickness_mm"]):.1f} → '
                f'{float(last["thickness_mm"]):.1f} mm'
            )
        else:
            station_summary = "No station geometry recorded."

        stress_pct = float(record.get("max_stress_ratio_pct", 0.0))
        safety_factor = 100.0 / stress_pct if stress_pct > 0 else None
        safety_text = f"{safety_factor:.2f}" if safety_factor else "Unavailable"
        material_name = BOW_MATERIALS[record["material_key"]]["name"]
        details = QLabel(
            f'<b>Wood:</b> {material_name}<br>'
            f'<b>Backing:</b> {record.get("backing_key", "None (Self-Bow)")} '
            f'&nbsp;&nbsp; <b>Belly laminate:</b> '
            f'{record.get("belly_key", "None (Wood Belly)")}<br>'
            f'<b>NTN length:</b> {float(record["ntn_length_cm"]):.1f} cm / '
            f'{float(record["ntn_length_cm"]) / 2.54:.1f} in'
            f'&nbsp;&nbsp; <b>Riser:</b> '
            f'{float(record.get("riser_length_cm", 0.0)):.1f} cm<br>'
            f'<b>Station / taper summary:</b> {station_summary}<br>'
            f'<b>Draw:</b> {float(record.get("draw_weight_lbs", 0.0)):.1f} lbs @ '
            f'{float(record["draw_length_inches"]):.1f}"'
            f'&nbsp;&nbsp; <b>Brace:</b> {float(record["brace_height_cm"]):.1f} cm'
            f'&nbsp;&nbsp; <b>Stored energy:</b> '
            f'{float(record.get("stored_energy_j", 0.0)):.2f} J<br>'
            f'<b>Efficiency:</b> '
            f'{float(record.get("bow_efficiency_pct", 0.0)):.1f}%'
            f'&nbsp;&nbsp; <b>Max stress:</b> {stress_pct:.1f}%'
            f'&nbsp;&nbsp; <b>Safety factor:</b> {safety_text}'
        )
        details.setWordWrap(True)
        content_layout.addWidget(details)

        matched_names = ", ".join(
            str(arrow.get("name", "Unnamed Arrow"))
            for arrow in matched_arrows
        )
        matches_label = QLabel(
            f"<b>Currently matched arrows:</b> "
            f"{matched_names or 'No optimal matches in the saved arrow library.'}"
        )
        matches_label.setWordWrap(True)
        content_layout.addWidget(matches_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)

        actions = QHBoxLayout()
        self.delete_button = QPushButton("Delete")
        self.delete_button.setEnabled(on_delete is not None)
        self.delete_button.clicked.connect(self._delete_bow)
        actions.addWidget(self.delete_button)
        self.blueprint_button = QPushButton("Blueprint / Print Sheet")
        self.blueprint_button.clicked.connect(self._open_blueprint)
        actions.addWidget(self.blueprint_button)
        actions.addStretch()
        self.match_button = QPushButton("Match Arrow")
        self.match_button.clicked.connect(self._match_arrow)
        actions.addWidget(self.match_button)
        self.edit_button = QPushButton("Edit Bow")
        self.edit_button.clicked.connect(self._edit_bow)
        actions.addWidget(self.edit_button)
        layout.addLayout(actions)
        center_detail_dialog(self)

    def _edit_bow(self):
        self.accept()
        if self.on_edit is not None:
            self.on_edit(dict(self.record))

    def _open_blueprint(self):
        BowBlueprintDialog(self.record, self).exec()

    def _match_arrow(self):
        if (
            self.on_match_arrow is not None
            and self.on_match_arrow(dict(self.record))
        ):
            self.accept()

    def _delete_bow(self):
        if self.on_delete is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete Saved Bow",
            f'Delete "{self.record["name"]}" and its saved combinations?',
        )
        if (
            answer == QMessageBox.StandardButton.Yes
            and self.on_delete(dict(self.record))
        ):
            self.accept()


class ArrowDetailDialog(QDialog):
    def __init__(
        self,
        record,
        matched_bows,
        on_edit,
        on_match_bow,
        parent=None,
        on_delete=None,
    ):
        super().__init__(parent)
        self.record = dict(record)
        self.on_edit = on_edit
        self.on_match_bow = on_match_bow
        self.on_delete = on_delete
        data = ArrowCard._arrow_data(record)
        self.setWindowTitle(f'Arrow Details — {record["name"]}')
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowMinimizeButtonHint
        )
        self.resize(1280, 820)
        self.setMinimumSize(900, 620)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        preview = ArrowScalePreviewWidget(data)
        preview.setMinimumHeight(290)
        content_layout.addWidget(preview)

        wall_thickness = record.get("wall_thickness_mm")
        wall_text = (
            f"{float(wall_thickness):.2f} mm"
            if wall_thickness is not None
            else "N/A (Solid Shaft)"
        )
        details = QLabel(
            f'<b>Shaft material:</b> {data["material_name"]}<br>'
            f'<b>Shaft:</b> {data["length_cm"]:.1f} cm / '
            f'{data["length_cm"] / 2.54:.1f} in; '
            f'{data["outer_diameter_mm"]:.2f} mm OD; wall {wall_text}<br>'
            f'<b>GPI:</b> {data["gpi"]:.2f} gr/in'
            f'&nbsp;&nbsp; <b>Point:</b> '
            f'{float(record["point_weight_grains"]):.1f} gr<br>'
            f'<b>Fletching:</b> {data["fletching_label"]}, '
            f'{data["fletching_length_in"]:.1f}" × '
            f'{data["fletching_height_in"]:.2f}"'
            f'&nbsp;&nbsp; <b>Helix:</b> '
            f'{float(record.get("fletching_helix_angle_deg", 0.0)):.1f}°<br>'
            f'<b>Total weight:</b> {data["total_weight_grains"]:.1f} gr / '
            f'{data["total_weight_g"]:.2f} g'
            f'&nbsp;&nbsp; <b>Static / Dynamic spine:</b> '
            f'{data["static_spine"]:.0f} / {data["dynamic_spine"]:.0f}<br>'
            f'<b>FOC:</b> {data["foc_percent"]:.1f}%'
            f'&nbsp;&nbsp; <b>Cd:</b> {data["cd_total"]:.2f}'
        )
        details.setWordWrap(True)
        content_layout.addWidget(details)

        matched_names = ", ".join(
            str(bow.get("name", "Unnamed Bow")) for bow in matched_bows
        )
        matches_label = QLabel(
            f"<b>Currently matched bows:</b> "
            f"{matched_names or 'No optimal matches in the saved bow library.'}"
        )
        matches_label.setWordWrap(True)
        content_layout.addWidget(matches_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)

        actions = QHBoxLayout()
        self.delete_button = QPushButton("Delete")
        self.delete_button.setEnabled(on_delete is not None)
        self.delete_button.clicked.connect(self._delete_arrow)
        actions.addWidget(self.delete_button)
        actions.addStretch()
        self.match_button = QPushButton("Match Bow")
        self.match_button.clicked.connect(self._match_bow)
        actions.addWidget(self.match_button)
        self.edit_button = QPushButton("Edit Arrow")
        self.edit_button.clicked.connect(self._edit_arrow)
        actions.addWidget(self.edit_button)
        layout.addLayout(actions)
        center_detail_dialog(self)

    def _edit_arrow(self):
        self.accept()
        if self.on_edit is not None:
            self.on_edit(dict(self.record))

    def _match_bow(self):
        if self.on_match_bow is not None and self.on_match_bow(dict(self.record)):
            self.accept()

    def _delete_arrow(self):
        if self.on_delete is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete Saved Arrow",
            f'Delete "{self.record["name"]}" and its saved combinations?',
        )
        if (
            answer == QMessageBox.StandardButton.Yes
            and self.on_delete(dict(self.record))
        ):
            self.accept()


class MatchPickerDialog(QDialog):
    def __init__(
        self,
        title,
        records,
        display_text,
        is_match,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(620, 480)
        self.resize(720, 560)
        self.records = [dict(record) for record in records]
        layout = QVBoxLayout(self)
        prompt = QLabel(
            "Choose any saved item. Green items currently meet the match criteria."
        )
        prompt.setWordWrap(True)
        layout.addWidget(prompt)
        self.items = QListWidget()
        for record in self.records:
            matching = is_match(record)
            name = display_text(record)
            item = QListWidgetItem(
                f'{"✓ Optimal Match — " if matching else ""}{name}'
            )
            item.setData(Qt.ItemDataRole.UserRole, record)
            if matching:
                item.setForeground(QColor("#166534"))
                item.setBackground(QColor("#dcfce7"))
            self.items.addItem(item)
        layout.addWidget(self.items, 1)

        if not self.records:
            empty = QListWidgetItem("No saved items are available.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.items.addItem(empty)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.confirm_button = buttons.button(
            QDialogButtonBox.StandardButton.Ok
        )
        self.confirm_button.setText("Confirm Pair")
        self.confirm_button.setEnabled(bool(self.records))
        buttons.accepted.connect(self._accept_selection)
        buttons.rejected.connect(self.reject)
        self.items.itemDoubleClicked.connect(self._accept_selection)
        layout.addWidget(buttons)
        center_detail_dialog(self)

    def selected_record(self):
        item = self.items.currentItem()
        if item is None:
            return None
        record = item.data(Qt.ItemDataRole.UserRole)
        return dict(record) if isinstance(record, dict) else None

    def _accept_selection(self, *_):
        if self.selected_record() is None:
            QMessageBox.information(
                self,
                "Choose an Item",
                "Select a saved bow or arrow before confirming.",
            )
            return
        self.accept()


class CombinationPreviewWidget(QWidget):
    def __init__(self, bow_record, arrow_record, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        try:
            bow_preview, _ = build_bow_profile(
                bow_record,
                num_draw_steps=18,
            )
            bow_preview.setMinimumSize(360, 250)
            layout.addWidget(bow_preview, 1)
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            preview_error = QLabel(f"Bow preview unavailable: {exc}")
            preview_error.setWordWrap(True)
            layout.addWidget(preview_error, 1)

        arrow_preview = ArrowScalePreviewWidget(
            ArrowCard._arrow_data(arrow_record)
        )
        arrow_preview.setMinimumSize(400, 250)
        layout.addWidget(arrow_preview, 1)


class CombinationCard(QFrame):
    def __init__(
        self,
        label,
        bow_record,
        arrow_record,
        metrics,
        on_shoot,
        on_remove=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("CombinationCard")
        card_style = (
            "QFrame#CombinationCard { background: white; border: 1px solid "
            "#d5dde5; border-radius: 8px; }"
            "QFrame#CombinationCard QLabel { color: #263238; border: none; }"
            "QLabel#MatchBadge { background: #dcfce7; color: #166534; "
            "border-radius: 10px; padding: 5px 10px; font-weight: bold; }"
            "QPushButton { padding: 7px 12px; border-radius: 4px; }"
            "QPushButton#ShootButton { background: #1565c0; color: white; "
            "font-weight: bold; border: none; }"
            "QPushButton#ShootButton:hover { background: #0d47a1; }"
        )
        if metrics and metrics["is_optimal"]:
            card_style = card_style.replace(
                "border: 1px solid #d5dde5;",
                "border: 2px solid #22c55e;",
            )
        self.setStyleSheet(card_style)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel(label)
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        title.setWordWrap(True)
        header.addWidget(title, 1)
        if metrics and metrics["is_optimal"]:
            badge = QLabel("✓ Optimal Match")
            badge.setObjectName("MatchBadge")
            header.addWidget(badge)
        layout.addLayout(header)

        layout.addWidget(
            CombinationPreviewWidget(bow_record, arrow_record)
        )

        arrow_data = ArrowCard._arrow_data(arrow_record)
        pair_layout = QHBoxLayout()
        bow_specs = QLabel(
            f'<b>Bow:</b> {bow_record["name"]}<br>'
            f'<b>Style:</b> {bow_record["style_key"]}<br>'
            f'<b>Draw:</b> {float(bow_record["draw_weight_lbs"]):.1f} lbs @ '
            f'{float(bow_record["draw_length_inches"]):.1f}"<br>'
            f'<b>NTN:</b> {float(bow_record["ntn_length_cm"]):.1f} cm'
        )
        arrow_specs = QLabel(
            f'<b>Arrow:</b> {arrow_data["name"]}<br>'
            f'<b>Material:</b> {arrow_data["material_name"]}<br>'
            f'<b>Length / Weight:</b> {arrow_data["length_cm"]:.1f} cm / '
            f'{arrow_data["total_weight_grains"]:.1f} gr<br>'
            f'<b>Static Spine:</b> {arrow_data["static_spine"]:.0f}'
        )
        for specs in (bow_specs, arrow_specs):
            specs.setWordWrap(True)
            specs.setMinimumWidth(0)
            pair_layout.addWidget(specs, 1)
        layout.addLayout(pair_layout)

        if metrics:
            weight_status = (
                "safe 8–13 gr/lb"
                if metrics["weight_in_range"]
                else "outside 8–13 gr/lb"
            )
            metrics_label = QLabel(
                f'<b>Dynamic Spine Δ:</b> {metrics["spine_diff"]:+.1f}'
                f'&nbsp;&nbsp; <b>Weight:</b> {metrics["grains_per_pound"]:.1f} '
                f'gr/lb ({weight_status})<br>'
                f'<b>Estimated Launch Speed:</b> {metrics["speed_mps"]:.1f} m/s '
                f'({metrics["speed_fps"]:.0f} fps)'
            )
        else:
            metrics_label = QLabel("Match metrics unavailable for this pair.")
        metrics_label.setWordWrap(True)
        layout.addWidget(metrics_label)

        actions = QHBoxLayout()
        if on_remove is not None:
            delete_button = QPushButton("Remove")
            delete_button.clicked.connect(on_remove)
            actions.addWidget(delete_button)
        actions.addStretch()
        shoot_button = QPushButton("Shoot in Target Range")
        shoot_button.setObjectName("ShootButton")
        shoot_button.setEnabled(on_shoot is not None)
        if on_shoot is not None:
            shoot_button.clicked.connect(
                lambda: on_shoot(dict(bow_record), dict(arrow_record))
            )
        actions.addWidget(shoot_button)
        layout.addLayout(actions)


class GalleryWindow(QDialog):
    def __init__(
        self,
        on_bow_selected=None,
        parent=None,
        on_arrow_selected=None,
        on_pair_selected=None,
        on_edit_bow=None,
        on_edit_arrow=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Arsenal Gallery")
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowMinimizeButtonHint
        )
        self.resize(1100, 760)
        self.on_bow_selected = on_bow_selected
        self.on_arrow_selected = on_arrow_selected
        self.on_edit_bow = on_edit_bow or on_bow_selected
        self.on_edit_arrow = on_edit_arrow or on_arrow_selected
        self.on_pair_selected = on_pair_selected
        self.active_bow_record = None
        self.active_arrow_record = None
        self.bow_cards = []
        self.arrow_cards = []
        self.all_bow_records = []
        self.all_arrow_records = []
        self.saved_combinations = []

        self.tabs = QTabWidget()
        self.bows_page = QWidget()
        bows_layout = QVBoxLayout(self.bows_page)
        bow_filters = QHBoxLayout()
        self.bow_search_input = QLineEdit()
        self.bow_search_input.setPlaceholderText("Search bows by name")
        self.bow_search_input.setClearButtonEnabled(True)
        self.bow_style_filter = QComboBox()
        self.bow_style_filter.addItem("All bow styles", None)
        for style in BOW_STYLES:
            self.bow_style_filter.addItem(style, style)
        self.bow_style_filter.setToolTip("Filter by bow style")
        bow_filters.addWidget(self.bow_search_input, 1)
        bow_filters.addWidget(self.bow_style_filter)
        bows_layout.addLayout(bow_filters)
        self.bows_scroll_area = QScrollArea()
        self.bows_scroll_area.setWidgetResizable(True)
        self.bows_scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.bows_content = QWidget()
        self.bows_grid = QGridLayout(self.bows_content)
        self.bows_grid.setContentsMargins(16, 16, 16, 16)
        self.bows_grid.setHorizontalSpacing(16)
        self.bows_grid.setVerticalSpacing(16)
        self.bows_grid.setColumnStretch(0, 1)
        self.bows_grid.setColumnStretch(1, 1)
        self.bows_scroll_area.setWidget(self.bows_content)
        bows_layout.addWidget(self.bows_scroll_area)
        self.tabs.addTab(self.bows_page, "Bows")

        self.arrows_page = QWidget()
        arrows_layout = QVBoxLayout(self.arrows_page)
        arrow_filters = QHBoxLayout()
        self.arrow_search_input = QLineEdit()
        self.arrow_search_input.setPlaceholderText("Search arrows by name")
        self.arrow_search_input.setClearButtonEnabled(True)
        self.arrow_material_filter = QComboBox()
        self.arrow_material_filter.addItem("All arrow materials", None)
        for material_key, material_data in ARROW_MATERIALS.items():
            self.arrow_material_filter.addItem(
                material_data["name"], material_key
            )
        self.arrow_material_filter.setToolTip("Filter by arrow material")
        arrow_filters.addWidget(self.arrow_search_input, 1)
        arrow_filters.addWidget(self.arrow_material_filter)
        arrows_layout.addLayout(arrow_filters)
        self.arrows_scroll_area = QScrollArea()
        self.arrows_scroll_area.setWidgetResizable(True)
        self.arrows_scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.arrows_content = QWidget()
        self.arrows_grid = QGridLayout(self.arrows_content)
        self.arrows_grid.setContentsMargins(16, 16, 16, 16)
        self.arrows_grid.setHorizontalSpacing(16)
        self.arrows_grid.setVerticalSpacing(16)
        self.arrows_grid.setColumnStretch(0, 1)
        self.arrows_grid.setColumnStretch(1, 1)
        self.arrows_scroll_area.setWidget(self.arrows_content)
        arrows_layout.addWidget(self.arrows_scroll_area)
        self.tabs.addTab(self.arrows_page, "Arrows")

        self.combinations_page = QWidget()
        combinations_layout = QVBoxLayout(self.combinations_page)
        action_bar = QHBoxLayout()
        action_bar.addStretch()
        self.save_combination_button = QPushButton(
            "Save Active Bow + Arrow Combination..."
        )
        self.save_combination_button.clicked.connect(
            self._save_active_combination
        )
        self.save_combination_button.setEnabled(False)
        action_bar.addWidget(self.save_combination_button)
        combinations_layout.addLayout(action_bar)

        self.combinations_scroll_area = QScrollArea()
        self.combinations_scroll_area.setWidgetResizable(True)
        self.combinations_scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.combinations_content = QWidget()
        self.combinations_content_layout = QVBoxLayout(
            self.combinations_content
        )
        self.combinations_content_layout.setContentsMargins(16, 12, 16, 16)
        self.combinations_content_layout.setSpacing(18)
        self.saved_combinations_layout = QVBoxLayout()
        self.saved_combinations_layout.setSpacing(12)
        self.combinations_content_layout.addLayout(
            self.saved_combinations_layout
        )
        self.combinations_content_layout.addStretch()
        self.combinations_scroll_area.setWidget(self.combinations_content)
        combinations_layout.addWidget(self.combinations_scroll_area)
        self.tabs.addTab(self.combinations_page, "Combinations")

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        self.bow_search_input.textChanged.connect(self._apply_bow_filters)
        self.bow_style_filter.currentIndexChanged.connect(
            self._apply_bow_filters
        )
        self.arrow_search_input.textChanged.connect(self._apply_arrow_filters)
        self.arrow_material_filter.currentIndexChanged.connect(
            self._apply_arrow_filters
        )
        self.reload_bows()
        self.reload_arrows()
        self.reload_combinations()
        self._center_on_primary_screen()

    @staticmethod
    def _placeholder_page(message):
        page = QWidget()
        layout = QVBoxLayout(page)
        label = QLabel(message)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setWordWrap(True)
        label.setStyleSheet("font-size: 18px; color: #607d8b; padding: 32px;")
        layout.addStretch()
        layout.addWidget(label)
        layout.addStretch()
        return page

    def _center_on_primary_screen(self):
        screen = self.screen()
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        self.move(
            available.center().x() - self.width() // 2,
            available.center().y() - self.height() // 2,
        )

    def showEvent(self, event):
        self._center_on_primary_screen()
        super().showEvent(event)

    def reload_bows(self):
        if not SAVED_BOWS_FILE.exists():
            records = []
        else:
            try:
                records = json.loads(SAVED_BOWS_FILE.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                QMessageBox.critical(
                    self,
                    "Could Not Load Bows",
                    f"Could not read the bow library:\n{exc}",
                )
                records = []

        if not isinstance(records, list):
            QMessageBox.warning(
                self,
                "Invalid Bow Library",
                "The bow library must contain a JSON list.",
            )
            records = []

        valid_records = [
            record for record in records if self._is_loadable_record(record)
        ]
        if len(valid_records) != len(records):
            QMessageBox.warning(
                self,
                "Invalid Bow Records",
                "Some invalid or incomplete bow records were skipped.",
            )

        self.all_bow_records = valid_records
        self._apply_bow_filters()

    def _apply_bow_filters(self, *_):
        self._clear_layout(self.bows_grid)
        self.bow_cards = []
        query = self.bow_search_input.text().strip().casefold()
        selected_style = self.bow_style_filter.currentData()
        filtered_records = [
            record
            for record in self.all_bow_records
            if query in str(record.get("name", "")).casefold()
            and (
                selected_style is None
                or record.get("style_key") == selected_style
            )
        ]

        if not filtered_records:
            message = (
                "No saved bows yet. Save a bow from the Bow Builder to see it here."
                if not self.all_bow_records
                else "No bows match the current search and style filter."
            )
            empty_state = QLabel(message)
            empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_state.setWordWrap(True)
            empty_state.setStyleSheet(
                "font-size: 18px; color: #607d8b; padding: 40px;"
            )
            self.bows_grid.addWidget(empty_state, 0, 0, 1, 2)
            self._update_match_highlights()
            return

        for index, record in enumerate(filtered_records):
            card = BowCard(record, self._open_bow_detail)
            self.bow_cards.append(card)
            self.bows_grid.addWidget(card, index // 2, index % 2)
        self._update_match_highlights()

    def reload_arrows(self):
        payload = []
        if not SAVED_ARROWS_FILE.exists():
            records = []
        else:
            try:
                payload = json.loads(
                    SAVED_ARROWS_FILE.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError) as exc:
                QMessageBox.critical(
                    self,
                    "Could Not Load Arrows",
                    f"Could not read the arrow library:\n{exc}",
                )
                payload = []

        records, invalid_count = self._normalize_record_payload(
            payload, "arrows"
        )
        if invalid_count:
            QMessageBox.warning(
                self,
                "Invalid Arrow Library",
                f"{invalid_count} non-record entries in the arrow library "
                "could not be loaded.",
            )

        valid_records = []
        invalid_count = 0
        for record in records:
            if not self._is_loadable_arrow_record(record):
                invalid_count += 1
                continue
            try:
                refreshed = recalculate_arrow_record(record)
            except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
                invalid_count += 1
                continue
            valid_records.append(refreshed)
        if invalid_count:
            QMessageBox.warning(
                self,
                "Invalid Arrow Records",
                f"{invalid_count} invalid or incomplete arrow records "
                "could not be displayed.",
            )

        recovered_records = []
        if SAVED_COMBINATIONS_FILE.exists():
            try:
                combinations_payload = json.loads(
                    SAVED_COMBINATIONS_FILE.read_text(encoding="utf-8")
                )
                combinations, invalid_combinations = (
                    self._normalize_record_payload(
                        combinations_payload, "combinations"
                    )
                )
                if invalid_combinations:
                    QMessageBox.warning(
                        self,
                        "Invalid Combinations Library",
                        f"{invalid_combinations} entries could not be checked "
                        "for referenced arrows.",
                    )
                for combination in combinations:
                    arrow_record = (
                        combination.get("arrow")
                        if isinstance(combination, dict)
                        else None
                    )
                    if not self._is_loadable_arrow_record(arrow_record):
                        invalid_count += 1
                        continue
                    try:
                        refreshed = recalculate_arrow_record(arrow_record)
                    except (
                        KeyError,
                        TypeError,
                        ValueError,
                        ZeroDivisionError,
                        OverflowError,
                    ):
                        invalid_count += 1
                        continue
                    if any(
                        self._same_arrow_record(refreshed, saved)
                        for saved in valid_records
                    ):
                        continue
                    if not refreshed.get("id"):
                        refreshed["id"] = uuid.uuid4().hex
                    valid_records.append(refreshed)
                    recovered_records.append(refreshed)
                if invalid_count:
                    QMessageBox.warning(
                        self,
                        "Unrecoverable Arrow Records",
                        f"{invalid_count} invalid arrow references in saved "
                        "combinations could not be displayed.",
                    )
            except (OSError, json.JSONDecodeError) as exc:
                QMessageBox.critical(
                    self,
                    "Could Not Recover Arrows",
                    f"Could not read the combinations library:\n{exc}",
                )

        if recovered_records:
            synced_records = []
            for record in records:
                if not self._is_loadable_arrow_record(record):
                    synced_records.append(record)
                    continue
                try:
                    synced_records.append(recalculate_arrow_record(record))
                except (
                    KeyError,
                    TypeError,
                    ValueError,
                    ZeroDivisionError,
                    OverflowError,
                ):
                    synced_records.append(record)
            for record in recovered_records:
                if not any(
                    self._same_arrow_record(record, saved)
                    for saved in synced_records
                ):
                    synced_records.append(record)
            try:
                SAVED_ARROWS_FILE.write_text(
                    json.dumps(synced_records, indent=2, ensure_ascii=False)
                    + "\n",
                    encoding="utf-8",
                )
            except OSError as exc:
                QMessageBox.critical(
                    self,
                    "Could Not Sync Recovered Arrows",
                    f"Recovered arrows are visible in this gallery session, "
                    f"but could not be written to {SAVED_ARROWS_FILE}:\n{exc}",
                )

        self.all_arrow_records = valid_records
        self._apply_arrow_filters()

    @staticmethod
    def _normalize_record_payload(payload, collection_key):
        if isinstance(payload, list):
            return payload, 0
        if not isinstance(payload, dict):
            return [], 1

        nested = payload.get(collection_key, payload.get("records"))
        if isinstance(nested, (list, dict)):
            return GalleryWindow._normalize_record_payload(nested, collection_key)
        if collection_key == "arrows" and (
            "material_key" in payload or "point_weight_grains" in payload
        ):
            return [payload], 0

        records = []
        invalid_count = 0
        for record_key, record in payload.items():
            if not isinstance(record, dict):
                invalid_count += 1
                records.append(record)
                continue
            normalized = dict(record)
            normalized.setdefault("id", str(record_key))
            records.append(normalized)
        return records, invalid_count

    @staticmethod
    def _arrow_record_identity(record):
        return (
            "geometry",
            str(record.get("name", "")),
            str(record.get("material_key", "")),
            str(record.get("shaft_length_cm", record.get("length_cm", ""))),
            str(record.get("shaft_diameter_mm", record.get("outer_diameter_mm", ""))),
            str(record.get("wall_thickness_mm", "")),
            str(record.get("point_weight_grains", "")),
            str(record.get("fletching_type", record.get("fletch_key", ""))),
            str(record.get("fletching_length_in", "")),
            str(record.get("fletching_height_in", "")),
        )

    @staticmethod
    def _same_arrow_record(first, second):
        if first.get("id") and second.get("id"):
            return str(first["id"]) == str(second["id"])
        return GalleryWindow._arrow_record_identity(
            first
        ) == GalleryWindow._arrow_record_identity(second)

    def _apply_arrow_filters(self, *_):
        self._clear_layout(self.arrows_grid)
        self.arrow_cards = []
        query = self.arrow_search_input.text().strip().casefold()
        selected_material = self.arrow_material_filter.currentData()
        filtered_records = [
            record
            for record in self.all_arrow_records
            if query in str(record.get("name", "")).casefold()
            and (
                selected_material is None
                or record.get("material_key") == selected_material
            )
        ]

        if not filtered_records:
            message = (
                "No saved arrows yet. Save an arrow from the Arrow Builder to see it here."
                if not self.all_arrow_records
                else "No arrows match the current search and material filter."
            )
            empty_state = QLabel(message)
            empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_state.setWordWrap(True)
            empty_state.setStyleSheet(
                "font-size: 18px; color: #607d8b; padding: 40px;"
            )
            self.arrows_grid.addWidget(empty_state, 0, 0, 1, 2)
            self._update_match_highlights()
            return

        for index, record in enumerate(filtered_records):
            card = ArrowCard(record, self._open_arrow_detail)
            self.arrow_cards.append(card)
            self.arrows_grid.addWidget(card, index // 2, index % 2)
        self._update_match_highlights()

    def _open_bow_detail(self, bow_record):
        matched_arrows = [
            record
            for record in self.all_arrow_records
            if (
                (metrics := self._pair_metrics(bow_record, record))
                is not None
                and metrics["is_optimal"]
            )
        ]
        dialog = BowDetailDialog(
            record=bow_record,
            matched_arrows=matched_arrows,
            on_edit=self.on_edit_bow,
            on_match_arrow=self._match_arrow_for_bow,
            on_delete=self._delete_saved_bow,
            parent=self,
        )
        dialog.exec()

    def _open_arrow_detail(self, arrow_record):
        matched_bows = [
            record
            for record in self.all_bow_records
            if (
                (metrics := self._pair_metrics(record, arrow_record))
                is not None
                and metrics["is_optimal"]
            )
        ]
        dialog = ArrowDetailDialog(
            record=arrow_record,
            matched_bows=matched_bows,
            on_edit=self.on_edit_arrow,
            on_match_bow=self._match_bow_for_arrow,
            on_delete=self._delete_saved_arrow,
            parent=self,
        )
        dialog.exec()

    def _delete_saved_bow(self, record):
        return self._delete_saved_equipment(
            record,
            SAVED_BOWS_FILE,
            "bow",
            "bow",
        )

    def _delete_saved_arrow(self, record):
        return self._delete_saved_equipment(
            record,
            SAVED_ARROWS_FILE,
            "arrow",
            "arrow",
        )

    def _delete_saved_equipment(self, record, library_path, combination_key, kind):
        library_records = self._read_records_for_delete(
            library_path, f"{kind.title()} Library"
        )
        if library_records is None:
            return False

        record_index = next(
            (
                index
                for index, saved_record in enumerate(library_records)
                if saved_record == record
            ),
            None,
        )
        if record_index is None:
            record_index = next(
                (
                    index
                    for index, saved_record in enumerate(library_records)
                    if saved_record.get("name") == record.get("name")
                ),
                None,
            )
        if record_index is None:
            QMessageBox.information(
                self,
                f"{kind.title()} Not Found",
                f'The saved {kind} "{record.get("name", "")}" no longer exists.',
            )
            return False

        combination_records = self._read_records_for_delete(
            SAVED_COMBINATIONS_FILE, "Combinations Library"
        )
        if combination_records is None:
            return False
        matching_name = record.get("name")
        retained_combinations = [
            item
            for item in combination_records
            if not (
                isinstance(item.get(combination_key), dict)
                and item[combination_key].get("name") == matching_name
            )
        ]

        if (
            SAVED_COMBINATIONS_FILE.exists()
            and len(retained_combinations) != len(combination_records)
            and not self._write_records_for_delete(
                SAVED_COMBINATIONS_FILE,
                retained_combinations,
                "Could Not Clean Up Combinations",
            )
        ):
            return False

        del library_records[record_index]
        if not self._write_records_for_delete(
            library_path,
            library_records,
            f"Could Not Delete {kind.title()}",
        ):
            if (
                SAVED_COMBINATIONS_FILE.exists()
                and len(retained_combinations) != len(combination_records)
            ):
                self._write_records_for_delete(
                    SAVED_COMBINATIONS_FILE,
                    combination_records,
                    "Could Not Restore Combinations",
                )
            return False

        if (
            combination_key == "bow"
            and self.active_bow_record is not None
            and self.active_bow_record.get("name") == matching_name
        ):
            self.active_bow_record = None
        if (
            combination_key == "arrow"
            and self.active_arrow_record is not None
            and self.active_arrow_record.get("name") == matching_name
        ):
            self.active_arrow_record = None
        self.save_combination_button.setEnabled(
            self.active_bow_record is not None
            and self.active_arrow_record is not None
        )
        self.reload_bows()
        self.reload_arrows()
        self.reload_combinations()
        return True

    def _read_records_for_delete(self, path, title):
        if not path.exists():
            return []
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.critical(
                self,
                f"Could Not Read {title}",
                f"Could not read {path}:\n{exc}",
            )
            return None
        if not isinstance(records, list) or any(
            not isinstance(record, dict) for record in records
        ):
            QMessageBox.critical(
                self,
                f"Invalid {title}",
                f"{path} must contain a JSON list of objects.",
            )
            return None
        return records

    def _write_records_for_delete(self, path, records, title):
        try:
            path.write_text(
                json.dumps(records, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                title,
                f"Could not write {path}:\n{exc}",
            )
            return False
        return True

    def _match_arrow_for_bow(self, bow_record):
        arrows = self.all_arrow_records
        picker = MatchPickerDialog(
            title=f'Match an Arrow — {bow_record["name"]}',
            records=arrows,
            display_text=lambda arrow: (
                f'{arrow["name"]} — '
                f'{ArrowCard._arrow_data(arrow)["total_weight_grains"]:.1f} gr'
            ),
            is_match=lambda arrow: bool(
                (metrics := self._pair_metrics(bow_record, arrow))
                and metrics["is_optimal"]
            ),
            parent=self,
        )
        if picker.exec() != QDialog.DialogCode.Accepted:
            return False
        arrow_record = picker.selected_record()
        return (
            self._prompt_and_save_combination(bow_record, arrow_record)
            if arrow_record is not None
            else False
        )

    def _match_bow_for_arrow(self, arrow_record):
        bows = self.all_bow_records
        picker = MatchPickerDialog(
            title=f'Match a Bow — {arrow_record["name"]}',
            records=bows,
            display_text=lambda bow: (
                f'{bow["name"]} — {float(bow.get("draw_weight_lbs", 0.0)):.1f} lbs'
            ),
            is_match=lambda bow: bool(
                (metrics := self._pair_metrics(bow, arrow_record))
                and metrics["is_optimal"]
            ),
            parent=self,
        )
        if picker.exec() != QDialog.DialogCode.Accepted:
            return False
        bow_record = picker.selected_record()
        return (
            self._prompt_and_save_combination(bow_record, arrow_record)
            if bow_record is not None
            else False
        )

    def set_active_equipment(self, bow_record=None, arrow_record=None):
        self.active_bow_record = (
            dict(bow_record) if isinstance(bow_record, dict) else None
        )
        self.active_arrow_record = (
            dict(arrow_record) if isinstance(arrow_record, dict) else None
        )
        self.save_combination_button.setEnabled(
            self.active_bow_record is not None
            and self.active_arrow_record is not None
        )
        self._update_match_highlights()

    def _update_match_highlights(self):
        for card in self.arrow_cards:
            metrics = (
                self._pair_metrics(self.active_bow_record, card.record)
                if self.active_bow_record is not None
                else None
            )
            card.set_match_status(
                bool(metrics and metrics["is_optimal"]),
                "✓ Optimal Match for Active Bow",
            )

        for card in self.bow_cards:
            metrics = (
                self._pair_metrics(card.record, self.active_arrow_record)
                if self.active_arrow_record is not None
                else None
            )
            card.set_match_status(
                bool(metrics and metrics["is_optimal"]),
                "✓ Optimal Match for Active Arrow",
            )

    @staticmethod
    def _pair_metrics(bow_record, arrow_record):
        if not isinstance(bow_record, dict) or not isinstance(arrow_record, dict):
            return None
        try:
            arrow_data = ArrowCard._arrow_data(arrow_record)
            draw_weight_lbs = float(bow_record["draw_weight_lbs"])
            weight_ratio = (
                arrow_data["total_weight_grains"] / draw_weight_lbs
            )
            center_offset_mm = (
                float(bow_record.get("off_center_mm", 0.0))
                + arrow_data["outer_diameter_mm"] / 2.0
            )
            tuning = evaluate_spine_and_centershot(
                static_spine=arrow_data["static_spine"],
                arrow_length_cm=arrow_data["length_cm"],
                point_weight_grains=float(arrow_record["point_weight_grains"]),
                center_offset_mm=center_offset_mm,
                bow_draw_weight_lbs=draw_weight_lbs,
                draw_length_inches=float(bow_record["draw_length_inches"]),
            )
            arrow_mass_kg = arrow_data["total_weight_g"] / 1000.0
            arrow_energy_j = saved_bow_arrow_energy(
                bow_record, arrow_mass_kg
            )
            speed_mps = compute_launch_velocity(
                arrow_energy_joules=arrow_energy_j,
                arrow_mass_kg=arrow_mass_kg,
            )
            weight_in_range = 8.0 <= weight_ratio <= 13.0
            return {
                "dynamic_spine": tuning["dynamic_spine"],
                "recommended_spine": tuning["recommended_spine"],
                "spine_diff": tuning["spine_diff"],
                "grains_per_pound": weight_ratio,
                "weight_in_range": weight_in_range,
                "speed_mps": speed_mps,
                "speed_fps": speed_mps * 3.280839895,
                "is_optimal": (
                    tuning["tuning_status"] == "Optimal Match"
                    and weight_in_range
                ),
            }
        except (
            KeyError,
            TypeError,
            ValueError,
            ZeroDivisionError,
            OverflowError,
        ):
            return None

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _read_saved_combinations(self):
        if not SAVED_COMBINATIONS_FILE.exists():
            return []
        try:
            records = json.loads(
                SAVED_COMBINATIONS_FILE.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.critical(
                self,
                "Could Not Load Combinations",
                f"Could not read the combinations library:\n{exc}",
            )
            return None
        if not isinstance(records, list):
            QMessageBox.warning(
                self,
                "Invalid Combinations Library",
                "The combinations library must contain a JSON list.",
            )
            return None
        if any(
            not isinstance(item, dict)
            or not str(item.get("label", "")).strip()
            or not self._is_loadable_record(item.get("bow"))
            or not self._is_loadable_arrow_record(item.get("arrow"))
            or self._pair_metrics(item["bow"], item["arrow"]) is None
            for item in records
        ):
            QMessageBox.warning(
                self,
                "Invalid Combination Records",
                "The combinations library contains invalid or incomplete records.",
            )
            return None
        return records

    def reload_combinations(self):
        self._clear_layout(self.saved_combinations_layout)
        loaded_records = self._read_saved_combinations()
        self.saved_combinations = loaded_records or []
        if loaded_records is not None:
            for index, combination in enumerate(loaded_records):
                bow_record = combination["bow"]
                arrow_record = combination["arrow"]
                card = CombinationCard(
                    label=combination["label"],
                    bow_record=bow_record,
                    arrow_record=arrow_record,
                    metrics=self._pair_metrics(bow_record, arrow_record),
                    on_shoot=self.on_pair_selected,
                    on_remove=lambda item_index=index: (
                        self._delete_saved_combination(item_index)
                    ),
                )
                self.saved_combinations_layout.addWidget(card)

    def _save_active_combination(self):
        if (
            self.active_bow_record is None
            or self.active_arrow_record is None
        ):
            QMessageBox.information(
                self,
                "Select a Bow and Arrow",
                "Load an active bow and arrow before saving a combination.",
            )
            return
        self._prompt_and_save_combination(
            self.active_bow_record,
            self.active_arrow_record,
        )

    def _prompt_and_save_combination(self, bow_record, arrow_record):
        if not isinstance(bow_record, dict) or not isinstance(arrow_record, dict):
            return False
        initial_label = (
            f'{bow_record.get("name", "Bow")} + '
            f'{arrow_record.get("name", "Arrow")}'
        )
        label, accepted = QInputDialog.getText(
            self,
            "Save Combination",
            "Combination label:",
            text=initial_label,
        )
        label = label.strip()
        if not accepted:
            return False
        if not label:
            QMessageBox.information(
                self,
                "Label Required",
                "Enter a non-empty label for the combination.",
            )
            return False

        records = self._read_saved_combinations()
        if records is None:
            return False
        records.append(
            {
                "label": label,
                "bow": dict(bow_record),
                "arrow": dict(arrow_record),
            }
        )
        if not self._write_saved_combinations(records):
            return False
        self.reload_combinations()
        self.tabs.setCurrentWidget(self.combinations_page)
        return True

    def _delete_saved_combination(self, index):
        if not 0 <= index < len(self.saved_combinations):
            return
        answer = QMessageBox.question(
            self,
            "Remove Combination",
            f'Remove "{self.saved_combinations[index]["label"]}"?',
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        records = self._read_saved_combinations()
        if records is None:
            return
        if index >= len(records):
            return
        del records[index]
        if not self._write_saved_combinations(records):
            return
        self.reload_combinations()

    def _write_saved_combinations(self, records):
        try:
            SAVED_COMBINATIONS_FILE.write_text(
                json.dumps(records, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Could Not Save Combinations",
                f"Could not write the combinations library:\n{exc}",
            )
            return False
        return True

    @staticmethod
    def _is_loadable_record(record):
        if not isinstance(record, dict):
            return False
        if (
            not record.get("name")
            or record.get("style_key") not in BOW_STYLES
            or record.get("material_key") not in BOW_MATERIALS
            or record.get("backing_key") not in BOW_BACKINGS
            or record.get("belly_key", "None (Wood Belly)")
            not in BOW_BELLY_LAMINATES
            or not isinstance(record.get("user_stations"), list)
        ):
            return False
        try:
            numeric_values = (
                float(record["ntn_length_cm"]),
                float(record["brace_height_cm"]),
                float(record["draw_length_inches"]),
            )
            if not all(math.isfinite(value) for value in numeric_values):
                return False
            if numeric_values[0] <= 0 or numeric_values[1] < 0 or numeric_values[2] <= 0:
                return False
            stations = record["user_stations"]
            if not stations:
                return False
            for station in stations:
                if not isinstance(station, dict):
                    return False
                values = (
                    float(station["s_cm"]),
                    float(station["width_mm"]),
                    float(station["thickness_mm"]),
                )
                if not all(math.isfinite(value) for value in values):
                    return False
                if values[1] <= 0 or values[2] <= 0:
                    return False
        except (KeyError, TypeError, ValueError):
            return False
        return True

    @staticmethod
    def _is_loadable_arrow_record(record):
        if not isinstance(record, dict):
            return False
        fletch_key = record.get(
            "fletching_type", record.get("fletch_key")
        )
        if (
            not record.get("name")
            or record.get("material_key") not in ARROW_MATERIALS
            or fletch_key not in FLETCHING_SIZES
            or "point_weight_grains" not in record
            or not (
                "shaft_length_cm" in record
                or "length_cm" in record
            )
            or not (
                "shaft_diameter_mm" in record
                or "outer_diameter_mm" in record
            )
        ):
            return False
        try:
            length_cm = float(
                record.get("shaft_length_cm", record.get("length_cm"))
            )
            diameter_mm = float(
                record.get("shaft_diameter_mm", record.get("outer_diameter_mm"))
            )
            point_weight_grains = float(record["point_weight_grains"])
            optional_values = [
                float(value)
                for key in (
                    "total_weight_g",
                    "total_mass_g",
                    "total_weight_grains",
                    "total_mass_grains",
                    "spine",
                    "static_spine",
                )
                if (value := record.get(key)) is not None
            ]
            if not all(
                math.isfinite(value)
                for value in (
                    length_cm,
                    diameter_mm,
                    point_weight_grains,
                    *optional_values,
                )
            ):
                return False
            if (
                length_cm <= 0.0
                or diameter_mm <= 0.0
                or point_weight_grains <= 0.0
            ):
                return False
            material = get_arrow_material(record["material_key"])
            wall_thickness = record.get("wall_thickness_mm")
            if material["structure"] != "Solid":
                if wall_thickness is None:
                    return False
                wall_thickness = float(wall_thickness)
                if (
                    not math.isfinite(wall_thickness)
                    or wall_thickness <= 0.0
                    or wall_thickness >= diameter_mm / 2.0
                ):
                    return False
            for key, default in (
                ("fletching_length_in", FLETCHING_SIZES[fletch_key]["length_in"]),
                ("fletching_height_in", FLETCHING_SIZES[fletch_key]["height_in"]),
            ):
                value = float(record.get(key, default))
                if not math.isfinite(value) or value <= 0.0:
                    return False
            for key in ("foc_percent", "dynamic_spine"):
                value = record.get(key)
                if value is not None:
                    value = float(value)
                    if not math.isfinite(value):
                        return False
            if not math.isfinite(
                float(record.get("fletching_helix_angle_deg", 0.0))
            ):
                return False
        except (TypeError, ValueError):
            return False
        return True
