# JawTrack — Pattern 1 (marker ติดฟัน): สิ่งที่เหลือ

> อัปเดต 2026-06-26 | Team 4 | CP-2026-A4
> แยก "งานโค้ด (ทำได้เลย)" ออกจาก "ติดข้อมูลคลินิก (เว้นไว้รวบรวมทีเดียวหลังโค้ดทุกรูปแบบเสร็จ)"
> รวมรายการเก็บข้อมูลคลินิกกลางอยู่ท้ายไฟล์ (`docs/clinic_data_collection.md` จะรวบเมื่อครบทุกรูปแบบ)

---

## ✅ เสร็จแล้ว
ตัวแยก marker จากสแกน (M1 สี / M2 relief A0–A2 / B1 render2d / **C1 fusion = default**),
`marker_localizer`, `jaw_tracker` (SVD 6DOF + auto-label by geometry), `scale_verify`,
`registration`, `visualize_jaw` (Open3D + headless), orchestrator `run_pipeline.py`.
รวม **49 unit/synthetic tests ผ่าน**. แคตตาล็อกวิธี: `docs/marker_detection_methods.md`.

---

## 🟢 งานโค้ด — ทำได้เลย (ไม่ต้องรอคลินิก)

- [ ] **#1 Gap 1: video dark-ring detector** — `marker_detector.py` ยังเป็น HSV ฟ้า/เขียว; black ring ไม่มีสี → ย้ายเทคนิคหาวงแหวน 2D (จาก `extract_markers_render2d`) มาทำบน RGB frame + synthetic test. _(จูนจริงรอวิดีโอ — ดูข้อมูลคลินิก C1)_  **[พักไว้ก่อนตามที่ตกลง]**
- [x] **#2 Arch assignment ไม่ใช้สี — ✅ เสร็จ (2026-06-26)** — `jaw_tracker.assign_arches()` แยกบน/ล่างด้วย geometry ล้วน (match constellation แต่ละ arch + rigid-fit RMSE เลือก partition ที่ฟิตสุด) + `relabel_frames_geometric()` สำหรับ id ที่ไม่มี prefix. `run_pipeline.stage_track` เลือกอัตโนมัติ: มี prefix `upper_/lower_` → เดิม, ไม่มี → geometric. +3 synthetic tests (suite 52 ผ่าน). พร้อม plug กับ #1 ทันทีที่ detector ไร้สีพร้อม
- [ ] **#3 รองรับ format จริงของ iPhone** ใน `marker_localizer` — ARKit intrinsics + depth array (อ่าน field/format ที่ capture app ส่งออก) + fallback. _(ยืนยัน field ตอนมี sample — ดูข้อมูลคลินิก C1)_
- [ ] **#4 Smoothing/robustness ของ jaw motion** — กรอง outlier ต่อเฟรม, จัดการ partial-occlusion (เฟรมเห็น marker ไม่ครบ), interpolate.
- [ ] **#5 CI-TRANSFORM exporter (skeleton)** — `jaw_motion.json` → JSON/XML สำหรับ Exocad/Team 1. โครงเขียนได้ แต่ schema สุดท้ายรอ Team 1 _(ดูข้อมูลคลินิก C4)_.

---

## 🔴 ติดข้อมูลคลินิก — เว้นไว้ "รวบรวมทีเดียว" (หลังโค้ดทุกรูปแบบเสร็จ)

> 📋 **วิธีเก็บละเอียดทุกชุด (ทั้ง 3 รูปแบบ) อยู่ที่ `docs/clinic_data_collection.md`** — ไฟล์นี้คือสรุปสำหรับ P1
> รายการเหล่านี้ **อย่าทำทีละอย่าง** — รวบให้คลินิกเก็บรอบเดียวพร้อมข้อมูลของรูปแบบ 2–3

- [ ] **C1 วิดีโอ iPhone TrueDepth จริง** (RGB + depth + intrinsics) ท่า อ้า-หุบ / ยื่นคาง / เยื้องซ้าย-ขวา อย่างละ ~3 รอบ → ปลดล็อก #1, #3, end-to-end
- [ ] **C2 รีสแกนขากรรไกรล่าง ≥3 marker ชัด** (เน้น texture posterior ไม่เสีย) → **บังคับ** เพราะ mandible (ล่าง) = ส่วนที่เคลื่อน, ล่าง <3 จุด track ไม่ได้เลย; สแกนปัจจุบันได้ 2 (อีก 2 texture เสีย)
- [ ] **C3 สแกน bite (ท่าสบฟัน)** → Zero Jaw Position อ้างอิง
- [ ] **C4 API contract / schema จาก Team 1** → สรุป exporter #5
- [ ] **C5 ข้อมูล validation (อาสาสมัคร ≥10)** → วัด RMSE ≤0.5mm, ≥30fps (S7)

### ⚠️ จุดต้องเน้น
**C2 (รีสแกนล่าง) เป็น hard requirement** — การเคลื่อนของขากรรไกร = ล่างขยับเทียบบน ต้องมี ≥3 marker บน **ทั้งสอง** arch ถ้าไม่รีสแกน Pattern 1 รันจริงไม่ได้แม้โค้ดเสร็จ 100%.
