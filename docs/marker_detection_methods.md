# Marker Detection Methods — Fiducial Marker Detection Catalog (Track B)

> Updated 2026-06-26 | Team 4 | CP-2026-A4
> This document records **every method considered** for detecting fiducial markers on a dental scan,
> to guide the next task and to **keep the code for every method for comparison** (nothing is deleted).

---

## Context & current status

**Goal:** find the 3D positions of markers on the intraoral scan (PLY + texture PNG) to feed `jaw_tracker.py` (needs ≥3 markers/jaw).

**Marker characteristics (real data 2026-06-10):** a dark (black) ring with a hole in the center, on the buccal tooth surface — **round, ~3 mm scale, slightly raised from the tooth surface**.

**Key insight:** raw height is not the discriminator, because the whole tooth is convex (cusps/crowns). What the tooth **does not have** is a **"small-scale flat round disc with a sharp raised step edge"** → a good discriminator must combine **scale + roundness + a stepped (rim) edge + a flat (planar) top + colour**.

```
Cross-section:   tooth cusp             marker (sticker)
                  ___                    ___________
                 /   \                  |           |   ← flat top (planar top)
         ______/     \______      _____|           |_____
             smooth dome, low       ↑ edge = sharp raised step (step/rim)
             uniform curvature       curvature spikes into a "closed loop"
             (open)
```

---

## Code status (all kept for comparison)

| Method | File | Status | Real-data result |
|---|---|---|---|
| **M1 — colour (colour ring clustering)** | `JawTrack/extract_dental_markers.py` | ✅ done + tested | Upper **4/4**, Lower **2/4** (lower texture is mosaic noise) |
| **M2/A0 — relief (single-scale relief)** | `extract_markers_relief.py` `detect_markers_relief` | ✅ done + tested | **over-triggers**: 23 upper / 28 lower, matched to colour = **0** (catches tooth cusps instead) |
| **A1 — band-pass relief (DoG)** | `detect_markers_bandpass` (`--geometry-method bandpass`) | ✅ done + tested | 🔴 **ran on real data: over-trigger 19/18, matched colour 0** |
| **A2 — curvature-rim** | `detect_markers_curvature` (`--geometry-method curvature`) | ✅ done + tested | 🔴 **ran on real data: over-trigger 34/30, matched colour 0** |
| **B1 — render-to-2D panorama** | `extract_markers_render2d.py` `detect_markers_render2d` (+ `run_pipeline --extract-method render2d`) | ✅ **tuned (best)** | 🟢 **Upper 4/4 (Δ≤0.62mm), Lower 2/2 (Δ≤0.54mm), FP=0** after adding merge-arcs + roundness gate 0.40 |
| **C1 — multi-cue fusion (ensemble)** | `extract_markers_fusion.py` `detect_markers_fusion` (+ `run_pipeline --extract-method fusion`, default) | ✅ done + tested | 🟢 **real run: Upper 4/4 conf=1.0 (both color+render2d confirm), Lower 2/2 conf=1.0** |
| **SPH — sphere-fit (3D-printed dome)** | `extract_markers_sphere.py` `detect_markers_sphere` | ✅ done + tested (synthetic) | ⏳ awaiting real dome markers — designed to fix the flush issue: fit a sphere → ID by radius, no texture dependence (see `docs/printed_marker_spec.md`) |
| Compare M1 vs M2 | `compare_methods()` + `run_pipeline.py --extract-method {color,relief,render2d,fusion,both}` | ✅ | fusion = default downstream; relief is diagnostic only |

> **77 tests pass** in total — run `cd JawTrack && /opt/miniconda3/envs/dent/bin/python -m pytest tests/ -q`
> Select the method-2 variant via `extract_markers_relief.py --method relief --geometry-method {single,bandpass,curvature}` (dispatcher `detect_markers_geometry`)
> **Policy: never delete any method.** Every method sits behind a `--method` / `--extract-method` flag so it can always be compared.

---

## Method catalog (implemented + still-ideas)

> 🔴 **Conclusion from real data (2026-06-26): the entire A group is a dead end for this scan set.** A0/A1/A2 were run for real and over-trigger (19–34 points/arch) with matched colour markers = **0** every time → confirming the 2026-06-10 markers are **flat printed rings with no usable relief**; the real signal is in **colour/texture**. So skip A3/A4 (pure geometry) for the current data → focus on group B (render texture as 2D). Group A only becomes valuable if next round's scan switches to embossed/raised markers.
> ✅ **Update: the team decided to make a new 3D-printed dome marker (2026-06-26)** → group A "becomes valuable again" as predicted; added route **SPH (sphere-fit)** that uses a relief seed + a sphere gate to discriminate cusps (see the status table + `docs/printed_marker_spec.md`).

### Group A — tune geometry to be scale/shape-selective

**A0. Single-scale relief** — ✅ done (M2). over-triggers on cusps → serves as a baseline

**A1. Band-pass relief (DoG on the surface)** — ✅ **done** (`detect_markers_bandpass`)
- Implemented: `band(v) = (smooth_small − smooth_large)(v)·N` (difference-of-smoothings) → removes tooth-scale curvature, leaving marker-scale bumps
- Tests: finds marker-scale discs, baseline single-scale over-triggers on domes | next: run real data + tune radii

**A2. Curvature-rim / closed-loop** — ✅ **done** (`detect_markers_curvature`)
- Implemented: normal-projected Laplacian `|(mean(neighbours)−v)·N|` → spikes at the sticker's "raised step edge", ~0 on smooth surfaces/cusp domes; cluster the edge → center = disc center
- Tests: finds the disc rim, rejects gentle domes, peak at the edge > 3× the dome | next: run real data; can extend into a true closed-loop/annulus

**A3. Flat-top facet detector**
- Idea: find a "flat island" (small planar patch ~3 mm) surrounded by a rim; the tooth is curved everywhere, so a small flat patch is anomalous = marker
- Signal: geometry | effort: medium

**A4. RANSAC fit disc/annulus model**
- Idea: fit the known marker shape (round disc r≈1.5 raised from the local plane) | highest accuracy, needs a good init
- Signal: geometry | effort: medium-high

**SPH. Sphere-fit on a 3D-printed dome** — ✅ **done** (`detect_markers_sphere`), synthetic-tested
- Implemented: seed with relief/band-pass (find a raised blob) → **fit a sphere** per cluster (`fit_sphere`, algebraic LS) → gate on fit-residual + expected radius → **ID by radius of curvature (size class)**; center = sphere center (a solid 3D point)
- 🔑 **sphere-fit is the discriminator the old relief lacked:** a tooth cusp fits a sphere with an unexpected radius / high residual → rejected (group A becomes usable again once the marker is a **3D-printed raised dome** as predicted); dome size = ID → separates arch/point without colour
- 4 tests: fit returns center/radius/residual≈0; identifies domes by size (not position); rejects wrong-radius cusps; smooth surface = 0 markers | next: run real dome markers + set `expected_radii_mm` from measurements (see `docs/printed_marker_spec.md`)

### Group B — reframe as 2D (most practical)

**B1. Render-to-2D then detect in the image** — ✅ **done** (`detect_markers_render2d`)
- Implemented: no GL renderer — **rasterize colored vertices into a panorama** that unrolls the arch (PCA occlusal frame → θ,height; outermost/buccal wins the z-buffer) + a posmap storing 3D per pixel → detect the black ring in 2D (connected-components + min-enclosing-circle radius + **PCA roundness** to reject broken arcs/gumline + absolute contrast gate to reject uniform regions) → back-project the center from the posmap
- Big advantage: **avoids UV-atlas tile breakup**; the marker is clearly visible in the 2D image (see `output/panorama_*.png`); back-projection is accurate to **Δ≤0.62mm vs colour**
- 🟢 **real result: Upper 4/4, Lower 2/2 + a 3rd lower candidate** (may solve the Lower<3 issue) | next: triage extras (gumline FP vs real marker), keep tuning, fit an arch curve to the teeth only (exclude palate) to raise recall

### Group C — combine multiple signals (most robust, reuses existing code)

**C1. Multi-cue fusion** — ✅ **done** (`detect_markers_fusion`)
- Implemented: **ensemble of M1(colour-3D) + B1(render2d)** — excludes relief (noise). Merge nearby 3D proposals (merge 2.5mm) → confidence = n_cues/2 (1.0 = both confirm, 0.5 = single method). `--min-cues 2` = keep only what both see (precision), `1` = union (recall)
- 🟢 **real result: Upper 4/4 conf=1.0, Lower 2/2 conf=1.0** (every one confirmed by 2 independent cues, agreeing <1mm) — reports confidence, doesn't hallucinate markers. Does not recover the lower posterior (no signal in either cue = correct)

**C2. Spatial prior (arch-line)**
- Idea: fit the arch curve → force markers onto the buccal surface, ordered along the tooth line, at similar height → reject off-line candidates
- Signal: prior | use to reinforce other methods | effort: medium

### Group D — learning-based (later)

**D1. Few-shot patch classifier** (2D CNN on the render, or a small PointNet)
- Blocked on data: scans currently have very few labels, not worth it yet | effort: high

---

## 🔴 Conclusion on lower-jaw marker count (2026-06-26)

Inspected the raw 3D dark clusters across the whole lower mesh (bypassing the panorama): **the lower jaw truly has only 2 markers** (x≈−3.5, x≈1.2) + **1 faint marginal one** (x≈7.7, only ~13 dark verts, appears only at the 15% percentile). **There is no 4th** — the posterior molars (x>10) have no dark ring at all. B1 (relaxed thresholds) also fails to recover the 3rd (too faint / in a low-coverage zone). → **This is a data limitation, not an algorithm one**: the lower jaw must be **rescanned** to get ≥3 clear markers before SVD can proceed. Upper = complete 4 (B1 4/4).

## Questions to clear with the clinic/team (determine which method will work)

1. How **thick/raised** is the marker actually (how many μm)? Flat-printed or embossed?
   - If **truly flat** → group A (relief) helps little, must rely on colour+contrast (B/C)
   - If **clearly raised** → group A becomes the hero
2. Can next round use **embossed hemispherical markers or ArUco/coded markers** (the plan already has ArUco as a fallback) — switching to raised/clearly-ID'd markers makes detection much easier
3. Rescan the lower jaw to get ≥3 clear markers (current issue: Lower = 2)

---

## Recommended priority (for the next session)

1. **C1 multi-cue fusion** + **A1 band-pass relief** — build on existing code, low effort, fast results, keep every method for comparison
2. **B1 render-to-2D** — fixes the root atlas problem, opens the door to Hough/template/blob approaches (a bit more investment but clean)
3. **Hardware-wise** — push embossed/coded markers for the next scan
4. A2/A3/A4, C2, D1 — reserves depending on the results of items 1–2

> For every method implemented, add it behind a new `--method` flag (don't replace the old one) + a synthetic unit test, to uphold the "keep everything for comparison" principle.
