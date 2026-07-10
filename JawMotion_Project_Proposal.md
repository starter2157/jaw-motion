# Research Project Proposal

## A 6DOF Jaw Motion Tracking System using Fiducial Markers and a Markerless Method for Digital Dentistry

### Marker-Based and Markerless Jaw Motion Tracking for Digital Dentistry (JawMotion)

**Project code:** CP-2026-A4 | **Team:** Team 4 | **Advisor:** Assoc. Prof. Dr. Pizzanu Kanongchaiyos
**Duration:** 14 weeks (280 hours), starting 1 June 2026

---

## Abstract

Digital dentistry needs **jaw motion data accurate to millimeters and degrees** to analyze occlusion
and design restorations. Traditional systems (e.g. Modjaw/MetiSmile) use expensive specialized stereo cameras. This project proposes a system that delivers
a similar result using only an **iPhone with a TrueDepth camera** together with an **IntraOral scan** the clinic already has.

Principle: the IntraOral scan provides the 3D positions of the reference points in the dental coordinate frame (with built-in absolute scale), while the iPhone TrueDepth
records the motion from outside. The system computes the **6DOF of the lower jaw relative to the upper** per frame, then renders it as a 3D
animation. Developed as **3 approaches for comparison**: (1) fiducial markers on the teeth → detect + back-project with depth →
SVD 6DOF; (2) markers on a removable device (carrier) → compute pose from RGB with PnP; (3) markerless — use the tooth shape itself,
matched against a TrueDepth point cloud with ICP, requiring no markers.

---

## 1. Problem Statement

Measuring 6DOF jaw motion with an accuracy of RMSE ≤ 0.5 mm requires reference points detectable both from the IntraOral scan and
an external camera. The main challenges: (1) linking the camera coordinate frame to the dental coordinate frame without **scale ambiguity**;
(2) reference points must be detected stably from both sources; and (3) intraoral reference points are often occluded by the lips/cheeks, and the depth from
TrueDepth often drops into holes inside the mouth.

**The solution:** use the IntraOral scanner's **absolute scale** to eliminate scale ambiguity, and place the reference points where
the camera can clearly see them — on the teeth (approach 1), on a carrier that extends out of the mouth (approach 2), or use the tooth shape itself with no marker (approach 3).

---

## 2. Objectives

1. Develop a **marker-based** pipeline using fiducial markers on the teeth, together with the IntraOral scan and iPhone TrueDepth, to measure
   6DOF jaw motion with RMSE ≤ 0.5 mm and running ≥ 30 fps
2. Develop a **removable carrier variant** (ArUco / 3D-printed domes on a tooth-anchored device) that computes pose from RGB with PnP — reducing dependence
   on depth and solving the occlusion of intraoral reference points
3. Develop a **markerless variant** with Depth-ICP — using the arch mesh from the IntraOral scan as a template matched against the TrueDepth point cloud
   to track without attaching anything to the teeth
4. Render the result as a **3D jaw-motion animation** (similar to Modjaw) and evaluate accuracy (RMSE/fps) from ≥ 10 volunteers

---

## 3. Scope of Work

**Marker-Based only** for approaches 1/2 (no FreeMoCap/software landmarks) · IntraOral scan = ground-truth of
marker positions in the dental frame, and provides absolute scale · the lower jaw = the moving part, needs ≥ 3 markers/arch for SVD ·
the deliverable is 6DOF data + a visualization (external system integration is out of scope).

**⚠️ Marker Protocol (approach 1):** attach markers → IntraOral scan while markers are attached → verify all markers present → iPhone
TrueDepth → remove markers only after successful confirmation.

---

## 4. Input / Output Specifications

### Input
- **IntraOral scan** (PLY/OBJ + texture) — approach 1 requires markers attached; approach 3 uses geometry only
- **iPhone TrueDepth video** — RGB + depth map (in meters) + camera intrinsics + timestamp per frame
- **(Approach 2)** carrier geometry (`carrier_markers.json`) from CAD or a carrier-on-teeth scan

### Output
- 6DOF Jaw Motion data — a Transformation Matrix (4×4) per frame (`jaw_motion.json`)
- 3D JawMotion visualization (Open3D — interactive or headless render)
- (Hardware) STL of the 3D-printed marker/carrier + an iOS data-capture app

---

## 5. Methodology

### Shared core (marker-agnostic 3D core)
Detect → localize/pose → 6DOF → registration → visualize; `T_jaw(t) = inv(T_cam←upper) @ T_cam←lower`

### Approach 1 — Marker on the teeth
- **Extract marker positions from the scan:** vertex-colour ring clustering + geometric methods (relief/band-pass/curvature/
  panorama-2D/fusion/sphere-fit) → `dental_markers.json`
- **Detect in the video** → back-project with depth + intrinsics → 3D in the camera frame
- **Scale verification** ± 0.1 mm against the scan → **SVD 6DOF** per frame

### Approach 2 — Removable carrier
- **ArUco coded markers** on a carrier extending out of the mouth (markers spread non-coplanar) → `cv2.solvePnP` to get pose from RGB
  without depth → **carrier → dental registration** via rigid fit
- Carrier design: a real tooth-conforming clip (voxel blockout + offset) + a short arm (reduces the lever-arm) + a marker plate

### Approach 3 — Markerless (Depth-ICP)
- Back-project the depth map → point cloud (voxel downsample) → **ICP** onto the arch mesh (trimmed point-to-point,
  seeded from the previous frame) → pose per arch → 6DOF using geometry, no texture dependence

---

## 6. Sprint Plan

| Sprint | Weeks | Main activities | Deliverables |
|---|---|---|---|
| S0 | W1 | Set up env, study approaches, Architecture Report | Architecture doc + env |
| S1–S2 | W2–5 | Marker detection (colour/geometry) + auto-extract from PLY + 3D pipeline | detection scripts + auto-extract |
| S3 | W6–7 | 6DOF SVD + registration + JawMotion visualization | transformation matrix + viz |
| S4 | W8–9 | Approach 2 (carrier PnP + registration) + design 3D-printed carrier/marker | PnP code + carrier STL |
| S5 | W10 | Approach 3 (Depth-ICP markerless) + iPhone capture app | markerless pipeline + capture app |
| S6 | W11–12 | Clinic data collection + run end-to-end with real video + smoothing | real-run results |
| S7 | W13 | Volunteer test ≥ 10 people: RMSE + fps | accuracy report |
| S8 | W14 | Performance tuning + report + demo | full delivery |

---

## 7. KPIs

- **Accuracy:** RMSE ≤ 0.5 mm against a reference system (or cross-approach, marker-based vs markerless on the same person)
- **Speed:** ≥ 30 fps
- **Scale:** inter-marker distance ± 0.1 mm from the IntraOral scan
- **Coverage:** all 3 approaches working, with a comparison of pros and cons

---

## 8. Constraints

- **Hardware:** an iPhone with TrueDepth (X or newer), an IntraOral scanner, fiducial markers / 3D-printed carrier, Mac + Xcode
- **Marker Protocol (approach 1):** markers must be attached before every IntraOral scan — do not remove before confirming a successful scan
- **Framework:** AVFoundation/TrueDepth (Swift) for capture; Python (OpenCV, NumPy, trimesh, Open3D, scikit-image) for processing
- **Coordinate System:** 6DOF is always referenced to the dental coordinate frame from the IntraOral scan
- **PDPA:** encrypt patient data, delete raw data after processing

---

## 9. Final Deliverables

- Source code — Git repository (`jaw-motion`) with pull requests per the rules
- Technical report — accuracy comparison of the 3 approaches (marker on teeth / carrier / markerless)
- Hardware — STL of the 3D-printed marker/carrier + an iOS data-capture app
- Validation data — ≥ 10 volunteers
- User guide + demo video

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| IntraOral scan has no markers / lower < 3 markers | rescan WITH markers; or use approach 3 (markerless, no marker dependence) |
| Intraoral reference points occluded / depth drops out in the mouth | use a carrier with markers extending out of the mouth (confirmed from real depth) |
| Never run end-to-end with a real video | bench test with a printed tooth model + carrier before the clinic |
| Face/hand shake, motion blur | shooting protocol: 0.2–0.4 m distance, lock exposure/focus, move slowly |
| Delayed clinic data collection = bottleneck | prepare everything, capture all in one round (see `docs/clinic_data_collection.md`) |
| PDPA | design encryption + data deletion from the start |

---

## 11. References

1. Apple Inc. — ARKit, AVFoundation, Vision Framework Documentation.
2. Garrido-Jurado, S. et al. (2014). *Automatic generation and detection of highly reliable fiducial markers under occlusion (ArUco).* Pattern Recognition.
3. Terzopoulos & Besl-McKay (1992). *Iterative Closest Point (ICP)* — rigid registration of 3D shapes.
4. Arun, Huang & Blostein (1987). *Least-squares fitting of two 3-D point sets (SVD rigid body).* IEEE PAMI.
5. Lepetit, Moreno-Noguer & Fua (2009). *EPnP: An accurate O(n) solution to the PnP problem.* IJCV.

> **⚠️ Note:** for approach 1, markers must always be attached before the IntraOral scan — this is the most important coordinate-frame link.
