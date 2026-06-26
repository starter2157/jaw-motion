# JawTrack — Pattern 2 (marker บน carrier ไม่ติดฟัน): สิ่งที่เหลือ

> อัปเดต 2026-06-26 | Team 4 | CP-2026-A4
> ออกแบบจากศูนย์ (ยังไม่มี hardware) — เลือกใช้ **ArUco coded markers** บน carrier (clutch/splint)
> เพราะแก้ปัญหาที่ Pattern 1 เจอครบ: ID ไม่ซ้ำ → ไม่ต้องเดา arch / ไม่มี ambiguity, ตรวจจับ robust
> บนพื้นผิวควบคุมได้ (ไม่ใช่ enamel ที่ texture เสีย)

---

## แนวคิด
carrier 2 ชิ้น (บนยึด maxilla, ล่างยึด mandible) แต่ละชิ้นมี ArUco marker ≥3 ตัว
ตำแหน่ง marker รู้ล่วงหน้า (`carrier_markers.json` — schema เดียวกับ `dental_markers.json`
แต่ key เป็น ArUco id). tracking = SVD 6DOF เดิม; jaw motion = carrier ล่างเทียบบน.

**ใช้ร่วม Pattern 1 ได้เลย:** `marker_localizer`, `jaw_tracker`, `registration`, `visualize_jaw`, orchestrator.

---

## ✅ เสร็จแล้ว (2026-06-26)
- [x] **ArUco detector** — `marker_detector_aruco.py`: `detect_aruco()` (cv2.aruco, sub-pixel) → id + arch + center; `ArucoConfig` (dict + upper/lower ids); ไม่ต้องมี MarkerTracker/relabel เพราะ ID = label ที่เสถียร
- [x] **Carrier geometry schema + ตัวอย่าง** — `carrier_markers.example.json` (key = ArUco id, แยก upper/lower)
- [x] **Wire orchestrator** — `run_pipeline.py --marker-mode aruco`: derive id→arch จาก carrier file, detect→localize→track โดย **ข้าม relabel** (ids เป็น label อยู่แล้ว). `stage_track` เลือกอัตโนมัติ 3 ทาง (ids=labels / prefix / geometry)
- [x] **4 synthetic tests** (สร้าง ArUco จริง + ตรวจจับ + track ผ่าน id) → suite **56 ผ่าน**

---

## 🟢 งานโค้ด — ลำดับความสำคัญ (ล็อกแล้ว 2026-06-26): **P2-1 → P2-2 → P2-3 → P2-4**

- [x] **1️⃣ P2-1 PnP pose จาก RGB — ✅ เสร็จ (2026-06-26)** — `carrier_pose.py`: `solve_pose_pnp` / `solve_arch_pose_pnp` / `track_jaw_pnp` (cv2.solvePnP SQPNP) หา 6DOF pose ของ carrier ต่อเฟรมจาก **RGB + intrinsics ตรง ๆ ไม่ใช้ depth** → jaw motion = ล่างเทียบบน. +4 synthetic tests (project→recover) → suite **60 ผ่าน**. 🔑 **เจอข้อจำกัดสำคัญ:** marker บน carrier **ต้องไม่อยู่ระนาบเดียวกัน (span depth)** ไม่งั้น PnP ambiguous (planar flip) → เป็น constraint ของการออกแบบ carrier (ดู P2-3)
- [x] **2️⃣ P2-2 Carrier→dental registration — ✅ เสร็จ (2026-06-26)** — `carrier_registration.py`: `register_carrier_to_dental`/`register_carriers` (rigid fit จากสแกน carrier-on-teeth, reuse `registration.register_points`) + `jaw_motion_to_dental` (re-express jaw motion เข้ากรอบฟันผ่าน per-arch carrier→dental). ถ้า carrier นิยามในกรอบฟันอยู่แล้ว → identity (no-op). +3 tests (recover transform / passthrough / end-to-end map เข้ากรอบฟัน) → suite **63 ผ่าน**.
- [x] **3️⃣ P2-3 สเปก carrier/board ที่แนะนำ — ✅ เสร็จ (2026-06-26)** — `docs/pattern2_carrier_spec.md`: DICT_4X4_50, ID `upper 0-3`/`lower 10-13`, ขนาด 6–8 mm, **≥4 marker/arch**, **z-spread ≥4 mm (non-coplanar — บังคับจาก P2-1 flip)**, ห้าม collinear, พื้นผิวด้าน, วิธียึด clutch + การส่งค่ากลับเข้า `carrier_markers.json` (mm, จุดศูนย์กลาง) + checklist ผลิต + เกณฑ์ตรวจรับ (median reproj <~1.5px, ไม่ flip). input ตรงให้ฝั่ง hardware.
- [ ] **4️⃣ P2-4 Smoothing/robustness** — กรอง outlier, partial-occlusion, interpolate (ใช้ร่วม P1). ทำท้ายสุด — ได้ผลดีสุดเมื่อมีข้อมูล noisy จริง.

---

## 🔴 ติดข้อมูล/ฮาร์ดแวร์ — เว้นไว้รวบรวมทีเดียว

> 📋 วิธีเก็บละเอียดทุกชุด (ทั้ง 3 รูปแบบ) อยู่ที่ `docs/clinic_data_collection.md` (P2 = D1, D4b, D5, D6)
- [ ] **C-P2a ผลิต carrier + ติด ArUco จริง** (หรือสติกเกอร์ ArUco) → calibrate layout จริง
- [ ] **C-P2b วิดีโอ iPhone TrueDepth จริง** ขณะใส่ carrier (อ้า-หุบ/ยื่น/เยื้อง) + intrinsics + depth
- [ ] **C-P2c สแกน carrier-on-teeth** (สำหรับ registration carrier→dental ถ้าจำเป็น)

> ข้อดี: Pattern 2 **ไม่ติดปัญหา texture/rescan แบบ Pattern 1** — marker อยู่บนพื้นผิวควบคุมได้ และ ID ไม่ซ้ำ
