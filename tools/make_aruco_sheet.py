"""Generate the ArUco sticker sheet for the bench carriers.

Output (output/bench_print/):
  aruco_sheet.svg   AUTHORITATIVE print file - mm-exact (print at 100% scale,
                    matte paper). Includes a 50.00 mm scale bar: verify with a
                    caliper before cutting.
  aruco_sheet.png   preview only (not scale-accurate).

10 markers, DICT_4X4_50, 10.0 mm marker side, cut lines at 12 x 12 mm
(1 mm quiet zone; the pad face provides the rest - print pads in light resin
or paint white). Upper carrier: ids 0-4. Lower carrier: ids 10-14.
Sticker rotation on the pad does not matter (the pipeline uses centres).

Run: /opt/miniconda3/envs/dent/bin/python tools/make_aruco_sheet.py
"""
import os

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output/bench_print")

MARKER_MM = 10.0
CUT_MM = 12.0
CELLS = 6                       # 4x4 dict = 4 data + 2 border cells
CELL = MARKER_MM / CELLS
PITCH = 20.0                    # sticker grid pitch
IDS = {"upper (0-4)": [0, 1, 2, 3, 4], "lower (10-14)": [10, 11, 12, 13, 14]}
NAMES = ["TL", "TR", "C", "BL", "BR"]


def marker_bits(dictionary, marker_id):
    img = cv2.aruco.generateImageMarker(dictionary, marker_id, CELLS)
    return img == 0   # True = black cell


def main():
    os.makedirs(OUT, exist_ok=True)
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)

    rows = []
    x0, y0 = 15.0, 15.0
    svg = []
    for col, (label, ids) in enumerate(IDS.items()):
        cx = x0 + col * 35.0
        svg.append(f'<text x="{cx + CUT_MM / 2}" y="{y0 - 6}" font-size="4" '
                   f'text-anchor="middle" font-family="sans-serif">{label}</text>')
        for row, mid in enumerate(ids):
            ox, oy = cx, y0 + row * PITCH
            svg.append(f'<rect x="{ox}" y="{oy}" width="{CUT_MM}" height="{CUT_MM}" '
                       'fill="white" stroke="black" stroke-width="0.1" '
                       'stroke-dasharray="1,1"/>')
            m0 = ox + (CUT_MM - MARKER_MM) / 2
            n0 = oy + (CUT_MM - MARKER_MM) / 2
            bits = marker_bits(d, mid)
            for i in range(CELLS):
                for j in range(CELLS):
                    if bits[i, j]:
                        svg.append(f'<rect x="{m0 + j * CELL:.4f}" y="{n0 + i * CELL:.4f}" '
                                   f'width="{CELL:.4f}" height="{CELL:.4f}" fill="black"/>')
            svg.append(f'<text x="{ox + CUT_MM + 2}" y="{oy + CUT_MM / 2 + 1.5}" '
                       f'font-size="3.5" font-family="sans-serif">id {mid} '
                       f'({NAMES[row]})</text>')
    # 50 mm scale bar
    by = y0 + 5 * PITCH + 5
    svg.append(f'<rect x="{x0}" y="{by}" width="50" height="2" fill="black"/>')
    svg.append(f'<text x="{x0}" y="{by + 7}" font-size="4" font-family="sans-serif">'
               'scale bar = 50.00 mm (verify with caliper; print at 100%)</text>')

    w, h = 110, by + 12
    doc = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" '
           f'viewBox="0 0 {w} {h}">\n<rect width="100%" height="100%" fill="white"/>\n'
           + "\n".join(svg) + "\n</svg>\n")
    svg_path = os.path.join(OUT, "aruco_sheet.svg")
    with open(svg_path, "w") as fh:
        fh.write(doc)

    # PNG preview (not scale-accurate)
    px = 8
    canvas = np.full((int(h * px), int(w * px)), 255, np.uint8)
    for col, (label, ids) in enumerate(IDS.items()):
        for row, mid in enumerate(ids):
            ox = int((x0 + col * 35.0 + 1) * px)
            oy = int((y0 + row * PITCH + 1) * px)
            img = cv2.aruco.generateImageMarker(d, mid, int(MARKER_MM * px))
            canvas[oy:oy + img.shape[0], ox:ox + img.shape[1]] = img
    cv2.imwrite(os.path.join(OUT, "aruco_sheet.png"), canvas)
    print("wrote", svg_path, "and preview png")
    print("markers:", {k: v for k, v in IDS.items()}, "| cut 12x12 mm, marker 10.0 mm")


if __name__ == "__main__":
    main()
