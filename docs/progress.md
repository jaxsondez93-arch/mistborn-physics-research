# Mistborn physics sandbox progress

The milestone is large piles that do not cross the floor while their footprint is still over it, and a measured real-time operating limit on Hal. The primitive lab is a diagnostic fixture; it is not the game's Allomancy controller.

Use the priority order: repeatable fixed-setup headless fixture; finite-floor classification; successive gravity-only and Allomancy-enabled piles; one-variable diagnosis; fix/replay; Hal capacity. Begin by reading this log, `docs/assumptions.txt`, and `git status`. Choose one smallest unfinished task and declare what would fail before editing. Stop if the latest milestone-complete, blocked, or decision-needed entry still applies unchanged. Preserve unrelated work and only publish with permission. Record what happened and the next task after each run.

The proposed milestone budget is moving, awake piles at 120 Hz, p99 strictly under 8.33 ms, no dropped/clamped simulated time, no nonfinite state or runaway speed, no floor crossing under an overlapping footprint, and at most 0.02 m nominal floor overlap. The lab's existing, stricter 0.005 m overlap gates were not changed. Require three passing repeats per count; refine the first passing/failing bracket and keep headless and rendered limits separate. Record hardware, OS, Godot version/build, commit, active bodies, settings, duration, median and p99. Earlier synthetic p95 results are not a milestone pass.

## 2026-12-27 — Priority B: finite floor edge versus slab crossing

**Task and failure criterion:** In the existing headless trace analyzer, distinguish a full disk leaving the floor from a slab crossing while the footprint still overlaps. Fail if off-floor falling is labeled floor penetration, if an overhanging disk's crossing is missed, or if recorded below-slab state under the floor is accepted just because the route is unresolved. The lab checkout started clean at `8aae84faf2`; the game's dirty checkout was left untouched.

**Files changed:** `tools/run_capacity.py` (schema 2 footprint diagnostics and unchanged numeric gates), `tests/test_capacity_floor.py`, `docs/assumptions.txt`, and this log. `first_floor_exit`, `first_overhang`, and below-slab samples on/off the footprint are distinct. An edge exit still fails containment, and any below-slab sample over the footprint still fails the slab gate. No shape, actuator, solver, or timing parameters changed.

**Commands and observed results:**

- `PYTHONPATH=tools python3 -B -m unittest discover -s tests -p test_capacity_floor.py -v`: four passed (side exit, corner outside the circle, overhanging crossing, and reentry from below with an unresolved route).
- `python3 -B tools/run_capacity.py --godot "$GODOT" --out "$OUT/control-$rep" --layout mound --coins 16 --rates 120 --load gravity`: three fresh runs; all passed the existing geometry gates, with no recorded edge exit or slab crossing. No capacity timing claim.
- `tar --zstd -xOf` on the original capacity archive and `run_capacity.reconstruct` on the 256-coin, 1 mm slop, 800 N traces: the real failures remain. First sampled slab traversals while footprints stayed over the floor: coin 21 at 0.466667 s (120 Hz), coin 6 at 0.391667 s (240 Hz). This was reanalysis of original traces, not a new load run. Local evidence: `coin-footprint.S3RhVG`.
- GitHub refresh for the earlier supported-pile commit passed; it is separate from this analyzer task. Archived containment and p95 results remain published without rebaselining.

**Still unknown:** The production Allomancy-on scale sweep, continuous behavior between samples, and the headless/rendered p99 limits on Hal with three repeats and verified clock integrity. The synthesized off-edge regression isolates classification, not the cause of any native game's path.

**Next smallest task:** Capture the first matched 16-coin headless case with the game's explicitly defined Allomancy enabled, using the gravity-only 16-coin controls and keeping actuator, masses, setup, and criteria fixed. Keep the synthetic 800 N lab load separate from the game rule.

STATUS: CONTINUE

## 2026-12-27 — Priority C: native sixteen-coin Push comparison

**Task and failure criterion:** Compare three Push-off and three Push-on runs of the same upright two-layer, 16-coin mound in the game's contained benchmark at 120 Hz. Mismatched initial samples/settings, a missing or out-of-window authored Push, nonfinite state, or failure of the existing native or stricter research geometry gates invalidate the corresponding result. The native game project came from `ca78e9ca5bda004ecfa29e141d91a873a46d2a71`, staged with `git archive`; the dirty game worktree was not touched.

**Files changed:** `tools/native_pile_probe.gd` records the native fixture's world states and authored forces; `tools/run_native_pile.py` pairs the trials and keeps their raw results; `tools/run_capacity.py` reuses footprint reconstruction for the native four-second window without changing its lab defaults. [Native results](../results/native-pile-16.json) and this log preserve the observed outcomes.

**Commands and observed results:**

- `godot --headless --path "$GAME" --editor --import`, then `godot --headless --path "$GAME" --script "$LAB/tools/native_pile_probe.gd" --check-only`: pinned game imported and the observer compiled.
- `python3 -B tools/run_native_pile.py --godot "$GODOT" --game "$GAME" --game-commit ca78e9ca5bda004ecfa29e141d91a873a46d2a71 --out "$OUT/matched-corrected"`: all three off and all three on passed the native and 5 mm research gates. No sampled floor exit or slab crossing. Every off trial recorded zero authored force; every on trial recorded 90 active Push ticks in the native 0.75 s burn window. Worst Push-on nominal floor overlap was about 0.021 mm. Peak observed world coin speed was 9.66 m/s; the 8 m/s limiter is relative along each link, not a world-speed limit.
- `PYTHONPATH=tools python3 -B -m unittest discover -s tests -p test_capacity_floor.py -v`: four passed after the observer correction. Verified SHA-256 for 26 preserved trace and summary files in `coin-native-16.8EbtqS`.

**Retained unsuccessful attempt:** The first `--out "$OUT/matched"` batch recorded the first state one gravity tick late (about 0.681 mm below the template and 0.08175 m/s downward), so all six strict initial checks failed. Those traces remain separate and are not counted as passes. Staging and capturing in the same `physics_frame` callback restored the pre-command rest sample. The gate values and game code were not changed.

**Benchmark record:** Fedora 45, Intel Core i7-7500U, Godot 4.8.stable.official.6b1d9928d, engine-reported debug build, headless, Jolt, 16 awake coins and one awake player. Actual command was native `--benchmark --setup=stress-contained --contained-coins=16 --hz=120 --speed-limit=8`; native cap setting 1200 N, solver positions/velocities 2/10, penetration slop 20 mm, speculative distance 20 mm, CCD on for coins with max penetration fraction 0.25. Each trial recorded 481 samples over 480 consecutive fixed intervals (4 s), with no missing samples in the observed clock. Instrumented callback wall time: off medians 0.401–0.441 ms and p99 1.179–1.386 ms; on medians 0.345–0.356 ms and p99 1.329–1.530 ms. Those intervals include the observer, are not solver-only, and were not measured on Hal.

**Still unknown:** Behavior beyond the sampled interval or with more coins; live sandbox PGS behavior (this was the committed native **benchmark** Push path); Hal's moving, three-run p99 limits and real-time clock integrity in headless and rendered modes.

**Next smallest task:** Stage a matched 32-coin native fixture through the existing group setup, without changing the native controller or the game's 16-coin CLI cap, then replay off/on under the same criteria.

STATUS: CONTINUE

## 2026-12-27 — Priority C: native thirty-two-coin Push comparison

**Task and failure criterion:** Repeat the native 120 Hz pile comparison at 32 coins, with matched initial states, three Push-off runs and three Push-on runs. Mismatched setup, missing or out-of-window Push, nonfinite state, a sampled floor crossing, or any failure of the existing native or stricter research gates invalidates the run.

**Files changed:** `tools/native_pile_probe.gd`, `tools/run_native_pile.py`, [the 32-coin results](../results/native-pile-32.json), and this log. The harness still boots the stock 16-coin contained preset; before the first tick it uses the game's own group allocator and reset for the requested count. Both modes use the same four-layer mound (15 + 10 + 6 + 1 coins) and player pose. The game's CLI cap, controller, masses, solver settings, and pass gates are unchanged. Native game snapshot `ca78e9ca5bda004ecfa29e141d91a873a46d2a71` matched the five recorded hashes from the 16-coin run; the dirty game checkout was untouched.

**Commands and observed results:**

- `godot --headless --path "$GAME" --script "$LAB/tools/native_pile_probe.gd" --check-only` passed. `python3 -B tools/run_native_pile.py --godot "$GODOT" --game "$GAME" --game-commit ca78e9ca5bda004ecfa29e141d91a873a46d2a71 --coins 32 --out "$OUT/matched"`: all six native and 5 mm research geometry verdicts passed; no sampled floor exit or slab crossing. Off arms authored zero force; on arms authored force for 90 ticks. Worst Push-on floor overlap was 0.542 mm and worst pair overlap was 2.564 mm. Peak sampled world coin speed was 9.231 m/s; the 8 m/s setting limits relative link speed.
- The same runner with the default count passed all six 16-coin compatibility trials. `--coins 15` was rejected before creating an output directory. Verified SHA-256 for 26 raw trace and summary files from both counts in `coin-native-32.C8huuv`.

**Benchmark record:** Fedora 45, Intel Core i7-7500U, Godot 4.8.stable.official.6b1d9928d engine-reported debug build, headless, Jolt, 32 awake coins plus one awake player. Same 1200 N cap setting, 8 m/s relative limiter, 2/10 position/velocity steps, 20 mm slop/speculative distance, and coin CCD (0.25 penetration fraction). All six recorded 481 samples over 480 consecutive fixed intervals (4 s). Instrumented wall medians / p99: Push off 0.991–1.085 / 2.329–2.513 ms; Push on 0.785–1.068 / 2.338–3.209 ms. This includes tracing and is not a Hal timing result.

**Still unknown:** Larger counts, continuous behavior between samples, live sandbox PGS behavior, and Hal's separate headless/rendered real-time limits with three repeats.

**Next smallest task:** Run the same matched native comparison at 64 coins with the unchanged launcher and controller.

STATUS: CONTINUE

## 2026-12-27 — Priority C: native sixty-four-coin Push comparison

**Task and failure criterion:** Run three Push-off and three Push-on trials at 120 Hz with the same native benchmark and gates as the 32-coin run. Mismatched initial states, invalid Push timing, nonfinite state, a sampled slab crossing, or an existing native or research gate failure invalidates a pass. Before running, the five staged game files and all three harness files matched the SHA-256 values recorded for 32 coins. The dirty game checkout, controller, masses, solver settings, and gates were untouched.

**Files changed:** [The 64-coin result record](../results/native-pile-64.json) and this log only. The unchanged native group allocator staged 64 coins (28 + 21 + 15) and the existing player offset.

**Command and results:** `python3 -B tools/run_native_pile.py --godot "$GODOT" --game "$GAME" --game-commit ca78e9ca5bda004ecfa29e141d91a873a46d2a71 --coins 64 --out "$OUT/matched"` completed all six trials with valid, identical initial samples. This is the first failed checkpoint of the native scale sweep:

- **Push off:** All three native and research verdicts failed. Worst nominal floor overlap was 20.114 mm, over the native 20 mm and research 5 mm gates. Pair overlap was 7.129 mm, over the 5 mm research gate. The controller authored zero force.
- **Push on:** All three passed the native gate and the 5 mm floor gate (0.541–4.322 mm observed floor overlap), but failed the 5 mm pair gate (8.342–10.600 mm observed pair overlap). The controller authored force for 90 ticks in each trial.
- No sampled floor exit or slab crossing occurred in either arm. The native solver reported a player contact near the worst floor sample at 0.433333 s in each off trial (B estimate). This suggests a contact interaction to isolate after bracketing; it does not establish the cause. Verified the 14 saved trace, template, and summary hashes in `coin-native-64.iKiUSP`.

**Benchmark record:** Fedora 45 on Intel Core i7-7500U, Godot 4.8.stable.official.6b1d9928d engine-reported debug build, headless, Jolt, 64 awake coins plus one awake player. Same 1200 N cap, 8 m/s relative-link setting, 2/10 position/velocity steps, 20 mm slop and speculative distance, coin CCD with a 0.25 penetration fraction. All six recorded 481 samples over 480 fixed steps (4 s). Instrumented callback wall medians / p99: Push off 1.816–1.894 / 5.770–5.958 ms; Push on 1.072–1.181 / 3.681–3.934 ms. These intervals include tracing and are not Hal capacity results.

**Still unknown:** The failure cause, behavior between the previously passed 32-coin count and the failed 64-coin count, sub-tick motion, live sandbox PGS behavior, and Hal's headless/rendered real-time limits.

**Next smallest task:** Run the unchanged matched fixture at 48 coins (three off, three on) to refine the 32–64 bracket before changing any solver or contact variable.

STATUS: CONTINUE

## 2026-12-27 — Priority C: bracket the failure at forty-eight coins

**Task and failure criterion:** Test 48 coins between the previously passing 32 and failing 64 checkpoints, with three Push-off and three Push-on trials. Mismatched starts, invalid Push timing, nonfinite state, a sampled floor crossing, or a failed existing geometry gate prevents a pass. The five game files and three harness files matched the hashes from the 64-coin run. No fixture policy, game code, or threshold changed.

**Files changed:** [The 48-coin result record](../results/native-pile-48.json) and this log only. The existing group allocator staged the four-layer mound (21 + 15 + 10 + 2) before the first tick at the shared player offset.

**Command and results:** `python3 -B tools/run_native_pile.py --godot "$GODOT" --game "$GAME" --game-commit ca78e9ca5bda004ecfa29e141d91a873a46d2a71 --coins 48 --out "$OUT/matched"` completed all six matched trials. No sampled floor exit or slab crossing:

- **Push off:** All three passed the native and stricter research gates. Worst nominal floor overlap was 0.006 mm and pair overlap 0.008 mm. No authored Push was recorded.
- **Push on:** All three passed the native gates and 5 mm floor gate (0.698–0.835 mm floor overlap). All three failed only the 5 mm research pair gate (7.661–8.429 mm pair overlap), with authored Push on 90 steps. Peak sampled world coin speed was 9.298 m/s; the 8 m/s limiter is along a relative link.
- The solver did not report player contact at the floor minimum in these trials. That diagnostic does not rule out contacts at other times or establish the cause of pair overlap. Verified SHA-256 for 14 preserved trace, template, and summary files in `coin-native-48.V3r6pk`.

**Benchmark record:** Fedora 45, Intel Core i7-7500U, Godot 4.8.stable.official.6b1d9928d engine-reported debug build, headless, Jolt, 48 awake coins plus one awake player. Same 1200 N cap, 8 m/s relative-link setting, 2/10 position/velocity steps, 20 mm slop and speculative distance, and coin CCD with a 0.25 penetration fraction. Each trial recorded 481 samples over 480 fixed steps (4 s). Instrumented callback wall medians / p99: Push off 0.990–1.061 / 2.555–3.550 ms; Push on 0.756–0.812 / 2.211–2.787 ms. Timing includes tracing and was not measured on Hal.

**Still unknown:** What causes the Push-on pair overlap, where the combined verdict first changes between the tested 32-coin pass and 48-coin failure, sub-tick behavior, live sandbox PGS, and Hal's moving headless/rendered capacity. A pass of the gravity-only arm at 48 does not establish a passing 48-coin count under Push.

**Next smallest task:** Run the same three off/three on trials at 40 coins to refine the 32–48 bracket. Leave all physics settings and gates unchanged.

STATUS: CONTINUE

## 2026-12-27 — Priority C: bracket the failure at forty coins

**Task and failure criterion:** Test 40 coins between the previously passing 32 and failing 48 checkpoints, with three Push-off and three Push-on trials. A mismatched start, invalid command window, nonfinite sample, sampled slab crossing, or failed existing geometry gate prevents a pass. The five pinned game files and three harness files matched the hashes from the 48-coin run.

**Files changed:** [The 40-coin result record](../results/native-pile-40.json) and this log only. The existing allocator staged the three-layer mound (21 + 15 + 4) at the shared player offset. No code, settings, masses, or gates changed.

**Command and results:** `python3 -B tools/run_native_pile.py --godot "$GODOT" --game "$GAME" --game-commit ca78e9ca5bda004ecfa29e141d91a873a46d2a71 --coins 40 --out "$OUT/matched"` completed all six matched trials. No sampled floor exit or slab crossing:

- **Push off:** All three passed the native and stricter research gates, with no authored force. Worst nominal floor and pair overlap were both about 0.001 mm.
- **Push on:** All three passed the native and 5 mm floor gates (0.638–1.702 mm floor overlap), but failed the 5 mm research pair gate (10.078–10.813 mm pair overlap). Each run recorded 90 Push commands with nonzero force. Peak sampled world coin speed was 9.393 m/s; the 8 m/s setting is a relative link limit.
- No solver-reported player contact at the floor minimum in any trial. Floor-minimum flags do not identify the cause of coin-to-coin overlap. Verified SHA-256 for 14 raw files in `coin-native-40.g15Xv9`.

**Benchmark record:** Fedora 45, Intel Core i7-7500U, Godot 4.8.stable.official.6b1d9928d engine-reported debug build, Jolt, headless, 40 awake coins plus one awake player. Same 1200 N cap, 8 m/s relative-link setting, 2/10 solver steps, 20 mm slop and speculative distance, and coin CCD at a 0.25 penetration fraction. Each trial recorded 481 samples over 480 fixed steps (4 s). Instrumented wall medians / p99: Push off 0.815–0.896 / 1.885–2.322 ms; Push on 0.697–0.723 / 1.972–2.760 ms. Includes tracing and is not Hal capacity evidence.

**Still unknown:** The cause of Push-on pair overlap, the transition between the tested 32-coin pass and 40-coin failure, sub-tick motion, live sandbox PGS, and Hal's headless/rendered capacity. The 40-coin peak pair overlap exceeded the 48-coin peak; no monotonic trend is assumed.

**Next smallest task:** Test 36 coins with the same matched fixture and gates to narrow the 32–40 bracket.

STATUS: CONTINUE

## 2026-12-27 — Priority C: test thirty-six coins

**Task and failure criterion:** Test 36 coins inside the 32–40 bracket with three Push-off and three Push-on trials. Reject a pass for a mismatched start, invalid Push timing, nonfinite state, sampled slab crossing, or failure of an existing geometry gate. The five pinned game files and three harness files matched the hashes from the 40-coin run.

**Files changed:** [The 36-coin result record](../results/native-pile-36.json) and this log only. The existing allocator staged a two-layer mound (21 + 15) at the shared player offset. No code, settings, masses, or gates changed.

**Command and results:** `python3 -B tools/run_native_pile.py --godot "$GODOT" --game "$GAME" --game-commit ca78e9ca5bda004ecfa29e141d91a873a46d2a71 --coins 36 --out "$OUT/matched"` completed six matched trials. All three trials per arm passed both the native and strict research gates; none recorded a floor exit or slab crossing. Push-off authored zero force and measured less than 0.001 mm worst floor and pair overlap. Push-on authored nonzero force on 90 steps per trial, with worst floor overlap 0.034 mm and worst pair overlap 1.561 mm. Verified SHA-256 for 14 raw files in `coin-native-36.AhsOoh`.

**Benchmark record:** Fedora 45, Intel Core i7-7500U, Godot 4.8.stable.official.6b1d9928d engine-reported debug build, Jolt, headless, 36 awake coins plus one awake player. Same 1200 N cap, 8 m/s relative-link setting, 2/10 solver steps, 20 mm slop and speculative distance, and coin CCD with a 0.25 penetration fraction. Each trial recorded 481 samples over 480 fixed steps (4 s). Instrumented wall medians / p99: Push off 0.762–0.832 / 1.710–2.453 ms; Push on 0.652–0.693 / 2.176–2.644 ms. Timing includes tracing and is not Hal capacity evidence.

**Still unknown:** The cause of the 40-coin Push-on pair overlap, behavior inside the tested 36–40 bracket, sub-tick motion, live sandbox PGS, and Hal's headless/rendered real-time limits. This count ends at two layers while 40 begins a third; that difference is not a controlled diagnosis of the failure.

**Next smallest task:** Test 38 coins with the same matched fixture and gates to narrow the 36–40 bracket.

STATUS: CONTINUE

## 2026-12-27 — Priority C: test thirty-eight coins

**Task and failure criterion:** Test 38 coins inside the 36–40 geometry bracket. Three Push-off and three Push-on trials must have matched starts, valid Push timing, finite state, no sampled slab crossing, and unchanged geometry gates. The five pinned game files and three harness files matched the 36-coin evidence.

**Files changed:** [The 38-coin result record](../results/native-pile-38.json) and this log only. The native allocator staged the three-layer mound (21 + 15 + 2) at the shared player offset. No code, settings, or criteria changed.

**Command and results:** `python3 -B tools/run_native_pile.py --godot "$GODOT" --game "$GAME" --game-commit ca78e9ca5bda004ecfa29e141d91a873a46d2a71 --coins 38 --out "$OUT/matched"` completed all six trials. All passed the native and stricter geometry gates, with no sampled floor exit or slab crossing. Push-off authored zero force with worst floor and pair overlap below 0.001 mm. Push-on authored nonzero force on 90 steps per trial; worst floor overlap was 0.402 mm and worst pair overlap was 0.399 mm. Verified 14 saved trace, template, and summary hashes in `coin-native-38.RPWeWl`.

**Benchmark record:** Fedora 45, Intel Core i7-7500U, Godot 4.8.stable.official.6b1d9928d engine-reported debug build, Jolt, headless, 38 awake coins plus one awake player. Same 1200 N cap, 8 m/s relative-link setting, 2/10 solver steps, 20 mm slop/speculative distance, and coin CCD at a 0.25 penetration fraction. Each trial recorded 481 samples over 480 fixed steps (4 s). Instrumented wall medians / p99: Push off 1.613–2.101 / 6.471–8.570 ms; Push on 1.699–2.812 / 7.213–12.403 ms. Four trial p99s were at or above 8.33 ms. These measurements include tracing under fixed FPS; they are neither solver-only step times nor a Hal real-time verdict.

**Still unknown:** The cause of the 40-coin Push-on pair overlap, behavior at 39 coins, sub-tick motion, and Hal's headless/rendered limits. The passing 38-coin fixture already has a third layer, so a third layer by itself is not sufficient to reproduce the reported failure.

**Next smallest task:** Test 39 coins with the same matched fixture and gates to close the observed 38–40 geometry bracket.

STATUS: CONTINUE
