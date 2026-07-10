# JawTrack — Pattern 1 (marker on the teeth): what remains

> Updated 2026-06-26 | Team 4 | CP-2026-A4
> Separates "code work (can do now)" from "blocked on clinic data (deferred to collect all at once after all approaches' code is done)"
> The central clinic data-collection list is at the end (`docs/clinic_data_collection.md` will consolidate it once every approach is done)

---

## ✅ Done
The marker extractor from the scan (M1 colour / M2 relief A0–A2 / B1 render2d / **C1 fusion = default**),
`marker_localizer`, `jaw_tracker` (SVD 6DOF + auto-label by geometry), `scale_verify`,
`registration`, `visualize_jaw` (Open3D + headless), orchestrator `run_pipeline.py`.
**49 unit/synthetic tests pass** in total. Method catalog: `docs/marker_detection_methods.md`.

---

## 🟢 Code work — can do now (no clinic needed)

- [ ] **#1 Gap 1: video dark-ring detector** — `marker_detector.py` is still HSV blue/green; the black ring has no colour → port the 2D ring-finding technique (from `extract_markers_render2d`) onto the RGB frame + a synthetic test. _(real tuning awaits the video — see clinic data C1)_  **[deferred as agreed]**
- [x] **#2 Arch assignment without colour — ✅ done (2026-06-26)** — `jaw_tracker.assign_arches()` separates upper/lower by pure geometry (match each arch's constellation + pick the partition with the best rigid-fit RMSE) + `relabel_frames_geometric()` for ids without a prefix. `run_pipeline.stage_track` chooses automatically: with `upper_/lower_` prefixes → old path, without → geometric. +3 synthetic tests (52-test suite passes). Ready to plug into #1 the moment the colourless detector is ready.
- [ ] **#3 Support the iPhone's real format** in `marker_localizer` — ARKit intrinsics + depth array (read the field/format the capture app exports) + fallback. _(confirm fields once a sample exists — see clinic data C1)_
- [ ] **#4 Smoothing/robustness of the jaw motion** — filter per-frame outliers, handle partial occlusion (frames that don't see every marker), interpolate.

---

## 🔴 Blocked on clinic data — deferred to "collect all at once" (after every approach's code is done)

> 📋 **Detailed collection guide for every set (all 3 approaches) is in `docs/clinic_data_collection.md`** — this file is the P1 summary
> **Do not collect these one at a time** — bundle them so the clinic captures once, together with the approach 2–3 data

- [ ] **C1 real iPhone TrueDepth video** (RGB + depth + intrinsics) — open-close / protrude / lateral left-right, ~3 reps each → unblocks #1, #3, end-to-end
- [ ] **C2 rescan the lower jaw ≥3 clear markers** (esp. keep posterior texture intact) → **mandatory** because the mandible (lower) is the moving part, and lower <3 points can't be tracked at all; the current scan gets 2 (the other 2 have degraded texture)
- [ ] **C3 bite scan (occlusion pose)** → Zero Jaw Position reference
- [ ] **C4 validation data (volunteers ≥10)** → measure RMSE ≤0.5mm, ≥30fps

### ⚠️ Points to emphasize
**C2 (lower rescan) is a hard requirement** — jaw movement = the lower moving relative to the upper, so we need ≥3 markers on **both** arches. Without a rescan, Pattern 1 can't run for real even if the code is 100% done.
