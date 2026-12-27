#!/usr/bin/env python3
"""Run and summarize reproducible free-pair, floor, and coin experiments in Godot."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

OLD_CASES = ("pair_central", "pair_raised", "floor_control", "floor_stick", "floor_slide", "floor_lift")
COIN_CASES = ("coin_drop", "coin_load", "coin_sphere", "coin_sphere_excluded")
PILE_CASES = ("pile_gravity", "pile_load")
CASES = OLD_CASES + COIN_CASES + PILE_CASES
RATES = (120, 240)
MEASURE = 0.2
COIN_MEASURE = 0.5
PILE_MEASURE = 0.75
SETTLE = 0.1
PILE_POSITIONS = [[-.19, .025, 0.0], [.19, .025, 0.0], [0.0, .025, .36],
                  [0.0, .077, .10], [0.0, .129, .10]]
PILE_PROFILES = {
    "default": {},
    "slop-1mm": {"penetration_slop_m": .001},
    "speculative-2mm": {"speculative_contact_distance_m": .002},
    "thin-contacts": {"penetration_slop_m": .001, "speculative_contact_distance_m": .002},
    "thin-contacts-iter": {"penetration_slop_m": .001, "speculative_contact_distance_m": .002, "position_steps": 8},
    "iter-2-16": {"velocity_steps": 16},
    "iter-8-16-slop": {"position_steps": 8, "velocity_steps": 16, "penetration_slop_m": .001},
    "iter-8-24": {"position_steps": 8, "velocity_steps": 24},
    "iter-8-24-slop": {"position_steps": 8, "velocity_steps": 24, "penetration_slop_m": .001},
    "iter-16-32": {"position_steps": 16, "velocity_steps": 32},
    "iter-16-32-slop": {"position_steps": 16, "velocity_steps": 32, "penetration_slop_m": .001},
    "iter-16-32-ccd": {"position_steps": 16, "velocity_steps": 32, "penetration_slop_m": .001,
                       "ccd_max_penetration_fraction": .05},
}
PILE_DEFAULTS = {"penetration_slop_m": .02, "speculative_contact_distance_m": .02,
                 "position_steps": 2, "velocity_steps": 10, "ccd_max_penetration_fraction": .25}
COIN_RADIUS = 0.16
COIN_HALF_HEIGHT = 0.025
COIN_MASS = 0.005
PENETRATION_GATE = -0.005
GRAVITY = 9.81
ZERO = [0.0, 0.0, 0.0]
KICK = [0.2, 0.0, 0.0]
FLOOR_LOADS = {
    "floor_control": ZERO,
    "floor_stick": [3.0, -2.19, 0.0],
    "floor_slide": [9.0, -2.19, 0.0],
    "floor_lift": [0.0, 14.81, 0.0],
}


def vec(v):
    if not isinstance(v, list) or len(v) != 3 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in v):
        raise ValueError("expected a finite 3-vector")
    return [float(x) for x in v]


def norm(v):
    return math.sqrt(sum(x * x for x in v))


def add(a, b):
    return [x + y for x, y in zip(a, b)]


def sub(a, b):
    return [x - y for x, y in zip(a, b)]


def scale(a, s):
    return [x * s for x in a]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def close(a, b, tol):
    return norm(sub(a, b)) <= tol


def rounded(x):
    if isinstance(x, float):
        return round(x, 7)
    if isinstance(x, list):
        return [rounded(i) for i in x]
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return x


def check_settings(case, hz, s, profile="default"):
    if case in PILE_CASES:
        load = case == "pile_load"
        expected = {"hz": hz, "dt_s": 1 / hz, "measure_s": PILE_MEASURE, "settle_s": SETTLE,
                    "gravity_m_s2": GRAVITY, "radius_m": COIN_RADIUS, "target_mass_kg": COIN_MASS,
                    "player_mass_kg": 0.0, "target_half_height_m": COIN_HALF_HEIGHT,
                    "floor_bottom_y_m": -.25, "target_ccd": True, "coin_count": 5,
                    **PILE_DEFAULTS, **PILE_PROFILES[profile]}
        if load:
            expected.update(load_start_s=.2, load_stop_s=.45, loaded_coin_index=5)
        for key, value in expected.items():
            actual = s.get(key)
            if isinstance(value, bool):
                valid = actual is value
            else:
                try:
                    valid = math.isclose(float(actual), value, rel_tol=0.0, abs_tol=1e-7)
                except (TypeError, ValueError):
                    valid = False
            if not valid:
                raise ValueError(f"unexpected {key} for {case} at {hz} Hz: {actual}")
        force = [0.0, -800.0, 0.0] if load else ZERO
        if (not isinstance(s.get("engine"), str) or not s["engine"]
                or not close(vec(s["force_n"]), force, 1e-6)
                or not close(vec(s["target_impulse_ns"]), ZERO, 1e-7)):
            raise ValueError(f"unexpected actuator or engine settings for {case} at {hz} Hz")
        return
    if case in COIN_CASES:
        sphere = case in ("coin_sphere", "coin_sphere_excluded")
        drop = case == "coin_drop"
        expected = {"hz": hz, "dt_s": 1 / hz, "measure_s": COIN_MEASURE, "settle_s": SETTLE,
                    "gravity_m_s2": GRAVITY, "radius_m": COIN_RADIUS, "target_mass_kg": COIN_MASS,
                    "player_mass_kg": 70.0 if sphere else 0.0, "target_half_height_m": COIN_HALF_HEIGHT,
                    "floor_bottom_y_m": -0.25, "target_ccd": True,
                    "player_target_collision_excluded": case == "coin_sphere_excluded",
                    "penetration_slop_m": .02, "ccd_max_penetration_fraction": .25}
        for key, value in expected.items():
            actual = s.get(key)
            if isinstance(value, bool):
                valid = actual is value
            else:
                try:
                    valid = math.isclose(float(actual), value, rel_tol=0.0, abs_tol=1e-7)
                except (TypeError, ValueError):
                    valid = False
            if not valid:
                raise ValueError(f"unexpected {key} for {case} at {hz} Hz: {actual}")
        force = ZERO if drop else [0.0, -800.0, 0.0]
        if (not isinstance(s.get("engine"), str) or not s["engine"]
                or not close(vec(s["force_n"]), force, 1e-6)
                or not close(vec(s["target_impulse_ns"]), ZERO, 1e-7)):
            raise ValueError(f"unexpected actuator or engine settings for {case} at {hz} Hz")
        return
    on_floor = case in FLOOR_LOADS
    expected = {"hz": hz, "dt_s": 1 / hz, "measure_s": MEASURE, "settle_s": SETTLE,
                "gravity_m_s2": GRAVITY if on_floor else 0.0, "friction": .5,
                "radius_m": .25, "target_mass_kg": 1.0, "player_mass_kg": 0.0 if on_floor else 2.0}
    for key, value in expected.items():
        if not math.isclose(float(s[key]), value, rel_tol=0.0, abs_tol=1e-7):
            raise ValueError(f"unexpected {key} for {case} at {hz} Hz: {s[key]}")
    if (not isinstance(s.get("engine"), str) or not s["engine"]
            or not close(vec(s["force_n"]), FLOOR_LOADS.get(case, ZERO), 1e-6)
            or not close(vec(s["target_impulse_ns"]), ZERO if on_floor else KICK, 1e-7)):
        raise ValueError(f"unexpected actuator or engine settings for {case} at {hz} Hz")


def run_rate(godot, repo, out, hz, cases=CASES, project=None, profile="default"):
    project = project or repo
    suite = "piles" if cases == PILE_CASES else "all"
    cmd = [str(godot), "--headless", "--path", str(project), "--fixed-fps", "240", "--", f"--lab={suite}", f"--hz={hz}"]
    try:
        cp = subprocess.run(cmd, cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", timeout=20, check=False)
        (out / f"godot_{profile}_{hz}.stdout.log").write_text(cp.stdout, encoding="utf-8")
        (out / f"godot_{profile}_{hz}.stderr.log").write_text(cp.stderr, encoding="utf-8")
    except subprocess.TimeoutExpired as e:
        (out / f"godot_{profile}_{hz}.stdout.log").write_text((e.stdout or "").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), encoding="utf-8")
        (out / f"godot_{profile}_{hz}.stderr.log").write_text((e.stderr or "").decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or ""), encoding="utf-8")
        raise ValueError(f"Godot timed out at {hz} Hz (20 s)")
    if cp.returncode:
        raise ValueError(f"Godot exited {cp.returncode} at {hz} Hz; see preserved logs")
    events = []
    for line in cp.stdout.splitlines():
        if line.startswith("LAB "):
            try:
                events.append(json.loads(line[4:]))
            except json.JSONDecodeError as e:
                raise ValueError(f"invalid LAB JSON at {hz} Hz: {e}") from e
    expected = sum(1 + int(round((PILE_MEASURE if c in PILE_CASES else COIN_MEASURE if c in COIN_CASES else MEASURE) * hz)) + 1 for c in cases)
    if len(events) != expected:
        raise ValueError(f"expected {expected} LAB records at {hz} Hz, got {len(events)}; see preserved logs")
    grouped = {c: {"settings": [], "samples": []} for c in cases}
    for e in events:
        case = e.get("case")
        if case not in grouped:
            raise ValueError(f"unexpected case {case} at {hz} Hz")
        kind = e.get("kind")
        if kind == "settings":
            grouped[case]["settings"].append(e)
        elif kind == "sample":
            grouped[case]["samples"].append(e)
        else:
            raise ValueError(f"unexpected LAB record kind {kind!r}")
    for case, g in grouped.items():
        sample_count = int(round((PILE_MEASURE if case in PILE_CASES else COIN_MEASURE if case in COIN_CASES else MEASURE) * hz)) + 1
        if len(g["settings"]) != 1 or len(g["samples"]) != sample_count:
            raise ValueError(f"incomplete records for {case} at {hz} Hz")
        check_settings(case, hz, g["settings"][0], profile)
        g["samples"].sort(key=lambda s: s.get("step", -1))
        for i, s in enumerate(g["samples"]):
            if s.get("step") != i or s.get("hz") != hz or s.get("case") != case:
                raise ValueError(f"invalid sample sequence for {case} at {hz} Hz")
            if not math.isclose(float(s.get("time_s", -1)), i / hz, abs_tol=1e-9):
                raise ValueError(f"invalid sample time for {case} at step {i}")
            if case in PILE_CASES:
                active = case == "pile_load" and round(.2 * hz) <= i < round(.45 * hz)
                if not close(vec(s["outgoing_top_force_n"]), [0.0, -800.0, 0.0] if active else ZERO, 1e-6):
                    raise ValueError(f"unexpected pile force for {case} at step {i} ({hz} Hz)")
                bodies = s["coins"]
                if not isinstance(bodies, list) or len(bodies) != len(PILE_POSITIONS):
                    raise ValueError(f"invalid pile coin list for {case}")
            else:
                bodies = (s["player"], s["target"])
            for body in bodies:
                if body is None:
                    continue
                for field in ("position_m", "velocity_m_s", "angular_velocity_rad_s"):
                    vec(body.get(field))
    return events, grouped


def state(body):
    if body is None:
        raise ValueError("missing body state")
    return (vec(body["position_m"]), vec(body["velocity_m_s"]), vec(body["angular_velocity_rad_s"]))


def pair_summary(case, g):
    s = g["samples"]
    settings = g["settings"][0]
    p0, t0 = state(s[0]["player"]), state(s[0]["target"])
    p1, t1 = state(s[1]["player"]), state(s[1]["target"])
    pE, tE = state(s[-1]["player"]), state(s[-1]["target"])
    mp, mt = float(settings["player_mass_kg"]), float(settings["target_mass_kg"])
    Jp, Jt = scale(KICK, -1.0), KICK
    dp, dt = sub(p1[1], p0[1]), sub(t1[1], t0[1])
    dP = add(scale(sub(pE[1], p0[1]), mp), scale(sub(tE[1], t0[1]), mt))
    # Angular momentum about world origin; sphere inertias use declared uniform-solid-sphere model.
    r = float(settings["radius_m"])
    Ip, It = .4 * mp * r * r, .4 * mt * r * r
    L0 = add(add(scale(cross(p0[0], p0[1]), mp), scale(cross(t0[0], t0[1]), mt)), add(scale(p0[2], Ip), scale(t0[2], It)))
    LE = add(add(scale(cross(pE[0], pE[1]), mp), scale(cross(tE[0], tE[1]), mt)), add(scale(pE[2], Ip), scale(tE[2], It)))
    actual_dL = sub(LE, L0)
    # Frozen-geometry independent impulse prediction, including each impulse's moment arm.
    target_y = 1.45 if case == "pair_raised" else 1.0
    pred_dL = add(cross([-1., 1., 0.], Jp), cross([1., target_y, 0.], Jt))
    def energy(x, y):
        return .5 * mp * dot(x[1], x[1]) + .5 * mt * dot(y[1], y[1]) + .5 * Ip * dot(x[2], x[2]) + .5 * It * dot(y[2], y[2])
    dK = energy(pE, tE) - energy(p0, t0)
    energy_pred = .5 * dot(Jp, Jp) / mp + .5 * dot(Jt, Jt) / mt
    initial_ok = (close(p0[0], [-1., 1., 0.], 2e-6) and close(t0[0], [1., target_y, 0.], 2e-6)
                  and all(norm(v) <= 2e-6 for v in (p0[1], t0[1], p0[2], t0[2])))
    gates = {"player_kick": close(scale(dp, mp), Jp, 2e-5), "target_kick": close(scale(dt, mt), Jt, 2e-5),
             "total_linear_momentum": norm(dP) <= 2e-5, "angular_vs_geometry": norm(sub(actual_dL, pred_dL)) <= 2e-5,
             "energy": abs(dK - energy_pred) <= 5e-5}
    verdict = ("PASS" if all(gates.values()) else "FAIL") if initial_ok else "UNVERIFIED: initial-condition confound"
    return {
        "case": case, "hz": int(settings["hz"]), "classification": {"states": "A", "reconstructions": "C", "reference": "D"},
        "evidence": {"system_boundary": "both free spheres; no external forces or contacts", "state_source": "direct samples; step 0 baseline, endpoint at 0.2 s", "reconstruction": "linear/angular momentum and kinetic energy from sampled poses, velocities and angular velocities", "reference_assumptions": "declared impulses, frozen initial geometry, uniform solid spheres; no fit to simulation output", "uncertainty": "unknown; printed precision is not accuracy"},
        "reference": {"player_impulse_ns": Jp, "target_impulse_ns": Jt, "total_linear_impulse_ns": [0., 0., 0.], "delta_angular_momentum_ns_m": pred_dL, "delta_kinetic_energy_j": energy_pred},
        "measured": {"player_kick_ns": scale(dp, mp), "target_kick_ns": scale(dt, mt), "total_delta_momentum_ns": dP,
                     "delta_angular_momentum_ns_m": actual_dL, "delta_kinetic_energy_j": dK},
        "gates": gates, "verdict": verdict,
        "two_body_angular_closure": ("PASS" if norm(actual_dL) <= 2e-5 else "FAIL") if initial_ok else "UNVERIFIED",
        "note": "The raised geometry applies a nonzero angular impulse to the two-body boundary. This is an authored couple, not an unidentified solver residual."}


def floor_summary(case, g):
    samples = g["samples"]
    settings = g["settings"][0]
    states = [state(s["target"]) for s in samples]
    p0, pE = states[0], states[-1]
    # The box is rotation-locked, so its contact patch cannot roll.
    gaps = [pos[1] - .25 for pos, _, _ in states]
    max_slip = max(math.hypot(v[0], v[2]) for _, v, _ in states)
    max_displacement = max(math.hypot(pos[0] - p0[0][0], pos[2] - p0[0][2]) for pos, _, _ in states)
    dx, dy = sub(pE[0], p0[0])[:2]
    vx, vy = pE[1][:2]
    contacts = samples[-1]["contacts"]
    has_floor_report = any(s["contacts"] for s in samples)
    supported = has_floor_report and max(abs(gap) for gap in gaps) <= .010
    if case in ("floor_control", "floor_stick"):
        gates = {"supported": supported, "slip_speed": max_slip <= .005, "displacement": max_displacement <= .002}
    elif case == "floor_slide":
        gates = {"supported": supported, "slip_speed": max_slip >= .05,
                 "endpoint_velocity": abs(vx - .6) <= .020, "endpoint_displacement": abs(dx - .06) <= .006}
    else:
        gates = {"upward_velocity": abs(vy - 1.0) <= .025, "vertical_displacement": abs(dy - .10) <= .010,
                 "separated_endpoint": gaps[-1] > .05 and contacts == []}
    if norm(p0[1]) > .002 or abs(gaps[0]) > .010:
        verdict = "UNVERIFIED: initial-condition confound"
    elif contacts is None:
        verdict = "UNVERIFIED: missing solver reports"
    else:
        verdict = "PASS" if all(gates.values()) else "FAIL"
    return {"case": case, "hz": int(settings["hz"]), "classification": {"states": "A", "contacts": "B solver estimates", "reconstructions": "C", "reference": "D"},
            "evidence": {"system_boundary": "1 kg cube and world floor; interval 0.2 s after 0.1 s settling", "state_source": "direct sampled state; contact array is engine-reported solver estimate, not closure proof", "reconstruction": "COM displacement and velocity; rotation locked, so tangent speed equals horizontal COM speed", "reference_assumptions": "stipulated Coulomb coefficient 0.5, g=9.81 m/s^2, prescribed applied forces", "uncertainty": "unknown; printed precision is not accuracy"},
            "measured": {"initial_gap_m": gaps[0], "initial_speed_m_s": norm(p0[1]), "min_gap_m": min(gaps),
                         "end_gap_m": gaps[-1], "end_velocity_m_s": pE[1], "endpoint_dx_m": dx, "endpoint_dy_m": dy,
                         "max_tangent_displacement_m": max_displacement, "max_tangent_speed_m_s": max_slip,
                         "any_floor_report": has_floor_report, "endpoint_contact_report_count": len(contacts) if contacts is not None else None},
            "gates": gates,
            "reference": {"gravity_m_s2": GRAVITY, "friction_coefficient": float(settings.get("friction", .5)),
                          "static_threshold_n": 6., "slide_ax_m_s2": 3., "slide_vx_m_s": .6, "slide_dx_m": .06, "lift_ay_m_s2": 5., "lift_vy_m_s": 1., "lift_dy_m": .10},
            "verdict": verdict}


def pile_summary(case, g):
    samples = g["samples"]
    settings = g["settings"][0]
    min_floor = (float("inf"), None)
    min_pair = (float("inf"), None)
    first_below = None
    for step, sample in enumerate(samples):
        coins = sample["coins"]
        for i, coin in enumerate(coins):
            a = coin["position_m"]
            gap = a[1] - COIN_HALF_HEIGHT
            if gap < min_floor[0]:
                min_floor = (gap, (i + 1, step))
            if first_below is None and a[1] + COIN_HALF_HEIGHT < -.25:
                first_below = (i + 1, step)
            for j in range(i + 1, len(coins)):
                b = coins[j]["position_m"]
                gap = max(math.hypot(a[0] - b[0], a[2] - b[2]) - 2 * COIN_RADIUS,
                          abs(a[1] - b[1]) - 2 * COIN_HALF_HEIGHT)
                if gap < min_pair[0]:
                    min_pair = (gap, (i + 1, j + 1, step))
    init_ok = all(close(coin["position_m"], template, .0002) and norm(coin["velocity_m_s"]) <= .002
                  for coin, template in zip(samples[0]["coins"], PILE_POSITIONS))
    gates = {"minimum_floor_gap_ge_minus_5mm": min_floor[0] >= PENETRATION_GATE,
             "minimum_pair_gap_ge_minus_5mm": min_pair[0] >= PENETRATION_GATE,
             "no_sampled_traversal_below_slab": first_below is None}
    verdict = ("PASS" if all(gates.values()) else "FAIL") if init_ok else "UNVERIFIED: initial-condition confound"
    final_coins = samples[-1]["coins"]
    final_speed = max(norm(coin["velocity_m_s"]) for coin in final_coins)
    load_coin = final_coins[4]
    return {"case": case, "hz": int(settings["hz"]),
            "classification": {"states": "A", "contacts": "B solver estimates", "geometry": "C", "ideal_nonpenetration": "D"},
            "evidence": {"system_boundary": "five synthetic rotation-locked cylinders and static lab floor; no player, contact exceptions, or game controller",
                         "state_source": "synchronized direct world-state samples; solver contact fields are B estimates only",
                         "interval": f"{PILE_MEASURE} s from t=0 release after {SETTLE} s initialization",
                         "geometry": "nominal upright cylinders; floor signed gap y-.025; pair signed gap max(hypot(dx,dz)-.32, abs(dy)-.05)",
                         "reference_assumptions": "independent rigid nonpenetration with fixed upright axes; uncertainty unknown"},
            "measured": {"minimum_floor_gap_m": min_floor[0], "minimum_floor_gap_coin_index": min_floor[1][0],
                         "minimum_floor_gap_time_s": samples[min_floor[1][1]]["time_s"],
                         "minimum_pair_gap_m": min_pair[0], "minimum_pair_indices": min_pair[1][:2],
                         "minimum_pair_gap_time_s": samples[min_pair[1][2]]["time_s"],
                         "sampled_traversal_below_slab": first_below is not None, "first_below_slab_coin_step": first_below,
                         "initial_conditions_match_template": init_ok, "final_max_center_speed_m_s": final_speed,
                         "top_coin_endpoint_position_m": load_coin["position_m"], "top_coin_endpoint_velocity_m_s": load_coin["velocity_m_s"],
                         "raw_contact_reports_at_min_floor": samples[min_floor[1][1]]["coins"][min_floor[1][0]-1].get("contacts"),
                         "raw_contact_reports_at_min_pair": [samples[min_pair[1][2]]["coins"][k-1].get("contacts") for k in min_pair[1][:2]]},
            "gates": gates, "settings": settings,
            "verdict": verdict}


def coin_summary(case, g):
    samples = g["samples"]
    settings = g["settings"][0]
    sphere = case in ("coin_sphere", "coin_sphere_excluded")
    states = [state(sample["target"]) for sample in samples]
    bottoms = [position[1] - COIN_HALF_HEIGHT for position, _, _ in states]
    tops = [position[1] + COIN_HALF_HEIGHT for position, _, _ in states]
    contacts_by_sample = [sample.get("contacts") for sample in samples]
    if any(not isinstance(contacts, list) for contacts in contacts_by_sample):
        raise ValueError(f"missing contact array for {case}")
    floor_contacts = [any(contact.get("collider") == "Floor" for contact in contacts) for contacts in contacts_by_sample]
    player_contacts = [any(contact.get("collider") == "Player" for contact in contacts) for contacts in contacts_by_sample]
    min_index = min(range(len(bottoms)), key=bottoms.__getitem__)
    min_contacts = contacts_by_sample[min_index]
    min_floor = any(contact.get("collider") == "Floor" for contact in min_contacts)
    min_player = any(contact.get("collider") == "Player" for contact in min_contacts)
    initial = states[0]
    below_slab = [position[1] - COIN_HALF_HEIGHT < -0.25 for position, _, _ in states]
    min_bottom = bottoms[min_index]
    gates = {"min_bottom_depth_within_5mm": min_bottom >= PENETRATION_GATE,
             "no_sampled_coin_crossing_below_floor_slab": not any(below_slab)}
    initial_ok = abs(initial[0][1] - (0.65 if case == "coin_drop" else COIN_HALF_HEIGHT)) <= .005
    if sphere:
        player_states = [state(sample["player"]) for sample in samples]
        initial_player_ok = (abs(player_states[0][0][1] - 1.0) <= .005
                             and norm(player_states[0][1]) <= .005)
        initial_ok = initial_ok and initial_player_ok
    else:
        player_states = None
        initial_ok = initial_ok and all(sample["player"] is None for sample in samples)
    verdict = ("PASS" if all(gates.values()) else "FAIL") if initial_ok else "UNVERIFIED: initial-condition confound"
    return {"case": case, "hz": int(settings["hz"]),
            "classification": {"states": "A", "contacts": "B solver estimates", "geometry": "C", "ideal_nonpenetration": "D"},
            "evidence": {"system_boundary": "0.005 kg rotation-locked coin and world floor; plus 70 kg sphere for sphere cases",
                         "state_source": "direct synchronized sampled state before outgoing force; contacts are solver-reported estimates with unknown application phase",
                         "interval": f"{COIN_MEASURE} s after {SETTLE} s settling at t=0 release/load",
                         "reconstruction": "nominal coin bottom/top from center Y ± declared half-height; sampled below-slab test compares nominal bottom with floor bottom",
                         "reference_assumptions": "independent ideal nonpenetration: nominal coin bottom >= floor top Y=0; fixed diagnostic depth gate -0.005 m; no force-fit to output",
                         "uncertainty": "unknown; printed precision is not accuracy",
                         "initial_conditions": {"coin_center_y_m": initial[0][1], "coin_velocity_m_s": initial[1],
                                                "player_center_y_m": player_states[0][0][1] if player_states else None,
                                                "player_velocity_m_s": player_states[0][1] if player_states else None}},
            "measured": {"minimum_nominal_bottom_y_m": min_bottom, "minimum_nominal_top_y_m": min(tops),
                         "minimum_bottom_sample_time_s": samples[min_index]["time_s"],
                         "minimum_bottom_sample_step": samples[min_index]["step"],
                         "minimum_bottom_contact_report": min_contacts,
                         "sampled_below_floor_slab": any(below_slab),
                         "any_floor_contact_report": any(floor_contacts), "floor_contact_sample_count": sum(floor_contacts),
                         "any_player_contact_report": any(player_contacts), "player_contact_sample_count": sum(player_contacts),
                         "contacts_at_minimum_bottom": {"floor": min_floor, "player": min_player},
                         "endpoint_center_y_m": states[-1][0][1], "endpoint_velocity_m_s": states[-1][1]},
            "gates": gates,
            "reference": {"floor_top_y_m": 0.0, "floor_bottom_y_m": float(settings["floor_bottom_y_m"]),
                          "target_half_height_m": COIN_HALF_HEIGHT, "penetration_depth_gate_m": PENETRATION_GATE,
                          "gravity_m_s2": GRAVITY, "applied_force_n": vec(settings["force_n"]),
                          "target_mass_kg": COIN_MASS, "player_mass_kg": float(settings["player_mass_kg"]),
                          "contact_impulse_interpretation": "solver estimate only; not proof of momentum closure"},
            "verdict": verdict}


def make_profile_project(repo, project, out, profile):
    for name in ("project.godot", "lab.gd", "lab.tscn"):
        shutil.copy2(repo / name, project / name)
    values = {**PILE_DEFAULTS, **PILE_PROFILES[profile]}
    setting_map = {"penetration_slop_m": "penetration_slop",
                   "speculative_contact_distance_m": "speculative_contact_distance",
                   "position_steps": "position_steps", "velocity_steps": "velocity_steps",
                   "ccd_max_penetration_fraction": "continuous_cd_max_penetration"}
    override = "[physics]\n\n" + "".join(
        f"jolt_physics_3d/simulation/{path}={values[key]}\n" for key, path in setting_map.items())
    (project / "override.cfg").write_text(override, encoding="utf-8")
    (out / "profile_settings.json").write_text(json.dumps({"profile": profile, "override_cfg": override,
                                                           "settings": values}, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--pile-profile", choices=tuple(PILE_PROFILES), default=None,
                        help="run only pile_gravity/pile_load at both rates under a temporary solver profile")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parent.parent
    executable = shutil.which(str(args.godot.expanduser()))
    if executable is None:
        parser.error(f"Godot executable not found: {args.godot}")
    godot = Path(executable).resolve()
    out = args.out.expanduser().resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error(f"refusing to reuse existing output directory: {out}")
    try:
        all_groups = {}
        cases = PILE_CASES if args.pile_profile else CASES
        profile = args.pile_profile or "default"
        project_dir = (tempfile.TemporaryDirectory(prefix="pile-project-")
                       if profile != "default" else nullcontext(str(repo)))
        with project_dir as path:
            project = Path(path)
            if profile != "default":
                make_profile_project(repo, project, out, profile)
            for hz in RATES:
                _, groups = run_rate(godot, repo, out, hz, cases, project, profile)
                for case, group in groups.items():
                    all_groups[(case, hz)] = group
        results = []
        for hz in RATES:
            for case in cases:
                group = all_groups[(case, hz)]
                if case.startswith("pair_"):
                    results.append(pair_summary(case, group))
                elif case in PILE_CASES:
                    results.append(pile_summary(case, group))
                elif case in COIN_CASES:
                    results.append(coin_summary(case, group))
                else:
                    results.append(floor_summary(case, group))
        for case in ("floor_control", "floor_stick", "floor_slide", "floor_lift"):
            if case not in cases:
                continue
            r0, r1 = [next(x for x in results if x["case"] == case and x["hz"] == hz) for hz in RATES]
            s0, s1 = all_groups[(case, 120)]["samples"][0], all_groups[(case, 240)]["samples"][0]
            x0, x1 = state(s0["target"]), state(s1["target"])
            cross_ok = norm(sub(x0[0], x1[0])) <= .002 and norm(sub(x0[1], x1[1])) <= .002
            for r in (r0, r1):
                r["cross_rate_initial_conditions"] = {"position_difference_m": norm(sub(x0[0], x1[0])), "velocity_difference_m_s": norm(sub(x0[1], x1[1])), "pass": cross_ok}
                if not cross_ok:
                    r["verdict"] = "UNVERIFIED: cross-rate initial-condition confound"
            endpoint_pos = norm(sub(all_groups[(case, 120)]["samples"][-1]["target"]["position_m"], all_groups[(case, 240)]["samples"][-1]["target"]["position_m"]))
            endpoint_vel = norm(sub(all_groups[(case, 120)]["samples"][-1]["target"]["velocity_m_s"], all_groups[(case, 240)]["samples"][-1]["target"]["velocity_m_s"]))
            for r in (r0, r1):
                r["cross_rate_endpoint"] = {"position_difference_m": endpoint_pos, "velocity_difference_m_s": endpoint_vel,
                                             "pass": endpoint_pos <= .010 and endpoint_vel <= .025}
        for case in ("coin_sphere", "coin_sphere_excluded"):
            if case not in cases:
                continue
            r0, r1 = [next(x for x in results if x["case"] == case and x["hz"] == hz) for hz in RATES]
            initial_values = [all_groups[(case, hz)]["samples"][0] for hz in RATES]
            pos_diff = norm(sub(state(initial_values[0]["player"])[0], state(initial_values[1]["player"])[0]))
            vel_diff = norm(sub(state(initial_values[0]["player"])[1], state(initial_values[1]["player"])[1]))
            coin_pos_diff = abs(state(initial_values[0]["target"])[0][1] - state(initial_values[1]["target"])[0][1])
            matched = pos_diff <= .005 and vel_diff <= .005 and coin_pos_diff <= .005
            for r in (r0, r1):
                r["cross_rate_initial_conditions"] = {"player_position_difference_m": pos_diff,
                    "player_velocity_difference_m_s": vel_diff, "coin_center_y_difference_m": coin_pos_diff, "matched": matched}
                if not matched:
                    r["verdict"] = "UNVERIFIED: cross-rate initial-condition confound"
        for hz in RATES:
            if "coin_sphere" not in cases:
                break
            inc = next(x for x in results if x["case"] == "coin_sphere" and x["hz"] == hz)
            exc = next(x for x in results if x["case"] == "coin_sphere_excluded" and x["hz"] == hz)
            difference = exc["measured"]["minimum_nominal_bottom_y_m"] - inc["measured"]["minimum_nominal_bottom_y_m"]
            comparison = {"same_rate": hz, "minimum_bottom_depth_contribution_m": difference,
                          "deeper_than_fixed_5mm_gate": difference > -PENETRATION_GATE,
                          "interpretation": "A/B state contrast measures the contribution of enabling mutual collision; contact B impulse is not used as closure proof.",
                          "initial_condition_confounded": not (inc["cross_rate_initial_conditions"]["matched"]
                                                               and exc["cross_rate_initial_conditions"]["matched"])}
            inc["matched_sphere_comparison"] = dict(comparison, comparison_case="coin_sphere_excluded")
            exc["matched_sphere_comparison"] = dict(comparison, comparison_case="coin_sphere")
        summary = {"schema_version": 1, "rates_hz": list(RATES), "measure_s": MEASURE,
                   "case_measure_s": {case: PILE_MEASURE if case in PILE_CASES else COIN_MEASURE if case in COIN_CASES else MEASURE for case in cases},
                   "engines": {str(hz): all_groups[(cases[0], hz)]["settings"][0]["engine"] for hz in RATES},
                   "profile": profile, "cases": [rounded(x) for x in results]}
        # Full parsed output, including every sample and settings record, remains local to this run.
        raw = {str(hz): [e for case in cases for e in all_groups[(case, hz)]["settings"] + all_groups[(case, hz)]["samples"]] for hz in RATES}
        raw["geometric_diagnostics"] = [rounded(x) for x in results if x["case"] in PILE_CASES]
        raw["profile_settings"] = {"profile": profile, "settings": {**PILE_DEFAULTS, **PILE_PROFILES[profile]}}
        (out / "raw.json").write_text(json.dumps(raw, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (out / "latest.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        for r in results:
            verdict = r["verdict"]
            if "two_body_angular_closure" in r:
                verdict += f"; two-body angular closure: {r['two_body_angular_closure']}"
            if r["verdict"] == "FAIL":
                verdict += "; failed: " + ", ".join(k for k, passed in r["gates"].items() if not passed)
            print(f"{r['case']} @ {r['hz']} Hz: {verdict}")
        return 0  # A complete experiment can record real physics failures.
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as e:
        print(f"experiment runner: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
