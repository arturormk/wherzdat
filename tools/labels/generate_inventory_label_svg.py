#!/usr/bin/env python3
"""
Generate an SVG inventory label with:
- rounded colored background
- 3 to 6 uppercase letters in a license-plate-like monoline style
- a real ArUco marker (OpenCV DICT_4X4_100)

Example:
  python generate_inventory_label_svg.py \
      --width 35.6 \
      --height 16.9 \
      --index 1235

  (or --letter-code MUJI instead of --index 0: the label is the same)

Notes:
- A label is fully determined by its index: the letter code, the background
  color and the ArUco id all follow from it (see inventory_codes.py), and the
  index follows back from the letter code.
- The colors are the six in PALETTE (see palette_design.py for how they were
  chosen and how robust they are in photographs).
- Layout: the letters come first, the marker right after them, and the
  letters + marker group is centered on the label.
- The letters come from a small built-in stroke font (see FONTS): every
  glyph is a centerline path drawn with a uniform stroke, round caps and
  round joins, which gives the rounded "license plate" look of the
  typographic specimen without depending on any installed font.
- --font mono (default) puts every letter in a fixed-width cell, so the
  letter positions follow from the marker and the code length alone (see
  ocr_font_benchmark.py). --font proportional keeps the natural letter widths.
- Letter size: in mono, the letters are sized so that a 4-letter code (the
  common case) fits the label; 3-letter codes get the same size, 5- and
  6-letter codes get smaller letters so they still fit.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import cv2
import inventory_codes
import numpy as np

# The six label colors, chosen with palette_design.py: light enough for black
# letters (contrast >= 7:1), printable in CMYK, distinguishable from each other
# in photos with uncontrolled light (using each label's white holder and black
# marker as references) and for people with red-green color blindness.
PALETTE: dict[str, str] = {
    "orange": "#F0960F",
    "yellow": "#EBE600",
    "green": "#5AC378",
    "cyan": "#4BD2D2",
    "blue": "#78A5F0",
    "pink": "#FF5AA5",
}
assert set(PALETTE) == set(inventory_codes.COLOR_ORDER)


# ---------------------------------------------------------------------------
# Built-in stroke font
# ---------------------------------------------------------------------------
# Glyph coordinates are centerlines in "font units", y pointing down:
# the top of the cap stroke centerline is y=0, the baseline centerline is
# y=CAP. The visible ink extends STROKE/2 beyond the centerline on all sides.

STROKE = 1.75          # stroke width
CAP = 8.25             # centerline cap height (ink cap height = CAP + STROKE)
TRACKING = 1.0         # gap between the ink of adjacent letters
R = 2.0                # corner radius of rounded bowls

_M = CAP / 2           # vertical middle


def _rrect_open(w: float, r: float = R) -> str:
    """C-shaped rounded rectangle, open on the right (used by C and G)."""
    return (
        f"M{w},{r} A{r} {r} 0 0 0 {w - r},0 H{r} A{r} {r} 0 0 0 0,{r} "
        f"V{CAP - r} A{r} {r} 0 0 0 {r},{CAP} H{w - r} A{r} {r} 0 0 0 {w},{CAP - r}"
    )


def _rrect(w: float, r: float = R) -> str:
    return (
        f"M{r},0 H{w - r} A{r} {r} 0 0 1 {w},{r} V{CAP - r} "
        f"A{r} {r} 0 0 1 {w - r},{CAP} H{r} A{r} {r} 0 0 1 0,{CAP - r} "
        f"V{r} A{r} {r} 0 0 1 {r},0 Z"
    )


def _bowl(top: float, bottom: float, w: float) -> str:
    """Right-hand bowl attached to a stem at x=0 (B, P, R)."""
    r = min(R, (bottom - top) / 2)
    return (
        f"M0,{top} H{w - r} A{r} {r} 0 0 1 {w},{top + r} V{bottom - r} "
        f"A{r} {r} 0 0 1 {w - r},{bottom} H0"
    )


# Each glyph: (centerline width, svg path data, extra right overhang, extra bottom overhang)
Glyph = tuple[float, str, float, float]

# Proportional font: each letter has its natural width.
PROP_GLYPHS: dict[str, Glyph] = {
    "A": (5.0, f"M0,{CAP} L2.0,0 H3.0 L5.0,{CAP} M0.66,5.5 H4.34", 0, 0),
    "B": (4.5, f"M0,0 V{CAP} " + _bowl(0, 3.95, 4.1) + " " + _bowl(3.95, CAP, 4.5), 0, 0),
    "C": (4.5, _rrect_open(4.5), 0, 0),
    "D": (4.6, f"M0,0 H2.2 A2.4 2.4 0 0 1 4.6,2.4 V{CAP - 2.4} A2.4 2.4 0 0 1 2.2,{CAP} H0 Z", 0, 0),
    "E": (4.0, f"M4.0,0 H0 V{CAP} H4.1 M0,{_M} H3.4", 0, 0),
    "F": (4.0, f"M4.0,0 H0 V{CAP} M0,{_M} H3.4", 0, 0),
    "G": (4.6, _rrect_open(4.6) + f" V{_M + 0.2} H2.7", 0, 0),
    "H": (4.5, f"M0,0 V{CAP} M4.5,0 V{CAP} M0,{_M} H4.5", 0, 0),
    "I": (0.0, f"M0,0 V{CAP}", 0, 0),
    "J": (4.0, f"M4.0,0 V{CAP - 2} A2 2 0 0 1 2.0,{CAP} A2 2 0 0 1 0,{CAP - 2} V{CAP - 2.6}", 0, 0),
    "K": (4.5, f"M0,0 V{CAP} M4.4,0 L0,5.0 M1.76,3.0 L4.6,{CAP}", 0.1, 0),
    "L": (4.0, f"M0,0 V{CAP} H4.0", 0, 0),
    "M": (5.6, f"M0,{CAP} V0 L2.8,5.4 L5.6,0 V{CAP}", 0, 0),
    "N": (4.6, f"M0,{CAP} V0 L4.6,{CAP} V0", 0, 0),
    "O": (4.7, _rrect(4.7, 2.2), 0, 0),
    "P": (4.4, f"M0,{CAP} V0 " + _bowl(0, 4.6, 4.4), 0, 0),
    "Q": (4.7, _rrect(4.7, 2.2) + f" M2.7,5.6 L5.3,{CAP + 0.7}", 0.6, 0.7),
    "R": (4.5, f"M0,{CAP} V0 " + _bowl(0, 4.6, 4.4) + f" M2.2,4.6 L4.5,{CAP}", 0, 0),
    "S": (4.5, (
        "M4.3,1.5 C4.0,0.45 3.2,0 2.25,0 C0.95,0 0,0.75 0,2.0 "
        "C0,3.3 1.0,3.7 2.25,4.0 C3.5,4.3 4.5,4.8 4.5,6.15 "
        f"C4.5,7.45 3.5,{CAP} 2.25,{CAP} C1.15,{CAP} 0.35,7.75 0,6.7"
    ), 0, 0),
    "T": (4.8, f"M0,0 H4.8 M2.4,0 V{CAP}", 0, 0),
    "U": (4.5, f"M0,0 V{CAP - R} A{R} {R} 0 0 0 {R},{CAP} H{4.5 - R} A{R} {R} 0 0 0 4.5,{CAP - R} V0", 0, 0),
    "V": (5.0, f"M0,0 L2.0,{CAP} H3.0 L5.0,0", 0, 0),
    "W": (6.4, f"M0,0 L1.5,{CAP} L3.2,1.2 L4.9,{CAP} L6.4,0", 0, 0),
    "X": (4.8, f"M0,0 L4.8,{CAP} M4.8,0 L0,{CAP}", 0, 0),
    "Y": (5.0, f"M0,0 L2.5,4.4 L5.0,0 M2.5,4.4 V{CAP}", 0, 0),
    "Z": (4.5, f"M0,0 H4.5 L0,{CAP} H4.6", 0.1, 0),
}

# Monospaced font: every letter lives in a cell CELL units wide (centerline),
# narrower letters are centered in it, and nothing reaches into the next cell.
# This lets a reader locate every letter from the ArUco marker's homography
# alone, without having to segment the word.
CELL = 4.6
PITCH = CELL + STROKE + TRACKING  # distance between adjacent cell origins
SIZING_LETTERS = 4  # mono letters are sized so a code this long fits the label

MONO_GLYPHS: dict[str, Glyph] = {
    "A": (4.6, f"M0,{CAP} L1.8,0 H2.8 L4.6,{CAP} M0.6,5.5 H4.0", 0, 0),
    "B": (4.6, f"M0,0 V{CAP} " + _bowl(0, 3.95, 4.2) + " " + _bowl(3.95, CAP, 4.6), 0, 0),
    "C": (4.6, _rrect_open(4.6), 0, 0),
    "D": (4.6, f"M0,0 H2.2 A2.4 2.4 0 0 1 4.6,2.4 V{CAP - 2.4} A2.4 2.4 0 0 1 2.2,{CAP} H0 Z", 0, 0),
    "E": (4.2, f"M4.2,0 H0 V{CAP} H4.3 M0,{_M} H3.6", 0, 0),
    "F": (4.2, f"M4.2,0 H0 V{CAP} M0,{_M} H3.6", 0, 0),
    "G": (4.6, _rrect_open(4.6) + f" V{_M + 0.2} H2.7", 0, 0),
    "H": (4.6, f"M0,0 V{CAP} M4.6,0 V{CAP} M0,{_M} H4.6", 0, 0),
    "I": (3.0, f"M0,0 H3.0 M1.5,0 V{CAP} M0,{CAP} H3.0", 0, 0),
    "J": (4.2, f"M4.2,0 V{CAP - 2.1} A2.1 2.1 0 0 1 2.1,{CAP} A2.1 2.1 0 0 1 0,{CAP - 2.1} V{CAP - 2.8}", 0, 0),
    "K": (4.6, f"M0,0 V{CAP} M4.5,0 L0,5.0 M1.8,3.0 L4.6,{CAP}", 0, 0),
    "L": (4.2, f"M0,0 V{CAP} H4.2", 0, 0),
    "M": (4.6, f"M0,{CAP} V0 L2.3,5.2 L4.6,0 V{CAP}", 0, 0),
    "N": (4.6, f"M0,{CAP} V0 L4.6,{CAP} V0", 0, 0),
    "O": (4.6, _rrect(4.6, 2.2), 0, 0),
    "P": (4.5, f"M0,{CAP} V0 " + _bowl(0, 4.6, 4.5), 0, 0),
    "Q": (4.6, _rrect(4.6, 2.2) + f" M2.6,5.5 L4.7,{CAP + 0.75}", 0.1, 0.75),
    "R": (4.6, f"M0,{CAP} V0 " + _bowl(0, 4.6, 4.5) + f" M2.2,4.6 L4.6,{CAP}", 0, 0),
    "S": PROP_GLYPHS["S"],
    "T": (4.6, f"M0,0 H4.6 M2.3,0 V{CAP}", 0, 0),
    "U": (4.6, f"M0,0 V{CAP - R} A{R} {R} 0 0 0 {R},{CAP} H{4.6 - R} A{R} {R} 0 0 0 4.6,{CAP - R} V0", 0, 0),
    "V": (4.6, f"M0,0 L1.8,{CAP} H2.8 L4.6,0", 0, 0),
    # W as an inverted M: straight stems keep it legible in a narrow cell.
    "W": (4.6, f"M0,0 V{CAP} L2.3,3.0 L4.6,{CAP} V0", 0, 0),
    "X": (4.6, f"M0,0 L4.6,{CAP} M4.6,0 L0,{CAP}", 0, 0),
    "Y": (4.6, f"M0,0 L2.3,4.4 L4.6,0 M2.3,4.4 V{CAP}", 0, 0),
    "Z": PROP_GLYPHS["Z"],
}

FONTS: dict[str, dict[str, Glyph]] = {"mono": MONO_GLYPHS, "proportional": PROP_GLYPHS}

# Backwards-compatible alias.
GLYPHS = PROP_GLYPHS


def layout_text(
    text: str, font: str = "mono"
) -> tuple[list[tuple[float, str, str]], float, float]:
    """
    Place glyphs left to right.

    Returns ([(x_origin, path_d, letter), ...], ink_width, ink_bottom_overhang)
    in font units, where x_origin is the glyph's centerline origin relative to
    the left edge of the ink box (the top of the cap centerline is y=0).

    For the mono font, letter i sits in cell i, PITCH font units apart, and
    the ink width is len(text) * PITCH - TRACKING.
    """
    glyphs = FONTS[font]
    placed: list[tuple[float, str, str]] = []
    bottom_overhang = 0.0

    if font == "mono":
        for i, ch in enumerate(text):
            w, d, _, over_y = glyphs[ch]
            x = STROKE / 2 + i * PITCH + (CELL - w) / 2
            placed.append((x, d, ch))
            bottom_overhang = max(bottom_overhang, over_y)
        return placed, len(text) * PITCH - TRACKING, bottom_overhang

    x = STROKE / 2  # left ink edge at 0
    right_ink = 0.0
    for i, ch in enumerate(text):
        w, d, over_x, over_y = glyphs[ch]
        placed.append((x, d, ch))
        right_ink = x + w + over_x + STROKE / 2
        bottom_overhang = max(bottom_overhang, over_y)
        if i < len(text) - 1:
            x += w + STROKE + TRACKING
    return placed, right_ink, bottom_overhang


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

DEFAULT_OUTPUT = "{index:07d}_{code}_{width:g}x{height:g}.svg"


def output_path(template: str, label: "inventory_codes.Label", width: float, height: float) -> Path:
    """Fill the --output template with the label's values."""
    try:
        name = template.format(index=label.index, code=label.code, color=label.color,
                               aruco=label.aruco, width=width, height=height)
    except (KeyError, IndexError) as e:
        raise SystemExit(f"--output: unknown placeholder {e}; use {{index}}, {{code}}, "
                         "{color}, {aruco}, {width} or {height}")
    except ValueError as e:
        raise SystemExit(f"--output: {e} (to write a literal brace, double it: {{{{ or }}}})")
    return Path(name)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Generate an SVG inventory label")
    p.add_argument("--width", type=float, required=True, help="Label width in mm")
    p.add_argument("--height", type=float, required=True, help="Label height in mm")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--index", type=int, help="Label number (0, 1, 2, ...)")
    which.add_argument("--letter-code", help="Letter code of an existing label (gives its index)")
    p.add_argument("--corners", choices=["rounded", "square"], default="rounded",
                   help="Background corners: rounded (default) or square, for stickers "
                        "that are already die-cut with rounded corners")
    p.add_argument("--bleed", type=float, default=0.0, metavar="MM",
                   help="Extend the background color this many mm beyond the label edge "
                        "on every side (e.g. 1), so a slightly misaligned print leaves no "
                        "white edge on pre-cut stickers. The SVG grows by 2*MM in each "
                        "direction; center it on the sticker. Default 0")
    p.add_argument("--font", choices=sorted(FONTS), default="mono",
                   help="Letter style: mono (fixed cells, default) or proportional")
    p.add_argument(
        "--output", default=DEFAULT_OUTPUT,
        help="Output SVG file path. May contain placeholders, filled in from the label: "
             "{index}, {code}, {color}, {aruco}, {width}, {height}, with optional Python "
             "format specs, e.g. 'labels/{index:05d}-{code}.svg' or '{color}/{code}.svg'. "
             f"Default: '{DEFAULT_OUTPUT}'")
    return p.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if args.width <= 0 or args.height <= 0:
        raise SystemExit("--width and --height must be positive")
    if not 0 <= args.bleed <= 5:
        raise SystemExit("--bleed must be between 0 and 5 mm")
    try:
        if args.index is None:
            args.index = inventory_codes.code_to_index(args.letter_code)
        args.label = inventory_codes.label(args.index)
    except ValueError as e:
        raise SystemExit(str(e))
    if args.label.reserved:
        nxt = args.index + 1
        while inventory_codes.label(nxt).reserved:
            nxt += 1
        raise SystemExit(f"index {args.index} is reserved (its code {args.label.code} contains a "
                         f"blocked word); use another index, e.g. {nxt}")


def mm(v: float) -> str:
    return f"{v:.4f}"


# ---------------------------------------------------------------------------
# ArUco
# ---------------------------------------------------------------------------

def _draw_aruco(dictionary, marker_id: int, side_pixels: int) -> np.ndarray:
    """Render a marker image, compatible with OpenCV < 4.7 and >= 4.7."""
    if hasattr(cv2.aruco, "generateImageMarker"):  # OpenCV >= 4.7
        return cv2.aruco.generateImageMarker(dictionary, marker_id, side_pixels, borderBits=1)
    return cv2.aruco.drawMarker(dictionary, marker_id, side_pixels, borderBits=1)  # OpenCV < 4.7


def generate_marker_matrix(marker_id: int) -> np.ndarray:
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_100)
    # With borderBits=1, a 4x4 dictionary yields a 6x6 module marker.
    modules = 6
    cell = 10
    img = _draw_aruco(dictionary, marker_id, modules * cell)
    mat = np.zeros((modules, modules), dtype=np.uint8)
    for r in range(modules):
        for c in range(modules):
            block = img[r * cell:(r + 1) * cell, c * cell:(c + 1) * cell]
            mat[r, c] = 1 if block.mean() < 128 else 0  # 1 means black square
    return mat


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------

@dataclass
class LabelGeometry:
    """Where everything goes on a label, in mm (y down)."""
    scale: float                            # mm per font unit
    text_origin: tuple[float, float]        # mm position of font-unit (0, 0)
    placed: list[tuple[float, str, str]]    # (x_origin in font units, path d, letter)
    holder_x: float
    holder_y: float
    holder_size: float
    marker_x: float
    marker_y: float
    marker_size: float

    @property
    def cap_height(self) -> float:
        """Ink cap height of the letters in mm."""
        return (CAP + STROKE) * self.scale


def label_geometry(
    width_mm: float, height_mm: float, letter_code: str,
    font: str = "mono",
) -> LabelGeometry:
    """
    Layout: [letters][gap][marker holder], centered on the label as a group.

    Mono letters are sized for max(SIZING_LETTERS, len(code)) cells, so every
    code of up to SIZING_LETTERS letters gets the same letter size on a given
    label, and cell i of an n-letter code is always at the same distance from
    the marker.
    """
    W = width_mm
    H = height_mm
    margin_x = max(0.9, W * 0.045)
    margin_y = max(0.75, H * 0.08)
    avail_w = W - 2 * margin_x
    avail_h = H - 2 * margin_y

    holder_size = min(avail_h * 0.92, avail_w * 0.24)
    gap = max(0.7, W * 0.025)

    if font == "mono":
        placed, raw_w, _ = layout_text(letter_code, font)
        # Size for at least SIZING_LETTERS cells and the deepest possible
        # descender, so the size doesn't depend on which letters the code has.
        sizing_w = max(SIZING_LETTERS, len(letter_code)) * PITCH - TRACKING
        overhang = max(g[3] for g in MONO_GLYPHS.values())
    else:
        placed, raw_w, overhang = layout_text(letter_code, font)
        sizing_w = raw_w
    raw_cap_h = CAP + STROKE  # ink cap height in font units

    # Make the cap height match the marker holder, but shrink if width is tight
    # or if a descending tail (Q) would leave the available area.
    s_h = min(holder_size / raw_cap_h, avail_h / (raw_cap_h + 2 * overhang))
    s_w = (avail_w - gap - holder_size) / sizing_w
    if s_w <= 0:
        raise RuntimeError("Label too small for the requested content")
    s = min(s_h, s_w)

    text_w = raw_w * s
    text_h = raw_cap_h * s
    group_w = text_w + gap + holder_size
    group_h = max(text_h, holder_size)
    group_x = (W - group_w) / 2.0
    group_y = (H - group_h) / 2.0

    text_left = group_x
    holder_x = group_x + text_w + gap
    text_top = group_y + (group_h - text_h) / 2.0
    # Font origin (centerline top) sits STROKE/2 below the ink top.
    tx = text_left
    ty = text_top + (STROKE / 2) * s

    holder_y = group_y + (group_h - holder_size) / 2.0

    # Inner marker square with white border all around.
    marker_padding = holder_size * 0.12
    marker_size = holder_size - 2 * marker_padding
    return LabelGeometry(
        scale=s, text_origin=(tx, ty), placed=placed,
        holder_x=holder_x, holder_y=holder_y, holder_size=holder_size,
        marker_x=holder_x + marker_padding, marker_y=holder_y + marker_padding,
        marker_size=marker_size,
    )


def label_elements(
    width_mm: float, height_mm: float, color: str, letter_code: str, aruco_code: int,
    font: str = "mono", corners: str = "rounded", bleed: float = 0.0,
) -> list[str]:
    """
    SVG elements of one label, in mm, with the label at (0, 0)..(width, height).
    With bleed > 0 the background extends `bleed` beyond every edge.
    """
    W = width_mm
    H = height_mm
    # Square corners let the color reach the edges of stickers that are
    # already die-cut with rounded corners.
    bg_rx = min(W, H) * 0.12 if corners == "rounded" else 0.0
    g = label_geometry(W, H, letter_code, font)
    s = g.scale
    tx, ty = g.text_origin
    placed = g.placed
    holder_x, holder_y, holder_size = g.holder_x, g.holder_y, g.holder_size
    holder_rx = holder_size * 0.06
    marker_x, marker_y, marker_size = g.marker_x, g.marker_y, g.marker_size
    modules = generate_marker_matrix(aruco_code)
    cell = marker_size / modules.shape[0]

    svg_parts: list[str] = []
    b = bleed
    # Background, grown outward by the bleed (a rounded rectangle offset by b
    # keeps its shape: the corner radius grows by b too).
    bg_r = bg_rx + b if bg_rx > 0 else 0.0
    svg_parts.append(
        f'  <rect x="{mm(-b)}" y="{mm(-b)}" width="{mm(W + 2 * b)}" height="{mm(H + 2 * b)}" '
        f'rx="{mm(bg_r)}" fill="{PALETTE[color]}"/>'
    )

    # Text block: one stroked path per glyph, in font units, scaled uniformly.
    svg_parts.append(
        f'  <g transform="translate({mm(tx)} {mm(ty)}) scale({s:.6f})" fill="none" stroke="#000000" '
        f'stroke-width="{STROKE}" stroke-linecap="round" stroke-linejoin="round">'
    )
    for x_off, d, _ in placed:
        svg_parts.append(f'    <path transform="translate({x_off:.4f} 0)" d="{d}"/>')
    svg_parts.append("  </g>")

    # White holder
    svg_parts.append(
        f'  <rect x="{mm(holder_x)}" y="{mm(holder_y)}" width="{mm(holder_size)}" height="{mm(holder_size)}" '
        f'rx="{mm(holder_rx)}" fill="#FFFFFF"/>'
    )

    # Marker modules as a single path, so renderers don't show hairline seams
    # between adjacent squares.
    cells_d = []
    for r in range(modules.shape[0]):
        for c in range(modules.shape[1]):
            if modules[r, c] == 1:
                x = marker_x + c * cell
                y = marker_y + r * cell
                cells_d.append(f"M{mm(x)} {mm(y)}h{mm(cell)}v{mm(cell)}h{mm(-cell)}z")
    svg_parts.append(f'  <path d="{" ".join(cells_d)}" fill="#000000"/>')
    return svg_parts


def build_svg(
    width_mm: float, height_mm: float, color: str, letter_code: str, aruco_code: int,
    font: str = "mono", corners: str = "rounded", bleed: float = 0.0,
) -> str:
    """
    A standalone SVG of one label. The label occupies (0, 0)..(width, height)
    in mm. With bleed > 0 the document grows by `bleed` on every side and the
    background color extends into that margin, so a slightly misaligned print
    still covers the sticker to its edges; everything else keeps its position
    relative to the label.
    """
    W, H, b = width_mm, height_mm, bleed
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{mm(W + 2 * b)}mm" height="{mm(H + 2 * b)}mm" '
        f'viewBox="{mm(-b)} {mm(-b)} {mm(W + 2 * b)} {mm(H + 2 * b)}" role="img" '
        f'aria-label="Inventory label {letter_code}">'
    )
    body = label_elements(W, H, color, letter_code, aruco_code, font, corners, bleed)
    return "\n".join([head, *body, "</svg>"])


def main() -> None:
    args = parse_args()
    validate_args(args)
    lb = args.label
    output = output_path(args.output, lb, args.width, args.height)
    output.parent.mkdir(parents=True, exist_ok=True)
    svg = build_svg(args.width, args.height, lb.color, lb.code, lb.aruco, args.font, args.corners,
                    args.bleed)
    output.write_text(svg, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
