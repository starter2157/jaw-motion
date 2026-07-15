# Plan — JawMotion (Marker & Markerless Jaw Motion Tracking)

> Updated 2026-07-06 | **Team 4** | project code CP-2026-A4
> repo `jaw-motion` — single focus: **jaw motion tracking** (the CG-Soup/face part has been split out)
> full block diagram: `docs/ARCHITECTURE.md`

---

## Scope

Produce **6DOF jaw motion** data (lower relative to upper) from an **IntraOral scan + iPhone TrueDepth**
→ a **JawMotion visualization** (similar to MetiSmile/Modjaw), running fully automatically (drop the files → one command → result).

**Principles:** Marker-Based (approach 1/2), no FreeMoCap/landmarks · IntraOral scan = ground-truth + absolute scale ·
the lower jaw = the part that moves, needs ≥3 markers/arch for SVD.

## ⚠️ Marker Protocol (approach 1 — mandatory every session)
1. Attach fiducial markers to the upper + lower teeth
2. IntraOral scan **while the markers are attached** → gives 3D positions in the dental frame
3. Verify all markers are present in the scan → if missing, rescan
4. iPhone TrueDepth records the motion
5. Remove the markers only after steps 2–4 are confirmed

---

## 3 approaches + code status (current)

| # | Approach | Status |
|---|---|---|
| **1** | Marker **on the teeth** | 🟢 detectors complete, 6 routes (colour M1 / relief A0-A2 / panorama B1 / fusion C1 / sphere-fit SPH). Real data: upper **4/4**, lower **2/2** (lower texture degraded → awaiting rescan). See `docs/pattern1_remaining.md`, `docs/marker_detection_methods.md` |
| **2** | Marker **off the teeth** (carrier) | 🟢 ArUco detector + **RGB-only PnP** (`carrier_pose.py`) + **carrier→dental** (`carrier_registration.py`) + carrier spec. See `docs/pattern2_remaining.md`, `docs/pattern2_carrier_spec.md` |
| **3** | **Markerless** | 🟢 **Depth-ICP** end-to-end (`markerless_icp.py` + `depth_cloud.py` + wiring `--track-mode markerless`). Uses tooth geometry, no texture dependence → sidesteps the lower-scan issue. See `docs/pattern3_remaining.md` |

**106 tests pass in total** (`cd JawTrack && python -m pytest tests/ -q`) — synthetic ground-truth for all 3 approaches + the precision/accuracy ruler.

**Prior art:** JTS (Qualisys optical mocap, ~0.6 mm, CC BY-NC-SA) — our iPhone-based ruler reports the same class of metric.

### First real-data set (`data/IntraOral_JawTrack/`, 2026-06-10)
`2026-06-10_100_591-{Upper,Lower}Jaw.ply` + `.ply.png` — units in **mm**, colour lives in the **texture PNG**,
markers = **dark rings** (not saturated dots). 🔴 The lower posterior tooth texture is degraded → only 2 markers found → **rescan required** for approach 1.

---

## 3D-printed marker/carrier design work (in parallel)

- **3D-printed dome + route SPH** — id by size, detected by sphere-fit; 4-size STL in `output/markers/` (`docs/printed_marker_spec.md`)
- **Removable carrier (extraoral marker frame)** — non-coplanar so RGB PnP is unambiguous; simulation result **0.22°/0.35mm at the teeth**, meets target (`docs/pattern2_carrier_spec.md` §A)
- **Real tooth-conforming clip** — `tools/make_conforming_clip.py` (voxel blockout+offset+shell) → `output/markers/clip_front_conforming.stl`
- **Single-piece lower carrier** — `tools/make_lower_carrier.py` fuses clip+arm+marker plate (manifold union) → print-ready
- **iPhone capture app** — `JawTrackCapture/` (builds + captures for real + validator passes)

---

## 🔴 Real-data wall (where every approach's remaining work converges)

All 3 approaches **reach the same wall** — they need a **real iPhone TrueDepth video** (+ a lower-arch rescan for approach 1).
Details of data sets D1–D8 + how to collect them: **`docs/clinic_data_collection.md`**

| Block | Needed for | Status |
|---|---|---|
| Lower-arch rescan ≥3 markers | approach 1 (lower SVD) | 🔴 needs scheduling |
| Real TrueDepth video during jaw movement | every approach end-to-end + smoothing | 🟡 app ready, test clip passes, awaiting clinic clip |
| Print carrier/dome + ArUco | approach 2 hardware | ⬜ STL ready, not yet printed |

---

## This week's plan (clinic access not yet available → can't afford to waste the clinic day)

1. ✅ **iPhone capture app** — written + built + captured for real + validator passes (`JawTrackCapture/`, `JawTrack/validate_capture.py`)
2. ⬜ **Bench test end-to-end** — print a tooth model + carrier → capture with the app → run the full pipeline (retire the "never actually run" risk)
3. ✅ **Conforming-clip script** (`tools/make_conforming_clip.py`) + **single-piece lower carrier** (`tools/make_lower_carrier.py`)
4. ⬜ **Upper-jaw mount** (head strap / nose-bridge rest, Modjaw-style) + check upper-lower don't collide when opening
5. ⬜ **Send the presentation script to the professor** (`docs/track_b_progress_script.md`) — ask about material / attachment method / safe clip thickness
6. ✅ **Precision/accuracy ruler** (`jaw_kinematics.py` + `precision_analysis.py`, see `docs/precision_ruler.md`) — next: exercise it end-to-end on the item 2 bench-proxy run

---

## Remaining (after obtaining real data)

- Run end-to-end with the real video → measure accuracy against the target **RMSE ≤ 0.5 mm, ≥30 fps**
- ✅ **Smoothing/robustness** (P2-4/P3-4) — implemented as the precision/accuracy ruler (`jaw_kinematics.py` manifold-correct Savitzky-Golay + `precision_analysis.py`); still needs evaluation on real noisy depth
- Video-side ring detector (approach 1, colourless markers) — awaiting video
- Volunteer test ≥10 subjects

---

## Risks

| Risk | Mitigation |
|---|---|
| **Never run end-to-end with a real video** (accuracy numbers come from simulation) | bench test with printed parts + get the first clip quickly |
| Lower teeth have <3 markers (approach 1) | rescan, or use approach 3 (markerless, no marker dependence) |
| iPhone can't capture in-mouth markers (depth drops out inside the mouth) | markers stay **outside the mouth** (carrier) — confirmed from real depth |
| Single front-tooth clip isn't grippy enough | allow undercut/adhesive; or fall back to bilateral (design kept) |
| Delayed clinic data collection = bottleneck | prepare everything beforehand, capture all of D1–D8 in one go |
| PDPA | encrypt + delete raw data after processing |
