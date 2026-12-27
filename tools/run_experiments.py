#!/usr/bin/env python3
"""Run and summarize reproducible free-pair and floor experiments in Godot."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

CASES = ("pair_central", "pair_raised", "floor_control", "floor_stick", "floor_slide", "floor_lift")
RATES = (120, 240)
MEASURE = 0.2
SETTLE = 0.1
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


def check_settings(case, hz, s):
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


def run_rate(godot, repo, out, hz):
    cmd = [str(godot), "--headless", "--path", str(repo), "--fixed-fps", "240", "--", "--lab=all", f"--hz={hz}"]
    try:
        cp = subprocess.run(cmd, cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", timeout=20, check=False)
        (out / f"godot_{hz}.stdout.log").write_text(cp.stdout, encoding="utf-8")
        (out / f"godot_{hz}.stderr.log").write_text(cp.stderr, encoding="utf-8")
    except subprocess.TimeoutExpired as e:
        (out / f"godot_{hz}.stdout.log").write_text((e.stdout or "").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), encoding="utf-8")
        (out / f"godot_{hz}.stderr.log").write_text((e.stderr or "").decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or ""), encoding="utf-8")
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
    expected = len(CASES) * (1 + hz // 5 + 1)
    if len(events) != expected:
        raise ValueError(f"expected {expected} LAB records at {hz} Hz, got {len(events)}; see preserved logs")
    grouped = {c: {"settings": [], "samples": []} for c in CASES}
    for e in events:
        case = e.get("case")
        if case not in grouped:
            raise ValueError(f"unexpected case {case!r} at {hz} Hz")
        kind = e.get("kind")
        if kind == "settings":
            grouped[case]["settings"].append(e)
        elif kind == "sample":
            grouped[case]["samples"].append(e)
        else:
            raise ValueError(f"unexpected LAB record kind {kind!r}")
    for case, g in grouped.items():
        if len(g["settings"]) != 1 or len(g["samples"]) != hz // 5 + 1:
            raise ValueError(f"incomplete records for {case} at {hz} Hz")
        check_settings(case, hz, g["settings"][0])
        g["samples"].sort(key=lambda s: s.get("step", -1))
        for i, s in enumerate(g["samples"]):
            if s.get("step") != i or s.get("hz") != hz or s.get("case") != case:
                raise ValueError(f"invalid sample sequence for {case} at {hz} Hz")
            if not math.isclose(float(s.get("time_s", -1)), i / hz, abs_tol=1e-9):
                raise ValueError(f"invalid sample time for {case} at step {i}")
            for body in (s.get("player"), s.get("target")):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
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
        for hz in RATES:
            _, groups = run_rate(godot, repo, out, hz)
            for case, group in groups.items():
                all_groups[(case, hz)] = group
        results = []
        for hz in RATES:
            for case in CASES:
                group = all_groups[(case, hz)]
                results.append(pair_summary(case, group) if case.startswith("pair_") else floor_summary(case, group))
        for case in ("floor_control", "floor_stick", "floor_slide", "floor_lift"):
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
        summary = {"schema_version": 1, "rates_hz": list(RATES), "measure_s": MEASURE,
                   "engines": {str(hz): all_groups[("pair_central", hz)]["settings"][0]["engine"] for hz in RATES},
                   "cases": [rounded(x) for x in results]}
        # Full parsed output, including every sample and settings record, remains local to this run.
        raw = {str(hz): [e for case in CASES for e in all_groups[(case, hz)]["settings"] + all_groups[(case, hz)]["samples"]] for hz in RATES}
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
