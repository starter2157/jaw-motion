# Plan — JawMotion (Marker & Markerless Jaw Motion Tracking)

> อัปเดต 2026-07-06 | **Team 4** | รหัสโครงการ CP-2026-A4
> repo `jaw-motion` — โฟกัสเดียว: **ติดตามการเคลื่อนไหวขากรรไกร** (ส่วน CG-Soup/ใบหน้า ถูกแยกออกไปแล้ว)
> block diagram เต็ม: `docs/ARCHITECTURE.md`

---

## ขอบเขต

สร้างข้อมูล **การเคลื่อนไหวขากรรไกร 6DOF** (ล่างเทียบบน) จาก **IntraOral scan + iPhone TrueDepth**
→ **การแสดงผล JawMotion** (คล้าย MetiSmile/Modjaw) โดยทำงานอัตโนมัติทั้งหมด (drop ไฟล์ → คำสั่งเดียว → ผล)

**หลักการ:** Marker-Based (แบบ 1/2) ไม่ใช้ FreeMoCap/landmarks · IntraOral scan = ground-truth + absolute scale ·
ขากรรไกรล่าง = ส่วนที่เคลื่อน ต้องมี ≥3 marker/arch สำหรับ SVD

## ⚠️ Marker Protocol (แบบ 1 — บังคับทุก session)
1. ติด Fiducial markers บนฟันบน+ล่าง
2. Intraoral Scan **ขณะ marker ติดอยู่** → ได้ตำแหน่ง 3D ในกรอบฟัน
3. ตรวจว่า marker ครบใน scan → ขาดต้องสแกนใหม่
4. iPhone TrueDepth บันทึกการเคลื่อนไหว
5. ถอด marker ได้หลังยืนยันข้อ 2–4 เท่านั้น

---

## 3 รูปแบบ + สถานะโค้ด (ปัจจุบัน)

| # | รูปแบบ | สถานะ |
|---|---|---|
| **1** | Marker **ติดฟัน** | 🟢 detector ครบ 6 route (สี M1 / relief A0-A2 / panorama B1 / fusion C1 / sphere-fit SPH). ข้อมูลจริง: บน **4/4**, ล่าง **2/2** (texture ล่างเสีย → รอรีสแกน). ดู `docs/pattern1_remaining.md`, `docs/marker_detection_methods.md` |
| **2** | Marker **ไม่ติดฟัน** (carrier) | 🟢 ArUco detector + **RGB-only PnP** (`carrier_pose.py`) + **carrier→dental** (`carrier_registration.py`) + สเปก carrier. ดู `docs/pattern2_remaining.md`, `docs/pattern2_carrier_spec.md` |
| **3** | **Markerless** | 🟢 **Depth-ICP** ครบเส้น (`markerless_icp.py` + `depth_cloud.py` + wire `--track-mode markerless`). ใช้รูปทรงฟัน ไม่พึ่ง texture → เลี่ยงปม lower scan. ดู `docs/pattern3_remaining.md` |

**เทสต์รวม 80 ผ่าน** (`cd JawTrack && python -m pytest tests/ -q`) — synthetic ground-truth ทั้ง 3 รูปแบบ

### ข้อมูลจริงชุดแรก (`data/IntraOral_JawTrack/`, 2026-06-10)
`2026-06-10_100_591-{Upper,Lower}Jaw.ply` + `.ply.png` — หน่วย **mm**, สีอยู่ใน **texture PNG**,
marker = **วงแหวนสีเข้ม** (ไม่ใช่จุดสีอิ่ม). 🔴 ฟันล่าง posterior texture เสีย → เจอ 2 marker → **ต้องรีสแกน**สำหรับแบบ 1

---

## งานออกแบบ marker/carrier พิมพ์ 3D (คู่ขนาน)

- **โดมพิมพ์ 3D + route SPH** — id จากขนาด, detected ด้วย sphere-fit; STL 4 ขนาดใน `output/markers/` (`docs/printed_marker_spec.md`)
- **Carrier ถอดได้ (extraoral marker frame)** — non-coplanar เพื่อ RGB PnP ไม่ ambiguous; ผลจำลอง **0.22°/0.35mm ที่ฟัน** เข้าเป้า (`docs/pattern2_carrier_spec.md` §A)
- **Clip แนบฟันจริง** — `tools/make_conforming_clip.py` (voxel blockout+offset+shell) → `output/markers/clip_front_conforming.stl`
- **Lower carrier ชิ้นเดียว** — `tools/make_lower_carrier.py` รวม clip+arm+marker plate (manifold union) → พร้อมพิมพ์
- **แอปเก็บข้อมูล iPhone** — `JawTrackCapture/` (build + ถ่ายจริง + validator ผ่าน)

---

## 🔴 กำแพงข้อมูลจริง (สิ่งที่ค้างทุกแบบบรรจบกัน)

โค้ดทั้ง 3 รูปแบบ**เดินถึงกำแพงเดียวกัน** — ต้องการ **วิดีโอ iPhone TrueDepth จริง** (+ รีสแกนล่างสำหรับแบบ 1)
รายละเอียดชุดข้อมูล D1–D8 + วิธีเก็บ: **`docs/clinic_data_collection.md`**

| บล็อก | จำเป็นต่อ | สถานะ |
|---|---|---|
| รีสแกนล่าง ≥3 marker | แบบ 1 (SVD ล่าง) | 🔴 ต้องนัด |
| วิดีโอ TrueDepth จริงขณะขยับขากรรไกร | ทุกแบบ end-to-end + smoothing | 🟡 แอปพร้อม, คลิปทดสอบผ่าน, รอคลิปคลินิก |
| พิมพ์ carrier/โดม + ArUco | แบบ 2 ฮาร์ดแวร์ | ⬜ STL พร้อม ยังไม่พิมพ์ |

---

## แผนสัปดาห์นี้ (ยังเข้าคลินิกไม่ได้ → ทำให้วันคลินิกพลาดไม่ได้)

1. ✅ **แอปเก็บข้อมูล iPhone** — เขียน+build+ถ่ายจริง+validator ผ่าน (`JawTrackCapture/`, `JawTrack/validate_capture.py`)
2. ⬜ **Bench test end-to-end** — พิมพ์โมเดลฟัน+carrier → ถ่ายด้วยแอป → รัน pipeline เต็มเส้น (ปลดความเสี่ยง "ไม่เคยรันจริง")
3. ✅ **สคริปต์ conforming-clip** (`tools/make_conforming_clip.py`) + **lower carrier ชิ้นเดียว** (`tools/make_lower_carrier.py`)
4. ⬜ **ขาตัวบน** (คาดหัว/พิงดั้ง แบบ Modjaw) + เช็กบน-ล่างไม่ชนตอนอ้า
5. ⬜ **ส่งสคริปต์นำเสนออาจารย์** (`docs/track_b_progress_script_th.md`) — ถามวัสดุ/วิธียึด/ความหนา clip ที่ปลอดภัย

---

## ที่ยังเหลือ (หลังได้ข้อมูลจริง)

- รัน end-to-end กับวิดีโอจริง → วัดความแม่นเทียบเป้า **RMSE ≤ 0.5 mm, ≥30 fps**
- งาน **smoothing/robustness** (P2-4/P3-4) — ได้ผลดีสุดบน depth จริง noisy
- Ring detector ฝั่งวิดีโอ (แบบ 1, marker ไร้สี) — รอวิดีโอ
- ทดสอบอาสาสมัคร ≥10 คน

---

## ความเสี่ยง

| ความเสี่ยง | รับมือ |
|---|---|
| **ยังไม่เคยรัน end-to-end กับวิดีโอจริง** (ตัวเลขความแม่นมาจาก simulation) | bench test ด้วยของพิมพ์ + คลิปแรกให้เร็ว |
| ฟันล่าง marker <3 (แบบ 1) | รีสแกน หรือใช้แบบ 3 (markerless ไม่พึ่ง marker) |
| iPhone จับ marker ในปากไม่ได้ (depth หลุดในช่องปาก) | marker อยู่**นอกปาก** (carrier) — ยืนยันจาก depth จริงแล้ว |
| clip ฟันหน้าจุดเดียวไม่หนึบ | เผื่อ undercut/กาว; หรือกลับไป bilateral (เก็บดีไซน์ไว้) |
| การเก็บข้อมูลคลินิกล่าช้า = คอขวด | เตรียมทุกอย่างให้พร้อมก่อน, ถ่ายรอบเดียวครบ D1–D8 |
| PDPA | เข้ารหัส + ลบข้อมูลดิบหลังประมวลผล |
