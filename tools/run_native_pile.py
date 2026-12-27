#!/usr/bin/env python3
"""Replay a coin mound under the game's native GroupTrial Push at 120 Hz."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import struct
import subprocess
import sys

from run_capacity import RECORD, cpu_report, geometry_gates, mound_layers, mound_template, reconstruct

BOOTSTRAP_COINS, HZ, REPEATS = 16, 120, 3
DURATION, BURN, TAIL = 4., .75, .4
STEPS = round(DURATION * HZ)
FORCE = struct.Struct('<3f')
NATIVE_FILES = ('project.godot', 'levels/fixed_anchor.tscn', 'levels/fixed_anchor.gd',
                'levels/group_trial.gd', 'allomancy/push.gd')


def check_settings(settings, mode, coins):
    exact = {'push_mode': mode, 'coins': coins, 'bootstrap_coins': BOOTSTRAP_COINS,
             'hz': HZ, 'physics_engine': 'Jolt Physics', 'coin_ccd': True, 'coin_sleep_enabled': False}
    expected = {'duration_s': DURATION, 'burn_s': BURN, 'tail_s': TAIL, 'gravity_m_s2': 9.81,
                'run_limit_m_s': 8., 'run_cap_n': 1200., 'coin_mass_kg': .005, 'coin_radius_m': .16,
                'coin_height_m': .05, 'floor_top_y_m': 0., 'player_mass_kg': 70.}
    for key, value in exact.items():
        if settings[key] != value:
            raise ValueError(f'unexpected native {key}: {settings[key]} (expected {value})')
    for key, value in expected.items():
        if not math.isclose(settings[key], value, rel_tol=0., abs_tol=1e-6):
            raise ValueError(f'unexpected native {key}: {settings[key]} (expected {value})')
    if math.dist(settings['player_initial_center_m'], (0., 1., -.8)) > 1e-6:
        raise ValueError('native player did not start at the shared pile offset')


def command_summary(path, mode, coins):
    if path.stat().st_size != STEPS * coins * FORCE.size:
        raise ValueError('unexpected number of authored force records')
    active_steps = set()
    peak = 0.
    tick_bytes = coins * FORCE.size
    with path.open('rb') as trace:
        for step in range(STEPS):
            for force in FORCE.iter_unpack(trace.read(tick_bytes)):
                magnitude = math.hypot(*force)
                if not math.isfinite(magnitude):
                    raise ValueError(f'non-finite authored force at step {step}')
                if magnitude > 0.:
                    active_steps.add(step)
                    peak = max(peak, magnitude)
    if bool(active_steps) != (mode == 'on') or any(step >= round(BURN * HZ) for step in active_steps):
        raise ValueError(f'authored force does not match the {mode} control and native burn window')
    return {'nonzero_ticks': len(active_steps), 'peak_authored_coin_force_n': peak}


def measured_clock(done):
    ticks = done['tick_us']
    if (done['frames'] != STEPS + 1 or done['last_engine_frame'] - done['first_engine_frame'] != STEPS
            or len(ticks) != STEPS or any(not math.isfinite(x) or x <= 0 for x in ticks)
            or not all(math.isclose(done[key], 1 / HZ, rel_tol=0., abs_tol=1e-7) for key in ('dt_min_s', 'dt_max_s'))):
        raise ValueError('the native clock trace has a missing or invalid interval')
    return {'sample_frames': done['frames'], 'physics_steps': STEPS, 'simulated_s': DURATION,
            'dt_min_s': done['dt_min_s'], 'dt_max_s': done['dt_max_s'],
            'instrumented_wall_median_us': statistics.median(ticks),
            'instrumented_wall_p99_us': sorted(ticks)[math.ceil(.99 * STEPS) - 1]}


def run_one(godot, game, probe, template, folder, mode, coins):
    folder.mkdir()
    env = dict(os.environ, MISTBORN_NATIVE_PUSH=mode, MISTBORN_NATIVE_OUTPUT=str(folder),
               MISTBORN_NATIVE_TEMPLATE=str(template))
    args = [godot, '--headless', '--fixed-fps', str(HZ), '--path', str(game), '--script', str(probe), '--',
            '--benchmark', '--setup=stress-contained', f'--contained-coins={BOOTSTRAP_COINS}',
            f'--hz={HZ}', '--speed-limit=8']
    log = folder / 'godot.log'
    with log.open('w', encoding='utf-8') as output:
        proc = subprocess.run(args, stdout=output, stderr=subprocess.STDOUT, env=env, timeout=30)
    settings = done = native = None
    for line in log.read_text(encoding='utf-8').splitlines():
        if line.startswith(('SCRIPT ERROR:', 'ERROR:')):
            raise ValueError(f'{log}: {line}')
        if line.startswith('NATIVE '):
            row = json.loads(line.removeprefix('NATIVE '))
            if row['kind'] == 'settings' and settings is None:
                settings = row
            elif row['kind'] == 'completed' and done is None:
                done = row
            else:
                raise ValueError(f'{log}: duplicate or unexpected native record')
        if line.startswith('COIN_GROUP '):
            if native is not None:
                raise ValueError(f'{log}: multiple native benchmark reports')
            native = json.loads(line.removeprefix('COIN_GROUP '))
    if (settings is None or done is None or native is None or proc.returncode not in (0, 1)
            or native['pass'] != (proc.returncode == 0) or native['steps'] != STEPS
            or native['coins'] != coins or native['targets'] != coins or native['blocks'] != 0
            or native['setup'] != 'stress-contained'):
        raise ValueError(f'incomplete or mismatched native report; see {log}')
    check_settings(settings, mode, coins)
    if not math.isfinite(native['peak_speed_m_s']) or not math.isfinite(settings['max_linear_velocity_m_s']):
        raise ValueError(f'{log}: non-finite native speed diagnostic')
    state_path = folder / 'world.f32'
    geometry = reconstruct(state_path, settings, 'mound', coins, HZ, duration_s=DURATION, tail_s=TAIL)
    gates = geometry_gates(geometry)
    clock = measured_clock(done)
    actuation = command_summary(folder / 'authored-force.f32', mode, coins)
    verdict = ('UNVERIFIED' if not gates['initial_pose'] or not gates['initial_speed']
               else 'PASS' if native['pass'] and all(gates.values()) else 'FAIL')
    print(f'{folder.name}: native={native["pass"]} strict={verdict}; floor={geometry["peak_floor_overlap_m"]*1000:.3f} mm; '
          f'pair={geometry["peak_pair_overlap_m"]*1000:.3f} mm; Push ticks={actuation["nonzero_ticks"]}; '
          f'peak coin speed={native["peak_speed_m_s"]:.3f} m/s', flush=True)
    return {'trial': folder.name, 'mode': mode, 'settings': settings, 'clock': clock, 'actuation': actuation,
            'geometry': geometry, 'gates': gates, 'native': native, 'verdict': verdict}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--godot', required=True)
    p.add_argument('--game', required=True, type=Path, help='native game project directory with imported assets')
    p.add_argument('--game-commit', required=True, help='commit used to stage the unchanged game project')
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--coins', type=int, default=BOOTSTRAP_COINS, help=f'mound size ({BOOTSTRAP_COINS} or more)')
    a = p.parse_args()
    if a.coins < BOOTSTRAP_COINS:
        p.error(f'--coins must be at least {BOOTSTRAP_COINS}')
    executable = shutil.which(a.godot)
    if not executable:
        p.error('Godot executable was not found')
    if not re.fullmatch(r'[0-9a-f]{40}', a.game_commit):
        p.error('--game-commit must identify the complete source commit')
    game = a.game.resolve()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    hashes = {name: hashlib.sha256((game / name).read_bytes()).hexdigest() for name in NATIVE_FILES}
    probe = Path(__file__).resolve().with_name('native_pile_probe.gd')
    template_file = out / 'template.json'
    template_file.write_text(json.dumps(mound_template(*mound_layers(a.coins)), indent=2) + '\n', encoding='utf-8')
    result = {'game_commit': a.game_commit, 'game_file_sha256': hashes, 'hardware': cpu_report(),
              'os': platform.freedesktop_os_release().get('PRETTY_NAME'), 'headless': True, 'awake_target_bodies': a.coins,
              'timing_interpretation': 'wall intervals between callbacks with tracing enabled; not Hal capacity',
              'runs': []}
    baseline = None
    for mode in ('off', 'on'):
        for rep in range(1, REPEATS + 1):
            folder = out / f'{mode}-{rep}'
            case = run_one(executable, game, probe, template_file, folder, mode, a.coins)
            with (folder / 'world.f32').open('rb') as stream:
                first_frame = stream.read(a.coins * RECORD.size)
            common = {k: v for k, v in case['settings'].items() if k not in ('kind', 'push_mode')}
            if baseline is None:
                baseline = (common, first_frame)
            elif (common, first_frame) != baseline:
                raise ValueError(f'{folder.name}: the paired fixture changed before the first outgoing command')
            result['runs'].append(case)
    (out / 'summary.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f'native pile replay: {exc}', file=sys.stderr)
        raise SystemExit(2) from exc
