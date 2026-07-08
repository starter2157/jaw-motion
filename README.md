# JawMotion — Marker & Markerless Jaw Motion Tracking (CP-2026-A4)

**Team 4** | intern project | repo: `jaw-motion`

ระบบ**ติดตามการเคลื่อนไหวขากรรไกร 6DOF** สำหรับงานทันตกรรมดิจิทัล จาก **IntraOral scan + วิดีโอ iPhone TrueDepth**
→ output = **การแสดงผล JawMotion** (คล้าย MetiSmile / Modjaw) ด้วยอุปกรณ์ที่หาง่ายกว่ามาก

---

## เป้าหมาย

Input = ไฟล์สแกน IntraOral (`.ply` + `.png` texture) + วิดีโอ TrueDepth → Output = ภาพเคลื่อนไหวขากรรไกร 3 มิติ
โดยทำงาน**อัตโนมัติทั้งหมด** (drop ไฟล์ → คำสั่งเดียว → ผลลัพธ์) พัฒนาเป็น **3 รูปแบบ** เพื่อเปรียบเทียบ:

| # | รูปแบบ | หลักการ | สถานะโค้ด |
|---|---|---|---|
| **1** | Marker **ติดฟัน** | จุด fiducial บนฟัน → ตรวจจับ → back-project → SVD 6DOF | 🟢 detector ครบ (สี/relief/panorama/fusion) |
| **2** | Marker **ไม่ติดฟัน** (carrier) | ArUco/โดม บน carrier ถอดได้ → RGB PnP pose → carrier→dental | 🟢 pose+registration+สเปกครบ |
| **3** | **Markerless** | ใช้รูปทรงฟันเอง → ICP กับ TrueDepth cloud ต่อเฟรม | 🟢 core+depth→cloud+wire ครบ |

**โค้ดทั้ง 3 รูปแบบเดินถึง "กำแพงข้อมูลจริง" พร้อมกัน** — สิ่งที่ค้างทุกแบบบรรจบที่ **วิดีโอ TrueDepth จริง** (+ รีสแกนล่างสำหรับแบบ 1)

---

## โครงสร้าง repo

```
.
├── JawTrack/                       Python pipeline (marker-agnostic 3D core)
│   ├── extract_dental_markers.py   สกัด marker 3D จาก textured PLY (สี)
│   ├── extract_markers_relief/     วิธีเชิงเรขาคณิต (relief/band-pass/curvature)
│   │   render2d/fusion/sphere.py   panorama 2D / ensemble / sphere-fit (โดมพิมพ์ 3D)
│   ├── marker_detector[_aruco].py  ตรวจจับ marker ในเฟรม RGB (HSV / ArUco)
│   ├── marker_localizer.py         back-project 2D → 3D ด้วย TrueDepth
│   ├── scale_verify.py             ตรวจระยะระหว่าง marker ±0.1 mm
│   ├── jaw_tracker.py              SVD 6DOF ต่อเฟรม + auto-label
│   ├── registration.py             align เข้ากรอบพิกัดฟัน
│   ├── carrier_pose.py             [P2] RGB-only PnP pose ของ carrier
│   ├── carrier_registration.py     [P2] carrier → dental
│   ├── markerless_icp.py           [P3] Depth-ICP jaw tracking
│   ├── depth_cloud.py              [P3] depth map → point cloud + voxel
│   ├── visualize_jaw.py            Open3D JawMotion player + headless render
│   ├── run_pipeline.py             orchestrator คำสั่งเดียว (marker / markerless)
│   ├── validate_capture.py         ตรวจ session จากแอป iPhone ก่อนเข้า pipeline
│   └── tests/test_track_b.py       80 synthetic-data tests
├── JawTrackCapture/                แอป iOS บันทึก RGB+TrueDepth ตรง format (Swift)
├── tools/                          make_conforming_clip.py, make_lower_carrier.py,
│                                   Blender MCP addon + setup
├── data/IntraOral_JawTrack/        สแกนจริง (PLY+PNG) + session วิดีโอ
├── output/markers/                 STL: โดม, clip แนบฟัน, lower carrier
├── docs/                           สเปก + แผน + วิธีเก็บข้อมูลคลินิก
└── plan.md                         แผนงาน + สถานะ
```

---

## การติดตั้ง

```bash
# conda env "dent" (py3.11): opencv, open3d, trimesh, scipy, scikit-image, matplotlib, manifold3d
pip install -r requirements.txt
```

## รัน pipeline (คำสั่งเดียว)

```bash
# marker-based (แบบ 1/2): scan + วิดีโอ → JawMotion  (stage ที่ยังไม่มี input จะถูกข้ามพร้อมแจ้ง)
python JawTrack/run_pipeline.py \
    --upper-ply data/IntraOral_JawTrack/2026-06-10_100_591-UpperJaw.ply \
    --lower-ply data/IntraOral_JawTrack/2026-06-10_100_591-LowerJaw.ply \
    --video jaw_motion.mp4 --depth-dir data/session01/depth \
    --intrinsics intrinsics.json --out-dir output/run01

# markerless (แบบ 3): ใช้ mesh เป็น template, ICP เข้า depth cloud
python JawTrack/run_pipeline.py --track-mode markerless \
    --upper-ply ...UpperJaw.ply --lower-ply ...LowerJaw.ply \
    --depth-dir data/session01/depth --intrinsics intrinsics.json --out-dir output/run01
```

## เก็บข้อมูลด้วย iPhone → ตรวจ format

```bash
# แอป JawTrackCapture (ดู JawTrackCapture/SETUP.md) เขียน session ตรง format ของ pipeline
python JawTrack/validate_capture.py data/session_YYYYMMDD_HHmmss   # PASS = พร้อมเข้า pipeline
```

## รันเทสต์ (ไม่ต้องใช้ข้อมูลคลินิก)

```bash
cd JawTrack && python -m pytest tests/ -q   # 80 tests: synthetic ground-truth ทั้ง 3 รูปแบบ
```

---

## สถานะปัจจุบัน (สรุป)

- ✅ **Pipeline 3 มิติ marker-agnostic** (localizer → scale_verify → jaw_tracker → registration) + viz + orchestrator
- ✅ **แบบ 1** detector หลายวิธี (colour / relief / panorama B1 / fusion C1 / sphere-fit) — ข้อมูลจริง: บน 4/4, ล่าง 2/2 (texture ล่างเสีย → รอรีสแกน)
- ✅ **แบบ 2** ArUco detector + RGB-only PnP + carrier→dental registration + สเปก carrier
- ✅ **แบบ 3** Depth-ICP (core + depth→cloud + wire) ยืนยัน template บน mesh จริง
- ✅ **แอปเก็บข้อมูล iPhone** (`JawTrackCapture/`) — build + ถ่ายจริง + validator ผ่าน
- ✅ **ออกแบบ marker/carrier พิมพ์ 3D** — โดม (sphere-fit id), clip แนบฟันจริง (`tools/make_conforming_clip.py`), lower carrier ชิ้นเดียว (`tools/make_lower_carrier.py`)
- 🔴 **รอวิดีโอ TrueDepth จริง** เพื่อรัน end-to-end + งาน smoothing (ดู `docs/clinic_data_collection.md`)

รายละเอียด: [plan.md](plan.md) · [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) ·
[docs/pattern1_remaining.md](docs/pattern1_remaining.md) / [2](docs/pattern2_remaining.md) / [3](docs/pattern3_remaining.md) ·
[docs/clinic_data_collection.md](docs/clinic_data_collection.md)

---

## หลักการสำคัญ

- **Marker-Based เท่านั้น** (แบบ 1/2) — ไม่ใช้ FreeMoCap / software landmarks
- **IntraOral Scan = Ground-Truth** ของตำแหน่ง marker ในกรอบพิกัดฟัน + ให้ **absolute scale** (ไม่มี scale ambiguity)
- ขากรรไกร**ล่าง**คือส่วนที่เคลื่อน → ต้องมี ≥3 marker/arch สำหรับ SVD

## อ้างอิง

- Apple ARKit / AVFoundation TrueDepth documentation
- OpenCV ArUco · Open3D · trimesh
