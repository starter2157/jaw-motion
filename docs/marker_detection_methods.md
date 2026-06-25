# Marker Detection Methods — แคตตาล็อกวิธีตรวจจับ Fiducial Marker (Track B)

> อัปเดต 2026-06-26 | Team 4 | CP-2026-A4
> เอกสารนี้เก็บ **ทุกวิธีที่พิจารณา** สำหรับตรวจจับ fiducial marker บนสแกนฟัน
> เพื่อใช้ตัดสินใจงานถัดไปและ **เก็บโค้ดทุกวิธีไว้เปรียบเทียบ** (ไม่ลบของเดิม)

---

## บริบท & สถานะปัจจุบัน

**เป้า:** หาตำแหน่ง 3D ของ marker บน intraoral scan (PLY + texture PNG) เพื่อป้อน `jaw_tracker.py` (ต้องการ ≥3 marker/ขากรรไกร)

**ลักษณะ marker (ข้อมูลจริง 2026-06-10):** วงแหวนสีเข้ม (ดำ) มีรูตรงกลาง บนผิวฟันด้านแก้ม — **กลม สเกล ~3 มม. นูนจากผิวฟันเล็กน้อย**

**Key insight:** ความนูนดิบ (raw height) ไม่ใช่ตัวแยก เพราะฟันโค้งนูนทั้งซี่ (cusp/ครอบฟัน) สิ่งที่ฟัน**ไม่มี**คือ **"แผ่นกลมแบนสเกลเล็ก ที่มีขอบยกเป็นขั้นคม"** → ตัวแยกที่ดีต้องรวม **สเกล + ความกลม + ขอบเป็นขั้น(rim) + ยอดแบน(planar) + สี**

```
หน้าตัด:   ปุ่มฟัน (cusp)        marker (sticker)
            ___                    ___________
           /   \                  |           |   ← ยอดแบน (planar top)
   ______/     \______      _____|           |_____
       โดมเรียบ curvature      ↑ ขอบ = ขั้นสูงคม (step/rim)
       ต่ำสม่ำเสมอ (เปิด)       curvature พุ่งเป็น "วงปิด"
```

---

## สถานะโค้ดที่เขียนแล้ว (เก็บไว้เทียบทั้งหมด)

| วิธี | ไฟล์ | สถานะ | ผลข้อมูลจริง |
|---|---|---|---|
| **M1 — สี (colour ring clustering)** | `JawTrack/extract_dental_markers.py` | ✅ เสร็จ + เทสต์ | Upper **4/4**, Lower **2/4** (texture ล่างเป็น mosaic noise) |
| **M2 — ความนูน (single-scale relief)** | `JawTrack/extract_markers_relief.py` | ✅ เสร็จ + เทสต์ (4 เคส) | **over-trigger**: 23 upper / 28 lower, matched สี = **0** (จับ cusp ฟันแทน) |
| เปรียบเทียบ M1 vs M2 | `compare_methods()` + `run_pipeline.py --extract-method {color,relief,both}` | ✅ | `both` ใช้ผลสี downstream, relief เป็น diagnostic |

> เทสต์รวม **35 ผ่าน** — รัน `cd JawTrack && /opt/miniconda3/envs/dent/bin/python -m pytest tests/ -q`
> **นโยบาย: ไม่ลบวิธีไหนทิ้ง** ทุกวิธีอยู่หลัง flag `--method` / `--extract-method` เพื่อเทียบกันได้เสมอ

---

## แคตตาล็อกวิธี (รวมที่ทำแล้ว + ที่ยังเป็นไอเดีย)

### กลุ่ม A — ปรับ geometry ให้ scale/shape-selective

**A0. Single-scale relief** — ✅ ทำแล้ว (M2). over-trigger บน cusp → เป็น baseline

**A1. Band-pass relief (DoG บนผิว)**
- ไอเดีย: `relief(รัศมีเล็ก) − relief(รัศมีใหญ่)` → ลบความโค้งสเกลฟันทิ้ง เหลือปุ่มสเกล marker
- สัญญาณ: geometry (texture-independent) | แก้ปัญหา over-trigger ตรง ๆ | effort: ต่ำ (ต่อยอด M2)

**A2. Curvature-rim / closed-loop**
- ไอเดีย: หา **วงปิดของ mean/Gaussian curvature สูง** (ขอบ sticker) ล้อมพื้นที่ curvature ต่ำ; cusp เป็นโดมเปิดไม่ใช่วงปิด
- สัญญาณ: geometry | discriminative ดี | effort: กลาง

**A3. Flat-top facet detector**
- ไอเดีย: หา "เกาะแบน" (planar patch เล็ก ~3 มม.) ที่ล้อมด้วย rim; ฟันโค้งทุกที่ แผ่นแบนเล็กจึงผิดปกติ = marker
- สัญญาณ: geometry | effort: กลาง

**A4. RANSAC fit disc/annulus model**
- ไอเดีย: fit รูปทรง marker ที่รู้ (แผ่นกลม r≈1.5 ยกจาก local plane) | ความแม่นสูงสุด ต้องมี init ดี
- สัญญาณ: geometry | effort: กลาง-สูง

### กลุ่ม B — reframe เป็น 2D (ปฏิบัติได้จริงสุด)

**B1. Render-to-2D แล้วตรวจในภาพ**
- ไอเดีย: เรนเดอร์ mesh เป็นภาพ orthographic มุมแก้ม หลาย channel (สี + relief/normal-shading + curvature) → รัน **Hough circle / blob LoG-DoG / template match** ในภาพ 2D สะอาด → back-project กลับ 3D
- ข้อดีใหญ่: **เลี่ยงปัญหา UV atlas แตกไทล์** (เรนเดอร์จาก geometry จริง ไม่ใช่ atlas) ซึ่งเคยทำให้ 2D ring detection พังตั้งแต่แรก; 2D คือที่ที่ "กลม+สเกล" ตรวจง่ายสุด
- สัญญาณ: multimodal | effort: กลาง-สูง | **สะอาดสุดเชิงสถาปัตยกรรม**

### กลุ่ม C — รวมหลายสัญญาณ (robust สุด, reuse ของเดิม)

**C1. Multi-cue fusion**
- ไอเดีย: คะแนน candidate = ความเข้ม(สี) × relief สเกล-marker × ความกลม(circularity) → เก็บเฉพาะ peak; marker จริงต้อง "ดำ+นูนพอดีสเกล+กลม" พร้อมกัน, cusp ได้ relief แต่ตก circularity/สี
- สัญญาณ: multimodal | reuse M1+M2 | effort: ต่ำ-กลาง | **คุ้มสุดระยะสั้น**

**C2. Spatial prior (arch-line)**
- ไอเดีย: fit เส้นโค้ง arch → บังคับ marker อยู่ผิวแก้ม เรียงตามแนวฟัน ความสูงใกล้กัน → ตัด candidate นอกแนว
- สัญญาณ: prior | ใช้เสริมวิธีอื่น | effort: กลาง

### กลุ่ม D — learning-based (ไว้ทีหลัง)

**D1. Few-shot patch classifier** (2D CNN บน render หรือ PointNet เล็ก)
- ติดที่ data: ตอนนี้สแกน label น้อยมาก ยังไม่คุ้ม | effort: สูง

---

## คำถามต้องเคลียร์กับคลินิก/ทีม (กำหนดว่าวิธีไหนจะเวิร์ก)

1. marker ที่ใช้ **หนา/นูนจริงกี่ μm? พิมพ์แบนหรือปั๊มนูน?**
   - ถ้า**แบนจริง** → กลุ่ม A (relief) ช่วยน้อย ต้องพึ่งสี+คอนทราสต์ (B/C)
   - ถ้า**นูนชัด** → กลุ่ม A กลายเป็นพระเอก
2. สแกนรอบหน้าใช้ **marker ปั๊มนูนครึ่งทรงกลม หรือ ArUco/coded marker** ได้ไหม (แผนมี ArUco เป็น fallback แล้ว) — เปลี่ยน marker ให้นูน/มี ID ชัด ทำให้ตรวจง่ายขึ้นมาก
3. รีสแกนขากรรไกรล่างให้ได้ ≥3 marker ชัด (ปมปัจจุบัน Lower = 2)

---

## ลำดับความสำคัญที่แนะนำ (สำหรับ session ถัดไป)

1. **C1 multi-cue fusion** + **A1 band-pass relief** — ต่อยอดโค้ดที่มี ลงแรงน้อย เห็นผลเร็ว เก็บทุกวิธีไว้เทียบ
2. **B1 render-to-2D** — แก้รากปัญหา atlas เปิดทาง Hough/template/blob ทั้งหมด (ลงทุนหน่อยแต่สะอาด)
3. **เชิงฮาร์ดแวร์** — ดัน marker ปั๊มนูน/coded สำหรับสแกนถัดไป
4. A2/A3/A4, C2, D1 — สำรองตามผลข้อ 1–2

> ทุกวิธีที่ลงมือ ให้เพิ่มหลัง flag `--method` ใหม่ (อย่าแทนที่ของเก่า) + unit test สังเคราะห์ เพื่อรักษาหลักการ "เก็บไว้เทียบทั้งหมด"
