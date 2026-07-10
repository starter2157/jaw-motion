# JawTrack — Pattern 2: recommended carrier / ArUco-board spec (P2-3)

> Updated 2026-06-26 | Team 4 | CP-2026-A4
> This document is the **input for the hardware/manufacturing side** — it converts the findings from the code (P2-1, P2-2)
> into physical, manufacturable requirements, which then feed back into the pipeline via `carrier_markers.json`
> (same schema as `carrier_markers.example.json`)

---

## 0. TL;DR (if you read one line)
Two carriers (upper/lower), each with **at least 4 ArUco DICT_4X4_50 markers per arch**,
marker size **6–8 mm**, IDs unique across arches, and the **markers must not be coplanar
(spread along the depth axis ≥ 4 mm)** — because RGB-only PnP of a coplanar marker set can flip.

---

## 1. Why it has to be this way (tied to the implemented code)

| Requirement | Where it comes from | What breaks if you ignore it |
|---|---|---|
| **Unique ID** per marker | `marker_detector_aruco.py` uses the id directly as the label (no relabel) | duplicate ids → wrong marker↔arch pairing → distorted pose |
| **≥ 3 markers visible simultaneously/arch** | `MIN_MARKERS_PER_ARCH=3`, PnP needs ≥3 points | frames seeing <3 are skipped → that segment is lost |
| **markers span the depth axis (non-coplanar)** | P2-1: planar-PnP flip ambiguity | pose flips front/back ~randomly → jaw motion jumps |
| **layout measured in real mm** | `carrier_markers.json` feeds `solve_pose_pnp` as object points | wrong scale/position → high reprojection error, pose bias |
| **matte, non-reflective surface** | ArUco needs sharp black-white edges | reflective enamel/glossy resin → detection fails (same problem as Pattern 1 texture) |

> 🔑 Item 3 is the heart of it — it's why the carrier **should not be a single flat plate**.

---

## 2. Recommended spec

### 2.1 ArUco dictionary & ID
- **Dictionary:** `DICT_4X4_50` (matches the `ArucoConfig` default; 4×4 tolerates low resolution / motion blur better than 5×5/6×6 at in-mouth capture distances)
- **ID ranges:**
  - upper (maxilla): `0, 1, 2, 3` (`upper_ids`)
  - lower (mandible): `10, 11, 12, 13` (`lower_ids`)
  - leave a gap → avoids confusion when debugging, room to grow markers from 4→6 later
- **Count:** **4 per arch** (not 3) — leaves 1 redundant marker when one is occluded (tongue/saliva/camera angle) while keeping ≥3

### 2.2 Physical size
- **Marker size (outer black border):** **6–8 mm** per side
  - smaller than 6 mm → at ~150–250 mm in the mouth, too few pixels, corner refinement is unstable
  - larger than 8 mm → wastes carrier space, blocks teeth / disturbs occlusion
- **Quiet zone (white border):** ≥ 1 module around the marker (≈ the size of one cell of the 4×4 grid)
- **Spacing between markers:** ≥ 3 mm edge to edge

### 2.3 Geometric layout (most important)
- **Depth spread (z-spread) ≥ 4 mm** between markers within the same arch
  - achieve it by: mounting on a curved surface / stepped / short posts of varying height — **never place them all on a single flat plane**
  - 4 mm is the tested minimum that fixes the flip (the test uses ±9 mm for margin)
- **Angular spread:** don't line the markers up in a straight line — cover a 2D area (avoids a degenerate 3-point collinear PnP)
- **All within the camera's view cone simultaneously** throughout open-close-protrude-lateral (test the field of view before printing for real)

### 2.4 Material & attachment
- **Surface:** matte resin / matte-printed labels — anti-glare; the black border must contrast strongly with the white background
- **Carrier body:** rigid splint/clutch — **must not move relative to the teeth during capture** (PnP assumes rigidity)
- **Tooth attachment:** an occlusal clutch + impression material (bite registration) or a clip; must be removable and re-seat in the same position
- **Separate upper/lower pieces** anchored to each jaw (upper=maxilla, stationary; lower=mandible, moving)

---

## 3. Feeding values back into the pipeline

After manufacturing/attaching the real markers → **measure the layout** (from the designed CAD, or a scan/CMM) then write `carrier_markers.json`:

```json
{
  "upper": { "0": [x,y,z], "1": [x,y,z], "2": [x,y,z], "3": [x,y,z] },
  "lower": { "10": [x,y,z], "11": [x,y,z], "12": [x,y,z], "13": [x,y,z] }
}
```
- units **mm**, use the **marker center point**
- coordinate frame: if measured from the carrier CAD → it's the "carrier frame" → you must do **P2-2 carrier→dental registration** (scan carrier-on-teeth) to map into the dental frame
- if the layout is measured from a scan of the carrier worn on the teeth directly → it's already in the dental frame → registration = identity (skip P2-2)

> z values in the JSON that are **not all equal** = evidence you followed item 2.3 (non-coplanar).

---

## 4. Pre-manufacturing checklist
- [ ] ArUco DICT_4X4_50, IDs matching `upper_ids`/`lower_ids`, unique across arches
- [ ] ≥ 4 markers/arch, size 6–8 mm, quiet zone ≥1 module
- [ ] z-spread ≥ 4 mm within an arch (not coplanar) — **this one is non-negotiable**
- [ ] no 3 collinear markers
- [ ] matte, high-contrast surface
- [ ] carrier rigid, firmly attached, re-seats in the same position
- [ ] every marker within the camera FOV throughout the target motion range
- [ ] measure the real layout → `carrier_markers.json` (mm, center points)

---

## 5. Acceptance notes (linked to clinic data — deferred to collect all at once)
Matches `pattern2_remaining.md` §🔴:
- **C-P2a** manufacture the carrier + attach ArUco → calibrate the real layout against the CAD
- **C-P2b** real iPhone video while wearing the carrier → measure the real reprojection error (target: low median, see the `carrier_pose.main` print)
- **C-P2c** carrier-on-teeth scan → feed P2-2 (if the layout wasn't already in the dental frame)

> Preliminary pass criterion: median reprojection < ~1.5 px and the pose doesn't flip between frames (jaw motion continuous, no jumps)

---

# Appendix A — max-accuracy design: the "extraoral marker tree" (2026-06-26)

> Chosen direction: a removable carrier + markers, designed to be **accurate in both mm (translation) and degrees (rotation)**
> Not attached tooth-by-tooth, supports edentulous patients (anchor to a denture/baseplate), easy to remove/re-seat

## A.1 What determines accuracy (physics → design)

| Factor | Affects | Resulting design |
|---|---|---|
| **Marker spread (baseline)** | **degrees** most | spread markers as wide as possible (arm/frame ~30–50 mm) — 2 close points = distorted rotation |
| **Spread along the depth axis (non-coplanar)** | out-of-plane degrees + flip prevention | markers at **several depth levels ~15–20 mm**, not a single flat plate |
| **Marker count / measured corners** | mm + degrees (averages noise ~1/√N) | ≥4–6 markers/frame; use **ArUco** (4 sub-pixel corners each = many constraints) |
| **Marker size + pixel count** | mm | markers **can be large (8–12 mm)** because they're outside the mouth, unconstrained |
| **Visibility / no occlusion** | mm + degrees | place markers **outside the lips** → the camera sees them fully, not blocked by cheek/tongue |
| **Rigidity** | both | rigid resin, short-thick arm, firmly fixed with no relative motion |
| **Camera calibration** | both | accurate intrinsics (D1 in the data-collection plan) |

## A.2 ⚠️ Key trade-off: the lever arm
Markers outside the mouth are clearly visible **but** sit far from the real teeth/jaw via the arm → **angular error at the marker is amplified into mm at the teeth** (small angle × long arm = large distance). Therefore:
- **the shorter the arm the better** (marker cluster as close to the mouth as the camera can still fully see)
- **maximize angular accuracy** (wide + deep spread) to offset the amplification
- this is why the baseline/depth of the markers matters more than anything else

## A.3 Recommended geometry (per arch, make 2 sets: upper+lower)
1. **In-mouth anchor:** a rigid clip/clutch gripping several molars (dentate case) **or** a denture/baseplate anchor on the ridge (edentulous case — *must consult the professor about the attachment method*)
2. **Short, rigid arm** exiting the corner/center of the mouth (as short as possible)
3. **Out-of-mouth marker cluster:** a small 3D frame (e.g., a pyramid/three-sided bracket) holding **4–5 ArUco on faces tilted across different planes** spread ~30–50 mm wide, ~15–20 mm deep, markers 8–12 mm large, **no 3 in a line**
4. **Upper set tilted up / lower set tilted down** so both stay in the camera frame simultaneously and don't collide during open-protrude-lateral

## A.4 Detection (uses existing code)
- **RGB PnP** from every visible ArUco corner (`carrier_pose.py`) → pose per frame; unique IDs → no ambiguity, tolerant of partial occlusion
- depth (if available) can refine further; 3D-printed domes can supplement at close range, but **ArUco is the primary accuracy driver on the RGB side**

## A.5 Additional criteria/checklist beyond the base
- [ ] markers spread ≥30 mm and ≥15 mm deep, ≥4/frame, not collinear/not coplanar
- [ ] markers 8–12 mm, matte high-contrast, outside the lips
- [ ] shortest possible arm + rigid frame (test it doesn't flex)
- [ ] upper+lower both visible throughout the motion, no collision
- [ ] anchor firmly fixed, re-seats (edentulous case: confirm the attachment method with the professor)
- [ ] measure the real layout → `carrier_markers.json`; acceptance target: low reprojection + (with ground truth) angular/distance error meeting target S7

## A.6 Accuracy simulation (Monte Carlo PnP, 2026-06-26)
Simulated: camera 1920×1440 (fx≈1500), cluster ~250 mm away, pixel noise on the marker points, 500 runs.
| layout | noise | rot (median/95th) | @teeth mm (median/95th, 40mm arm) |
|---|---|---|---|
| **tree** (baseline 36mm, depth 15mm, 5 points) | 0.3px | **0.22° / 0.44°** | **0.35 / 0.89 mm** |
| flat-narrow (coplanar 16mm, 4 points) | 0.3px | 1.63° / 3.55° | 1.22 / 3.28 mm |
| tree | 0.7px | 0.52° / 1.06° | 0.81 / 2.1 mm |
| flat-narrow | 0.7px | 4.17° / **23.5°** | 3.29 / **15.6 mm** (flip!) |

→ **tree meets target S7 (≤0.5 mm median at low noise)**; flat-narrow is badly distorted and hits a planar-flip at the 95th percentile.
Confirms principle A.1 (wide+deep+non-coplanar spread matters most) and A.2 (a short arm reduces error at the teeth).
*Note: these are idealized simulated values (perfect calibration, all markers visible) — reality is worse, use for comparing layouts.*
