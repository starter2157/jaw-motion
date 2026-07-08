# Blender MCP — คู่มือเชื่อม Claude ↔ Blender (สำหรับออกแบบ marker พิมพ์ 3D)

> อัปเดต 2026-06-26 | CP-2026-A4 | ใช้ blender-mcp (ahujasid) ขับ Blender แบบ interactive

เป้าหมาย: ให้ Claude สั่ง Blender สด ๆ เพื่อปั้น/ปรับโมเดล marker โดมตาม `docs/printed_marker_spec.md`
แล้ว export STL ไปพิมพ์ (และตอนมีไฟล์สแกนฟันจริง → boolean ตัด clip ให้พอดีฟัน)

---

## ✅ ทำให้แล้ว (ฝั่ง repo / เครื่อง)
- เพิ่ม MCP server `blender` ลง `.mcp.json` (project scope) — สั่งด้วย `uvx blender-mcp`
- โหลด Blender addon มาเก็บที่ `tools/blender_mcp_addon.py` (blender-mcp v1.6.4)
- verify แพ็กเกจ server ติดตั้ง+import ได้ และ pre-warm uv cache แล้ว
- ตรวจ: เครื่องมี Blender **5.1.1**, uv 0.11.16, claude CLI 2.1.144

## 📋 ที่ต้องทำต่อ (ฝั่ง Blender — ทำใน GUI ครั้งเดียว)

1. **ติดตั้ง addon ใน Blender**
   - เปิด Blender → `Edit > Preferences > Add-ons`
   - กดเมนูมุมขวาบน (▾) → `Install from Disk...`
   - เลือกไฟล์ `tools/blender_mcp_addon.py` ในโปรเจกต์นี้
   - ติ๊กเปิดใช้รายการ **"Interface: Blender MCP"**

2. **เริ่ม socket server ใน Blender**
   - ใน 3D Viewport กด `N` เปิดแถบข้าง → แท็บ **"BlenderMCP"**
   - กด **"Connect to Claude"** (เปิดพอร์ต `localhost:9876`)
   - **เปิด Blender ค้างไว้** ตลอดที่จะให้ Claude ขับ

3. **รีสตาร์ต Claude Code 1 รอบ**
   - tool ของ MCP จะโหลด**ตอนเริ่ม session เท่านั้น** → session ปัจจุบันยังไม่เห็น `mcp__blender__*`
   - ตอนเปิด session ใหม่ในโปรเจกต์นี้ จะมีถามอนุมัติ MCP server `blender` (เพราะเป็น project `.mcp.json`) → **กดอนุมัติ**

4. **ทดสอบการเชื่อม** — บอก Claude ว่า "เช็ก Blender ให้หน่อย" → Claude จะเรียกดู scene info; ถ้าเห็นข้อมูล scene = เชื่อมสำเร็จ

---

## ⚠️ ข้อควรรู้ / จุดเสี่ยง
- **Blender 5.1 ใหม่กว่าที่ addon รองรับ (เขียนไว้สำหรับ 3.0+)** — ถ้า enable แล้ว error หรือ tool ใช้ไม่ได้
  ให้ **ก็อป error มาบอก Claude** → จะแพตช์ `tools/blender_mcp_addon.py` ให้เข้ากับ bpy 5.x แล้วติดตั้งซ้ำ
- addon มีฟีเจอร์เสริม (PolyHaven / Hyper3D-Rodin / Sketchfab) — **ไม่ต้องใช้กับงาน marker** ปล่อยปิดไว้
- ต้อง **เปิด Blender + กด Connect ค้างไว้** ทุกครั้งที่ให้ Claude ขับ (ไม่งั้น tool ฟ้อง connection refused)
- **ความปลอดภัย:** server รัน Python ใน Blender ได้ → อย่าเปิดพอร์ต 9876 ออกเน็ต, ใช้เฉพาะในเครื่อง
- ถ้าจะเอา server ออก: `claude mcp remove blender -s project` (หรือลบบล็อกใน `.mcp.json`)

---

## 🎯 พอเชื่อมได้แล้ว — งานแรกที่จะให้ Claude ทำ
ปั้น marker โดมตาม `docs/printed_marker_spec.md`:
- โดมครึ่งทรงกลม ฐาน Ø ~3 mm, ชุดขนาด/ความสูงเข้ารหัส ID (ตารางในสเปก)
- จัดเป็นชุด 4 จุด/arch, export STL ต่อชิ้น พร้อมพิมพ์
- (ภายหลังมีสแกนฟันจริง) boolean โดม/clip ให้แนบผิวฟัน

> ทางเลือกสำรองถ้า addon บน 5.1 มีปัญหาแก้ไม่จบ: สร้างโดมด้วยสคริปต์ `trimesh` ใน repo
> (revolve เป็น solid กันน้ำ) → STL ได้เลยโดยไม่ต้องพึ่ง Blender — บอก Claude ได้ว่าจะสลับไปทางนี้
