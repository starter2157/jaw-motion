# Precision / Accuracy Ruler (S6)

> Team 4 | CP-2026-A4 | `JawTrack/jaw_kinematics.py` + `JawTrack/precision_analysis.py`

The "ruler" for Track B: turns a `jaw_motion.json` trajectory into interpretable 6DOF
signals, smooths them correctly, and reports how good the tracking is — usable now, on
synthetic/bench ground truth, ahead of the real clinic clip.

---

## Files

| File | Role |
|---|---|
| `jaw_kinematics.py` | signal core — manifold-correct smoothing + the pure metric functions |
| `precision_analysis.py` | CLI — loads a trajectory, runs the metrics, prints/writes a report |

## The three metrics

1. **Static precision** — jitter floor of a nominally motionless capture (translation
   RMS, rotation RMS, and point-based RMS "at the teeth"). The number to place next to
   the JTS optical-mocap benchmark (~0.6 mm, see below).
2. **Accuracy** — when a ground-truth trajectory is supplied (bench test with known
   displacements): per-frame point-based RMSE at the teeth, translation RMSE, geodesic
   rotation-angle RMSE, vs. the project's **0.5 mm** target. Exit code 1 if the target is missed.
3. **Kinematics** — peak translational/angular speed, to catch tracking glitches.

`RMSE at the teeth` = point-based error: reference points come from the lower-arch
markers of a real scan (`dental_markers.json`) when available, else a canonical 4-point
proxy constellation spanning ~30 mm (so rotation error contributes, like real teeth).

## Why manifold-correct smoothing

You cannot low-pass a rotation matrix element-wise — the element-wise average of two
rotations is not a rotation. Each pose is split into a translation vector (Savitzky-Golay
per axis) and a unit quaternion made sign-continuous against the previous frame (undoing
the q/-q double cover), filtered per component, then renormalised. For jaw motion's modest
rotations this matches Slerp-based smoothing to well under sensor noise.

## Running it

```bash
# static precision floor (jitter of a still capture)
python JawTrack/precision_analysis.py output/run/jaw_motion.json \
    --dental-markers output/run/dental_markers.json

# accuracy vs a known-displacement ground truth, write a JSON report
python JawTrack/precision_analysis.py est.json --ground-truth truth.json \
    --dental-markers dental_markers.json --report precision_report.json
```

`--no-smooth`, `--window`/`--polyorder` (Savitzky-Golay), `--target-mm`, `--fps`,
`--smoothed-out` (write a smoothed `jaw_motion.json`) — see `--help`.

## Via `run_pipeline.py`

Opt-in, non-breaking flags — default pipeline behaviour is unchanged without them:

```bash
python JawTrack/run_pipeline.py ... --smooth --precision-report \
    [--ground-truth truth.json] [--smooth-window 7] [--smooth-polyorder 2]
```

`--smooth` writes `jaw_motion_smoothed.json` and visualizes the smoothed motion instead
of the raw one; `--precision-report` writes `precision_report.json` alongside it.

## Benchmark & provenance

[paulotto/jaw_tracking_system (JTS)](https://github.com/paulotto/jaw_tracking_system) is
the closest methodological sibling — 6DOF jaw kinematics, but on a Qualisys 3-camera
infrared optical-mocap rig, reporting **~0.6 mm** precision (Mueller et al., IEEE Sensors
2025). We target the same class of metric on a single consumer iPhone. JTS is licensed
CC BY-NC-SA 4.0; the smoothing and precision methodology here was **clean-room
reimplemented** from the published methods/ideas — no code copied.
