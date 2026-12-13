#!/usr/bin/env python3
"""
Find and identify inventory labels in a photo (the go/no-go proof of concept).

Pipeline
--------
1. ArUco detection (DICT_4X4_100) on the photo upscaled 2x and 3x, merged.
   Markers here are often only 15-25 px wide, below OpenCV's default minimum.
2. Each marker's four corners give a homography from label millimetres to the
   photo. The label is rectified to a canonical image (PPM pixels per mm).
   The marker's orientation makes upside-down or rotated labels work too.
3. Letters: every letter cell is compared, with a small shift search, to
   templates rendered from the label generator itself (same font, same layout).
   This gives a score for every letter at every position.
4. Color: the label background is normalized with the white of the marker
   holder and the black of the marker, then classified against the palette.
   The palette is then recalibrated from the labels in this photo that were
   identified with confidence, and everything is classified again.
5. Decoding: the candidates are the indices < --upto with the detected ArUco
   id. Each is scored by its letters and its color, and the best one wins. A
   free read (best letters under the CVCV/VCVC rule, ignoring the ArUco) is
   also reported as an independent check.
6. Grid: labels are clustered into columns by x and numbered top to bottom.

Usage
-----
    python3 read_labels.py photo.jpg
    python3 read_labels.py photo.jpg --template J8651 --upto 65 --annotate out.jpg
    python3 read_labels.py photo.jpg --label 35.56x16.93 --format csv
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

import inventory_codes as ic
from generate_inventory_label_svg import CAP, CELL, PALETTE, PITCH, STROKE, build_svg, label_geometry

PPM = 6.0            # pixels per mm of the rectified label
SUPERSAMPLE = 4      # templates are rendered this much larger, then reduced
LETTERS = sorted(set(ic.CONSONANTS + ic.VOWELS))


# ---------------------------------------------------------------------------
# Marker detection
# ---------------------------------------------------------------------------

def _aruco_dictionary():
    if hasattr(cv2.aruco, "getPredefinedDictionary"):
        return cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_100)
    return cv2.aruco.Dictionary_get(cv2.aruco.DICT_4X4_100)


def _detect_once(gray: np.ndarray, scale: float):
    d = _aruco_dictionary()
    if hasattr(cv2.aruco, "DetectorParameters_create"):          # OpenCV < 4.7
        p = cv2.aruco.DetectorParameters_create()
    else:
        p = cv2.aruco.DetectorParameters()
    p.minMarkerPerimeterRate = 0.003
    p.adaptiveThreshWinSizeMin = 3
    p.adaptiveThreshWinSizeMax = 53
    p.adaptiveThreshWinSizeStep = 4
    p.perspectiveRemovePixelPerCell = 8
    p.perspectiveRemoveIgnoredMarginPerCell = 0.33
    p.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    g = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale != 1 else gray
    if hasattr(cv2.aruco, "ArucoDetector"):
        corners, ids, _ = cv2.aruco.ArucoDetector(d, p).detectMarkers(g)
    else:
        corners, ids, _ = cv2.aruco.detectMarkers(g, d, parameters=p)
    if ids is None:
        return []
    return [(int(i), c.reshape(4, 2) / scale) for c, i in zip(corners, ids.ravel())]


def detect_markers(image: np.ndarray, scales=(2.0, 3.0)) -> list[tuple[int, np.ndarray]]:
    """[(aruco_id, 4x2 corners in photo pixels)], merged over several scales."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    found: list[tuple[int, np.ndarray]] = []
    for s in scales:
        for mid, c in _detect_once(gray, s):
            side = np.linalg.norm(c[0] - c[1])
            centre = c.mean(0)
            if any(np.linalg.norm(centre - c2.mean(0)) < side * 0.5 for _, c2 in found):
                continue
            found.append((mid, c))
    return found


# ---------------------------------------------------------------------------
# Templates rendered from the generator
# ---------------------------------------------------------------------------

@dataclass
class Layout:
    """Where things are on a rectified label of a given code length (pixels)."""
    width_mm: float
    height_mm: float
    n: int
    marker_mm: np.ndarray                      # 4x2 marker corners, TL TR BR BL
    cells: list[tuple[int, int, int, int]]     # x, y, w, h per letter cell
    holder: tuple[int, int, int, int]
    marker: tuple[int, int, int, int]
    templates: dict[str, list[np.ndarray]] = field(default_factory=dict)  # letter -> per cell

    @property
    def size_px(self) -> tuple[int, int]:
        return int(round(self.width_mm * PPM)), int(round(self.height_mm * PPM))


def _render(svg: str, w_px: int, h_px: int) -> np.ndarray:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "l.svg"
        dst = Path(tmp) / "l.png"
        src.write_text(svg, encoding="utf-8")
        subprocess.run(["rsvg-convert", "-w", str(w_px), "-h", str(h_px), "-b", "white",
                        "-o", str(dst), str(src)], check=True)
        return cv2.imread(str(dst))


def ink_channel(bgr: np.ndarray) -> np.ndarray:
    """Brightness that separates black ink from any palette color: the
    maximum channel (every palette color is bright in at least one)."""
    return bgr.max(axis=2).astype(np.float32)


def build_layout(width_mm: float, height_mm: float, n: int) -> Layout:
    g = label_geometry(width_mm, height_mm, "A" * n)
    s = g.scale
    tx, ty = g.text_origin
    cells = []
    for i in range(n):
        x0 = tx + (i * PITCH) * s
        y0 = ty - (STROKE / 2) * s
        cells.append(tuple(int(round(v * PPM)) for v in (x0, y0, (CELL + STROKE) * s, (CAP + STROKE) * s)))
    m = g.marker_size
    marker_mm = np.array([[g.marker_x, g.marker_y], [g.marker_x + m, g.marker_y],
                          [g.marker_x + m, g.marker_y + m], [g.marker_x, g.marker_y + m]], np.float32)
    holder = tuple(int(round(v * PPM)) for v in (g.holder_x, g.holder_y, g.holder_size, g.holder_size))
    marker = tuple(int(round(v * PPM)) for v in (g.marker_x, g.marker_y, m, m))
    lay = Layout(width_mm, height_mm, n, marker_mm, cells, holder, marker)

    w_px, h_px = lay.size_px
    for letter in LETTERS:
        svg = build_svg(width_mm, height_mm, "yellow", letter * n, 0, corners="square")
        big = _render(svg, w_px * SUPERSAMPLE, h_px * SUPERSAMPLE)
        img = cv2.resize(big, (w_px, h_px), interpolation=cv2.INTER_AREA)
        img = cv2.GaussianBlur(img, (0, 0), 0.8)
        ink = ink_channel(img)
        lay.templates[letter] = [ink[y:y + h, x:x + w].copy() for x, y, w, h in cells]
    return lay


# ---------------------------------------------------------------------------
# Reading one label
# ---------------------------------------------------------------------------

@dataclass
class Reading:
    aruco: int
    corners: np.ndarray                 # marker corners in the photo
    homography: np.ndarray              # label px -> photo px
    rectified: np.ndarray
    n: int
    scores: np.ndarray                  # n x 26 letter scores
    color_obs: np.ndarray               # normalized background RGB
    free_code: str | None = None
    color: str | None = None
    color_dist: dict[str, float] = field(default_factory=dict)
    index: int | None = None
    code: str | None = None
    score: float = 0.0
    margin: float = 0.0
    runner_up: str | None = None
    centre: tuple[float, float] = (0.0, 0.0)
    quad: np.ndarray | None = None
    column: int = 0
    row: int = 0


def marker_affine(corners: np.ndarray, lay: Layout) -> np.ndarray:
    """Label px -> photo px, fitted to the four marker corners."""
    dst = corners.astype(np.float32)
    src = lay.marker_mm * PPM
    # Affine, not perspective: at this size a label is effectively flat-on,
    # and the projective terms fitted to a ~20 px marker are noise that grows
    # badly when extrapolated to letters 25 mm away.
    A = np.linalg.lstsq(np.hstack([src, np.ones((4, 1), np.float32)]), dst, rcond=None)[0].T
    return np.vstack([A, [0, 0, 1]]).astype(np.float64)


def rectify(image: np.ndarray, H: np.ndarray, lay: Layout) -> np.ndarray:
    w, h = lay.size_px
    rect = cv2.warpPerspective(image, H, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                               borderMode=cv2.BORDER_REPLICATE)
    return rect


# Alignment refinement: the marker alone pins the letters only roughly (its
# corners are located to about a pixel on a 20 px marker, and the error is
# multiplied by the distance to the letters). Labels are rescaled around the
# marker centre and the scale that makes the letters fit best is kept.
SCALES_X = np.arange(0.88, 1.121, 0.03)
SCALES_Y = (0.94, 1.0, 1.06)


def refine(image: np.ndarray, corners: np.ndarray, lay: Layout):
    """Best (H, rect, scores) over the scale corrections."""
    H0 = marker_affine(corners, lay)
    mx, my, ms, _ = lay.marker
    cx, cy = mx + ms / 2, my + ms / 2
    slack = max(3, int(round(lay.cells[0][2] * 0.25)))
    best = None
    for sy in SCALES_Y:
        for sx in SCALES_X:
            C = np.array([[sx, 0, cx * (1 - sx)], [0, sy, cy * (1 - sy)], [0, 0, 1]])
            H = H0 @ C
            rect = rectify(image, H, lay)
            scores = letter_scores(rect, lay, slack)
            fit = float(scores.max(axis=1).sum())
            if best is None or fit > best[0]:
                best = (fit, H, rect, scores)
    return best[1:]


def letter_scores(rect: np.ndarray, lay: Layout, slack: int) -> np.ndarray:
    ink = ink_channel(cv2.GaussianBlur(rect, (0, 0), 0.6))
    H_, W_ = ink.shape
    out = np.full((lay.n, len(LETTERS)), -1.0, np.float32)
    for i, (x, y, w, h) in enumerate(lay.cells):
        x0, y0 = max(0, x - slack), max(0, y - slack)
        x1, y1 = min(W_, x + w + slack), min(H_, y + h + slack)
        win = ink[y0:y1, x0:x1]
        for j, letter in enumerate(LETTERS):
            t = lay.templates[letter][i]
            if win.shape[0] < t.shape[0] or win.shape[1] < t.shape[1]:
                continue
            out[i, j] = cv2.matchTemplate(win, t, cv2.TM_CCOEFF_NORMED).max()
    return out


def background_color(rect: np.ndarray, lay: Layout) -> np.ndarray:
    """Background RGB normalized by the holder white and the marker black."""
    h, w = rect.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    inset = int(round(min(lay.width_mm, lay.height_mm) * 0.10 * PPM))
    mask[inset:h - inset, inset:w - inset] = 1
    pad = 2
    for x, y, cw, ch in lay.cells:                     # remove the letters
        mask[max(0, y - pad):y + ch + pad, max(0, x - pad):x + cw + pad] = 0
    hx, hy, hs, _ = lay.holder
    mask[max(0, hy - pad):hy + hs + pad, max(0, hx - pad):hx + hs + pad] = 0
    rgb = rect[..., ::-1].astype(np.float32)
    bg = np.median(rgb[mask > 0], axis=0)

    # White: the ring of the holder outside the marker. Black: the marker's
    # outer border modules.
    mx, my, ms, _ = lay.marker
    ring = np.zeros((h, w), bool)
    ring[hy + 1:hy + hs - 1, hx + 1:hx + hs - 1] = True
    ring[my - 1:my + ms + 1, mx - 1:mx + ms + 1] = False
    white = np.percentile(rgb[ring], 75, axis=0)
    mod = ms / 6.0
    border = np.zeros((h, w), bool)
    b0, b1 = int(round(mod * 0.25)), int(round(mod * 0.75))
    border[my + b0:my + ms - b0, mx + b0:mx + ms - b0] = True
    border[my + b1 + int(mod * 0.5):my + ms - b1 - int(mod * 0.5),
           mx + b1 + int(mod * 0.5):mx + ms - b1 - int(mod * 0.5)] = False
    black = np.percentile(rgb[border], 25, axis=0) if border.any() else np.zeros(3)
    return np.clip((bg - black) / np.maximum(white - black, 1.0), 0, 1.5)


def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def palette_reference() -> dict[str, np.ndarray]:
    """Palette colors as the camera would roughly see them after the
    white/black normalization (gamma-encoded RGB in 0..1)."""
    out = {}
    for name, hexcol in PALETTE.items():
        out[name] = np.array([int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)
    return out


def _chroma(v: np.ndarray) -> np.ndarray:
    """Color direction with brightness removed (flash falloff changes it)."""
    v = np.maximum(v, 1e-3)
    return v / np.linalg.norm(v)


def classify_color(obs: np.ndarray, ref: dict[str, np.ndarray]) -> dict[str, float]:
    c = _chroma(obs)
    return {name: float(np.linalg.norm(c - _chroma(r))) for name, r in ref.items()}


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------

LETTER_INDEX = {l: j for j, l in enumerate(LETTERS)}
COLOR_WEIGHT = 4.0        # score per unit of chroma distance difference


def free_read(scores: np.ndarray) -> str:
    """Best letters under the CVCV.../VCVC... rule."""
    best, best_s = "", -1e9
    for first in (ic.CONSONANTS, ic.VOWELS):
        sets = [first if i % 2 == 0 else (ic.VOWELS if first == ic.CONSONANTS else ic.CONSONANTS)
                for i in range(scores.shape[0])]
        code, total = "", 0.0
        for i, allowed in enumerate(sets):
            l = max(allowed, key=lambda ch: scores[i, LETTER_INDEX[ch]])
            code += l
            total += scores[i, LETTER_INDEX[l]]
        if total > best_s:
            best, best_s = code, total
    return best


def code_score(code: str, scores: np.ndarray) -> float:
    return float(sum(scores[i, LETTER_INDEX[ch]] for i, ch in enumerate(code)))


def decode(r: Reading, upto: int) -> None:
    cands = []
    for color in ic.COLOR_ORDER:
        for idx in ic.bucket_indices(color, r.aruco, upto):
            code = ic.index_to_code(idx)
            if len(code) != r.n:
                continue
            s = code_score(code, r.scores) - COLOR_WEIGHT * r.color_dist.get(color, 0.0)
            cands.append((s, idx, code))
    if not cands:
        return
    cands.sort(reverse=True)
    r.score, r.index, r.code = cands[0]
    if len(cands) > 1:
        r.margin = cands[0][0] - cands[1][0]
        r.runner_up = cands[1][2]
    else:
        r.margin = float("inf")


def read_photo(image: np.ndarray, width_mm: float, height_mm: float, upto: int) -> list[Reading]:
    lengths = [n for n in ic.LENGTHS if ic.TIER_START[n] < upto]
    layouts = {n: build_layout(width_mm, height_mm, n) for n in lengths}
    ref = palette_reference()

    readings: list[Reading] = []
    for aruco, corners in detect_markers(image):
        best = None
        for n, lay in layouts.items():
            H, rect, scores = refine(image, corners, lay)
            r = Reading(aruco, corners, H, rect, n, scores, background_color(rect, lay))
            r.free_code = free_read(scores)
            if best is None or code_score(r.free_code, scores) / n > code_score(best.free_code, best.scores) / best.n:
                best = r
        lay = layouts[best.n]
        w, h = lay.size_px
        quad = cv2.perspectiveTransform(np.array([[[0, 0], [w, 0], [w, h], [0, h]]], np.float32), best.homography)[0]
        best.quad = quad
        best.centre = tuple(quad.mean(0))
        readings.append(best)

    # Color: classify against the nominal palette, decode, then recalibrate the
    # palette from the confidently decoded labels and decode again.
    for _ in range(3):
        for r in readings:
            r.color_dist = classify_color(r.color_obs, ref)
            r.color = min(r.color_dist, key=r.color_dist.get)
            decode(r, upto)
        confident = [r for r in readings if r.index is not None and r.margin > 0.5]
        new_ref = dict(ref)
        for name in ic.COLOR_ORDER:
            obs = [r.color_obs for r in confident if ic.index_to_color(r.index) == name]
            if obs:
                new_ref[name] = np.median(np.array(obs), axis=0)
        ref = new_ref
    return readings


# ---------------------------------------------------------------------------
# Grid
# ---------------------------------------------------------------------------

def assign_grid(readings: list[Reading], label_w_px: float) -> None:
    """Columns: gaps in x larger than half a label width. Rows: top to bottom."""
    if not readings:
        return
    order = sorted(readings, key=lambda r: r.centre[0])
    col, prev_x = 1, order[0].centre[0]
    for r in order:
        if r.centre[0] - prev_x > label_w_px * 0.5:
            col += 1
        r.column = col
        prev_x = r.centre[0]
    for c in {r.column for r in readings}:
        for row, r in enumerate(sorted((r for r in readings if r.column == c), key=lambda r: r.centre[1]), 1):
            r.row = row


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def status(r: Reading) -> str:
    if r.index is None:
        return "NO CANDIDATE"
    notes = []
    if r.free_code != r.code:
        notes.append(f"free read {r.free_code}")
    if r.color != ic.index_to_color(r.index):
        notes.append(f"color looks {r.color}")
    if r.margin < 0.5:
        notes.append(f"weak, next {r.runner_up}")
    return "ok" if not notes else "; ".join(notes)


def annotate(image: np.ndarray, readings: list[Reading], path: Path) -> None:
    out = image.copy()
    for r in readings:
        ok = status(r) == "ok"
        colour = (0, 200, 0) if ok else (0, 0, 255)
        cv2.polylines(out, [r.quad.astype(np.int32)], True, colour, 3)
        cv2.polylines(out, [r.corners.astype(np.int32)], True, (255, 0, 255), 1)
        text = f"{r.code or '?'} #{r.index} C{r.column}R{r.row}"
        org = (int(r.quad[:, 0].min()), int(r.quad[:, 1].min()) - 6)
        cv2.putText(out, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 5, cv2.LINE_AA)
        cv2.putText(out, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.imwrite(str(path), out)


def print_grid(readings: list[Reading]) -> None:
    cols = sorted({r.column for r in readings})
    rows = max((r.row for r in readings), default=0)
    print()
    print("   " + "".join(f"  column {c:<6}" for c in cols))
    for row in range(1, rows + 1):
        line = f"{row:>2} "
        for c in cols:
            r = next((r for r in readings if r.column == c and r.row == row), None)
            line += f"  {(r.code or '?') if r else '':<6}{('#' + str(r.index)) if r and r.index is not None else '':<8}"
        print(line.rstrip())


def parse_label_size(text: str) -> tuple[float, float]:
    try:
        w, h = (float(v) for v in text.lower().split("x"))
        return w, h
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected WIDTHxHEIGHT in mm, got {text!r}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("photo", type=Path)
    size = ap.add_mutually_exclusive_group()
    size.add_argument("--template", default="J8651",
                      help="sticker sheet the labels were printed on, for the label size (default J8651)")
    size.add_argument("--label", type=parse_label_size, metavar="WxH",
                      help="label size in mm instead of --template, e.g. 38.1x21.17")
    ap.add_argument("--upto", type=int, default=ic.TIER_START[5],
                    help="labels printed so far: candidates are indices below this "
                         f"(default {ic.TIER_START[5]}, all 4-letter codes)")
    ap.add_argument("--format", choices=("text", "csv", "json"), default="text")
    ap.add_argument("--annotate", type=Path, metavar="IMAGE",
                    help="write a copy of the photo with the labels outlined and named")
    args = ap.parse_args()

    image = cv2.imread(str(args.photo))
    if image is None:
        sys.exit(f"cannot read image {args.photo}")
    if args.label:
        width_mm, height_mm = args.label
    else:
        from print_labels import find_template
        t = find_template(args.template)
        width_mm, height_mm = t.label

    readings = read_photo(image, width_mm, height_mm, args.upto)
    if readings:
        label_w_px = np.median([np.linalg.norm(r.quad[0] - r.quad[1]) for r in readings])
        assign_grid(readings, label_w_px)
    readings.sort(key=lambda r: (r.column, r.row))

    if args.annotate:
        annotate(image, readings, args.annotate)

    rows = [{
        "column": r.column, "row": r.row, "index": r.index, "code": r.code,
        "color": ic.index_to_color(r.index) if r.index is not None else None,
        "aruco": r.aruco, "seen_color": r.color, "free_read": r.free_code,
        "letter_score": round(code_score(r.code, r.scores) / r.n, 3) if r.code else None,
        "margin": round(r.margin, 2) if np.isfinite(r.margin) else None, "x": round(r.centre[0]), "y": round(r.centre[1]),
        "status": status(r),
    } for r in readings]

    if args.format == "json":
        print(json.dumps(rows, indent=2))
        return
    if args.format == "csv":
        import csv
        w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]) if rows else ["column"])
        w.writeheader()
        w.writerows(rows)
        return

    print(f"{len(readings)} labels found in {args.photo} (label {width_mm:g}x{height_mm:g} mm, "
          f"candidates: indices < {args.upto})\n")
    print(f"{'col':>3} {'row':>3}  {'index':>6}  {'code':<6} {'color':<7} {'ArUco':>5}  {'letters':>7} {'margin':>6}  status")
    for d in rows:
        print(f"{d['column']:>3} {d['row']:>3}  {d['index'] if d['index'] is not None else '?':>6}  "
              f"{d['code'] or '?':<6} {d['color'] or '?':<7} {d['aruco']:>5}  "
              f"{d['letter_score'] if d['letter_score'] is not None else '':>7} {d['margin'] if d['margin'] is not None else '-':>6}  {d['status']}")
    print_grid(readings)
    ok = sum(1 for d in rows if d["status"] == "ok")
    print(f"\n{ok}/{len(rows)} labels agree on ArUco, letters (free read) and color.")


if __name__ == "__main__":
    main()
