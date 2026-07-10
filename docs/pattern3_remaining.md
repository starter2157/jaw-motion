# JawTrack — Pattern 3 (markerless): what remains

> Updated 2026-06-26 | Team 4 | CP-2026-A4
> Designed from scratch — locked approach = **Depth-ICP mesh tracking** (pure markerless)
> No markers / no ArUco / nothing attached to the teeth — track from the *tooth geometry itself*

---

## Concept
The IntraOral scan gives a mesh of the **upper and lower arch as separate pieces** (real geometry in the dental frame, mm).
Use each arch as a **rigid template** and register it against the point cloud from
the TrueDepth of each frame with **ICP** → gives the pose of each arch relative to the camera per frame → jaw motion
= lower relative to upper, exactly like Pattern 1/2:

```
per frame:
  pcd      = backproject(depth, K)            # camera-frame point cloud
  T_up(t)  = icp(upper_template, pcd, seed=T_up(t-1))
  T_lo(t)  = icp(lower_template, pcd, seed=T_lo(t-1))
  T_jaw(t) = inv(T_up(t)) @ T_lo(t)
```

**Why this approach:** (1) truly markerless — nothing to manufacture/attach, (2) reuses all
existing assets (`rigid_transform_svd`, `FramePose`/`JawFrame`, `jaw_tracker.save_motion`, `visualize_jaw`,
orchestrator), (3) the core ICP can be tested with synthetic data immediately — not blocked on real data.

**Main challenge (unlike 1/2):** the teeth are occluded by the lips/cheeks, only partly visible → low overlap
→ ICP must be **partial/robust** (trim far correspondences, seed from the previous frame,
gate on RMSE) or it locks onto the wrong tooth / slips to another arch.

**Shares with Pattern 1/2:** `jaw_tracker` (types + SVD + save), `marker_localizer`
(backproject depth→3D), `visualize_jaw`, `run_pipeline` (add a new mode).

---

## 🟢 Code work — priority (locked 2026-06-26): **P3-1 → P3-2 → P3-3 → P3-4**

- [x] **1️⃣ P3-1 Core ICP (point-to-point, robust/partial) — ✅ done (2026-06-26)** — `markerless_icp.py`: `ICPConfig`/`ICPResult`, `icp_register(source, target, init_T, cfg)` (cKDTree NN → `rigid_transform_svd` → iterate; trim correspondences beyond `max_corr_dist_mm` + `trim_ratio` quantile; stop when centroid-move < `tol_mm` or inliers < `min_inliers`) + `track_jaw_icp(upper_pts, lower_pts, frames, cfg, rmse_gate_mm)` (warm-start seed per frame from the previous frame, or `seed_upper`/`seed_lower` in a frame; RMSE gate; skip poorly-fit frames). +4 synthetic tests (recover transform from an identity seed / partial-overlap rejecting distractors 300 vs 120 / recover jaw motion for 2 arches / skip a frame with insufficient overlap) → **67-test** suite passes.
- [x] **2️⃣ P3-2 Backproject depth→point cloud + sampling — ✅ done (2026-06-26)** — `depth_cloud.py`: `depth_to_cloud(depth_m, K, z_range_mm, stride)` (vectorize the pinhole formula from `marker_localizer.back_project` over the whole image; mask NaN/≤0 + clip outside z-range; stride pre-downsample) + `voxel_downsample(points, voxel_mm)` (average per voxel, pure NumPy, no open3d) + `clouds_from_depth_dir(dir, pattern, K, ...)` (enumerate depth .npy in a folder → a cloud per frame, ordered by the frame number in the name; markerless needs no detections). +4 tests (backproject a plane / mask invalid+range / voxel reduces count within bounds / end-to-end depth→cloud→ICP recovers pose). The real depth format (.npy in meters) is data-blocked, but the math is fully tested.
- [x] **3️⃣ P3-3 Wire orchestrator — ✅ done (2026-06-26)** — `run_pipeline.py --track-mode markerless`: input = upper/lower mesh + `--depth-dir` + `--intrinsics` → `stage_track_markerless` (voxel-thin the mesh into a template → `clouds_from_depth_dir` → `track_jaw_icp` → `save_motion` → visualize). Skips all marker/detect/localize stages. New args: `--template-voxel-mm/--cloud-voxel-mm/--z-range/--icp-max-corr-mm/--icp-rmse-gate-mm`. +2 tests (loader orders frames / loaded clouds → tracker recovers jaw motion). ✅ Tested the template path on the real mesh: Lower 130k→8.4k(0.8mm)/2.6k(1.5mm), Upper 168k→10.4k/3.2k — **uses geometry only, never touches texture** → the lower-texture issue doesn't matter. Running for real end-to-end is blocked only on the depth video.
- [ ] **4️⃣ P3-4 Robustness — 🔴 data-blocked (deferred per policy)** — multi-start/seed recovery when ICP diverges, normal-space rejection, temporal smoothing (shared with the deferred P2-4). Best evaluated / measurable on real noisy depth → bundle with C-P3a.

---

## 🔴 Blocked on data/hardware — deferred to collect all at once (per the user's policy)

> 📋 Detailed collection guide for every set (all 3 approaches) is in `docs/clinic_data_collection.md` (P3 = D4a + D1; the mesh already exists)
- [ ] **C-P3a real iPhone TrueDepth video** (depth + RGB + intrinsics) during open-close/protrude/lateral — the same one Pattern 1/2 are waiting on
- [ ] **C-P3b clean IntraOral upper+lower mesh** (already have `data/IntraOral_JawTrack/`, but the lower texture is degraded — the mesh *geometry* is still usable for ICP because markerless doesn't depend on texture 🟢)
- [ ] **C-P3c accuracy validation** against marker-based (Pattern 1/2) on the same subject → measure how far off markerless is

> Markerless advantage: **no lower rescan for markers needed** — Pattern 1's issue (degraded texture / missing markers)
> doesn't apply because ICP uses tooth geometry, not colour/rings. The trade-off is possibly lower accuracy than marker-based
> when overlap is small → must measure for real (C-P3c).
