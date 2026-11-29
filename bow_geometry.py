"""
bow_geometry.py
Exact analytical cross-section mechanics (Steiner's theorem), 10-cm station grid
from riser/center to nock, smooth PCHIP interpolation (120 stations),
unstrung side-view back geometry (straight back vs. tangent circular recurve),
and PySide6 Bow Geometry Builder window.
"""

import json
import math
from pathlib import Path
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)
from bow_material import BOW_BACKINGS, BOW_BELLY_LAMINATES, BOW_MATERIALS

SAVED_BOWS_FILE = Path("saved_bows.json")

BOW_STYLES = {
    "Flatbow": {
        "has_riser": True,
        "has_recurve": False,
        "default_ntn_cm": 170.0,
        "default_riser_cm": 20.0,
        "default_recurve_len_cm": 0.0,
        "default_recurve_angle_deg": 0.0,
        "section_type": "Filleted Rectangle (Flatbow/Recurve)",
        "start_width_mm": 45.0,
        "start_thickness_mm": 15.0,
        "tip_width_mm": 13.0,
        "tip_thickness_mm": 10.5,
    },
    "Recurve": {
        "has_riser": True,
        "has_recurve": True,
        "default_ntn_cm": 150.0,
        "default_riser_cm": 24.0,
        "default_recurve_len_cm": 16.0,
        "default_recurve_angle_deg": 45.0,
        "section_type": "Filleted Rectangle (Flatbow/Recurve)",
        "start_width_mm": 40.0,
        "start_thickness_mm": 13.5,
        "tip_width_mm": 14.0,
        "tip_thickness_mm": 11.0,
    },
    "Short Plains (Comanche)": {
        "has_riser": False,
        "has_recurve": False,
        "default_ntn_cm": 130.0,
        "default_riser_cm": 0.0,
        "default_recurve_len_cm": 0.0,
        "default_recurve_angle_deg": 0.0,
        "section_type": "Stadium (Plains Elliptical-Flat)",
        "start_width_mm": 44.0,
        "start_thickness_mm": 15.5,
        "tip_width_mm": 15.0,
        "tip_thickness_mm": 10.5,
    },
    "Longbow": {
        "has_riser": False,
        "has_recurve": False,
        "default_ntn_cm": 180.0,
        "default_riser_cm": 0.0,
        "default_recurve_len_cm": 0.0,
        "default_recurve_angle_deg": 0.0,
        "section_type": "D-Section (Longbow)",
        "start_width_mm": 32.0,
        "start_thickness_mm": 26.0,
        "tip_width_mm": 13.0,
        "tip_thickness_mm": 12.0,
    },
}


def compute_exact_cross_section(
    width_m: float,
    thickness_m: float,
    section_type: str,
    fillet_radius_m: float = 0.001,
) -> dict:
    """
    Compute exact area A [m^2], neutral axis distance from back c_back [m],
    distance to belly c_belly [m], and area moment of inertia Ix [m^4]
    using Steiner's parallel-axis theorem.
    """
    if width_m <= 0.0 or thickness_m <= 0.0:
        raise ValueError("Width and thickness must be positive.")

    if section_type == "Stadium (Plains Elliptical-Flat)":
        if width_m > thickness_m:
            r = thickness_m / 2.0
            w_rect = width_m - thickness_m
            area = w_rect * thickness_m + math.pi * (r**2)
            ix = (w_rect * (thickness_m**3)) / 12.0 + (math.pi * (r**4)) / 4.0
        else:
            area = (math.pi / 4.0) * width_m * thickness_m
            ix = (math.pi / 64.0) * width_m * (thickness_m**3)

        return {
            "area_m2": area,
            "inertia_m4": ix,
            "c_back_m": thickness_m / 2.0,
            "c_belly_m": thickness_m / 2.0,
        }

    if section_type == "Filleted Rectangle (Flatbow/Recurve)":
        r = min(fillet_radius_m, width_m * 0.45, thickness_m * 0.45)
        area_rect = width_m * thickness_m
        ix_rect = (width_m * (thickness_m**3)) / 12.0

        if r > 0.0:
            a_sp = (1.0 - math.pi / 4.0) * (r**2)
            d_edge = r * (1.0 - 1.0 / (3.0 * (4.0 - math.pi)))
            ix_sp_corner = (1.0 / 3.0 - math.pi / 16.0) * (r**4)
            ix_sp_centroid = ix_sp_corner - a_sp * (d_edge**2)

            y_dist = (thickness_m / 2.0) - d_edge
            area = area_rect - 4.0 * a_sp
            ix = ix_rect - 4.0 * (ix_sp_centroid + a_sp * (y_dist**2))
        else:
            area = area_rect
            ix = ix_rect

        return {
            "area_m2": area,
            "inertia_m4": ix,
            "c_back_m": thickness_m / 2.0,
            "c_belly_m": thickness_m / 2.0,
        }

    if section_type == "D-Section (Longbow)":
        r_belly = width_m / 2.0
        if thickness_m > r_belly:
            h_rect = thickness_m - r_belly
            r_back = min(fillet_radius_m * 1.5, width_m * 0.25, h_rect * 0.45)

            a_rect = width_m * h_rect
            y_rect = h_rect / 2.0
            ix_rect_self = (width_m * (h_rect**3)) / 12.0

            if r_back > 0.0:
                a_sp = (1.0 - math.pi / 4.0) * (r_back**2)
                d_edge = r_back * (1.0 - 1.0 / (3.0 * (4.0 - math.pi)))
                ix_sp_c = ((1.0 / 3.0 - math.pi / 16.0) * (r_back**4)) - a_sp * (d_edge**2)
            else:
                a_sp, d_edge, ix_sp_c = 0.0, 0.0, 0.0

            a_semi = 0.5 * math.pi * (r_belly**2)
            y_semi = h_rect + (4.0 * r_belly) / (3.0 * math.pi)
            ix_semi_self = ((math.pi / 8.0) - (8.0 / (9.0 * math.pi))) * (r_belly**4)

            total_area = a_rect - 2.0 * a_sp + a_semi
            first_moment = a_rect * y_rect - 2.0 * a_sp * d_edge + a_semi * y_semi
            y_bar = first_moment / total_area

            ix = (
                (ix_rect_self + a_rect * ((y_rect - y_bar) ** 2))
                - 2.0 * (ix_sp_c + a_sp * ((d_edge - y_bar) ** 2))
                + (ix_semi_self + a_semi * ((y_semi - y_bar) ** 2))
            )
            return {
                "area_m2": total_area,
                "inertia_m4": ix,
                "c_back_m": y_bar,
                "c_belly_m": thickness_m - y_bar,
            }
        else:
            r_circ = ((width_m**2) / (8.0 * thickness_m)) + (thickness_m / 2.0)
            theta = 2.0 * math.asin(min(1.0, width_m / (2.0 * r_circ)))
            area = 0.5 * (r_circ**2) * (theta - math.sin(theta))
            c_back = 0.42 * thickness_m
            return {
                "area_m2": area,
                "inertia_m4": 0.055 * width_m * (thickness_m**3),
                "c_back_m": c_back,
                "c_belly_m": thickness_m - c_back,
            }

    raise ValueError(f"Unknown cross-section type: '{section_type}'")


def compute_unstrung_side_profile(
    s_m: float,
    half_len_m: float,
    recurve_len_m: float = 0.0,
    recurve_exit_angle_rad: float = 0.0,
) -> dict:
    """
    Evaluate unstrung side-view geometry of the bow back at arc-length s_m from grip center:
    - Coordinate convention:
      x0_m: vertical distance along bow height from center grip (0 at center, ~half_len at tip)
      y0_m: forward reflex offset of the back (+y points toward target / forward)
      theta0_rad: tangent angle of the back relative to the straight vertical limb axis
      kappa0_inv_m: initial resting curvature d(theta0)/ds [1/m]
    - Law:
      For straight-backed bows (Flatbow, Longbow, Short Plains): x0 = s, y0 = 0, theta0 = 0.
      For Recurve: straight back until s_curve = half_len_m - recurve_len_m, then a smooth
      tangent circular arc of radius R = recurve_len_m / recurve_exit_angle_rad exiting at
      recurve_exit_angle_rad (e.g. 45 deg) at the tip.
    """
    if recurve_len_m <= 1e-6 or abs(recurve_exit_angle_rad) <= 1e-6:
        return {
            "x0_m": s_m,
            "y0_m": 0.0,
            "theta0_rad": 0.0,
            "kappa0_inv_m": 0.0,
            "is_recurve_arc": False,
        }

    s_curve = max(0.0, half_len_m - recurve_len_m)
    effective_arc_len = half_len_m - s_curve
    if s_m <= s_curve or effective_arc_len <= 1e-6:
        return {
            "x0_m": s_m,
            "y0_m": 0.0,
            "theta0_rad": 0.0,
            "kappa0_inv_m": 0.0,
            "is_recurve_arc": False,
        }

    ds_arc = s_m - s_curve
    kappa0 = recurve_exit_angle_rad / effective_arc_len
    r_arc = 1.0 / kappa0
    theta0 = kappa0 * ds_arc

    x0 = s_curve + r_arc * math.sin(theta0)
    y0 = r_arc * (1.0 - math.cos(theta0))

    return {
        "x0_m": x0,
        "y0_m": y0,
        "theta0_rad": theta0,
        "kappa0_inv_m": kappa0,
        "is_recurve_arc": True,
    }


def generate_station_positions_cm(
    ntn_length_cm: float,
    riser_length_cm: float,
    step_cm: float = 10.0,
) -> list[float]:
    """Generate 10-cm station positions along half-bow from riser/center to nock."""
    half_len_cm = ntn_length_cm / 2.0
    start_cm = max(0.0, riser_length_cm / 2.0)
    if start_cm >= half_len_cm - 1.0:
        raise ValueError("Riser length must be shorter than total bow length.")

    positions = []
    cur = start_cm
    while cur < half_len_cm - 1e-6:
        positions.append(round(cur, 2))
        cur += step_cm

    if not positions or abs(positions[-1] - half_len_cm) > 1e-3:
        positions.append(round(half_len_cm, 2))

    return positions


def _pchip_interpolate(xs: list[float], ys: list[float], x_eval: float) -> float:
    """Monotone Piecewise Cubic Hermite Interpolation (PCHIP)."""
    n = len(xs)
    if n == 1 or x_eval <= xs[0]:
        return ys[0]
    if x_eval >= xs[-1]:
        return ys[-1]

    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    delta = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]

    m = [0.0] * n
    m[0] = delta[0]
    m[-1] = delta[-1]
    for i in range(1, n - 1):
        if delta[i - 1] * delta[i] <= 0.0:
            m[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / delta[i - 1] + w2 / delta[i])

    idx = 0
    for i in range(n - 1):
        if xs[i] <= x_eval <= xs[i + 1]:
            idx = i
            break

    t = (x_eval - xs[idx]) / h[idx]
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2

    return h00 * ys[idx] + h10 * h[idx] * m[idx] + h01 * ys[idx + 1] + h11 * h[idx] * m[idx + 1]


def build_bow_from_10cm_stations(
    style_key: str,
    material_key: str,
    backing_key: str,
    ntn_length_cm: float,
    riser_length_cm: float,
    user_stations: list[dict],
    recurve_len_cm: float = 0.0,
    recurve_angle_deg: float = 0.0,
    num_interp_stations: int = 120,
    belly_key: str = "None (Wood Belly)",
    off_center_mm: float = 0.0,
) -> dict:
    """
    Build a high-resolution (120-station) half-bow geometry model combining:
    - Exact cross-section A(s), Ix(s), c_back(s), c_belly(s)
    - Unstrung side-view back curve (x0(s), y0(s), theta0(s), kappa0(s))
    """
    style = BOW_STYLES[style_key]
    section_type = style["section_type"]
    has_riser = style["has_riser"]
    has_recurve = style["has_recurve"]

    mat = BOW_MATERIALS[material_key]
    backing = BOW_BACKINGS[backing_key]
    belly_laminate = BOW_BELLY_LAMINATES[belly_key]

    ntn_m = ntn_length_cm / 100.0
    half_len_m = ntn_m / 2.0
    half_riser_m = (riser_length_cm / 2.0) / 100.0 if has_riser else 0.0
    eff_recurve_len_m = (recurve_len_cm / 100.0) if has_recurve else 0.0
    eff_recurve_rad = math.radians(recurve_angle_deg) if has_recurve else 0.0

    pts = sorted(user_stations, key=lambda p: p["s_cm"])
    effective_off_center_mm = (
        float(off_center_mm)
        if has_riser
        else float(pts[0]["width_mm"]) / 2.0
    )
    s_pts_m = [p["s_cm"] / 100.0 for p in pts]
    w_pts_m = [p["width_mm"] / 1000.0 for p in pts]
    t_pts_m = [p["thickness_mm"] / 1000.0 for p in pts]

    ds = half_len_m / num_interp_stations
    rho = mat["density_kg_m3"]
    e_eff = mat["youngs_modulus_pa"] * backing["stiffness_multiplier"]
    added_backing_mass = backing["added_mass_kg_m2"]

    stations = []
    half_mass_kg = 0.0
    half_rot_inertia = 0.0

    for i in range(num_interp_stations):
        s_mid = (i + 0.5) * ds
        is_rigid = has_riser and (s_mid < half_riser_m)

        if is_rigid:
            w_m = w_pts_m[0]
            t_m = max(t_pts_m[0] * 1.8, 0.032)
        else:
            w_m = max(0.004, _pchip_interpolate(s_pts_m, w_pts_m, s_mid))
            t_m = max(0.003, _pchip_interpolate(s_pts_m, t_pts_m, s_mid))

        sec = compute_exact_cross_section(w_m, t_m, section_type)
        side = compute_unstrung_side_profile(
            s_m=s_mid,
            half_len_m=half_len_m,
            recurve_len_m=eff_recurve_len_m,
            recurve_exit_angle_rad=eff_recurve_rad,
        )

        has_horn = False
        if belly_key != "None (Wood Belly)" and not is_rigid:
            if has_recurve and eff_recurve_len_m > 0.0:
                has_horn = s_mid <= half_len_m - eff_recurve_len_m
            else:
                horn_limit_m = half_riser_m + 0.85 * (half_len_m - half_riser_m)
                has_horn = s_mid <= horn_limit_m

        # קשיחות כפיפה: בריקרב החלק המעוקל (Siyah/Recurve tip) קשיח יותר כביכול או חצי-קשיח
        stiffness_boost = 40.0 if is_rigid else (3.5 if side["is_recurve_arc"] else 1.0)
        belly_stiffness = (
            belly_laminate["stiffness_multiplier"] if has_horn else 1.0
        )
        ei_nm2 = e_eff * belly_stiffness * sec["inertia_m4"] * stiffness_boost

        added_belly_mass = (
            belly_laminate["added_mass_kg_m2"] * w_m if has_horn else 0.0
        )
        seg_mass_kg = (
            rho * sec["area_m2"]
            + added_backing_mass * w_m
            + added_belly_mass
        ) * ds
        half_mass_kg += seg_mass_kg
        half_rot_inertia += seg_mass_kg * (s_mid**2)

        stations.append(
            {
                "index": i,
                "s_m": s_mid,
                "s_cm": s_mid * 100.0,
                "ds_m": ds,
                "is_rigid": is_rigid,
                "has_horn": has_horn,
                "is_recurve_arc": side["is_recurve_arc"],
                "x0_m": side["x0_m"],
                "y0_m": side["y0_m"],
                "theta0_rad": side["theta0_rad"],
                "kappa0_inv_m": side["kappa0_inv_m"],
                "width_m": w_m,
                "thickness_m": t_m,
                "area_m2": sec["area_m2"],
                "inertia_m4": sec["inertia_m4"],
                "c_back_m": sec["c_back_m"],
                "c_belly_m": sec["c_belly_m"],
                "ei_nm2": ei_nm2,
                "mass_kg": seg_mass_kg,
            }
        )

    tip_side = compute_unstrung_side_profile(
        s_m=half_len_m,
        half_len_m=half_len_m,
        recurve_len_m=eff_recurve_len_m,
        recurve_exit_angle_rad=eff_recurve_rad,
    )

    return {
        "style_key": style_key,
        "section_type": section_type,
        "material_key": material_key,
        "backing_key": backing_key,
        "belly_key": belly_key,
        "off_center_mm": effective_off_center_mm,
        "ntn_length_cm": ntn_length_cm,
        "half_length_m": half_len_m,
        "riser_length_cm": riser_length_cm if has_riser else 0.0,
        "recurve_len_cm": recurve_len_cm if has_recurve else 0.0,
        "recurve_angle_deg": recurve_angle_deg if has_recurve else 0.0,
        "unstrung_tip_x_m": tip_side["x0_m"],
        "unstrung_tip_y_m": tip_side["y0_m"],
        "total_bow_mass_g": half_mass_kg * 2000.0,
        "total_bow_mass_kg": half_mass_kg * 2.0,
        "half_limb_rot_inertia_kg_m2": half_rot_inertia,
        "user_stations": pts,
        "stations": stations,
    }


class UnstrungSidePreviewCanvas(QWidget):
    """Side-view preview of the unstrung full bow (back line + thickness envelope)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(260, 420)
        self._bow_model = None

    def set_bow_model(self, bow_model: dict):
        self._bow_model = bow_model
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f8f9fa"))

        if not self._bow_model:
            painter.end()
            return

        stations = self._bow_model["stations"]
        half_len = self._bow_model["half_length_m"]
        max_y = max(0.25, self._bow_model["unstrung_tip_y_m"] * 1.35)

        margin_x = 34.0
        margin_y = 28.0
        avail_w = self.width() - 2.0 * margin_x
        avail_h = self.height() - 2.0 * margin_y

        # קנה מידה אחיד 1:1 בין גובה הקשת לעומק הרפלקס
        scale = min(avail_w / (max_y + 0.12), avail_h / (2.0 * half_len))
        center_y_px = self.height() / 2.0
        back_ref_x_px = margin_x + 28.0

        # קו ייחוס אנכי לגב הישר (0 reflex)
        painter.setPen(QPen(QColor("#cfd8dc"), 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(
            QPointF(back_ref_x_px, center_y_px - half_len * scale),
            QPointF(back_ref_x_px, center_y_px + half_len * scale),
        )

        # בניית פוליגון סימטרי של חצי עליון ותחתון (גב + בטן)
        upper_back = []
        upper_belly = []
        lower_back = []
        lower_belly = []

        for st in stations:
            x0 = st["x0_m"]
            y0 = st["y0_m"]
            th = st["theta0_rad"]
            t = st["thickness_m"]

            # נורמל פנימה לכיוון הבטן (-y בכיוון הקשת הישרה)
            nx = math.sin(th)
            ny = -math.cos(th)

            bx_u = back_ref_x_px + y0 * scale
            by_u = center_y_px - x0 * scale
            vx_u = back_ref_x_px + (y0 + t * ny) * scale
            vy_u = center_y_px - (x0 + t * nx) * scale

            bx_l = bx_u
            by_l = center_y_px + x0 * scale
            vx_l = vx_u
            vy_l = center_y_px + (x0 + t * nx) * scale

            upper_back.append(QPointF(bx_u, by_u))
            upper_belly.append(QPointF(vx_u, vy_u))
            lower_back.append(QPointF(bx_l, by_l))
            lower_belly.append(QPointF(vx_l, vy_l))

        poly_points = (
            list(reversed(upper_back))
            + lower_back
            + list(reversed(lower_belly))
            + upper_belly
        )

        painter.setPen(QPen(QColor("#5d4037"), 1.5))
        painter.setBrush(QBrush(QColor("#d7ccc8")))
        painter.drawPolygon(QPolygonF(poly_points))

        # הדגשת קו הגב בצבע בולט
        painter.setPen(QPen(QColor("#1565c0"), 2.2))
        for pts_list in (upper_back, lower_back):
            for k in range(len(pts_list) - 1):
                painter.drawLine(pts_list[k], pts_list[k + 1])

        # תווית כיוון ("← Target / Back")
        painter.setPen(QPen(QColor("#37474f")))
        painter.drawText(
            QRectF(8.0, 6.0, self.width() - 16.0, 20.0),
            Qt.AlignmentFlag.AlignCenter,
            "Unstrung Side Profile (Back Reference →)",
        )
        painter.end()


class CrossSectionDiagramCanvas(QWidget):
    """Static schematic of bow cross-section dimensions and fiber orientation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(260, 195)
        self._section_type = "Filleted Rectangle (Flatbow/Recurve)"

    def set_section_type(self, section_type: str):
        self._section_type = section_type
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f8f9fa"))

        width_mm, thickness_mm = {
            "Stadium (Plains Elliptical-Flat)": (44.0, 15.5),
            "D-Section (Longbow)": (32.0, 26.0),
            "Filleted Rectangle (Flatbow/Recurve)": (45.0, 15.0),
        }.get(self._section_type, (45.0, 15.0))

        center_x = self.width() * 0.46
        center_y = 77.0
        max_shape_width = min(108.0, self.width() * 0.42)
        max_shape_height = 76.0
        scale = min(max_shape_width / width_mm, max_shape_height / thickness_mm)
        shape_width = width_mm * scale
        shape_height = thickness_mm * scale
        left = center_x - shape_width / 2.0
        right = center_x + shape_width / 2.0
        top = center_y - shape_height / 2.0
        bottom = center_y + shape_height / 2.0
        rect = QRectF(left, top, shape_width, shape_height)

        section = compute_exact_cross_section(
            width_mm / 1000.0,
            thickness_mm / 1000.0,
            self._section_type,
        )
        if self._section_type == "D-Section (Longbow)":
            y_back_top = top
            y_belly_bottom = bottom
            y_na = y_back_top + 0.36 * (y_belly_bottom - y_back_top)
        else:
            y_na = top + shape_height * section["c_back_m"] / (thickness_mm / 1000.0)

        painter.setPen(QPen(QColor("#5d4037"), 1.7))
        painter.setBrush(QBrush(QColor("#d7ccc8")))

        if self._section_type == "Stadium (Plains Elliptical-Flat)":
            radius = shape_height / 2.0
            left_tangent = left + radius
            right_tangent = right - radius
            path = QPainterPath()
            path.moveTo(left, center_y)
            path.cubicTo(
                left,
                center_y - radius * 0.55,
                left_tangent - radius * 0.55,
                top,
                left_tangent,
                top,
            )
            path.lineTo(right_tangent, top)
            path.cubicTo(
                right_tangent + radius * 0.55,
                top,
                right,
                center_y - radius * 0.55,
                right,
                center_y,
            )
            path.cubicTo(
                right,
                center_y + radius * 0.55,
                right_tangent + radius * 0.55,
                bottom,
                right_tangent,
                bottom,
            )
            path.lineTo(left_tangent, bottom)
            path.cubicTo(
                left_tangent - radius * 0.55,
                bottom,
                left,
                center_y + radius * 0.55,
                left,
                center_y,
            )
            path.closeSubpath()
            painter.drawPath(path)
            painter.setPen(QPen(QColor("#8d7b73"), 0.8, Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(left_tangent, top), QPointF(left_tangent, bottom))
            painter.drawLine(QPointF(right_tangent, top), QPointF(right_tangent, bottom))
        elif self._section_type == "D-Section (Longbow)":
            radius = shape_width / 2.0
            belly_start_y = bottom - radius
            corner = min(2.5, shape_width * 0.05, shape_height * 0.08)
            path = QPainterPath()
            path.moveTo(left + corner, top)
            path.lineTo(right - corner, top)
            path.quadTo(right, top, right, top + corner)
            path.lineTo(right, belly_start_y)
            path.cubicTo(
                right,
                belly_start_y + radius * 0.55,
                left,
                belly_start_y + radius * 0.55,
                left,
                belly_start_y,
            )
            path.lineTo(left, top + corner)
            path.quadTo(left, top, left + corner, top)
            path.closeSubpath()
            painter.drawPath(path)
            painter.setPen(QPen(QColor("#8d7b73"), 0.8, Qt.PenStyle.DotLine))
            painter.drawLine(
                QPointF(left, belly_start_y),
                QPointF(right, belly_start_y),
            )
        else:
            fillet_radius = scale * 0.001
            path = QPainterPath()
            path.addRoundedRect(rect, fillet_radius, fillet_radius)
            painter.drawPath(path)

        painter.setPen(QPen(QColor("#1565c0"), 1.4, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(left, y_na), QPointF(right, y_na))
        painter.setPen(QPen(QColor("#0d47a1")))
        painter.drawText(
            QRectF(left + 3.0, y_na - 10.0, 42.0, 17.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "NA",
        )

        dimension_color = QColor("#37474f")
        dimension_y = 148.0
        dimension_x = right + 13.0
        painter.setPen(QPen(QColor("#78909c"), 0.9))
        painter.drawLine(QPointF(left, bottom), QPointF(left, dimension_y + 3.0))
        painter.drawLine(QPointF(right, bottom), QPointF(right, dimension_y + 3.0))
        painter.drawLine(QPointF(right, top), QPointF(dimension_x + 3.0, top))
        painter.drawLine(QPointF(right, bottom), QPointF(dimension_x + 3.0, bottom))
        painter.setPen(QPen(dimension_color, 1.2))
        painter.drawLine(QPointF(left, dimension_y), QPointF(right, dimension_y))
        painter.drawLine(QPointF(dimension_x, top), QPointF(dimension_x, bottom))

        arrow_size = 4.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(dimension_color))
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(left, dimension_y),
                    QPointF(left + arrow_size, dimension_y - 2.2),
                    QPointF(left + arrow_size, dimension_y + 2.2),
                ]
            )
        )
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(right, dimension_y),
                    QPointF(right - arrow_size, dimension_y - 2.2),
                    QPointF(right - arrow_size, dimension_y + 2.2),
                ]
            )
        )
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(dimension_x, top),
                    QPointF(dimension_x - 2.2, top + arrow_size),
                    QPointF(dimension_x + 2.2, top + arrow_size),
                ]
            )
        )
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(dimension_x, bottom),
                    QPointF(dimension_x - 2.2, bottom - arrow_size),
                    QPointF(dimension_x + 2.2, bottom - arrow_size),
                ]
            )
        )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#f8f9fa")))
        painter.drawRoundedRect(
            QRectF(center_x - 34.0, dimension_y - 9.0, 68.0, 18.0),
            2.0,
            2.0,
        )
        painter.setPen(QPen(dimension_color))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawText(
            QRectF(center_x - 34.0, dimension_y - 10.0, 68.0, 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "Width W",
        )
        painter.save()
        painter.translate(dimension_x + 30.0, center_y)
        painter.rotate(90.0)
        painter.drawText(
            QRectF(-42.0, -9.0, 84.0, 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "Thickness T",
        )
        painter.restore()
        painter.drawText(
            QRectF(4.0, 2.0, self.width() - 8.0, 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "BACK (Tension)",
        )
        painter.drawText(
            QRectF(4.0, 119.0, self.width() - 8.0, 18.0),
            Qt.AlignmentFlag.AlignCenter,
            "BELLY (Compression)",
        )

        caption = {
            "Stadium (Plains Elliptical-Flat)": (
                "R = T/2; W = (W - T) + 2R\n"
                "W = full width  |  T = total thickness"
            ),
            "D-Section (Longbow)": (
                "R = W/2; web = T - R\n"
                "W = flat-back width  |  T = total depth"
            ),
            "Filleted Rectangle (Flatbow/Recurve)": (
                "r = 1 mm; section = W x T\n"
                "W = outside width  |  T = total thickness"
            ),
        }.get(
            self._section_type,
            "r = 1 mm; section = W x T\nW = outside width  |  T = total thickness",
        )
        painter.setPen(QPen(QColor("#546e7a")))
        painter.drawText(
            QRectF(4.0, 159.0, self.width() - 8.0, 34.0),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            caption,
        )
        painter.end()


class BowGeometryWindow(QWidget):
    """Interactive PySide6 window for configuring bow style, wood, riser, side recurve, and 10-cm stations."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bow Geometry, Cross-Section & Side Profile Builder")
        self.setMinimumSize(1020, 660)
        self.current_bow_model = None
        self.tillering_window = None

        setup_group = QGroupBox("Bow Style, Wood, Riser & Side Profile")
        form = QFormLayout()

        self.style_combo = QComboBox()
        self.style_combo.addItems(list(BOW_STYLES.keys()))

        self.material_combo = QComboBox()
        self.material_combo.addItems(list(BOW_MATERIALS.keys()))

        self.backing_combo = QComboBox()
        self.backing_combo.addItems(list(BOW_BACKINGS.keys()))

        self.belly_combo = QComboBox()
        self.belly_combo.addItems(list(BOW_BELLY_LAMINATES.keys()))

        self.riser_offset_spin = QDoubleSpinBox()
        self.riser_offset_spin.setRange(0.0, 25.0)
        self.riser_offset_spin.setSingleStep(0.5)
        self.riser_offset_spin.setValue(4.0)
        self.riser_offset_spin.setSuffix(" mm")
        self.auto_handle_offcenter_label = QLabel()
        self.auto_handle_offcenter_label.setWordWrap(True)

        self.ntn_spin = QDoubleSpinBox()
        self.ntn_spin.setRange(90.0, 230.0)
        self.ntn_spin.setSingleStep(5.0)
        self.ntn_spin.setValue(170.0)
        self.ntn_spin.setSuffix(" cm")

        self.riser_spin = QDoubleSpinBox()
        self.riser_spin.setRange(10.0, 50.0)
        self.riser_spin.setSingleStep(2.0)
        self.riser_spin.setValue(20.0)
        self.riser_spin.setSuffix(" cm")

        self.recurve_len_spin = QDoubleSpinBox()
        self.recurve_len_spin.setRange(5.0, 35.0)
        self.recurve_len_spin.setSingleStep(1.0)
        self.recurve_len_spin.setValue(16.0)
        self.recurve_len_spin.setSuffix(" cm")

        self.recurve_angle_spin = QDoubleSpinBox()
        self.recurve_angle_spin.setRange(10.0, 75.0)
        self.recurve_angle_spin.setSingleStep(2.5)
        self.recurve_angle_spin.setValue(45.0)
        self.recurve_angle_spin.setSuffix(" °")

        self.section_label = QLabel()
        self.side_rule_label = QLabel()
        self.material_info_label = QLabel()
        self.material_info_label.setWordWrap(True)

        form.addRow("Bow Style:", self.style_combo)
        form.addRow("Cross-Section Shape:", self.section_label)
        form.addRow("Unstrung Back Law:", self.side_rule_label)
        form.addRow("Wood Material:", self.material_combo)
        form.addRow("Back Reinforcement:", self.backing_combo)
        form.addRow("Belly Laminate:", self.belly_combo)
        form.addRow("Riser Center-Shot Offset (mm):", self.riser_offset_spin)
        form.addRow("Auto Handle Off-Center:", self.auto_handle_offcenter_label)
        form.addRow("Total Length (NTN):", self.ntn_spin)
        form.addRow("Riser Length (total):", self.riser_spin)
        form.addRow("Recurve Arc Length:", self.recurve_len_spin)
        form.addRow("Recurve Exit Angle:", self.recurve_angle_spin)
        form.addRow("Material Specs:", self.material_info_label)
        setup_group.setLayout(form)

        stations_group = QGroupBox("Limb Stations Every 10 cm (From Riser / Center to Tip)")
        stations_layout = QVBoxLayout()
        self.station_hint_label = QLabel()
        stations_layout.addWidget(self.station_hint_label)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [
                "Station s (cm)",
                "Width W (mm)",
                "Thickness T (mm)",
                "Section Area (mm²)",
                "Inertia Ix (mm⁴)",
            ]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        stations_layout.addWidget(self.table)
        stations_group.setLayout(stations_layout)

        summary_group = QGroupBox("Interpolated Half-Bow Summary (120 Stations)")
        summary_form = QFormLayout()
        self.mass_label = QLabel("—")
        self.ei_range_label = QLabel("—")
        self.reflex_label = QLabel("—")
        summary_form.addRow("Total Bow Mass:", self.mass_label)
        summary_form.addRow("Working Limb Stiffness (EI):", self.ei_range_label)
        summary_form.addRow("Tip Forward Reflex (y₀):", self.reflex_label)
        summary_group.setLayout(summary_form)

        self.side_preview = UnstrungSidePreviewCanvas()
        self.cross_section_canvas = CrossSectionDiagramCanvas()

        left_col = QVBoxLayout()
        left_col.addWidget(setup_group)
        left_col.addWidget(stations_group, 1)
        left_col.addWidget(summary_group)
        self.open_tillering_button = QPushButton("Open Tillering Tree")
        self.open_tillering_button.setEnabled(False)
        self.open_tillering_button.clicked.connect(self.open_tillering_window)
        left_col.addWidget(self.open_tillering_button)
        self.load_saved_bow_button = QPushButton("Load Saved Bow...")
        self.load_saved_bow_button.clicked.connect(self._load_saved_bow)
        left_col.addWidget(self.load_saved_bow_button)

        right_col = QVBoxLayout()
        right_col.addWidget(self.cross_section_canvas)
        right_col.addWidget(self.side_preview, 1)

        main_layout = QHBoxLayout()
        main_layout.addLayout(left_col, 2)
        main_layout.addLayout(right_col, 1)
        self.setLayout(main_layout)

        self.style_combo.currentTextChanged.connect(self._on_style_changed)
        self.material_combo.currentTextChanged.connect(self._recalculate_model)
        self.backing_combo.currentTextChanged.connect(self._recalculate_model)
        self.belly_combo.currentTextChanged.connect(self._recalculate_model)
        self.riser_offset_spin.valueChanged.connect(self._recalculate_model)
        self.ntn_spin.valueChanged.connect(self._rebuild_station_table)
        self.riser_spin.valueChanged.connect(self._rebuild_station_table)
        self.recurve_len_spin.valueChanged.connect(self._recalculate_model)
        self.recurve_angle_spin.valueChanged.connect(self._recalculate_model)

        self._on_style_changed(self.style_combo.currentText())

    def set_tillering_window(self, tillering_window):
        self.tillering_window = tillering_window
        self.open_tillering_button.setEnabled(tillering_window is not None)

    def open_tillering_window(self):
        if self.tillering_window is None:
            return
        self.tillering_window.recalculate_all()
        self.tillering_window.show()
        self.tillering_window.raise_()
        self.tillering_window.activateWindow()

    def _on_style_changed(self, style_key: str):
        style = BOW_STYLES[style_key]
        self.section_label.setText(f"<b>{style['section_type']}</b>")
        has_riser = style["has_riser"]
        self.riser_offset_spin.setEnabled(has_riser)
        self.auto_handle_offcenter_label.setVisible(not has_riser)
        self.riser_offset_spin.blockSignals(True)
        self.riser_offset_spin.setValue(
            4.0 if style_key == "Flatbow" else 2.0
        )
        self.riser_offset_spin.blockSignals(False)
        self.cross_section_canvas.set_section_type(style["section_type"])

        self.ntn_spin.blockSignals(True)
        self.ntn_spin.setValue(style["default_ntn_cm"])
        self.ntn_spin.blockSignals(False)

        self.riser_spin.blockSignals(True)
        if style["has_riser"]:
            self.riser_spin.setEnabled(True)
            self.riser_spin.setValue(style["default_riser_cm"])
        else:
            self.riser_spin.setEnabled(False)
            self.riser_spin.setValue(0.0)
        self.riser_spin.blockSignals(False)

        self.recurve_len_spin.blockSignals(True)
        self.recurve_angle_spin.blockSignals(True)
        if style["has_recurve"]:
            self.recurve_len_spin.setEnabled(True)
            self.recurve_angle_spin.setEnabled(True)
            self.recurve_len_spin.setValue(style["default_recurve_len_cm"])
            self.recurve_angle_spin.setValue(style["default_recurve_angle_deg"])
            self.side_rule_label.setText("<b>Straight back + tangent circular recurve arc</b>")
        else:
            self.recurve_len_spin.setEnabled(False)
            self.recurve_angle_spin.setEnabled(False)
            self.side_rule_label.setText("<b>Straight back line (y₀ = 0)</b>")
        self.recurve_len_spin.blockSignals(False)
        self.recurve_angle_spin.blockSignals(False)

        self._rebuild_station_table()

    def _load_saved_bow(self):
        if not SAVED_BOWS_FILE.exists():
            QMessageBox.information(
                self, "No Saved Bows", f"No bow library found at {SAVED_BOWS_FILE}."
            )
            return
        try:
            records = json.loads(SAVED_BOWS_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.critical(
                self, "Could Not Load Bows", f"Could not read the bow library:\n{exc}"
            )
            return
        if not isinstance(records, list) or not records:
            QMessageBox.information(self, "No Saved Bows", "The bow library is empty.")
            return

        valid_records = [
            record
            for record in records
            if isinstance(record, dict)
            and record.get("name")
            and record.get("style_key") in BOW_STYLES
            and isinstance(record.get("user_stations"), list)
        ]
        if not valid_records:
            QMessageBox.warning(
                self,
                "No Loadable Bows",
                "The bow library contains no valid bow geometry records.",
            )
            return

        names = [str(record["name"]) for record in valid_records]
        selected_name, accepted = QInputDialog.getItem(
            self, "Load Saved Bow", "Select a bow:", names, 0, False
        )
        if not accepted:
            return
        record = valid_records[names.index(selected_name)]

        self.style_combo.setCurrentText(record["style_key"])
        if record.get("material_key") in BOW_MATERIALS:
            self.material_combo.setCurrentText(record["material_key"])
        if record.get("backing_key") in BOW_BACKINGS:
            self.backing_combo.setCurrentText(record["backing_key"])
        if record.get("belly_key") in BOW_BELLY_LAMINATES:
            self.belly_combo.setCurrentText(record["belly_key"])
        self.ntn_spin.setValue(float(record.get("ntn_length_cm", self.ntn_spin.value())))
        style = BOW_STYLES[record["style_key"]]
        if style["has_riser"]:
            self.riser_spin.setValue(
                float(record.get("riser_length_cm", style["default_riser_cm"]))
            )
            self.riser_offset_spin.setValue(
                float(record.get("off_center_mm", self.riser_offset_spin.value()))
            )
        self.recurve_len_spin.setValue(
            float(record.get("recurve_len_cm", style["default_recurve_len_cm"]))
        )
        self.recurve_angle_spin.setValue(
            float(record.get("recurve_angle_deg", style["default_recurve_angle_deg"]))
        )

        station_records = {
            round(float(station["s_cm"]), 2): station
            for station in record["user_stations"]
            if isinstance(station, dict)
            and {"s_cm", "width_mm", "thickness_mm"} <= station.keys()
        }
        self._rebuild_station_table()
        for row in range(self.table.rowCount()):
            station_s = float(
                self.table.cellWidget(row, 0).text().replace(" cm", "")
            )
            saved_station = station_records.get(round(station_s, 2))
            if saved_station is not None:
                self.table.cellWidget(row, 1).setValue(
                    float(saved_station["width_mm"])
                )
                self.table.cellWidget(row, 2).setValue(
                    float(saved_station["thickness_mm"])
                )
        self._recalculate_model()

    def _rebuild_station_table(self):
        style_key = self.style_combo.currentText()
        style = BOW_STYLES[style_key]
        ntn_cm = self.ntn_spin.value()
        riser_cm = self.riser_spin.value() if style["has_riser"] else 0.0

        if style["has_riser"] and riser_cm >= ntn_cm - 20.0:
            riser_cm = max(10.0, ntn_cm - 20.0)
            self.riser_spin.blockSignals(True)
            self.riser_spin.setValue(riser_cm)
            self.riser_spin.blockSignals(False)

        positions = generate_station_positions_cm(ntn_cm, riser_cm, step_cm=10.0)
        self.station_hint_label.setText(
            f"Half-bow length: {ntn_cm/2.0:.1f} cm | "
            + (
                f"Rigid riser ends at s = {riser_cm/2.0:.1f} cm"
                if style["has_riser"]
                else "Bend-through-handle (starts at center s = 0.0 cm)"
            )
        )

        self.table.setRowCount(len(positions))
        s_start = positions[0]
        s_end = positions[-1]
        span = max(s_end - s_start, 1e-6)

        for row, s_cm in enumerate(positions):
            u = (s_cm - s_start) / span
            default_w = round(style["start_width_mm"] + u * (style["tip_width_mm"] - style["start_width_mm"]), 1)
            default_t = round(style["start_thickness_mm"] + u * (style["tip_thickness_mm"] - style["start_thickness_mm"]), 1)

            s_label = QLabel(f"{s_cm:.1f} cm")
            s_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setCellWidget(row, 0, s_label)

            w_spin = QDoubleSpinBox()
            w_spin.setRange(6.0, 80.0)
            w_spin.setSingleStep(0.5)
            w_spin.setValue(default_w)
            w_spin.setSuffix(" mm")
            w_spin.valueChanged.connect(self._recalculate_model)
            self.table.setCellWidget(row, 1, w_spin)

            t_spin = QDoubleSpinBox()
            t_spin.setRange(4.0, 50.0)
            t_spin.setSingleStep(0.5)
            t_spin.setValue(default_t)
            t_spin.setSuffix(" mm")
            t_spin.valueChanged.connect(self._recalculate_model)
            self.table.setCellWidget(row, 2, t_spin)

            area_lbl = QLabel("—")
            area_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setCellWidget(row, 3, area_lbl)

            ix_lbl = QLabel("—")
            ix_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setCellWidget(row, 4, ix_lbl)

        self._recalculate_model()

    def _recalculate_model(self):
        style_key = self.style_combo.currentText()
        style = BOW_STYLES[style_key]
        material_key = self.material_combo.currentText()
        backing_key = self.backing_combo.currentText()
        belly_key = self.belly_combo.currentText()
        ntn_cm = self.ntn_spin.value()
        riser_cm = self.riser_spin.value() if style["has_riser"] else 0.0
        recurve_len = self.recurve_len_spin.value() if style["has_recurve"] else 0.0
        recurve_deg = self.recurve_angle_spin.value() if style["has_recurve"] else 0.0

        mat = BOW_MATERIALS[material_key]
        self.material_info_label.setText(
            f"ρ = {mat['density_g_cm3']:.2f} g/cm³ | E = {mat['youngs_modulus_gpa']:.1f} GPa | "
            f"Comp. Yield = {mat['compression_yield_mpa']:.0f} MPa | "
            f"Elastic Recovery = {mat['elastic_recovery_eff']:.0%}"
        )

        user_stations = []
        for row in range(self.table.rowCount()):
            s_text = self.table.cellWidget(row, 0).text().replace(" cm", "")
            s_cm = float(s_text)
            w_mm = self.table.cellWidget(row, 1).value()
            t_mm = self.table.cellWidget(row, 2).value()

            sec = compute_exact_cross_section(w_mm / 1000.0, t_mm / 1000.0, style["section_type"])
            self.table.cellWidget(row, 3).setText(f"{sec['area_m2'] * 1e6:.1f}")
            self.table.cellWidget(row, 4).setText(f"{sec['inertia_m4'] * 1e12:.0f}")

            user_stations.append({"s_cm": s_cm, "width_mm": w_mm, "thickness_mm": t_mm})

        if style["has_riser"]:
            off_center_mm = self.riser_offset_spin.value()
        else:
            off_center_mm = user_stations[0]["width_mm"] / 2.0
            self.auto_handle_offcenter_label.setText(
                f"{off_center_mm:.1f} mm (half center width)"
            )

        self.current_bow_model = build_bow_from_10cm_stations(
            style_key=style_key,
            material_key=material_key,
            backing_key=backing_key,
            ntn_length_cm=ntn_cm,
            riser_length_cm=riser_cm,
            user_stations=user_stations,
            recurve_len_cm=recurve_len,
            recurve_angle_deg=recurve_deg,
            belly_key=belly_key,
            off_center_mm=off_center_mm,
        )

        working = [st for st in self.current_bow_model["stations"] if not st["is_rigid"]]
        ei_max = max(st["ei_nm2"] for st in working)
        ei_min = min(st["ei_nm2"] for st in working)

        self.mass_label.setText(f"<b>{self.current_bow_model['total_bow_mass_g']:.1f} g</b>")
        self.ei_range_label.setText(f"{ei_max:.2f} N·m² (base) → {ei_min:.2f} N·m² (tip)")
        self.reflex_label.setText(f"{self.current_bow_model['unstrung_tip_y_m'] * 100.0:.2f} cm forward")
        self.side_preview.set_bow_model(self.current_bow_model)
        if self.tillering_window is not None and self.tillering_window.isVisible():
            self.tillering_window.recalculate_all()