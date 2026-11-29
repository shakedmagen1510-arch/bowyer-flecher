"""
bow_engine.py
Stabilized nonlinear large-deflection beam solver (continuation Elastica),
exact brace-height string-length calibration, station-by-station belly compression &
back tension stress analysis, Force-Draw energy integration, and Hickman virtual-mass efficiency.
All physics calculations use SI units (N, m, Pa, J, kg, rad).
"""

import math
from bow_material import BOW_BACKINGS, get_bow_material

N_TO_LBS = 0.224808943
M_TO_IN = 39.3700787


def solve_half_bow_for_tip_force(
    stations: list[dict],
    fx_n: float,
    fy_n: float,
    init_xs: list[float] | None = None,
    init_ys: list[float] | None = None,
    init_thetas: list[float] | None = None,
    max_iters: int = 35,
    tol_m: float = 1e-5,
) -> dict:
    """
    Solve the nonlinear equilibrium shape (x(s), y(s), theta(s)) of the half-bow
    under a tip force vector (fx_n, fy_n) at the nock using damped continuation iterations.
    """
    n = len(stations)

    if init_xs is not None and init_ys is not None and init_thetas is not None:
        xs = list(init_xs)
        ys = list(init_ys)
        thetas = list(init_thetas)
    else:
        xs = [0.0] * (n + 1)
        ys = [0.0] * (n + 1)
        thetas = [0.0] * (n + 1)
        for i, st in enumerate(stations):
            ds = st["ds_m"]
            th_rest = -st["theta0_rad"]
            thetas[i + 1] = th_rest
            xs[i + 1] = xs[i] + ds * math.cos(th_rest)
            ys[i + 1] = ys[i] + ds * math.sin(th_rest)

    node_s_m = [0.0]
    for st in stations:
        node_s_m.append(node_s_m[-1] + st["ds_m"])
    half_length_m = node_s_m[-1]
    s_nock_m = max(0.0, half_length_m - 0.015)
    nock_segment = next(
        (
            index
            for index in range(n)
            if node_s_m[index] <= s_nock_m <= node_s_m[index + 1]
        ),
        n - 1,
    )
    nock_fraction = (
        (s_nock_m - node_s_m[nock_segment])
        / stations[nock_segment]["ds_m"]
    )

    curvatures = [0.0] * n
    moments = [0.0] * n
    max_angle_limit = math.radians(88.0)  # מניעת התקפלות לא-פיזיקלית לעיגול סגור
    max_step_angle = math.radians(8.0)

    for _ in range(max_iters):
        x_nock = xs[nock_segment] + nock_fraction * (
            xs[nock_segment + 1] - xs[nock_segment]
        )
        y_nock = ys[nock_segment] + nock_fraction * (
            ys[nock_segment + 1] - ys[nock_segment]
        )

        new_xs = [0.0] * (n + 1)
        new_ys = [0.0] * (n + 1)
        new_thetas = [0.0] * (n + 1)

        th_cur = 0.0
        for i, st in enumerate(stations):
            ds = st["ds_m"]
            x_mid = 0.5 * (xs[i] + xs[i + 1])
            y_mid = 0.5 * (ys[i] + ys[i + 1])

            station_mid_s_m = 0.5 * (
                node_s_m[i] + node_s_m[i + 1]
            )
            if station_mid_s_m > s_nock_m:
                m_i = 0.0
            else:
                dx = x_nock - x_mid
                dy = y_nock - y_mid
                # Positive bending moment flexes the limb back toward the archer.
                m_i = fy_n * dx - fx_n * dy
            moments[i] = m_i

            k_rest = -st["kappa0_inv_m"]
            dk = m_i / st["ei_nm2"]
            max_delta_curvature = max_step_angle / ds
            dk = max(
                -max_delta_curvature,
                min(max_delta_curvature, dk),
            )
            k_new = k_rest + dk
            curvatures[i] = dk

            th_end = max(-max_angle_limit, min(max_angle_limit, th_cur + k_new * ds))
            th_avg = 0.5 * (th_cur + th_end)

            new_xs[i + 1] = new_xs[i] + ds * math.cos(th_avg)
            new_ys[i + 1] = new_ys[i] + ds * math.sin(th_avg)
            new_thetas[i + 1] = th_end
            th_cur = th_end

        err = math.hypot(new_xs[-1] - xs[-1], new_ys[-1] - ys[-1])
        alpha = 0.35
        for j in range(n + 1):
            xs[j] = (1.0 - alpha) * xs[j] + alpha * new_xs[j]
            ys[j] = (1.0 - alpha) * ys[j] + alpha * new_ys[j]
            thetas[j] = (1.0 - alpha) * thetas[j] + alpha * new_thetas[j]

        if err < tol_m:
            break

    return {
        "xs_m": xs,
        "ys_m": ys,
        "thetas_rad": thetas,
        "tip_x_m": xs[-1],
        "tip_y_m": ys[-1],
        "tip_angle_rad": thetas[-1],
        "delta_curvatures": curvatures,
        "moments_nm": moments,
    }


def evaluate_station_stresses(
    bow_model: dict,
    delta_curvatures: list[float],
) -> dict:
    """
    Calculate belly compression stress and back tensile stress at every station,
    compare against material allowable limits, and return per-station stress ratios.
    """
    mat = get_bow_material(bow_model["material_key"])
    backing = BOW_BACKINGS[bow_model["backing_key"]]

    e_eff = mat["youngs_modulus_pa"] * backing["stiffness_multiplier"]
    sigma_c_allow = (
        0.85 * mat["mor_pa"] * backing["compression_multiplier"]
    )
    sigma_t_allow = mat["tensile_ultimate_pa"] * backing["tensile_multiplier"]

    station_results = []
    max_comp_ratio = 0.0
    max_tens_ratio = 0.0
    max_overall_ratio = 0.0
    critical_station_cm = 0.0
    critical_mode = "Safe"

    for st, dk in zip(bow_model["stations"], delta_curvatures):
        if st["is_rigid"]:
            comp_mpa = 0.0
            tens_mpa = 0.0
            comp_ratio = 0.0
            tens_ratio = 0.0
        else:
            dk_abs = abs(dk)
            sigma_belly_pa = e_eff * st["c_belly_m"] * dk_abs
            sigma_back_pa = e_eff * st["c_back_m"] * dk_abs

            comp_mpa = sigma_belly_pa / 1e6
            tens_mpa = sigma_back_pa / 1e6
            comp_ratio = sigma_belly_pa / sigma_c_allow
            tens_ratio = sigma_back_pa / sigma_t_allow

        peak_ratio = max(comp_ratio, tens_ratio)
        outside_reinforced_nock = (
            st["s_m"] <= bow_model["half_length_m"] - 0.030
        )
        if outside_reinforced_nock:
            if comp_ratio > max_comp_ratio:
                max_comp_ratio = comp_ratio
            if tens_ratio > max_tens_ratio:
                max_tens_ratio = tens_ratio
            if peak_ratio > max_overall_ratio:
                max_overall_ratio = peak_ratio
                critical_station_cm = st["s_cm"]
                critical_mode = (
                    "Belly Compression (Chrysals/Set Risk)"
                    if comp_ratio >= tens_ratio
                    else "Back Tension (Splinter/Break Risk)"
                )

        station_results.append(
            {
                "s_cm": st["s_cm"],
                "belly_comp_mpa": comp_mpa,
                "back_tens_mpa": tens_mpa,
                "comp_ratio": comp_ratio,
                "tens_ratio": tens_ratio,
                "peak_ratio": peak_ratio,
            }
        )

    return {
        "station_stresses": station_results,
        "max_compression_ratio": max_comp_ratio,
        "max_tension_ratio": max_tens_ratio,
        "max_stress_ratio": max_overall_ratio,
        "critical_station_cm": critical_station_cm,
        "critical_mode": critical_mode if max_overall_ratio >= 0.85 else "Safe Elastic Zone",
    }


def calibrate_brace_height_equilibrium(
    bow_model: dict,
    brace_height_m: float,
) -> dict:
    """
    Find the exact initial string tension T_brace at brace height where the string is
    vertical (alpha = 0, so tip_y == brace_height_m) and return the true fixed half-string
    length L_half_string = tip_x(T_brace) along with the braced bow state.
    """
    stations = bow_model["stations"]

    # חיפוש בינארי על כוח המשיכה הראשוני Fy = T_brace כך שקצה הזרוע מגיע בדיוק ל-brace_height_m
    f_low = 0.0
    f_high = 1500.0
    best_shape = solve_half_bow_for_tip_force(stations, 0.0, 0.0, max_iters=1)
    best_t = 0.0

    for _ in range(30):
        f_mid = 0.5 * (f_low + f_high)
        shape = solve_half_bow_for_tip_force(stations, 0.0, f_mid, max_iters=35)
        best_shape = shape
        best_t = f_mid
        err_y = shape["tip_y_m"] - brace_height_m
        if abs(err_y) < 1e-4:
            break
        if err_y < 0.0:
            f_low = f_mid
        else:
            f_high = f_mid

    half_string_len_m = best_shape["tip_x_m"]
    stress_info = evaluate_station_stresses(bow_model, best_shape["delta_curvatures"])

    brace_state = {
        "draw_y_m": brace_height_m,
        "draw_inches": brace_height_m * M_TO_IN,
        "string_taut": True,
        "string_tension_n": best_t,
        "string_angle_deg": 0.0,
        "draw_force_n": 0.0,
        "draw_force_lbs": 0.0,
        **best_shape,
        **stress_info,
    }
    return {
        "half_string_length_m": half_string_len_m,
        "brace_state": brace_state,
    }


def solve_bow_at_draw(
    bow_model: dict,
    nock_draw_y_m: float,
    half_string_length_m: float,
    seed_state: dict | None = None,
) -> dict:
    """
    Solve the coupled limb-and-string equilibrium for a given nock draw position `nock_draw_y_m`
    and fixed `half_string_length_m` (calibrated at brace height).
    Uses warm-started continuation from `seed_state` (e.g. previous draw step) so the limb
    bends smoothly without snapping into non-physical buckled loops.
    """
    stations = bow_model["stations"]
    init_xs = seed_state["xs_m"] if seed_state is not None else None
    init_ys = seed_state["ys_m"] if seed_state is not None else None
    init_th = seed_state["thetas_rad"] if seed_state is not None else None

    def string_length_residual(t_string_n: float) -> tuple[float, dict, float, float]:
        # אומדן התחלתי לזווית המיתר מתוך מצב ההתחלה
        if init_xs is not None:
            alpha = math.atan2(
                max(0.05, init_xs[-1]),
                max(0.01, nock_draw_y_m - init_ys[-1]),
            )
        else:
            alpha = math.radians(25.0)

        shape = solve_half_bow_for_tip_force(
            stations,
            -t_string_n * math.sin(alpha),
            t_string_n * math.cos(alpha),
            init_xs=init_xs,
            init_ys=init_ys,
            init_thetas=init_th,
            max_iters=25,
        )

        # עדכון עקבי של זווית המיתר מהגאומטריה החדשה
        for _ in range(6):
            dx_str = max(0.02, shape["tip_x_m"])
            dy_str = max(0.005, nock_draw_y_m - shape["tip_y_m"])
            new_alpha = math.atan2(dx_str, dy_str)
            alpha = 0.5 * alpha + 0.5 * new_alpha
            shape = solve_half_bow_for_tip_force(
                stations,
                -t_string_n * math.sin(alpha),
                t_string_n * math.cos(alpha),
                init_xs=shape["xs_m"],
                init_ys=shape["ys_m"],
                init_thetas=shape["thetas_rad"],
                max_iters=18,
            )

        current_half_str = math.hypot(shape["tip_x_m"], nock_draw_y_m - shape["tip_y_m"])
        f_draw_total = 2.0 * t_string_n * math.cos(alpha)
        return current_half_str - half_string_length_m, shape, alpha, f_draw_total

    # ב-Brace Height עצמו (או מתחתיו) המיתר אנכי ואין כוח משיכה חיצוני
    t_low = 0.0
    t_high = 2500.0
    res_low, shape_low, alpha_low, _ = string_length_residual(t_low)

    if res_low <= 0.0:
        stress_info = evaluate_station_stresses(bow_model, shape_low["delta_curvatures"])
        return {
            "draw_y_m": nock_draw_y_m,
            "draw_inches": nock_draw_y_m * M_TO_IN,
            "string_taut": False,
            "string_tension_n": 0.0,
            "string_angle_deg": math.degrees(alpha_low),
            "draw_force_n": 0.0,
            "draw_force_lbs": 0.0,
            **shape_low,
            **stress_info,
        }

    best_shape = shape_low
    best_alpha = alpha_low
    best_f_draw = 0.0
    best_t = 0.0

    for _ in range(26):
        t_mid = 0.5 * (t_low + t_high)
        res_mid, shape_mid, alpha_mid, f_mid = string_length_residual(t_mid)
        best_shape = shape_mid
        best_alpha = alpha_mid
        best_f_draw = f_mid
        best_t = t_mid

        if abs(res_mid) < 1e-4:
            break
        if res_mid > 0.0:
            t_low = t_mid
        else:
            t_high = t_mid

    stress_info = evaluate_station_stresses(bow_model, best_shape["delta_curvatures"])

    return {
        "draw_y_m": nock_draw_y_m,
        "draw_inches": nock_draw_y_m * M_TO_IN,
        "string_taut": True,
        "string_tension_n": best_t,
        "string_angle_deg": math.degrees(best_alpha),
        "draw_force_n": best_f_draw,
        "draw_force_lbs": best_f_draw * N_TO_LBS,
        **best_shape,
        **stress_info,
    }


def simulate_full_draw_curve(
    bow_model: dict,
    brace_height_cm: float = 16.0,
    max_draw_inches: float = 28.0,
    arrow_mass_g: float = 30.0,
    num_draw_steps: int = 16,
) -> dict:
    """
    Simulate the entire draw cycle from brace height to full draw using smooth continuation:
    1. Calibrates exact fixed half-string length at brace height.
    2. Sweeps draw length step-by-step from brace height up to max_draw_inches.
    3. Integrates stored elastic energy E_stored = integral(F_draw dy).
    4. Computes virtual limb mass and net bow efficiency for the given arrow mass.
    """
    brace_y_m = brace_height_cm / 100.0
    max_draw_m = max_draw_inches * 0.0254
    if max_draw_m <= brace_y_m + 0.005:
        max_draw_m = brace_y_m + 0.01

    brace_cal = calibrate_brace_height_equilibrium(bow_model, brace_y_m)
    half_string_len_m = brace_cal["half_string_length_m"]
    brace_state = brace_cal["brace_state"]

    draw_steps = [brace_state]
    dy = (max_draw_m - brace_y_m) / num_draw_steps
    prev_state = brace_state

    for k in range(1, num_draw_steps + 1):
        y_cur = brace_y_m + k * dy
        state = solve_bow_at_draw(
            bow_model,
            nock_draw_y_m=y_cur,
            half_string_length_m=half_string_len_m,
            seed_state=prev_state,
        )
        draw_steps.append(state)
        prev_state = state

    # אינטגרציית אנרגיה אגורה (Trapezoidal rule)
    stored_energy_j = 0.0
    for k in range(len(draw_steps) - 1):
        f1 = draw_steps[k]["draw_force_n"]
        f2 = draw_steps[k + 1]["draw_force_n"]
        step_dy = draw_steps[k + 1]["draw_y_m"] - draw_steps[k]["draw_y_m"]
        stored_energy_j += 0.5 * (f1 + f2) * step_dy

    full_draw = draw_steps[-1]
    stations = bow_model["stations"]

    # מסה וירטואלית של הזרועות (Hickman kinetic energy model)
    delta_y_nock = max(1e-4, full_draw["draw_y_m"] - brace_state["draw_y_m"])
    virtual_limb_mass_kg = 0.0
    for i, st in enumerate(stations):
        dx_st = full_draw["xs_m"][i + 1] - brace_state["xs_m"][i + 1]
        dy_st = full_draw["ys_m"][i + 1] - brace_state["ys_m"][i + 1]
        disp_ratio = math.hypot(dx_st, dy_st) / delta_y_nock
        virtual_limb_mass_kg += 2.0 * st["mass_kg"] * (disp_ratio**2)

    virtual_total_mass_kg = virtual_limb_mass_kg + 0.0025
    arrow_mass_kg = max(0.005, arrow_mass_g / 1000.0)

    mat = get_bow_material(bow_model["material_key"])
    eta_mat = mat["elastic_recovery_eff"]

    dynamic_transfer = arrow_mass_kg / (arrow_mass_kg + virtual_total_mass_kg)
    total_efficiency = eta_mat * dynamic_transfer
    energy_to_arrow_j = stored_energy_j * total_efficiency
    predicted_v0_mps = math.sqrt((2.0 * energy_to_arrow_j) / arrow_mass_kg)

    working_dks = [
        abs(dk)
        for st, dk in zip(stations, full_draw["delta_curvatures"])
        if not st["is_rigid"]
    ]
    mean_dk = sum(working_dks) / max(len(working_dks), 1)
    std_dk = math.sqrt(sum((d - mean_dk) ** 2 for d in working_dks) / max(len(working_dks), 1))
    tiller_uniformity_pct = max(0.0, min(100.0, 100.0 * (1.0 - (std_dk / max(mean_dk, 1e-6)) * 0.6)))

    return {
        "half_string_length_m": half_string_len_m,
        "brace_state": brace_state,
        "full_draw_state": full_draw,
        "draw_curve": draw_steps,
        "peak_draw_force_n": full_draw["draw_force_n"],
        "peak_draw_force_lbs": full_draw["draw_force_lbs"],
        "stored_energy_j": stored_energy_j,
        "virtual_limb_mass_g": virtual_total_mass_kg * 1000.0,
        "bow_efficiency_pct": total_efficiency * 100.0,
        "energy_to_arrow_j": energy_to_arrow_j,
        "predicted_v0_mps": predicted_v0_mps,
        "predicted_v0_fps": predicted_v0_mps * 3.28084,
        "tiller_uniformity_pct": tiller_uniformity_pct,
        "max_stress_ratio_pct": full_draw["max_stress_ratio"] * 100.0,
        "critical_station_cm": full_draw["critical_station_cm"],
        "critical_mode": full_draw["critical_mode"],
    }