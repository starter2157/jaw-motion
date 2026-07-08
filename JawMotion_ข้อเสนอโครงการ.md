# ข้อเสนอโครงการวิจัย (Research Project Proposal)

## ระบบติดตามการเคลื่อนไหวขากรรไกร 6DOF ด้วย Fiducial Marker และวิธี Markerless สำหรับงานทันตกรรมดิจิทัล

### Marker-Based and Markerless Jaw Motion Tracking for Digital Dentistry (JawMotion)

**รหัสโครงการ:** CP-2026-A4 | **ทีม:** Team 4 | **ที่ปรึกษา:** รศ.ดร.พิษณุ คนองชัยยศ
**ระยะเวลา:** 14 สัปดาห์ (280 ชั่วโมง) เริ่ม 1 มิถุนายน 2569

---

## บทคัดย่อ (Abstract)

งานทันตกรรมดิจิทัลต้องการข้อมูล**การเคลื่อนไหวของขากรรไกรที่แม่นยำในหน่วยมิลลิเมตรและองศา** เพื่อวิเคราะห์การสบฟัน
และออกแบบชิ้นงาน ระบบดั้งเดิม (เช่น Modjaw/MetiSmile) ใช้กล้องสเตอริโอเฉพาะทางราคาสูง โครงการนี้เสนอระบบที่ให้ผล
ในลักษณะเดียวกันแต่ใช้เพียง **iPhone ที่มีกล้อง TrueDepth** ร่วมกับ **IntraOral scan** ที่คลินิกมีอยู่แล้ว

หลักการ: IntraOral scan ให้ตำแหน่ง 3 มิติของจุดอ้างอิงในกรอบพิกัดฟัน (พร้อม absolute scale ในตัว) ส่วน iPhone TrueDepth
บันทึกการเคลื่อนไหวจากภายนอก ระบบคำนวณ **6DOF ของขากรรไกรล่างเทียบบน** ต่อเฟรม แล้วแสดงผลเป็นภาพเคลื่อนไหว
สามมิติ พัฒนาเป็น **3 รูปแบบเพื่อเปรียบเทียบ**: (1) Fiducial marker ติดบนฟัน → ตรวจจับ + back-project ด้วย depth →
SVD 6DOF; (2) marker บนอุปกรณ์ถอดได้ (carrier) → คำนวณ pose จาก RGB ด้วย PnP; (3) markerless — ใช้รูปทรงฟันเอง
เทียบกับ point cloud จาก TrueDepth ด้วย ICP โดยไม่ต้องมี marker

---

## 1. ความเป็นมาและความสำคัญของปัญหา (Problem Statement)

การวัด 6DOF ของขากรรไกรด้วยความแม่นยำ RMSE ≤ 0.5 มม. ต้องอาศัยจุดอ้างอิงที่ตรวจจับได้ทั้งจาก IntraOral scan และ
กล้องภายนอก ความท้าทายหลัก: (1) ต้องเชื่อมกรอบพิกัดกล้องกับกรอบพิกัดฟันโดยไม่มี **scale ambiguity**;
(2) จุดอ้างอิงต้องตรวจจับได้เสถียรจากทั้งสองแหล่ง; และ (3) จุดอ้างอิงในช่องปากมักถูกริมฝีปาก/แก้มบัง และ depth จาก
TrueDepth มักหลุดเป็นรูในช่องปาก

**วิธีแก้:** ใช้ **absolute scale** ของ IntraOral scanner ขจัด scale ambiguity, และออกแบบให้จุดอ้างอิงอยู่ในตำแหน่งที่
กล้องเห็นได้ชัด — บนฟัน (แบบ 1), บน carrier ที่ยื่นออกนอกปาก (แบบ 2), หรือใช้รูปทรงฟันเองโดยไม่ต้องมี marker (แบบ 3)

---

## 2. วัตถุประสงค์ (Objectives)

1. พัฒนา pipeline **marker-based** ที่ใช้ Fiducial markers บนฟัน ร่วมกับ IntraOral scan และ iPhone TrueDepth เพื่อวัด
   การเคลื่อนไหวขากรรไกร 6DOF ที่มี RMSE ≤ 0.5 มม. และทำงาน ≥ 30 fps
2. พัฒนา **แบบ carrier ถอดได้** (ArUco/โดมพิมพ์ 3D บนอุปกรณ์ที่ยึดฟัน) ที่คำนวณ pose จาก RGB ด้วย PnP — ลดการพึ่ง
   depth และแก้ปัญหาจุดอ้างอิงถูกบังในช่องปาก
3. พัฒนา **แบบ markerless** ด้วย Depth-ICP — ใช้ mesh ของ arch จาก IntraOral scan เป็น template เทียบกับ point cloud
   จาก TrueDepth เพื่อ track โดยไม่ต้องติดอะไรบนฟัน
4. แสดงผลเป็น **การเคลื่อนไหวขากรรไกรสามมิติ** (คล้าย Modjaw) และประเมินความแม่นยำ (RMSE/fps) จากอาสาสมัคร ≥ 10 คน

---

## 3. ขอบเขตงาน (Scope of Work)

**Marker-Based เท่านั้น** สำหรับแบบ 1/2 (ไม่ใช้ FreeMoCap/software landmarks) · IntraOral scan = ground-truth ของ
ตำแหน่ง marker ในกรอบพิกัดฟัน และให้ absolute scale · ขากรรไกรล่าง = ส่วนที่เคลื่อน ต้องมี ≥ 3 marker/arch สำหรับ SVD ·
ผลลัพธ์คือข้อมูล 6DOF + การแสดงผล (ไม่รวมการเชื่อมต่อระบบภายนอกอื่น)

**⚠️ Marker Protocol (แบบ 1):** ติด marker → Intraoral scan ขณะ marker ติดอยู่ → ตรวจว่า marker ครบ → iPhone
TrueDepth → ถอด marker หลังยืนยันสำเร็จเท่านั้น

---

## 4. ข้อกำหนดข้อมูลเข้าและผลลัพธ์ (Input / Output Specifications)

### ข้อมูลเข้า (Input)
- **IntraOral scan** (PLY/OBJ + texture) — แบบ 1 ต้องมี marker ติดอยู่; แบบ 3 ใช้เฉพาะรูปทรง
- **วิดีโอ iPhone TrueDepth** — RGB + depth map (หน่วยเมตร) + camera intrinsics + timestamp ต่อเฟรม
- **(แบบ 2)** เรขาคณิตของ carrier (`carrier_markers.json`) จาก CAD หรือสแกน carrier-on-teeth

### ผลลัพธ์ (Output)
- ข้อมูล 6DOF Jaw Motion — Transformation Matrix (4×4) ต่อเฟรม (`jaw_motion.json`)
- การแสดงผล JawMotion สามมิติ (Open3D — interactive หรือ headless render)
- (ฮาร์ดแวร์) STL ของ marker/carrier พิมพ์ 3D + แอป iOS บันทึกข้อมูล

---

## 5. ระเบียบวิธี (Methodology)

### แกนกลางร่วม (marker-agnostic 3D core)
Detect → localize/pose → 6DOF → registration → visualize; `T_jaw(t) = inv(T_cam←upper) @ T_cam←lower`

### แบบ 1 — Marker ติดฟัน
- **สกัดตำแหน่ง marker จาก scan:** vertex-colour ring clustering + วิธีเชิงเรขาคณิต (relief/band-pass/curvature/
  panorama-2D/fusion/sphere-fit) → `dental_markers.json`
- **ตรวจจับในวิดีโอ** → back-project ด้วย depth + intrinsics → 3D ในกรอบกล้อง
- **Scale verification** ± 0.1 มม. เทียบ scan → **SVD 6DOF** ต่อเฟรม

### แบบ 2 — Carrier ถอดได้
- **ArUco coded markers** บน carrier ที่ยื่นนอกปาก (marker กระจายไม่ระนาบเดียว) → `cv2.solvePnP` หา pose จาก RGB
  โดยไม่ต้องใช้ depth → **carrier → dental registration** ด้วย rigid fit
- ออกแบบ carrier: clip แนบฟันจริง (voxel blockout + offset) + แขนสั้น (ลด lever-arm) + แผ่น marker

### แบบ 3 — Markerless (Depth-ICP)
- Back-project depth map → point cloud (voxel downsample) → **ICP** ลง mesh ของ arch (trimmed point-to-point,
  seed จากเฟรมก่อน) → pose ต่อ arch → 6DOF โดยใช้รูปทรง ไม่พึ่ง texture

---

## 6. แผนการดำเนินงาน (Sprint Plan)

| Sprint | สัปดาห์ | กิจกรรมหลัก | สิ่งที่ต้องส่งมอบ |
|---|---|---|---|
| S0 | W1 | ตั้ง env, ศึกษาแนวทาง, Architecture Report | Architecture doc + env |
| S1–S2 | W2–5 | Marker detection (สี/เรขาคณิต) + auto-extract จาก PLY + pipeline 3 มิติ | สคริปต์ตรวจจับ + auto-extract |
| S3 | W6–7 | 6DOF SVD + registration + JawMotion visualization | Transformation matrix + viz |
| S4 | W8–9 | แบบ 2 (carrier PnP + registration) + ออกแบบ carrier/marker พิมพ์ 3D | โค้ด PnP + STL carrier |
| S5 | W10 | แบบ 3 (Depth-ICP markerless) + แอปเก็บข้อมูล iPhone | markerless pipeline + capture app |
| S6 | W11–12 | เก็บข้อมูลคลินิก + รัน end-to-end กับวิดีโอจริง + smoothing | ผลรันจริง |
| S7 | W13 | ทดสอบอาสาสมัคร ≥ 10 คน: RMSE + fps | รายงานความแม่นยำ |
| S8 | W14 | Performance tuning + รายงาน + demo | ส่งมอบครบ |

---

## 7. ตัวชี้วัดประเมินผลสัมฤทธิ์ (KPIs)

- **ความแม่น:** RMSE ≤ 0.5 มม. เทียบระบบอ้างอิง (หรือเทียบข้ามรูปแบบ marker-based vs markerless บนคนเดียวกัน)
- **ความเร็ว:** ≥ 30 fps
- **Scale:** ระยะห่าง marker ± 0.1 มม. จาก IntraOral scan
- **ความครอบคลุม:** ทำงานได้ทั้ง 3 รูปแบบ พร้อมเปรียบเทียบข้อดี-ข้อจำกัด

---

## 8. เงื่อนไขและข้อกำหนดทางเทคนิค (Constraints)

- **Hardware:** iPhone ที่มี TrueDepth (X ขึ้นไป), IntraOral scanner, Fiducial markers / carrier พิมพ์ 3D, Mac + Xcode
- **Marker Protocol (แบบ 1):** ต้องติด marker ก่อนสแกน IntraOral ทุกครั้ง — ห้ามถอดก่อนยืนยันสแกนสำเร็จ
- **Framework:** AVFoundation/TrueDepth (Swift) สำหรับบันทึก; Python (OpenCV, NumPy, trimesh, Open3D, scikit-image) สำหรับประมวลผล
- **Coordinate System:** 6DOF อ้างอิงกรอบพิกัดฟันจาก IntraOral scan เสมอ
- **PDPA:** เข้ารหัสข้อมูลผู้ป่วย ลบข้อมูลดิบหลังประมวลผล

---

## 9. สิ่งที่ต้องส่งมอบ (Final Deliverables)

- Source code — Git repository (`jaw-motion`) พร้อม pull request ตามกฎ
- Technical report — เปรียบเทียบความแม่นยำ 3 รูปแบบ (marker บนฟัน / carrier / markerless)
- ฮาร์ดแวร์ — STL ของ marker/carrier พิมพ์ 3D + แอป iOS บันทึกข้อมูล
- Validation data — อาสาสมัคร ≥ 10 คน
- คู่มือการใช้งาน + demo video

---

## 10. ความเสี่ยงและแนวทางรับมือ (Risks)

| ความเสี่ยง | แนวทางรับมือ |
|---|---|
| IntraOral scan ไม่มี marker / ล่าง < 3 marker | สแกนใหม่ WITH markers; หรือใช้แบบ 3 (markerless ไม่พึ่ง marker) |
| จุดอ้างอิงในช่องปากถูกบัง / depth หลุดในปาก | ใช้ carrier ที่ marker ยื่นนอกปาก (ยืนยันจาก depth จริงแล้ว) |
| ยังไม่เคยรัน end-to-end กับวิดีโอจริง | bench test ด้วยโมเดลฟันพิมพ์ + carrier ก่อนลงคลินิก |
| ผิวหน้า/มือสั่น, motion blur | โปรโตคอลถ่าย: ระยะ 0.2–0.4 ม., lock exposure/focus, เคลื่อนช้า |
| การเก็บข้อมูลคลินิกล่าช้า = คอขวด | เตรียมทุกอย่างให้พร้อม, ถ่ายรอบเดียวครบ (ดู `docs/clinic_data_collection.md`) |
| PDPA | ออกแบบ encryption + data deletion แต่ต้น |

---

## 11. รายการอ้างอิง (References)

1. Apple Inc. — ARKit, AVFoundation, Vision Framework Documentation.
2. Garrido-Jurado, S. et al. (2014). *Automatic generation and detection of highly reliable fiducial markers under occlusion (ArUco).* Pattern Recognition.
3. Terzopoulos & Besl-McKay (1992). *Iterative Closest Point (ICP)* — rigid registration of 3D shapes.
4. Arun, Huang & Blostein (1987). *Least-squares fitting of two 3-D point sets (SVD rigid body).* IEEE PAMI.
5. Lepetit, Moreno-Noguer & Fua (2009). *EPnP: An accurate O(n) solution to the PnP problem.* IJCV.

> **⚠️ หมายเหตุ:** สำหรับแบบ 1 markers ต้องติดก่อนสแกน IntraOral เสมอ — คือจุดเชื่อมโยงกรอบพิกัดที่สำคัญที่สุด
