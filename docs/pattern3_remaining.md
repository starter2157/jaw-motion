# JawTrack — Pattern 3 (markerless): สิ่งที่เหลือ

> อัปเดต 2026-06-26 | Team 4 | CP-2026-A4
> ออกแบบจากศูนย์ — แนวทางที่ล็อกแล้ว = **Depth-ICP mesh tracking** (markerless ล้วน)
> ไม่มี marker / ไม่มี ArUco / ไม่ติดอะไรบนฟัน — track จาก *เรขาคณิตของฟันเอง*

---

## แนวคิด
IntraOral scan ให้ mesh ของ **arch บนและล่างแยกชิ้น** (รู้รูปทรงจริงในกรอบฟัน mm).
ใช้แต่ละ arch เป็น **rigid template** แล้ว register เข้ากับ point cloud ที่ได้จาก
TrueDepth ของแต่ละเฟรมด้วย **ICP** → ได้ pose ของ arch ต่อกล้องต่อเฟรม → jaw motion
= ล่างเทียบบน เหมือน Pattern 1/2 ทุกประการ:

```
ต่อเฟรม:
  pcd      = backproject(depth, K)            # camera-frame point cloud
  T_up(t)  = icp(upper_template, pcd, seed=T_up(t-1))
  T_lo(t)  = icp(lower_template, pcd, seed=T_lo(t-1))
  T_jaw(t) = inv(T_up(t)) @ T_lo(t)
```

**ทำไมเลือกตัวนี้:** (1) markerless จริง — ไม่ต้องผลิต/ติดอะไร, (2) ใช้สินทรัพย์เดิมซ้ำได้
หมด (`rigid_transform_svd`, `FramePose`/`JawFrame`, `jaw_tracker.save_motion`, `visualize_jaw`,
orchestrator), (3) core ICP ทดสอบด้วย synthetic ได้ทันที — ไม่บล็อกที่ข้อมูลจริง.

**ความท้าทายหลัก (ต่างจาก 1/2):** ฟันถูกบังด้วยริมฝีปาก/แก้ม เห็นบางส่วน → overlap ต่ำ
→ ICP ต้องเป็นแบบ **partial/robust** (trim correspondence ที่ไกล, seed จากเฟรมก่อน,
gate ด้วย RMSE) ไม่งั้น lock ผิดฟัน/ลื่นไป arch อื่น.

**ใช้ร่วม Pattern 1/2 ได้:** `jaw_tracker` (types + SVD + save), `marker_localizer`
(backproject depth→3D), `visualize_jaw`, `run_pipeline` (เพิ่ม mode ใหม่).

---

## 🟢 งานโค้ด — ลำดับความสำคัญ (ล็อก 2026-06-26): **P3-1 → P3-2 → P3-3 → P3-4**

- [x] **1️⃣ P3-1 Core ICP (point-to-point, robust/partial) — ✅ เสร็จ (2026-06-26)** — `markerless_icp.py`: `ICPConfig`/`ICPResult`, `icp_register(source, target, init_T, cfg)` (cKDTree NN → `rigid_transform_svd` → วน; trim correspondence เกิน `max_corr_dist_mm` + `trim_ratio` quantile; หยุดเมื่อ centroid-move < `tol_mm` หรือ inlier < `min_inliers`) + `track_jaw_icp(upper_pts, lower_pts, frames, cfg, rmse_gate_mm)` (warm-start seed ต่อเฟรมจากเฟรมก่อน หรือ `seed_upper`/`seed_lower` ใน frame; gate RMSE; ข้ามเฟรม fit แย่). +4 synthetic tests (recover transform จาก identity seed / partial-overlap ตัด distractor 300 vs 120 / recover jaw motion 2 arch / skip เฟรม overlap ไม่พอ) → suite **67 ผ่าน**.
- [x] **2️⃣ P3-2 Backproject depth→point cloud + sampling — ✅ เสร็จ (2026-06-26)** — `depth_cloud.py`: `depth_to_cloud(depth_m, K, z_range_mm, stride)` (vectorise สูตร pinhole เดิมจาก `marker_localizer.back_project` ทั้งภาพ; mask NaN/≤0 + ตัดนอก z-range; stride pre-downsample) + `voxel_downsample(points, voxel_mm)` (เฉลี่ยต่อ voxel, pure NumPy ไม่พึ่ง open3d) + `clouds_from_depth_dir(dir, pattern, K, ...)` (enumerate depth .npy ในโฟลเดอร์ → cloud ต่อเฟรม เรียงตามเลขเฟรมในชื่อ; markerless ไม่ต้องมี detections). +4 tests (backproject plane / mask invalid+range / voxel ลดจำนวนอยู่ในขอบ / end-to-end depth→cloud→ICP กู้ pose). format depth จริง (.npy เมตร) = ติดข้อมูล แต่ math ทดสอบครบแล้ว.
- [x] **3️⃣ P3-3 Wire orchestrator — ✅ เสร็จ (2026-06-26)** — `run_pipeline.py --track-mode markerless`: input = upper/lower mesh + `--depth-dir` + `--intrinsics` → `stage_track_markerless` (voxel-thin mesh เป็น template → `clouds_from_depth_dir` → `track_jaw_icp` → `save_motion` → visualize). ข้าม stage marker/detect/localize ทั้งหมด. args ใหม่: `--template-voxel-mm/--cloud-voxel-mm/--z-range/--icp-max-corr-mm/--icp-rmse-gate-mm`. +2 tests (loader เรียงเฟรม / loaded clouds → tracker กู้ jaw motion). ✅ ทดสอบ template path บน mesh จริง: Lower 130k→8.4k(0.8mm)/2.6k(1.5mm), Upper 168k→10.4k/3.2k — **ใช้รูปทรงล้วน ไม่แตะ texture** → ปม lower texture ไม่กระทบ. รันจริง end-to-end ติดแค่ depth video.
- [ ] **4️⃣ P3-4 Robustness — 🔴 ติดข้อมูล (พักตามนโยบาย)** — multi-start/seed recovery เมื่อ ICP หลุด, normal-space rejection, temporal smoothing (ใช้ร่วม P2-4 ที่พักไว้). ได้ผลดีสุด/ตรวจค่าได้จริงเมื่อมี depth จริง noisy → รวมเก็บกับ C-P3a.

---

## 🔴 ติดข้อมูล/ฮาร์ดแวร์ — เว้นไว้รวบทีเดียว (ตามนโยบายผู้ใช้)

> 📋 วิธีเก็บละเอียดทุกชุด (ทั้ง 3 รูปแบบ) อยู่ที่ `docs/clinic_data_collection.md` (P3 = D4a + D1; mesh มีแล้ว)
- [ ] **C-P3a วิดีโอ iPhone TrueDepth จริง** (depth + RGB + intrinsics) ขณะอ้า-หุบ/ยื่น/เยื้อง — ตัวเดียวกับที่ Pattern 1/2 รอ
- [ ] **C-P3b IntraOral mesh บน+ล่าง** ที่สะอาด (มีอยู่แล้ว `data/IntraOral_JawTrack/` แต่ล่าง texture เสีย — *รูปทรง* mesh ยังใช้ ICP ได้ เพราะ markerless ไม่พึ่ง texture 🟢)
- [ ] **C-P3c ตรวจรับความแม่น** เทียบ marker-based (Pattern 1/2) บนคนเดียวกัน → วัดว่า markerless คลาดแค่ไหน

> ข้อดี markerless: **ไม่ต้องสแกนล่างใหม่เพื่อ marker** — ปม Pattern 1 (texture เสีย/marker หาย)
> ไม่กระทบ เพราะ ICP ใช้รูปทรงฟัน ไม่ใช่สี/วงแหวน. แต่แลกด้วยความแม่นที่อาจต่ำกว่า marker-based
> เมื่อ overlap น้อย → ต้องวัดจริง (C-P3c).
