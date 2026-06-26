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
| **M2/A0 — ความนูน (single-scale relief)** | `extract_markers_relief.py` `detect_markers_relief` | ✅ เสร็จ + เทสต์ | **over-trigger**: 23 upper / 28 lower, matched สี = **0** (จับ cusp ฟันแทน) |
| **A1 — band-pass relief (DoG)** | `detect_markers_bandpass` (`--geometry-method bandpass`) | ✅ เสร็จ + เทสต์ | 🔴 **รันจริงแล้ว: over-trigger 19/18, matched สี 0** |
| **A2 — curvature-rim** | `detect_markers_curvature` (`--geometry-method curvature`) | ✅ เสร็จ + เทสต์ | 🔴 **รันจริงแล้ว: over-trigger 34/30, matched สี 0** |
| **B1 — render-to-2D panorama** | `extract_markers_render2d.py` `detect_markers_render2d` (+ `run_pipeline --extract-method render2d`) | ✅ **จูนแล้ว (best)** | 🟢 **Upper 4/4 (Δ≤0.62mm), Lower 2/2 (Δ≤0.54mm), FP=0** หลังเพิ่ม merge-arcs + roundness gate 0.40 |
| **C1 — multi-cue fusion (ensemble)** | `extract_markers_fusion.py` `detect_markers_fusion` (+ `run_pipeline --extract-method fusion`, default) | ✅ เสร็จ + เทสต์ | 🟢 **รันจริง: Upper 4/4 conf=1.0 (ทั้ง color+render2d ยืนยัน), Lower 2/2 conf=1.0** |
| **SPH — sphere-fit (โดมพิมพ์ 3D)** | `extract_markers_sphere.py` `detect_markers_sphere` | ✅ เสร็จ + เทสต์ (synthetic) | ⏳ รอ marker โดมจริง — ออกแบบไว้แก้ปม flush: fit ทรงกลม → ID จากรัศมี, ไม่พึ่ง texture (ดู `docs/printed_marker_spec.md`) |
| เปรียบเทียบ M1 vs M2 | `compare_methods()` + `run_pipeline.py --extract-method {color,relief,render2d,fusion,both}` | ✅ | fusion = default downstream; relief เป็น diagnostic เท่านั้น |

> เทสต์รวม **77 ผ่าน** — รัน `cd JawTrack && /opt/miniconda3/envs/dent/bin/python -m pytest tests/ -q`
> เลือก variant ของ method 2 ผ่าน `extract_markers_relief.py --method relief --geometry-method {single,bandpass,curvature}` (dispatcher `detect_markers_geometry`)
> **นโยบาย: ไม่ลบวิธีไหนทิ้ง** ทุกวิธีอยู่หลัง flag `--method` / `--extract-method` เพื่อเทียบกันได้เสมอ

---

## แคตตาล็อกวิธี (รวมที่ทำแล้ว + ที่ยังเป็นไอเดีย)

> 🔴 **บทสรุปจากข้อมูลจริง (2026-06-26): กลุ่ม A ทั้งกลุ่มเป็นทางตันสำหรับสแกนชุดนี้.** A0/A1/A2 รันจริงแล้ว over-trigger (19–34 จุด/arch) และ matched marker สี = **0** ทุกตัว → ยืนยันว่า marker ชุด 2026-06-10 เป็น**วงแหวนพิมพ์แบนเรียบ ไม่มีความนูนที่ใช้ได้** สัญญาณจริงอยู่ที่ **สี/texture**. ดังนั้นข้าม A3/A4 (geometry ล้วน) สำหรับ data ปัจจุบัน → ไปกลุ่ม B (render texture เป็น 2D) เป็นหลัก. กลุ่ม A จะกลับมามีค่าเฉพาะถ้าเปลี่ยนเป็น marker ปั๊มนูนในสแกนรอบหน้า.
> ✅ **อัปเดต: ทีมตัดสินใจทำ marker โดมพิมพ์ 3D รุ่นใหม่ (2026-06-26)** → กลุ่ม A "กลับมามีค่า" ตามที่ทำนาย; เพิ่ม route **SPH (sphere-fit)** ที่ใช้ relief seed + sphere gate เป็นตัวแยก cusp (ดูตารางสถานะ + `docs/printed_marker_spec.md`).

### กลุ่ม A — ปรับ geometry ให้ scale/shape-selective

**A0. Single-scale relief** — ✅ ทำแล้ว (M2). over-trigger บน cusp → เป็น baseline

**A1. Band-pass relief (DoG บนผิว)** — ✅ **ทำแล้ว** (`detect_markers_bandpass`)
- ทำจริง: `band(v) = (smooth_small − smooth_large)(v)·N` (difference-of-smoothings) → ลบความโค้งสเกลฟันทิ้ง เหลือปุ่มสเกล marker
- เทสต์: เจอ disc สเกล-marker, baseline single-scale over-trigger บนโดม | next: รันข้อมูลจริง + tune radii

**A2. Curvature-rim / closed-loop** — ✅ **ทำแล้ว** (`detect_markers_curvature`)
- ทำจริง: normal-projected Laplacian `|(mean(neighbours)−v)·N|` → พุ่งที่ "ขอบยกเป็นขั้น" ของ sticker, ~0 บนผิวเรียบ/โดม cusp; cluster ขอบ → center = จุดกลาง disc
- เทสต์: เจอ disc rim, ปฏิเสธโดม gentle, peak ที่ขอบ > 3× โดม | next: รันข้อมูลจริง; ต่อยอดเป็น closed-loop/annulus จริงได้

**A3. Flat-top facet detector**
- ไอเดีย: หา "เกาะแบน" (planar patch เล็ก ~3 มม.) ที่ล้อมด้วย rim; ฟันโค้งทุกที่ แผ่นแบนเล็กจึงผิดปกติ = marker
- สัญญาณ: geometry | effort: กลาง

**A4. RANSAC fit disc/annulus model**
- ไอเดีย: fit รูปทรง marker ที่รู้ (แผ่นกลม r≈1.5 ยกจาก local plane) | ความแม่นสูงสุด ต้องมี init ดี
- สัญญาณ: geometry | effort: กลาง-สูง

**SPH. Sphere-fit บนโดมพิมพ์ 3D** — ✅ **ทำแล้ว** (`detect_markers_sphere`), synthetic-tested
- ทำจริง: seed ด้วย relief/band-pass (เจอ blob นูน) → **fit ทรงกลม** ต่อ cluster (`fit_sphere`, algebraic LS) → gate ด้วย fit-residual + รัศมีที่คาด → **ID จากรัศมีความโค้ง (size class)**; center = sphere center (จุด 3D แข็ง)
- 🔑 **sphere-fit คือ discriminator ที่ relief เดิมขาด:** cusp ฟัน fit ทรงกลมรัศมีที่คาดไม่ได้/residual สูง → ถูกตัด (กลุ่ม A กลับมาใช้ได้เมื่อ marker เป็น **โดมปั๊มนูนพิมพ์ 3D** ตามที่ทำนายไว้); ขนาดโดม = ID → แยก arch/จุด ไร้สี
- เทสต์ 4 ตัว: fit คืน center/รัศมี/ residual≈0; ระบุโดมตามขนาด (ไม่ใช่ตำแหน่ง); ตัด cusp รัศมีผิด; ผิวเรียบ = 0 marker | next: รัน marker โดมจริง + ตั้ง `expected_radii_mm` จากที่วัด (ดู `docs/printed_marker_spec.md`)

### กลุ่ม B — reframe เป็น 2D (ปฏิบัติได้จริงสุด)

**B1. Render-to-2D แล้วตรวจในภาพ** — ✅ **ทำแล้ว** (`detect_markers_render2d`)
- ทำจริง: ไม่ใช้ GL renderer — **rasterize colored vertices เป็น panorama** ที่ unroll arch (PCA occlusal frame → θ,height; outermost/buccal ชนะ z-buffer) + posmap เก็บ 3D ต่อ pixel → ตรวจวงแหวนดำใน 2D (connected-components + min-enclosing-circle radius + **PCA roundness** กัน arc ขาด/แนวเหงือก + absolute contrast gate กัน uniform region) → back-project center จาก posmap
- ข้อดีใหญ่: **เลี่ยง UV atlas แตกไทล์**; marker เห็นชัดในภาพ 2D (ดู `output/panorama_*.png`); back-projection แม่น **Δ≤0.62mm vs สี**
- 🟢 **ผลจริง: Upper 4/4, Lower 2/2 + candidate ที่ 3 ของล่าง** (อาจแก้ปม Lower<3 ได้) | next: triage extras (FP เหงือก vs marker จริง), tune ต่อ, fit arch curve เฉพาะฟัน (ตัด palate) เพิ่ม recall

### กลุ่ม C — รวมหลายสัญญาณ (robust สุด, reuse ของเดิม)

**C1. Multi-cue fusion** — ✅ **ทำแล้ว** (`detect_markers_fusion`)
- ทำจริง: **ensemble ของ M1(สี-3D) + B1(render2d)** — ไม่เอา relief (noise). รวม proposal 3D ที่อยู่ใกล้กัน (merge 2.5mm) → confidence = n_cues/2 (1.0 = ทั้งคู่ยืนยัน, 0.5 = วิธีเดียว). `--min-cues 2` = เก็บเฉพาะที่ทั้งคู่เห็น (precision), `1` = union (recall)
- 🟢 **ผลจริง: Upper 4/4 conf=1.0, Lower 2/2 conf=1.0** (ทุกตัวยืนยันโดย 2 cue อิสระ, ตรงกัน <1mm) — รายงาน confidence ไม่มโน marker. ไม่กู้ posterior ล่าง (ไม่มีสัญญาณทั้ง 2 cue = ถูกต้อง)

**C2. Spatial prior (arch-line)**
- ไอเดีย: fit เส้นโค้ง arch → บังคับ marker อยู่ผิวแก้ม เรียงตามแนวฟัน ความสูงใกล้กัน → ตัด candidate นอกแนว
- สัญญาณ: prior | ใช้เสริมวิธีอื่น | effort: กลาง

### กลุ่ม D — learning-based (ไว้ทีหลัง)

**D1. Few-shot patch classifier** (2D CNN บน render หรือ PointNet เล็ก)
- ติดที่ data: ตอนนี้สแกน label น้อยมาก ยังไม่คุ้ม | effort: สูง

---

## 🔴 ข้อสรุปเรื่องจำนวน marker ขากรรไกรล่าง (2026-06-26)

ตรวจ raw 3D dark-cluster ทั้ง mesh ล่างแล้ว (bypass panorama): **ล่างมี marker จริงแค่ 2 ตัว** (x≈−3.5, x≈1.2) + **1 ตัวจาง marginal** (x≈7.7, dark verts แค่ ~13, โผล่เฉพาะ percentile 15%). **ไม่มีตัวที่ 4** — ฟันกรามด้านหลัง (x>10) ไม่มี dark ring เลย. B1 (relaxed thresholds) ก็กู้ตัวที่ 3 ไม่ขึ้น (จางเกิน/อยู่โซน coverage ต่ำ). → **นี่คือข้อจำกัดของข้อมูล ไม่ใช่ของอัลกอริทึม**: ต้อง **สแกนล่างใหม่** ให้ได้ ≥3 marker ชัด ก่อนทำ SVD ต่อได้. บน = ครบ 4 (B1 4/4). 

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
