#!/usr/bin/env python3
"""Run reproducible larger-coin capacity sweeps and reconstruct geometry from streamed traces."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile

from run_experiments import PILE_DEFAULTS, PILE_PROFILES, make_profile_project

POSITIONS = ((-.19, .025, 0.), (.19, .025, 0.), (0., .025, .36),
             (0., .077, .10), (0., .129, .10))
RADIUS, HALF_HEIGHT, MASS = .16, .025, .005
TILE = 1.2
MOUND_PITCH, MOUND_LEVELS = .34, 4
MEASURE, SETTLE, TAIL = 1.5, .1, .15
FLOOR_GATE = PAIR_GATE = .005
SPEED_GATE = .12
INITIAL_POS_GATE, INITIAL_SPEED_GATE = .0002, .002
RECORD = struct.Struct('<6f')


def grid_shape(n):
    groups = n // len(POSITIONS)
    cols = math.isqrt(groups - 1) + 1
    return groups, cols, (groups + cols - 1) // cols


def grid_centers(n):
    groups, cols, rows = grid_shape(n)
    return [((g % cols - (cols - 1) / 2) * TILE, (g // cols - (rows - 1) / 2) * TILE) for g in range(groups)]


def mound_layers(n):
    side = 1
    while True:
        capacities = [j * (j + 1) // 2 for j in range(side, max(0, side - MOUND_LEVELS), -1)]
        if sum(capacities) >= n:
            break
        side += 1
    layers = []
    for count in capacities:
        take = min(count, n)
        layers.append(take)
        n -= take
        if n == 0:
            break
    return side, layers


def mound_template(side, layer_counts):
    result = []
    row_pitch = MOUND_PITCH * math.sqrt(3) / 2
    for k, count in enumerate(layer_counts):
        width = side - k
        pairs = []
        for q in range(width):
            for r in range(width - q):
                a, b = 3 * q - (width - 1), 3 * r - (width - 1)
                pairs.append((a * a + a * b + b * b, q, r))
        pairs.sort()
        for _, q, r in reversed(pairs[:count]):
            x = MOUND_PITCH * (q + .5 * r + .5 * k - .5 * (side - 1))
            z = row_pitch * (r + k / 3. - (side - 1) / 3.)
            result.append((x, HALF_HEIGHT + .052 * k, z))
    return result


def template(n, tiles):
    if tiles:
        return [(ox + x, y, oz + z) for ox, oz in tiles for x, y, z in POSITIONS]
    return [*POSITIONS, *((0., .129 + (i - 4) * .052, .10) for i in range(5, n))]


def cpu_report():
    try:
        for line in Path('/proc/cpuinfo').read_text(errors='replace').splitlines():
            if line.lower().startswith('model name'):
                value = line.split(':', 1)[1].strip()
                return value[:160]
    except OSError:
        pass
    return platform.processor() or None


def check_settings(settings, profile, layout, n, hz, load, mode):
    exact = {'layout': layout, 'coins': n, 'hz': hz, 'load': load, 'mode': mode,
             'phase': 'synchronized body state before outgoing command',
             'coin_rotation_locked': True, 'coin_ccd': True, 'coin_sleep_enabled': False}
    for name, value in exact.items():
        if settings[name] != value:
            raise ValueError(f'unexpected {name}: {settings[name]} (expected {value})')
    width, depth = 9., 7.
    if layout == 'grid':
        _, cols, rows = grid_shape(n)
        width, depth = max(width, cols * TILE + 1.), max(depth, rows * TILE + 1.)
    loaded_count = mound_layers(n)[1][-1] if load == 'patch' else 1 if load == 'top' else 0
    numbers = {'gravity_m_s2': 9.81, 'coin_radius_m': RADIUS, 'coin_height_m': 2 * HALF_HEIGHT,
               'coin_mass_kg': MASS, 'floor_top_y_m': 0., 'floor_bottom_y_m': -.25,
               'floor_width_m': width, 'floor_depth_m': depth, 'settle_s': SETTLE, 'measure_s': MEASURE,
               'load_start_s': .2, 'load_stop_s': .45, 'top_force_y_n': -800. if load in ('top', 'patch') else 0.,
               'loaded_coin_count': loaded_count,
               'first_loaded_coin_index': (n - loaded_count + 1 if loaded_count else 0),
               **PILE_DEFAULTS, **PILE_PROFILES[profile]}
    for name, value in numbers.items():
        if not math.isclose(settings[name], value, rel_tol=1e-7, abs_tol=1e-7):
            raise ValueError(f'unexpected {name}: {settings[name]} (expected {value})')
    if not isinstance(settings.get('engine'), str) or not settings['engine']:
        raise ValueError('missing engine version')


def execute(godot, project, out, profile, layout, n, hz, load, trace=None):
    mode = 'geometry' if trace is not None else 'timing'
    log = out / f'{profile}-{layout}-{n}-{hz}-{load}-{mode}.log'
    args = [str(godot), '--headless', '--path', str(project), '--script', 'res://tools/coin_capacity.gd',
            '--fixed-fps', str(hz), '--', f'--layout={layout}', f'--coins={n}', f'--hz={hz}', f'--load={load}',
            f'--trace={trace}' if trace is not None else '--timing']
    with log.open('x', encoding='utf-8') as stream:
        try:
            subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT, check=True, timeout=45)
        except subprocess.SubprocessError as exc:
            raise RuntimeError(f'{log.name}: {exc}') from exc
    records = []
    with log.open(encoding='utf-8') as stream:
        for line in stream:
            if line.startswith('CAPACITY '):
                records.append(json.loads(line.removeprefix('CAPACITY ')))
            elif line.startswith(('SCRIPT ERROR:', 'ERROR:')):
                raise RuntimeError(f'{log.name}: {line.strip()}')
    if len(records) != 2 or records[0].get('kind') != 'settings' or records[1].get('kind') != 'completed':
        raise ValueError(f'invalid CAPACITY records in {log.name}')
    settings, completed = records
    check_settings(settings, profile, layout, n, hz, load, mode)
    if completed.get('frames') != round(MEASURE * hz) + 1:
        raise ValueError(f'invalid frame count in {log.name}')
    return settings, completed, log.name


def vertical_sweep(state, peak):
    order = sorted(state, key=lambda row: row[1])
    for i, (x, y, z, *_v) in enumerate(order):
        for j in range(i + 1, len(order)):
            neighbor = order[j]
            vertical = 2 * HALF_HEIGHT - (neighbor[1] - y)
            if vertical <= peak:
                break
            peak = max(peak, min(vertical, 2 * RADIUS - math.hypot(neighbor[0] - x, neighbor[2] - z)))
    return peak


def grid_overlaps(state, peak, frame_contained):
    if not frame_contained:
        return footprint_overlaps(state, peak)
    for i, (x, y, z, *_v) in enumerate(state):
        tile_end = (i // 5 + 1) * 5
        for j in range(i + 1, tile_end):
            neighbor = state[j]
            vertical = 2 * HALF_HEIGHT - abs(neighbor[1] - y)
            if vertical > peak:
                peak = max(peak, min(vertical, 2 * RADIUS - math.hypot(neighbor[0] - x, neighbor[2] - z)))
    return peak


def footprint_overlaps(state, peak):
    # Only neighboring diameter bins can contain overlapping horizontal projections.
    bins = {}
    for row in state:
        x, y, z = row[:3]
        bx = math.floor(x / (2 * RADIUS))
        bz = math.floor(z / (2 * RADIUS))
        for a in range(bx - 1, bx + 2):
            for b in range(bz - 1, bz + 2):
                for neighbor in bins.get((a, b), ()):
                    vertical = 2 * HALF_HEIGHT - abs(neighbor[1] - y)
                    if vertical > peak:
                        peak = max(peak, min(vertical, 2 * RADIUS - math.hypot(neighbor[0] - x, neighbor[2] - z)))
        bins.setdefault((bx, bz), []).append(row)
    return peak


def floor_footprint(x, z, half_width, half_depth):
    x, z = abs(x), abs(z)
    if x + RADIUS <= half_width and z + RADIUS <= half_depth:
        return 'inside'
    dx, dz = max(0., x - half_width), max(0., z - half_depth)
    # Distance to the closest point of the rectangle, not overlap of the two AABBs.
    return 'overhang' if dx * dx + dz * dz < RADIUS * RADIUS else 'outside'


def floor_event(frame, i, hz, x, y, z, vy):
    return {'step': frame, 'coin_index': i + 1, 'time_s': frame / hz,
            'center_x_m': x, 'center_y_m': y, 'center_z_m': z, 'vertical_velocity_m_s': vy}


def reconstruct(trace, settings, layout, n, hz, *, duration_s=MEASURE, tail_s=TAIL):
    frames = round(duration_s * hz) + 1
    frame_bytes = RECORD.size * n
    expected = frames * frame_bytes
    if trace.stat().st_size != expected:
        raise ValueError(f'{trace.name}: expected {expected} bytes')
    fw, fd, top, bottom = (settings[k] for k in ('floor_width_m', 'floor_depth_m', 'floor_top_y_m', 'floor_bottom_y_m'))
    half_width, half_depth = fw / 2, fd / 2
    tiles = grid_centers(n) if layout == 'grid' else ()
    if layout == 'mound':
        side, layer_counts = mound_layers(n)
        poses = mound_template(side, layer_counts)
    else:
        poses = template(n, tiles)
        layer_counts = None
    peak_floor = peak_pair = final_height = tail_speed = initial_pos_err = initial_speed = 0.
    first_overhang = first_floor_exit = None
    first_below_slab_off_floor = first_below_slab_over_floor = first_slab_traversal = None
    seen_above_with_footprint = [False] * n
    contained = True
    tail_start = round((duration_s - tail_s) * hz)
    with trace.open('rb') as stream:
        for frame in range(frames):
            state = list(RECORD.iter_unpack(stream.read(frame_bytes)))
            frame_contained = True
            for i, row in enumerate(state):
                if not all(map(math.isfinite, row)):
                    raise ValueError(f'{trace.name}: non-finite state for coin {i + 1} at frame {frame}')
                x, y, z, vx, vy, vz = row
                if frame == 0:
                    initial_pos_err = max(initial_pos_err, math.dist((x, y, z), poses[i]))
                    initial_speed = max(initial_speed, math.hypot(vx, vy, vz))
                if frame >= tail_start:
                    tail_speed = max(tail_speed, math.hypot(vx, vy, vz))
                if frame == frames - 1:
                    final_height = max(final_height, y + HALF_HEIGHT)
                footprint = floor_footprint(x, z, half_width, half_depth)
                below_slab = y + HALF_HEIGHT < bottom
                if footprint != 'inside':
                    frame_contained = False
                if footprint == 'outside':
                    seen_above_with_footprint[i] = False
                    if first_floor_exit is None:
                        first_floor_exit = floor_event(frame, i, hz, x, y, z, vy)
                    if below_slab and first_below_slab_off_floor is None:
                        first_below_slab_off_floor = floor_event(frame, i, hz, x, y, z, vy)
                else:
                    if footprint == 'overhang' and first_overhang is None:
                        first_overhang = floor_event(frame, i, hz, x, y, z, vy)
                    peak_floor = max(peak_floor, top - (y - HALF_HEIGHT))
                    if y - HALF_HEIGHT >= top:
                        seen_above_with_footprint[i] = True
                    if below_slab:
                        if first_below_slab_over_floor is None:
                            first_below_slab_over_floor = floor_event(frame, i, hz, x, y, z, vy)
                        if first_slab_traversal is None and seen_above_with_footprint[i]:
                            first_slab_traversal = floor_event(frame, i, hz, x, y, z, vy)
                if tiles:
                    gx, gz = tiles[i // 5]
                    if abs(x - gx) + RADIUS > TILE / 2 or abs(z - gz) + RADIUS > TILE / 2:
                        frame_contained = False
            contained &= frame_contained
            if tiles:
                peak_pair = grid_overlaps(state, peak_pair, frame_contained)
            elif layout == 'mound':
                peak_pair = footprint_overlaps(state, peak_pair)
            else:
                peak_pair = vertical_sweep(state, peak_pair)
    return {'peak_floor_overlap_m': peak_floor, 'peak_pair_overlap_m': peak_pair,
            'slab_traversal': first_slab_traversal is not None, 'first_slab_traversal': first_slab_traversal,
            'first_overhang': first_overhang, 'first_floor_exit': first_floor_exit,
            'first_below_slab_off_floor': first_below_slab_off_floor,
            'first_below_slab_over_floor': first_below_slab_over_floor,
            'contained': contained, 'mound_initial_layer_counts': layer_counts,
            'final_height_above_floor_m': final_height, 'initial_template_error_m': initial_pos_err,
            'initial_speed_m_s': initial_speed, 'tail_max_center_speed_m_s': tail_speed}


def geometry_gates(metrics):
    return {'floor_overlap': metrics['peak_floor_overlap_m'] <= FLOOR_GATE,
            'pair_overlap': metrics['peak_pair_overlap_m'] <= PAIR_GATE,
            # Even when the entry path cannot be resolved, being below the slab while over it fails.
            'no_slab_traversal': metrics['first_below_slab_over_floor'] is None,
            'containment': metrics['contained'],
            'tail_speed': metrics['tail_max_center_speed_m_s'] < SPEED_GATE,
            'initial_pose': metrics['initial_template_error_m'] <= INITIAL_POS_GATE,
            'initial_speed': metrics['initial_speed_m_s'] <= INITIAL_SPEED_GATE}


def timing_summary(ticks, hz, log):
    if not isinstance(ticks, list) or len(ticks) != round(MEASURE * hz) or any(
            not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0 for x in ticks):
        raise ValueError(f'invalid timing samples in {log}')
    ordered = sorted(ticks)
    p95 = ordered[math.ceil(.95 * len(ordered)) - 1]
    budget = 1_000_000 / hz
    return {'samples_us': len(ordered), 'p95_us': p95, 'p99_us': ordered[math.ceil(.99 * len(ordered)) - 1],
            'max_us': ordered[-1], 'budget_us': budget, 'p95_pass': p95 <= budget}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--godot', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--layout', choices=('stack', 'grid', 'mound'), required=True)
    p.add_argument('--coins', type=int, nargs='+', required=True)
    p.add_argument('--rates', type=int, nargs='+', default=[120, 240])
    p.add_argument('--profile', choices=(*PILE_PROFILES, 'both'), default='default')
    p.add_argument('--load', choices=('gravity', 'top', 'patch', 'both', 'all'), default='gravity')
    p.add_argument('--timing', action='store_true')
    a = p.parse_args()
    repo = Path(__file__).resolve().parent.parent
    godot = shutil.which(str(a.godot.expanduser()))
    if not godot:
        p.error(f'Godot executable not found: {a.godot}')
    if any(n < 5 for n in a.coins) or any(h not in (120, 240) for h in a.rates):
        p.error('coin counts must be at least 5; rates must be 120 or 240')
    if len(set(a.coins)) != len(a.coins) or len(set(a.rates)) != len(a.rates):
        p.error('coin counts and tick rates must not repeat')
    godot = Path(godot).resolve()
    if a.layout == 'grid' and (any(n % 5 for n in a.coins) or a.load != 'gravity'):
        p.error('grid requires coin counts divisible by five and gravity-only load')
    if a.layout != 'mound' and a.load in ('patch', 'all'):
        p.error('patch and all loads require mound layout')
    out = a.out.expanduser().resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        p.error(f'refusing to reuse existing output directory: {out}')
    profiles = ('default', 'slop-1mm') if a.profile == 'both' else (a.profile,)
    loads = {'both': ('gravity', 'top'), 'all': ('gravity', 'top', 'patch')}.get(a.load, (a.load,))
    cases = []
    with tempfile.TemporaryDirectory(prefix='capacity-project-') as td:
        base = Path(td)
        for profile in profiles:
            project = repo
            if profile != 'default':
                project = base / profile
                project.mkdir()
                make_profile_project(repo, project, out, profile)
                probe = project / 'tools' / 'coin_capacity.gd'
                probe.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(repo / 'tools' / 'coin_capacity.gd', probe)
            for n in a.coins:
                for hz in a.rates:
                    for load in loads:
                        stem = f'{profile}-{a.layout}-{n}-{hz}-{load}'
                        trace = out / f'{stem}.f32'
                        settings, _, log = execute(godot, project, out, profile, a.layout, n, hz, load, trace)
                        metrics = reconstruct(trace, settings, a.layout, n, hz)
                        gates = geometry_gates(metrics)
                        geometry = ('UNVERIFIED' if not gates['initial_pose'] or not gates['initial_speed']
                                    else 'PASS' if all(gates.values()) else 'FAIL')
                        artifacts = {'trace': trace.name, 'geometry_log': log}
                        timing = None
                        if a.timing:
                            ts, done, timing_log = execute(godot, project, out, profile, a.layout, n, hz, load)
                            if ts != dict(settings, mode='timing'):
                                raise ValueError(f'fixture changed between timing and geometry in {timing_log}')
                            timing = timing_summary(done['tick_us'], hz, timing_log)
                            artifacts['timing_log'] = timing_log
                        verdict = 'FAIL' if geometry == 'PASS' and timing and not timing['p95_pass'] else geometry
                        cases.append({'profile': profile, 'layout': a.layout, 'coins': n, 'hz': hz, 'load': load,
                                      'settings': settings, 'artifacts': artifacts, 'metrics': metrics, 'gates': gates,
                                      'geometry_verdict': geometry, 'timing': timing, 'verdict': verdict})
                        line = (f'{profile} N={n} {hz} Hz {load}: floor={metrics["peak_floor_overlap_m"]*1000:.3f} mm '
                                f'pair={metrics["peak_pair_overlap_m"]*1000:.3f} mm geometry={geometry}')
                        failed_gates = [gate for gate, passed in gates.items() if not passed]
                        if failed_gates:
                            line += ' (' + ', '.join(failed_gates) + ')'
                        if timing:
                            line += f' timing_p95={timing["p95_us"]/1000:.3f} ms {"PASS" if timing["p95_pass"] else "FAIL"}'
                        print(line, flush=True)
    summary = {'schema_version': 2,
               'provenance': {'os': platform.system() + ' ' + platform.release(), 'cpu': cpu_report(),
                              'graphics': 'none (headless; no graphics claim)', 'python': platform.python_version()},
               'evidence': {'A': 'world centers and linear velocities as six little-endian float32 values per coin per sample',
                            'B': 'no contact estimates used', 'C': 'signed nominal geometry and nearest-rank wall-time quantiles',
                            'D': 'rigid upright cylinder nonpenetration; no solver-derived reference',
                            'finite_floor': 'a crossing requires above-floor then below-slab samples with no sampled footprint exit in between; a below-slab sample under the floor fails even if its entry path is unknown',
                            'timing': 'consecutive uncapped headless physics-frame callbacks; no geometry recording; microseconds',
                            'sample_phase': 'before outgoing command; elapsed seconds are sample index divided by tick rate',
                            'uncertainty': 'physical and machine variability unknown; sampling may miss sub-tick peaks'},
               'profile': a.profile, 'layout': a.layout, 'rates_hz': a.rates, 'loads': loads, 'cases': cases}
    (out / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, RuntimeError) as e:
        print(f'capacity runner: {e}', file=sys.stderr)
        raise SystemExit(2)
