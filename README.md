# JawMotion — Marker & Markerless Jaw Motion Tracking (CP-2026-A4)

**Team 4** | intern project | repo: `jaw-motion`

A **6DOF jaw motion tracking** system for digital dentistry, driven by an **IntraOral scan + an iPhone TrueDepth video**
→ output = a **JawMotion visualization** (similar to MetiSmile / Modjaw) using far more accessible hardware.

---

## Goal

Input = IntraOral scan files (`.ply` + `.png` texture) + a TrueDepth video → Output = a 3D jaw-motion animation,
running **fully automatically** (drop the files → one command → result). Developed as **3 approaches** for comparison:

| # | Approach | Principle | Code status |
|---|---|---|---|
| **1** | Marker **on the teeth** | fiducial dots on teeth → detect → back-project → SVD 6DOF | 🟢 detectors complete (colour/relief/panorama/fusion) |
| **2** | Marker **off the teeth** (carrier) | ArUco/dome on a removable carrier → RGB PnP pose → carrier→dental | 🟢 pose + registration + spec complete |
| **3** | **Markerless** | use the tooth geometry itself → ICP against the TrueDepth cloud per frame | 🟢 core + depth→cloud + wiring complete |

**All 3 approaches reach the "real-data wall" together** — what remains for every approach converges on a **real TrueDepth video** (+ a lower-arch rescan for approach 1).

---

## Repo structure

```
.
├── JawTrack/                       Python pipeline (marker-agnostic 3D core)
│   ├── extract_dental_markers.py   extract 3D markers from a textured PLY (colour)
│   ├── extract_markers_relief/     geometric methods (relief/band-pass/curvature)
│   │   render2d/fusion/sphere.py   panorama 2D / ensemble / sphere-fit (3D-printed domes)
│   ├── marker_detector[_aruco].py  detect markers in RGB frames (HSV / ArUco)
│   ├── marker_localizer.py         back-project 2D → 3D using TrueDepth
│   ├── scale_verify.py             verify inter-marker distances to ±0.1 mm
│   ├── jaw_tracker.py              SVD 6DOF per frame + auto-label
│   ├── registration.py             align into the dental coordinate frame
│   ├── carrier_pose.py             [P2] RGB-only PnP pose of the carrier
│   ├── carrier_registration.py     [P2] carrier → dental
│   ├── markerless_icp.py           [P3] Depth-ICP jaw tracking
│   ├── depth_cloud.py              [P3] depth map → point cloud + voxel
│   ├── jaw_kinematics.py           6DOF signal core: manifold-correct smoothing + accuracy math
│   ├── precision_analysis.py       precision/accuracy "ruler" CLI (jitter floor, RMSE-at-teeth, kinematics)
│   ├── visualize_jaw.py            Open3D JawMotion player + headless render
│   ├── run_pipeline.py             single-command orchestrator (marker / markerless)
│   ├── validate_capture.py         validate an iPhone-app session before the pipeline
│   ├── tests/test_track_b.py       80 synthetic-data tests
│   └── tests/test_precision.py     26 tests for the ruler (106 total)
├── JawTrackCapture/                iOS app recording RGB+TrueDepth in the exact format (Swift)
├── tools/                          make_conforming_clip.py, make_lower_carrier.py,
│                                   Blender MCP addon + setup
├── data/IntraOral_JawTrack/        real scans (PLY+PNG) + video sessions
├── output/markers/                 STL: domes, tooth-conforming clip, lower carrier
├── docs/                           specs + plans + clinic data-collection guide
└── plan.md                         work plan + status
```

---

## Installation

```bash
# conda env "dent" (py3.11): opencv, open3d, trimesh, scipy, scikit-image, matplotlib, manifold3d
pip install -r requirements.txt
```

## Run the pipeline (single command)

```bash
# marker-based (approach 1/2): scan + video → JawMotion  (stages without input are skipped with a notice)
python JawTrack/run_pipeline.py \
    --upper-ply data/IntraOral_JawTrack/2026-06-10_100_591-UpperJaw.ply \
    --lower-ply data/IntraOral_JawTrack/2026-06-10_100_591-LowerJaw.ply \
    --video jaw_motion.mp4 --depth-dir data/session01/depth \
    --intrinsics intrinsics.json --out-dir output/run01

# markerless (approach 3): use the mesh as a template, ICP into the depth cloud
python JawTrack/run_pipeline.py --track-mode markerless \
    --upper-ply ...UpperJaw.ply --lower-ply ...LowerJaw.ply \
    --depth-dir data/session01/depth --intrinsics intrinsics.json --out-dir output/run01
```

## Capture with an iPhone → validate the format

```bash
# The JawTrackCapture app (see JawTrackCapture/SETUP.md) writes a session in the pipeline's exact format
python JawTrack/validate_capture.py data/session_YYYYMMDD_HHmmss   # PASS = ready for the pipeline
```

## Run the tests (no clinic data required)

```bash
cd JawTrack && python -m pytest tests/ -q   # 106 tests: synthetic ground-truth for all 3 approaches + the precision/accuracy ruler
```

## Precision / accuracy ruler

`jaw_kinematics.py` + `precision_analysis.py` report static precision (jitter floor),
accuracy vs. a supplied ground truth, and kinematics for a `jaw_motion.json` — see
[docs/precision_ruler.md](docs/precision_ruler.md).

```bash
python JawTrack/precision_analysis.py output/run/jaw_motion.json \
    --dental-markers output/run/dental_markers.json
```

---

## Current status (summary)

- ✅ **Marker-agnostic 3D pipeline** (localizer → scale_verify → jaw_tracker → registration) + viz + orchestrator
- ✅ **Approach 1** multiple detectors (colour / relief / panorama B1 / fusion C1 / sphere-fit) — real data: upper 4/4, lower 2/2 (lower texture degraded → awaiting rescan)
- ✅ **Approach 2** ArUco detector + RGB-only PnP + carrier→dental registration + carrier spec
- ✅ **Approach 3** Depth-ICP (core + depth→cloud + wiring) validated against the real mesh template
- ✅ **iPhone capture app** (`JawTrackCapture/`) — builds + captures for real + validator passes
- ✅ **3D-printed marker/carrier design** — domes (sphere-fit id), real tooth-conforming clip (`tools/make_conforming_clip.py`), single-piece lower carrier (`tools/make_lower_carrier.py`)
- 🟢 **Precision / accuracy ruler** (`jaw_kinematics.py` + `precision_analysis.py`) — manifold-correct smoothing, RMSE-at-teeth accuracy vs. ground truth, static-precision jitter floor comparable to the JTS optical-mocap benchmark (~0.6 mm)
- 🔴 **Awaiting a real TrueDepth video** to run end-to-end + smoothing work (see `docs/clinic_data_collection.md`)

Details: [plan.md](plan.md) · [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) ·
[docs/pattern1_remaining.md](docs/pattern1_remaining.md) / [2](docs/pattern2_remaining.md) / [3](docs/pattern3_remaining.md) ·
[docs/clinic_data_collection.md](docs/clinic_data_collection.md) · [docs/precision_ruler.md](docs/precision_ruler.md)

---

## Key principles

- **Marker-Based only** (approach 1/2) — no FreeMoCap / software landmarks
- **IntraOral Scan = Ground-Truth** for marker positions in the dental frame + provides **absolute scale** (no scale ambiguity)
- The **lower** jaw is the part that moves → needs ≥3 markers/arch for SVD

## References

- Apple ARKit / AVFoundation TrueDepth documentation
- OpenCV ArUco · Open3D · trimesh
