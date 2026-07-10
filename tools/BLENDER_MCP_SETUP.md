# Blender MCP — guide to connecting Claude ↔ Blender (for designing 3D-printed markers)

> Updated 2026-06-26 | CP-2026-A4 | uses blender-mcp (ahujasid) to drive Blender interactively

Goal: let Claude drive Blender live to model/adjust the dome markers per `docs/printed_marker_spec.md`
then export STL for printing (and once real tooth-scan files exist → boolean-cut a clip to fit the teeth)

---

## ✅ Already done (repo / machine side)
- added the MCP server `blender` to `.mcp.json` (project scope) — launched via `uvx blender-mcp`
- downloaded the Blender addon to `tools/blender_mcp_addon.py` (blender-mcp v1.6.4)
- verified the server package installs + imports, and pre-warmed the uv cache
- checked: the machine has Blender **5.1.1**, uv 0.11.16, claude CLI 2.1.144

## 📋 What remains (Blender side — do once in the GUI)

1. **Install the addon in Blender**
   - open Blender → `Edit > Preferences > Add-ons`
   - click the top-right menu (▾) → `Install from Disk...`
   - choose the file `tools/blender_mcp_addon.py` in this project
   - tick to enable the item **"Interface: Blender MCP"**

2. **Start the socket server in Blender**
   - in the 3D Viewport press `N` to open the side panel → tab **"BlenderMCP"**
   - click **"Connect to Claude"** (opens port `localhost:9876`)
   - **keep Blender open** the whole time you want Claude to drive it

3. **Restart Claude Code once**
   - MCP tools load **only at session start** → the current session doesn't see `mcp__blender__*` yet
   - when you open a new session in this project, it will ask to approve the MCP server `blender` (because it's a project `.mcp.json`) → **approve it**

4. **Test the connection** — tell Claude "check Blender for me" → Claude will fetch scene info; if it sees scene data = connected successfully

---

## ⚠️ Things to know / risks
- **Blender 5.1 is newer than the addon supports (written for 3.0+)** — if enabling it errors or the tools don't work,
  **copy the error to Claude** → it will patch `tools/blender_mcp_addon.py` for bpy 5.x and reinstall
- the addon has extra features (PolyHaven / Hyper3D-Rodin / Sketchfab) — **not needed for the marker work**, leave them off
- you must **keep Blender open + Connect pressed** every time you let Claude drive (otherwise the tool reports connection refused)
- **security:** the server can run Python inside Blender → don't expose port 9876 to the internet, use it locally only
- to remove the server: `claude mcp remove blender -s project` (or delete the block in `.mcp.json`)

---

## 🎯 Once connected — the first task for Claude
Model the dome markers per `docs/printed_marker_spec.md`:
- hemispherical domes, base Ø ~3 mm, a size/height set encoding the ID (table in the spec)
- arrange as a set of 4 points/arch, export STL per piece, print-ready
- (later, with real tooth scans) boolean the dome/clip to conform to the tooth surface

> Fallback if the addon on 5.1 has unfixable problems: build the domes with a `trimesh` script in the repo
> (revolve into a watertight solid) → get STL directly without Blender — tell Claude you want to switch to this route
