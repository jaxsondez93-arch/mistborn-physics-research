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
