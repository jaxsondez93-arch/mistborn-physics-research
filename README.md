# Mistborn Primitive Lab

An unofficial Godot/Jolt research room for separating a fictional Push/Pull command from ordinary rigid-body physics. It uses a slab floor, boxes, and spheres. No game assets or private source files are needed. This is separate from the [main Mistborn sandbox](https://github.com/jaxsondez93-arch/mistborn); the play actuator is a small reference rule, not a copy or validation of the main game's controller.

## Play or select a fixture

Use Godot 4.8 with Jolt. Open `project.godot` and run the project, or use `godot --path .` from this checkout. In Play, move the blue box with **WASD**, Push the orange body with **Space**, Pull with **Q**, and reset with **R**. Use the menu to run either free-pair geometry or the floor control, stick, slide, or lift fixture. The readout shows observed target velocity, not a solver verdict. The lab allows the desktop's idle screen blanking.

## Reproduce the experiments

```sh
out=$(mktemp -d)
python3 tools/run_experiments.py --godot godot --out "$out/run"
```

Both rates use the same 0.1 s without commands and the same subsequent 0.2 s observation window. The free-pair tests apply one prescribed pair of impulses, without gravity or contacts. The raised test deliberately uses different lines of action: it should balance linear impulse, not two-body angular momentum. Its measured angular change can be compared with the independently prescribed couple. On the floor, each box is rotation-locked and has one configured Coulomb friction coefficient, so the horizontal motion of the box is also its tangential point motion. Prescribed floor loads are not measured or live Allomancy forces.

Samples record position and linear/angular velocity in world coordinates before the outgoing command (**A**). Raw Jolt contact reports are **B** estimates; their exact application phase is not known. The Python runner reconstructs momentum, energy, nominal signed clearance and slip from the recorded state (**C**) and compares them with independent predictions from the prescribed test inputs (**D**). Unknown uncertainty is not inferred from printed precision. The floor tests do not establish exact contact impulse closure, a calibrated friction law for all inputs, or the cause of failures in the main game.

The same runner also includes `coin_drop`, `coin_load`, `coin_sphere`, and `coin_sphere_excluded` in its normal `--lab=all` run. Coin fixtures settle for 0.1 s and measure for 0.5 s (the original fixtures remain 0.2 s). The drop has gravity but no authored load; the other coin cases use a prescribed 800 N downward load. The sphere pair compares otherwise matched 70 kg sphere/coin fixtures with and without their mutual collision exception, at each tick rate. Results report nominal signed coin bottom/top positions, sampled floor-slab crossing, and raw floor/Player contact incidence, including reports at the minimum-bottom sample. A fixed -5 mm nominal bottom-depth gate and ideal no-penetration reference are diagnostics, not proof that a solver contact report closes momentum. Geometry failures remain valid completed run data. Compare rates only within the same fixture; the sphere-exclusion comparison is same-rate, and any initial-condition mismatch is marked separately. To reproduce all fixtures, use the command above; no extra flag is needed.

## Synthetic coin-pile profile replay

The normal `--lab=all` run now includes `pile_gravity` and `pile_load` at 120 and 240 Hz. The five rotation-locked cylinders have declared template centers and use the synthetic lab floor; there is no player, collision exception, game controller, or claim that this reproduces an actual game pile. Gravity is held off during the 0.1 s initialization, then the fixtures are sampled synchronously for 0.75 s. The load fixture prescribes a -800 N world-Y force on coin 5 only over [0.20, 0.45) s; the gravity fixture has no authored force.

The runner reports the nominal floor and fixed-upright pair clearances, most-negative values and locations, initial template conformance, sampled slab traversal, and endpoint speed. Those are C reconstructions compared with independent D nonpenetration geometry; raw contact reports are B solver estimates, not proof of closure. Unknown uncertainty remains unknown. Failed geometric gates remain recorded and do not change the production game's solver settings.

Replay only the pile fixtures at both rates:

```sh
python3 tools/run_experiments.py --godot godot --pile-profile slop-1mm --out "$(mktemp -d)/slop-1mm"
```

The initial comparison used `default`, `slop-1mm`, `speculative-2mm`, `thin-contacts`, and `thin-contacts-iter`. See `--help` for later iteration profiles. Non-default profiles run in an isolated temporary project made from `project.godot`, `lab.gd`, and `lab.tscn`, with the exact `override.cfg` and requested settings preserved in `profile_settings.json`; the observed settings are validated before results are written. The scheduled report keeps its default verdicts under `cases` and reruns `slop-1mm` under `pile_slop_1mm`. The `slop-1mm` profile only changes Jolt's contact-position correction slop; it does not change the 5 mm diagnostic gate or the production game's defaults.

## Larger coin counts

The opt-in capacity sweep separates one larger pile (`stack`) from many awake copies of the five-coin pile on one floor (`grid`). It has no player and is not a frame-rate test of the game. The grid uses counts divisible by five. Both fixtures measure 1.5 s after holding gravity off for 0.1 s. The stack can also use the same prescribed 800 N top-coin load and isolated 1 mm Jolt slop profile.

```sh
out=$(mktemp -d)
python3 tools/run_capacity.py --godot godot --out "$out/stack" --layout stack \
  --coins 5 8 16 32 64 --load both --profile both
python3 tools/run_capacity.py --godot godot --out "$out/grid" --layout grid \
  --coins 20 80 320 --timing
godot --path . --script res://tools/coin_capacity.gd -- \
  --layout=stack --coins=32 --hz=120 --load=gravity --watch
```

Geometry uses synchronized world-space centers and velocities from upright cylinders. The gates are at most 5 mm of nominal floor and coin-to-coin overlap, no sampled full slab crossing, containment on the floor or within the assigned tile, and speed below 0.12 m/s over the last 0.15 s. When requested, timing repeats the same fixture without recording coin states: its p95 is wall time between consecutive headless physics callbacks and is compared with one tick's time budget. That's a machine-specific physics-loop measurement, not a solver-only time or an estimate of rendered performance. The output keeps binary state traces, run logs, and a JSON summary. The [Ubuntu capacity sweep](results/coin-capacity-ubuntu.json) preserves all tested checkpoints, including repeats and failures; larger sweeps are not part of the five-minute refresh.

## Keep a larger pile supported

`mound` places the same cylinders on one triangular footprint with at most four layers. Each upper position sits over three lower nominal disks. It is one connected pile, not the separated five-coin groups used for CPU capacity. The floor, coin mass, time windows, and 5 mm geometry gates are unchanged.

```sh
out=$(mktemp -d)
python3 tools/run_capacity.py --godot godot --out "$out/top" --layout mound \
  --coins 128 256 512 --profile iter-8-16-slop --load top --timing
python3 tools/run_capacity.py --godot godot --out "$out/patch" --layout mound \
  --coins 64 128 256 --profile iter-16-32-slop --load patch --timing
```

`top` preserves the concentrated 800 N downward force on one coin. `patch` spreads that same total force equally over the highest layer; it does not validate a single-coin Push. The `iter-8-16-slop` profile uses 8 Jolt position iterations, 16 velocity iterations, and 1 mm penetration slop. It passed the geometry checks for the 512-coin mound at both rates on Ubuntu; the 512-coin case did not meet the headless tick budget. This is an isolated lab profile, not a change to game defaults. The [support comparison](results/coin-pile-support.json) retains the original failure and the measured tradeoffs.

## Public refresh

[GitHub Actions](../../actions) schedules the same synthetic fixtures every five minutes. GitHub can delay scheduled runs. When summarized observations change, the run archives its raw samples and updates `results/latest.json`; unchanged runs do not add commits or duplicate artifacts. A physics failure remains in the results; an incomplete or invalid run does not replace the last complete report. The workflow does not sync personal folders, game worktrees, or research diagrams.
