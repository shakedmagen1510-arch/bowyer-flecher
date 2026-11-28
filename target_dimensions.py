import math
import random

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arrow_dimensions import FLETCHING_SIZES
from arrow_material import get_arrow_material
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


class TrajectoryGraphWindow(QWidget):
    def __init__(self, target_window):
        super().__init__(target_window, Qt.WindowType.Window)
        self.target_window = target_window
        self.setWindowTitle("X-Y Arrow Trajectory")
        self.setMinimumSize(900, 400)
        self.resize(1050, 480)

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

        self.graph_canvas = TrajectoryGraphCanvas()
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

    def refresh(self):
        self.graph_data = self.target_window._get_trajectory_graph_data()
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


class TargetShootingWindow(QWidget):
    def __init__(self, arrow_window=None):
        super().__init__()
        self.setWindowTitle("Target & Shooting Simulator")
        self.arrow_window = arrow_window
        self.last_shot = None
        self.trajectory_graph_window = None
        self.signed_elevation_diff_m = 0.0
        self.shot_history = []
        self.total_score = 0

        setup_group = QGroupBox("Target & Bow Setup")
        setup_form = QFormLayout()

        self.distance_spin = self._spin_box(10.0, 100.0, 30.0, 1.0, " m")
        self.energy_spin = self._spin_box(10.0, 120.0, 45.0, 1.0, " J")
        self.draw_weight_spin = self._spin_box(15.0, 120.0, 45.0, 1.0, " lbs")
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
        self.elevation_button = QPushButton("Elevation Change (0.0 m)")
        self.elevation_button.clicked.connect(self.open_elevation_dialog)

        setup_form.addRow("Target Distance:", self.distance_spin)
        setup_form.addRow("Energy Transferred to Arrow:", self.energy_spin)
        setup_form.addRow("Bow Draw Weight:", self.draw_weight_spin)
        setup_form.addRow(
            "Center-Shot Offset:",
            self._directional_control(
                self.center_offset_spin, self.center_offset_direction
            ),
        )
        setup_form.addRow(self.elevation_button)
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

        self.target_canvas = TargetCanvas()
        self.trajectory_graph_button = QPushButton("Open X-Y Trajectory Graph")
        self.trajectory_graph_button.setStyleSheet(
            "QPushButton { background-color: #1565c0; color: white; "
            "font-weight: bold; padding: 9px 14px; border: none; border-radius: 4px; }"
            "QPushButton:hover { background-color: #0d47a1; }"
        )
        self.trajectory_graph_button.clicked.connect(self.open_trajectory_graph)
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

        left_layout = QVBoxLayout()
        left_layout.addWidget(setup_group)
        left_layout.addWidget(self.shoot_button)
        left_layout.addWidget(results_group)
        left_layout.addWidget(self.trajectory_graph_button)
        left_layout.addStretch()

        right_layout = QVBoxLayout()
        right_layout.addWidget(session_bar)
        right_layout.addWidget(self.target_canvas, 3)
        right_layout.addWidget(diagnostics_group, 1)

        content_layout = QHBoxLayout()
        content_layout.addLayout(left_layout, 1)
        content_layout.addLayout(right_layout, 1)
        self.setLayout(content_layout)
        self.setMinimumSize(1120, 760)
        self._update_round_controls()

    def _update_round_controls(self):
        shots_fired = len(self.shot_history)
        self.shots_counter_label.setText(
            f"Shots: {shots_fired} / {MAX_SHOTS}"
        )
        self.total_score_label.setText(
            f"Total Score: {self.total_score} / {MAX_SHOTS * 10}"
        )
        round_complete = shots_fired == MAX_SHOTS
        self.shoot_button.setEnabled(not round_complete)
        self.shoot_button.setText(
            "Round Complete (5/5)" if round_complete else "Shoot!"
        )
        can_change_arrow = shots_fired == 0 or round_complete
        self.change_arrow_button.setEnabled(
            can_change_arrow and self.arrow_window is not None
        )
        if self.arrow_window is not None:
            self.arrow_window.set_editing_locked(
                1 <= shots_fired < MAX_SHOTS
            )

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
        self.arrow_window.set_editing_locked(False)
        self.arrow_window.show()
        self.arrow_window.raise_()
        self.arrow_window.activateWindow()

    def open_elevation_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Terrain / Elevation Change")
        form = QFormLayout(dialog)

        elevation_spin = self._spin_box(
            0.0, 50.0, abs(self.signed_elevation_diff_m), 0.5, " m"
        )
        direction_combo = QComboBox()
        direction_combo.addItems(
            ("Target Above Shooter (Uphill)", "Target Below Shooter (Downhill)")
        )
        if self.signed_elevation_diff_m < 0:
            direction_combo.setCurrentIndex(1)

        form.addRow("Elevation Difference:", elevation_spin)
        form.addRow("Direction:", direction_combo)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            elevation_diff_m = elevation_spin.value()
            if direction_combo.currentIndex() == 1:
                elevation_diff_m = -elevation_diff_m
            self.signed_elevation_diff_m = elevation_diff_m
            label_value = (
                f"{elevation_diff_m:+.1f}"
                if elevation_diff_m != 0
                else "0.0"
            )
            self.elevation_button.setText(f"Elevation Change ({label_value} m)")
            self._update_aim_limits()
            self._update_angle_readouts()

    def open_trajectory_graph(self):
        if self.trajectory_graph_window is None:
            self.trajectory_graph_window = TrajectoryGraphWindow(self)
        self.trajectory_graph_window.refresh()
        self.trajectory_graph_window.show()
        self.trajectory_graph_window.raise_()
        self.trajectory_graph_window.activateWindow()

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
        max_vertical_cm = max(
            0.0,
            (
                distance_m * math.tan(math.radians(45.0))
                - abs(self.signed_elevation_diff_m)
            )
            * 100.0,
        )
        max_horizontal_cm = (
            distance_m * math.tan(math.radians(20.0)) * 100.0
        )
        max_vertical_cm = math.floor(max_vertical_cm * 100.0) / 100.0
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
        target_center_height_m = (
            TARGET_CENTER_HEIGHT_M + self.signed_elevation_diff_m
        )
        release_height_m = TARGET_CENTER_HEIGHT_M
        vertical_angle_deg = math.degrees(
            math.atan2(
                target_center_height_m
                + aim_vertical_cm / 100.0
                - release_height_m,
                distance_m,
            )
        )
        horizontal_angle_deg = math.degrees(
            math.atan2(aim_horizontal_cm / 100.0, distance_m)
        )
        self.vertical_angle_label.setText(f"{vertical_angle_deg:+.2f}°")
        self.horizontal_angle_label.setText(f"{horizontal_angle_deg:+.2f}°")

    def _signed_center_offset_mm(self):
        direction = self.center_offset_direction.currentText()
        if direction == "Center-Shot (0 mm)":
            return 0.0
        offset_mm = self.center_offset_spin.value()
        if direction == "Right of Center (LH Traditional)":
            return -offset_mm
        return offset_mm

    def _get_arrow_inputs(self):
        if self.arrow_window is None:
            return {
                "material_key": "Cedar",
                "length_cm": 76.0,
                "outer_diameter_mm": 8.0,
                "wall_thickness_mm": None,
                "point_weight_grains": 125.0,
                "total_mass_kg": 0.032,
                "total_mass_g": 32.0,
                "cd_total": 1.5,
                "frontal_area_m2": math.pi / 4.0 * 0.008**2,
                "fletch_cd": FLETCHING_SIZES["M"]["base_fletch_cd"],
            }

        state = self.arrow_window.get_current_arrow_state()
        material_key = self.arrow_window.material_combo.currentText()
        material = get_arrow_material(material_key)
        fletch_key = self.arrow_window.fletch_combo.currentData()
        return {
            "material_key": material_key,
            "length_cm": self.arrow_window.length_spin.value(),
            "outer_diameter_mm": self.arrow_window.od_spin.value(),
            "wall_thickness_mm": (
                None
                if material["structure"] == "Solid"
                else self.arrow_window.wall_spin.value()
            ),
            "point_weight_grains": self.arrow_window.point_spin.value(),
            "total_mass_kg": state["total_mass_kg"],
            "total_mass_g": state["total_mass_g"],
            "cd_total": state["cd_total"],
            "frontal_area_m2": state["frontal_area_m2"],
            "fletch_cd": FLETCHING_SIZES[fletch_key]["base_fletch_cd"],
        }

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
        distance_m = self.distance_spin.value()
        target_ground_height_m = self.signed_elevation_diff_m
        target_center_height_m = (
            TARGET_CENTER_HEIGHT_M + target_ground_height_m
        )
        release_height_m = TARGET_CENTER_HEIGHT_M
        aim_vertical_cm, aim_horizontal_cm = self._signed_aim_offsets()
        center_offset_mm = self._signed_center_offset_mm()

        elevation_angle_rad = math.atan2(
            target_center_height_m + aim_vertical_cm / 100.0 - release_height_m,
            distance_m,
        )
        horizontal_aim_angle_rad = math.atan2(
            aim_horizontal_cm / 100.0,
            distance_m,
        )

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
            bow_draw_weight_lbs=self.draw_weight_spin.value(),
        )
        launch_speed = compute_launch_velocity(
            arrow_energy_joules=self.energy_spin.value(),
            arrow_mass_kg=arrow["total_mass_kg"],
        )
        total_lateral_angle_rad = (
            horizontal_aim_angle_rad + tuning["lateral_angle_rad"]
        )
        flight = simulate_arrow_flight(
            v0_mps=launch_speed,
            launch_angle_deg=math.degrees(elevation_angle_rad),
            launch_height_m=release_height_m,
            arrow_mass_kg=arrow["total_mass_kg"],
            cd_total=arrow["cd_total"],
            frontal_area_m2=arrow["frontal_area_m2"],
            lateral_angle_rad=total_lateral_angle_rad,
            target_distance_m=distance_m,
        )
        return {
            "arrow": arrow,
            "distance_m": distance_m,
            "target_ground_height_m": target_ground_height_m,
            "release_height_m": release_height_m,
            "aim_vertical_cm": aim_vertical_cm,
            "aim_horizontal_cm": aim_horizontal_cm,
            "center_offset_mm": center_offset_mm,
            "elevation_angle_rad": elevation_angle_rad,
            "horizontal_aim_angle_rad": horizontal_aim_angle_rad,
            "total_lateral_angle_rad": total_lateral_angle_rad,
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

    def _get_trajectory_graph_data(self):
        if self.last_shot is not None:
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
            "target_ground_height_m": simulation["target_ground_height_m"],
            "release_height_m": simulation["release_height_m"],
        }

    def shoot(self):
        if len(self.shot_history) >= MAX_SHOTS:
            return self.last_shot

        shot_number = len(self.shot_history) + 1
        simulation = self._simulate_current_flight()
        arrow = simulation["arrow"]
        distance_m = simulation["distance_m"]
        release_height_m = simulation["release_height_m"]
        aim_vertical_cm = simulation["aim_vertical_cm"]
        aim_horizontal_cm = simulation["aim_horizontal_cm"]
        center_offset_mm = simulation["center_offset_mm"]
        elevation_angle_rad = simulation["elevation_angle_rad"]
        horizontal_aim_angle_rad = simulation["horizontal_aim_angle_rad"]
        total_lateral_angle_rad = simulation["total_lateral_angle_rad"]
        spine = simulation["spine"]
        tuning = simulation["tuning"]
        launch_speed = simulation["launch_speed"]
        flight = simulation["flight"]
        dispersion = calculate_dispersion_angle_rad(
            fletch_cd=arrow["fletch_cd"],
            point_weight_grains=arrow["point_weight_grains"],
            spine_diff=tuning["spine_diff"],
            bow_draw_weight_lbs=self.draw_weight_spin.value(),
            v0_mps=launch_speed,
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
            landing_x_cm = (
                flight["range_m"] * math.tan(total_lateral_angle_rad) * 100.0
            )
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
            target_hit_local_y_m = (
                flight["target_hit_y_m"] - self.signed_elevation_diff_m
            )
            det_dy_cm = (
                target_hit_local_y_m - TARGET_CENTER_HEIGHT_M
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
            f'{arrow["material_key"]} | {arrow["length_cm"]:.1f} cm | '
            f'{arrow["total_mass_g"]:.1f} g'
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
            "vertical_aim_offset_cm": aim_vertical_cm,
            "horizontal_aim_offset_cm": aim_horizontal_cm,
            "target_distance_m": distance_m,
            "target_ground_height_m": simulation["target_ground_height_m"],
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
