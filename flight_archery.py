"""
flight_archery.py
Physics engine for arrow spine, center-shot tuning, launch velocity from bow energy,
and 3D aerodynamic trajectory (ODE integration via RK4) + PySide6 GUI.
"""

import math
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from arrow_material import get_arrow_material

# קבועים פיזיקליים (SI)
G = 9.80665                 # תאוצת הכובד [m/s^2]
RHO_AIR = 1.225             # צפיפות אוויר בגובה פני הים [kg/m^3]
ASTM_SPAN_M = 0.7112        # מפתח בדיקת Spine תקני: 28 אינץ' [m]
ASTM_LOAD_N = 8.6295        # משקולת בדיקה תקנית: 1.94 lbf [N]


def calculate_static_spine(
    material_key: str,
    outer_diameter_mm: float,
    wall_thickness_mm: float | None,
) -> dict:
    """
    Calculate flexural rigidity EI [N*m^2] and ASTM static spine (deflection in thousandths of an inch
    for a 28-inch span under a 1.94 lb center load).
    """
    material = get_arrow_material(material_key)
    e_pa = material["youngs_modulus_pa"]

    if not math.isfinite(outer_diameter_mm) or outer_diameter_mm <= 0:
        raise ValueError("Outer diameter must be a positive finite value.")
    d_out_m = outer_diameter_mm / 1000.0
    if material["structure"] == "Solid":
        d_in_m = 0.0
    else:
        if wall_thickness_mm is None or not math.isfinite(wall_thickness_mm):
            raise ValueError("Wall thickness is required for hollow arrow shafts.")
        if wall_thickness_mm <= 0 or wall_thickness_mm >= outer_diameter_mm / 2.0:
            raise ValueError("Wall thickness must be positive and less than the radius.")
        d_in_m = (outer_diameter_mm - 2.0 * wall_thickness_mm) / 1000.0

    area_moment_i = (math.pi / 64.0) * (d_out_m**4 - d_in_m**4)
    ei = e_pa * area_moment_i
    if not math.isfinite(ei) or ei <= 0:
        raise ValueError("Shaft flexural rigidity must be positive.")

    # שקיעה במרכז קורה פשוטה: delta = P * L^3 / (48 * E * I)
    deflection_m = (ASTM_LOAD_N * (ASTM_SPAN_M**3)) / (
        48.0 * max(ei, 1e-6)
    )
    static_spine = (deflection_m / 0.0254) * 1000.0

    return {
        "ei_nm2": ei,
        "static_spine": static_spine,
    }


def evaluate_spine_and_centershot(
    static_spine: float,
    arrow_length_cm: float,
    point_weight_grains: float,
    center_offset_mm: float,
    bow_draw_weight_lbs: float,
    draw_length_inches: float = 28.0,
) -> dict:
    """
    Compare arrow dynamic spine against required spine given bow draw weight and center-shot offset.
    Positive offset (+mm) = arrow sits outside center (typical traditional self-bow/longbow).
    Zero offset (0 mm) = true center-shot cut shelf.
    """
    inputs = (
        static_spine,
        arrow_length_cm,
        point_weight_grains,
        center_offset_mm,
        bow_draw_weight_lbs,
        draw_length_inches,
    )
    if not all(math.isfinite(value) for value in inputs):
        raise ValueError("Spine and bow inputs must be finite values.")
    if static_spine <= 0 or arrow_length_cm < 0 or point_weight_grains < 0:
        raise ValueError("Spine must be positive; arrow length and point weight cannot be negative.")
    if bow_draw_weight_lbs <= 0:
        raise ValueError("Bow draw weight must be greater than zero.")
    if draw_length_inches <= 0:
        raise ValueError("Bow draw length must be greater than zero.")

    arrow_length_in = (
        arrow_length_cm / 2.54 if arrow_length_cm > 0 else draw_length_inches
    )
    dynamic_spine = (
        static_spine
        * ((arrow_length_in / 28.0) ** 3.0)
        * (1.0 + 0.0025 * (point_weight_grains - 125.0))
    )

    effective_draw_weight = bow_draw_weight_lbs * (
        (draw_length_inches / 28.0) ** 1.25
    )
    centershot_factor = 1.0 + 0.012 * center_offset_mm
    non_centershot_softness = 150.0 * min(abs(center_offset_mm) / 13.5, 1.0)
    recommended_spine = (
        21500.0 / max(effective_draw_weight, 5.0)
    ) * centershot_factor + non_centershot_softness

    spine_diff = dynamic_spine - recommended_spine
    mismatch = max(
        -1.25,
        min(
            1.25,
            (recommended_spine - dynamic_spine)
            / max(recommended_spine, 1.0),
        ),
    )
    clearance_offset_mm = (
        math.copysign(max(abs(center_offset_mm), 13.5), center_offset_mm)
        if center_offset_mm != 0
        else 0.0
    )
    spine_error = max(0.0, abs(spine_diff) - 30.0)
    spine_factor = min(0.84, spine_error / 200.0)
    off_center_m = clearance_offset_mm / 1000.0
    arrow_length_m = arrow_length_cm / 100.0
    lateral_angle_rad = (
        -(off_center_m / max(arrow_length_m, 0.4))
        * math.copysign(spine_factor, mismatch)
    )

    if abs(spine_diff) <= 45:
        tuning_status = "Optimal Match"
    elif center_offset_mm == 0:
        if spine_diff < -45:
            tuning_status = (
                "Too Stiff (Center-Shot: vertical porpoising, no lateral paradox)"
            )
        else:
            tuning_status = (
                "Too Weak / Soft (Center-Shot: vertical porpoising / energy loss, "
                "no lateral paradox)"
            )
    elif spine_diff < -45:
        drift_direction = "Left" if lateral_angle_rad < 0 else "Right"
        tuning_status = f"Too Stiff (tends {drift_direction})"
    else:
        drift_direction = "Right" if lateral_angle_rad > 0 else "Left"
        tuning_status = f"Too Weak / Soft (tends {drift_direction})"

    return {
        "dynamic_spine": dynamic_spine,
        "recommended_spine": recommended_spine,
        "spine_diff": spine_diff,
        "lateral_angle_rad": lateral_angle_rad,
        "tuning_status": tuning_status,
    }


def calculate_dispersion_angle_rad(
    fletch_cd: float,
    point_weight_grains: float,
    spine_diff: float,
    bow_draw_weight_lbs: float,
    v0_mps: float,
    foc_percent: float = 12.0,
    arrow_mass_grains: float = 0.0,
) -> dict:
    """Estimate 1-sigma and 90% angular dispersion from arrow and bow stability."""
    inputs = (
        fletch_cd,
        point_weight_grains,
        spine_diff,
        bow_draw_weight_lbs,
        v0_mps,
        foc_percent,
        arrow_mass_grains,
    )
    if not all(math.isfinite(value) for value in inputs):
        raise ValueError("Dispersion inputs must be finite values.")
    if fletch_cd <= 0 or point_weight_grains <= 0 or bow_draw_weight_lbs <= 0:
        raise ValueError("Fletching, point weight, and draw weight must be positive.")
    if v0_mps < 0:
        raise ValueError("Launch speed cannot be negative.")
    if foc_percent <= 0:
        raise ValueError("Arrow FOC must be greater than zero.")
    if arrow_mass_grains < 0:
        raise ValueError("Arrow mass cannot be negative.")

    fletching_factor = (1.0 / fletch_cd) ** 0.8
    point_factor = 125.0 / max(point_weight_grains, 50.0)
    # Bound stability adjustment relative to the conventional 12% FOC baseline.
    foc_stability_factor = max(
        0.75, min(1.5, 12.0 / max(foc_percent, 2.0))
    )
    spine_error = max(0.0, abs(spine_diff) - 35.0)
    spine_factor = 1.0 + (spine_error / 95.0) ** 1.4
    velocity_factor = max(v0_mps / 55.0, 0.25)
    sigma_rad = 0.0020 * (
        fletching_factor
        * point_factor
        * foc_stability_factor
        * spine_factor
        * velocity_factor
    )
    if arrow_mass_grains > 0:
        gpp = arrow_mass_grains / bow_draw_weight_lbs
        if gpp < 8.0:
            gpp_penalty = 1.0 + 0.35 * ((8.0 - max(gpp, 3.0)) ** 1.5)
            sigma_rad *= gpp_penalty
    sigma_rad = min(0.025, max(0.0005, sigma_rad))

    return {
        "sigma_rad": sigma_rad,
        "r90_rad": 1.645 * sigma_rad,
    }


def compute_launch_velocity(
    arrow_energy_joules: float,
    arrow_mass_kg: float,
    spine_diff: float = 0.0,
) -> float:
    """
    Hook function connecting bow stored/transferred energy [J] to arrow launch speed [m/s].
    Currently receives manual energy input; later fed directly by the bow limb integral.
    """
    if not math.isfinite(arrow_energy_joules) or arrow_energy_joules < 0:
        raise ValueError("Arrow energy must be a non-negative finite value.")
    if not math.isfinite(arrow_mass_kg) or arrow_mass_kg <= 0:
        raise ValueError("Arrow mass must be a positive finite value.")
    if not math.isfinite(spine_diff):
        raise ValueError("Spine difference must be a finite value.")
    spine_loss = (
        min(0.08, (abs(spine_diff) - 45.0) * 0.0004)
        if abs(spine_diff) > 45.0
        else 0.0
    )
    effective_energy_joules = arrow_energy_joules * (1.0 - spine_loss)
    return math.sqrt((2.0 * effective_energy_joules) / arrow_mass_kg)


def simulate_arrow_flight(
    v0_mps: float,
    launch_angle_deg: float,
    launch_height_m: float,
    arrow_mass_kg: float,
    cd_total: float,
    frontal_area_m2: float,
    lateral_angle_rad: float = 0.0,
    target_distance_m: float | None = None,
    dt: float = 0.001,
    wind_speed_mps: float = 0.0,
    wind_clock_hour: int = 12,
    shaft_length_m: float | None = None,
    shaft_outer_diameter_m: float | None = None,
    fletch_side_area_m2: float = 0.0,
) -> dict:
    """
    Numerically integrate a 3D arrow trajectory with relative-wind drag and
    gravity using 4th-order Runge-Kutta (RK4).
    """
    inputs = (
        v0_mps,
        launch_angle_deg,
        launch_height_m,
        arrow_mass_kg,
        cd_total,
        frontal_area_m2,
        lateral_angle_rad,
        dt,
        wind_speed_mps,
        fletch_side_area_m2,
    )
    if not all(math.isfinite(value) for value in inputs):
        raise ValueError("Flight inputs must be finite values.")
    if wind_speed_mps < 0.0:
        raise ValueError("Wind speed cannot be negative.")
    if wind_clock_hour not in range(1, 13):
        raise ValueError("Wind clock hour must be between 1 and 12.")
    for dimension in (shaft_length_m, shaft_outer_diameter_m):
        if dimension is not None and (
            not math.isfinite(dimension) or dimension < 0.0
        ):
            raise ValueError("Arrow side dimensions must be finite and non-negative.")
    if fletch_side_area_m2 < 0.0:
        raise ValueError("Fletching side area cannot be negative.")
    if target_distance_m is not None and not math.isfinite(target_distance_m):
        raise ValueError("Target distance must be a finite value.")
    if v0_mps < 0 or launch_height_m < 0 or arrow_mass_kg <= 0:
        raise ValueError("Speed and release height cannot be negative; mass must be positive.")
    if cd_total < 0 or frontal_area_m2 < 0 or dt <= 0:
        raise ValueError("Drag, area, and time step must be non-negative (time step positive).")
    if target_distance_m is not None and target_distance_m <= 0:
        raise ValueError("Target distance must be greater than zero.")

    theta = math.radians(launch_angle_deg)
    phi = lateral_angle_rad
    vx = v0_mps * math.cos(theta) * math.cos(phi)
    vy = v0_mps * math.sin(theta)
    vz = v0_mps * math.cos(theta) * math.sin(phi)

    x = 0.0
    y = launch_height_m
    z = 0.0
    t = 0.0
    max_height = y

    wind_angle_rad = math.radians((wind_clock_hour - 12) * 30.0)
    wind_x = -wind_speed_mps * math.cos(wind_angle_rad)
    wind_z = -wind_speed_mps * math.sin(wind_angle_rad)
    if abs(wind_x) < 1e-12:
        wind_x = 0.0
    if abs(wind_z) < 1e-12:
        wind_z = 0.0

    if shaft_length_m is not None and shaft_outer_diameter_m is not None:
        side_area_m2 = (
            shaft_length_m * shaft_outer_diameter_m + fletch_side_area_m2
        )
    else:
        side_area_m2 = 25.0 * frontal_area_m2
    drag_k_front = (
        0.5 * RHO_AIR * cd_total * frontal_area_m2 / arrow_mass_kg
    )
    drag_k_cross = (
        0.5 * RHO_AIR * 1.1 * side_area_m2 / arrow_mass_kg
    )

    def accel(
        vx_cur: float, vy_cur: float, vz_cur: float
    ) -> tuple[float, float, float]:
        v_rel_x = vx_cur - wind_x
        v_rel_y = vy_cur
        v_rel_z = vz_cur - wind_z
        v_rel_axial = math.sqrt(v_rel_x**2 + v_rel_y**2)
        ax = -drag_k_front * v_rel_axial * v_rel_x
        ay = -G - drag_k_front * v_rel_axial * v_rel_y
        az = -drag_k_cross * abs(v_rel_z) * v_rel_z
        return ax, ay, az

    trajectory_points = [(x, y)]
    trajectory_samples = [(x, y)]
    trajectory_points_3d = [(x, y, z)]
    trajectory_samples_3d = [(x, y, z)]
    next_trajectory_sample_x = 0.5
    target_hit_y = None
    target_hit_x_offset = None
    target_hit_speed = None
    target_hit_time = None
    passed_target = False
    landed = False
    flight_time = 0.0
    impact_speed = 0.0
    ground_range_m = 0.0
    ground_lateral_drift_m = 0.0

    max_steps = 200_000  # הגנה עד 200 שניות מעוף
    for step_index in range(max_steps):
        prev_x, prev_y, prev_z = x, y, z
        prev_vx, prev_vy, prev_vz = vx, vy, vz
        prev_t = t

        # צעד RK4
        ax1, ay1, az1 = accel(vx, vy, vz)
        vx2 = vx + 0.5 * dt * ax1
        vy2 = vy + 0.5 * dt * ay1
        vz2 = vz + 0.5 * dt * az1
        ax2, ay2, az2 = accel(vx2, vy2, vz2)
        vx3 = vx + 0.5 * dt * ax2
        vy3 = vy + 0.5 * dt * ay2
        vz3 = vz + 0.5 * dt * az2
        ax3, ay3, az3 = accel(vx3, vy3, vz3)
        vx4 = vx + dt * ax3
        vy4 = vy + dt * ay3
        vz4 = vz + dt * az3
        ax4, ay4, az4 = accel(vx4, vy4, vz4)

        x += (dt / 6.0) * (vx + 2.0 * vx2 + 2.0 * vx3 + vx4)
        y += (dt / 6.0) * (vy + 2.0 * vy2 + 2.0 * vy3 + vy4)
        z += (dt / 6.0) * (vz + 2.0 * vz2 + 2.0 * vz3 + vz4)
        vx += (dt / 6.0) * (ax1 + 2.0 * ax2 + 2.0 * ax3 + ax4)
        vy += (dt / 6.0) * (ay1 + 2.0 * ay2 + 2.0 * ay3 + ay4)
        vz += (dt / 6.0) * (az1 + 2.0 * az2 + 2.0 * az3 + az4)
        t += dt

        ground_fraction = (
            prev_y / (prev_y - y) if y <= 0.0 and prev_y > 0.0 else None
        )
        sample_end_x = (
            prev_x + ground_fraction * (x - prev_x)
            if ground_fraction is not None
            else x
        )
        sample_end_y = 0.0 if ground_fraction is not None else y
        sample_end_z = (
            prev_z + ground_fraction * (z - prev_z)
            if ground_fraction is not None
            else z
        )
        while next_trajectory_sample_x <= sample_end_x:
            sample_fraction = (next_trajectory_sample_x - prev_x) / max(
                sample_end_x - prev_x, 1e-9
            )
            sample_y = prev_y + sample_fraction * (sample_end_y - prev_y)
            sample_z = prev_z + sample_fraction * (sample_end_z - prev_z)
            trajectory_samples.append((next_trajectory_sample_x, sample_y))
            trajectory_samples_3d.append(
                (next_trajectory_sample_x, sample_y, sample_z)
            )
            next_trajectory_sample_x += 0.5

        if target_distance_m is not None and not passed_target and x >= target_distance_m:
            target_fraction = (target_distance_m - prev_x) / max(x - prev_x, 1e-9)
            if ground_fraction is None or target_fraction <= ground_fraction:
                passed_target = True
                target_hit_y = prev_y + target_fraction * (y - prev_y)
                target_hit_x_offset = prev_z + target_fraction * (z - prev_z)
                target_hit_time = prev_t + target_fraction * dt
                target_vx = prev_vx + target_fraction * (vx - prev_vx)
                target_vy = prev_vy + target_fraction * (vy - prev_vy)
                target_vz = prev_vz + target_fraction * (vz - prev_vz)
                target_hit_speed = math.sqrt(
                    target_vx**2 + target_vy**2 + target_vz**2
                )

        if ground_fraction is not None:
            ground_range_m = prev_x + ground_fraction * (x - prev_x)
            ground_lateral_drift_m = prev_z + ground_fraction * (z - prev_z)
            flight_time = prev_t + ground_fraction * dt
            impact_vx = prev_vx + ground_fraction * (vx - prev_vx)
            impact_vy = prev_vy + ground_fraction * (vy - prev_vy)
            impact_vz = prev_vz + ground_fraction * (vz - prev_vz)
            impact_speed = math.sqrt(
                impact_vx**2 + impact_vy**2 + impact_vz**2
            )
            trajectory_points.append((ground_range_m, 0.0))
            trajectory_points_3d.append(
                (ground_range_m, 0.0, ground_lateral_drift_m)
            )
            landed = True
            break

        if y > max_height:
            max_height = y

        if step_index % 10 == 0:
            trajectory_points.append((x, y))
            trajectory_points_3d.append((x, y, z))

    if not landed:
        raise RuntimeError("Arrow did not reach the ground within the simulation limit.")

    if wind_speed_mps > 0.0:
        windless_flight = simulate_arrow_flight(
            v0_mps=v0_mps,
            launch_angle_deg=launch_angle_deg,
            launch_height_m=launch_height_m,
            arrow_mass_kg=arrow_mass_kg,
            cd_total=cd_total,
            frontal_area_m2=frontal_area_m2,
            lateral_angle_rad=lateral_angle_rad,
            target_distance_m=target_distance_m,
            dt=dt,
            shaft_length_m=shaft_length_m,
            shaft_outer_diameter_m=shaft_outer_diameter_m,
            fletch_side_area_m2=fletch_side_area_m2,
        )
        lateral_wind_drift_m = (
            ground_lateral_drift_m - windless_flight["lateral_drift_m"]
        )
    else:
        lateral_wind_drift_m = 0.0

    return {
        "v0_mps": v0_mps,
        "v0_fps": v0_mps * 3.28084,
        "range_m": ground_range_m,
        "max_height_m": max_height,
        "flight_time_s": flight_time,
        "impact_speed_mps": impact_speed,
        "lateral_drift_m": ground_lateral_drift_m,
        "lateral_wind_drift_m": lateral_wind_drift_m,
        "wind_speed_mps": wind_speed_mps,
        "wind_clock_hour": wind_clock_hour,
        "target_hit_y_m": target_hit_y,
        "target_hit_x_m": target_hit_x_offset,
        "target_hit_speed_mps": target_hit_speed,
        "target_hit_time_s": target_hit_time,
        "trajectory": trajectory_points,
        "trajectory_samples": trajectory_samples,
        "trajectory_3d": trajectory_points_3d,
        "trajectory_samples_3d": trajectory_samples_3d,
    }


class FlightArcheryWindow(QWidget):
    def __init__(self, arrow_window=None):
        super().__init__()
        self.setWindowTitle("Flight Archery & Ballistics Calculator")
        self.setMinimumWidth(440)
        self.arrow_window = arrow_window  # חיבור ישיר לחלונית מימדי החץ

        # --- קבוצת קלטים: קשת ואנרגיה ---
        bow_group = QGroupBox("Bow & Release Parameters")
        bow_form = QFormLayout()

        self.energy_spin = QDoubleSpinBox()
        self.energy_spin.setRange(5.0, 250.0)
        self.energy_spin.setSingleStep(1.0)
        self.energy_spin.setValue(45.0)  # ~45 J אנרגיה טיפוסית שעוברת לחץ מקשת ~45-50 lbs
        self.energy_spin.setSuffix(" J")

        self.draw_weight_spin = QDoubleSpinBox()
        self.draw_weight_spin.setRange(15.0, 120.0)
        self.draw_weight_spin.setSingleStep(1.0)
        self.draw_weight_spin.setValue(45.0)
        self.draw_weight_spin.setSuffix(" lbs")

        self.center_offset_spin = QDoubleSpinBox()
        self.center_offset_spin.setRange(-10.0, 20.0)
        self.center_offset_spin.setSingleStep(0.5)
        self.center_offset_spin.setValue(5.0)
        self.center_offset_spin.setSuffix(" mm")

        self.angle_spin = QDoubleSpinBox()
        self.angle_spin.setRange(-15.0, 75.0)
        self.angle_spin.setSingleStep(0.5)
        self.angle_spin.setValue(4.0)
        self.angle_spin.setSuffix(" °")

        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(0.2, 3.0)
        self.height_spin.setSingleStep(0.05)
        self.height_spin.setValue(1.50)
        self.height_spin.setSuffix(" m")

        self.target_distance_spin = QDoubleSpinBox()
        self.target_distance_spin.setRange(0.0, 2000.0)
        self.target_distance_spin.setDecimals(1)
        self.target_distance_spin.setSingleStep(5.0)
        self.target_distance_spin.setValue(0.0)
        self.target_distance_spin.setSuffix(" m (0 = disabled)")

        bow_form.addRow("Energy to Arrow (Manual):", self.energy_spin)
        bow_form.addRow("Bow Draw Weight (for Spine):", self.draw_weight_spin)
        bow_form.addRow("Center-Shot Offset:", self.center_offset_spin)
        bow_form.addRow("Launch Elevation Angle:", self.angle_spin)
        bow_form.addRow("Release Height:", self.height_spin)
        bow_form.addRow("Target Distance (optional):", self.target_distance_spin)
        bow_group.setLayout(bow_form)

        # --- קבוצת פלט: Spine והתאמה ---
        spine_group = QGroupBox("Arrow Spine & Center-Shot Tuning")
        spine_form = QFormLayout()
        self.ei_label = QLabel()
        self.static_spine_label = QLabel()
        self.dynamic_spine_label = QLabel()
        self.recommended_spine_label = QLabel()
        self.tuning_status_label = QLabel()

        spine_form.addRow("Flexural Rigidity (EI):", self.ei_label)
        spine_form.addRow("Static Spine (ASTM 28\"):", self.static_spine_label)
        spine_form.addRow("Dynamic Spine:", self.dynamic_spine_label)
        spine_form.addRow("Recommended Spine:", self.recommended_spine_label)
        spine_form.addRow("Tuning Status:", self.tuning_status_label)
        spine_group.setLayout(spine_form)

        # --- קבוצת פלט: בליסטיקה ומעוף ---
        flight_group = QGroupBox("Trajectory & Aerodynamic Results")
        flight_form = QFormLayout()
        self.arrow_summary_label = QLabel()
        self.v0_label = QLabel()
        self.range_label = QLabel()
        self.apex_label = QLabel()
        self.time_label = QLabel()
        self.impact_v_label = QLabel()
        self.drift_label = QLabel()
        self.target_y_label = QLabel()
        self.target_x_label = QLabel()

        flight_form.addRow("Active Arrow:", self.arrow_summary_label)
        flight_form.addRow("Launch Speed (v₀):", self.v0_label)
        flight_form.addRow("Total Ground Range:", self.range_label)
        flight_form.addRow("Max Height (Apex):", self.apex_label)
        flight_form.addRow("Flight Time:", self.time_label)
        flight_form.addRow("Impact Speed:", self.impact_v_label)
        flight_form.addRow("Lateral Spine Drift:", self.drift_label)
        flight_form.addRow("Target-Plane Height:", self.target_y_label)
        flight_form.addRow("Target-Plane Lateral Offset:", self.target_x_label)
        flight_group.setLayout(flight_form)

        self.recalc_btn = QPushButton("Recalculate Flight & Sync Arrow")
        self.recalc_btn.clicked.connect(self.recalculate)

        layout = QVBoxLayout()
        layout.addWidget(bow_group)
        layout.addWidget(spine_group)
        layout.addWidget(flight_group)
        layout.addWidget(self.recalc_btn)
        self.setLayout(layout)

        # חיבור שינויים לחישוב מיידי
        self.energy_spin.valueChanged.connect(self.recalculate)
        self.draw_weight_spin.valueChanged.connect(self.recalculate)
        self.center_offset_spin.valueChanged.connect(self.recalculate)
        self.angle_spin.valueChanged.connect(self.recalculate)
        self.height_spin.valueChanged.connect(self.recalculate)
        self.target_distance_spin.valueChanged.connect(self.recalculate)

        if self.arrow_window is not None:
            self.arrow_window.material_combo.currentTextChanged.connect(self.recalculate)
            self.arrow_window.length_spin.valueChanged.connect(self.recalculate)
            self.arrow_window.od_spin.valueChanged.connect(self.recalculate)
            self.arrow_window.wall_spin.valueChanged.connect(self.recalculate)
            self.arrow_window.point_spin.valueChanged.connect(self.recalculate)

        self.recalculate()

    def _get_arrow_inputs(self) -> dict:
        """Read live values from ArrowDimensionsWindow if connected, else use defaults."""
        if self.arrow_window is not None:
            state = self.arrow_window.get_current_arrow_state()
            material_key = self.arrow_window.material_combo.currentText()
            material = get_arrow_material(material_key)
            wall = None if material["structure"] == "Solid" else self.arrow_window.wall_spin.value()
            return {
                "material_key": material_key,
                "length_cm": self.arrow_window.length_spin.value(),
                "outer_diameter_mm": self.arrow_window.od_spin.value(),
                "wall_thickness_mm": wall,
                "point_weight_grains": self.arrow_window.point_spin.value(),
                "total_mass_kg": state["total_mass_kg"],
                "total_mass_g": state["total_mass_g"],
                "cd_total": state["cd_total"],
                "frontal_area_m2": state["frontal_area_m2"],
            }
        # ערכי ברירת מחדל אם החלון נפתח לבד
        return {
            "material_key": "Cedar",
            "length_cm": 76.0,
            "outer_diameter_mm": 8.0,
            "wall_thickness_mm": None,
            "point_weight_grains": 125.0,
            "total_mass_kg": 0.032,
            "total_mass_g": 32.0,
            "cd_total": 1.82,
            "frontal_area_m2": math.pi / 4.0 * (0.008**2),
        }

    def recalculate(self) -> dict:
        arrow = self._get_arrow_inputs()

        spine_res = calculate_static_spine(
            material_key=arrow["material_key"],
            outer_diameter_mm=arrow["outer_diameter_mm"],
            wall_thickness_mm=arrow["wall_thickness_mm"],
        )

        tuning_res = evaluate_spine_and_centershot(
            static_spine=spine_res["static_spine"],
            arrow_length_cm=arrow["length_cm"],
            point_weight_grains=arrow["point_weight_grains"],
            center_offset_mm=self.center_offset_spin.value(),
            bow_draw_weight_lbs=self.draw_weight_spin.value(),
        )

        v0 = compute_launch_velocity(
            arrow_energy_joules=self.energy_spin.value(),
            arrow_mass_kg=arrow["total_mass_kg"],
        )

        flight_res = simulate_arrow_flight(
            v0_mps=v0,
            launch_angle_deg=self.angle_spin.value(),
            launch_height_m=self.height_spin.value(),
            arrow_mass_kg=arrow["total_mass_kg"],
            cd_total=arrow["cd_total"],
            frontal_area_m2=arrow["frontal_area_m2"],
            lateral_angle_rad=tuning_res["lateral_angle_rad"],
            target_distance_m=(
                self.target_distance_spin.value()
                if self.target_distance_spin.value() > 0
                else None
            ),
        )

        self.arrow_summary_label.setText(
            f"{arrow['material_key']} | {arrow['total_mass_g']:.1f} g | Cd = {arrow['cd_total']:.2f}"
        )
        self.ei_label.setText(f"{spine_res['ei_nm2']:.3f} N·m²")
        self.static_spine_label.setText(f"{spine_res['static_spine']:.0f}")
        self.dynamic_spine_label.setText(f"{tuning_res['dynamic_spine']:.0f}")
        self.recommended_spine_label.setText(f"{tuning_res['recommended_spine']:.0f}")
        self.tuning_status_label.setText(f"<b>{tuning_res['tuning_status']}</b>")

        self.v0_label.setText(f"<b>{flight_res['v0_mps']:.2f} m/s  ({flight_res['v0_fps']:.1f} fps)</b>")
        self.range_label.setText(f"<b>{flight_res['range_m']:.2f} m</b>")
        self.apex_label.setText(f"{flight_res['max_height_m']:.2f} m")
        self.time_label.setText(f"{flight_res['flight_time_s']:.2f} s")
        self.impact_v_label.setText(f"{flight_res['impact_speed_mps']:.2f} m/s")
        self.drift_label.setText(f"{flight_res['lateral_drift_m']*100:.1f} cm")
        if flight_res["target_hit_y_m"] is None:
            self.target_y_label.setText("No target-plane intersection")
            self.target_x_label.setText("No target-plane intersection")
        else:
            self.target_y_label.setText(f"{flight_res['target_hit_y_m']:.2f} m")
            self.target_x_label.setText(f"{flight_res['target_hit_x_m']*100:.1f} cm")

        return {**spine_res, **tuning_res, **flight_res}