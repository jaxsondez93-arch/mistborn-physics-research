# Mistborn Primitive Lab

An unofficial Godot/Jolt research room for separating a fictional Push/Pull command from ordinary rigid-body physics. It uses a slab floor, boxes, and spheres. No game assets or private source files are needed. This is separate from the [main Mistborn sandbox](https://github.com/jaxsondez93-arch/mistborn); the play actuator is a small reference rule, not a copy or validation of the main game's controller.

## Play or select a fixture

Use Godot 4.8 with Jolt. Open `project.godot` and run the project, or use `godot --path .` from this checkout. In Play, move the blue box with **WASD**, Push the orange body with **Space**, Pull with **Q**, and reset with **R**. Use the menu to run either free-pair geometry or the floor control, stick, slide, or lift fixture. The readout shows observed target velocity, not a solver verdict.

## Reproduce the experiments

```sh
out=$(mktemp -d)
python3 tools/run_experiments.py --godot godot --out "$out/run"
```

Both rates use the same 0.1 s without commands and the same subsequent 0.2 s observation window. The free-pair tests apply one prescribed pair of impulses, without gravity or contacts. The raised test deliberately uses different lines of action: it should balance linear impulse, not two-body angular momentum. Its measured angular change can be compared with the independently prescribed couple. On the floor, each box is rotation-locked and has one configured Coulomb friction coefficient, so the horizontal motion of the box is also its tangential point motion. Prescribed floor loads are not measured or live Allomancy forces.

Samples record position and linear/angular velocity in world coordinates before the outgoing command (**A**). Raw Jolt contact reports are **B** estimates; their exact application phase is not known. The Python runner reconstructs momentum, energy, nominal signed clearance and slip from the recorded state (**C**) and compares them with independent predictions from the prescribed test inputs (**D**). Unknown uncertainty is not inferred from printed precision. The floor tests do not establish exact contact impulse closure, a calibrated friction law for all inputs, or the cause of failures in the main game.

The same runner also includes `coin_drop`, `coin_load`, `coin_sphere`, and `coin_sphere_excluded` in its normal `--lab=all` run. Coin fixtures settle for 0.1 s and measure for 0.5 s (the original fixtures remain 0.2 s). The drop has gravity but no authored load; the other coin cases use a prescribed 800 N downward load. The sphere pair compares otherwise matched 70 kg sphere/coin fixtures with and without their mutual collision exception, at each tick rate. Results report nominal signed coin bottom/top positions, sampled floor-slab crossing, and raw floor/Player contact incidence, including reports at the minimum-bottom sample. A fixed -5 mm nominal bottom-depth gate and ideal no-penetration reference are diagnostics, not proof that a solver contact report closes momentum. Geometry failures remain valid completed run data. Compare rates only within the same fixture; the sphere-exclusion comparison is same-rate, and any initial-condition mismatch is marked separately. To reproduce all fixtures, use the command above; no extra flag is needed.

## Public refresh

[GitHub Actions](../../actions) schedules the same synthetic fixtures every five minutes. GitHub can delay scheduled runs. When summarized observations change, the run archives its raw samples and updates `results/latest.json`; unchanged runs do not add commits or duplicate artifacts. A physics failure remains in the results; an incomplete or invalid run does not replace the last complete report. The workflow does not sync personal folders, game worktrees, or research diagrams.
