# JawTrack — Pattern 2 (marker on a removable carrier): what remains

> Updated 2026-06-26 | Team 4 | CP-2026-A4
> Designed from scratch (no hardware yet) — chose **ArUco coded markers** on a carrier (clutch/splint)
> because it solves everything Pattern 1 hit: unique IDs → no arch guessing / no ambiguity, robust detection
> on a controllable surface (not degraded enamel texture)

---

## Concept
Two carriers (upper anchored to the maxilla, lower to the mandible), each with ≥3 ArUco markers.
Marker positions are known in advance (`carrier_markers.json` — same schema as `dental_markers.json`
but keyed by ArUco id). Tracking = the same SVD 6DOF; jaw motion = lower carrier relative to upper.

**Shares directly with Pattern 1:** `marker_localizer`, `jaw_tracker`, `registration`, `visualize_jaw`, orchestrator.

---

## ✅ Done (2026-06-26)
- [x] **ArUco detector** — `marker_detector_aruco.py`: `detect_aruco()` (cv2.aruco, sub-pixel) → id + arch + center; `ArucoConfig` (dict + upper/lower ids); no MarkerTracker/relabel needed because the ID = a stable label
- [x] **Carrier geometry schema + example** — `carrier_markers.example.json` (key = ArUco id, split upper/lower)
- [x] **Wire orchestrator** — `run_pipeline.py --marker-mode aruco`: derive id→arch from the carrier file, detect→localize→track while **skipping relabel** (ids are already labels). `stage_track` chooses automatically among 3 paths (ids=labels / prefix / geometry)
- [x] **4 synthetic tests** (generate real ArUco + detect + track by id) → **56-test** suite passes

---

## 🟢 Code work — priority (locked 2026-06-26): **P2-1 → P2-2 → P2-3 → P2-4**

- [x] **1️⃣ P2-1 PnP pose from RGB — ✅ done (2026-06-26)** — `carrier_pose.py`: `solve_pose_pnp` / `solve_arch_pose_pnp` / `track_jaw_pnp` (cv2.solvePnP SQPNP) recover the carrier's 6DOF pose per frame from **RGB + intrinsics directly, no depth** → jaw motion = lower relative to upper. +4 synthetic tests (project→recover) → **60-test** suite passes. 🔑 **Found a key constraint:** the markers on the carrier **must not be coplanar (they must span depth)** or PnP is ambiguous (planar flip) → this becomes a carrier-design constraint (see P2-3)
- [x] **2️⃣ P2-2 Carrier→dental registration — ✅ done (2026-06-26)** — `carrier_registration.py`: `register_carrier_to_dental`/`register_carriers` (rigid fit from a carrier-on-teeth scan, reuse `registration.register_points`) + `jaw_motion_to_dental` (re-express jaw motion in the dental frame via per-arch carrier→dental). If the carrier is already defined in the dental frame → identity (no-op). +3 tests (recover transform / passthrough / end-to-end map into the dental frame) → **63-test** suite passes.
- [x] **3️⃣ P2-3 Recommended carrier/board spec — ✅ done (2026-06-26)** — `docs/pattern2_carrier_spec.md`: DICT_4X4_50, IDs `upper 0-3`/`lower 10-13`, size 6–8 mm, **≥4 markers/arch**, **z-spread ≥4 mm (non-coplanar — forced by the P2-1 flip)**, no collinear triples, matte surface, clutch attachment + how to feed values back into `carrier_markers.json` (mm, center points) + a manufacturing checklist + acceptance criteria (median reproj <~1.5px, no flip). A direct input for the hardware side.
- [ ] **4️⃣ P2-4 Smoothing/robustness** — outlier filtering, partial-occlusion handling, interpolation (shared with P1). Do this last — best evaluated on real noisy data.

---

## 🔴 Blocked on data/hardware — deferred to collect all at once

> 📋 Detailed collection guide for every set (all 3 approaches) is in `docs/clinic_data_collection.md` (P2 = D1, D4b, D5, D6)
- [ ] **C-P2a manufacture the carrier + attach real ArUco** (or ArUco stickers) → calibrate the real layout
- [ ] **C-P2b real iPhone TrueDepth video** while wearing the carrier (open-close/protrude/lateral) + intrinsics + depth
- [ ] **C-P2c carrier-on-teeth scan** (for carrier→dental registration if needed)

> Advantage: Pattern 2 **doesn't hit Pattern 1's texture/rescan problem** — the markers are on a controllable surface and the IDs are unique.
