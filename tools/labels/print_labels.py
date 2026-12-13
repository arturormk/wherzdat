#!/usr/bin/env python3
"""
Make a print-ready PDF of inventory labels on sticker sheets.

Every label index has a fixed place: sheet  index // per_sheet,  position
index % per_sheet  (row by row, left to right). So "sheet 100" of a 65-per-sheet
template holds indices 6500..6564, and --start/--count print exactly those
positions, leaving the others blank (handy to reprint one label on a partly
used sheet).

Examples:
  python print_labels.py --template "Avery J8651" --sheet 100
  python print_labels.py --template L4732 --sheet 0-2 --output first_three.pdf
  python print_labels.py --template "APLI 10199" --start 1528 --count 1
  python print_labels.py --template J8651 --sheet 0 --outlines     # test print
  python print_labels.py --page A4 --label 35.6x16.9 --grid 5x16 \\
      --margins 13.06,11.02 --pitch 38.1,16.9 --sheet 0               # custom sheet
  python print_labels.py --list-templates

Printing: print the PDF at 100 % / "actual size", never "fit to page".
Check a new template or printer first: print with --outlines on plain paper
and hold it against a sticker sheet against the light. If everything is
shifted, measure by how much and pass --offset DX,DY (mm, + = right/down).

Needs rsvg-convert (librsvg) for the PDF conversion.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import inventory_codes
from generate_inventory_label_svg import FONTS, label_elements, mm

HERE = Path(__file__).resolve().parent
TEMPLATES_FILE = HERE / "sticker_sheets.json"
PAGE_SIZES = {"A4": (210.0, 297.0), "LETTER": (215.9, 279.4), "A5": (148.0, 210.0)}


@dataclass
class SheetLayout:
    name: str
    page: tuple[float, float]
    label: tuple[float, float]
    cols: int
    rows: int
    margin_left: float
    margin_top: float
    pitch: tuple[float, float]
    corner_radius: float = 1.5
    verified: bool = True
    source: str = ""

    @property
    def per_sheet(self) -> int:
        return self.cols * self.rows

    def position(self, slot: int) -> tuple[float, float]:
        r, c = divmod(slot, self.cols)
        return self.margin_left + c * self.pitch[0], self.margin_top + r * self.pitch[1]

    def check(self) -> None:
        pw, ph = self.page
        lw, lh = self.label
        if self.pitch[0] < lw - 1e-6 or self.pitch[1] < lh - 1e-6:
            raise SystemExit(f"{self.name}: pitch is smaller than the label (stickers would overlap)")
        right = self.margin_left + (self.cols - 1) * self.pitch[0] + lw
        bottom = self.margin_top + (self.rows - 1) * self.pitch[1] + lh
        if right > pw + 1e-6 or bottom > ph + 1e-6 or self.margin_left < 0 or self.margin_top < 0:
            raise SystemExit(f"{self.name}: the stickers do not fit on the page "
                             f"(they span {right:.1f} x {bottom:.1f} mm, page {pw:g} x {ph:g} mm)")


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def load_templates() -> list[dict]:
    return json.loads(TEMPLATES_FILE.read_text(encoding="utf-8"))["sheets"]


def find_template(query: str) -> SheetLayout:
    q = _norm(query)
    hits = []
    for t in load_templates():
        for name in t["names"]:
            code = name.split(maxsplit=1)[-1]       # "Avery J8651" -> "J8651"
            if q in (_norm(name), _norm(code)):
                hits.append((name, t))
                break
    if not hits:
        known = ", ".join(n for t in load_templates() for n in t["names"])
        raise SystemExit(f"unknown template {query!r}. Known: {known}. "
                         f"Add it to {TEMPLATES_FILE.name} or give --page/--label/--grid/--margins/--pitch.")
    if len(hits) > 1:
        raise SystemExit(f"{query!r} is ambiguous: " + ", ".join(n for n, _ in hits))
    name, t = hits[0]
    return SheetLayout(
        name=name, page=page_size(t["page"]), label=tuple(t["label"]),
        cols=t["grid"][0], rows=t["grid"][1],
        margin_left=t["margin_left"], margin_top=t["margin_top"],
        pitch=tuple(t["pitch"]), corner_radius=t.get("corner_radius", 1.5),
        verified=t.get("verified", False), source=t.get("source", ""))


def page_size(spec: str) -> tuple[float, float]:
    if spec.upper() in PAGE_SIZES:
        return PAGE_SIZES[spec.upper()]
    return _pair(spec, "x", "--page")


def _pair(spec: str, sep: str, what: str) -> tuple[float, float]:
    try:
        a, b = (float(v) for v in spec.lower().replace(" ", "").split(sep))
        return a, b
    except ValueError:
        raise SystemExit(f"{what}: expected two numbers like '35.6{sep}16.9', got {spec!r}")


# ---------------------------------------------------------------------------
# Page rendering
# ---------------------------------------------------------------------------

def page_svg(layout: SheetLayout, indices: dict[int, int], args) -> tuple[str, list[int]]:
    """SVG of one sheet. `indices` maps slot -> label index. Returns (svg, skipped reserved)."""
    pw, ph = layout.page
    lw, lh = layout.label
    gap_x = layout.pitch[0] - lw
    gap_y = layout.pitch[1] - lh
    dx, dy = args.offset
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{mm(pw)}mm" height="{mm(ph)}mm" '
           f'viewBox="0 0 {mm(pw)} {mm(ph)}">', "<defs>"]
    body = []
    skipped = []
    for slot, index in sorted(indices.items()):
        lb = inventory_codes.label(index)
        x, y = layout.position(slot)
        x, y = x + dx, y + dy
        if lb.reserved:
            skipped.append(index)
            continue
        r, c = divmod(slot, layout.cols)
        b = args.bleed
        # Bleed never reaches past half the gap to a neighbour (or off the page).
        left = min(b, gap_x / 2) if c > 0 else min(b, x)
        right = min(b, gap_x / 2) if c < layout.cols - 1 else min(b, pw - x - lw)
        top = min(b, gap_y / 2) if r > 0 else min(b, y)
        bottom = min(b, gap_y / 2) if r < layout.rows - 1 else min(b, ph - y - lh)
        clip = f"clip{slot}"
        out.append(f'<clipPath id="{clip}"><rect x="{mm(-left)}" y="{mm(-top)}" '
                   f'width="{mm(lw + left + right)}" height="{mm(lh + top + bottom)}"/></clipPath>')
        body.append(f'<g transform="translate({mm(x)} {mm(y)})" clip-path="url(#{clip})">')
        body.extend(label_elements(lw, lh, lb.color, lb.code, lb.aruco, args.font, args.corners, b))
        body.append("</g>")
    out.append("</defs>")
    out.extend(body)
    if args.outlines:
        rx = layout.corner_radius
        for slot in range(layout.per_sheet):
            x, y = layout.position(slot)
            out.append(f'<rect x="{mm(x + dx)}" y="{mm(y + dy)}" width="{mm(lw)}" height="{mm(lh)}" '
                       f'rx="{mm(rx)}" fill="none" stroke="#FF0000" stroke-width="0.1"/>')
    out.append("</svg>")
    return "\n".join(out), skipped


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_sheets(spec: str) -> list[int]:
    out = []
    for part in spec.split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not m:
            raise SystemExit(f"--sheet: expected numbers or ranges like '100' or '100-102', got {spec!r}")
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        out.extend(range(a, b + 1))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list-templates", action="store_true", help="list the known sticker sheets")
    ap.add_argument("--template", help="sticker sheet, e.g. 'Avery J8651', 'L4732', 'APLI 10199'")
    custom = ap.add_argument_group("custom sheet (instead of --template)")
    custom.add_argument("--page", default="A4", help="A4, Letter, A5 or WxH in mm (default A4)")
    custom.add_argument("--label", help="sticker size WxH in mm, e.g. 35.6x16.9")
    custom.add_argument("--grid", help="COLSxROWS, e.g. 5x16")
    custom.add_argument("--margins", help="TOP,LEFT page margin to the first sticker, mm")
    gp = custom.add_mutually_exclusive_group()
    gp.add_argument("--pitch", help="X,Y distance between neighbouring stickers' edges, mm")
    gp.add_argument("--gutter", help="X,Y gap between neighbouring stickers, mm (default 0,0)")

    what = ap.add_argument_group("what to print")
    what.add_argument("--sheet", help="sheet number(s), 0-based: '100', '100-102', '0,3,5'")
    what.add_argument("--start", type=int, help="first label index (instead of --sheet)")
    what.add_argument("--count", type=int, default=1, help="number of labels from --start (default 1)")

    look = ap.add_argument_group("appearance and printing")
    look.add_argument("--corners", choices=["rounded", "square"], default="square",
                      help="label background corners (default square: die-cut stickers give the shape)")
    look.add_argument("--bleed", type=float, default=1.0, metavar="MM",
                      help="extend the color beyond each sticker edge, limited to half the gap "
                           "to the neighbours (default 1)")
    look.add_argument("--font", choices=sorted(FONTS), default="mono")
    look.add_argument("--outlines", action="store_true",
                      help="draw the die-cut sticker outlines in red, for a test print on plain paper")
    look.add_argument("--offset", default="0,0", metavar="DX,DY",
                      help="shift everything by DX,DY mm to correct the printer (+ = right/down)")
    ap.add_argument("--output", help="PDF file (default derived from template and sheets)")
    args = ap.parse_args()

    if args.list_templates:
        for t in load_templates():
            lw, lh = t["label"]
            mark = "" if t.get("verified") else "   (layout NOT verified)"
            print(f"{' / '.join(t['names']):50s} {t['page']:3s} {lw:6g} x {lh:<6g} mm "
                  f"{t['grid'][0]} x {t['grid'][1]} = {t['grid'][0] * t['grid'][1]:>2d} per sheet{mark}")
        return

    if args.template:
        layout = find_template(args.template)
    else:
        if not (args.label and args.grid and args.margins):
            raise SystemExit("give --template NAME, or a custom sheet with --label, --grid, --margins "
                             "and --pitch or --gutter (see --help)")
        lw, lh = _pair(args.label, "x", "--label")
        cols, rows = (int(v) for v in _pair(args.grid, "x", "--grid"))
        top, left = _pair(args.margins, ",", "--margins")
        if args.pitch:
            pitch = _pair(args.pitch, ",", "--pitch")
        else:
            gx, gy = _pair(args.gutter or "0,0", ",", "--gutter")
            pitch = (lw + gx, lh + gy)
        layout = SheetLayout(f"custom {lw:g}x{lh:g} {cols}x{rows}", page_size(args.page),
                             (lw, lh), cols, rows, left, top, pitch)
    layout.check()
    if not layout.verified:
        print(f"WARNING: the layout of {layout.name} is not verified ({layout.source}). "
              "Do a test print with --outlines on plain paper before using sticker sheets.",
              file=sys.stderr)
    args.offset = _pair(args.offset, ",", "--offset")
    if not 0 <= args.bleed <= 5:
        raise SystemExit("--bleed must be between 0 and 5 mm")

    n = layout.per_sheet
    if args.sheet is not None and args.start is not None:
        raise SystemExit("give either --sheet or --start/--count, not both")
    if args.sheet is not None:
        wanted = [i for s in parse_sheets(args.sheet) for i in range(s * n, (s + 1) * n)]
        what_desc = f"sheet{args.sheet.replace(',', '+')}"
    elif args.start is not None:
        wanted = list(range(args.start, args.start + args.count))
        what_desc = f"{args.start}-{args.start + args.count - 1}"
    else:
        raise SystemExit("say what to print: --sheet N or --start INDEX [--count N]")
    wanted = [i for i in wanted if 0 <= i < inventory_codes.TOTAL]
    if not wanted:
        raise SystemExit("nothing to print: indices out of range")

    pages: dict[int, dict[int, int]] = {}
    for i in wanted:
        pages.setdefault(i // n, {})[i % n] = i

    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise SystemExit("rsvg-convert not found (install librsvg2-bin)")
    output = Path(args.output or f"labels_{_norm(layout.name)}_{what_desc}.pdf")
    all_skipped = []
    with tempfile.TemporaryDirectory() as td:
        files = []
        for sheet, slots in sorted(pages.items()):
            svg, skipped = page_svg(layout, slots, args)
            all_skipped += skipped
            f = Path(td) / f"sheet{sheet:06d}.svg"
            f.write_text(svg, encoding="utf-8")
            files.append(str(f))
        output.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([rsvg, "-f", "pdf", "-o", str(output), *files], check=True)

    printed = len(wanted) - len(all_skipped)
    print(f"{output}: {len(pages)} page(s) of {layout.name}, {printed} labels "
          f"(indices {wanted[0]}..{wanted[-1]})")
    if all_skipped:
        print(f"left blank (reserved codes): {', '.join(map(str, all_skipped))}", file=sys.stderr)


if __name__ == "__main__":
    main()
