# System Architecture — JawMotion (CP-2026-A4)

**Team 4** | Jaw motion tracking only (CG-Soup face-reconstruction track removed)

---

## Overview

Track jaw motion (6DOF of the mandible relative to the maxilla) from an **IntraOral
scan** + **iPhone TrueDepth video**, in three interchangeable ways that all feed the
same marker-agnostic 3D core and end at a **JawMotion visualization**:

```
IntraOral scan (.ply + .png)  ─┐
                               ├─► 3D marker / template positions (dental frame)
iPhone TrueDepth video ────────┘        │
                                        ▼
   Pattern 1: markers on teeth ─► detect ─► back-project ─► SVD 6DOF ─┐
   Pattern 2: markers on carrier ─► detect ─► RGB PnP pose ───────────┤
   Pattern 3: markerless ─► depth cloud ─► ICP mesh↔cloud ────────────┤
                                                                      ▼
                                        per-frame T_jaw(t) ─► visualize_jaw (Open3D)
```

`T_jaw(t) = inv(T_cam←upper(t)) @ T_cam←lower(t)` — the mandible (lower) relative to
the maxilla (upper). All three patterns produce the same `jaw_motion.json`.

---

## Shared marker protocol (Pattern 1)

```
1. Attach fiducial markers to BOTH upper and lower teeth
2. Confirm markers are firmly attached and visible
3. Intraoral scan WITH markers in place  (their 3D positions land in the dental frame)
4. Verify the scan captured every marker clearly
5. Export scan (PLY/OBJ)
6. Keep markers on for the iPhone TrueDepth session
NEVER remove markers before steps 3–4 are confirmed.
```

Patterns 2 (carrier) and 3 (markerless) relax this: the carrier is removable
(no on-teeth markers), and markerless needs no markers at all — see the pattern docs.

---

## Core pipeline (per pattern)

### 1 — Positions in the dental frame (from the scan)
- **Pattern 1**: `extract_dental_markers.py` (colour ring clustering) and the geometry
  routes (`extract_markers_relief/render2d/fusion/sphere.py`) find each marker's 3D
  position from the textured PLY → `dental_markers.json` (mm).
- **Pattern 2**: `carrier_markers.json` holds the ArUco/dome layout (measured from CAD
  or an on-teeth scan). `carrier_registration.py` bridges carrier → dental.
- **Pattern 3**: the arch meshes themselves are the templates (no marker file).

### 2 — Capture & detection (from the video)
```
iPhone TrueDepth ──┬─► RGB frames (4:3)          [JawTrackCapture app]
                   └─► Depth maps (H×W, meters, NaN=invalid)
                       intrinsics fx,fy,cx,cy AT DEPTH RESOLUTION
```
- **Pattern 1**: `marker_detector.py` (HSV / ring) → 2D (u,v).
- **Pattern 2**: `marker_detector_aruco.py` → coded id + 2D corners.
- `validate_capture.py` gates every session before it enters the pipeline.

### 3 — 2D → 3D (Patterns 1)  ·  2D → pose (Pattern 2)
```
Pattern 1  marker_localizer.py:            Pattern 2  carrier_pose.py:
  X = (u-cx)·depth/fx                        cv2.solvePnP(known 3D layout, 2D, K)
  Y = (v-cy)·depth/fy                          → 6DOF carrier pose, RGB only
  Z = depth      (needs TrueDepth)             (markers must span depth — see spec)
```

### 4 — Scale check (Pattern 1)
`scale_verify.py`: inter-marker distances (camera frame) vs (dental frame) must agree
≤ 0.1 mm — possible because intraoral scanners carry absolute scale (no ambiguity).

### 5 — 6DOF rigid body (SVD)  ·  Pattern 1/2
```
Correspondences {p_i} dental ↔ {q_i} camera
  H = Σ (p_i-p̄)(q_i-q̄)ᵀ ;  H = U·Σ·Vᵀ ;  R = V·Uᵀ ;  t = q̄ - R·p̄
  T = [R|t; 0|1]  per frame  (jaw_tracker.py, reflection-safe)
```

### 5′ — Markerless (Pattern 3)
`depth_cloud.py` back-projects each depth map to a point cloud (voxel-downsampled);
`markerless_icp.py` registers each arch mesh onto it by trimmed point-to-point ICP
(seeded from the previous frame) → the same per-arch poses, keyed on SHAPE not texture.

### 6 — Precision / accuracy ruler (optional, smooths + measures `jaw_motion.json`)
`jaw_kinematics.py` smooths the 6DOF trajectory on the pose manifold (translation via
Savitzky-Golay per axis, rotation via sign-continuous quaternions, filtered, renormalised
— element-wise filtering of a rotation matrix does not stay a rotation) and provides the
metric core (point-based RMSE "at the teeth", geodesic rotation error, static-precision
jitter floor). `precision_analysis.py` is the CLI: static precision, accuracy vs. a
supplied ground truth (target 0.5 mm), kinematics. See `docs/precision_ruler.md`.

### 7 — Visualize
`visualize_jaw.py` drives the lower arch by `T_jaw(t)` (Open3D window or headless PNG
dump). `run_pipeline.py` chains every stage; absent inputs are skipped with a note.
`--smooth`/`--precision-report` (stage 6) run before this stage and can feed it the
smoothed trajectory.

---

## Hardware / carrier design (Patterns 1.5 & 2)

- **3D-printed dome markers** (`docs/printed_marker_spec.md`) — hemispherical relief,
  id-by-size; detected by `extract_markers_sphere.py` (sphere-fit). STLs in `output/markers/`.
- **Removable carrier** (`docs/pattern2_carrier_spec.md`) — extraoral marker frame,
  non-coplanar for unambiguous RGB PnP. `tools/make_conforming_clip.py` carves a clip
  that conforms to the real front teeth; `tools/make_lower_carrier.py` fuses clip + short
  arm + marker plate into one printable STL.

---

## Module map

```
JawTrack/
├── extract_dental_markers.py     Pattern 1 — colour ring clustering (textured PLY → 3D)
├── extract_markers_relief.py     geometry routes: relief / band-pass / curvature
├── extract_markers_render2d.py   panorama-to-2D ring detection (best colour route)
├── extract_markers_fusion.py     ensemble (colour × render2d) with confidence
├── extract_markers_sphere.py     sphere-fit for 3D-printed dome markers (id by radius)
├── marker_detector.py            RGB frame detection (HSV; ring/shape TODO)
├── marker_detector_aruco.py      Pattern 2 — ArUco coded markers
├── marker_localizer.py           back-project 2D → 3D via TrueDepth
├── scale_verify.py               inter-marker distance check ±0.1 mm
├── jaw_tracker.py                SVD 6DOF per frame + auto-label
├── registration.py               align to dental frame
├── carrier_pose.py               Pattern 2 — RGB-only PnP carrier pose
├── carrier_registration.py       Pattern 2 — carrier → dental
├── markerless_icp.py             Pattern 3 — Depth-ICP jaw tracking
├── depth_cloud.py                Pattern 3 — depth map → point cloud + voxel
├── jaw_kinematics.py             manifold-correct smoothing + accuracy/metric core
├── precision_analysis.py         precision/accuracy ruler CLI (jitter, RMSE-at-teeth, kinematics)
├── visualize_jaw.py              Open3D JawMotion player + headless render
├── run_pipeline.py               orchestrator (--track-mode marker|markerless)
├── validate_capture.py           iPhone session format gate
├── tests/test_track_b.py         80 synthetic-data tests
└── tests/test_precision.py       26 tests for the ruler (106 total)

JawTrackCapture/   iOS app: synchronized RGB + TrueDepth + intrinsics + timestamps
tools/             make_conforming_clip.py, make_lower_carrier.py, Blender MCP addon
data/IntraOral_JawTrack/   real scans (PLY+PNG) + captured sessions
output/markers/    printed-part STLs (domes, conforming clip, lower carrier)
docs/              pattern1/2/3_remaining, marker_detection_methods, *_spec, clinic_data_collection
```

---

## Critical dependencies (the real-data wall)

| Blocker | Needed for | Status |
|---|---|---|
| Intraoral scan WITH markers | Pattern 1 | ✅ first scan 2026-06-25 (`data/IntraOral_JawTrack/`) |
| Lower-arch scan, ≥3 clear markers | Pattern 1 SVD (lower) | 🔴 current scan gives 2 (posterior texture degraded) — rescan |
| iPhone TrueDepth jaw video | all patterns, end-to-end | 🟡 capture app works + test clips taken; clinical clip pending |
| Printed carrier + ArUco / domes | Pattern 2 hardware | ⬜ STLs ready; not printed yet |

---

## Tech stack

| Component | Technology |
|---|---|
| iOS capture | AVFoundation / TrueDepth (Swift), writes .npy + intrinsics.json |
| Marker detection | OpenCV (HSV, ArUco), panorama rasterization |
| 3D / geometry | NumPy, SciPy, trimesh, scikit-image, Open3D |
| 6DOF estimation | NumPy SVD (Pattern 1/2), cv2.solvePnP (Pattern 2), ICP (Pattern 3) |
| Print-part CAD | trimesh + manifold3d (voxel blockout / boolean union), Blender (MCP) |
| Data format | PLY/STL (mesh), .npy (depth, meters), JSON (markers, motion, intrinsics) |
| PDPA | encrypt + delete raw data post-processing |
