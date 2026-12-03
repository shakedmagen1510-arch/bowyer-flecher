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
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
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
        r = min(0.002, 0.49 * min(width_m, thickness_m))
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


def _composite_section_properties(
    width_m: float,
    core_thickness_m: float,
    core_section: dict,
    core_modulus_pa: float,
    has_fiberglass_back: bool,
    has_fiberglass_belly: bool,
) -> dict:
    """Return transformed-section EI and outer-fiber distances for fiberglass faces."""
    glass_thickness_m = 0.001
    glass_material = BOW_MATERIALS["Unidirectional Fiberglass"]
    glass_modulus_pa = glass_material["youngs_modulus_pa"]
    back_area_m2 = width_m * glass_thickness_m if has_fiberglass_back else 0.0
    belly_area_m2 = width_m * glass_thickness_m if has_fiberglass_belly else 0.0

    back_centroid_m = -core_section["c_back_m"] - glass_thickness_m / 2.0
    belly_centroid_m = core_section["c_belly_m"] + glass_thickness_m / 2.0
    weighted_area = core_modulus_pa * core_section["area_m2"]
    first_moment = 0.0
    if has_fiberglass_back:
        weighted_area += glass_modulus_pa * back_area_m2
        first_moment += glass_modulus_pa * back_area_m2 * back_centroid_m
    if has_fiberglass_belly:
        weighted_area += glass_modulus_pa * belly_area_m2
        first_moment += glass_modulus_pa * belly_area_m2 * belly_centroid_m

    neutral_axis_offset_m = first_moment / weighted_area
    ei_nm2 = core_modulus_pa * (
        core_section["inertia_m4"]
        + core_section["area_m2"] * neutral_axis_offset_m**2
    )
    if has_fiberglass_back:
        ei_nm2 += glass_modulus_pa * (
            width_m * glass_thickness_m**3 / 12.0
            + back_area_m2 * (back_centroid_m - neutral_axis_offset_m) ** 2
        )
    if has_fiberglass_belly:
        ei_nm2 += glass_modulus_pa * (
            width_m * glass_thickness_m**3 / 12.0
            + belly_area_m2 * (belly_centroid_m - neutral_axis_offset_m) ** 2
        )

    return {
        "ei_nm2": ei_nm2,
        "neutral_axis_from_core_back_m": (
            core_section["c_back_m"] + neutral_axis_offset_m
        ),
        "c_back_m": (
            core_section["c_back_m"]
            + neutral_axis_offset_m
            + (glass_thickness_m if has_fiberglass_back else 0.0)
        ),
        "c_belly_m": (
            core_section["c_belly_m"]
            - neutral_axis_offset_m
            + (glass_thickness_m if has_fiberglass_belly else 0.0)
        ),
        "thickness_m": (
            core_thickness_m
            + glass_thickness_m * (has_fiberglass_back + has_fiberglass_belly)
        ),
        "glass_mass_per_length_kg_m": (
            glass_material["density_kg_m3"] * width_m * glass_thickness_m
            * (has_fiberglass_back + has_fiberglass_belly)
        ),
    }


def local_section_width(
    y_from_back: float,
    width_m: float,
    thickness_m: float,
    profile: str = "rounded_rect",
) -> float:
    """Return exact cross-section width at y from back (0) to belly (thickness)."""
    w = max(1e-6, float(width_m))
    t = max(1e-6, float(thickness_m))
    y = max(0.0, min(t, float(y_from_back)))
    prof = (profile or "rounded_rect").strip().lower()

    if prof == "stadium" or "stadium" in prof:
        if w > t:
            r = t / 2.0
            dy_center = abs(y - 0.5 * t)
            if dy_center >= r:
                return max(0.0, w - 2.0 * r)
            chord_half = math.sqrt(max(0.0, r * r - dy_center * dy_center))
            return max(0.0, (w - 2.0 * r) + 2.0 * chord_half)
        ratio = (y - 0.5 * t) / (0.5 * t)
        return w * math.sqrt(max(0.0, 1.0 - ratio * ratio))

    if prof == "elliptical":
        ratio = (y - 0.5 * t) / (0.5 * t)
        return w * math.sqrt(max(0.0, 1.0 - ratio * ratio))

    if prof == "rectangular":
        return w

    if prof in ("d_section", "d") or "d-section" in prof:
        r_belly = 0.5 * w
        if t > r_belly:
            h_rect = t - r_belly
            r_back = min(0.0015, 0.25 * w, 0.45 * h_rect)
            if y < r_back:
                dy_back = r_back - y
                return max(
                    0.0,
                    w
                    - 2.0
                    * (r_back - math.sqrt(max(0.0, r_back * r_back - dy_back * dy_back))),
                )
            if y <= h_rect:
                return w
            dy_belly = y - h_rect
            ratio = min(1.0, dy_belly / r_belly)
            return w * math.sqrt(max(0.0, 1.0 - ratio * ratio))

        r_circ = (w**2 / (8.0 * t)) + (t / 2.0)
        circle_center_y = t - r_circ
        return 2.0 * math.sqrt(
            max(0.0, r_circ * r_circ - (y - circle_center_y) ** 2)
        )

    # Default: rounded_rect with 2 mm corner radius.
    r = min(0.002, 0.49 * min(w, t))
    if y < r:
        dy = r - y
        return max(0.0, (w - 2.0 * r) + 2.0 * math.sqrt(max(0.0, r * r - dy * dy)))
    if y > t - r:
        dy = y - (t - r)
        return max(0.0, (w - 2.0 * r) + 2.0 * math.sqrt(max(0.0, r * r - dy * dy)))
    return w


def compute_unstrung_side_profile(
    s_m: float,
    half_len_m: float,
    recurve_len_m: float = 0.0,
    recurve_exit_angle_rad: float = 0.0,
    initial_reflex_deflex_cm: float = 0.0,
    initial_reflex_start_m: float = 0.0,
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
    has_recurve_arc = recurve_len_m > 1e-6 and abs(recurve_exit_angle_rad) > 1e-6
    x0 = s_m
    y0 = 0.0
    theta0 = 0.0
    kappa0 = 0.0
    if has_recurve_arc:
        s_curve = max(0.0, half_len_m - recurve_len_m)
        effective_arc_len = half_len_m - s_curve
        if s_m > s_curve and effective_arc_len > 1e-6:
            ds_arc = s_m - s_curve
            kappa0 = recurve_exit_angle_rad / effective_arc_len
            r_arc = 1.0 / kappa0
            theta0 = kappa0 * ds_arc
            x0 = s_curve + r_arc * math.sin(theta0)
            y0 = r_arc * (1.0 - math.cos(theta0))

    reflex_tip_m = initial_reflex_deflex_cm / 100.0
    reflex_start_m = max(0.0, min(half_len_m, initial_reflex_start_m))
    reflex_span_m = half_len_m - reflex_start_m
    if abs(reflex_tip_m) > 1e-9 and reflex_span_m > 1e-9:
        reflex_s_m = max(0.0, s_m - reflex_start_m)
        reflex_kappa = 2.0 * reflex_tip_m / (reflex_span_m**2)
        reflex_theta = reflex_kappa * reflex_s_m
        if abs(reflex_kappa) > 1e-9:
            reflex_radius = 1.0 / reflex_kappa
            x_reflex = (
                reflex_start_m + reflex_radius * math.sin(reflex_theta)
                if reflex_s_m > 0.0
                else s_m
            )
            x0 += x_reflex - s_m
            y0 += reflex_radius * (1.0 - math.cos(reflex_theta))
        if reflex_s_m > 0.0:
            theta0 += reflex_theta
            kappa0 += reflex_kappa

    return {
        "x0_m": x0,
        "y0_m": y0,
        "theta0_rad": theta0,
        "kappa0_inv_m": kappa0,
        "is_recurve_arc": has_recurve_arc and recurve_len_m > 1e-6
        and s_m > max(0.0, half_len_m - recurve_len_m),
    }


def generate_station_positions_cm(
    ntn_length_cm: float,
    riser_length_cm: float,
    step_cm: float = 10.0,
    style_key: str = "",
) -> list[float]:
    """Generate station positions along half-bow from riser/center to nock."""
    half_len_cm = ntn_length_cm / 2.0
    start_cm = max(0.0, riser_length_cm / 2.0)
    if start_cm >= half_len_cm - 1.0:
        raise ValueError("Riser length must be shorter than total bow length.")

    if style_key == "Short Plains (Comanche)" and start_cm == 0.0:
        positions = [0.0]
        if half_len_cm > 1e-6:
            positions.append(round(min(5.0, half_len_cm), 2))
        cur = 10.0
        while cur < half_len_cm - 1e-6:
            positions.append(round(cur, 2))
            cur += step_cm
        if abs(positions[-1] - half_len_cm) > 1e-3:
            positions.append(round(half_len_cm, 2))
        return positions

    positions = []
    cur = start_cm
    while cur < half_len_cm - 1e-6:
        positions.append(round(cur, 2))
        cur += step_cm

    if not positions or abs(positions[-1] - half_len_cm) > 1e-3:
        positions.append(round(half_len_cm, 2))

    return positions


def with_comanche_five_cm_station(
    style_key: str, user_stations: list[dict]
) -> list[dict]:
    """Add the legacy-missing 5 cm Comanche row by linear interpolation."""
    points = sorted(
        (dict(point) for point in user_stations),
        key=lambda point: point["s_cm"],
    )
    if style_key != "Short Plains (Comanche)":
        return points

    by_position = {round(float(point["s_cm"]), 2): point for point in points}
    if 5.0 in by_position or 0.0 not in by_position or 10.0 not in by_position:
        return points

    start = by_position[0.0]
    end = by_position[10.0]
    points.append(
        {
            "s_cm": 5.0,
            "width_mm": (
                float(start["width_mm"]) + float(end["width_mm"])
            ) / 2.0,
            "thickness_mm": (
                float(start["thickness_mm"]) + float(end["thickness_mm"])
            ) / 2.0,
        }
    )
    return sorted(points, key=lambda point: point["s_cm"])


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

    pts = with_comanche_five_cm_station(style_key, user_stations)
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
    e_eff = mat.get("E_tension_pa", mat["youngs_modulus_pa"]) * backing[
        "stiffness_multiplier"
    ]
    added_backing_mass = backing["added_mass_kg_m2"]
    fiberglass_key = "Unidirectional Fiberglass (1.0 mm Strip)"
    has_fiberglass_back = backing_key == fiberglass_key
    has_fiberglass_belly = belly_key == fiberglass_key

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

        side = compute_unstrung_side_profile(
            s_m=s_mid,
            half_len_m=half_len_m,
            recurve_len_m=eff_recurve_len_m,
            recurve_exit_angle_rad=eff_recurve_rad,
            initial_reflex_deflex_cm=0.0,
            initial_reflex_start_m=0.0,
        )


        sec = compute_exact_cross_section(w_m, t_m, section_type)
        has_horn = has_fiberglass_belly and not is_rigid
        if (
            belly_key != "None (Wood Belly)"
            and not has_fiberglass_belly
            and not is_rigid
        ):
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
        section_properties = _composite_section_properties(
            width_m=w_m,
            core_thickness_m=t_m,
            core_section=sec,
            core_modulus_pa=e_eff * belly_stiffness,
            has_fiberglass_back=has_fiberglass_back and not is_rigid,
            has_fiberglass_belly=has_fiberglass_belly and not is_rigid,
        )
        ei_nm2 = section_properties["ei_nm2"] * stiffness_boost

        added_belly_mass = (
            belly_laminate["added_mass_kg_m2"] * w_m if has_horn else 0.0
        )
        seg_mass_kg = (
            rho * sec["area_m2"]
            + added_backing_mass * w_m
            + added_belly_mass
            + section_properties["glass_mass_per_length_kg_m"]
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
                "thickness_m": section_properties["thickness_m"],
                "core_thickness_m": t_m,
                "area_m2": sec["area_m2"],
                "inertia_m4": sec["inertia_m4"],
                "core_c_back_m": sec["c_back_m"],
                "core_c_belly_m": sec["c_belly_m"],
                "c_back_m": section_properties["c_back_m"],
                "c_belly_m": section_properties["c_belly_m"],
                "neutral_axis_from_core_back_m": (
                    section_properties["neutral_axis_from_core_back_m"]
                ),
                "has_fiberglass_back": has_fiberglass_back and not is_rigid,
                "has_fiberglass_belly": has_fiberglass_belly and not is_rigid,
                "ei_nm2": ei_nm2,
                "mass_kg": seg_mass_kg,
            }
        )

    tip_side = compute_unstrung_side_profile(
        s_m=half_len_m,
        half_len_m=half_len_m,
        recurve_len_m=eff_recurve_len_m,
        recurve_exit_angle_rad=eff_recurve_rad,
        initial_reflex_deflex_cm=0.0,
        initial_reflex_start_m=0.0,
    )

    return {
        "style_key": style_key,
        "section_type": section_type,
        "material_key": material_key,
        "material_colors": mat["colors"],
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


class SideAndFrontProfileCanvas(QWidget):
    """Side thickness and front-face width profiles for a symmetric bow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 380)
        self._bow_model = None

    def set_bow_model(self, bow_model: dict):
        self._bow_model = bow_model
        self.update()

    @staticmethod
    def _color(colors, key, fallback):
        return QColor(colors.get(key, fallback))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f8f9fa"))
        if not self._bow_model:
            painter.end()
            return

        model = self._bow_model
        stations = model["stations"]
        half_len = model["half_length_m"]
        colors = model.get("material_colors", {})
        back_color = self._color(colors, "back_hex", "#b88856")
        belly_color = self._color(colors, "belly_hex", "#a97849")
        two_tone = bool(colors.get("two_tone", False))
        backing_key = model.get("backing_key", "")
        belly_key = model.get("belly_key", "")
        back_overlay = {
            "Rawhide Backing": QColor("#b78c67"),
            "Sinew Backing": QColor("#ead9b8"),
            "Unidirectional Fiberglass (1.0 mm Strip)": QColor("#d4b483"),
        }.get(backing_key)
        fiberglass_belly = (
            belly_key == "Unidirectional Fiberglass (1.0 mm Strip)"
        )
        horn_overlay = (
            QColor("#262629") if "horn" in belly_key.lower() else None
        )

        split_x = self.width() / 2.0
        painter.setPen(QPen(QColor("#cfd8dc"), 1.0))
        painter.drawLine(QPointF(split_x, 22.0), QPointF(split_x, self.height() - 8.0))
        painter.setPen(QPen(QColor("#37474f")))
        painter.drawText(
            QRectF(4.0, 2.0, split_x - 8.0, 20.0),
            Qt.AlignmentFlag.AlignCenter,
            "Side Profile",
        )
        painter.drawText(
            QRectF(split_x + 4.0, 2.0, split_x - 8.0, 20.0),
            Qt.AlignmentFlag.AlignCenter,
            "Front / Face",
        )

        side_left = 8.0
        side_width = split_x - 16.0
        center_y = self.height() / 2.0 + 8.0
        side_depth = max(
            0.06,
            max(abs(st["y0_m"]) + st["thickness_m"] for st in stations),
        )
        side_scale = min(
            (self.height() - 58.0) / (2.0 * half_len),
            (side_width - 22.0) / side_depth,
        )
        back_ref_x = side_left + side_width * 0.46

        upper_back = []
        upper_belly = []
        lower_back = []
        lower_belly = []
        for st in stations:
            x0 = st["x0_m"]
            y0 = st["y0_m"]
            nx = math.sin(st["theta0_rad"])
            ny = -math.cos(st["theta0_rad"])
            bx = back_ref_x + y0 * side_scale
            vx = back_ref_x + (y0 + st["thickness_m"] * ny) * side_scale
            upper_back.append(QPointF(bx, center_y - x0 * side_scale))
            upper_belly.append(
                QPointF(vx, center_y - (x0 + st["thickness_m"] * nx) * side_scale)
            )
            lower_back.append(QPointF(bx, center_y + x0 * side_scale))
            lower_belly.append(
                QPointF(vx, center_y + (x0 + st["thickness_m"] * nx) * side_scale)
            )

        body_points = (
            list(reversed(upper_back))
            + lower_back
            + list(reversed(lower_belly))
            + upper_belly
        )
        painter.setPen(QPen(QColor("#5d4037"), 1.0))
        painter.setBrush(QBrush(belly_color))
        painter.drawPolygon(QPolygonF(body_points))

        if two_tone:
            upper_boundary = [
                QPointF(
                    back.x() + 0.30 * (belly.x() - back.x()),
                    back.y() + 0.30 * (belly.y() - back.y()),
                )
                for back, belly in zip(upper_back, upper_belly)
            ]
            lower_boundary = [
                QPointF(
                    back.x() + 0.30 * (belly.x() - back.x()),
                    back.y() + 0.30 * (belly.y() - back.y()),
                )
                for back, belly in zip(lower_back, lower_belly)
            ]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(back_color))
            painter.drawPolygon(
                QPolygonF(
                    list(reversed(upper_back))
                    + lower_back
                    + list(reversed(lower_boundary))
                    + upper_boundary
                )
            )

        if back_overlay is not None:
            painter.setPen(QPen(back_overlay, 3.0))
            for back_points in (upper_back, lower_back):
                for index in range(len(back_points) - 1):
                    painter.drawLine(back_points[index], back_points[index + 1])

        if horn_overlay is not None:
            painter.setPen(QPen(horn_overlay, 3.0))
            for belly_points in (upper_belly, lower_belly):
                for index in range(len(belly_points) - 1):
                    if stations[index].get("has_horn", False):
                        painter.drawLine(
                            belly_points[index], belly_points[index + 1]
                        )
        if fiberglass_belly:
            painter.setPen(QPen(QColor("#d4b483"), 3.0))
            for belly_points in (upper_belly, lower_belly):
                for index in range(len(belly_points) - 1):
                    if stations[index].get("has_fiberglass_belly", False):
                        painter.drawLine(
                            belly_points[index], belly_points[index + 1]
                        )

        face_left = split_x + 8.0
        face_width = self.width() - face_left - 8.0
        max_width = max(st["width_m"] for st in stations)
        face_scale = min(
            (self.height() - 58.0) / (2.0 * half_len),
            (face_width - 20.0) / max_width,
        )
        face_center_x = face_left + face_width / 2.0
        face_center_y = center_y
        upper_right = [
            QPointF(
                face_center_x + st["width_m"] * face_scale / 2.0,
                face_center_y - st["x0_m"] * face_scale,
            )
            for st in stations
        ]
        upper_left = [
            QPointF(
                face_center_x - st["width_m"] * face_scale / 2.0,
                face_center_y - st["x0_m"] * face_scale,
            )
            for st in stations
        ]
        lower_right = [
            QPointF(
                face_center_x + st["width_m"] * face_scale / 2.0,
                face_center_y + st["x0_m"] * face_scale,
            )
            for st in stations
        ]
        lower_left = [
            QPointF(
                face_center_x - st["width_m"] * face_scale / 2.0,
                face_center_y + st["x0_m"] * face_scale,
            )
            for st in stations
        ]
        face_path = QPainterPath()
        face_outline = (
            list(reversed(upper_right))
            + lower_right
            + list(reversed(lower_left))
            + upper_left
        )
        face_path.addPolygon(QPolygonF(face_outline))
        face_path.closeSubpath()
        grain = QLinearGradient(face_left, 0.0, face_left + face_width, 0.0)
        grain.setColorAt(0.0, back_color.lighter(108))
        grain.setColorAt(0.5, back_color)
        grain.setColorAt(1.0, back_color.darker(108))
        painter.setPen(QPen(QColor("#5d4037"), 1.0))
        painter.setBrush(QBrush(grain))
        painter.drawPath(face_path)
        painter.save()
        painter.setClipPath(face_path)
        painter.setPen(QPen(QColor(90, 62, 35, 38), 0.7))
        for offset in (-0.25, 0.0, 0.25):
            x_grain = face_center_x + offset * face_width
            painter.drawLine(
                QPointF(x_grain, 28.0),
                QPointF(x_grain + 5.0, self.height() - 24.0),
            )
        if back_overlay is not None or fiberglass_belly:
            tint = QColor("#d4b483") if fiberglass_belly else QColor(back_overlay)
            tint.setAlpha(36)
            painter.fillPath(face_path, QBrush(tint))
        painter.restore()

        painter.end()


UnstrungSidePreviewCanvas = SideAndFrontProfileCanvas


class CrossSectionDiagramCanvas(QWidget):
    """Static schematic of bow cross-section dimensions and fiber orientation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(260, 195)
        self._section_type = "Filleted Rectangle (Flatbow/Recurve)"
        self._material_colors = {
            "two_tone": False,
            "back_hex": "#b88856",
            "belly_hex": "#a97849",
        }
        self._backing_key = ""
        self._belly_key = ""

    def set_section_type(self, section_type: str):
        self._section_type = section_type
        self.update()

    def set_material_colors(self, colors, backing_key="", belly_key=""):
        self._material_colors = dict(colors)
        self._backing_key = backing_key
        self._belly_key = belly_key
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f8f9fa"))

        width_mm, thickness_mm = {
            "Rectangular": (40.0, 14.0),
            "Elliptical": (40.0, 14.0),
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

        belly_color = QColor(self._material_colors["belly_hex"])
        back_color = QColor(self._material_colors["back_hex"])
        painter.setPen(QPen(QColor("#5d4037"), 1.7))
        if self._material_colors.get("two_tone", False):
            painter.setBrush(QBrush(belly_color))
        else:
            wood_gradient = QLinearGradient(0.0, top, 0.0, bottom)
            wood_gradient.setColorAt(0.0, back_color)
            wood_gradient.setColorAt(1.0, belly_color)
            painter.setBrush(QBrush(wood_gradient))

        if self._section_type == "Elliptical":
            path = QPainterPath()
            path.addEllipse(rect)
            painter.drawPath(path)
        elif self._section_type == "Stadium (Plains Elliptical-Flat)":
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
        else:
            fillet_radius = scale * 0.002
            path = QPainterPath()
            path.addRoundedRect(rect, fillet_radius, fillet_radius)
            painter.drawPath(path)

        painter.save()
        painter.setClipPath(path)
        if self._material_colors.get("two_tone", False):
            back_height = shape_height * 0.30
            painter.fillRect(
                QRectF(left, top, shape_width, back_height),
                QBrush(back_color),
            )
            painter.setPen(QPen(QColor("#9c8060"), 1.0))
            painter.drawLine(
                QPointF(left, top + back_height),
                QPointF(right, top + back_height),
            )
        if "horn" in self._belly_key.lower():
            painter.fillRect(
                QRectF(left, bottom - shape_height * 0.13, shape_width, shape_height * 0.13),
                QBrush(QColor("#262629")),
            )
        backing_color = {
            "Rawhide Backing": QColor("#b78c67"),
            "Sinew Backing": QColor("#ead9b8"),
            "Unidirectional Fiberglass (1.0 mm Strip)": QColor("#d4b483"),
        }.get(self._backing_key)
        if backing_color is not None:
            painter.fillRect(
                QRectF(left, top, shape_width, shape_height * 0.08),
                QBrush(backing_color),
            )
        if self._belly_key == "Unidirectional Fiberglass (1.0 mm Strip)":
            fiberglass_belly_color = QColor("#d4b483")
            fiberglass_belly_color.setAlpha(190)
            painter.fillRect(
                QRectF(left, bottom - shape_height * 0.08, shape_width, shape_height * 0.08),
                QBrush(fiberglass_belly_color),
            )
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#5d4037"), 1.7))
        painter.drawPath(path)
        if self._section_type == "Stadium (Plains Elliptical-Flat)":
            painter.setPen(QPen(QColor("#8d7b73"), 0.8, Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(left + shape_height / 2.0, top), QPointF(left + shape_height / 2.0, bottom))
            painter.drawLine(QPointF(right - shape_height / 2.0, top), QPointF(right - shape_height / 2.0, bottom))
        elif self._section_type == "D-Section (Longbow)":
            painter.setPen(QPen(QColor("#8d7b73"), 0.8, Qt.PenStyle.DotLine))
            painter.drawLine(
                QPointF(left, bottom - shape_width / 2.0),
                QPointF(right, bottom - shape_width / 2.0),
            )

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
            "Rectangular": (
                "Iₓ = W·T³/12\n"
                "W = width  |  T = thickness"
            ),
            "Elliptical": (
                "Iₓ = π·W·T³/64\n"
                "W = full width  |  T = full thickness"
            ),
            "Stadium (Plains Elliptical-Flat)": (
                "R = T/2; W = (W - T) + 2R\n"
                "W = full width  |  T = total thickness"
            ),
            "D-Section (Longbow)": (
                "R = W/2; web = T - R\n"
                "W = flat-back width  |  T = total depth"
            ),
            "Filleted Rectangle (Flatbow/Recurve)": (
                "r = 2 mm; section = W x T\n"
                "W = outside width  |  T = total thickness"
            ),
        }.get(
            self._section_type,
            "r = 2 mm; section = W x T\nW = outside width  |  T = total thickness",
        )
        painter.setPen(QPen(QColor("#546e7a")))
        painter.drawText(
            QRectF(4.0, 159.0, self.width() - 8.0, 34.0),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            caption,
        )
        painter.end()


class _SavedBowStretchCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(250, 140)
        self._model = None
        self._xs = []
        self._ys = []
        self._draw_y_m = 0.0

    def set_shape(self, model, xs, ys, draw_y_m):
        self._model = model
        self._xs = xs
        self._ys = ys
        self._draw_y_m = draw_y_m
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(event.rect())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f8f9fa"))
        if not self._model or not self._xs or not self._ys:
            painter.setPen(QPen(QColor("#546e7a")))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Select a saved bow")
            painter.end()
            return

        model = self._model
        stations = model["stations"]
        half_len = model["half_length_m"]
        colors = model.get("material_colors", {})
        back_color = QColor(colors.get("back_hex", "#b88856"))
        belly_color = QColor(colors.get("belly_hex", "#a97849"))
        backing = model.get("backing_key", "")
        belly = model.get("belly_key", "")
        back_overlay = {
            "Rawhide Backing": QColor("#b78c67"),
            "Sinew Backing": QColor("#ead9b8"),
            "Unidirectional Fiberglass (1.0 mm Strip)": QColor("#d4b483"),
        }.get(backing, back_color)
        fiberglass_belly = (
            belly == "Unidirectional Fiberglass (1.0 mm Strip)"
        )
        horn_color = QColor("#262629") if "horn" in belly.lower() else belly_color

        margin_top = 24.0
        margin_bottom = 8.0
        scale = min(
            (self.height() - margin_top - margin_bottom) / (2.0 * half_len),
            (self.width() - 34.0) / max(0.7, self._draw_y_m + 0.25),
        )
        center_x = self.width() * 0.36
        center_y = self.height() / 2.0 + 5.0
        upper_points = []
        lower_points = []
        for x_m, y_m in zip(self._xs, self._ys):
            upper_points.append(
                QPointF(center_x + y_m * scale, center_y - x_m * scale)
            )
            lower_points.append(
                QPointF(center_x + y_m * scale, center_y + x_m * scale)
            )

        painter.setPen(QPen(QColor("#cfd8dc"), 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(
            QPointF(center_x, margin_top),
            QPointF(center_x, self.height() - margin_bottom),
        )
        for points in (upper_points, lower_points):
            for index in range(len(points) - 1):
                station = stations[min(index, len(stations) - 1)]
                wood_width = max(3.0, station["thickness_m"] * scale * 2.0)
                painter.setPen(QPen(belly_color, wood_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(points[index], points[index + 1])
                if colors.get("two_tone", False):
                    painter.setPen(QPen(back_color, max(1.5, wood_width * 0.28)))
                    painter.drawLine(points[index], points[index + 1])
                if backing != "None (Self-Bow)":
                    painter.setPen(QPen(back_overlay, max(1.5, wood_width * 0.18)))
                    painter.drawLine(points[index], points[index + 1])
                if station.get("has_horn", False):
                    painter.setPen(QPen(horn_color, max(1.5, wood_width * 0.2)))
                    painter.drawLine(points[index], points[index + 1])
                if fiberglass_belly and station.get("has_fiberglass_belly", False):
                    painter.setPen(
                        QPen(QColor("#d4b483"), max(1.5, wood_width * 0.18))
                    )
                    painter.drawLine(points[index], points[index + 1])

        tip_x = self._xs[-1]
        tip_y = self._ys[-1]
        upper_tip = QPointF(center_x + tip_y * scale, center_y - tip_x * scale)
        lower_tip = QPointF(center_x + tip_y * scale, center_y + tip_x * scale)
        nock = QPointF(center_x + self._draw_y_m * scale, center_y)
        painter.setPen(QPen(QColor("#4e342e"), 1.6))
        painter.drawLine(upper_tip, nock)
        painter.drawLine(nock, lower_tip)

        grip_half = max(8.0, model.get("riser_length_cm", 0.0) / 200.0 * scale)
        grip_width = max(7.0, stations[0]["thickness_m"] * scale * 1.5)
        grip_rect = QRectF(
            center_x - grip_width / 2.0,
            center_y - grip_half,
            grip_width,
            2.0 * grip_half,
        )
        painter.setPen(QPen(QColor("#5d4037"), 1.0))
        painter.setBrush(QBrush(belly_color))
        painter.drawRoundedRect(grip_rect, 3.0, 3.0)
        painter.end()


class SavedBowStretchPreview(QWidget):
    """Full-draw preview for a saved bow record."""

    def __init__(self, bow_record=None, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(300)
        self._bow_record = None
        self._bow_model = None
        self._full_draw_state = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.canvas = _SavedBowStretchCanvas()
        self.canvas.setMinimumHeight(220)
        layout.addWidget(self.canvas, 1)
        self.caption_label = QLabel("Select a saved bow")
        self.caption_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption_label.setWordWrap(True)
        layout.addWidget(self.caption_label)
        if bow_record is not None:
            self.set_bow_record(bow_record)

    def set_bow_record(self, bow_record):
        if bow_record == self._bow_record:
            return
        self._bow_record = dict(bow_record) if bow_record is not None else None
        self._bow_model = None
        self._full_draw_state = None
        if bow_record is None:
            self.caption_label.setText("Select a saved bow")
            self.canvas.set_shape(None, [], [], 0.0)
            return

        try:
            style_key = bow_record["style_key"]
            material_key = bow_record["material_key"]
            backing_key = bow_record["backing_key"]
            brace_height_cm = float(bow_record["brace_height_cm"])
            draw_length_inches = float(bow_record["draw_length_inches"])
            bow_model = build_bow_from_10cm_stations(
                style_key=style_key,
                material_key=material_key,
                backing_key=backing_key,
                ntn_length_cm=float(bow_record["ntn_length_cm"]),
                riser_length_cm=float(bow_record.get("riser_length_cm", 0.0)),
                user_stations=bow_record["user_stations"],
                recurve_len_cm=float(bow_record.get("recurve_len_cm", 0.0)),
                recurve_angle_deg=float(bow_record.get("recurve_angle_deg", 0.0)),
                belly_key=bow_record.get("belly_key", "None (Wood Belly)"),
                off_center_mm=float(bow_record.get("off_center_mm", 0.0)),
            )
            from test_bow_engine import simulate_full_draw_curve_fiber

            simulation = simulate_full_draw_curve_fiber(
                bow_model=bow_model,
                brace_height_cm=brace_height_cm,
                max_draw_inches=draw_length_inches,
                arrow_mass_g=30.0,
                num_draw_steps=12,
            )
            self._bow_model = bow_model
            self._full_draw_state = simulation["full_draw_state"]
            self.canvas.set_shape(
                self._bow_model,
                self._full_draw_state["xs_m"],
                self._full_draw_state["ys_m"],
                self._full_draw_state["draw_y_m"],
            )
            self.caption_label.setText(
                f'{bow_record["name"]} | '
                f'{float(bow_record.get("draw_weight_lbs", 0.0)):.1f} lbs | '
                f'Brace {brace_height_cm:.1f} cm | '
                f'Draw {draw_length_inches:.1f}"'
            )
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            self.caption_label.setText(f"Could not preview saved bow: {exc}")
            self.canvas.set_shape(None, [], [], 0.0)


class BowGeometryWindow(QWidget):
    """Interactive PySide6 window for configuring bow style, wood, riser, side recurve, and 10-cm stations."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bow Builder & Tuning")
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
        self._standard_riser_label = form.labelForField(self.riser_spin)
        self._standard_recurve_length_label = form.labelForField(
            self.recurve_len_spin
        )
        self._standard_recurve_angle_label = form.labelForField(
            self.recurve_angle_spin
        )
        setup_group.setLayout(form)

        stations_group = QGroupBox("Limb Stations (From Riser / Center to Tip)")
        self.stations_group = stations_group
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
        self.tillering_window.reset_draw_to_brace()
        self.tillering_window.show()
        self.tillering_window.raise_()
        self.tillering_window.activateWindow()

    def _on_style_changed(self, style_key: str):
        style = BOW_STYLES[style_key]
        section_type = style["section_type"]
        self.section_label.setText(f"<b>{section_type}</b>")
        has_riser = style["has_riser"]
        self.riser_offset_spin.setEnabled(has_riser)
        self.auto_handle_offcenter_label.setVisible(not has_riser)
        self.riser_offset_spin.blockSignals(True)
        self.riser_offset_spin.setValue(
            4.0 if style_key == "Flatbow" else 2.0
        )
        self.riser_offset_spin.blockSignals(False)
        self.cross_section_canvas.set_section_type(section_type)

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
        if self.tillering_window is not None:
            self.tillering_window.start_new_bow_design()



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

        dialog = QDialog(self)
        dialog.setWindowTitle("Load Saved Bow")
        dialog.setMinimumSize(780, 470)
        dialog_layout = QVBoxLayout(dialog)
        choices_layout = QHBoxLayout()
        bow_list = QListWidget()
        bow_list.addItems([str(record["name"]) for record in valid_records])
        bow_preview = SavedBowStretchPreview()
        choices_layout.addWidget(bow_list, 1)
        choices_layout.addWidget(bow_preview, 2)
        dialog_layout.addLayout(choices_layout, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Open
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)
        bow_list.currentRowChanged.connect(
            lambda row: bow_preview.set_bow_record(
                valid_records[row] if 0 <= row < len(valid_records) else None
            )
        )
        bow_list.itemDoubleClicked.connect(lambda _item: dialog.accept())
        bow_list.setCurrentRow(0)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected_row = bow_list.currentRow()
        if not 0 <= selected_row < len(valid_records):
            return
        self.load_saved_bow_record(valid_records[selected_row])

    def load_saved_bow_record(self, record, edit_mode=False):
        if (
            not isinstance(record, dict)
            or record.get("style_key") not in BOW_STYLES
            or not isinstance(record.get("user_stations"), list)
        ):
            raise ValueError("The saved bow record has invalid geometry.")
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

        valid_station_records = [
            station
            for station in record["user_stations"]
            if isinstance(station, dict)
            and {"s_cm", "width_mm", "thickness_mm"} <= station.keys()
        ]
        normalized_stations = with_comanche_five_cm_station(
            record["style_key"], valid_station_records
        )
        station_records = {
            round(float(station["s_cm"]), 2): station
            for station in normalized_stations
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
        if self.tillering_window is not None and edit_mode:
            self.tillering_window.prepare_saved_bow_for_edit(record)
        elif self.tillering_window is not None:
            self.tillering_window.start_new_bow_design()

    def _rebuild_station_table(self):
        style_key = self.style_combo.currentText()
        style = BOW_STYLES[style_key]
        ntn_cm = self.ntn_spin.value()
        riser_cm = self.riser_spin.value() if style["has_riser"] else 0.0
        has_riser = style["has_riser"]
        if has_riser and riser_cm >= ntn_cm - 20.0:
            riser_cm = max(10.0, ntn_cm - 20.0)
            riser_spin = self.riser_spin
            riser_spin.blockSignals(True)
            riser_spin.setValue(riser_cm)
            riser_spin.blockSignals(False)

        positions = generate_station_positions_cm(
            ntn_cm,
            riser_cm,
            step_cm=10.0,
            style_key=style_key,
        )
        self.stations_group.setTitle(
            "Limb Stations Every 5 cm at Handle, Then 10 cm"
            if style_key == "Short Plains (Comanche)"
            else "Limb Stations Every 10 cm"
        )
        self.station_hint_label.setText(
            f"Half-bow length: {ntn_cm/2.0:.1f} cm | "
            + (
                f"Rigid riser ends at s = {riser_cm/2.0:.1f} cm"
                if has_riser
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
        from experiment_engine import compute_refined_bow_mass_g
        self.current_bow_model["total_bow_mass_g"] = compute_refined_bow_mass_g(
            self.current_bow_model
        )
        self.cross_section_canvas.set_material_colors(
            mat["colors"],
            backing_key=backing_key,
            belly_key=belly_key,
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