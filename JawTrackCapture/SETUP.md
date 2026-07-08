# JawTrackCapture — แอป iPhone บันทึก RGB + TrueDepth ตรง format ของ pipeline

> อัปเดต 2026-07-02 | CP-2026-A4 | ปิดงานเตรียมแอปก่อนลงคลินิก (ข้อ 1 ของแผนสัปดาห์นี้)
> ตอบโจทย์: *"ก่อนลงคลินิกต้องชัวร์ว่าแอปบันทึก depth+RGB+intrinsics+timestamp พร้อมกันได้จริง"*

## ผลลัพธ์ที่แอปบันทึก (ตรงกับที่โค้ดคาดเป๊ะ)

```
session_YYYYMMDD_HHmmss/
├── rgb/rgb_000000.jpg …      เฟรมสี (4:3, FOV เดียวกับ depth) — marker_detector.iter_frames อ่านได้
├── depth/depth_000000.npy …  float32 หน่วยเมตร, NaN = ไม่มีค่า — ตรง pattern depth_{frame:06d}.npy
├── intrinsics.json           fx fy cx cy width height "ที่ความละเอียด depth" — CameraIntrinsics.from_json
└── session.json              t_ms ต่อเฟรม + ข้อมูลเครื่อง/format
```

การตัดสินใจสำคัญที่ฝังในแอป:
- **RGB เป็น 4:3 เสมอ** (เลือก format 4:3 ใหญ่สุดที่มี depth, ปกติ 1920×1440) — เพราะ `marker_localizer`
  rescale (u,v) แบบสัดส่วนตรง ๆ ถ้าใช้วิดีโอ 16:9 คู่ depth 4:3 แกน v จะเพี้ยนทันที
- **depth ไม่ filter** (`isFilteringEnabled=false`) — รูที่วัดไม่ได้เป็น NaN ตามจริง ไม่ถูกเดาเติม
- **lock focus + exposure อัตโนมัติตอนกดอัด** (ตามโปรโตคอลคลินิก) และปลดตอนหยุด
- เฟรม rgb/depth เขียนเป็น "คู่" ด้วยเลขเดียวกันเสมอ (ถ้าเขียนไม่ทันจะข้ามทั้งคู่ → นับใน skipped)

## วิธีติดตั้ง (ครั้งเดียว ~30 นาที)

1. **ติดตั้ง Xcode** จาก App Store (เครื่องนี้ยังมีแค่ Command Line Tools) แล้วเปิดครั้งแรกให้มันติดตั้ง component จนจบ
2. **สร้างโปรเจกต์**: Xcode → *Create New Project…* → **iOS App** →
   - Product Name: `JawTrackCapture` | Interface: **SwiftUI** | Language: **Swift**
   - บันทึกไว้ที่ไหนก็ได้ (นอก repo ได้ ไฟล์ต้นฉบับอยู่ในโฟลเดอร์นี้แล้ว)
3. **วางไฟล์**: ลบ `ContentView.swift` + `<ชื่อโปรเจกต์>App.swift` ที่ Xcode สร้าง แล้วลากไฟล์จากโฟลเดอร์นี้เข้า project:
   `JawTrackCaptureApp.swift`, `ContentView.swift`, `CaptureController.swift`, `NpyWriter.swift`
   (ติ๊ก "Copy items if needed")
4. **ตั้งค่า target** (คลิกโปรเจกต์ → target → Info):
   - เพิ่ม key `Privacy - Camera Usage Description` = `บันทึกวิดีโอ TrueDepth สำหรับ JawTrack`
   - เพิ่ม key `Application supports iTunes file sharing` (`UIFileSharingEnabled`) = YES
   - เพิ่ม key `Supports opening documents in place` (`LSSupportsOpeningDocumentsInPlace`) = YES
   - General → Minimum Deployments = **iOS 16.0**
5. **Signing**: Signing & Capabilities → Team = Apple ID ส่วนตัว (ฟรี ใช้ได้ 7 วันต่อการ build)
6. **รันลงเครื่องจริง** (iPhone ที่มี Face ID/TrueDepth — **simulator ใช้ไม่ได้** ไม่มีกล้อง):
   เสียบสาย → เลือกเครื่องเป็น destination → ▶︎ Run → บนเครื่องไปที่
   Settings > General > VPN & Device Management → trust นักพัฒนา

## วิธีใช้งาน + ดึงไฟล์

1. เปิดแอป → เห็น preview + สถานะ format (เช่น `RGB 1920x1440, depth 640x480`)
2. กด **REC** → ทำท่าตามโปรโตคอล (นิ่ง 2-3 วิ → อ้า-หุบ / ยื่น / เยื้อง ×3) → **STOP**
3. ดึง session ออก:
   - **Finder** (Mac): เสียบสาย → เลือก iPhone → แท็บ Files → JawTrackCapture → ลาก session ออกมา
   - หรือแอป **Files** บนเครื่อง: On My iPhone → JawTrackCapture → แชร์/AirDrop
4. **ตรวจทันทีว่าใช้ได้** (สำคัญ — ก่อนลงคลินิกให้รันทุกครั้ง):
   ```bash
   cd JawTrack
   /opt/miniconda3/envs/dent/bin/python validate_capture.py /path/to/session_YYYYMMDD_HHmmss
   ```
   ผ่านทุกข้อ = format พร้อมเข้า pipeline (`run_pipeline.py --frames-dir session/rgb --depth-dir session/depth --intrinsics session/intrinsics.json`)

## ✅ สถานะจริง (2026-07-02): โปรเจกต์ Xcode ตั้งแล้ว + build ผ่านแล้ว
- โปรเจกต์อยู่ที่ **`../../JawTrackCapture/`** (นอก repo, ข้าง ๆ CG-Soup) — ไฟล์ Swift ก็อปเข้าแล้วตรงกับต้นฉบับ
- Claude build ตรวจผ่าน CLI แล้ว: **BUILD SUCCEEDED, 0 warning จากโค้ดเรา** (แก้ `import Combine` + explicit self ไป 1 รอบ)
- plist keys ใส่ให้แล้วทั้ง 3 (camera / file sharing / open-in-place) — ยืนยันแล้วว่าเข้า app bundle จริง
  (UIFileSharingEnabled ต้องใช้ไฟล์ `Info.plist` ข้าง .xcodeproj เพราะไม่มี INFOPLIST_KEY mapping)
- **เหลือฝั่งผู้ใช้:** เปิด Xcode → เสียบ iPhone → ▶︎ Run → trust developer บนเครื่อง → ถ่ายคลิปทดสอบ → รัน validator
- ⚠️ Deployment target ตอนนี้ = **iOS 26.5** (ค่า default ของ Xcode 26) — ถ้า iPhone ยังไม่ได้อัปเดตถึง ให้ลดใน
  General → Minimum Deployments (โค้ดใช้ API แค่ iOS 16 ลดได้ปลอดภัย)

## ข้อจำกัด / สิ่งที่รู้ไว้
- อัตราเขียน ~40-50 MB/s (depth npy ไม่บีบอัด ~1.2MB/เฟรม) — คลิป 30 วิ ≈ 1.2-1.5GB เผื่อพื้นที่เครื่องด้วย
- ถ้าเครื่องเขียนไม่ทัน แอปจะ**ข้ามเฟรมทั้งคู่** (ตัวเลข skipped ขึ้น) — timestamp จริงอยู่ใน session.json
- buffer เป็น orientation ดั้งเดิมของเซนเซอร์ (แนวนอน) — RGB กับ depth หันทางเดียวกันเสมอ pipeline ไม่สนใจทิศ
- ยังไม่ได้ทดสอบบนเครื่องจริง (เขียนจากสเปก AVFoundation) — build ครั้งแรกถ้ามี error ให้ก็อปมาบอก Claude
