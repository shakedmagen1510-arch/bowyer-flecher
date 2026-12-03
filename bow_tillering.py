"""
bow_tillering.py
Interactive 1:1 proportional side-view Tillering Tree GUI, live draw-length slider
(from Brace Height up to 32 inches), per-station stress color mapping
(Green -> Yellow -> Orange -> Red failure marker), Force-Draw summary,
and JSON bow design saving.
"""

import json
import math
import numbers
import uuid
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from experiment_engine import M_TO_IN, simulate_full_draw_curve_fiber
from bow_geometry import BOW_STYLES
from bow_material import get_bow_material

SAVED_BOWS_FILE = Path("saved_bows.json")
HEAT_TREATABLE_BOW_WOODS = frozenset(
    {
        "White Mulberry",
        "Red Mulberry",
        "Osage Orange",
        "Ash",
        "Apple",
        "Hickory",
        "Red Oak",
        "Bamboo",
    }
)


def stress_ratio_to_color(ratio: float) -> QColor:
    """
    Smooth color gradient for limb stress utilization (0.0 -> 1.0+):
    - 0.00 to 0.55: Green (#2e7d32 -> #66bb6a)
    - 0.55 to 0.80: Yellow (#fbc02d)
    - 0.80 to 1.00: Orange (#ef6c00)
    - >= 1.00:      Crimson Red (#c62828) - Structural Failure / Chrysals
    """
    if ratio <= 0.55:
        t = max(0.0, ratio / 0.55)
        r = int(46 + t * (139 - 46))
        g = int(125 + t * (195 - 125))
        b = int(50 + t * (74 - 50))
        return QColor(r, g, b)
    if ratio <= 0.80:
        t = (ratio - 0.55) / 0.25
        r = int(139 + t * (251 - 139))
        g = int(195 + t * (192 - 195))
        b = int(74 + t * (45 - 74))
        return QColor(r, g, b)
    if ratio < 1.00:
        t = (ratio - 0.80) / 0.20
        r = int(251 + t * (239 - 251))
        g = int(192 + t * (108 - 192))
        b = int(45 + t * (0 - 45))
        return QColor(r, g, b)
    return QColor("#c62828")


class TilleringCanvas(QWidget):
    """
    Proportional 1:1 side-view Tillering Tree canvas.
    Displays unstrung ghost profile, live bent bow limbs colored by local stress,
    taut string from upper tip -> nock draw position -> lower tip, and failure callout.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(620, 620)
        self._bow_model = None
        self._draw_state = None
        self._brace_height_m = 0.16

    def set_state(self, bow_model: dict, draw_state: dict, brace_height_m: float):
        self._bow_model = bow_model
        self._draw_state = draw_state
        self._brace_height_m = brace_height_m
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f5f7fa"))

        if not self._bow_model or not self._draw_state:
            painter.end()
            return

        stations = self._bow_model["stations"]
        half_len_m = self._bow_model["half_length_m"]
        max_draw_domain_m = 34.0 * 0.0254  # 34 אינץ' רוחב תחום אופקי
        max_reflex_m = max(0.05, self._bow_model.get("unstrung_tip_y_m", 0.0) + 0.04)

        margin_left = 48.0
        margin_right = 32.0
        margin_top = 36.0
        margin_bottom = 36.0

        avail_w = self.width() - margin_left - margin_right
        avail_h = self.height() - margin_top - margin_bottom

        # קנה מידה 1:1 אמיתי (1 מטר אנכי = 1 מטר אופקי)
        total_w_m = max_reflex_m + max_draw_domain_m
        total_h_m = max(2.0 * half_len_m * 1.06, 1.10)
        scale = min(avail_w / total_w_m, avail_h / total_h_m)

        # מיקום קו הייחוס של גב הידית (y_draw = 0) ואמצע הקשת (x = 0)
        grip_x_px = margin_left + max_reflex_m * scale
        center_y_px = self.height() / 2.0

        # 1. רשת אינצ'ים של מתקן הטילרינג (Tillering Tree Scale)
        painter.setPen(QPen(QColor("#e0e6ed"), 1.0))
        font_small = QFont()
        font_small.setPointSize(8)
        painter.setFont(font_small)

        for inch in range(0, 34, 2):
            y_m = inch * 0.0254
            px = grip_x_px + y_m * scale
            if px > self.width() - 12:
                break
            is_major = (inch % 4 == 0)
            painter.setPen(
                QPen(
                    QColor("#b0bec5" if is_major else "#e0e6ed"),
                    1.2 if is_major else 0.8,
                    Qt.PenStyle.SolidLine if inch == 0 else Qt.PenStyle.DashLine,
                )
            )
            painter.drawLine(
                QPointF(px, margin_top),
                QPointF(px, self.height() - margin_bottom),
            )
            if is_major:
                painter.setPen(QPen(QColor("#546e7a")))
                painter.drawText(
                    QRectF(px - 16, self.height() - margin_bottom + 4, 32, 18),
                    Qt.AlignmentFlag.AlignCenter,
                    f'{inch}"',
                )

        # קו אופקי מרכזי (ציר המשיכה של החץ)
        painter.setPen(QPen(QColor("#90a4ae"), 1.0, Qt.PenStyle.DashDotLine))
        painter.drawLine(
            QPointF(grip_x_px - max_reflex_m * scale, center_y_px),
            QPointF(self.width() - margin_right, center_y_px),
        )

        # 2. ציור קשת רפאים (Unstrung Ghost Profile)
        ghost_upper = []
        ghost_lower = []
        for st in stations:
            gx = grip_x_px - st["y0_m"] * scale
            gy_u = center_y_px - st["x0_m"] * scale
            gy_l = center_y_px + st["x0_m"] * scale
            ghost_upper.append(QPointF(gx, gy_u))
            ghost_lower.append(QPointF(gx, gy_l))

        painter.setPen(QPen(QColor(120, 144, 156, 110), 1.5, Qt.PenStyle.DotLine))
        for k in range(len(ghost_upper) - 1):
            painter.drawLine(ghost_upper[k], ghost_upper[k + 1])
            painter.drawLine(ghost_lower[k], ghost_lower[k + 1])

        # 3. ציור הזרועות המכופפות צבועות לפי מאמץ מקומי בכל מקטע
        xs_m = self._draw_state["xs_m"]
        ys_m = self._draw_state["ys_m"]
        thetas = self._draw_state["thetas_rad"]
        stresses = self._draw_state["station_stresses"]

        fail_point_px = None
        max_ratio_seen = 0.0

        for i, st in enumerate(stations):
            th1 = thetas[i]
            th2 = thetas[i + 1]
            t = st["thickness_m"]

            # וקטור עובי מהגב לכיוון הבטן
            nx1, ny1 = -math.sin(th1), math.cos(th1)
            nx2, ny2 = -math.sin(th2), math.cos(th2)

            # קואורדינטות גב ובטן של המקטע (חצי עליון)
            bx1 = grip_x_px + ys_m[i] * scale
            by1 = center_y_px - xs_m[i] * scale
            bx2 = grip_x_px + ys_m[i + 1] * scale
            by2 = center_y_px - xs_m[i + 1] * scale

            vx1 = grip_x_px + (ys_m[i] + t * ny1) * scale
            vy1 = center_y_px - (xs_m[i] + t * nx1) * scale
            vx2 = grip_x_px + (ys_m[i + 1] + t * ny2) * scale
            vy2 = center_y_px - (xs_m[i + 1] + t * nx2) * scale

            ratio = stresses[i]["peak_ratio"]
            color = QColor("#455a64") if st["is_rigid"] else stress_ratio_to_color(ratio)

            if not st["is_rigid"] and ratio > max_ratio_seen:
                max_ratio_seen = ratio
                if ratio >= 1.0:
                    fail_point_px = QPointF(0.5 * (bx1 + bx2), 0.5 * (by1 + by2))

            painter.setPen(QPen(color.darker(115), 0.7))
            painter.setBrush(QBrush(color))

            # מקטע זרוע עליונה
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(bx1, by1),
                        QPointF(bx2, by2),
                        QPointF(vx2, vy2),
                        QPointF(vx1, vy1),
                    ]
                )
            )

            # מקטע זרוע תחתונה (סימטרי)
            by1_l = center_y_px + xs_m[i] * scale
            by2_l = center_y_px + xs_m[i + 1] * scale
            vy1_l = center_y_px + (xs_m[i] + t * nx1) * scale
            vy2_l = center_y_px + (xs_m[i + 1] + t * nx2) * scale
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(bx1, by1_l),
                        QPointF(bx2, by2_l),
                        QPointF(vx2, vy2_l),
                        QPointF(vx1, vy1_l),
                    ]
                )
            )

        # 4. ציור המיתר ונקודת האחיזה (Nock)
        tip_x_px = grip_x_px + ys_m[-1] * scale
        tip_y_upper_px = center_y_px - xs_m[-1] * scale
        tip_y_lower_px = center_y_px + xs_m[-1] * scale

        nock_x_px = grip_x_px + self._draw_state["draw_y_m"] * scale
        nock_y_px = center_y_px

        painter.setPen(QPen(QColor("#263238"), 2.0))
        painter.drawLine(QPointF(tip_x_px, tip_y_upper_px), QPointF(nock_x_px, nock_y_px))
        painter.drawLine(QPointF(nock_x_px, nock_y_px), QPointF(tip_x_px, tip_y_lower_px))

        # נקודת Nock
        painter.setPen(QPen(QColor("#ffffff"), 1.5))
        painter.setBrush(QBrush(QColor("#d32f2f")))
        painter.drawEllipse(QPointF(nock_x_px, nock_y_px), 5.0, 5.0)

        # 5. סימון נקודת כשל אם המאמץ חצה 100%
        if fail_point_px is not None:
            painter.setPen(QPen(QColor("#b71c1c"), 2.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(fail_point_px, 11.0, 11.0)

            warn_rect = QRectF(fail_point_px.x() + 14, fail_point_px.y() - 12, 175, 24)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor("#b71c1c")))
            painter.drawRoundedRect(warn_rect, 4.0, 4.0)
            painter.setPen(QPen(QColor("#ffffff")))
            painter.drawText(
                warn_rect,
                Qt.AlignmentFlag.AlignCenter,
                f"FAIL ({max_ratio_seen * 100:.0f}% Stress)",
            )

        # 6. מקרא צבעים עליון
        legend_items = [
            ("#2e7d32", "Safe (<55%)"),
            ("#fbc02d", "Optimal (55-80%)"),
            ("#ef6c00", "High / Set Risk (80-100%)"),
            ("#c62828", "FAILURE (>100%)"),
        ]
        lx = margin_left
        for hex_col, text in legend_items:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(hex_col)))
            painter.drawRoundedRect(QRectF(lx, 10, 12, 12), 2.0, 2.0)
            painter.setPen(QPen(QColor("#37474f")))
            painter.drawText(QRectF(lx + 16, 7, 130, 18), Qt.AlignmentFlag.AlignVCenter, text)
            lx += 145

        painter.end()


class BowTilleringWindow(QWidget):
    """
    Live Tillering Tree & Performance Analyzer connected to `BowGeometryWindow`.
    Features live draw slider from Brace Height up to 32.0 inches, stress diagnostics,
    energy/efficiency calculation, and saving bow designs to `saved_bows.json`.
    """

    def __init__(self, geometry_window=None):
        super().__init__()
        self.setWindowTitle("Bowyer Tillering Tree & Stress Analyzer")
        self.setMinimumSize(1080, 720)
        self.geometry_window = geometry_window
        self.target_window = None
        self._last_full_sim = None
        self._last_live_state = None
        self._last_draw_metrics = None
        self._cached_draw_curve = None
        self._draw_curve_cache_key = None
        self._curve_recalculation_running = False
        self._controls_reenable_timer = QTimer(self)
        self._controls_reenable_timer.setSingleShot(True)
        self._controls_reenable_timer.timeout.connect(
            self._reenable_curve_controls
        )
        self._brace_manually_overridden = False
        self._editing_bow_name = None
        self._editing_bow_id = None

        # --- סליידר משיכה עליון ---
        slider_group = QGroupBox("Interactive Tillering Draw Control (Brace Height → 32.0\")")
        slider_layout = QHBoxLayout()

        self.brace_spin = QDoubleSpinBox()
        self.brace_spin.setRange(8.0, 24.0)
        self.brace_spin.setSingleStep(0.5)
        self.brace_spin.setValue(16.0)
        self.brace_spin.setSuffix(" cm")

        self.draw_slider = QSlider(Qt.Orientation.Horizontal)
        self.draw_slider.setRange(0, 3200)
        self.draw_slider.setSingleStep(50)
        self.draw_slider.setPageStep(50)
        self.draw_slider.setTracking(False)
        self.draw_slider.setValue(2800)

        self.draw_step_back_btn = QPushButton("-0.5\"")
        self.draw_step_back_btn.setFixedWidth(52)
        self.draw_step_forward_btn = QPushButton("+0.5\"")
        self.draw_step_forward_btn.setFixedWidth(52)

        self.draw_readout_label = QLabel("<b>28.00 in (71.12 cm)</b>")
        self.draw_readout_label.setMinimumWidth(160)

        slider_layout.addWidget(QLabel("Brace Height:"))
        slider_layout.addWidget(self.brace_spin)
        slider_layout.addWidget(QLabel("  Draw Length:"))
        slider_layout.addWidget(self.draw_slider, 1)
        slider_layout.addWidget(self.draw_step_back_btn)
        slider_layout.addWidget(self.draw_step_forward_btn)
        slider_layout.addWidget(self.draw_readout_label)
        slider_group.setLayout(slider_layout)

        # --- קנבס הטילרינג המרכזי ---
        self.tillering_canvas = TilleringCanvas()

        # --- לוח נתונים ימני ---
        live_group = QGroupBox("Live Draw Telemetry (At Current Slider)")
        live_form = QFormLayout()
        self.live_weight_label = QLabel("—")
        self.live_string_angle_label = QLabel("—")
        self.live_stress_label = QLabel("—")
        self.live_crit_station_label = QLabel("—")
        self.live_status_label = QLabel("—")
        self.live_status_label.setWordWrap(True)

        live_form.addRow("Draw Weight:", self.live_weight_label)
        live_form.addRow("String Angle at Nock:", self.live_string_angle_label)
        live_form.addRow("Peak Limb Stress:", self.live_stress_label)
        live_form.addRow("Critical Station:", self.live_crit_station_label)
        live_form.addRow("Structural Status:", self.live_status_label)
        live_group.setLayout(live_form)

        heat_treatment_group = QGroupBox("Optional Wood Treatment")
        heat_treatment_layout = QVBoxLayout()
        self.heat_treated_belly_checkbox = QCheckBox("Heat-Treated Belly")
        self.heat_treated_belly_checkbox.setEnabled(False)
        self.heat_treated_belly_checkbox.setToolTip(
            "For compatible woods: +5% effective compression modulus and "
            "+10% compression yield limit."
        )
        heat_treatment_layout.addWidget(self.heat_treated_belly_checkbox)
        heat_treatment_group.setLayout(heat_treatment_layout)

        perf_group = QGroupBox("Selected-Draw Energy & Efficiency (Reference 30 g Arrow)")
        perf_form = QFormLayout()
        self.stored_energy_label = QLabel("—")
        self.virtual_mass_label = QLabel("—")
        self.efficiency_label = QLabel("—")
        self.arrow_energy_label = QLabel("—")
        self.predicted_v0_label = QLabel("—")
        self.tiller_score_label = QLabel("—")

        perf_form.addRow("Stored Elastic Energy:", self.stored_energy_label)
        perf_form.addRow("Virtual Limb Mass:", self.virtual_mass_label)
        perf_form.addRow("Net Bow Efficiency (η):", self.efficiency_label)
        perf_form.addRow("Energy to Arrow:", self.arrow_energy_label)
        perf_form.addRow("Predicted Arrow Speed:", self.predicted_v0_label)
        perf_form.addRow("Tiller Uniformity:", self.tiller_score_label)
        perf_group.setLayout(perf_form)

        self.refresh_btn = QPushButton("Sync Geometry from Builder")
        self.refresh_btn.clicked.connect(self.recalculate_all)

        self.save_bow_btn = QPushButton("Save Bow Design to Library...")
        self.save_bow_btn.setStyleSheet(
            "QPushButton { background-color: #1565c0; color: white; font-weight: bold; "
            "padding: 9px 14px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #0d47a1; }"
        )
        self.save_bow_btn.clicked.connect(self._save_bow_design)

        right_panel = QVBoxLayout()
        right_panel.addWidget(live_group)
        right_panel.addWidget(heat_treatment_group)
        right_panel.addWidget(perf_group)
        right_panel.addWidget(self.refresh_btn)
        right_panel.addWidget(self.save_bow_btn)
        right_panel.addStretch()

        body_layout = QHBoxLayout()
        body_layout.addWidget(self.tillering_canvas, 3)
        body_layout.addLayout(right_panel, 2)

        main_layout = QVBoxLayout()
        main_layout.addWidget(slider_group)
        main_layout.addLayout(body_layout, 1)
        self.setLayout(main_layout)

        self.brace_spin.valueChanged.connect(self._on_brace_changed)
        self.draw_slider.sliderMoved.connect(self._on_slider_moved)
        self.draw_slider.sliderReleased.connect(self._on_slider_released)
        self.draw_step_back_btn.clicked.connect(
            lambda: self._step_draw_length(-50)
        )
        self.draw_step_forward_btn.clicked.connect(
            lambda: self._step_draw_length(50)
        )
        self.heat_treated_belly_checkbox.toggled.connect(self.recalculate_all)

        self.reset_draw_to_brace()
        self._update_cached_draw_state(self.draw_slider.minimum())
        self.tillering_canvas.update()

    def _get_active_bow_model(self) -> dict | None:
        if self.geometry_window is not None and self.geometry_window.current_bow_model is not None:
            return self.geometry_window.current_bow_model
        return None

    def set_target_window(self, target_window):
        self.target_window = target_window

    def _on_brace_changed(self, brace_cm: float):
        self._brace_manually_overridden = True
        self._update_draw_slider_minimum(brace_cm)
        self.reset_draw_to_brace()

    def reset_draw_to_brace(self, recalculate=True):
        self._update_draw_slider_minimum(self.brace_spin.value())
        brace_position = self.draw_slider.minimum()
        if self.draw_slider.value() != brace_position:
            self.draw_slider.setValue(brace_position)
            self.draw_slider.setSliderPosition(brace_position)
        self._update_draw_readout(brace_position)
        if recalculate:
            self.recalculate_all()
        else:
            self._ensure_draw_curve()

    def prepare_saved_bow_for_edit(self, record):
        self._editing_bow_name = str(record["name"])
        self._editing_bow_id = record.get("id")
        self._brace_manually_overridden = True
        self._reset_heat_treatment()
        self.brace_spin.blockSignals(True)
        self.brace_spin.setValue(
            float(record.get("brace_height_cm", self.brace_spin.value()))
        )
        self.brace_spin.blockSignals(False)
        self.save_bow_btn.setText("Update Saved Bow...")
        self.reset_draw_to_brace()

    def start_new_bow_design(self):
        self._editing_bow_name = None
        self._editing_bow_id = None
        self._brace_manually_overridden = False
        self.save_bow_btn.setText("Save Bow Design to Library...")
        self._reset_heat_treatment()
        bow_model = self._get_active_bow_model()
        if bow_model is not None:
            brace_cm = round(0.095 * bow_model["ntn_length_cm"] + 1e-9, 1)
            self.brace_spin.blockSignals(True)
            self.brace_spin.setValue(brace_cm)
            self.brace_spin.blockSignals(False)
        self.reset_draw_to_brace()

    def showEvent(self, event):
        self.reset_draw_to_brace(recalculate=False)
        super().showEvent(event)
        self._update_cached_draw_state(self.draw_slider.minimum())
        self.tillering_canvas.update()

    def _update_draw_slider_minimum(self, brace_cm: float):
        min_inch_hundredths = round((brace_cm / 2.54) * 100)
        signals_were_blocked = self.draw_slider.blockSignals(True)
        self.draw_slider.setRange(min_inch_hundredths, 3200)
        self.draw_slider.setValue(min_inch_hundredths)
        self.draw_slider.setSliderPosition(min_inch_hundredths)
        self.draw_slider.blockSignals(signals_were_blocked)
        self._update_draw_readout(min_inch_hundredths)

    def _snap_draw_value(self, value_hundredths: int) -> int:
        minimum = self.draw_slider.minimum()
        value_hundredths = int(value_hundredths)
        if value_hundredths >= self.draw_slider.maximum():
            return self.draw_slider.maximum()
        steps = (max(0, value_hundredths - minimum) + 25) // 50
        snapped_value = minimum + steps * 50
        return max(
            minimum,
            min(self.draw_slider.maximum(), snapped_value),
        )

    def _on_slider_moved(self, value_hundredths: int):
        if self._curve_recalculation_running:
            return
        snapped_value = self._snap_draw_value(value_hundredths)
        signals_were_blocked = self.draw_slider.blockSignals(True)
        self.draw_slider.setSliderPosition(snapped_value)
        self.draw_slider.blockSignals(signals_were_blocked)
        self._update_draw_readout(snapped_value)
        self._update_cached_draw_state(snapped_value)

    def _on_slider_released(self):
        if self._curve_recalculation_running:
            return
        draw_value = self._snap_draw_value(self.draw_slider.sliderPosition())
        self.draw_slider.setValue(draw_value)
        self.draw_slider.setSliderPosition(draw_value)
        self._update_draw_readout(draw_value)
        self._update_cached_draw_state(draw_value)

    def _step_draw_length(self, step_hundredths: int):
        if self._curve_recalculation_running:
            return
        draw_value = self._snap_draw_value(
            self.draw_slider.value() + step_hundredths
        )
        if draw_value == self.draw_slider.value():
            return
        self.draw_slider.setValue(draw_value)
        self.draw_slider.setSliderPosition(draw_value)
        self._update_draw_readout(draw_value)
        self._update_cached_draw_state(draw_value)

    def _update_draw_readout(self, val_hundredths: int):
        draw_in = val_hundredths / 100.0
        draw_cm = draw_in * 2.54
        self.draw_readout_label.setText(
            f"<b>{draw_in:.2f} in ({draw_cm:.2f} cm)</b>"
        )

    def _draw_curve_key(self, bow_model):
        return (
            id(bow_model),
            float(self.brace_spin.value()),
            self.heat_treated_belly_checkbox.isChecked(),
        )

    def _ensure_draw_curve(self):
        bow_model = self._get_active_bow_model()
        if bow_model is None:
            self.recalculate_all()
        elif self._draw_curve_cache_key != self._draw_curve_key(bow_model):
            self.recalculate_all()
        else:
            self._update_cached_draw_state()

    def _set_curve_controls_enabled(self, enabled: bool, material_key=None):
        self.brace_spin.setEnabled(enabled)
        self.draw_slider.setEnabled(enabled)
        self.draw_step_back_btn.setEnabled(enabled)
        self.draw_step_forward_btn.setEnabled(enabled)
        self.refresh_btn.setEnabled(enabled)
        self.heat_treated_belly_checkbox.setEnabled(
            enabled and material_key in HEAT_TREATABLE_BOW_WOODS
        )

    def _reenable_curve_controls(self):
        if self._curve_recalculation_running:
            return
        bow_model = self._get_active_bow_model()
        material_key = bow_model.get("material_key") if bow_model else None
        self._set_curve_controls_enabled(True, material_key)

    @staticmethod
    def _interpolate_value(left, right, fraction):
        if isinstance(left, bool) or isinstance(right, bool):
            return left if fraction < 0.5 else right
        if isinstance(left, numbers.Real) and isinstance(right, numbers.Real):
            return left + (right - left) * fraction
        if isinstance(left, dict) and isinstance(right, dict):
            return {
                key: BowTilleringWindow._interpolate_value(
                    left[key], right[key], fraction
                )
                for key in left.keys() & right.keys()
            }
        if isinstance(left, list) and isinstance(right, list):
            if len(left) == len(right):
                return [
                    BowTilleringWindow._interpolate_value(a, b, fraction)
                    for a, b in zip(left, right)
                ]
        return left if fraction < 0.5 else right

    def _state_at_draw_value(self, draw_value_hundredths: int):
        curve = self._cached_draw_curve
        if not curve:
            return None

        if draw_value_hundredths <= self.draw_slider.minimum():
            return curve[0]

        target_y_m = (draw_value_hundredths / 100.0) / M_TO_IN
        if target_y_m <= curve[0]["draw_y_m"] + 0.0015:
            return curve[0]

        for index in range(1, len(curve)):
            upper = curve[index]
            if target_y_m <= upper["draw_y_m"]:
                lower = curve[index - 1]
                span = upper["draw_y_m"] - lower["draw_y_m"]
                fraction = (
                    0.0
                    if span <= 1e-12
                    else (target_y_m - lower["draw_y_m"]) / span
                )
                state = self._interpolate_value(lower, upper, fraction)
                state["draw_y_m"] = target_y_m
                state["draw_inches"] = target_y_m * M_TO_IN
                return state
        return curve[-1]

    def _performance_metrics_for_state(self, bow_model, state):
        brace_state = self._cached_draw_curve[0]
        stations = bow_model["stations"]
        half_length_m = bow_model["half_length_m"]
        delta_nock_y_m = max(1e-4, state["draw_y_m"] - brace_state["draw_y_m"])

        def interpolate_node(values, position_m):
            node_position = position_m / half_length_m * (len(values) - 1)
            lower = min(int(node_position), len(values) - 2)
            fraction = node_position - lower
            return values[lower] + (values[lower + 1] - values[lower]) * fraction

        virtual_limb_mass_kg = 0.0
        sample_count = 120
        sample_ds_m = half_length_m / sample_count
        for sample_index in range(sample_count):
            position_m = (sample_index + 0.5) * sample_ds_m
            dx = interpolate_node(state["xs_m"], position_m) - interpolate_node(
                brace_state["xs_m"], position_m
            )
            dy = interpolate_node(state["ys_m"], position_m) - interpolate_node(
                brace_state["ys_m"], position_m
            )
            station_index = min(
                int(position_m / half_length_m * len(stations)), len(stations) - 1
            )
            station = stations[station_index]
            mass_per_length = station["mass_kg"] / station["ds_m"]
            displacement_ratio = math.hypot(dx, dy) / delta_nock_y_m
            virtual_limb_mass_kg += (
                2.0 * mass_per_length * sample_ds_m * displacement_ratio**2
            )

        virtual_total_mass_kg = virtual_limb_mass_kg + 0.0025
        arrow_mass_kg = 0.03
        material = get_bow_material(bow_model["material_key"])
        bow_efficiency = material["elastic_recovery_eff"] * (
            arrow_mass_kg / (arrow_mass_kg + virtual_total_mass_kg)
        )

        stored_energy_j = state["stored_energy_j"]
        previous = brace_state
        trapezoidal_energy_j = 0.0
        for next_state in self._cached_draw_curve[1:]:
            if next_state["draw_y_m"] >= state["draw_y_m"]:
                dy = state["draw_y_m"] - previous["draw_y_m"]
                if dy > 0.0:
                    trapezoidal_energy_j += 0.5 * (
                        previous["draw_force_n"] + state["draw_force_n"]
                    ) * dy
                break
            dy = next_state["draw_y_m"] - previous["draw_y_m"]
            trapezoidal_energy_j += 0.5 * (
                previous["draw_force_n"] + next_state["draw_force_n"]
            ) * max(0.0, dy)
            previous = next_state
        stored_energy_j = max(stored_energy_j, trapezoidal_energy_j)
        energy_to_arrow_j = stored_energy_j * bow_efficiency
        predicted_v0_mps = math.sqrt(2.0 * energy_to_arrow_j / arrow_mass_kg)

        working_curvatures = [
            abs(curvature)
            for station, curvature in zip(stations, state["delta_curvatures"])
            if not station["is_rigid"]
        ]
        mean_curvature = sum(working_curvatures) / max(len(working_curvatures), 1)
        std_curvature = math.sqrt(
            sum((value - mean_curvature) ** 2 for value in working_curvatures)
            / max(len(working_curvatures), 1)
        )
        tiller_uniformity_pct = max(
            0.0,
            min(
                100.0,
                100.0
                * (1.0 - (std_curvature / max(mean_curvature, 1e-6)) * 0.6),
            ),
        )

        return {
            "stored_energy_j": stored_energy_j,
            "virtual_limb_mass_g": virtual_total_mass_kg * 1000.0,
            "bow_efficiency_pct": bow_efficiency * 100.0,
            "energy_to_arrow_j": energy_to_arrow_j,
            "predicted_v0_mps": predicted_v0_mps,
            "predicted_v0_fps": predicted_v0_mps * 3.28084,
            "tiller_uniformity_pct": tiller_uniformity_pct,
        }

    def _update_cached_draw_state(self, draw_value_hundredths=None):
        if self._curve_recalculation_running or not self._cached_draw_curve:
            return

        bow_model = self._get_active_bow_model()
        if bow_model is None:
            return
        if draw_value_hundredths is None:
            draw_value_hundredths = self.draw_slider.value()
        draw_value_hundredths = self._snap_draw_value(draw_value_hundredths)
        live_state = self._state_at_draw_value(draw_value_hundredths)
        if live_state is None:
            return

        self._last_live_state = live_state
        self._last_draw_metrics = self._performance_metrics_for_state(
            bow_model, live_state
        )
        brace_cm = self.brace_spin.value()
        draw_in = live_state["draw_inches"]
        self.tillering_canvas.set_state(bow_model, live_state, brace_cm / 100.0)

        self.live_weight_label.setText(
            f"<b>{live_state['draw_force_lbs']:.1f} lbs</b>  "
            f"({live_state['draw_force_n']:.1f} N)"
        )
        self.live_string_angle_label.setText(
            f"{live_state['string_angle_deg']:.1f}°"
        )
        stress_pct = live_state["max_stress_ratio"] * 100.0
        self.live_stress_label.setText(
            f"<b>{stress_pct:.1f}%</b>  "
            f"(Belly: {live_state['max_compression_ratio']*100:.0f}% | "
            f"Back: {live_state['max_tension_ratio']*100:.0f}%)"
        )
        self.live_crit_station_label.setText(
            f"s = {live_state['critical_station_cm']:.1f} cm"
        )

        if stress_pct >= 100.0:
            self.live_status_label.setText(
                f"<span style='color:#c62828; font-weight:bold;'>"
                f"FAILED at {draw_in:.1f}\": {live_state['critical_mode']}! "
                f"Widen/lengthen limb or reduce thickness.</span>"
            )
        elif stress_pct >= 80.0:
            self.live_status_label.setText(
                f"<span style='color:#ef6c00; font-weight:bold;'>"
                f"WARNING ({stress_pct:.0f}%): "
                f"Approaching {live_state['critical_mode']}</span>"
            )
        else:
            self.live_status_label.setText(
                f"<span style='color:#2e7d32; font-weight:bold;'>"
                f"SAFE ({stress_pct:.0f}% elastic)</span>"
            )

        metrics = self._last_draw_metrics
        self.stored_energy_label.setText(f"{metrics['stored_energy_j']:.2f} J")
        self.virtual_mass_label.setText(
            f"{metrics['virtual_limb_mass_g']:.1f} g"
        )
        self.efficiency_label.setText(
            f"<b>{metrics['bow_efficiency_pct']:.1f}%</b>"
        )
        self.arrow_energy_label.setText(
            f"<b>{metrics['energy_to_arrow_j']:.2f} J</b>"
        )
        self.predicted_v0_label.setText(
            f"{metrics['predicted_v0_mps']:.1f} m/s "
            f"({metrics['predicted_v0_fps']:.0f} fps)"
        )
        self.tiller_score_label.setText(
            f"{metrics['tiller_uniformity_pct']:.0f}%"
        )

    def recalculate_all(self):
        if self._curve_recalculation_running:
            return

        bow_model = self._get_active_bow_model()
        if bow_model is None:
            self._update_heat_treatment_availability(None)
            self._last_full_sim = None
            self._cached_draw_curve = None
            self._draw_curve_cache_key = None
            self._last_live_state = None
            self._last_draw_metrics = None
            return
        self._update_heat_treatment_availability(
            bow_model.get("material_key")
        )

        if not self._brace_manually_overridden:
            proportional_brace_cm = round(
                0.095 * bow_model["ntn_length_cm"] + 1e-9,
                1,
            )
            if self.brace_spin.value() != proportional_brace_cm:
                self.brace_spin.blockSignals(True)
                self.brace_spin.setValue(proportional_brace_cm)
                self.brace_spin.blockSignals(False)

        brace_cm = self.brace_spin.value()
        self._update_draw_slider_minimum(brace_cm)
        self._curve_recalculation_running = True
        self._set_curve_controls_enabled(False, bow_model.get("material_key"))
        self._last_full_sim = None
        self._cached_draw_curve = None
        self._draw_curve_cache_key = None
        self._last_live_state = None
        self._last_draw_metrics = None
        try:
            sim = simulate_full_draw_curve_fiber(
                bow_model=bow_model,
                brace_height_cm=brace_cm,
                max_draw_inches=32.0,
                arrow_mass_g=30.0,
                num_draw_steps=24,
                heat_treated_belly=self.heat_treated_belly_checkbox.isChecked(),
            )
            self._last_full_sim = sim
            self._cached_draw_curve = sim["draw_curve"]
            self._draw_curve_cache_key = self._draw_curve_key(bow_model)
        finally:
            self._curve_recalculation_running = False
            self._controls_reenable_timer.start(250)

        self._update_cached_draw_state(self.draw_slider.minimum())
        self.tillering_canvas.update()

    def _update_heat_treatment_availability(self, material_key):
        enabled = material_key in HEAT_TREATABLE_BOW_WOODS
        if not enabled and self.heat_treated_belly_checkbox.isChecked():
            signals_were_blocked = self.heat_treated_belly_checkbox.blockSignals(
                True
            )
            self.heat_treated_belly_checkbox.setChecked(False)
            self.heat_treated_belly_checkbox.blockSignals(signals_were_blocked)
        self.heat_treated_belly_checkbox.setEnabled(enabled)

    def _reset_heat_treatment(self):
        signals_were_blocked = self.heat_treated_belly_checkbox.blockSignals(
            True
        )
        self.heat_treated_belly_checkbox.setChecked(False)
        self.heat_treated_belly_checkbox.blockSignals(signals_were_blocked)

    def _save_bow_design(self):
        bow_model = self._get_active_bow_model()
        if bow_model is None or self._last_full_sim is None or self._last_draw_metrics is None:
            return

        default_name = self._editing_bow_name or (
            f"{bow_model['material_key']} {bow_model['style_key']} "
            f"({self._last_live_state['draw_force_lbs']:.0f} lbs)"
        )
        overwrite = False
        if self._editing_bow_id is not None or self._editing_bow_name is not None:
            save_choice = QMessageBox(self)
            save_choice.setWindowTitle("Save Bow Design")
            save_choice.setText("Save changes to the edited bow or create a copy?")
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

        name, ok = QInputDialog.getText(
            self,
            "Save Bow Design",
            "Enter a name for this bow design:",
            text=(
                self._editing_bow_name
                if overwrite and self._editing_bow_name
                else (
                    f"{default_name} Copy"
                    if not overwrite
                    and self._editing_bow_name is not None
                    else default_name
                )
            ),
        )
        if not ok or not name.strip():
            return

        bow_record = {
            "id": (
                self._editing_bow_id
                if overwrite and self._editing_bow_id
                else uuid.uuid4().hex
            ),
            "name": name.strip(),
            "style_key": bow_model["style_key"],
            "material_key": bow_model["material_key"],
            "backing_key": bow_model["backing_key"],
            "belly_key": bow_model.get("belly_key", "None (Wood Belly)"),
            "off_center_mm": bow_model["off_center_mm"],
            "ntn_length_cm": bow_model["ntn_length_cm"],
            "riser_length_cm": bow_model["riser_length_cm"],
            "recurve_len_cm": bow_model["recurve_len_cm"],
            "recurve_angle_deg": bow_model["recurve_angle_deg"],
            "brace_height_cm": self.brace_spin.value(),
            "draw_length_inches": self.draw_slider.value() / 100.0,
            "draw_weight_lbs": round(self._last_live_state["draw_force_lbs"], 2),
            "stored_energy_j": round(self._last_draw_metrics["stored_energy_j"], 2),
            "bow_efficiency_pct": round(self._last_draw_metrics["bow_efficiency_pct"], 2),
            "virtual_limb_mass_g": round(self._last_draw_metrics["virtual_limb_mass_g"], 2),
            "energy_to_arrow_j": round(self._last_draw_metrics["energy_to_arrow_j"], 2),
            "max_stress_ratio_pct": round(self._last_live_state["max_stress_ratio"] * 100.0, 1),
            "user_stations": bow_model["user_stations"],
        }

        existing = []
        if SAVED_BOWS_FILE.exists():
            try:
                existing = json.loads(SAVED_BOWS_FILE.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                QMessageBox.critical(
                    self,
                    "Could Not Save Bow",
                    f"Could not read the bow library:\n{exc}",
                )
                return
        if not isinstance(existing, list):
            QMessageBox.critical(
                self,
                "Could Not Save Bow",
                "The bow library must contain a JSON list.",
            )
            return
        if any(not isinstance(record, dict) for record in existing):
            QMessageBox.critical(
                self,
                "Could Not Save Bow",
                "The bow library contains an invalid record.",
            )
            return

        if not overwrite:
            existing_ids = {
                str(record["id"])
                for record in existing
                if record.get("id")
            }
            while bow_record["id"] in existing_ids:
                bow_record["id"] = uuid.uuid4().hex

        if overwrite:
            edit_index = next(
                (
                    index
                    for index, bow in enumerate(existing)
                    if self._editing_bow_id
                    and bow.get("id") == self._editing_bow_id
                ),
                None,
            )
            if (
                edit_index is None
                and self._editing_bow_id is None
                and self._editing_bow_name is not None
            ):
                edit_index = next(
                    (
                        index
                        for index, bow in enumerate(existing)
                        if bow.get("name") == self._editing_bow_name
                    ),
                    None,
                )
            if edit_index is None:
                QMessageBox.warning(
                    self,
                    "Bow Not Found",
                    "The bow being edited is no longer in the library. "
                    "Choose Save as New Copy to keep this design.",
                )
                return
            if not bow_record.get("id"):
                bow_record["id"] = existing[edit_index].get("id") or uuid.uuid4().hex
            existing[edit_index] = bow_record
        else:
            existing.append(bow_record)
        try:
            SAVED_BOWS_FILE.write_text(
                json.dumps(existing, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Could Not Save Bow",
                f"Could not write the bow library:\n{exc}",
            )
            return

        if overwrite:
            self._editing_bow_name = bow_record["name"]
            self._editing_bow_id = bow_record["id"]
            self.save_bow_btn.setText("Save Bow Design to Library...")
        else:
            self._editing_bow_name = None
            self._editing_bow_id = None
            self.save_bow_btn.setText("Save Bow Design to Library...")
        if self.target_window is not None:
            self.target_window.reload_gear_libraries()
        QMessageBox.information(
            self,
            "Bow Saved",
            f"Saved '{bow_record['name']}' to {SAVED_BOWS_FILE}!\n"
            f"Draw Weight: {bow_record['draw_weight_lbs']:.1f} lbs | "
            f"Arrow Energy: {bow_record['energy_to_arrow_j']:.1f} J",
        )