"""
test_fiber_bow.py
Standalone prototype of a Fiber-Section & Virtual-Work (Elastica + Strain Energy)
bow physics model. Run directly to inspect draw weights (lbs), stored energy (J),
and belly/back fiber strains on real bow dimensions before integrating into the app.
"""

import math
from bow_geometry import (
    build_bow_from_10cm_stations,
    generate_station_positions_cm,
    local_section_width,
)
from bow_material import BOW_BACKINGS, BOW_BELLY_LAMINATES, get_bow_material

N_TO_LBS = 0.224808943
M_TO_IN = 39.3700787
HEAT_TREATED_COMPRESSION_MODULUS_MULTIPLIER = 1.10
HEAT_TREATED_COMPRESSION_YIELD_MULTIPLIER = 1.10


def fiber_section_strain_energy_and_stress(
    delta_kappa: float,
    e_eff_pa: float,
    c_back: float,
    c_belly: float,
    tensile_ultimate_pa: float,
    compression_yield_pa: float,
    mor_pa: float,
    width_m: float,
    thickness_m: float,
    profile: str,
    num_fibers: int = 24,
    compression_modulus_pa: float | None = None,
    neutral_axis_from_back_m: float | None = None,
    back_outer_distance_m: float | None = None,
    belly_outer_distance_m: float | None = None,
    back_face_modulus_pa: float | None = None,
    back_face_tensile_ultimate_pa: float | None = None,
    belly_face_modulus_pa: float | None = None,
    belly_face_compression_ultimate_pa: float | None = None,
    compression_ultimate_pa: float | None = None,
) -> dict:
    """
    Discretize the cross-section thickness into `num_fibers` layers from back (-c_back)
    to belly (+c_belly), weighting each fiber by its local section width. Compute
    exact fiber strain eps = y * delta_kappa,
    elasto-plastic belly compression stress (Ramberg-Osgood plateau),
    elastic strain energy density [J/m], and bending moment [N*m].
    """
    dk = abs(delta_kappa)
    e_comp_pa = (
        e_eff_pa if compression_modulus_pa is None else compression_modulus_pa
    )
    if not math.isfinite(e_comp_pa) or e_comp_pa <= 0.0:
        raise ValueError("Compression modulus must be a positive finite value.")

    if dk < 1e-9:
        return {
            "energy_per_m_j": 0.0,
            "moment_nm": 0.0,
            "belly_strain_pct": 0.0,
            "back_strain_pct": 0.0,
            "failure_ratio": 0.0,
            "failure_mode": "Safe",
        }

    # סף קריסה בבטן בכפיפה (מעוות קריטי בעץ אלסטי לפני Chrysals ממשיים)
    eps_c_yield = compression_yield_pa / e_comp_pa
    compression_failure_stress_pa = (
        1.15 * mor_pa
        if compression_ultimate_pa is None
        else compression_ultimate_pa
    )
    eps_c_crush = compression_failure_stress_pa / e_comp_pa
    eps_t_break = tensile_ultimate_pa / e_eff_pa
    neutral_axis_from_back = (
        c_back if neutral_axis_from_back_m is None else neutral_axis_from_back_m
    )

    energy_per_m = 0.0
    moment_nm = 0.0
    total_area = 0.0
    plastic_area = 0.0

    for j in range(num_fibers):
        dy = max(1e-6, float(thickness_m)) / num_fibers
        y_from_back = (j + 0.5) * dy
        # y נמדד מהציר הניטרלי: שלילי בגב (מתיחה), חיובי בבטן (לחיצה)
        y = y_from_back - neutral_axis_from_back
        da = local_section_width(y_from_back, width_m, thickness_m, profile) * dy
        total_area += da
        eps = y * dk
        sig_lin = e_comp_pa * eps
        if sig_lin > compression_yield_pa:
            plastic_area += da

        if eps < 0.0:
            # סיב בגב (מתיחה אלסטית ליניארית)
            eps_t = abs(eps)
            sigma = e_eff_pa * eps_t
            u_dens = 0.5 * sigma * eps_t
            moment_nm += sigma * abs(y) * da
            energy_per_m += u_dens * da
        else:
            # סיב בבטן (לחיצה: ליניארי עד yield ואז מישור אלסטי-פלסטי ריאליסטי בעץ)
            if eps <= eps_c_yield:
                sigma = sig_lin
                u_dens = 0.5 * sigma * eps
            else:
                # התעגלות הדרגתית (Nonlinear wood compression behavior)
                over_eps = eps - eps_c_yield
                plastic_slope = 0.28 * e_comp_pa
                sigma = compression_yield_pa + plastic_slope * over_eps
                u_dens = (
                    0.5 * compression_yield_pa * eps_c_yield
                    + compression_yield_pa * over_eps
                    + 0.5 * plastic_slope * (over_eps**2)
                )
            moment_nm += sigma * y * da
            energy_per_m += u_dens * da

    plastic_ratio = plastic_area / max(total_area, 1e-12)
    if not math.isfinite(plastic_ratio) or not 0.0 <= plastic_ratio <= 1.0:
        raise ValueError("Plastic fiber area ratio must be between 0 and 1.")
    belly_core_distance = (
        c_belly
        if neutral_axis_from_back_m is None
        else thickness_m - neutral_axis_from_back
    )
    belly_eps = belly_core_distance * dk
    back_eps = neutral_axis_from_back * dk

    belly_ratio = belly_eps / eps_c_crush
    back_ratio = back_eps / eps_t_break
    if belly_face_modulus_pa is not None:
        outer_belly_distance = (
            belly_core_distance
            if belly_outer_distance_m is None
            else belly_outer_distance_m
        )
        belly_ratio = (
            outer_belly_distance * dk
            / (
                belly_face_compression_ultimate_pa
                / belly_face_modulus_pa
            )
        )
    if back_face_modulus_pa is not None:
        outer_back_distance = (
            neutral_axis_from_back
            if back_outer_distance_m is None
            else back_outer_distance_m
        )
        back_ratio = (
            outer_back_distance * dk
            / (back_face_tensile_ultimate_pa / back_face_modulus_pa)
        )
    failure_ratio = max(belly_ratio, back_ratio)

    mode = (
        "Belly Compression (Chrysals)"
        if belly_ratio >= back_ratio
        else "Back Tension (Splinter/Break)"
    )

    return {
        "energy_per_m_j": energy_per_m,
        "moment_nm": moment_nm,
        "belly_strain_pct": belly_eps * 100.0,
        "back_strain_pct": back_eps * 100.0,
        "failure_ratio": failure_ratio,
        "failure_mode": mode if failure_ratio >= 0.85 else "Safe",
    }


def solve_bow_fiber_virtual_work(
    bow_model: dict,
    brace_height_cm: float,
    target_draw_inches: float,
    num_steps: int = 24,
    heat_treated_belly: bool = False,
) -> list[dict]:
    """
    Solve the bow draw curve by prescribing smooth normalized curvature shapes
    proportional to local compliance 1 / EI(s) (exact first-order cantilever /
    elliptical tiller law) and computing exact draw force via Virtual Work:
        F_draw(y) = d(U_total) / dy
    """
    stations = bow_model["stations"]
    mat = get_bow_material(bow_model["material_key"])
    backing = BOW_BACKINGS[bow_model["backing_key"]]
    belly_laminate = BOW_BELLY_LAMINATES[
        bow_model.get("belly_key", "None (Wood Belly)")
    ]

    e_eff = mat.get("E_tension_pa", mat["youngs_modulus_pa"]) * backing[
        "stiffness_multiplier"
    ]
    compression_modulus_multiplier = (
        HEAT_TREATED_COMPRESSION_MODULUS_MULTIPLIER
        if heat_treated_belly
        else 1.0
    )
    compression_yield_multiplier = (
        HEAT_TREATED_COMPRESSION_YIELD_MULTIPLIER
        if heat_treated_belly
        else 1.0
    )
    e_comp_base = (
        mat.get("E_compression_pa", e_eff)
        if bow_model["material_key"] == "Unidirectional Fiberglass"
        else e_eff
    )
    e_comp_eff = e_comp_base * compression_modulus_multiplier
    sigma_c_yield = (
        mat["compression_yield_pa"]
        * backing["compression_multiplier"]
        * compression_yield_multiplier
    )
    mor_pa = mat["mor_pa"] * backing["compression_multiplier"]
    sigma_t_ult = mat["tensile_ultimate_pa"] * backing["tensile_multiplier"]
    fiberglass = get_bow_material("Unidirectional Fiberglass")
    compression_ultimate_pa = mat.get("compression_ultimate_pa")

    half_len_m = bow_model["half_length_m"]
    brace_y_m = brace_height_cm / 100.0
    max_draw_m = target_draw_inches * 0.0254

    # פרופיל כפיפה יחסי לפי זרוע מומנט (L/2 - s) חלקי קשיחות מקומית EI(s)
    # שנותן בדיוק את צורת הטילר הטבעית של הקשת לפי עובי ורוחב בכל תחנה!
    raw_weights = []
    for st in stations:
        if st["is_rigid"]:
            raw_weights.append(0.0)
        else:
            lever = max(0.02, half_len_m - st["s_m"])
            raw_weights.append(lever / st["ei_nm2"])

    def integrate_shape(
        curv_weights: list[float],
        curv_scale: float,
    ) -> tuple[float, float, list[float], list[float], list[float], list[float]]:
        xs = [0.0]
        ys = [0.0]
        thetas = [0.0]
        dks = []
        th = 0.0
        for st, weight in zip(stations, curv_weights):
            ds = st["ds_m"]
            dk = curv_scale * weight
            dks.append(dk)
            k_tot = -st["kappa0_inv_m"] + dk
            th_next = min(math.radians(82.0), th + k_tot * ds)
            th_mid = 0.5 * (th + th_next)
            xs.append(xs[-1] + ds * math.cos(th_mid))
            ys.append(ys[-1] + ds * math.sin(th_mid))
            thetas.append(th_next)
            th = th_next
        return xs[-1], ys[-1], xs, ys, dks, thetas

    def shape_for_scale(
        curv_scale: float,
    ) -> tuple[float, float, list[float], list[float], list[float], list[float]]:
        _, _, xs_pass1, _, _, _ = integrate_shape(raw_weights, curv_scale)
        tip_x_pass1 = xs_pass1[-1]

        deformed_weights = []
        for i, st in enumerate(stations):
            if st["is_rigid"]:
                deformed_weights.append(0.0)
                continue
            x_mid_pass1 = 0.5 * (xs_pass1[i] + xs_pass1[i + 1])
            lever_deformed = max(0.015, tip_x_pass1 - x_mid_pass1)
            deformed_weights.append(lever_deformed / st["ei_nm2"])

        initial_bend_weight = sum(
            weight * st["ds_m"] for st, weight in zip(stations, raw_weights)
        )
        deformed_bend_weight = sum(
            weight * st["ds_m"]
            for st, weight in zip(stations, deformed_weights)
        )
        normalization = (
            initial_bend_weight / deformed_bend_weight
            if deformed_bend_weight > 1e-12
            else 1.0
        )
        normalized_weights = [weight * normalization for weight in deformed_weights]
        return integrate_shape(normalized_weights, curv_scale)

    # כיול אורך חצי המיתר הקבוע ב-Brace Height (tip_y == brace_y_m)
    s_low, s_high = 0.0, 8000.0
    for _ in range(35):
        s_mid = 0.5 * (s_low + s_high)
        _, tip_y, _, _, _, _ = shape_for_scale(s_mid)
        if tip_y < brace_y_m:
            s_low = s_mid
        else:
            s_high = s_mid

    brace_scale = 0.5 * (s_low + s_high)
    tip_x_brace, tip_y_brace, _, _, _, _ = shape_for_scale(brace_scale)
    half_string_len_m = tip_x_brace

    def evaluate_at_scale(curv_scale: float) -> dict:
        tip_x, tip_y, xs, ys, dks, thetas = shape_for_scale(curv_scale)
        # מיקום ה-Nock על המיתר הקבוע: (tip_x)^2 + (y_nock - tip_y)^2 = half_string_len^2
        rem_sq = half_string_len_m**2 - tip_x**2
        dy_str = math.sqrt(max(0.0, rem_sq))
        y_nock = tip_y + dy_str

        total_energy_j = 0.0
        max_fail_ratio = 0.0
        max_compression_ratio = 0.0
        max_tension_ratio = 0.0
        crit_s_cm = 0.0
        crit_mode = "Safe"
        station_stresses = []

        for st, dk in zip(stations, dks):
            station_belly_multiplier = (
                belly_laminate["compression_multiplier"]
                if st.get("has_horn", False)
                else 1.0
            )
            station_sigma_c_yield = sigma_c_yield * station_belly_multiplier
            station_mor_pa = mor_pa * station_belly_multiplier
            has_fiberglass_back = st.get("has_fiberglass_back", False)
            has_fiberglass_belly = st.get("has_fiberglass_belly", False)
            core_thickness_m = st.get("core_thickness_m", st["thickness_m"])
            neutral_axis_from_back_m = st.get(
                "neutral_axis_from_core_back_m", st["c_back_m"]
            )
            res = fiber_section_strain_energy_and_stress(
                delta_kappa=dk,
                e_eff_pa=e_eff,
                c_back=st.get("core_c_back_m", st["c_back_m"]),
                c_belly=st.get("core_c_belly_m", st["c_belly_m"]),
                tensile_ultimate_pa=sigma_t_ult,
                compression_yield_pa=station_sigma_c_yield,
                mor_pa=station_mor_pa,
                width_m=st["width_m"],
                thickness_m=core_thickness_m,
                profile=bow_model["section_type"],
                compression_modulus_pa=e_comp_eff,
                neutral_axis_from_back_m=neutral_axis_from_back_m,
                back_outer_distance_m=st["c_back_m"],
                belly_outer_distance_m=st["c_belly_m"],
                back_face_modulus_pa=(
                    fiberglass["E_tension_pa"] if has_fiberglass_back else None
                ),
                back_face_tensile_ultimate_pa=(
                    fiberglass["tensile_ultimate_pa"]
                    if has_fiberglass_back
                    else None
                ),
                belly_face_modulus_pa=(
                    fiberglass["E_compression_pa"] if has_fiberglass_belly else None
                ),
                belly_face_compression_ultimate_pa=(
                    fiberglass["compression_ultimate_pa"]
                    if has_fiberglass_belly
                    else None
                ),
                compression_ultimate_pa=compression_ultimate_pa,
            )
            # שתי זרועות סימטריות
            total_energy_j += 2.0 * res["energy_per_m_j"] * st["ds_m"]

            core_back_distance = neutral_axis_from_back_m
            core_belly_distance = core_thickness_m - neutral_axis_from_back_m
            belly_distance = (
                st["c_belly_m"] if has_fiberglass_belly else core_belly_distance
            )
            back_distance = (
                st["c_back_m"] if has_fiberglass_back else core_back_distance
            )
            belly_strain = belly_distance * abs(dk)
            back_strain = back_distance * abs(dk)
            eps_c_yield = station_sigma_c_yield / e_comp_eff
            if has_fiberglass_belly:
                belly_stress_pa = fiberglass["E_compression_pa"] * belly_strain
            elif belly_strain <= eps_c_yield:
                belly_stress_pa = e_comp_eff * belly_strain
            else:
                belly_stress_pa = station_sigma_c_yield + 0.28 * e_comp_eff * (
                    belly_strain - eps_c_yield
                )
            back_stress_pa = (
                fiberglass["E_tension_pa"] * back_strain
                if has_fiberglass_back
                else e_eff * back_strain
            )
            comp_failure_stress_pa = (
                compression_ultimate_pa
                if compression_ultimate_pa is not None
                else 1.15 * station_mor_pa
            )
            comp_ratio = (
                belly_strain
                / max(
                    fiberglass["compression_ultimate_pa"]
                    / fiberglass["E_compression_pa"],
                    1e-12,
                )
                if has_fiberglass_belly
                else belly_strain
                / max(comp_failure_stress_pa / e_comp_eff, 1e-12)
            )
            tens_ratio = (
                back_strain
                / max(
                    fiberglass["tensile_ultimate_pa"]
                    / fiberglass["E_tension_pa"],
                    1e-12,
                )
                if has_fiberglass_back
                else back_strain / max(sigma_t_ult / e_eff, 1e-12)
            )
            station_stresses.append(
                {
                    "s_cm": st["s_cm"],
                    "belly_comp_mpa": belly_stress_pa / 1e6,
                    "back_tens_mpa": back_stress_pa / 1e6,
                    "comp_ratio": comp_ratio,
                    "tens_ratio": tens_ratio,
                    "peak_ratio": res["failure_ratio"],
                }
            )

            # התעלמות מ-2.5 ס"מ קצה חריץ המיתר
            if not st["is_rigid"] and st["s_m"] <= half_len_m - 0.025:
                max_compression_ratio = max(max_compression_ratio, comp_ratio)
                max_tension_ratio = max(max_tension_ratio, tens_ratio)
                if res["failure_ratio"] > max_fail_ratio:
                    max_fail_ratio = res["failure_ratio"]
                    crit_s_cm = st["s_cm"]
                    crit_mode = res["failure_mode"]

        return {
            "scale": curv_scale,
            "draw_y_m": y_nock,
            "draw_inches": y_nock * M_TO_IN,
            "stored_energy_j": total_energy_j,
            "xs_m": xs,
            "ys_m": ys,
            "thetas_rad": thetas,
            "delta_curvatures": dks,
            "station_stresses": station_stresses,
            "string_angle_deg": math.degrees(
                math.atan2(max(0.02, tip_x), max(0.005, y_nock - tip_y))
            ),
            "max_stress_ratio": max_fail_ratio,
            "max_compression_ratio": max_compression_ratio,
            "max_tension_ratio": max_tension_ratio,
            "max_stress_pct": max_fail_ratio * 100.0,
            "critical_station_cm": crit_s_cm,
            "critical_mode": crit_mode,
        }

    # סריקת עקומת המשיכה וחישוב כוח דרך נגזרת האנרגיה F = dU / dy
    # מציאת scale מקסימלי שמגיע ל-target_draw_inches
    hi = brace_scale + 10.0
    while evaluate_at_scale(hi)["draw_y_m"] < max_draw_m and hi < 60000.0:
        hi *= 1.35

    states = []
    for k in range(num_steps + 1):
        sc = brace_scale + (k / num_steps) * (hi - brace_scale)
        st_data = evaluate_at_scale(sc)
        # נגזרת מרכזית dU/dy לקבלת הכוח המדויק בניוטון ובפאונד
        dsc = max(0.5, sc * 0.002)
        s_minus = evaluate_at_scale(max(0.0, sc - dsc))
        s_plus = evaluate_at_scale(sc + dsc)
        dy_diff = s_plus["draw_y_m"] - s_minus["draw_y_m"]
        du_diff = s_plus["stored_energy_j"] - s_minus["stored_energy_j"]

        f_n = (du_diff / dy_diff) if (k > 0 and dy_diff > 1e-6) else 0.0
        st_data["draw_force_n"] = max(0.0, f_n)
        st_data["draw_force_lbs"] = max(0.0, f_n * N_TO_LBS)
        states.append(st_data)

    return states


def simulate_full_draw_curve_fiber(
    bow_model: dict,
    brace_height_cm: float,
    max_draw_inches: float,
    arrow_mass_g: float = 30.0,
    num_draw_steps: int = 24,
    heat_treated_belly: bool = False,
) -> dict:
    """Run the fiber virtual-work model and return tillering-compatible metrics."""
    brace_draw_inches = brace_height_cm / 2.54
    target_draw_inches = max(max_draw_inches, brace_draw_inches + 0.01)
    states = solve_bow_fiber_virtual_work(
        bow_model=bow_model,
        brace_height_cm=brace_height_cm,
        target_draw_inches=target_draw_inches,
        num_steps=max(1, num_draw_steps),
        heat_treated_belly=heat_treated_belly,
    )
    target_draw_y_m = target_draw_inches * 0.0254
    brace_state = states[0]

    def interpolate_value(first, second, fraction):
        if isinstance(first, dict) and isinstance(second, dict):
            return {
                key: interpolate_value(first[key], second[key], fraction)
                for key in first
            }
        if isinstance(first, list) and isinstance(second, list):
            return [
                interpolate_value(a, b, fraction)
                for a, b in zip(first, second)
            ]
        if isinstance(first, (int, float)) and isinstance(second, (int, float)):
            return first + (second - first) * fraction
        return first

    draw_curve = [brace_state]
    full_draw_state = None
    for state in states[1:]:
        if state["draw_y_m"] < target_draw_y_m:
            draw_curve.append(state)
            continue

        previous = draw_curve[-1]
        span = state["draw_y_m"] - previous["draw_y_m"]
        if span <= 0.0:
            raise RuntimeError("Fiber solver returned a non-increasing draw curve.")
        fraction = (target_draw_y_m - previous["draw_y_m"]) / span
        full_draw_state = interpolate_value(previous, state, fraction)
        full_draw_state["draw_y_m"] = target_draw_y_m
        full_draw_state["draw_inches"] = target_draw_inches
        draw_curve.append(full_draw_state)
        break

    if full_draw_state is None:
        if states[-1]["draw_y_m"] + 1e-9 < target_draw_y_m:
            raise RuntimeError("Fiber solver did not reach the requested draw length.")
        full_draw_state = states[-1]
        draw_curve.append(full_draw_state)

    stored_energy_j = full_draw_state["stored_energy_j"]
    stations = bow_model["stations"]
    half_length_m = bow_model["half_length_m"]
    delta_nock_y_m = max(
        1e-4, full_draw_state["draw_y_m"] - brace_state["draw_y_m"]
    )

    def interpolate_node(values: list[float], position_m: float) -> float:
        node_position = position_m / half_length_m * (len(values) - 1)
        lower = min(int(node_position), len(values) - 2)
        fraction = node_position - lower
        return values[lower] + (values[lower + 1] - values[lower]) * fraction

    virtual_limb_mass_kg = 0.0
    sample_count = 120
    sample_ds_m = half_length_m / sample_count
    for sample_index in range(sample_count):
        position_m = (sample_index + 0.5) * sample_ds_m
        dx = interpolate_node(full_draw_state["xs_m"], position_m) - interpolate_node(
            brace_state["xs_m"], position_m
        )
        dy = interpolate_node(full_draw_state["ys_m"], position_m) - interpolate_node(
            brace_state["ys_m"], position_m
        )
        station_index = min(
            int(position_m / half_length_m * len(stations)), len(stations) - 1
        )
        station = stations[station_index]
        mass_per_length = station["mass_kg"] / station["ds_m"]
        segment_mass_kg = mass_per_length * sample_ds_m
        displacement_ratio = math.hypot(dx, dy) / delta_nock_y_m
        virtual_limb_mass_kg += 2.0 * segment_mass_kg * displacement_ratio**2

    virtual_total_mass_kg = virtual_limb_mass_kg + 0.0025
    arrow_mass_kg = max(0.005, arrow_mass_g / 1000.0)
    material = get_bow_material(bow_model["material_key"])
    dynamic_transfer = arrow_mass_kg / (arrow_mass_kg + virtual_total_mass_kg)
    bow_efficiency = material["elastic_recovery_eff"] * dynamic_transfer
    energy_to_arrow_j = stored_energy_j * bow_efficiency
    predicted_v0_mps = math.sqrt(2.0 * energy_to_arrow_j / arrow_mass_kg)

    working_curvatures = [
        abs(curvature)
        for station, curvature in zip(
            stations, full_draw_state["delta_curvatures"]
        )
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
        "brace_state": brace_state,
        "full_draw_state": full_draw_state,
        "draw_curve": draw_curve,
        "peak_draw_force_lbs": full_draw_state["draw_force_lbs"],
        "stored_energy_j": stored_energy_j,
        "virtual_limb_mass_g": virtual_total_mass_kg * 1000.0,
        "bow_efficiency_pct": bow_efficiency * 100.0,
        "energy_to_arrow_j": energy_to_arrow_j,
        "predicted_v0_mps": predicted_v0_mps,
        "predicted_v0_fps": predicted_v0_mps * 3.28084,
        "tiller_uniformity_pct": tiller_uniformity_pct,
        "max_stress_ratio_pct": full_draw_state["max_stress_ratio"] * 100.0,
        "critical_station_cm": full_draw_state["critical_station_cm"],
        "critical_mode": full_draw_state["critical_mode"],
    }


if __name__ == "__main__":
    # בדיקה 1: קשת תות קומנצ'ית 127 ס"מ (45 מ"מ רוחב, 15.5 מ"מ עובי במרכז)
    pos_comanche = generate_station_positions_cm(127.0, 0.0, step_cm=10.0)
    stations_comanche = []
    for s in pos_comanche:
        u = s / 63.5
        stations_comanche.append(
            {
                "s_cm": s,
                "width_mm": 45.0 - u * (45.0 - 15.0),
                "thickness_mm": 15.5 - u * (15.5 - 11.5),
            }
        )

    bow_mulberry = build_bow_from_10cm_stations(
        style_key="Short Plains (Comanche)",
        material_key="White Mulberry",
        backing_key="None (Self-Bow)",
        ntn_length_cm=127.0,
        riser_length_cm=0.0,
        user_stations=stations_comanche,
    )

    print("=== 127 cm White Mulberry Comanche Bow (Fiber Virtual-Work Model) ===")
    for step in solve_bow_fiber_virtual_work(bow_mulberry, brace_height_cm=12.5, target_draw_inches=24.0, num_steps=10):
        print(
            f"Draw: {step['draw_inches']:5.1f}\" | "
            f"Weight: {step['draw_force_lbs']:5.1f} lbs | "
            f"Energy: {step['stored_energy_j']:5.1f} J | "
            f"Stress: {step['max_stress_pct']:5.1f}% ({step['critical_mode']} at s={step['critical_station_cm']:.1f} cm)"
        )