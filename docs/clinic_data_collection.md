# JawTrack — clinic data-collection list (all approaches) + detailed how-to

> Updated 2026-06-26 | Team 4 | CP-2026-A4
> The central document that `pattern1/2/3_remaining.md` reference — all 3 approaches' code has reached the "real-data wall" together
> **Principle: collect everything in one round.** What remains for every approach converges on a few items (a TrueDepth video + a lower rescan)
>
> 🎯 Focus = jaw motion, all 3 approaches

---

## 0. Why collect it all at once — one item serves several approaches

| Data | P1 (tooth marker) | P2 (carrier) | P3 (markerless) |
|---|:---:|:---:|:---:|
| D1 Camera intrinsics | ✅ | ✅ | ✅ |
| D2 IntraOral scan + marker (upper+lower) | ✅ | — | ✅ (geometry only) |
| D3 Bite scan (occlusion) | ✅ | ✅ | ✅ |
| D4a TrueDepth video — marker on the teeth | ✅ | — | ✅ ♻️ |
| D4b TrueDepth video — wearing the carrier | — | ✅ | — |
| D5 Manufacture carrier + ArUco | — | ✅ | — |
| D6 Carrier-on-teeth scan | — | ✅ | — |
| D7 Validation set (≥10 people) | ✅ | ✅ | ✅ |
| D8 Device spec + format confirmation | ✅ | ✅ | ✅ |

> 🔑 **The money-saver:** the **D4a (marker on the teeth)** video serves both P1 *and* P3 — because P3 markerless
> reads *tooth geometry* and ignores the marker. Better yet, the same clip gives **P1 = reference (ground truth)**
> versus **P3 = markerless** on the same frames → yields the accuracy measurement **C-P3c for free** (no extra shoot).

---

## 1. Equipment needed (prepare before collection day)

- **An iPhone with TrueDepth** (Face ID, model X or newer) + an app recording **RGB + depth + intrinsics + timestamp together**
  - ✅ **app written (2026-07-02): `JawTrackCapture/`** — exports the exact pipeline format
    (depth .npy float32 meters / intrinsics at depth resolution / RGB 4:3 matching depth FOV / t_ms in session.json)
    install+use: `JawTrackCapture/SETUP.md` (needs Xcode + a real iPhone)
  - **validate every captured session with `JawTrack/validate_capture.py <session_dir>`** before every clinic visit
    (catches: wrong units mm/meters, RGB 16:9 paired with 4:3 depth, intrinsics at the wrong resolution, unpaired frames)
  - ⚠️ not yet built onto a real device — remaining: install Xcode → build → capture 1 test clip → run the validator
- **An IntraOral scanner** (SHINING 3D or equivalent) exporting a **textured PLY (mm)**
- **Fiducial markers** on the teeth — **new generation = 3D-printed domes (relief + colour) per `docs/printed_marker_spec.md`**
  print both variants for comparison: (A) per-tooth bonded studs, (B) a combined printed clip/splint. The dome fixes the texture issue of the old flush markers
  (detected by geometry via sphere-fit → no texture dependence, dome size = ID). Prepare + test-scan 1 piece before mass production (check size separation)
- **A checkerboard** printed on a flat rigid board (e.g. 9×6 cells, 25 mm each) for calibration (if the app doesn't provide intrinsics)
- **(P2)** a carrier/clutch made per `docs/pattern2_carrier_spec.md` + ArUco attached
- A stand/head rest, even lighting (avoid shadows/reflections on the teeth), air syringe to dry the teeth

---

## 2. D1 — Camera intrinsics (iPhone camera)

**Used for:** backprojection (P1/P3) and PnP (P2) need `fx, fy, cx, cy` **at the depth-map resolution**.

**How to collect — pick one:**
1. **(Recommended) pull straight from ARKit** — the app records `ARFrame.camera.intrinsics` per frame (usually constant across the clip if focus is locked). Save as `intrinsics.json` at depth resolution.
2. **Checkerboard calibration** (if the app doesn't provide it) — shoot the checkerboard from ~20 angles/distances (tilted, near-far) at **the same resolution as the depth stream** → `cv2.findChessboardCorners` + `cv2.calibrateCamera` → gives K + distortion.

**Format the code accepts** (`marker_localizer.CameraIntrinsics.from_json`):
```json
{"fx": 590.0, "fy": 590.0, "cx": 320.0, "cy": 240.0, "width": 640, "height": 480}
```
**Pass criterion:** reprojection error at calibration < 0.5 px; `width/height` in the json = the exact depth-map size.
**Caution:** if RGB and depth have different resolutions (e.g. RGB 1920×1440 vs depth 640×480), you must know both → the code rescales with `--rgb-size`. **Intrinsics must always be relative to the depth resolution.**

---

## 3. D2 — IntraOral scan with markers (upper + lower)  🔴 **mandatory work: rescan the lower**

**Used for:** the 3D positions of markers in the dental frame (P1) and the arch *geometry* as a template (P3).

**Current status:** a scan exists, `2026-06-10_100_591-{Upper,Lower}Jaw.ply` — **upper 4 markers complete**, **lower only 2**
(posterior texture degraded to mosaic → the other 2 markers lost). **The lower jaw = the moving part, needs ≥3 markers
→ the lower must be rescanned (C2/hard requirement).** Without a rescan, P1 can't run for real even if the code is 100% done.

**How to collect:**
1. **Attach the markers first** — on the **buccal** tooth surface, both upper and lower, **≥4 points/arch spread across the arch**
   (anterior-middle-posterior, both left-right), not clustered, not in a single straight line
2. **Dry the teeth** to reduce saliva/reflections (the main cause of distorted texture)
3. **Scan the whole arch while the markers are attached** — scan slowly, fully covering the **buccal posterior molar surface**
   (the area that broke last time). Export a **textured PLY (+ PNG)** in **mm**
4. **Check before removing the markers** — inspect the posterior tooth texture: must clearly see ≥4 marker rings/arch,
   no mosaic/black holes. **If the posterior is degraded → rescan immediately** (don't wait)

**Pass criterion:** both upper and lower have **≥3 (target 4) markers** readable in the texture, no posterior dropout, units mm,
realistic bbox (~70×62×30 mm). Record the filename + date + patient/volunteer.

> P3 works even if the lower texture is degraded (reads geometry) — but **P1 doesn't** if lower markers <3 → a rescan for P1 is still required.

---

## 4. D3 — Bite scan (occlusion pose = Zero Jaw Position)

**Used for:** defining the jaw's "zero position" (T_jaw = identity at occlusion) as the reference frame for all motion.

**How to collect:** have them bite normally (centric occlusion) then **scan a bite registration** (scan the buccal side while biting
so both upper+lower are in one frame) → gives the upper↔lower pose relationship when fully closed.
**Pass criterion:** the upper+lower meshes can be aligned to each other from this bite (used to set zero in `visualize_jaw`/exporter).

---

## 5. D4 — iPhone TrueDepth video (the core every approach is waiting on)

**Used for:** the real motion input — unblocks end-to-end for P1/P2/P3 + the smoothing work (P1#4, P2-4, P3-4).

**Motions (every clip) — ~3 slow reps each:**
1. Hold occlusion for 2–3 seconds (the zero reference frame)
2. **Open–close** the mouth
3. **Protrude** the chin forward (protrusion)
4. **Lateral left–right** (lateral excursion)

**Shooting conditions (critical for depth quality):**
- distance **~20–30 cm** so the teeth/markers are in frame and within the depth range where TrueDepth is accurate (nearest sharp)
- **even lighting, no backlight**, teeth don't glare, **open enough to see the teeth/markers** throughout
- **lock exposure/focus**, disable beauty filter, **≥30 fps**, avoid motion blur (move slowly)
- keep the head as still as possible (move the camera instead if needed) — every method tracks relative to the camera
- verify **depth isn't NaN across the tooth region** (TrueDepth sometimes drops holes at close range/narrow angles)

**Must shoot 2 variants (by approach):**
- **D4a — marker on the teeth** (do it with D2 while the markers are still on) → serves **P1** and **P3** *and* is the comparison clip C-P3c
- **D4b — wearing the carrier (ArUco)** → serves **P2** (do it after making the carrier D5; may be a separate session)

**Pass criterion:** every clip has RGB+depth+intrinsics+timestamp complete, ≥30fps, usable depth over the tooth region,
(D4a/b) markers/ArUco clearly visible in RGB for most frames.

> **Record them paired:** clip ↔ D2 scan ↔ D1 intrinsics of "the same person/same session" must be matchable (name folders clearly).

---

## 6. D5 + D6 — Pattern 2 only (carrier)

**D5 manufacture carrier + attach ArUco** — per `docs/pattern2_carrier_spec.md`:
DICT_4X4_50, ids upper 0–3 / lower 10–13, markers 6–8 mm, **≥4/arch**, **depth spread ≥4 mm (not coplanar)**,
matte surface, rigid clutch firmly attached. **Measure the real layout (CAD/CMM) → `carrier_markers.json`** (mm, marker center points).
*Pass criterion:* passes the spec checklist; the z values in the json are not all equal (confirms non-coplanar).

**D6 carrier-on-teeth scan** (if the layout is measured from CAD = carrier frame, not the dental frame):
wear the carrier on the teeth then **scan so both the carrier's markers and the teeth are visible** in one frame → used for
carrier→dental registration (P2-2). *If the layout is measured directly from a scan on the teeth = already in the dental frame → skip D6 (registration = identity).*
*Pass criterion:* know the position of all 4+ markers/arch in both the carrier frame and the dental frame (≥3 shared/arch).

---

## 7. D7 — Validation set (volunteers ≥10 people, for S7)

**Used for:** measuring the target spec **RMSE ≤ 0.5 mm, ≥30 fps**.
**How to collect:** repeat **D1+D2+D3+D4** with **≥10 volunteers** (same protocol for everyone).
For C-P3c: use the D4a clip to compare P1 (reference) vs P3 (markerless) on the same person.
**Pass criterion:** ≥10 complete sets passing the D2/D4 quality criteria; enough ground-truth to compute RMSE.
**PDPA:** obtain consent, store encrypted, plan to delete the raw data.

---

## 8. D8 — Device spec + format confirmation (not a "shoot" but must be obtained before closing out)

- **the app's depth format:** confirm the exported fields — is depth in **meters**, invalid = NaN/0,
  per-frame filenames (the code expects `depth_{frame:06d}.npy`, float32, one per frame), the units/axes of intrinsics
  (checked automatically by `JawTrack/validate_capture.py`)
- **devices:** iPhone model, IntraOral scanner model, real RGB/depth resolutions

> The format the code currently expects (adjustable if the app differs): depth `.npy` float32 meters per frame, NaN/0 = invalid,
> intrinsics.json (§2). If it differs → task P1#3 adjusts the loader to match.

---

## 9. Collection order in 1 session (efficient, no repeats)

1. **D1** — confirm/set intrinsics (or shoot the checkerboard)
2. **Attach markers** to upper+lower teeth (≥4/arch, buccal, spread out) → **dry them**
3. **D2** — IntraOral scan of both arches with markers on → **check posterior texture before removing** (fail = rescan)
4. **D3** — bite scan (occlusion)
5. **D4a** — TrueDepth video with markers on (open-close/protrude/lateral ×3) → gives P1 + P3 + C-P3c
6. **Remove the markers**
7. **(P2 — possibly a different day after making the carrier)** wear the carrier → **D6** carrier-on-teeth scan → **D4b** video wearing the carrier
8. Repeat 1–6 (and 7) with **≥10 volunteers** = **D7**
9. In parallel: confirm **D8** (format/devices) with the app team + run `validate_capture.py` on the first clip

> **Be sure before the clinic:** the app can actually record depth+RGB+intrinsics+timestamp together (test with a mock first),
> or the trip is wasted. Name files/folders to link person–session–arch–clip consistently across every set.

---

## 10. Summary of each approach's "real blocker" (all code is done)

| Approach | Blocked by |
|---|---|
| **P1** tooth marker | **D2 lower rescan ≥3 markers (mandatory)** + D4a + D1 (+D3 zero) |
| **P2** carrier | **D5 manufacture carrier** + D6 + D4b + D1 |
| **P3** markerless | **D4a TrueDepth video** + D1 (mesh geometry already exists, no rescan for markers needed) |

**The single shoot that unlocks the most:** **D4a (marker-on-teeth video) + lower rescan** →
runs P1 + P3 + the C-P3c accuracy measurement all at once. P2 must wait for the carrier to be made.
