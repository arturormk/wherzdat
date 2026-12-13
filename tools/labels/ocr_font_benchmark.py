#!/usr/bin/env python3
"""
Compare how readable the 'mono' and 'proportional' label fonts are at camera
resolutions of a few pixels per letter.

Simulation (per trial):
  * a random CVCVCV / VCVCVC code of 3..6 letters is laid out exactly as the
    label generator does it (same glyph data, imported from it);
  * it is rendered at high resolution, blurred (random defocus), area-averaged
    down to a target cap height of H pixels, placed with a small random
    error in position and scale (as a homography from a tiny ArUco marker
    would give), darkened with a random contrast, plus sensor noise and JPEG;
  * the reader knows the label geometry relative to the marker (nominal
    position and scale), the ink/background levels (measurable on the
    marker's black border and white holder), the code length, and that the
    code alternates vowels and consonants. It does not know the errors.

Two reading tasks, with the same matcher for both fonts:
  * free read: beam search over letter sequences, each hypothesis rendered
    with the font's own layout and compared to the image (sum of squared
    differences). For mono each letter has a fixed cell; for proportional the
    position of each letter depends on the letters before it.
  * candidate pick: choose the right code among K candidates (the real code
    plus K-1 random codes of the same shape), as when ArUco id + color narrow
    the search down to a short list.

Two modes:
  * font comparison (default): mono vs proportional at given letter heights
      python ocr_font_benchmark.py --heights 6 8 10 12
  * label mode: on a real label size, for given ArUco marker widths in
    camera pixels, measure every code length (3..6) in the mono font; the
    letter height in pixels follows from the label geometry of
    generate_inventory_label_svg.py
      python ocr_font_benchmark.py --marker-px 6 8 10 --label 35.6x16.9
"""

from __future__ import annotations

import argparse
import random
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from generate_inventory_label_svg import CAP, FONTS, STROKE, TRACKING, label_geometry, layout_text

VOWELS = "AEIOU"
CONSONANTS = "".join(c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in VOWELS)
INK_CAP = CAP + STROKE      # ink cap height in font units
OS = 16                     # oversampling factor of the high-res render
PHASES = 8                  # sub-pixel template phases per axis
MARGIN = 3                  # low-res pixels around the text strip
PAD = 3.0                   # font units of padding around a high-res glyph
READER_SIGMA = 0.75         # blur (low-res px) the reader assumes
SIGMAS = (0.5, 0.75, 1.0)   # blur values the simulated camera may have


# ---------------------------------------------------------------------------
# Template bank
# ---------------------------------------------------------------------------

def render_glyph_hires(d: str, w: float, over_x: float, over_y: float, k: float, tmp: Path) -> tuple[np.ndarray, int]:
    """Render one glyph (ink=1.0) at k px/unit. Returns (ink, origin_px) where
    the centerline origin is at pixel (origin_px, origin_px)."""
    o = int(np.ceil(PAD * k))
    wpx = int(np.ceil((w + over_x) * k)) + 2 * o
    hpx = int(np.ceil((CAP + over_y) * k)) + 2 * o
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{wpx}" height="{hpx}" '
        f'viewBox="{-o / k} {-o / k} {wpx / k} {hpx / k}">'
        f'<rect x="{-o / k}" y="{-o / k}" width="{wpx / k}" height="{hpx / k}" fill="#fff"/>'
        f'<path d="{d}" fill="none" stroke="#000" stroke-width="{STROKE}" '
        f'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    svg_path = tmp / "g.svg"
    png_path = tmp / "g.png"
    svg_path.write_text(svg)
    subprocess.run(["rsvg-convert", str(svg_path), "-o", str(png_path)], check=True)
    img = cv2.imread(str(png_path), cv2.IMREAD_UNCHANGED)
    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3:4].astype(np.float32) / 255
        rgb = img[:, :, :3].astype(np.float32) * alpha + 255 * (1 - alpha)
        gray = rgb.mean(axis=2)
    else:
        gray = img.astype(np.float32) if img.ndim == 2 else img.mean(axis=2)
    return 1.0 - gray / 255.0, o


@dataclass
class Patch:
    img: np.ndarray   # low-res ink patch
    ax: int           # origin falls at (ax + phase_x, ay + phase_y) inside the patch
    ay: int


class TemplateBank:
    """Low-res glyph images for every (letter, blur, x phase, y phase)."""

    def __init__(self, font: str, cap_px: float, tmp: Path):
        self.font = font
        self.u = cap_px / INK_CAP           # low-res px per font unit
        k = self.u * OS                      # high-res px per font unit
        self.patches: dict[tuple[str, float, int, int], Patch] = {}
        for ch, (w, d, over_x, over_y) in FONTS[font].items():
            ink, o = render_glyph_hires(d, w, over_x, over_y, k, tmp)
            for sigma in SIGMAS:
                blurred = cv2.GaussianBlur(ink, (0, 0), sigma * OS) if sigma > 0 else ink
                # Origin in low-res px inside the patch, before phase.
                ax = int(np.ceil(o / OS)) + 2
                ay = ax
                for py in range(PHASES):
                    for px in range(PHASES):
                        sx = int(round((ax + px / PHASES) * OS - o))
                        sy = int(round((ay + py / PHASES) * OS - o))
                        hh = int(np.ceil((blurred.shape[0] + sy) / OS)) + 2
                        ww = int(np.ceil((blurred.shape[1] + sx) / OS)) + 2
                        canvas = np.zeros((hh * OS, ww * OS), np.float32)
                        canvas[sy:sy + blurred.shape[0], sx:sx + blurred.shape[1]] = blurred
                        low = cv2.resize(canvas, (ww, hh), interpolation=cv2.INTER_AREA)
                        self.patches[(ch, sigma, px, py)] = Patch(low, ax, ay)

    def stamp(self, canvas: np.ndarray, ch: str, x: float, y: float, sigma: float) -> None:
        """Add the glyph with its centerline origin at low-res position (x, y)."""
        ix, iy = int(np.floor(x)), int(np.floor(y))
        px = int(round((x - ix) * PHASES))
        py = int(round((y - iy) * PHASES))
        if px == PHASES:
            ix, px = ix + 1, 0
        if py == PHASES:
            iy, py = iy + 1, 0
        p = self.patches[(ch, sigma, px, py)]
        x0, y0 = ix - p.ax, iy - p.ay
        h, w = p.img.shape
        cx0, cy0 = max(x0, 0), max(y0, 0)
        cx1, cy1 = min(x0 + w, canvas.shape[1]), min(y0 + h, canvas.shape[0])
        if cx1 > cx0 and cy1 > cy0:
            canvas[cy0:cy1, cx0:cx1] += p.img[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0]


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------

def strip_shape(font: str, n: int, u: float) -> tuple[int, int]:
    if font == "mono":
        _, ink_w, _ = layout_text("A" * n, font)
    else:  # widest possible proportional code of this length
        _, ink_w, _ = layout_text("W" * n, font)
    over = max(g[3] for g in FONTS[font].values())
    return (int(np.ceil((INK_CAP + over) * u)) + 2 * MARGIN,
            int(np.ceil(ink_w * u)) + 2 * MARGIN)


def glyph_positions(word: str, font: str) -> list[float]:
    placed, _, _ = layout_text(word, font)
    return [x for x, _, _ in placed]


def cell_right_edge(word_prefix: str, font: str) -> float:
    """x (font units) of the middle of the gap after the last letter of the prefix."""
    xs = glyph_positions(word_prefix, font)
    w = FONTS[font][word_prefix[-1]][0]
    if font == "mono":
        from generate_inventory_label_svg import CELL
        w_cell_left = xs[-1] - (CELL - w) / 2
        return w_cell_left + CELL + STROKE / 2 + TRACKING / 2
    return xs[-1] + w + STROKE / 2 + TRACKING / 2


def render_word(bank: TemplateBank, word: str, shape: tuple[int, int], sigma: float,
                dx: float = 0.0, dy: float = 0.0, scale_err: float = 0.0) -> np.ndarray:
    canvas = np.zeros(shape, np.float32)
    u = bank.u
    xs = glyph_positions(word, bank.font)
    # The marker sits right of the text: position
    # errors grow with distance from it, so scale around the right end.
    x_ref = shape[1] - MARGIN
    for ch, x in zip(word, xs):
        X = MARGIN + x * u
        X = x_ref + (X - x_ref) * (1 + scale_err) + dx
        Y = MARGIN + (STROKE / 2) * u * (1 + scale_err) + dy
        bank.stamp(canvas, ch, X, Y, sigma)
    return canvas


# ---------------------------------------------------------------------------
# Camera simulation
# ---------------------------------------------------------------------------

def capture(bank: TemplateBank, word: str, shape: tuple[int, int], rng: random.Random,
            ) -> np.ndarray:
    """Simulate the camera; return the reader's ink estimate (0=background, 1=ink)."""
    sigma = rng.choice(SIGMAS)
    dx = rng.uniform(-0.35, 0.35)
    dy = rng.uniform(-0.35, 0.35)
    scale_err = rng.uniform(-0.02, 0.02)
    ink = np.clip(render_word(bank, word, shape, sigma, dx, dy, scale_err), 0, 1)
    bg = rng.uniform(0.6, 0.9)                     # background luminance
    contrast = rng.uniform(0.45, 0.8) * bg         # ink darkening
    img = bg - contrast * ink
    img += np.random.default_rng(rng.randrange(1 << 30)).normal(0, 0.025, img.shape)
    img8 = np.clip(img * 255, 0, 255).astype(np.uint8)
    q = rng.randint(50, 85)
    ok, enc = cv2.imencode(".jpg", img8, [cv2.IMWRITE_JPEG_QUALITY, q])
    img = cv2.imdecode(enc, cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
    # Reader's level estimate from the marker: +-8% error.
    bg_est = bg * rng.uniform(0.97, 1.03)
    con_est = contrast * rng.uniform(0.92, 1.08)
    return (bg_est - img) / con_est


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------

def pattern_classes(n: int, starts_with_vowel: bool) -> list[str]:
    return [VOWELS if (i % 2 == 0) == starts_with_vowel else CONSONANTS for i in range(n)]


def free_read(bank: TemplateBank, obs: np.ndarray, n: int, beam: int) -> str:
    u = bank.u
    shape = obs.shape
    best_word, best_score = "", np.inf
    for starts_v in (True, False):
        classes = pattern_classes(n, starts_v)
        beams: list[tuple[float, str]] = [(0.0, "")]
        for i in range(n):
            cand: list[tuple[float, str]] = []
            for _, prefix in beams:
                for ch in classes[i]:
                    word = prefix + ch
                    pred = render_word(bank, word, shape, READER_SIGMA)
                    if i < n - 1:
                        lim = int(round(MARGIN + cell_right_edge(word, bank.font) * u))
                        lim = min(max(lim, 1), shape[1])
                    else:
                        lim = shape[1]
                    diff = obs[:, :lim] - pred[:, :lim]
                    cand.append((float((diff * diff).sum()), word))
            cand.sort()
            beams = cand[:beam]
        if beams[0][0] < best_score:
            best_score, best_word = beams[0]
    return best_word


def random_code(n: int, starts_v: bool, rng: random.Random) -> str:
    return "".join(rng.choice(c) for c in pattern_classes(n, starts_v))


def candidate_pick(bank: TemplateBank, obs: np.ndarray, truth: str, k: int, starts_v: bool,
                   rng: random.Random) -> bool:
    cands = {truth}
    while len(cands) < k:
        cands.add(random_code(len(truth), starts_v, rng))
    scores = {}
    for w in cands:
        diff = obs - render_word(bank, w, obs.shape, READER_SIGMA)
        scores[w] = float((diff * diff).sum())
    return min(scores, key=scores.get) == truth


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run_cell(font: str, cap_px: float, lengths: list[int], trials: int, seed: int, beam: int,
             k: int, tmp: Path, banks: dict, sample_tiles: list | None = None,
             ) -> tuple[float, float, float, Counter]:
    """Simulate `trials` captures; returns (letter acc, code acc, pick acc, confusions)."""
    key = (font, round(cap_px, 3))
    if key not in banks:
        banks[key] = TemplateBank(font, cap_px, tmp)
    bank = banks[key]
    rng = random.Random(seed)  # same codes for every font / layout
    letters_ok = letters = words_ok = picks_ok = 0
    conf: Counter = Counter()
    for t in range(trials):
        n = rng.choice(lengths)
        starts_v = rng.random() < 0.5
        truth = random_code(n, starts_v, rng)
        shape = strip_shape(font, n, bank.u)
        obs = capture(bank, truth, shape, rng)
        read = free_read(bank, obs, n, beam)
        words_ok += read == truth
        for a, b in zip(truth, read):
            letters += 1
            letters_ok += a == b
            if a != b:
                conf[(a, b)] += 1
        picks_ok += candidate_pick(bank, obs, truth, k, starts_v, rng)
        if sample_tiles is not None and t < 3:
            sample_tiles.append((f"{font} {cap_px:.1f}px {truth} -> {read}", obs))
    return letters_ok / letters, words_ok / trials, picks_ok / trials, conf


def write_samples(path: Path, sample_tiles: list) -> None:
    scale = 8
    tiles = []
    for label, obs in sample_tiles:
        img = np.clip(255 - obs * 255, 0, 255).astype(np.uint8)
        big = cv2.resize(img, (img.shape[1] * scale, img.shape[0] * scale), interpolation=cv2.INTER_NEAREST)
        bar = np.full((22, max(big.shape[1], 330)), 255, np.uint8)
        cv2.putText(bar, label, (2, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, 0, 1, cv2.LINE_AA)
        big = np.pad(big, ((0, 0), (0, bar.shape[1] - big.shape[1])), constant_values=255)
        tiles.append(np.vstack([bar, big]))
    width = max(t.shape[1] for t in tiles)
    tiles = [np.pad(t, ((0, 6), (0, width - t.shape[1])), constant_values=255) for t in tiles]
    cv2.imwrite(str(path), np.vstack(tiles))
    print(f"\nSample captures written to {path}")


def font_comparison(args, tmp: Path) -> None:
    rows = []
    confusions: dict[tuple[str, float], Counter] = {}
    tiles: list | None = [] if args.samples else None
    banks: dict = {}
    for h in args.heights:
        for font in ("mono", "proportional"):
            la, wa, pa, conf = run_cell(font, h, [3, 4, 5, 6], args.trials,
                                        args.seed * 1000 + int(h * 10), args.beam,
                                        args.candidates, tmp, banks, tiles)
            rows.append((h, font, la, wa, pa))
            confusions[(font, h)] = conf
            print(f"  done: {font:12s} cap {h:>4g}px", flush=True)

    print()
    print(f"Trials per cell: {args.trials}, codes of 3-6 letters, beam {args.beam}, "
          f"candidate list size {args.candidates}")
    print()
    print(f"| cap height | font         | letters correct | codes read correctly | correct among {args.candidates} candidates |")
    print("|-----------:|--------------|----------------:|---------------------:|---------------------------:|")
    for h, font, la, wa, pa in rows:
        print(f"| {h:>8g}px | {font:12s} | {la:>14.1%} | {wa:>19.1%} | {pa:>25.1%} |")
    print()
    for (font, h), conf in confusions.items():
        if conf:
            top = ", ".join(f"{a}->{b} x{c}" for (a, b), c in conf.most_common(8))
            print(f"{font:12s} {h:>4g}px  most common errors: {top}")
    if tiles:
        write_samples(args.samples, tiles)


def layout_comparison(args, tmp: Path) -> None:
    W, H = (float(v) for v in args.label.lower().split("x"))
    banks: dict = {}
    cache: dict = {}
    tiles: list | None = [] if args.samples else None
    rows = []
    for m in args.marker_px:
        for n in (3, 4, 5, 6):
            g = label_geometry(W, H, "A" * n, "mono")
            cap_px = m * g.cap_height / g.marker_size
            key = (round(cap_px, 3), n)
            if key not in cache:
                cache[key] = run_cell("mono", cap_px, [n], args.trials,
                                      args.seed * 1000 + int(m * 10) + n, args.beam,
                                      args.candidates, tmp, banks, tiles)
                print(f"  done: marker {m:g}px, {n} letters, cap {cap_px:.1f}px", flush=True)
            la, wa, pa, _ = cache[key]
            rows.append((m, n, g.cap_height, cap_px, la, wa, pa))

    print()
    print(f"Label {W:g} x {H:g} mm, mono font, marker on the right. Trials per row: "
          f"{args.trials}, beam {args.beam}, candidate list size {args.candidates}")
    print("marker px = width of the black ArUco square in the camera image")
    print()
    print(f"| marker | letters | letter height | letters correct | codes read correctly | correct among {args.candidates} |")
    print("|-------:|--------:|--------------:|----------------:|---------------------:|---------------:|")
    for m, n, cap_mm, cap_px, la, wa, pa in rows:
        print(f"| {m:>4g}px | {n:>7d} | {cap_mm:.2f} mm = {cap_px:>4.1f}px "
              f"| {la:>14.1%} | {wa:>19.1%} | {pa:>13.1%} |")
    if tiles:
        write_samples(args.samples, tiles)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trials", type=int, default=300)
    ap.add_argument("--heights", type=float, nargs="+", default=[6, 8, 10, 12],
                    help="font comparison: cap heights in camera pixels")
    ap.add_argument("--marker-px", type=float, nargs="+", default=None,
                    help="layout comparison: ArUco marker widths in camera pixels")
    ap.add_argument("--label", default="35.6x16.9", help="layout comparison: label size WxH in mm")
    ap.add_argument("--beam", type=int, default=8)
    ap.add_argument("--candidates", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--samples", type=Path, default=None,
                    help="optional PNG showing sample captures (upscaled)")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as td:
        if args.marker_px:
            layout_comparison(args, Path(td))
        else:
            font_comparison(args, Path(td))


if __name__ == "__main__":
    main()
