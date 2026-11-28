import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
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

from arrow_material import get_arrow_material
from flight_archery import (
    calculate_static_spine,
    compute_launch_velocity,
    evaluate_spine_and_centershot,
    simulate_arrow_flight,
)


BOARD_SIZE_CM = 150.0
BOARD_HALF_SIZE_CM = BOARD_SIZE_CM / 2.0
TARGET_CENTER_HEIGHT_M = BOARD_SIZE_CM / 200.0


class TargetCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 360)
        self._impact = None
        self._directional_indicator = None
        self._status_message = "Set your shot and select Shoot!"

    def sizeHint(self):
        return QSize(440, 440)

    def set_impact(
        self,
        hit_x_cm: float | None,
        hit_y_cm: float | None,
        in_bounds: bool,
        directional_label: str | None = None,
    ):
        self._directional_indicator = None
        coordinates_valid = (
            hit_x_cm is not None
            and hit_y_cm is not None
            and math.isfinite(hit_x_cm)
            and math.isfinite(hit_y_cm)
        )
        inside_board = (
            coordinates_valid
            and -BOARD_HALF_SIZE_CM <= hit_x_cm <= BOARD_HALF_SIZE_CM
            and -BOARD_HALF_SIZE_CM <= hit_y_cm <= BOARD_HALF_SIZE_CM
        )

        if directional_label is not None:
            self._impact = None
            if coordinates_valid:
                max_component = max(abs(hit_x_cm), abs(hit_y_cm))
                border_scale = (
                    (BOARD_HALF_SIZE_CM - 2.0) / max_component
                    if max_component > 0
                    else 0.0
                )
                border_x = hit_x_cm * border_scale
                border_y = hit_y_cm * border_scale
            else:
                border_x, border_y = 0.0, -BOARD_HALF_SIZE_CM + 2.0
            self._directional_indicator = (
                border_x,
                border_y,
                directional_label,
            )
            self._status_message = ""
        elif in_bounds and inside_board:
            self._impact = (hit_x_cm, hit_y_cm)
            self._status_message = ""
        elif coordinates_valid:
            self._impact = None
            max_component = max(abs(hit_x_cm), abs(hit_y_cm))
            if max_component == 0:
                border_x, border_y = 0.0, -BOARD_HALF_SIZE_CM + 2.0
            else:
                border_scale = (BOARD_HALF_SIZE_CM - 2.0) / max_component
                border_x = hit_x_cm * border_scale
                border_y = hit_y_cm * border_scale
            direction_parts = []
            if abs(hit_x_cm) >= 0.5:
                direction = "Right" if hit_x_cm > 0 else "Left"
                direction_parts.append(f"{abs(hit_x_cm):.0f} cm {direction}")
            if abs(hit_y_cm) >= 0.5:
                direction = "Above" if hit_y_cm > 0 else "Below"
                direction_parts.append(f"{abs(hit_y_cm):.0f} cm {direction}")
            label = "OUT: " + (", ".join(direction_parts) or "outside board")
            self._directional_indicator = (border_x, border_y, label)
            self._status_message = ""
        else:
            self._impact = None
            self._status_message = "NO TARGET IMPACT"
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f4f6f8"))

        margin = 20.0
        side = min(self.width(), self.height()) - 2.0 * margin
        board = QRectF(
            (self.width() - side) / 2.0,
            (self.height() - side) / 2.0,
            side,
            side,
        )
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

        if self._directional_indicator is not None:
            border_x_cm, border_y_cm, label = self._directional_indicator
            scale = side / BOARD_SIZE_CM
            endpoint = QPointF(
                center.x() + border_x_cm * scale,
                center.y() - border_y_cm * scale,
            )
            vector_x = endpoint.x() - center.x()
            vector_y = endpoint.y() - center.y()
            vector_length = math.hypot(vector_x, vector_y)
            unit_x = vector_x / vector_length
            unit_y = vector_y / vector_length
            tip_base = QPointF(
                endpoint.x() - unit_x * 13.0,
                endpoint.y() - unit_y * 13.0,
            )
            perpendicular = QPointF(-unit_y * 5.5, unit_x * 5.5)

            painter.setPen(QPen(QColor("#b71c1c"), 3.0))
            painter.drawLine(center, tip_base)
            painter.setPen(QPen(QColor("#8e1717"), 1.0))
            painter.setBrush(QBrush(QColor("#c62828")))
            painter.drawPolygon(
                QPolygonF(
                    [
                        endpoint,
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

            label_width = min(board.width() - 12.0, max(130.0, len(label) * 7.0))
            if border_x_cm > 20.0:
                label_left = endpoint.x() - label_width - 8.0
            elif border_x_cm < -20.0:
                label_left = endpoint.x() + 8.0
            else:
                label_left = endpoint.x() - label_width / 2.0
            label_top = endpoint.y() - 28.0
            label_rect = QRectF(label_left, label_top, label_width, 22.0)
            label_rect.moveLeft(
                min(max(label_rect.left(), board.left() + 3.0), board.right() - label_width - 3.0)
            )
            label_rect.moveTop(
                min(max(label_rect.top(), board.top() + 3.0), board.bottom() - 25.0)
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 230)))
            painter.drawRoundedRect(label_rect, 3.0, 3.0)
            painter.setPen(QPen(QColor("#9f1d1d")))
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, label)
        elif self._impact is not None:
            hit_x_cm, hit_y_cm = self._impact
            scale = side / BOARD_SIZE_CM
            impact_point = QPointF(
                center.x() + hit_x_cm * scale,
                center.y() - hit_y_cm * scale,
            )
            painter.setPen(QPen(QColor("#5b1d1d"), 1.5))
            painter.setBrush(QBrush(QColor("#e53935")))
            painter.drawEllipse(impact_point, 6.0, 6.0)

            coordinate_text = f"({hit_x_cm:+.1f}, {hit_y_cm:+.1f}) cm"
            text_rect = QRectF(
                impact_point.x() + 9.0,
                impact_point.y() - 23.0,
                112.0,
                22.0,
            )
            text_rect.moveLeft(
                min(max(text_rect.left(), board.left() + 3.0), board.right() - 115.0)
            )
            text_rect.moveTop(
                min(max(text_rect.top(), board.top() + 3.0), board.bottom() - 25.0)
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 220)))
            painter.drawRoundedRect(text_rect, 3.0, 3.0)
            painter.setPen(QPen(QColor("#27313a")))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, coordinate_text)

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


class TargetShootingWindow(QWidget):
    def __init__(self, arrow_window=None):
        super().__init__()
        self.setWindowTitle("Target & Shooting Simulator")
        self.arrow_window = arrow_window
        self.last_shot = None
        self.signed_elevation_diff_m = 0.0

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
        results_form.addRow("Ground Range:", self.range_label)
        results_form.addRow("Impact:", self.impact_label)
        results_form.addRow("Ring Score:", self.score_label)
        results_group.setLayout(results_form)

        diagnostics_group = QGroupBox("Diagnostics & Recommendations")
        diagnostics_layout = QVBoxLayout()
        diagnostics_layout.addWidget(self.diagnostics_label)
        diagnostics_group.setLayout(diagnostics_layout)

        self.target_canvas = TargetCanvas()
        left_layout = QVBoxLayout()
        left_layout.addWidget(setup_group)
        left_layout.addWidget(self.shoot_button)
        left_layout.addWidget(results_group)
        left_layout.addStretch()

        right_layout = QVBoxLayout()
        right_layout.addWidget(self.target_canvas, 3)
        right_layout.addWidget(diagnostics_group, 1)

        content_layout = QHBoxLayout()
        content_layout.addLayout(left_layout, 1)
        content_layout.addLayout(right_layout, 1)
        self.setLayout(content_layout)
        self.setMinimumSize(1120, 760)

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
            }

        state = self.arrow_window.get_current_arrow_state()
        material_key = self.arrow_window.material_combo.currentText()
        material = get_arrow_material(material_key)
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

    def shoot(self):
        arrow = self._get_arrow_inputs()
        distance_m = self.distance_spin.value()
        target_center_height_m = (
            TARGET_CENTER_HEIGHT_M + self.signed_elevation_diff_m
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

        diagnostics = []
        recommendations = []
        impact = None
        score = 0
        in_bounds = False
        before_distance_m = 0.0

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
            self.target_canvas.set_impact(
                landing_x_cm,
                landing_y_cm,
                False,
                directional_label=f"BEFORE: -{before_distance_m:.1f} m",
            )
            recommendations.append(
                "Aim higher; if it still falls short, use a stronger/heavier bow or increase "
                "energy. No target-plane impact was available for a measured correction."
            )
            recommendations.append(
                "Horizontal aim correction cannot be measured until the arrow reaches the target."
            )
        else:
            dx_cm = flight["target_hit_x_m"] * 100.0
            target_hit_local_y_m = (
                flight["target_hit_y_m"] - self.signed_elevation_diff_m
            )
            dy_cm = (target_hit_local_y_m - TARGET_CENTER_HEIGHT_M) * 100.0
            in_bounds = (
                abs(dx_cm) <= BOARD_HALF_SIZE_CM
                and 0.0 <= target_hit_local_y_m <= BOARD_SIZE_CM / 100.0
            )
            in_bounds = bool(in_bounds)
            impact = (dx_cm, dy_cm)
            score = self._score_impact(dx_cm, dy_cm) if in_bounds else 0
            self.target_canvas.set_impact(dx_cm, dy_cm, in_bounds)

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
                landing_x_cm = flight["lateral_drift_m"] * 100.0
                landing_y_cm = -TARGET_CENTER_HEIGHT_M * 100.0
                self.target_canvas.set_impact(
                    landing_x_cm,
                    landing_y_cm,
                    False,
                    directional_label=f"AFTER: +{overshoot_m:.1f} m",
                )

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
            "impact_dx_cm": None if impact is None else impact[0],
            "impact_dy_cm": None if impact is None else impact[1],
            "ring_score": score,
            "in_bounds": in_bounds,
            "center_offset_mm": center_offset_mm,
            "vertical_aim_offset_cm": aim_vertical_cm,
            "horizontal_aim_offset_cm": aim_horizontal_cm,
        }
        return self.last_shot
