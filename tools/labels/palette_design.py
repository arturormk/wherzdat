#!/usr/bin/env python3
"""
Design and evaluate the six label background colors.

Requirements for each color:
  * black letters must stay readable on it: WCAG contrast vs black >= --min-contrast
    (relative luminance high enough);
  * printable: it must survive an sRGB -> CMYK -> sRGB round trip through a
    generic CMYK press profile (Ghostscript's default_cmyk.icc) with a small error;
  * the six colors must stay distinguishable from each other in a photograph
    with uncontrolled light.

Photo model (what the reader sees for the label background):
  Every label carries its own references: the white ArUco holder and the black
  marker. The reader normalizes the background color per channel by them
  (per-label white balance), which cancels the illuminant color and exposure.
  What is left, and is simulated here:
    - camera / illuminant metamerism: a random 3x3 matrix near identity;
    - imperfect white estimate from the (small, blurry) holder: +-3% per channel;
    - blur: background pixels mixed with up to 50% letter black and 25% holder white;
    - glare (adds white) and shading across the label (scales);
    - sensor noise and a residual tone-curve error per channel.
  The reader classifies with a physical model: observed ~ a * color + b * white,
  a, b >= 0 (darkening by black and fading toward white are both "free"), and
  picks the palette color with the smallest residual.

Scenarios:
  A "factory references": the reader only knows the nominal palette colors;
    metamerism +-4%.
  B "calibrated per photo": the reader first measured the palette on labels it
    identified for sure in the same photo (ArUco + letters); metamerism +-1%.

Usage:
  python palette_design.py                  # evaluate the palette in the label generator
  python palette_design.py --search         # search for a new palette, then evaluate
  python palette_design.py --swatches out.png
"""

from __future__ import annotations

import argparse
import io
import itertools
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms

SRGB_ICC = "/usr/share/color/icc/ghostscript/srgb.icc"
CMYK_ICC = "/usr/share/color/icc/ghostscript/default_cmyk.icc"

# ---------------------------------------------------------------------------
# Color math
# ---------------------------------------------------------------------------

M_RGB2XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                      [0.2126729, 0.7151522, 0.0721750],
                      [0.0193339, 0.1191920, 0.9503041]])
WHITE_XYZ = M_RGB2XYZ @ np.ones(3)


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def hex_to_srgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def srgb_to_hex(c: np.ndarray) -> str:
    return "#" + "".join(f"{int(round(v * 255)):02X}" for v in np.clip(c, 0, 1))


def linear_to_lab(lin: np.ndarray) -> np.ndarray:
    xyz = lin @ M_RGB2XYZ.T / WHITE_XYZ
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], -1)


def srgb_to_lab(c: np.ndarray) -> np.ndarray:
    return linear_to_lab(srgb_to_linear(c))


def delta_e2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    L1, a1, b1 = np.moveaxis(np.asarray(lab1, float), -1, 0)
    L2, a2, b2 = np.moveaxis(np.asarray(lab2, float), -1, 0)
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp = L2 - L1
    dCp = C2p - C1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(C1p * C2p == 0, 0, dh)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lpm = (L1 + L2) / 2
    Cpm = (C1p + C2p) / 2
    hs = h1p + h2p
    hpm = np.where(np.abs(h1p - h2p) > 180, np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2), hs / 2)
    hpm = np.where(C1p * C2p == 0, hs, hpm)
    T = (1 - 0.17 * np.cos(np.radians(hpm - 30)) + 0.24 * np.cos(np.radians(2 * hpm))
         + 0.32 * np.cos(np.radians(3 * hpm + 6)) - 0.20 * np.cos(np.radians(4 * hpm - 63)))
    dtheta = 30 * np.exp(-(((hpm - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cpm ** 7 / (Cpm ** 7 + 25 ** 7))
    Sl = 1 + 0.015 * (Lpm - 50) ** 2 / np.sqrt(20 + (Lpm - 50) ** 2)
    Sc = 1 + 0.045 * Cpm
    Sh = 1 + 0.015 * Cpm * T
    Rt = -np.sin(np.radians(2 * dtheta)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2
                   + Rt * (dCp / Sc) * (dHp / Sh))


def contrast_vs_black(srgb: np.ndarray) -> np.ndarray:
    Y = srgb_to_linear(srgb) @ M_RGB2XYZ[1]
    return (Y + 0.05) / 0.05


# Machado et al. 2009, severity 1.0, applied in linear RGB.
CVD = {
    "deuteranopia": np.array([[0.367322, 0.860646, -0.227968],
                              [0.280085, 0.672501, 0.047413],
                              [-0.011820, 0.042940, 0.968881]]),
    "protanopia": np.array([[0.152286, 1.052583, -0.204868],
                            [0.114503, 0.786281, 0.099216],
                            [-0.003882, -0.048116, 1.051998]]),
}


def cmyk_roundtrip(srgb: np.ndarray) -> np.ndarray:
    """sRGB (N,3) -> generic CMYK press -> sRGB, relative colorimetric."""
    src = ImageCms.getOpenProfile(SRGB_ICC)
    dst = ImageCms.getOpenProfile(CMYK_ICC)
    to_cmyk = ImageCms.buildTransform(src, dst, "RGB", "CMYK", renderingIntent=1)
    to_rgb = ImageCms.buildTransform(dst, src, "CMYK", "RGB", renderingIntent=1)
    arr = (np.clip(srgb, 0, 1) * 255).round().astype(np.uint8).reshape(1, -1, 3)
    img = Image.fromarray(arr, "RGB")
    back = ImageCms.applyTransform(ImageCms.applyTransform(img, to_cmyk), to_rgb)
    return np.asarray(back, float).reshape(-1, 3) / 255


# Basic color terms (sRGB anchors) for naming the result.
NAMED = {
    "yellow": "#FFE000", "orange": "#FF8C00", "red": "#E8201C", "pink": "#FF6EB4",
    "magenta": "#E040E0", "purple": "#A070E0", "blue": "#3C8CFF", "sky blue": "#50B4FF",
    "cyan": "#20D0E0", "turquoise": "#30D0B0", "green": "#40C040", "lime": "#A8E030",
    "brown": "#A06030", "white": "#FFFFFF", "gray": "#A0A0A0",
}


def color_name(srgb: np.ndarray) -> str:
    lab = srgb_to_lab(srgb)
    names = list(NAMED)
    d = delta_e2000(np.repeat(lab[None], len(names), 0), np.array([srgb_to_lab(hex_to_srgb(NAMED[n])) for n in names]))
    return names[int(np.argmin(d))]


# ---------------------------------------------------------------------------
# Photo simulation and classifier
# ---------------------------------------------------------------------------

class PhotoSim:
    """Fixed random degradations (common random numbers for fair comparisons)."""

    def __init__(self, n: int, metamerism: float, seed: int):
        r = np.random.default_rng(seed)
        self.n = n
        self.M = np.eye(3) + r.normal(0, metamerism, (n, 3, 3))
        self.black_mix = r.uniform(0, 0.5, n)
        self.white_mix = r.uniform(0, 0.25, n)
        self.glare = r.uniform(0, 0.15, n)
        self.shading = r.uniform(0.8, 1.2, n)
        self.white_err = r.normal(1, 0.03, (n, 3))
        self.noise = r.normal(0, 0.015, (n, 3))
        self.gamma = r.uniform(0.92, 1.08, (n, 3))

    def observe(self, lin: np.ndarray) -> np.ndarray:
        """Per-label white-balanced observation of a background with linear color `lin`."""
        c = np.einsum("nij,j->ni", self.M, lin)
        black = 0.03
        c = (1 - self.black_mix - self.white_mix)[:, None] * c \
            + self.black_mix[:, None] * black + self.white_mix[:, None] * 1.0
        c = c * self.shading[:, None] + self.glare[:, None]
        c = c / self.white_err + self.noise
        return np.clip(c, 0, None) ** self.gamma


def classify(obs: np.ndarray, palette_lin: np.ndarray) -> np.ndarray:
    """obs (n,3), palette (k,3) -> class index per row, fitting obs ~ a*p + b*1, a,b >= 0."""
    n, k = len(obs), len(palette_lin)
    res = np.empty((n, k))
    one = np.ones(3)
    for j, p in enumerate(palette_lin):
        A = np.stack([p, one], 1)                     # 3x2
        coef = np.linalg.lstsq(A, obs.T, rcond=None)[0].T   # n x 2
        # Non-negative least squares with two unknowns: the unconstrained fit if
        # both coefficients are >= 0, otherwise the better one-parameter fit.
        e_both = np.linalg.norm(obs - coef @ A.T, axis=1)
        e_both = np.where((coef >= 0).all(1), e_both, np.inf)
        a_only = np.clip(obs @ p / (p @ p), 0, None)
        e_a = np.linalg.norm(obs - a_only[:, None] * p, axis=1)
        b_only = np.clip(obs.mean(1), 0, None)
        e_b = np.linalg.norm(obs - b_only[:, None] * one, axis=1)
        res[:, j] = np.minimum(np.minimum(e_both, e_a), e_b) / (np.linalg.norm(obs, axis=1) + 1e-6)
    return res.argmin(1), res


def evaluate(palette_srgb: np.ndarray, sim: PhotoSim) -> tuple[float, np.ndarray, float]:
    """Returns (error rate, confusion matrix, mean margin)."""
    lin = srgb_to_linear(palette_srgb)
    k = len(lin)
    conf = np.zeros((k, k), int)
    margins = []
    for i, p in enumerate(lin):
        pred, res = classify(sim.observe(p), lin)
        np.add.at(conf[i], pred, 1)
        own = res[:, i]
        other = np.delete(res, i, axis=1).min(1)
        margins.append(np.median(other - own))
    return 1 - np.trace(conf) / conf.sum(), conf, float(np.mean(margins))


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

def cvd_min_de(palette: np.ndarray) -> float:
    """Smallest pairwise ΔE2000 under deuteranopia or protanopia simulation."""
    k = len(palette)
    worst = np.inf
    for M in CVD.values():
        lab = linear_to_lab(np.clip(srgb_to_linear(palette) @ M.T, 0, 1))
        i, j = np.triu_indices(k, 1)
        worst = min(worst, float(delta_e2000(lab[i], lab[j]).min()))
    return worst


def candidate_pool(min_contrast: float, max_gamut_de: float, min_chroma: float, step: int) -> np.ndarray:
    levels = np.linspace(0, 1, step)
    pool = np.array(list(itertools.product(levels, repeat=3)))
    pool = pool[contrast_vs_black(pool) >= min_contrast]
    lab = srgb_to_lab(pool)
    pool = pool[np.hypot(lab[:, 1], lab[:, 2]) >= min_chroma]
    de = delta_e2000(srgb_to_lab(pool), srgb_to_lab(cmyk_roundtrip(pool)))
    return pool[de <= max_gamut_de]


def search(pool: np.ndarray, sim: PhotoSim, k: int, iters: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    lab = srgb_to_lab(pool)
    hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    # Start: the most chromatic candidate in each of k equal hue sectors.
    start = []
    for s in range(k):
        lo = 360 / k * s + 25
        m = ((hue - lo) % 360) < 360 / k
        start.append(np.where(m)[0][np.argmax(chroma[m])])
    cur = np.array(start)

    def score(idx: np.ndarray) -> float:
        # Machine error first; then keep the colors tellable apart for people
        # with color vision deficiency (up to a ΔE of 12) and prefer a wide
        # classification margin.
        err, _, margin = evaluate(pool[idx], sim)
        return err - 0.002 * min(cvd_min_de(pool[idx]), 12) - 0.02 * margin

    best = score(cur)
    for _ in range(iters):
        i = rng.integers(k)
        cand = cur.copy()
        cand[i] = rng.integers(len(pool))
        s = score(cand)
        if s < best:
            cur, best = cand, s
    return pool[cur]


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def report(title: str, palette: np.ndarray, sims: dict[str, PhotoSim]) -> None:
    lab = srgb_to_lab(palette)
    k = len(palette)
    pair = np.array([[delta_e2000(lab[i], lab[j]) for j in range(k)] for i in range(k)])
    min_pair = min(pair[i, j] for i in range(k) for j in range(i + 1, k))
    gamut = delta_e2000(lab, srgb_to_lab(cmyk_roundtrip(palette)))
    white_de = delta_e2000(lab, np.repeat(srgb_to_lab(np.ones(3))[None], k, 0))
    print(f"\n### {title}\n")
    print("| name | hex | contrast vs black | ΔE to white | CMYK round-trip ΔE |")
    print("|------|-----|------------------:|------------:|-------------------:|")
    for c, g, w in zip(palette, gamut, white_de):
        print(f"| {color_name(c)} | {srgb_to_hex(c)} | {contrast_vs_black(c):.1f}:1 | {w:.0f} | {g:.1f} |")
    print(f"\nmin pairwise ΔE2000: {min_pair:.1f}")
    for cvd, M in CVD.items():
        sim_lab = linear_to_lab(np.clip(srgb_to_linear(palette) @ M.T, 0, 1))
        d = min(delta_e2000(sim_lab[i], sim_lab[j]) for i in range(k) for j in range(i + 1, k))
        print(f"min pairwise ΔE2000 with {cvd}: {d:.1f}")
    names = [color_name(c) for c in palette]
    for sname, sim in sims.items():
        err, conf, margin = evaluate(palette, sim)
        print(f"\nscenario {sname}: misclassified {err:.2%} of {sim.n} simulated photos per color")
        if err > 0:
            worst = [(conf[i, j], names[i], names[j]) for i in range(k) for j in range(k) if i != j and conf[i, j]]
            worst.sort(reverse=True)
            print("  confusions: " + ", ".join(f"{a}->{b} {n / sim.n:.2%}" for n, a, b in worst[:6]))


def swatches(path: Path, palettes: dict[str, np.ndarray]) -> None:
    from PIL import ImageDraw
    sw, sh, pad = 150, 70, 10
    rows = len(palettes)
    cols = max(len(p) for p in palettes.values())
    img = Image.new("RGB", (cols * (sw + pad) + pad, rows * (sh + 30 + pad) + pad), "white")
    d = ImageDraw.Draw(img)
    for r, (title, pal) in enumerate(palettes.items()):
        y = pad + r * (sh + 30 + pad)
        d.text((pad, y), title, fill="black")
        for c, col in enumerate(pal):
            x = pad + c * (sw + pad)
            rgb = tuple(int(round(v * 255)) for v in col)
            d.rounded_rectangle([x, y + 14, x + sw, y + 14 + sh], 8, fill=rgb)
            d.text((x + 8, y + 22), "BOMQ", fill="black")
            d.text((x + 8, y + 14 + sh - 16), f"{color_name(col)} {srgb_to_hex(col)}", fill="black")
    img.save(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--min-contrast", type=float, default=7.0, help="WCAG contrast of black letters")
    ap.add_argument("--max-gamut-de", type=float, default=4.0, help="max CMYK round-trip ΔE2000")
    ap.add_argument("--min-chroma", type=float, default=35.0)
    ap.add_argument("--samples", type=int, default=2000)
    ap.add_argument("--iters", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--swatches", type=Path, default=None)
    ap.add_argument("--search", action="store_true", help="run the palette search")
    args = ap.parse_args()

    sims = {
        "A (factory references)": PhotoSim(args.samples, 0.04, args.seed),
        "B (calibrated per photo)": PhotoSim(args.samples, 0.01, args.seed + 1),
    }
    # Search on a separate, harsher draw so the reported numbers are not the training set.
    search_sim = PhotoSim(args.samples, 0.06, args.seed + 2)

    from generate_inventory_label_svg import PALETTE
    palettes = {"Label palette (generate_inventory_label_svg.PALETTE)":
                np.array([hex_to_srgb(h) for h in PALETTE.values()])}
    if args.search:
        pool = candidate_pool(args.min_contrast, args.max_gamut_de, args.min_chroma, step=18)
        print(f"candidate colors after contrast/chroma/printability filters: {len(pool)}")
        best = search(pool, search_sim, 6, args.iters, args.seed)
        # Present in hue order.
        lab = srgb_to_lab(best)
        palettes["Search result"] = best[np.argsort(np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360)]

    naive = np.array([hex_to_srgb(h) for h in
                      ("#E53935", "#FB8C00", "#F1D33B", "#43A047", "#1E88E5", "#8E24AA")])
    palettes["For comparison: 'standard' colors"] = naive
    for title, pal in palettes.items():
        report(title, pal, sims)
    if args.swatches:
        swatches(args.swatches, palettes)
        print(f"\nswatches written to {args.swatches}")


if __name__ == "__main__":
    main()
