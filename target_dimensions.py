import json
import math
import random
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arrow_dimensions import (
    ArrowDimensionsWindow,
    FLETCHING_SIZES,
    calculate_arrow_properties,
    create_default_arrow_configuration,
    recalculate_arrow_record,
)
from arrow_material import ARROW_MATERIALS, get_arrow_material
from bow_material import BOW_MATERIALS
from flight_archery import (
    G,
    calculate_dispersion_angle_rad,
    calculate_static_spine,
    compute_launch_velocity,
    evaluate_spine_and_centershot,
    simulate_arrow_flight,
)


BOARD_SIZE_CM = 150.0
BOARD_HALF_SIZE_CM = BOARD_SIZE_CM / 2.0
TARGET_CENTER_HEIGHT_M = BOARD_SIZE_CM / 200.0
MAX_SHOTS = 5
SAVED_BOWS_FILE = Path("saved_bows.json")
SAVED_ARROWS_FILE = Path("saved_arrows.json")
CUSTOM_BOW_ENTRY = "Custom / Quick Bow (Manual Weight)"
TEMPORARY_ARROW_ENTRY = "Custom / Temporary Arrow (Full Physics)"
LBS_TO_NEWTONS = 4.448221615
MANUAL_BOW_EFFICIENCY = 0.75


def saved_bow_arrow_energy(bow_record: dict, arrow_mass_kg: float) -> float:
    stored_energy_j = float(bow_record["stored_energy_j"])
    virtual_mass_kg = float(bow_record["virtual_limb_mass_g"]) / 1000.0
    material = BOW_MATERIALS.get(bow_record.get("material_key"))
    if (
        material is None
        or not math.isfinite(stored_energy_j)
        or stored_energy_j < 0.0
        or not math.isfinite(virtual_mass_kg)
        or virtual_mass_kg < 0.0
        or not math.isfinite(arrow_mass_kg)
        or arrow_mass_kg <= 0.0
    ):
        raise ValueError("Saved bow or arrow contains invalid energy or mass data.")
    return (
        material["elastic_recovery_eff"]
        * stored_energy_j
        * (arrow_mass_kg / (arrow_mass_kg + virtual_mass_kg))
    )


class LiveSightCanvas(QWidget):
    HORIZONTAL_FOV_DEG = 18.0
    VERTICAL_MIN_DEG = -3.0
    VERTICAL_MAX_DEG = 9.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.setMinimumWidth(440)
        self.distance_m = 30.0
        self.aim_horiz_deg = 0.0
        self.aim_vert_deg = 0.0
        self.aim_horizontal_m = 0.0
        self.aim_vertical_m = 0.0
        self.update()

    def set_sight_picture(
        self,
        distance_m: float,
        aim_horiz_deg: float,
        aim_vert_deg: float,
        aim_horizontal_m: float,
        aim_vertical_m: float,
    ):
        self.distance_m = distance_m
        self.aim_horiz_deg = aim_horiz_deg
        self.aim_vert_deg = aim_vert_deg
        self.aim_horizontal_m = aim_horizontal_m
        self.aim_vertical_m = aim_vertical_m
        self.update()

    def sizeHint(self):
        return QSize(600, 210)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f4f6f8"))

        margin_left = 42.0
        margin_right = 18.0
        margin_top = 18.0
        margin_bottom = 38.0
        view = QRectF(
            margin_left,
            margin_top,
            max(1.0, self.width() - margin_left - margin_right),
            max(1.0, self.height() - margin_top - margin_bottom),
        )
        horizontal_scale = view.width() / self.HORIZONTAL_FOV_DEG
        vertical_scale = view.height() / (
            self.VERTICAL_MAX_DEG - self.VERTICAL_MIN_DEG
        )
        pixels_per_degree = min(horizontal_scale, vertical_scale)
        view_width = self.HORIZONTAL_FOV_DEG * pixels_per_degree
        view_height = (
            self.VERTICAL_MAX_DEG - self.VERTICAL_MIN_DEG
        ) * pixels_per_degree
        view = QRectF(
            view.center().x() - view_width / 2.0,
            view.center().y() - view_height / 2.0,
            view_width,
            view_height,
        )

        def point_for_angle(horizontal_deg, vertical_deg):
            return QPointF(
                view.center().x() + horizontal_deg * pixels_per_degree,
                view.center().y() - (vertical_deg - 3.0) * pixels_per_degree,
            )

        painter.setPen(QPen(QColor("#c5cdd4"), 1.0))
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.drawRoundedRect(view, 4.0, 4.0)

        for angle in (-8, -6, -4, -2, 0, 2, 4, 6, 8):
            tick_x = point_for_angle(angle, 0.0).x()
            painter.setPen(QPen(QColor("#dce2e7"), 1.0))
            painter.drawLine(
                QPointF(tick_x, view.top()),
                QPointF(tick_x, view.bottom()),
            )
            painter.setPen(QPen(QColor("#65717b")))
            painter.drawLine(
                QPointF(tick_x, view.bottom() - 3.0),
                QPointF(tick_x, view.bottom() + 2.0),
            )
            painter.drawText(
                QRectF(tick_x - 20.0, view.bottom() + 4.0, 40.0, 16.0),
                Qt.AlignmentFlag.AlignCenter,
                f"{angle:+d}°" if angle else "0°",
            )

        for angle in (-2, 0, 2, 4, 6, 8):
            tick_y = point_for_angle(0.0, angle).y()
            painter.setPen(QPen(QColor("#e4e9ed"), 1.0))
            painter.drawLine(
                QPointF(view.left(), tick_y),
                QPointF(view.right(), tick_y),
            )
            painter.setPen(QPen(QColor("#65717b")))
            painter.drawText(
                QRectF(2.0, tick_y - 8.0, margin_left - 6.0, 16.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{angle:+d}°" if angle else "0°",
            )

        target_angular_size_deg = math.degrees(
            2.0 * math.atan2(0.75, self.distance_m)
        )
        target_size_px = target_angular_size_deg * pixels_per_degree
        target_center = point_for_angle(0.0, 0.0)
        target_rect = QRectF(
            target_center.x() - target_size_px / 2.0,
            target_center.y() - target_size_px / 2.0,
            target_size_px,
            target_size_px,
        )
        painter.setPen(QPen(QColor("#52616b"), 1.0))
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.drawRect(target_rect)

        ring_colors = (
            "#f4d46f",
            "#f9edbd",
            "#f4df9b",
            "#f6e8b8",
            "#efc0bc",
            "#f4d8d5",
            "#c7e0f1",
            "#dcecf7",
            "#ffffff",
            "#f4f5f6",
        )
        for index, color in enumerate(ring_colors):
            ring_side = target_size_px * (1.0 - index / 10.0)
            ring_rect = QRectF(
                target_center.x() - ring_side / 2.0,
                target_center.y() - ring_side / 2.0,
                ring_side,
                ring_side,
            )
            painter.setPen(QPen(QColor("#ffffff"), 0.8))
            painter.setBrush(QBrush(QColor(color)))
            painter.drawEllipse(ring_rect)

        ground_angle_deg = -math.degrees(
            math.atan2(0.75, self.distance_m)
        )
        ground_point = point_for_angle(0.0, ground_angle_deg)
        painter.setPen(QPen(QColor("#607d8b"), 1.5))
        painter.drawLine(
            QPointF(view.left(), ground_point.y()),
            QPointF(view.right(), ground_point.y()),
        )
        painter.setPen(QPen(QColor("#455a64")))
        painter.drawText(
            QRectF(view.left() + 5.0, ground_point.y() + 2.0, 130.0, 15.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "Ground (target bottom)",
        )

        raw_aim_point = point_for_angle(
            self.aim_horiz_deg,
            self.aim_vert_deg,
        )
        aim_point = QPointF(
            min(max(raw_aim_point.x(), view.left() + 7.0), view.right() - 7.0),
            min(max(raw_aim_point.y(), view.top() + 7.0), view.bottom() - 7.0),
        )
        outside_x = raw_aim_point.x() < view.left() or raw_aim_point.x() > view.right()
        outside_y = raw_aim_point.y() < view.top() or raw_aim_point.y() > view.bottom()
        painter.setPen(QPen(QColor("#1565c0"), 2.5))
        painter.drawLine(
            QPointF(aim_point.x() - 7.0, aim_point.y() - 7.0),
            QPointF(aim_point.x() + 7.0, aim_point.y() + 7.0),
        )
        painter.drawLine(
            QPointF(aim_point.x() - 7.0, aim_point.y() + 7.0),
            QPointF(aim_point.x() + 7.0, aim_point.y() - 7.0),
        )
        if outside_x or outside_y:
            arrow_direction = QPointF(
                1.0 if outside_x and self.aim_horiz_deg > 0 else
                -1.0 if outside_x else 0.0,
                -1.0 if outside_y and self.aim_vert_deg > 3.0 else
                1.0 if outside_y else 0.0,
            )
            arrow_tip = QPointF(
                aim_point.x() + arrow_direction.x() * 11.0,
                aim_point.y() + arrow_direction.y() * 11.0,
            )
            arrow_base = QPointF(
                aim_point.x() + arrow_direction.x() * 3.0,
                aim_point.y() + arrow_direction.y() * 3.0,
            )
            side_vector = QPointF(
                -arrow_direction.y() * 4.0,
                arrow_direction.x() * 4.0,
            )
            painter.drawPolygon(
                QPolygonF(
                    [
                        arrow_tip,
                        QPointF(
                            arrow_base.x() + side_vector.x(),
                            arrow_base.y() + side_vector.y(),
                        ),
                        QPointF(
                            arrow_base.x() - side_vector.x(),
                            arrow_base.y() - side_vector.y(),
                        ),
                    ]
                )
            )

        vertical_direction = "Above" if self.aim_vertical_m >= 0 else "Below"
        horizontal_direction = "Right" if self.aim_horizontal_m >= 0 else "Left"
        readout = (
            f"Aim: {abs(self.aim_vertical_m):.2f} m {vertical_direction}, "
            f"{abs(self.aim_horizontal_m):.2f} m {horizontal_direction} "
            f"({self.aim_vert_deg:+.2f}° / {self.aim_horiz_deg:+.2f}°)"
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(255, 255, 255, 225)))
        readout_rect = QRectF(
            view.left() + 7.0,
            view.top() + 6.0,
            min(view.width() - 14.0, 370.0),
            20.0,
        )
        painter.drawRoundedRect(readout_rect, 3.0, 3.0)
        painter.setPen(QPen(QColor("#1565c0")))
        painter.drawText(readout_rect, Qt.AlignmentFlag.AlignCenter, readout)
        painter.end()


class TargetCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 360)
        self._shots = []
        self._dispersion_circle = None
        self._telemetry = None
        self._status_message = "Set your shot and select Shoot!"

    def sizeHint(self):
        return QSize(440, 440)

    def set_shots(self, shots: list[dict], telemetry: dict | None = None):
        self._shots = list(shots)
        self._telemetry = telemetry
        self._dispersion_circle = None
        if self._shots:
            latest_shot = self._shots[-1]
            dispersion_x_cm = latest_shot.get("deterministic_dx_cm")
            dispersion_y_cm = latest_shot.get("deterministic_dy_cm")
            dispersion_radius_cm = latest_shot.get("group_radius_90_cm")
            if (
                dispersion_x_cm is not None
                and dispersion_y_cm is not None
                and dispersion_radius_cm is not None
                and dispersion_radius_cm > 0
                and all(
                    math.isfinite(value)
                    for value in (
                        dispersion_x_cm,
                        dispersion_y_cm,
                        dispersion_radius_cm,
                    )
                )
            ):
                gap_x_cm = max(
                    0.0, abs(dispersion_x_cm) - BOARD_HALF_SIZE_CM
                )
                gap_y_cm = max(
                    0.0, abs(dispersion_y_cm) - BOARD_HALF_SIZE_CM
                )
                if math.hypot(gap_x_cm, gap_y_cm) <= dispersion_radius_cm:
                    self._dispersion_circle = (
                        dispersion_x_cm,
                        dispersion_y_cm,
                        dispersion_radius_cm,
                    )
            self._status_message = ""
        else:
            self._status_message = "Set your shot and select Shoot!"
        self.update()

    def _draw_hit_marker(self, painter, center, side, shot, is_latest):
        hit_x_cm = shot["impact_dx_cm"]
        hit_y_cm = shot["impact_dy_cm"]
        scale = side / BOARD_SIZE_CM
        impact_point = QPointF(
            center.x() + hit_x_cm * scale,
            center.y() - hit_y_cm * scale,
        )
        radius_px = 6.0 if is_latest else 4.5
        color = "#e53935" if is_latest else "#455a64"

        painter.setPen(QPen(QColor("#263238"), 1.0))
        painter.setBrush(QBrush(QColor(color)))
        painter.drawEllipse(impact_point, radius_px, radius_px)
        painter.setPen(QPen(QColor("#ffffff")))
        marker_font = painter.font()
        marker_font.setBold(True)
        marker_font.setPointSize(7)
        painter.setFont(marker_font)
        marker_rect = QRectF(
            impact_point.x() - radius_px,
            impact_point.y() - radius_px,
            2.0 * radius_px,
            2.0 * radius_px,
        )
        painter.drawText(
            marker_rect,
            Qt.AlignmentFlag.AlignCenter,
            str(shot["shot_number"]),
        )

        if is_latest:
            coordinate_text = f"({hit_x_cm:+.1f}, {hit_y_cm:+.1f}) cm"
            label_width = 112.0
            text_rect = QRectF(
                impact_point.x() + 9.0,
                impact_point.y() - 23.0,
                label_width,
                20.0,
            )
            board_left = center.x() - side / 2.0 + 3.0
            board_right = center.x() + side / 2.0 - label_width - 3.0
            text_rect.moveLeft(
                min(
                    max(text_rect.left(), board_left),
                    board_right,
                )
            )
            text_rect.moveTop(
                min(
                    max(text_rect.top(), center.y() - side / 2.0 + 3.0),
                    center.y() + side / 2.0 - 23.0,
                )
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 220)))
            painter.drawRoundedRect(text_rect, 3.0, 3.0)
            painter.setPen(QPen(QColor("#27313a")))
            painter.drawText(
                text_rect, Qt.AlignmentFlag.AlignCenter, coordinate_text
            )

    def _draw_edge_miss(self, painter, board, center, side, shot):
        miss_x_cm = shot.get("miss_dx_cm") or 0.0
        miss_y_cm = shot.get("miss_dy_cm") or 0.0
        direction_x = miss_x_cm
        direction_y = -miss_y_cm
        direction_length = math.hypot(direction_x, direction_y)
        if direction_length == 0.0:
            direction_y = 1.0
            direction_length = 1.0
        unit_x = direction_x / direction_length
        unit_y = direction_y / direction_length

        max_component_cm = max(abs(miss_x_cm), abs(miss_y_cm), 1.0)
        edge_offset_cm = BOARD_HALF_SIZE_CM - 1.0
        edge_scale = edge_offset_cm / max_component_cm
        scale = side / BOARD_SIZE_CM
        edge_point = QPointF(
            center.x() + miss_x_cm * edge_scale * scale,
            center.y() - miss_y_cm * edge_scale * scale,
        )
        tip = QPointF(edge_point.x() + unit_x * 5.0, edge_point.y() + unit_y * 5.0)
        tip_base = QPointF(tip.x() - unit_x * 8.0, tip.y() - unit_y * 8.0)
        perpendicular = QPointF(-unit_y * 3.5, unit_x * 3.5)

        painter.setPen(QPen(QColor("#b71c1c"), 2.0))
        painter.drawLine(tip_base, tip)
        painter.setPen(QPen(QColor("#8e1717"), 1.0))
        painter.setBrush(QBrush(QColor("#c62828")))
        painter.drawPolygon(
            QPolygonF(
                [
                    tip,
                    QPointF(
                        tip_base.x() + perpendicular.x(),
                        tip_base.y() + perpendicular.y(),
                    ),
                    QPointF(
                        tip_base.x() - perpendicular.x(),
                        tip_base.y() - perpendicular.y(),
                    ),
                ]
            )
        )

        label = shot["miss_tag"]
        label_width = min(board.width() - 8.0, max(64.0, len(label) * 6.0))
        label_height = 18.0
        if unit_x > 0.2:
            label_left = edge_point.x() - label_width - 7.0
        elif unit_x < -0.2:
            label_left = edge_point.x() + 7.0
        else:
            label_left = edge_point.x() - label_width / 2.0
        if unit_y > 0.2:
            label_top = edge_point.y() - label_height - 5.0
        elif unit_y < -0.2:
            label_top = edge_point.y() + 5.0
        else:
            label_top = edge_point.y() - label_height / 2.0
        label_rect = QRectF(label_left, label_top, label_width, label_height)
        label_rect.moveLeft(
            min(
                max(label_rect.left(), board.left() + 3.0),
                board.right() - label_width - 3.0,
            )
        )
        label_rect.moveTop(
            min(
                max(label_rect.top(), board.top() + 3.0),
                board.bottom() - label_height - 3.0,
            )
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(255, 255, 255, 220)))
        painter.drawRoundedRect(label_rect, 3.0, 3.0)
        painter.setPen(QPen(QColor("#9f1d1d")))
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, label)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f4f6f8"))

        margin = 20.0
        header_height = 42.0
        side = min(
            self.width() - 2.0 * margin,
            self.height() - 2.0 * margin - header_height,
        )
        board = QRectF(
            (self.width() - side) / 2.0,
            margin + header_height,
            side,
            side,
        )
        self._draw_telemetry_header(painter, margin)
        painter.setPen(QPen(QColor("#b8c0c8"), 1.0))
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.drawRect(board)

        colors = (
            "#f4f5f6",
            "#ffffff",
            "#dcecf7",
            "#c7e0f1",
            "#f4d8d5",
            "#efc0bc",
            "#f6e8b8",
            "#f4df9b",
            "#f9edbd",
            "#f2d46f",
        )
        center = board.center()
        for ring_index, color in enumerate(colors):
            diameter = side * (1.0 - ring_index / 10.0)
            ring = QRectF(
                center.x() - diameter / 2.0,
                center.y() - diameter / 2.0,
                diameter,
                diameter,
            )
            painter.setPen(QPen(QColor("#ffffff"), 1.0))
            painter.setBrush(QBrush(QColor(color)))
            painter.drawEllipse(ring)

        painter.setPen(QPen(QColor(91, 103, 113, 120), 1.0))
        crosshair = side * 0.035
        painter.drawLine(
            QPointF(center.x() - crosshair, center.y()),
            QPointF(center.x() + crosshair, center.y()),
        )
        painter.drawLine(
            QPointF(center.x(), center.y() - crosshair),
            QPointF(center.x(), center.y() + crosshair),
        )

        if self._dispersion_circle is not None:
            dispersion_x_cm, dispersion_y_cm, radius_cm = self._dispersion_circle
            scale = side / BOARD_SIZE_CM
            dispersion_center = QPointF(
                center.x() + dispersion_x_cm * scale,
                center.y() - dispersion_y_cm * scale,
            )
            radius_px = radius_cm * scale
            painter.setPen(
                QPen(
                    QColor(91, 103, 113, 150),
                    1.25,
                    Qt.PenStyle.DashLine,
                )
            )
            painter.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            painter.drawEllipse(
                QRectF(
                    dispersion_center.x() - radius_px,
                    dispersion_center.y() - radius_px,
                    2.0 * radius_px,
                    2.0 * radius_px,
                )
            )

        for shot_index, shot in enumerate(self._shots):
            is_latest = shot_index == len(self._shots) - 1
            if shot["in_bounds"]:
                self._draw_hit_marker(
                    painter, center, side, shot, is_latest
                )
            else:
                self._draw_edge_miss(painter, board, center, side, shot)

        if self._status_message:
            painter.setPen(QPen(QColor("#4b5560")))
            status_rect = QRectF(
                board.left() + 8.0,
                board.top() + 8.0,
                board.width() - 16.0,
                24.0,
            )
            painter.drawText(
                status_rect,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                self._status_message,
            )

        painter.end()

    def _draw_telemetry_header(self, painter, margin):
        telemetry = self._telemetry or {}
        impact_speed = telemetry.get("impact_speed_mps")
        impact_energy = telemetry.get("impact_energy_j")
        flight_time = telemetry.get("flight_time_s")
        launch_speed = telemetry.get("v0_mps")
        initial_energy = telemetry.get("initial_energy_j")
        values = (
            (
                f"Impact: {impact_speed:.1f} m/s ({impact_energy:.1f} J)"
                if impact_speed is not None and impact_energy is not None
                else "Impact: —"
            ),
            (
                f"Air Time: {flight_time:.2f} s"
                if flight_time is not None
                else "Air Time: —"
            ),
            (
                f"Launch: {launch_speed:.1f} m/s ({initial_energy:.1f} J)"
                if launch_speed is not None and initial_energy is not None
                else "Launch: —"
            ),
        )
        available_width = self.width() - 2.0 * margin
        cell_width = available_width / len(values)
        header_font = painter.font()
        header_font.setPointSizeF(8.0)
        header_font.setBold(True)
        painter.setFont(header_font)

        for index, value in enumerate(values):
            rect = QRectF(
                margin + index * cell_width + 2.0,
                7.0,
                cell_width - 4.0,
                28.0,
            )
            painter.setPen(QPen(QColor("#c5cdd4"), 1.0))
            painter.setBrush(QBrush(QColor("#ffffff")))
            painter.drawRoundedRect(rect, 4.0, 4.0)
            painter.setPen(QPen(QColor("#33414d")))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, value)


class WindRoseCanvas(QWidget):
    def __init__(self, selected_hour=12, parent=None):
        super().__init__(parent)
        self.setMinimumSize(250, 250)
        self.selected_hour = selected_hour

    def set_selected_hour(self, hour):
        self.selected_hour = hour
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        radius = min(self.width(), self.height()) * 0.34
        painter.setPen(QPen(QColor("#c5cdd4"), 1.4))
        painter.setBrush(QBrush(QColor("#f8fafb")))
        painter.drawEllipse(center, radius, radius)

        for hour in range(1, 13):
            angle = math.radians((hour % 12) * 30.0 - 90.0)
            unit = QPointF(math.cos(angle), math.sin(angle))
            perpendicular = QPointF(-unit.y(), unit.x())
            start = QPointF(
                center.x() + unit.x() * radius * 0.88,
                center.y() + unit.y() * radius * 0.88,
            )
            tip = QPointF(
                center.x() + unit.x() * radius * 0.23,
                center.y() + unit.y() * radius * 0.23,
            )
            color = QColor("#1565c0" if hour == self.selected_hour else "#62717d")
            painter.setPen(QPen(color, 2.8 if hour == self.selected_hour else 1.7))
            painter.drawLine(start, tip)
            head_base = QPointF(
                tip.x() + unit.x() * 9.0,
                tip.y() + unit.y() * 9.0,
            )
            painter.drawLine(
                tip,
                QPointF(
                    head_base.x() + perpendicular.x() * 5.0,
                    head_base.y() + perpendicular.y() * 5.0,
                ),
            )
            painter.drawLine(
                tip,
                QPointF(
                    head_base.x() - perpendicular.x() * 5.0,
                    head_base.y() - perpendicular.y() * 5.0,
                ),
            )
            label_point = QPointF(
                center.x() + unit.x() * radius * 1.16,
                center.y() + unit.y() * radius * 1.16,
            )
            label_rect = QRectF(label_point.x() - 13.0, label_point.y() - 10.0, 26.0, 20.0)
            painter.setPen(QPen(color))
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, str(hour))

        painter.setPen(QPen(QColor("#263238"), 1.0))
        painter.setBrush(QBrush(QColor("#263238")))
        painter.drawEllipse(center, 4.0, 4.0)
        painter.end()

    def mousePressEvent(self, event):
        center_x = self.width() / 2.0
        center_y = self.height() / 2.0
        dx = event.position().x() - center_x
        dy = event.position().y() - center_y
        distance = math.hypot(dx, dy)
        radius = min(self.width(), self.height()) * 0.34
        if radius * 0.15 <= distance <= radius * 1.25:
            angle_deg = (math.degrees(math.atan2(dy, dx)) + 90.0) % 360.0
            hour_index = int(round(angle_deg / 30.0)) % 12
            self.set_selected_hour(12 if hour_index == 0 else hour_index)
        super().mousePressEvent(event)


class WindDialog(QDialog):
    def __init__(self, speed_mps=0.0, clock_hour=12, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Wind")
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("Select a wind direction. The arrows point inward toward the archer.")
        )
        self.wind_rose = WindRoseCanvas(clock_hour)
        layout.addWidget(self.wind_rose, 1)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Wind speed:"))
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.0, 30.0)
        self.speed_spin.setSingleStep(0.5)
        self.speed_spin.setValue(speed_mps)
        self.speed_spin.setSuffix(" m/s")
        controls.addWidget(self.speed_spin)
        self.clear_button = QPushButton("Clear / 0 m/s")
        self.clear_button.clicked.connect(self._clear_wind)
        controls.addWidget(self.clear_button)
        layout.addLayout(controls)

        self.confirm_button = QPushButton("Confirm")
        self.confirm_button.clicked.connect(self.accept)
        layout.addWidget(self.confirm_button)

    def _clear_wind(self):
        self.speed_spin.setValue(0.0)
        self.wind_rose.set_selected_hour(12)


class TrajectoryGraphCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(720, 300)
        self.graph_data = None
        self.extra_behind_m = 25.0

    def set_graph_data(self, graph_data, extra_behind_m):
        self.graph_data = graph_data
        self.extra_behind_m = extra_behind_m
        self.update()

    def _graph_domain_maxima(self, graph_data):
        x_max_m = (
            graph_data["target_distance_m"] + self.extra_behind_m
        )
        max_trajectory_height_m = max(
            graph_data["max_height_m"],
            max(point[1] for point in graph_data["trajectory"]),
        )
        y_max_m = max(
            0.33 * graph_data["target_distance_m"],
            max_trajectory_height_m * 1.15,
            2.0,
        )
        return x_max_m, y_max_m

    def _rectangular_plot_rect(self, x_max_m, y_max_m):
        left_margin = 68.0
        right_margin = 22.0
        top_margin = 24.0
        bottom_margin = 58.0
        available_width = self.width() - left_margin - right_margin
        available_height = self.height() - top_margin - bottom_margin
        scale = min(
            available_width / x_max_m,
            available_height / y_max_m,
        )
        plot_width = x_max_m * scale
        plot_height = y_max_m * scale
        return QRectF(
            left_margin + (available_width - plot_width) / 2.0,
            top_margin + (available_height - plot_height) / 2.0,
            plot_width,
            plot_height,
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))

        if self.graph_data is None:
            painter.setPen(QPen(QColor("#58636d")))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No trajectory data available.",
            )
            painter.end()
            return

        graph_data = self.graph_data
        target_distance_m = graph_data["target_distance_m"]
        x_max_m, y_max_m = self._graph_domain_maxima(graph_data)
        trajectory = graph_data["trajectory"]
        trajectory_samples = graph_data["trajectory_samples"]
        visible_trajectory = []
        previous_point = None
        for point in trajectory:
            if point[0] <= x_max_m:
                visible_trajectory.append(point)
                previous_point = point
                continue
            if previous_point is not None and point[0] > previous_point[0]:
                fraction = (x_max_m - previous_point[0]) / (
                    point[0] - previous_point[0]
                )
                visible_trajectory.append(
                    (
                        x_max_m,
                        previous_point[1]
                        + fraction * (point[1] - previous_point[1]),
                    )
                )
            break
        if not visible_trajectory:
            visible_trajectory = [(0.0, graph_data["release_height_m"])]

        plot = self._rectangular_plot_rect(x_max_m, y_max_m)
        scale = plot.width() / x_max_m

        def map_point(x_m, y_m):
            return QPointF(
                plot.left() + x_m * scale,
                plot.bottom() - y_m * scale,
            )

        painter.setPen(QPen(QColor("#dce2e7"), 1.0))
        painter.setBrush(QBrush(QColor("#fbfcfd")))
        painter.drawRect(plot)

        tick_step = (
            2.0
            if x_max_m <= 20.0
            else 5.0
            if x_max_m <= 60.0
            else 10.0
            if x_max_m <= 120.0
            else 20.0
        )
        tick_font = painter.font()
        tick_font.setPointSize(8)
        painter.setFont(tick_font)
        tick_x = 0.0
        while tick_x <= x_max_m + 1e-8:
            point = map_point(tick_x, 0.0)
            painter.setPen(QPen(QColor("#e4e9ed"), 1.0))
            painter.drawLine(
                QPointF(point.x(), plot.top()),
                QPointF(point.x(), plot.bottom()),
            )
            painter.setPen(QPen(QColor("#47525c")))
            painter.drawText(
                QRectF(point.x() - 22.0, plot.bottom() + 5.0, 44.0, 18.0),
                Qt.AlignmentFlag.AlignCenter,
                f"{tick_x:.0f}",
            )
            tick_x += tick_step

        tick_y = 0.0
        while tick_y <= y_max_m + 1e-8:
            point = map_point(0.0, tick_y)
            painter.setPen(
                QPen(
                    QColor("#b6c0c8")
                    if abs(tick_y) < 1e-8
                    else QColor("#e4e9ed"),
                    1.0,
                )
            )
            painter.drawLine(
                QPointF(plot.left(), point.y()),
                QPointF(plot.right(), point.y()),
            )
            painter.setPen(QPen(QColor("#47525c")))
            painter.drawText(
                QRectF(20.0, point.y() - 9.0, 42.0, 18.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{tick_y:.0f}",
            )
            tick_y += tick_step

        painter.save()
        painter.setClipRect(plot)
        trajectory_path = QPainterPath()
        plotted_points = [
            map_point(x_m, y_m) for x_m, y_m in visible_trajectory
        ]
        trajectory_path.moveTo(plotted_points[0])
        for index in range(len(plotted_points) - 1):
            previous = plotted_points[max(0, index - 1)]
            start = plotted_points[index]
            end = plotted_points[index + 1]
            following = plotted_points[
                min(len(plotted_points) - 1, index + 2)
            ]
            control_one = QPointF(
                start.x() + (end.x() - previous.x()) / 6.0,
                start.y() + (end.y() - previous.y()) / 6.0,
            )
            control_two = QPointF(
                end.x() - (following.x() - start.x()) / 6.0,
                end.y() - (following.y() - start.y()) / 6.0,
            )
            trajectory_path.cubicTo(control_one, control_two, end)
        painter.setPen(QPen(QColor("#1976d2"), 2.0))
        painter.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        painter.drawPath(trajectory_path)

        sample_brush = QBrush(QColor("#0d47a1"))
        painter.setPen(QPen(QColor("#ffffff"), 0.8))
        painter.setBrush(sample_brush)
        for x_m, y_m in trajectory_samples:
            if 0.0 <= x_m <= x_max_m and 0.0 <= y_m <= y_max_m:
                painter.drawEllipse(map_point(x_m, y_m), 2.5, 2.5)

        target_bottom = map_point(target_distance_m, 0.0)
        target_top = map_point(target_distance_m, BOARD_SIZE_CM / 100.0)
        painter.setPen(QPen(QColor("#d32f2f"), 3.0))
        painter.drawLine(target_bottom, target_top)
        target_center = map_point(target_distance_m, TARGET_CENTER_HEIGHT_M)
        painter.setPen(QPen(QColor("#d32f2f"), 2.0))
        painter.drawLine(
            QPointF(target_center.x() - 7.0, target_center.y()),
            QPointF(target_center.x() + 7.0, target_center.y()),
        )
        painter.restore()

        label_x = min(
            target_top.x() + 7.0,
            plot.right() - 92.0,
        )
        label_y = max(plot.top() + 3.0, target_top.y() - 20.0)
        target_label = QRectF(label_x, label_y, 88.0, 18.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(255, 255, 255, 220)))
        painter.drawRoundedRect(target_label, 3.0, 3.0)
        painter.setPen(QPen(QColor("#b71c1c")))
        painter.drawText(
            target_label,
            Qt.AlignmentFlag.AlignCenter,
            "Target (1.5m)",
        )

        axis_font = painter.font()
        axis_font.setPointSize(9)
        axis_font.setBold(True)
        painter.setFont(axis_font)
        painter.setPen(QPen(QColor("#34404a")))
        painter.drawText(
            QRectF(plot.left(), self.height() - 25.0, plot.width(), 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "Distance from shooter (m)",
        )
        painter.save()
        painter.translate(17.0, plot.center().y())
        painter.rotate(-90.0)
        painter.drawText(
            QRectF(-plot.height() / 2.0, -9.0, plot.height(), 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "Height above ground (m)",
        )
        painter.restore()
        painter.end()


class CombinedTrajectoryGraphCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(720, 520)
        self.graph_data = None
        self.extra_behind_m = 25.0

    def set_graph_data(self, graph_data, extra_behind_m):
        self.graph_data = graph_data
        self.extra_behind_m = extra_behind_m
        self.update()

    @staticmethod
    def _nice_tick_step(maximum, divisions=4):
        raw_step = max(maximum / divisions, 1e-6)
        magnitude = 10.0 ** math.floor(math.log10(raw_step))
        normalized = raw_step / magnitude
        if normalized <= 1.0:
            multiplier = 1.0
        elif normalized <= 2.0:
            multiplier = 2.0
        elif normalized <= 5.0:
            multiplier = 5.0
        else:
            multiplier = 10.0
        return multiplier * magnitude

    @staticmethod
    def _visible_points(points, x_max_m):
        visible = []
        previous = None
        for point in points:
            if point[0] <= x_max_m:
                visible.append(point)
                previous = point
                continue
            if previous is not None and point[0] > previous[0]:
                fraction = (x_max_m - previous[0]) / (point[0] - previous[0])
                visible.append(
                    tuple(
                        previous[index]
                        + fraction * (point[index] - previous[index])
                        for index in range(3)
                    )
                )
            break
        return visible

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        if self.graph_data is None:
            painter.setPen(QPen(QColor("#58636d")))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No trajectory data available.",
            )
            painter.end()
            return

        data = self.graph_data
        trajectory = data.get("trajectory_3d")
        if not trajectory:
            trajectory = [(x, y, 0.0) for x, y in data["trajectory"]]
        samples = data.get("trajectory_samples_3d")
        if not samples:
            samples = [(x, y, 0.0) for x, y in data["trajectory_samples"]]

        target_distance_m = data["target_distance_m"]
        x_max_m = target_distance_m + self.extra_behind_m
        y_max_m = max(
            1.5,
            0.33 * target_distance_m,
            data["max_height_m"] * 1.15,
            max(point[1] for point in trajectory) * 1.15,
            2.0,
        )
        z_extent_m = 5.0
        visible_trajectory = self._visible_points(trajectory, x_max_m)
        visible_samples = [
            point for point in samples if 0.0 <= point[0] <= x_max_m
        ]
        if not visible_trajectory:
            visible_trajectory = [(0.0, data["release_height_m"], 0.0)]

        left_margin = 74.0
        right_margin = 22.0
        top_margin = 28.0
        bottom_margin = 43.0
        plot_gap = 47.0
        available_height = max(
            120.0,
            self.height() - top_margin - bottom_margin - plot_gap,
        )
        top_height = available_height * 0.56
        bottom_height = available_height - top_height
        plot_width = max(1.0, self.width() - left_margin - right_margin)
        top_plot = QRectF(left_margin, top_margin, plot_width, top_height)
        bottom_plot = QRectF(
            left_margin,
            top_plot.bottom() + plot_gap,
            plot_width,
            bottom_height,
        )

        def map_xy(x_m, y_m):
            return QPointF(
                top_plot.left() + x_m / x_max_m * top_plot.width(),
                top_plot.bottom() - y_m / y_max_m * top_plot.height(),
            )

        def map_xz(x_m, z_m):
            left_positive_z_m = -z_m
            return QPointF(
                bottom_plot.left() + x_m / x_max_m * bottom_plot.width(),
                bottom_plot.center().y()
                - (left_positive_z_m / z_extent_m)
                * bottom_plot.height()
                / 2.0,
            )

        tick_font = painter.font()
        tick_font.setPointSize(8)
        painter.setFont(tick_font)
        for plot in (top_plot, bottom_plot):
            painter.setPen(QPen(QColor("#c5cdd4"), 1.0))
            painter.setBrush(QBrush(QColor("#fbfcfd")))
            painter.drawRect(plot)

        x_step = (
            2.0
            if x_max_m <= 20.0
            else 5.0
            if x_max_m <= 60.0
            else 10.0
            if x_max_m <= 120.0
            else 20.0
        )
        x_tick = 0.0
        while x_tick <= x_max_m + 1e-8:
            for plot in (top_plot, bottom_plot):
                tick_x = plot.left() + x_tick / x_max_m * plot.width()
                painter.setPen(QPen(QColor("#e4e9ed"), 1.0))
                painter.drawLine(
                    QPointF(tick_x, plot.top()),
                    QPointF(tick_x, plot.bottom()),
                )
            tick_x = top_plot.left() + x_tick / x_max_m * top_plot.width()
            painter.setPen(QPen(QColor("#47525c")))
            painter.drawText(
                QRectF(tick_x - 22.0, bottom_plot.bottom() + 4.0, 44.0, 17.0),
                Qt.AlignmentFlag.AlignCenter,
                f"{x_tick:.0f}",
            )
            x_tick += x_step

        y_step = self._nice_tick_step(y_max_m)
        y_tick = 0.0
        while y_tick <= y_max_m + 1e-8:
            point_y = map_xy(0.0, y_tick).y()
            painter.setPen(
                QPen(
                    QColor("#b6c0c8") if y_tick == 0.0 else QColor("#e4e9ed"),
                    1.0,
                )
            )
            painter.drawLine(
                QPointF(top_plot.left(), point_y),
                QPointF(top_plot.right(), point_y),
            )
            painter.setPen(QPen(QColor("#47525c")))
            painter.drawText(
                QRectF(20.0, point_y - 9.0, 45.0, 18.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{y_tick:.1f}".rstrip("0").rstrip("."),
            )
            y_tick += y_step

        for z_tick in (5.0, 2.5, 0.0, -2.5, -5.0):
            point_z = map_xz(0.0, z_tick).y()
            is_centerline = abs(z_tick) < 1e-8
            painter.setPen(
                QPen(
                    QColor("#8a969f") if is_centerline else QColor("#e4e9ed"),
                    1.6 if is_centerline else 1.0,
                )
            )
            painter.drawLine(
                QPointF(bottom_plot.left(), point_z),
                QPointF(bottom_plot.right(), point_z),
            )
            painter.setPen(QPen(QColor("#47525c")))
            tick_label = "0 m" if is_centerline else f"{z_tick:+.1f} m"
            painter.drawText(
                QRectF(5.0, point_z - 9.0, 62.0, 18.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                tick_label,
            )

        painter.save()
        painter.setClipRect(top_plot)
        side_path = QPainterPath()
        side_points = [map_xy(x, y) for x, y, _ in visible_trajectory]
        side_path.moveTo(side_points[0])
        for point in side_points[1:]:
            side_path.lineTo(point)
        painter.setPen(QPen(QColor("#1976d2"), 2.0))
        painter.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        painter.drawPath(side_path)
        painter.setPen(QPen(QColor("#ffffff"), 0.8))
        painter.setBrush(QBrush(QColor("#0d47a1")))
        for x_m, y_m, _ in visible_samples:
            painter.drawEllipse(map_xy(x_m, y_m), 2.1, 2.1)
        painter.setPen(QPen(QColor("#d32f2f"), 2.2))
        painter.drawLine(
            map_xy(target_distance_m, 0.0),
            map_xy(target_distance_m, 1.5),
        )
        painter.restore()

        painter.save()
        painter.setClipRect(bottom_plot)
        lateral_path = QPainterPath()
        lateral_points = [map_xz(x, z) for x, _, z in visible_trajectory]
        lateral_path.moveTo(lateral_points[0])
        for point in lateral_points[1:]:
            lateral_path.lineTo(point)
        painter.setPen(QPen(QColor("#00897b"), 2.0))
        painter.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        painter.drawPath(lateral_path)
        painter.setPen(QPen(QColor("#ffffff"), 0.8))
        painter.setBrush(QBrush(QColor("#00695c")))
        for x_m, _, z_m in visible_samples:
            painter.drawEllipse(map_xz(x_m, z_m), 2.1, 2.1)
        target_x = bottom_plot.left() + target_distance_m / x_max_m * bottom_plot.width()
        painter.setPen(QPen(QColor("#d32f2f"), 1.5, Qt.PenStyle.DashLine))
        painter.drawLine(
            QPointF(target_x, bottom_plot.top()),
            QPointF(target_x, bottom_plot.bottom()),
        )
        target_width_m = float(
            data.get("target_width_m", BOARD_SIZE_CM / 100.0)
        )
        target_face_top = map_xz(target_distance_m, target_width_m / 2.0)
        target_face_bottom = map_xz(target_distance_m, -target_width_m / 2.0)
        painter.setPen(QPen(QColor("#d4a017"), 5.0))
        painter.drawLine(target_face_top, target_face_bottom)
        painter.setPen(QPen(QColor("#d32f2f"), 2.0))
        painter.drawLine(target_face_top, target_face_bottom)
        painter.setPen(QPen(QColor("#34404a")))
        painter.drawText(
            QRectF(
                bottom_plot.left() + 5.0,
                bottom_plot.top() + 3.0,
                80.0,
                14.0,
            ),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            "Left (+)",
        )
        painter.drawText(
            QRectF(
                bottom_plot.left() + 5.0,
                bottom_plot.bottom() - 17.0,
                80.0,
                14.0,
            ),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
            "Right (-)",
        )
        painter.restore()

        title_font = painter.font()
        title_font.setPointSize(9)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QPen(QColor("#34404a")))
        painter.drawText(
            QRectF(top_plot.left(), 6.0, top_plot.width(), 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "X-Y Side Profile",
        )
        painter.drawText(
            QRectF(bottom_plot.left(), top_plot.bottom() + 22.0, bottom_plot.width(), 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "X-Z Top-Down View",
        )
        painter.drawText(
            QRectF(bottom_plot.left(), self.height() - 22.0, bottom_plot.width(), 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "Distance X (m)",
        )
        painter.save()
        painter.translate(17.0, top_plot.center().y())
        painter.rotate(-90.0)
        painter.drawText(
            QRectF(-top_plot.height() / 2.0, -9.0, top_plot.height(), 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "Height Y (m)",
        )
        painter.restore()
        painter.save()
        painter.translate(17.0, bottom_plot.center().y())
        painter.rotate(-90.0)
        painter.drawText(
            QRectF(-bottom_plot.height() / 2.0, -9.0, bottom_plot.height(), 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "Lateral Z (m)",
        )
        painter.restore()
        painter.end()


class TrajectoryGraphsDialog(QDialog):
    def __init__(self, target_window):
        super().__init__(target_window)
        self.target_window = target_window
        self.setWindowTitle("XY / XZ Arrow Trajectories")
        self.setMinimumSize(900, 680)
        self.resize(1050, 760)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("View behind target:"))
        self.extra_behind_spin = QDoubleSpinBox()
        self.extra_behind_spin.setRange(0.1, 100.0)
        self.extra_behind_spin.setSingleStep(1.0)
        self.extra_behind_spin.setValue(
            self.target_window.distance_spin.value() * 0.1
        )
        self.extra_behind_spin.setSuffix(" m")
        controls.addWidget(self.extra_behind_spin)
        controls.addStretch()

        self.metric_labels = {}
        metrics_layout = QHBoxLayout()
        for key in ("launch", "air_time", "impact", "drag_loss"):
            label = QLabel()
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setMinimumHeight(52)
            label.setStyleSheet(
                "QLabel { background: #f4f6f8; color: #27313a; "
                "border: 1px solid #c5cdd4; border-radius: 4px; "
                "padding: 5px; font-weight: bold; }"
            )
            self.metric_labels[key] = label
            metrics_layout.addWidget(label, 1)

        self.graph_canvas = CombinedTrajectoryGraphCanvas()
        layout = QVBoxLayout()
        layout.addLayout(controls)
        layout.addLayout(metrics_layout)
        layout.addWidget(self.graph_canvas, 1)
        self.setLayout(layout)

        self.graph_data = None
        self.extra_behind_spin.valueChanged.connect(self._update_graph)
        self.target_window.distance_spin.valueChanged.connect(
            self._handle_target_distance_change
        )
        self.refresh()

    def refresh(self, use_current_conditions=False):
        self.graph_data = self.target_window._get_trajectory_graph_data(
            use_current_conditions=use_current_conditions
        )
        telemetry = self.graph_data
        self.metric_labels["launch"].setText(
            f"Launch\n{telemetry['v0_mps']:.1f} m/s · "
            f"{telemetry['initial_energy_j']:.1f} J"
        )
        self.metric_labels["air_time"].setText(
            f"Air Time\n{telemetry['flight_time_s']:.2f} s"
        )
        self.metric_labels["impact"].setText(
            f"Impact\n{telemetry['impact_speed_mps']:.1f} m/s · "
            f"{telemetry['impact_energy_j']:.1f} J"
        )
        self.metric_labels["drag_loss"].setText(
            f"Drag Loss\nΔ {telemetry['energy_lost_to_drag_j']:.1f} J · "
            f"{telemetry['energy_lost_to_drag_percent']:.1f}%"
        )
        self._update_graph()

    def _update_graph(self, *_):
        if self.graph_data is not None:
            self.graph_canvas.set_graph_data(
                self.graph_data,
                self.extra_behind_spin.value(),
            )

    def _handle_target_distance_change(self, distance_m):
        self.extra_behind_spin.setValue(distance_m * 0.1)
        if self.target_window.last_shot is None:
            self.refresh()
        else:
            self._update_graph()


TrajectoryGraphWindow = TrajectoryGraphsDialog


class TargetShootingWindow(QWidget):
    def __init__(self, arrow_window=None, arrow_data=None):
        super().__init__()
        self.setWindowTitle("Target & Shooting Simulator")
        self.arrow_window = arrow_window
        self.default_arrow_data = create_default_arrow_configuration()
        self.arrow_data = {
            **self.default_arrow_data,
            **(arrow_data if isinstance(arrow_data, dict) else {}),
        }
        self.temporary_arrow_record = None
        self.temporary_arrow_window = None
        self.last_shot = None
        self.trajectory_graph_window = None
        self.wind_speed_mps = 0.0
        self.wind_clock_hour = 12
        self.shot_history = []
        self.total_score = 0
        self._setup_form = None

        setup_group = QGroupBox("Target & Bow Setup")
        setup_form = QFormLayout()

        self.bow_select_combo = QComboBox()
        self.arrow_select_combo = QComboBox()
        self.distance_spin = self._spin_box(10.0, 100.0, 30.0, 1.0, " m")
        self.energy_spin = self._spin_box(0.0, 1000.0, 45.0, 1.0, " J")
        self.energy_spin.setReadOnly(True)
        self.draw_weight_spin = self._spin_box(15.0, 120.0, 45.0, 1.0, " lbs")
        self.custom_brace_spin = self._spin_box(2.0, 12.0, 5.0, 0.1, " in")
        self.custom_draw_length_spin = self._spin_box(10.0, 40.0, 28.0, 0.1, " in")
        self.draw_length_label = QLabel("—")
        self.bow_power_stroke_label = QLabel("—")
        self.bow_off_center_label = QLabel("—")
        self.center_offset_spin = self._spin_box(0.0, 20.0, 5.0, 0.5, " mm")
        self.center_offset_direction = QComboBox()
        self.center_offset_direction.addItems(
            (
                "Left of Center (RH Traditional)",
                "Right of Center (LH Traditional)",
                "Center-Shot (0 mm)",
            )
        )
        self.vertical_aim_spin = self._spin_box(0.0, 10000.0, 0.0, 1.0, " cm")
        self.vertical_aim_direction = QComboBox()
        self.vertical_aim_direction.addItems(("Above Center", "Below Center"))
        self.horizontal_aim_spin = self._spin_box(0.0, 3640.0, 0.0, 1.0, " cm")
        self.horizontal_aim_direction = QComboBox()
        self.horizontal_aim_direction.addItems(("Right of Center", "Left of Center"))
        self.vertical_angle_label = self._angle_readout()
        self.horizontal_angle_label = self._angle_readout()
        self.live_sight_canvas = LiveSightCanvas()

        self.configure_temp_arrow_button = QPushButton(
            "Configure Temporary Arrow (Full Builder)"
        )
        self.configure_temp_arrow_button.clicked.connect(
            self._configure_temporary_arrow
        )
        self.save_temp_arrow_button = QPushButton(
            "Save Current Temp Arrow to Library..."
        )
        self.save_temp_arrow_button.clicked.connect(
            self._save_temporary_arrow_to_library
        )

        setup_form.addRow("Bow Library:", self.bow_select_combo)
        setup_form.addRow("Arrow Library:", self.arrow_select_combo)
        setup_form.addRow(self.configure_temp_arrow_button)
        setup_form.addRow("Target Distance:", self.distance_spin)
        setup_form.addRow("Energy Transferred to Arrow:", self.energy_spin)
        setup_form.addRow("Bow Draw Weight:", self.draw_weight_spin)
        setup_form.addRow("Manual Bow Brace Height:", self.custom_brace_spin)
        setup_form.addRow("Manual Bow Draw Length:", self.custom_draw_length_spin)
        setup_form.addRow("Bow Draw Length:", self.draw_length_label)
        setup_form.addRow("Brace / Power Stroke:", self.bow_power_stroke_label)
        setup_form.addRow("Bow Off-Center:", self.bow_off_center_label)
        self.center_offset_control = self._directional_control(
            self.center_offset_spin, self.center_offset_direction
        )
        setup_form.addRow("Center-Shot Offset:", self.center_offset_control)
        setup_form.addRow(
            "Vertical Aim Offset:",
            self._directional_control(
                self.vertical_aim_spin,
                self.vertical_aim_direction,
                self.vertical_angle_label,
            ),
        )
        setup_form.addRow(
            "Horizontal Aim Offset:",
            self._directional_control(
                self.horizontal_aim_spin,
                self.horizontal_aim_direction,
                self.horizontal_angle_label,
            ),
        )
        self._setup_form = setup_form
        self.bow_select_combo.currentIndexChanged.connect(
            self._on_bow_selection_changed
        )
        self.arrow_select_combo.currentIndexChanged.connect(
            self._on_arrow_selection_changed
        )
        self.draw_weight_spin.valueChanged.connect(
            self._update_library_energy_preview
        )
        self.draw_weight_spin.valueChanged.connect(self._refresh_spine_preview)
        self.custom_brace_spin.valueChanged.connect(
            self._update_library_energy_preview
        )
        self.custom_draw_length_spin.valueChanged.connect(
            self._update_library_energy_preview
        )
        self.custom_draw_length_spin.valueChanged.connect(
            self._refresh_spine_preview
        )
        self.center_offset_spin.valueChanged.connect(self._refresh_spine_preview)
        self.center_offset_direction.currentTextChanged.connect(
            self._refresh_spine_preview
        )
        self.distance_spin.valueChanged.connect(self._handle_distance_change)
        self.vertical_aim_spin.valueChanged.connect(self._update_angle_readouts)
        self.horizontal_aim_spin.valueChanged.connect(self._update_angle_readouts)
        self.vertical_aim_direction.currentTextChanged.connect(
            self._update_angle_readouts
        )
        self.horizontal_aim_direction.currentTextChanged.connect(
            self._update_angle_readouts
        )
        self.center_offset_direction.currentTextChanged.connect(
            self._sync_center_offset_control
        )
        self._sync_center_offset_control(self.center_offset_direction.currentText())
        self._update_aim_limits()
        self._update_angle_readouts()
        setup_group.setLayout(setup_form)

        self.shoot_button = QPushButton("Shoot!")
        self.shoot_button.setStyleSheet(
            "QPushButton { background-color: #c62828; color: white; "
            "font-weight: bold; padding: 10px 18px; border: none; border-radius: 4px; }"
            "QPushButton:hover { background-color: #b71c1c; }"
        )
        self.shoot_button.clicked.connect(self.shoot)

        self.arrow_summary_label = QLabel("Arrow settings will be read when you shoot.")
        self.aim_label = QLabel("—")
        self.ei_label = QLabel("—")
        self.static_spine_label = QLabel("—")
        self.dynamic_spine_label = QLabel("—")
        self.recommended_spine_label = QLabel("—")
        self.tuning_label = QLabel("—")
        self.launch_speed_label = QLabel("—")
        self.group_radius_label = QLabel("—")
        self.range_label = QLabel("—")
        self.impact_label = QLabel("—")
        self.score_label = QLabel("—")
        self.diagnostics_label = QLabel("Fire a shot to see results and recommendations.")
        self.diagnostics_label.setWordWrap(True)

        results_group = QGroupBox("Shot Results & Tuning")
        results_form = QFormLayout()
        results_form.addRow("Arrow:", self.arrow_summary_label)
        self.power_stroke_telemetry_label = QLabel("—")
        results_form.addRow("Bow Power Stroke / Stored Energy:", self.power_stroke_telemetry_label)
        results_form.addRow("Aim Angles (elevation / horizontal):", self.aim_label)
        results_form.addRow("Flexural Rigidity (EI):", self.ei_label)
        results_form.addRow("Static Spine:", self.static_spine_label)
        results_form.addRow("Dynamic Spine:", self.dynamic_spine_label)
        results_form.addRow("Recommended Spine:", self.recommended_spine_label)
        results_form.addRow("Spine Tuning:", self.tuning_label)
        results_form.addRow("Launch Speed:", self.launch_speed_label)
        results_form.addRow("Expected Group Radius (90%):", self.group_radius_label)
        results_form.addRow("Ground Range:", self.range_label)
        results_form.addRow("Impact:", self.impact_label)
        results_form.addRow("Ring Score:", self.score_label)
        results_group.setLayout(results_form)

        diagnostics_group = QGroupBox("Diagnostics & Recommendations")
        diagnostics_layout = QVBoxLayout()
        diagnostics_layout.addWidget(self.diagnostics_label)
        diagnostics_group.setLayout(diagnostics_layout)

        live_sight_group = QGroupBox(
            "Live Sight Picture (True Angular Scale)"
        )
        live_sight_layout = QVBoxLayout()
        live_sight_layout.setContentsMargins(6, 6, 6, 6)
        live_sight_layout.addWidget(self.live_sight_canvas)
        live_sight_group.setLayout(live_sight_layout)

        self.target_canvas = TargetCanvas()
        self.add_wind_button = QPushButton("Add Wind")
        self.add_wind_button.clicked.connect(self.open_wind_dialog)
        self.wind_status_label = QLabel("Wind: Off")
        self.wind_status_label.setMinimumWidth(130)
        self.trajectory_graph_button = QPushButton("Open Graphs")
        self.trajectory_graph_button.setStyleSheet(
            "QPushButton { background-color: #1565c0; color: white; "
            "font-weight: bold; padding: 9px 14px; border: none; border-radius: 4px; }"
            "QPushButton:hover { background-color: #0d47a1; }"
        )
        self.trajectory_graph_button.clicked.connect(self.open_trajectory_graph)
        flight_actions = QWidget()
        flight_actions_layout = QHBoxLayout(flight_actions)
        flight_actions_layout.setContentsMargins(0, 0, 0, 0)
        flight_actions_layout.addWidget(self.add_wind_button)
        flight_actions_layout.addWidget(self.wind_status_label)
        flight_actions_layout.addStretch()
        flight_actions_layout.addWidget(self.trajectory_graph_button)
        self.shots_counter_label = QLabel()
        self.total_score_label = QLabel()
        self.new_round_button = QPushButton("New Round (Reset)")
        self.change_arrow_button = QPushButton("Change Arrow")
        self.new_round_button.clicked.connect(self.start_new_round)
        self.change_arrow_button.clicked.connect(self.change_arrow)

        session_bar = QWidget()
        session_layout = QHBoxLayout(session_bar)
        session_layout.setContentsMargins(0, 0, 0, 0)
        session_layout.addWidget(self.shots_counter_label)
        session_layout.addWidget(self.total_score_label)
        session_layout.addStretch()
        session_layout.addWidget(self.new_round_button)
        session_layout.addWidget(self.change_arrow_button)
        session_layout.addWidget(self.save_temp_arrow_button)

        left_layout = QVBoxLayout()
        left_layout.addWidget(setup_group)
        left_layout.addWidget(self.shoot_button)
        left_layout.addWidget(results_group)
        left_layout.addWidget(flight_actions)
        left_layout.addStretch()

        right_layout = QVBoxLayout()
        right_layout.addWidget(session_bar)
        right_layout.addWidget(self.target_canvas, 3)
        right_layout.addWidget(live_sight_group)
        right_layout.addWidget(diagnostics_group, 1)

        content_layout = QHBoxLayout()
        content_layout.addLayout(left_layout, 1)
        content_layout.addLayout(right_layout, 1)
        self.setLayout(content_layout)
        self.setMinimumSize(1180, 860)
        self.reload_gear_libraries()
        self._on_bow_selection_changed()
        self._on_arrow_selection_changed()

    def showEvent(self, event):
        self._refresh_spine_preview()
        super().showEvent(event)
        self._update_round_controls()

    def _read_library_records(self, path: Path, label: str) -> list[dict]:
        if not path.exists():
            return []
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.warning(
                self, f"Could Not Read {label}", f"Could not read {path}:\n{exc}"
            )
            return []
        if not isinstance(records, list):
            QMessageBox.warning(
                self, f"Invalid {label}", f"{path} must contain a JSON list."
            )
            return []
        valid_records = [record for record in records if isinstance(record, dict)]
        if len(valid_records) != len(records):
            QMessageBox.warning(
                self,
                f"Invalid {label}",
                f"Some invalid records in {path} were skipped.",
            )
        return valid_records

    @staticmethod
    def _bow_option_label(record: dict) -> str:
        return (
            f"{record.get('name', 'Unnamed Bow')} "
            f"({float(record.get('draw_weight_lbs', 0.0)):.1f} lbs @ "
            f"{float(record.get('draw_length_inches', 0.0)):.1f}\")"
        )

    @staticmethod
    def _arrow_option_label(record: dict) -> str:
        total_weight_g = record.get("total_weight_g", record.get("total_mass_g", 0.0))
        return (
            f"{record.get('name', 'Unnamed Arrow')} "
            f"({float(total_weight_g):.1f} g, "
            f"{float(record.get('point_weight_grains', 0.0)):.0f} gr point)"
        )

    def reload_gear_libraries(self):
        previous_bow = self.bow_select_combo.currentData()
        previous_arrow = self.arrow_select_combo.currentData()
        previous_arrow_was_temporary = (
            previous_arrow == TEMPORARY_ARROW_ENTRY
        )
        previous_bow_name = previous_bow.get("name") if isinstance(previous_bow, dict) else None
        previous_arrow_name = previous_arrow.get("name") if isinstance(previous_arrow, dict) else None

        bow_records = self._read_library_records(SAVED_BOWS_FILE, "Bow Library")
        arrow_records = self._read_library_records(SAVED_ARROWS_FILE, "Arrow Library")
        bow_records = [
            record
            for record in bow_records
            if record.get("name")
            and record.get("style_key")
            and "draw_weight_lbs" in record
            and "stored_energy_j" in record
            and "virtual_limb_mass_g" in record
        ]
        arrow_records = [
            recalculate_arrow_record(record)
            for record in arrow_records
            if record.get("name")
            and record.get("material_key") in ARROW_MATERIALS
            and "point_weight_grains" in record
            and ("total_weight_g" in record or "total_mass_g" in record)
            and ("shaft_length_cm" in record or "length_cm" in record)
            and ("shaft_diameter_mm" in record or "outer_diameter_mm" in record)
            and record.get("fletching_type", record.get("fletch_key")) in FLETCHING_SIZES
        ]

        self.bow_select_combo.blockSignals(True)
        self.bow_select_combo.clear()
        for record in bow_records:
            self.bow_select_combo.addItem(self._bow_option_label(record), record)
        self.bow_select_combo.addItem(CUSTOM_BOW_ENTRY, CUSTOM_BOW_ENTRY)
        bow_index = (
            next(
                (
                    index
                    for index, record in enumerate(bow_records)
                    if record.get("name") == previous_bow_name
                ),
                len(bow_records),
            )
            if previous_bow_name
            else (0 if bow_records else len(bow_records))
        )
        self.bow_select_combo.setCurrentIndex(bow_index)
        self.bow_select_combo.blockSignals(False)

        self.arrow_select_combo.blockSignals(True)
        self.arrow_select_combo.clear()
        for record in arrow_records:
            self.arrow_select_combo.addItem(self._arrow_option_label(record), record)
        self.arrow_select_combo.addItem(
            TEMPORARY_ARROW_ENTRY, TEMPORARY_ARROW_ENTRY
        )
        arrow_index = (
            next(
                (
                    index
                    for index, record in enumerate(arrow_records)
                    if record.get("name") == previous_arrow_name
                ),
                len(arrow_records),
            )
            if previous_arrow_name
            else (
                len(arrow_records)
                if previous_arrow_was_temporary
                else (0 if arrow_records else len(arrow_records))
            )
        )
        self.arrow_select_combo.setCurrentIndex(arrow_index)
        self.arrow_select_combo.blockSignals(False)

        self._on_bow_selection_changed()
        self._on_arrow_selection_changed()

    def _selected_bow_record(self) -> dict | None:
        record = self.bow_select_combo.currentData()
        return record if isinstance(record, dict) else None

    def _selected_arrow_record(self) -> dict | None:
        record = self.arrow_select_combo.currentData()
        return record if isinstance(record, dict) else None

    def select_saved_bow(self, bow_record) -> bool:
        for index in range(self.bow_select_combo.count()):
            record = self.bow_select_combo.itemData(index)
            if (
                isinstance(record, dict)
                and (
                    record == bow_record
                    if isinstance(bow_record, dict)
                    else record.get("name") == bow_record
                )
            ):
                self.bow_select_combo.setCurrentIndex(index)
                return True
        return False

    def select_saved_arrow(self, arrow_record) -> bool:
        for index in range(self.arrow_select_combo.count()):
            record = self.arrow_select_combo.itemData(index)
            if (
                isinstance(record, dict)
                and (
                    record == arrow_record
                    if isinstance(arrow_record, dict)
                    else record.get("name") == arrow_record
                )
            ):
                self.arrow_select_combo.setCurrentIndex(index)
                return True
        return False

    def _on_bow_selection_changed(self, *_):
        record = self._selected_bow_record()
        is_custom = record is None
        self._setup_form.setRowVisible(self.draw_weight_spin, is_custom)
        self._setup_form.setRowVisible(self.custom_brace_spin, is_custom)
        self._setup_form.setRowVisible(self.custom_draw_length_spin, is_custom)
        self._setup_form.setRowVisible(self.center_offset_control, is_custom)
        self.draw_weight_spin.setEnabled(is_custom)
        self.energy_spin.setReadOnly(True)
        self.center_offset_spin.setEnabled(is_custom)
        self.center_offset_direction.setEnabled(is_custom)
        if is_custom:
            self.bow_off_center_label.setText("Manual center-shot control")
            draw_length = self.custom_draw_length_spin.value()
            brace_height = self.custom_brace_spin.value()
            self.draw_length_label.setText(f"{draw_length:.1f} in (manual)")
            self.bow_power_stroke_label.setText(
                f'{brace_height:.1f}" brace; '
                f'{max(0.0, draw_length - brace_height):.1f}" power stroke'
            )
        else:
            self.draw_weight_spin.setValue(float(record["draw_weight_lbs"]))
            brace_height_cm, draw_length, power_stroke_in = (
                self._saved_bow_power_stroke(record)
            )
            self.draw_length_label.setText(
                f'{draw_length:.1f} in'
            )
            self.bow_power_stroke_label.setText(
                f'{brace_height_cm:.1f} cm brace; {power_stroke_in:.1f}" '
                f"({power_stroke_in * 0.0254:.3f} m) power stroke"
            )
            self.bow_off_center_label.setText(
                f'{float(record.get("off_center_mm", 0.0)):.1f} mm'
            )
        self._update_library_energy_preview()
        self._refresh_spine_preview()

    def _on_arrow_selection_changed(self, *_):
        is_temporary = (
            self.arrow_select_combo.currentData() == TEMPORARY_ARROW_ENTRY
        )
        if is_temporary and self.temporary_arrow_record is None:
            self.configure_temp_arrow_button.setText(
                "Configure Temporary Arrow (Full Builder)"
            )
        elif is_temporary:
            self.configure_temp_arrow_button.setText(
                "Edit / Change Temporary Arrow (Full Builder)"
            )
        self.configure_temp_arrow_button.setVisible(is_temporary)
        self._update_library_energy_preview()
        self._update_round_controls()
        self._refresh_spine_preview()

    def _selected_arrow_mass_kg(self) -> float:
        arrow_record = self._selected_arrow_record()
        if (
            arrow_record is None
            and self.arrow_select_combo.currentData() == TEMPORARY_ARROW_ENTRY
        ):
            arrow_record = self.temporary_arrow_record
        if arrow_record is not None:
            weight_g = float(
                arrow_record.get(
                    "total_weight_g", arrow_record.get("total_mass_g", 0.0)
                )
            )
            return weight_g / 1000.0
        return 0.0

    @staticmethod
    def _saved_bow_power_stroke(bow_record):
        brace_height_cm = float(bow_record.get("brace_height_cm", 12.7))
        draw_length_in = float(bow_record.get("draw_length_inches", 28.0))
        brace_height_in = brace_height_cm / 2.54
        return (
            brace_height_cm,
            draw_length_in,
            max(0.0, draw_length_in - brace_height_in),
        )

    def _manual_bow_physics(self):
        draw_length_in = self.custom_draw_length_spin.value()
        brace_height_in = self.custom_brace_spin.value()
        power_stroke_in = max(0.0, draw_length_in - brace_height_in)
        power_stroke_m = power_stroke_in * 0.0254
        peak_force_n = self.draw_weight_spin.value() * LBS_TO_NEWTONS
        stored_energy_j = 0.5 * peak_force_n * power_stroke_m
        return {
            "brace_height_in": brace_height_in,
            "draw_length_in": draw_length_in,
            "power_stroke_in": power_stroke_in,
            "power_stroke_m": power_stroke_m,
            "stored_energy_j": stored_energy_j,
        }

    def _saved_bow_arrow_energy(self, bow_record: dict, arrow_mass_kg: float) -> float:
        return saved_bow_arrow_energy(bow_record, arrow_mass_kg)

    def _update_library_energy_preview(self, *_):
        bow_record = self._selected_bow_record()
        if bow_record is None:
            self.custom_draw_length_spin.setMinimum(
                self.custom_brace_spin.value() + 0.1
            )
            manual = self._manual_bow_physics()
            self.energy_spin.setValue(
                manual["stored_energy_j"] * MANUAL_BOW_EFFICIENCY
            )
            self.draw_length_label.setText(
                f'{manual["draw_length_in"]:.1f} in (manual)'
            )
            self.bow_power_stroke_label.setText(
                f'{manual["brace_height_in"]:.1f}" brace; '
                f'{manual["power_stroke_in"]:.1f}" '
                f'({manual["power_stroke_m"]:.3f} m) power stroke'
            )
            return
        arrow_mass_kg = self._selected_arrow_mass_kg()
        if arrow_mass_kg <= 0.0:
            return
        try:
            energy_j = self._saved_bow_arrow_energy(
                bow_record, arrow_mass_kg
            )
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(
                self,
                "Invalid Saved Gear",
                f"Could not calculate arrow energy from the selected gear:\n{exc}",
            )
            return
        self.energy_spin.setValue(energy_j)

    def _update_round_controls(self):
        shots_fired = len(self.shot_history)
        self.shots_counter_label.setText(
            f"Shots: {shots_fired} / {MAX_SHOTS}"
        )
        self.total_score_label.setText(
            f"Total Score: {self.total_score} / {MAX_SHOTS * 10}"
        )
        round_complete = shots_fired == MAX_SHOTS
        arrow_ready = (
            self.arrow_select_combo.currentData() != TEMPORARY_ARROW_ENTRY
            or self.temporary_arrow_record is not None
        )
        self.shoot_button.setEnabled(not round_complete and arrow_ready)
        self.trajectory_graph_button.setEnabled(arrow_ready)
        self.shoot_button.setText(
            "Round Complete (5/5)" if round_complete else "Shoot!"
        )
        can_change_arrow = shots_fired == 0 or round_complete
        self.change_arrow_button.setEnabled(
            can_change_arrow and self.arrow_window is not None
        )
        is_temporary = (
            self.arrow_select_combo.currentData() == TEMPORARY_ARROW_ENTRY
        )
        self.configure_temp_arrow_button.setEnabled(is_temporary)
        self.save_temp_arrow_button.setEnabled(
            is_temporary and self.temporary_arrow_record is not None
        )
        gear_locked = 1 <= shots_fired < MAX_SHOTS
        self.bow_select_combo.setEnabled(not gear_locked)
        self.arrow_select_combo.setEnabled(not gear_locked)

    def start_new_round(self):
        self.shot_history.clear()
        self.total_score = 0
        self.last_shot = None
        self.target_canvas.set_shots(self.shot_history, None)
        self._update_round_controls()
        if (
            self.trajectory_graph_window is not None
            and self.trajectory_graph_window.isVisible()
        ):
            self.trajectory_graph_window.refresh()

    def change_arrow(self):
        if not (len(self.shot_history) == 0 or len(self.shot_history) == MAX_SHOTS):
            return
        if self.arrow_window is None:
            return
        self.start_new_round()
        self.arrow_window.show()
        self.arrow_window.raise_()
        self.arrow_window.activateWindow()

    def _configure_temporary_arrow(self):
        if self.temporary_arrow_window is None:
            self.temporary_arrow_window = ArrowDimensionsWindow(
                temporary_mode=True,
                on_temporary_arrow_updated=self._on_temporary_arrow_configured,
            )
        if self.temporary_arrow_record is not None:
            self.temporary_arrow_window.load_arrow_record(
                self.temporary_arrow_record
            )
        self.temporary_arrow_window.show()
        self.temporary_arrow_window.raise_()
        self.temporary_arrow_window.activateWindow()

    def _on_temporary_arrow_configured(self, record):
        self.temporary_arrow_record = record
        self.configure_temp_arrow_button.setText(
            "Edit / Change Temporary Arrow (Full Builder)"
        )
        self._update_library_energy_preview()
        self._update_round_controls()
        if (
            self.trajectory_graph_window is not None
            and self.trajectory_graph_window.isVisible()
        ):
            self.trajectory_graph_window.refresh()

    def _save_temporary_arrow_to_library(self):
        if self.temporary_arrow_record is None:
            return
        name, accepted = QInputDialog.getText(
            self,
            "Save Temporary Arrow",
            "Name this arrow for the library:",
            text=self.temporary_arrow_record["name"],
        )
        if not accepted or not name.strip():
            return
        records = []
        if SAVED_ARROWS_FILE.exists():
            try:
                records = json.loads(
                    SAVED_ARROWS_FILE.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError) as exc:
                QMessageBox.critical(
                    self,
                    "Could Not Save Arrow",
                    f"Could not read the arrow library:\n{exc}",
                )
                return
        if not isinstance(records, list) or any(
            not isinstance(record, dict) for record in records
        ):
            QMessageBox.critical(
                self,
                "Could Not Save Arrow",
                "The arrow library must contain only valid arrow records.",
            )
            return
        arrow_record = dict(self.temporary_arrow_record)
        arrow_record["name"] = name.strip()
        records = [
            record for record in records if record.get("name") != name.strip()
        ]
        records.append(arrow_record)
        try:
            SAVED_ARROWS_FILE.write_text(
                json.dumps(records, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Could Not Save Arrow",
                f"Could not write the arrow library:\n{exc}",
            )
            return
        self.reload_gear_libraries()
        QMessageBox.information(
            self,
            "Arrow Saved",
            f"Saved '{name.strip()}' to {SAVED_ARROWS_FILE}.",
        )

    def open_trajectory_graph(self):
        if self.trajectory_graph_window is None:
            self.trajectory_graph_window = TrajectoryGraphsDialog(self)
        self.trajectory_graph_window.refresh()
        self.trajectory_graph_window.show()
        self.trajectory_graph_window.raise_()
        self.trajectory_graph_window.activateWindow()

    def open_wind_dialog(self):
        dialog = WindDialog(
            speed_mps=self.wind_speed_mps,
            clock_hour=self.wind_clock_hour,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.wind_speed_mps = dialog.speed_spin.value()
        self.wind_clock_hour = dialog.wind_rose.selected_hour
        self.wind_status_label.setText(
            "Wind: Off"
            if self.wind_speed_mps <= 0.0
            else f"Wind: {self.wind_speed_mps:.1f} m/s @ "
            f"{self.wind_clock_hour}:00"
        )
        if (
            self.trajectory_graph_window is not None
            and self.trajectory_graph_window.isVisible()
        ):
            self.trajectory_graph_window.refresh(use_current_conditions=True)

    @staticmethod
    def _spin_box(minimum, maximum, value, step, suffix):
        spin_box = QDoubleSpinBox()
        spin_box.setRange(minimum, maximum)
        spin_box.setSingleStep(step)
        spin_box.setValue(value)
        spin_box.setSuffix(suffix)
        spin_box.setKeyboardTracking(False)
        return spin_box

    @staticmethod
    def _angle_readout():
        label = QLabel("+0.00°")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setMinimumWidth(72)
        label.setStyleSheet(
            "QLabel { background-color: #ffffff; color: #27313a; "
            "border: 1px solid #b8c0c8; border-radius: 3px; "
            "padding: 4px 6px; font-family: monospace; }"
        )
        return label

    @staticmethod
    def _directional_control(spin_box, direction_combo, angle_label=None):
        control = QWidget()
        layout = QHBoxLayout(control)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(spin_box, 1)
        layout.addWidget(direction_combo, 2)
        if angle_label is not None:
            layout.addWidget(angle_label)
        return control

    def _sync_center_offset_control(self, direction):
        is_center_shot = direction == "Center-Shot (0 mm)"
        self.center_offset_spin.setEnabled(not is_center_shot)
        if is_center_shot:
            self.center_offset_spin.setValue(0.0)

    def _signed_aim_offsets(self):
        vertical_offset_cm = self.vertical_aim_spin.value()
        if self.vertical_aim_direction.currentText() == "Below Center":
            vertical_offset_cm = -vertical_offset_cm

        horizontal_offset_cm = self.horizontal_aim_spin.value()
        if self.horizontal_aim_direction.currentText() == "Left of Center":
            horizontal_offset_cm = -horizontal_offset_cm
        return vertical_offset_cm, horizontal_offset_cm

    def _update_aim_limits(self, *_):
        distance_m = self.distance_spin.value()
        max_vertical_cm = (
            distance_m * math.tan(math.radians(45.0)) * 100.0
        )
        max_horizontal_cm = (
            distance_m * math.tan(math.radians(20.0)) * 100.0
        )
        max_horizontal_cm = math.floor(max_horizontal_cm * 100.0) / 100.0
        self.vertical_aim_spin.setMaximum(max_vertical_cm)
        self.horizontal_aim_spin.setMaximum(max_horizontal_cm)

    def _handle_distance_change(self, *_):
        self.vertical_aim_spin.setValue(0.0)
        self.horizontal_aim_spin.setValue(0.0)
        self._update_aim_limits()
        self._update_angle_readouts()

    def _update_angle_readouts(self, *_):
        distance_m = self.distance_spin.value()
        aim_vertical_cm, aim_horizontal_cm = self._signed_aim_offsets()
        vertical_angle_deg = math.degrees(
            math.atan2(
                aim_vertical_cm / 100.0,
                distance_m,
            )
        )
        horizontal_angle_deg = math.degrees(
            math.atan2(aim_horizontal_cm / 100.0, distance_m)
        )
        self.vertical_angle_label.setText(f"{vertical_angle_deg:+.2f}°")
        self.horizontal_angle_label.setText(f"{horizontal_angle_deg:+.2f}°")
        self._update_live_sight_picture(
            distance_m,
            aim_vertical_cm,
            aim_horizontal_cm,
        )

    def _update_live_sight_picture(
        self,
        distance_m=None,
        aim_vertical_cm=None,
        aim_horizontal_cm=None,
    ):
        if distance_m is None:
            distance_m = self.distance_spin.value()
        if aim_vertical_cm is None or aim_horizontal_cm is None:
            aim_vertical_cm, aim_horizontal_cm = self._signed_aim_offsets()

        aim_vertical_angle_deg = math.degrees(
            math.atan2(
                aim_vertical_cm / 100.0,
                distance_m,
            )
        )
        aim_horiz_angle_deg = math.degrees(
            math.atan2(aim_horizontal_cm / 100.0, distance_m)
        )
        self.live_sight_canvas.set_sight_picture(
            distance_m=distance_m,
            aim_horiz_deg=aim_horiz_angle_deg,
            aim_vert_deg=aim_vertical_angle_deg,
            aim_horizontal_m=aim_horizontal_cm / 100.0,
            aim_vertical_m=aim_vertical_cm / 100.0,
        )

    def _signed_center_offset_mm(self):
        direction = self.center_offset_direction.currentText()
        if direction == "Center-Shot (0 mm)":
            return 0.0
        offset_mm = self.center_offset_spin.value()
        if direction == "Right of Center (LH Traditional)":
            return -offset_mm
        return offset_mm

    def _get_arrow_inputs(self):
        arrow_record = self._selected_arrow_record()
        if (
            arrow_record is None
            and self.arrow_select_combo.currentData() == TEMPORARY_ARROW_ENTRY
        ):
            arrow_record = self.temporary_arrow_record
        complete_arrow_record = dict(self.default_arrow_data)
        if isinstance(self.arrow_data, dict):
            complete_arrow_record.update(self.arrow_data)
        if isinstance(arrow_record, dict):
            complete_arrow_record.update(arrow_record)
        arrow_record = complete_arrow_record

        material_key = arrow_record["material_key"]
        material = get_arrow_material(material_key)
        length_cm = float(
            arrow_record.get("shaft_length_cm", arrow_record.get("length_cm"))
        )
        diameter_mm = float(
            arrow_record.get(
                "shaft_diameter_mm", arrow_record.get("outer_diameter_mm")
            )
        )
        wall_thickness_mm = arrow_record.get("wall_thickness_mm")
        if material["structure"] == "Solid":
            wall_thickness_mm = None
        fletch_key = arrow_record.get(
            "fletching_type", arrow_record.get("fletch_key", "M")
        )
        fletch = FLETCHING_SIZES[fletch_key]
        fletch_length_in = float(
            arrow_record.get("fletching_length_in", fletch["length_in"])
        )
        fletch_height_in = float(
            arrow_record.get("fletching_height_in", fletch["height_in"])
        )
        helix_angle_deg = float(
            arrow_record.get("fletching_helix_angle_deg", 0.0)
        )
        properties = calculate_arrow_properties(
            material_key=material_key,
            length_cm=length_cm,
            outer_diameter_mm=diameter_mm,
            wall_thickness_mm=wall_thickness_mm,
            point_weight_grains=float(arrow_record["point_weight_grains"]),
            fletch_key=fletch_key,
            fletching_length_in=fletch_length_in,
            fletching_height_in=fletch_height_in,
            helical_angle_deg=helix_angle_deg,
        )
        total_mass_g = float(
            arrow_record.get("total_weight_g", arrow_record.get("total_mass_g"))
        )
        total_mass_grains = float(
            arrow_record.get(
                "total_weight_grains",
                arrow_record.get("total_mass_grains", properties["total_mass_grains"]),
            )
        )
        length_in = length_cm / 2.54
        shaft_grains = float(
            arrow_record.get("shaft_mass_grains", properties["shaft_mass_grains"])
        )
        fletch_grains = float(
            arrow_record.get(
                "fletching_weight_grains", properties["fletch_mass_grains"]
            )
        )
        calculated_foc = (
            (
                shaft_grains * (length_in / 2.0)
                + float(arrow_record["point_weight_grains"]) * length_in
                + fletch_grains
                * (fletch_length_in / 2.0)
            )
            / total_mass_grains
            - length_in / 2.0
        ) / length_in * 100.0
        return {
            "name": arrow_record["name"],
            "material_key": material_key,
            "length_cm": length_cm,
            "outer_diameter_mm": diameter_mm,
            "wall_thickness_mm": wall_thickness_mm,
            "point_weight_grains": float(arrow_record["point_weight_grains"]),
            "total_mass_kg": total_mass_g / 1000.0,
            "total_mass_g": total_mass_g,
            "total_mass_grains": total_mass_grains,
            "cd_total": properties["cd_total"],
            "frontal_area_m2": properties["frontal_area_m2"],
            "fletch_cd": properties["fletch_cd"],
            "fletching_length_in": fletch_length_in,
            "fletching_height_in": fletch_height_in,
            "fletching_helix_angle_deg": helix_angle_deg,
            "foc_percent": float(
                arrow_record.get("foc_percent", calculated_foc)
            ),
        }

    @staticmethod
    def _calculate_spine_tuning(
        arrow: dict,
        bow_draw_weight_lbs: float,
        bow_draw_length_inches: float,
        center_offset_mm: float,
    ) -> tuple[dict, dict]:
        spine = calculate_static_spine(
            material_key=arrow["material_key"],
            outer_diameter_mm=arrow["outer_diameter_mm"],
            wall_thickness_mm=arrow["wall_thickness_mm"],
        )
        tuning = evaluate_spine_and_centershot(
            static_spine=spine["static_spine"],
            arrow_length_cm=arrow["length_cm"],
            point_weight_grains=arrow["point_weight_grains"],
            center_offset_mm=center_offset_mm,
            bow_draw_weight_lbs=bow_draw_weight_lbs,
            draw_length_inches=bow_draw_length_inches,
        )
        return spine, tuning

    def _refresh_spine_preview(self, *_):
        arrow = self._get_arrow_inputs()
        bow_record = self._selected_bow_record()
        if bow_record is None:
            bow_draw_weight_lbs = self.draw_weight_spin.value()
            bow_draw_length_inches = self.custom_draw_length_spin.value()
            center_offset_mm = self._signed_center_offset_mm()
        else:
            bow_draw_weight_lbs = float(bow_record["draw_weight_lbs"])
            _, bow_draw_length_inches, _ = self._saved_bow_power_stroke(
                bow_record
            )
            center_offset_mm = float(bow_record.get("off_center_mm", 0.0))

        spine, tuning = self._calculate_spine_tuning(
            arrow,
            bow_draw_weight_lbs,
            bow_draw_length_inches,
            center_offset_mm,
        )
        self.static_spine_label.setText(f'{spine["static_spine"]:.0f}')
        self.dynamic_spine_label.setText(f'{tuning["dynamic_spine"]:.0f}')
        self.recommended_spine_label.setText(
            f'{tuning["recommended_spine"]:.0f}'
        )
        self.tuning_label.setText(f'<b>{tuning["tuning_status"]}</b>')

    @staticmethod
    def _score_impact(dx_cm, dy_cm):
        radius_cm = math.hypot(dx_cm, dy_cm)
        ring_width_cm = BOARD_HALF_SIZE_CM / 10.0
        return max(1, 10 - int(radius_cm // ring_width_cm))

    @staticmethod
    def _format_horizontal_offset(dx_cm):
        direction = "Right" if dx_cm >= 0 else "Left"
        return f"{abs(dx_cm):.1f} cm {direction}"

    @staticmethod
    def _format_vertical_offset(dy_cm):
        direction = "Above" if dy_cm >= 0 else "Below"
        return f"{abs(dy_cm):.1f} cm {direction} center"

    @classmethod
    def _format_impact(cls, dx_cm, dy_cm, score, in_bounds):
        result = "Hit" if in_bounds else "Missed"
        horizontal = cls._format_horizontal_offset(dx_cm)
        vertical = cls._format_vertical_offset(dy_cm)
        return f"{result} {horizontal}, {vertical} (Score: {score}/10)"

    def _simulate_current_flight(self):
        arrow = self._get_arrow_inputs()
        if arrow is None:
            return None
        default_arrow = self.default_arrow_data
        distance_m = self.distance_spin.value()
        bow_record = self._selected_bow_record()
        if bow_record is None:
            manual_bow = self._manual_bow_physics()
            bow_draw_length_inches = manual_bow["draw_length_in"]
            bow_brace_height_cm = manual_bow["brace_height_in"] * 2.54
            bow_power_stroke_in = manual_bow["power_stroke_in"]
            bow_stored_energy_j = manual_bow["stored_energy_j"]
        else:
            (
                bow_brace_height_cm,
                bow_draw_length_inches,
                bow_power_stroke_in,
            ) = self._saved_bow_power_stroke(bow_record)
            bow_stored_energy_j = float(bow_record.get("stored_energy_j", 0.0))
        bow_draw_weight_lbs = (
            float(bow_record["draw_weight_lbs"])
            if bow_record is not None
            else self.draw_weight_spin.value()
        )
        release_height_m = TARGET_CENTER_HEIGHT_M
        aim_vertical_cm, aim_horizontal_cm = self._signed_aim_offsets()
        if bow_record is None:
            center_offset_mm = self._signed_center_offset_mm()
        else:
            center_offset_mm = float(bow_record.get("off_center_mm", 0.0))

        elevation_angle_rad = math.atan2(
            aim_vertical_cm / 100.0,
            distance_m,
        )
        horizontal_aim_angle_rad = math.atan2(
            aim_horizontal_cm / 100.0,
            distance_m,
        )

        spine, tuning = self._calculate_spine_tuning(
            arrow,
            bow_draw_weight_lbs,
            bow_draw_length_inches,
            center_offset_mm,
        )
        arrow_energy_j = (
            self._saved_bow_arrow_energy(bow_record, arrow["total_mass_kg"])
            if bow_record is not None
            else self.energy_spin.value()
        )
        launch_speed = compute_launch_velocity(
            arrow_energy_joules=arrow_energy_j,
            arrow_mass_kg=arrow["total_mass_kg"],
            spine_diff=tuning["spine_diff"],
        )
        total_lateral_angle_rad = (
            horizontal_aim_angle_rad + tuning["lateral_angle_rad"]
        )
        flight = simulate_arrow_flight(
            v0_mps=launch_speed,
            launch_angle_deg=math.degrees(elevation_angle_rad),
            launch_height_m=release_height_m,
            arrow_mass_kg=arrow.get(
                "total_mass_kg", default_arrow["total_mass_kg"]
            ),
            cd_total=arrow.get("cd_total", default_arrow["cd_total"]),
            frontal_area_m2=arrow.get(
                "frontal_area_m2", default_arrow["frontal_area_m2"]
            ),
            lateral_angle_rad=total_lateral_angle_rad,
            target_distance_m=distance_m,
            wind_speed_mps=self.wind_speed_mps,
            wind_clock_hour=self.wind_clock_hour,
            shaft_length_m=arrow.get(
                "length_cm", default_arrow["length_cm"]
            ) / 100.0,
            shaft_outer_diameter_m=arrow.get(
                "outer_diameter_mm", default_arrow["outer_diameter_mm"]
            ) / 1000.0,
            fletch_side_area_m2=(
                1.5
                * arrow.get(
                    "fletching_length_in",
                    default_arrow["fletching_length_in"],
                )
                * 0.0254
                * arrow.get(
                    "fletching_height_in",
                    default_arrow["fletching_height_in"],
                )
                * 0.0254
            ),
        )
        return {
            "arrow": arrow,
            "distance_m": distance_m,
            "bow_draw_weight_lbs": bow_draw_weight_lbs,
            "arrow_energy_j": arrow_energy_j,
            "bow_draw_length_inches": bow_draw_length_inches,
            "bow_brace_height_cm": bow_brace_height_cm,
            "bow_power_stroke_inches": bow_power_stroke_in,
            "bow_stored_energy_j": bow_stored_energy_j,
            "release_height_m": release_height_m,
            "aim_vertical_cm": aim_vertical_cm,
            "aim_horizontal_cm": aim_horizontal_cm,
            "center_offset_mm": center_offset_mm,
            "elevation_angle_rad": elevation_angle_rad,
            "horizontal_aim_angle_rad": horizontal_aim_angle_rad,
            "total_lateral_angle_rad": total_lateral_angle_rad,
            "wind_speed_mps": self.wind_speed_mps,
            "wind_clock_hour": self.wind_clock_hour,
            "spine": spine,
            "tuning": tuning,
            "launch_speed": launch_speed,
            "flight": flight,
        }

    @staticmethod
    def _calculate_flight_telemetry(flight, arrow, release_height_m):
        target_was_reached = flight["target_hit_time_s"] is not None
        launch_speed = flight["v0_mps"]
        initial_energy_j = (
            0.5 * arrow["total_mass_kg"] * launch_speed**2
        )
        if target_was_reached:
            flight_time_s = flight["target_hit_time_s"]
            impact_speed_mps = flight["target_hit_speed_mps"]
            impact_height_m = flight["target_hit_y_m"]
        else:
            flight_time_s = flight["flight_time_s"]
            impact_speed_mps = flight["impact_speed_mps"]
            impact_height_m = 0.0
        impact_energy_j = (
            0.5 * arrow["total_mass_kg"] * impact_speed_mps**2
        )
        initial_mechanical_energy_j = (
            initial_energy_j + arrow["total_mass_kg"] * G * release_height_m
        )
        final_mechanical_energy_j = (
            impact_energy_j
            + arrow["total_mass_kg"] * G * impact_height_m
        )
        energy_lost_to_drag_j = max(
            0.0,
            initial_mechanical_energy_j - final_mechanical_energy_j,
        )
        energy_lost_to_drag_percent = (
            100.0 * energy_lost_to_drag_j / initial_mechanical_energy_j
            if initial_mechanical_energy_j > 0
            else 0.0
        )
        return {
            "v0_mps": launch_speed,
            "initial_energy_j": initial_energy_j,
            "flight_time_s": flight_time_s,
            "impact_speed_mps": impact_speed_mps,
            "impact_energy_j": impact_energy_j,
            "energy_lost_to_drag_j": energy_lost_to_drag_j,
            "energy_lost_to_drag_percent": energy_lost_to_drag_percent,
        }

    def _get_trajectory_graph_data(self, use_current_conditions=False):
        if self.last_shot is not None and not use_current_conditions:
            return self.last_shot
        simulation = self._simulate_current_flight()
        telemetry = self._calculate_flight_telemetry(
            simulation["flight"],
            simulation["arrow"],
            simulation["release_height_m"],
        )
        return {
            **simulation["flight"],
            **telemetry,
            "target_distance_m": simulation["distance_m"],
            "target_width_m": BOARD_SIZE_CM / 100.0,
            "release_height_m": simulation["release_height_m"],
        }

    def shoot(self):
        if len(self.shot_history) >= MAX_SHOTS:
            return self.last_shot

        shot_number = len(self.shot_history) + 1
        simulation = self._simulate_current_flight()
        if simulation is None:
            return None
        arrow = simulation["arrow"]
        distance_m = simulation["distance_m"]
        release_height_m = simulation["release_height_m"]
        aim_vertical_cm = simulation["aim_vertical_cm"]
        aim_horizontal_cm = simulation["aim_horizontal_cm"]
        center_offset_mm = simulation["center_offset_mm"]
        elevation_angle_rad = simulation["elevation_angle_rad"]
        horizontal_aim_angle_rad = simulation["horizontal_aim_angle_rad"]
        spine = simulation["spine"]
        tuning = simulation["tuning"]
        launch_speed = simulation["launch_speed"]
        flight = simulation["flight"]
        dispersion = calculate_dispersion_angle_rad(
            fletch_cd=arrow["fletch_cd"],
            point_weight_grains=arrow["point_weight_grains"],
            spine_diff=tuning["spine_diff"],
            bow_draw_weight_lbs=simulation["bow_draw_weight_lbs"],
            v0_mps=launch_speed,
            foc_percent=arrow["foc_percent"],
            arrow_mass_grains=arrow["total_mass_grains"],
        )
        sigma_cm = distance_m * dispersion["sigma_rad"] * 100.0
        group_radius_90_cm = distance_m * dispersion["r90_rad"] * 100.0
        telemetry = self._calculate_flight_telemetry(
            flight,
            arrow,
            release_height_m,
        )

        diagnostics = []
        recommendations = []
        gpp = arrow["total_mass_grains"] / simulation["bow_draw_weight_lbs"]
        if gpp < 8.0:
            diagnostics.append(
                f"Light arrow: low GPP ({gpp:.1f} gr/lb) may increase launch oscillation and dispersion."
            )
        impact = None
        score = 0
        in_bounds = False
        before_distance_m = 0.0
        det_dx_cm = None
        det_dy_cm = None
        hit_dx_cm = None
        hit_dy_cm = None
        miss_dx_cm = None
        miss_dy_cm = None
        miss_tag = None

        if flight["range_m"] < distance_m or flight["target_hit_y_m"] is None:
            before_distance_m = max(0.0, distance_m - flight["range_m"])
            landing_x_cm = flight["lateral_drift_m"] * 100.0
            landing_y_cm = -TARGET_CENTER_HEIGHT_M * 100.0
            diagnostics.append(
                f"Landed on the ground {before_distance_m:.2f} m BEFORE the target "
                f"({self._format_horizontal_offset(landing_x_cm)})."
            )
            miss_dx_cm = landing_x_cm
            miss_dy_cm = landing_y_cm
            miss_tag = f"#{shot_number} BEFORE -{before_distance_m:.1f}m"
            recommendations.append(
                "Aim higher; if it still falls short, use a stronger/heavier bow or increase "
                "energy. No target-plane impact was available for a measured correction."
            )
            recommendations.append(
                "Horizontal aim correction cannot be measured until the arrow reaches the target."
            )
        else:
            det_dx_cm = flight["target_hit_x_m"] * 100.0
            det_dy_cm = (
                flight["target_hit_y_m"] - TARGET_CENTER_HEIGHT_M
            ) * 100.0
            hit_dx_cm = det_dx_cm + random.gauss(0.0, sigma_cm)
            hit_dy_cm = det_dy_cm + random.gauss(0.0, sigma_cm)
            dx_cm = hit_dx_cm
            dy_cm = hit_dy_cm
            in_bounds = (
                abs(dx_cm) <= BOARD_HALF_SIZE_CM
                and -BOARD_HALF_SIZE_CM <= dy_cm <= BOARD_HALF_SIZE_CM
            )
            in_bounds = bool(in_bounds)
            impact = (dx_cm, dy_cm)
            score = self._score_impact(dx_cm, dy_cm) if in_bounds else 0

            if in_bounds:
                diagnostics.append(
                    f"Hit the 1.5 m × 1.5 m board: "
                    f"{self._format_horizontal_offset(dx_cm)}, "
                    f"{self._format_vertical_offset(dy_cm)} "
                    f"(Score: {score}/10)."
                )
            else:
                miss_details = ", ".join(
                    (
                        self._format_horizontal_offset(dx_cm),
                        self._format_vertical_offset(dy_cm),
                    )
                )
                overshoot_m = flight["range_m"] - distance_m
                diagnostics.append(
                    f"Missed board ({miss_details}) and landed "
                    f"{overshoot_m:.2f} m AFTER the target."
                )
                miss_dx_cm = dx_cm
                miss_dy_cm = dy_cm
                miss_tag = f"#{shot_number} AFTER +{overshoot_m:.1f}m"

            if abs(dy_cm) < 1.0:
                recommendations.append("Vertical aim is centered within 1 cm.")
            elif dy_cm > 0:
                recommendations.append(f"Aim ~{abs(dy_cm):.1f} cm lower.")
                recommendations.append(
                    "If repeated shots continue to land high, consider a weaker/lighter "
                    "bow or reduce energy."
                )
            else:
                recommendations.append(f"Aim ~{abs(dy_cm):.1f} cm higher.")
                if distance_m >= 30.0:
                    recommendations.append(
                        "At this distance, a stronger/heavier bow or more energy may help "
                        "if low impacts persist."
                    )

            if abs(dx_cm) < 1.0:
                recommendations.append("Horizontal aim is centered within 1 cm.")
            elif dx_cm > 0:
                recommendations.append(f"Aim further Left by ~{abs(dx_cm):.1f} cm.")
            else:
                recommendations.append(f"Aim further Right by ~{abs(dx_cm):.1f} cm.")

        spine_difference = tuning["spine_diff"]
        if center_offset_mm == 0:
            if spine_difference < -45.0:
                recommendations.append(
                    "Center-Shot prevents riser-driven lateral paradox drift, but the spine "
                    "is too stiff for this draw weight and may cause vertical porpoising or "
                    "erratic flight. Match the spine to the bow."
                )
            elif spine_difference > 45.0:
                recommendations.append(
                    "Center-Shot prevents riser-driven lateral paradox drift, but the spine "
                    "is too weak for this draw weight and may cause vertical porpoising, "
                    "energy loss, or erratic flight. Match the spine to the bow."
                )
            else:
                recommendations.append(
                    "Center-Shot has no riser-induced lateral paradox drift; spine is well "
                    "matched to the bow's draw weight."
                )
        elif spine_difference < -45.0:
            drift_direction = (
                "left" if tuning["lateral_angle_rad"] < 0 else "right"
            )
            recommendations.append(
                f"Use a WEAKER (higher number) spine or a heavier point; the arrow is too "
                f"stiff and produces {drift_direction} lateral drift."
            )
        elif spine_difference > 45.0:
            drift_direction = (
                "right" if tuning["lateral_angle_rad"] > 0 else "left"
            )
            recommendations.append(
                f"Use a STIFFER (lower number) spine or a lighter point; the arrow is too "
                f"weak and produces {drift_direction} lateral drift."
            )
        else:
            recommendations.append("Spine is well matched.")

        self.arrow_summary_label.setText(
            f'{arrow["name"]} | {arrow["material_key"]} | '
            f'{arrow["length_cm"]:.1f} cm | {arrow["total_mass_g"]:.1f} g | '
            f'FOC {arrow["foc_percent"]:.1f}% | '
            f'{arrow["fletching_helix_angle_deg"]:+.1f}° helical'
        )
        self.power_stroke_telemetry_label.setText(
            f'{simulation["bow_brace_height_cm"]:.1f} cm brace / '
            f'{simulation["bow_draw_length_inches"]:.1f}" draw / '
            f'{simulation["bow_power_stroke_inches"]:.1f}" stroke '
            f'({simulation["bow_power_stroke_inches"] * 0.0254:.3f} m); '
            f'{simulation["bow_stored_energy_j"]:.1f} J stored'
        )
        self.aim_label.setText(
            f"{math.degrees(elevation_angle_rad):.2f}° / "
            f"{math.degrees(horizontal_aim_angle_rad):.2f}°"
        )
        self.ei_label.setText(f'{spine["ei_nm2"]:.3f} N·m²')
        self.static_spine_label.setText(f'{spine["static_spine"]:.0f}')
        self.dynamic_spine_label.setText(f'{tuning["dynamic_spine"]:.0f}')
        self.recommended_spine_label.setText(f'{tuning["recommended_spine"]:.0f}')
        self.tuning_label.setText(
            f'{tuning["tuning_status"]} (Δ {spine_difference:+.0f})'
        )
        self.launch_speed_label.setText(f"{launch_speed:.2f} m/s")
        self.group_radius_label.setText(f"±{group_radius_90_cm:.1f} cm")
        self.range_label.setText(f'{flight["range_m"]:.2f} m')
        self.impact_label.setText(
            f"Landed on the ground {before_distance_m:.2f} m BEFORE the target"
            if impact is None
            else self._format_impact(impact[0], impact[1], score, in_bounds)
        )
        self.score_label.setText(f"{score}/10")
        self.diagnostics_label.setText("\n".join(diagnostics + recommendations))

        self.last_shot = {
            **spine,
            **tuning,
            **flight,
            **telemetry,
            "deterministic_impact_dx_cm": det_dx_cm,
            "deterministic_impact_dy_cm": det_dy_cm,
            "impact_dx_cm": None if impact is None else impact[0],
            "impact_dy_cm": None if impact is None else impact[1],
            "dispersion_sigma_rad": dispersion["sigma_rad"],
            "group_radius_90_cm": group_radius_90_cm,
            "ring_score": score,
            "in_bounds": in_bounds,
            "center_offset_mm": center_offset_mm,
            "bow_draw_weight_lbs": simulation["bow_draw_weight_lbs"],
            "bow_draw_length_inches": simulation["bow_draw_length_inches"],
            "bow_brace_height_cm": simulation["bow_brace_height_cm"],
            "bow_power_stroke_inches": simulation["bow_power_stroke_inches"],
            "bow_stored_energy_j": simulation["bow_stored_energy_j"],
            "arrow_energy_j": simulation["arrow_energy_j"],
            "arrow_name": arrow["name"],
            "arrow_point_weight_grains": arrow["point_weight_grains"],
            "arrow_foc_percent": arrow["foc_percent"],
            "arrow_cd_total": arrow["cd_total"],
            "arrow_fletching_length_in": arrow["fletching_length_in"],
            "arrow_fletching_height_in": arrow["fletching_height_in"],
            "arrow_fletching_helix_angle_deg": (
                arrow["fletching_helix_angle_deg"]
            ),
            "arrow_static_spine": spine["static_spine"],
            "vertical_aim_offset_cm": aim_vertical_cm,
            "horizontal_aim_offset_cm": aim_horizontal_cm,
            "target_distance_m": distance_m,
            "release_height_m": release_height_m,
            "arrow_mass_kg": arrow["total_mass_kg"],
        }
        self.shot_history.append(
            {
                "shot_number": shot_number,
                "in_bounds": in_bounds,
                "impact_dx_cm": (
                    hit_dx_cm if hit_dx_cm is not None else miss_dx_cm
                ),
                "impact_dy_cm": (
                    hit_dy_cm if hit_dy_cm is not None else miss_dy_cm
                ),
                "deterministic_dx_cm": det_dx_cm,
                "deterministic_dy_cm": det_dy_cm,
                "group_radius_90_cm": group_radius_90_cm,
                "miss_dx_cm": miss_dx_cm,
                "miss_dy_cm": miss_dy_cm,
                "miss_tag": miss_tag,
                "ring_score": score,
            }
        )
        self.total_score += score
        self.target_canvas.set_shots(self.shot_history, telemetry)
        self._update_round_controls()
        if (
            self.trajectory_graph_window is not None
            and self.trajectory_graph_window.isVisible()
        ):
            self.trajectory_graph_window.refresh()
        return self.last_shot
