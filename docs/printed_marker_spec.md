# JawTrack — 3D-printed marker spec (raised dome, ID by size) — "Pattern 1.5"

> Updated 2026-06-26 | Team 4 | CP-2026-A4
> This document = **input for the manufacturing/3D-printing side** to make a new marker generation to collect clinic data with
> Designed to directly fix the failure mode of the flush 2026-06-10 markers

---

## 0. One-line summary
Print a **hemispherical dome** in dental resin, matte colour contrasting with the tooth, base Ø ~3 mm,
**encode the ID by a different radius of curvature / dome height per point** → detect with **sphere-fit**
(`extract_markers_sphere.py`), which reads *geometry*, not texture. Make **2 variants for comparison**:
(A) per-tooth bonded studs, (B) a combined printed clip/splint.

---

## 1. Why 3D-printed domes (tied to the real findings)

| Old problem (2026-06-10) | How the printed dome fixes it |
|---|---|
| flush marker had only colour/texture → lower posterior texture degraded → 2/4 markers lost → can't track | the dome has **real relief** → detect by **geometry**, no texture dependence → the lower-rescan issue disappears |
| geometric detectors A0/A1/A2 "completely dead" because the marker has no relief → trigger on tooth cusps | dome + **sphere-fit gate** = the discriminator the old relief lacked: a tooth cusp fits a sphere with an unexpected radius → rejected |
| the ring center from texture is sensitive to angle/occlusion | the **sphere center** is a solid 3D point recoverable from any angle/partial view (same reason as mocap balls) |
| the black ring has no colour → hard to separate arch/ID | **dome size = ID** → read the ID from geometry directly, no colour/constellation needed |

> 🔑 sphere-fit (route SPH) is already written + tested (`fit_sphere`, `detect_markers_sphere`, 4 tests) —
> just waiting for the real marker to plug in.

---

## 2. Dome geometry

- **Shape:** a hemisphere / spherical cap, smooth continuous surface
- **Base (base Ø):** ~3 mm (radius a ≈ 1.5 mm) — small enough that the footprint sits **below the tooth-cusp scale (~3 mm)**
  so band-pass/relief seeding can separate it from the natural tooth curvature
- **Height (h) = the ID encoder:** different height per point → different radius of curvature R
  (cap formula: `R = (a² + h²) / 2h`); sphere-fit returns R → decode into a size class
- **Base edge:** a clear rim (a height step) helps A2 curvature-rim and keeps the fit from slipping

### ID-by-size table — finalized set (base a = 1.5 mm, Ø3 mm)
| size class | h (dome height) | R (radius of curvature) | STL file |
|---|---|---|---|
| c0 | 0.80 mm | 1.806 mm | `output/markers/dome_c0.stl` |
| c1 | 0.58 mm | 2.230 mm | `output/markers/dome_c1.stl` |
| c2 | 0.40 mm | 3.013 mm | `output/markers/dome_c2.stl` |
| c3 | 0.25 mm | 4.625 mm | `output/markers/dome_c3.stl` |

> ✅ **Actually built (2026-06-26)** in Blender → exported all 4 STL + the combined plate `dome_set_plate.stl`;
> independently checked with trimesh: every piece is **watertight**, heights/bases exact, and **sphere-fit recovers the radius matching the design**
> (confirming route SPH will read the ID correctly). Δh = 0.22/0.18/0.15 mm — **every gap ≥0.15 mm** (a genuinely separable criterion:
> ≥ ~3× the scanner's vertical resolution) and every dome is **≤0.8 mm tall** (doesn't disturb occlusion).
> After the real print → measure the achieved radii and update `SphereConfig.expected_radii_mm` (the default is now set to this set).

### The most robust option (recommended if 4 sizes are hard to separate)
**Use size to split arches + position to split points:** every upper dome R≈2.4, every lower dome R≈4.0
(2 sizes, far apart, clearly separable) → **size tells the arch** (cleanly solves colourless upper/lower separation),
while within an arch use the existing constellation/position (`match_by_geometry`). Reduces the number of classes to separate to 2.

---

## 3. Colour + material (split cue duties by device)

- **Colour:** matte, contrasting with the tooth (dark blue/green) — so the **iPhone video can catch it by colour** (the relief is too small to catch in depth at 20–30 cm range) and so M1+SPH fire together → **fusion C1 gets 2 cues**
- **Material:** **biocompatible** dental resin (SLA/DLP, ~50 µm resolution, sufficient for mm-scale features)
- **Surface:** matte, non-glossy (avoids reflections, same issue as the old texture problem)

**Cue split:**
| Device | primary cue | what it gives |
|---|---|---|
| IntraOral scan (<100 µm) | **relief → sphere-fit (SPH)** | 3D position + ID in the dental frame, no texture dependence |
| iPhone video (depth ~1 mm) | **colour (M1/ring)** | per-frame detection → back-project |

---

## 4. Two attachment variants (do both for comparison)

**A) Per-tooth bonded studs (Pattern 1.5 — closest to the original workflow)**
- Print small domes with a flat base → bond to the **buccal** surface with dental adhesive, ≥4/arch, spread out, not collinear
- Avoid the occlusal surface, height ≤ ~0.8 mm so it doesn't disturb occlusion
- *Pros:* works with the P1 pipeline immediately, markers are small *Cons:* many bond points, must remove one at a time

**B) Combined printed clip/splint (matches Pattern 2)**
- Print a clutch with domes built in, one-piece on/off, no tooth bonding
- Same frame as `pattern2_carrier_spec.md` (but the markers are **relief domes** instead of/in addition to ArUco)
- Must keep **non-coplanar** per the P2 spec (domes of different heights already help avoid a single plane)
- *Pros:* single seating, no tooth damage, combines many markers accurately from CAD *Cons:* must scan/print a clip that fits the mouth

> Collect data for both A and B on the same person → directly compare accuracy/convenience/recall ("keep everything for comparison" policy)

---

## 5. Feeding back into the pipeline

1. **Measure the real layout after printing** (CAD/CMM/scan): dome center points (mm) + **the real radius of curvature R per point**
2. Set `SphereConfig.expected_radii_mm` = the measured R set, `radius_tol_mm` to cover print tolerance
3. Run `detect_markers_sphere` on the scan → `dental_markers.json` (same schema) → into `jaw_tracker`/`run_pipeline` as usual
   - labels come from the size class (`U1..`/`L1..`) — the ID is geometric, consistent across every scan
4. The video uses the colour detector (M1/ring) as before; fusion C1 combines SPH(scan)×colour for extra confidence

---

## 6. Pre-print / acceptance checklist
- [ ] biocompatible resin, matte surface, colour contrasting with the tooth
- [ ] base Ø ~3 mm (a≈1.5), footprint below the tooth-cusp scale
- [ ] ≥4 domes/arch, spread out, not collinear, height ≤0.8 mm (variant A doesn't disturb occlusion)
- [ ] **size/height per class far enough apart to separate on the real scanner (Δh ≥ ~0.15 mm)** — test-scan one piece before mass production
- [ ] (B) clip rigid, re-seats in the same position, domes non-coplanar
- [ ] measure the real layout + R → `dental_markers.json` + set `expected_radii_mm`
- [ ] pass criterion: `detect_markers_sphere` returns ≥3 (target 4)/arch, small fit residual, IDs don't collide

---

## 7. What it unlocks / limitations

**Unlocks:** detectors A0/A1/A2 become usable again + the new route SPH (sphere-fit, ID by size) +
**no lower rescan for markers** (reads geometry) + colourless arch separation by size.
**Limitations:** the TrueDepth video side still relies on colour (the relief is too small to catch in depth) → not truly markerless on the video side;
must test bonding/printing/size separation on real parts (see §6).

> Related: `extract_markers_sphere.py`, `docs/pattern2_carrier_spec.md`, `docs/marker_detection_methods.md`,
> `docs/clinic_data_collection.md` (add a "manufacture 3D-printed markers" item to the collection set)
