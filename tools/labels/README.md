# Home inventory labels

Printable labels for a home inventory built from nested containers
(room → closet → shelving unit → shelf → drawer → bag). Each container gets a
sticker that both people and a camera app can read:

```
┌────────────────────────────┐
│  R A S O  ▣                │   letters: pronounceable code (CVCV / VCVC)
└────────────────────────────┘   ▣: ArUco marker (id 0–99) on a white holder
      background: one of six colors
```

- **Letter code**: 4 letters (5–6 only after 20 000 labels), alternating
  consonants and vowels so it can be said and remembered: *"the green RASO"*.
- **ArUco marker** (OpenCV `DICT_4X4_100`, ids 0–99): lets the app find labels
  in a photo even when they are only ~10 px wide, and narrows down which label
  it can be.
- **Background color**: one of six colors; together with the ArUco id it forms
  one of 600 buckets, so a blurry label only has to be told apart from a few
  candidates.

Everything about a label follows from one number, its **index** (0, 1, 2, …):
index → letter code, color and ArUco id, and letter code → index.

## Requirements

- Python 3.10+, with `numpy`, `opencv-contrib-python` (for `cv2.aruco`; works
  with OpenCV 4.5 and ≥ 4.7) and `Pillow`
- `rsvg-convert` (Debian/Ubuntu package `librsvg2-bin`) for PDF output and the
  benchmark
- `scipy` is not needed; `palette_design.py` uses Pillow's ImageCms and the
  Ghostscript ICC profiles in `/usr/share/color/icc/ghostscript/`

## Files

| File | What it is |
|---|---|
| `inventory_codes.py` | Index ↔ letter code, color and ArUco id. The numbering scheme. |
| `generate_inventory_label_svg.py` | One label as an SVG. Also the font, the layout and the color palette. |
| `print_labels.py` | Sticker sheets as a print-ready PDF. |
| `sticker_sheets.json` | Sticker sheet layouts (Avery, APLI) used by `print_labels.py`. |
| `palette_design.py` | How the six colors were chosen; evaluates or re-searches the palette. |
| `ocr_font_benchmark.py` | Simulated low-resolution OCR: compares fonts and label layouts. |
| `read_labels.py` | Reads a photo: finds every label, identifies it and gives its place in the grid. |

## Workflow

### 1. Check your sticker sheet (once per sheet type and printer)

```bash
python3 print_labels.py --list-templates
python3 print_labels.py --template "Avery L4732" --sheet 0 --outlines --output test.pdf
```

Print `test.pdf` **on plain paper at 100 % / "actual size"** (never "fit to
page"), lay it on a sticker sheet and look against the light: the red outlines
should match the die-cut stickers. If everything is shifted, measure by how
much and add `--offset DX,DY` (mm, positive = right/down) to every later print.
Repeat until it matches.

### 2. Print sheets

```bash
python3 print_labels.py --template "Avery L4732" --sheet 0          # labels 0–79
python3 print_labels.py --template "Avery L4732" --sheet 1-3        # three more sheets
```

Sheets are numbered from 0 and a label always has the same place:
sheet `index // per_sheet`, position `index % per_sheet`, filled row by row.
With an 80-per-sheet template, sheet 100 holds labels 8000–8079.

**Stick to one template.** "Sheet N" means different labels on templates with
a different number of stickers per sheet. If you switch, continue with
`--start` from the first unused index.

### 3. Stick them on in order

Consecutive labels have different colors (and unrelated ArUco ids and letter
codes), so a shelf filled in order is not all one color. On the built-in
sheets (2–5 columns), touching stickers never share a color either.

### 4. Reprint a single label

```bash
python3 print_labels.py --template "Avery L4732" --start 1235 --count 1
```

prints label 1235 in its usual position on a sheet and leaves the other
positions blank, so you can use a partly used sheet. To look up a label you
can read but whose number you don't know:

```bash
python3 inventory_codes.py RASO --template "Avery L4732"
#    index  code    color   ArUco  sheet  row  col
#     1235  RASO    green      37     15    8    1
```

## The scripts

### `inventory_codes.py`: the numbering scheme and lookup tool

```bash
python3 inventory_codes.py 1235                  # index → code, color, ArUco
python3 inventory_codes.py RASO                  # code → index, color, ArUco
python3 inventory_codes.py 0-19 RASO 42          # any mix of indices, ranges and codes
python3 inventory_codes.py RASO --template L4732 # plus sheet, row, column on that sheet
python3 inventory_codes.py 0-99 --format csv > labels.csv   # or --format json
python3 inventory_codes.py --self-test
```

```
   index  code    color   ArUco
    1235  RASO    green      37
```

Codes are case-insensitive. Reserved codes are listed with
`RESERVED (not printed)`. Invalid items (a code that doesn't alternate
consonants and vowels, an index out of range) are reported on stderr while the
valid ones are still listed, and the exit status is 1. Rows and columns are
counted from 1, sheets from 0 (as in `print_labels.py --sheet`).

| Indices | Letters | Patterns | Codes |
|---|---|---|---:|
| 0 – 19 999 | 4 | CVCV, VCVC | 20 000 |
| 20 000 – 269 999 | 5 | CVCVC, VCVCV | 250 000 |
| 270 000 – 2 269 999 | 6 | CVCVCV, VCVCVC | 2 000 000 |

- **Letters**: consonants `BCDFGHJKLMNPRSTVWXYZ` (no Q: it is hard to say
  without U and the OCR confuses it with G), vowels `AEIOU`. Inside each length,
  the index goes through a keyed pseudo-random permutation (a Feistel network
  with cycle walking), so neighbouring indices get unrelated codes, yet every
  code maps back to exactly one index.
- **Color**: cycles yellow → blue → orange → cyan → pink → green
  (warm/cool alternation).
- **ArUco id**: in every block of 600 labels each (color, ArUco) pair is used
  exactly once, in a shuffled order. However many labels exist, the 600 buckets
  differ in size by at most one. `bucket_indices(color, aruco, upto)` returns a
  bucket's labels, which is the app's candidate list.
- **Built-in check**: color and ArUco id follow from the letters, so an OCR
  reading whose color or marker disagrees with its letters is wrong.
- **Reserved codes**: codes containing a word in `BLOCKED_WORDS` (Spanish and
  English rude words, e.g. PUTA, PEDO) are never printed; the generator refuses
  their index and `print_labels.py` leaves their position blank. Adding words
  later never changes any other label.

> ⚠️ **Never change `CONSONANTS`, `VOWELS`, `COLOR_ORDER`, `SCHEME_KEY` or the
> algorithm after printing labels**: every code would change. `BLOCKED_WORDS`
> may grow.

Python API: `label(index)`, `label_for_code(code)`, `index_to_code`,
`code_to_index`, `index_to_color`, `index_to_aruco`, `is_reserved`,
`bucket_indices`.

### `generate_inventory_label_svg.py`: one label as SVG

```bash
python3 generate_inventory_label_svg.py --width 35.6 --height 16.9 --index 1235
python3 generate_inventory_label_svg.py --width 35.6 --height 16.9 --letter-code RASO
python3 generate_inventory_label_svg.py --width 35.6 --height 16.9 --index 1235 \
    --output 'labels/{index:05d}-{code}.svg'
```

| Option | Meaning |
|---|---|
| `--width`, `--height` | label size in mm |
| `--index` / `--letter-code` | which label (one of the two) |
| `--corners rounded\|square` | background corners; `square` for stickers already die-cut round (default `rounded`) |
| `--bleed MM` | extend the color MM beyond every edge; the SVG grows by 2×MM, the label keeps its position (default 0) |
| `--font mono\|proportional` | letter style (default `mono`) |
| `--output` | file name; placeholders `{index}`, `{code}`, `{color}`, `{aruco}`, `{width}`, `{height}` with Python format specs, e.g. `{index:05d}`; folders are created. Default `{index:07d}_{code}_{width:g}x{height:g}.svg` |

**Layout**: letters, then the marker, centered on the label as a group. The
letters are sized so a 4-letter code fills the label at full height (as tall
as the marker's white box); 3-letter codes get the same size, 5- and 6-letter
codes smaller letters. For a given label size and code length, every letter
sits at a fixed distance from the marker, which lets the app find letters from
the marker alone. `label_geometry(width, height, code)` returns the exact
positions.

**Font**: a built-in monospaced stroke font (A–Z only) in a rounded
"license plate" style: uniform stroke, round ends, no dependency on installed
fonts. Every letter has the same cell width so the reader does not have to
split the word into letters. `--font proportional` is the earlier
variable-width version, kept for comparison.

**Colors** (`PALETTE`):

| Name | Hex | Contrast with black letters |
|---|---|---:|
| orange | `#F0960F` | 9.1 : 1 |
| yellow | `#EBE600` | 15.9 : 1 |
| green | `#5AC378` | 9.5 : 1 |
| cyan | `#4BD2D2` | 11.4 : 1 |
| blue | `#78A5F0` | 8.4 : 1 |
| pink | `#FF5AA5` | 7.3 : 1 |

Python API: `build_svg(...)` (standalone SVG), `label_elements(...)` (SVG
elements in label coordinates, used for sheets), `label_geometry(...)`.

### `print_labels.py`: sticker sheets as PDF

```bash
python3 print_labels.py --template "Avery J8651" --sheet 100
python3 print_labels.py --template L4732 --sheet 0-2 --output first_three.pdf
python3 print_labels.py --template "APLI 10199" --start 1528 --count 1
python3 print_labels.py --page A4 --label 35.6x16.9 --grid 5x16 \
    --margins 13.06,11.02 --gutter 2.5,0 --sheet 0              # a sheet not in the catalog
```

| Option | Meaning |
|---|---|
| `--template NAME` | a sheet from `sticker_sheets.json`; "Avery J8651", "J8651" and "j8651" all work |
| `--page`, `--label`, `--grid`, `--margins`, `--pitch` / `--gutter` | custom sheet instead of a template: page (`A4`, `Letter`, `A5` or `WxH`), sticker size `WxH`, `COLSxROWS`, `TOP,LEFT` margins, and either pitch `X,Y` (edge to edge of neighbours) or gutter `X,Y` (gap between them) |
| `--sheet` | sheet number(s): `100`, `100-102`, `0,3,5` |
| `--start`, `--count` | instead of `--sheet`: these labels only, in their usual positions |
| `--corners` | default `square`: the die-cut gives the shape |
| `--bleed MM` | default 1; never more than half the gap to a neighbour, so colors don't spill onto the next sticker |
| `--outlines` | red sticker outlines, for the plain-paper test print |
| `--offset DX,DY` | printer correction in mm |
| `--list-templates` | show the catalog |
| `--output` | PDF path (default from template and sheets) |

The PDF has exact page sizes and vector content; print at 100 %.

### `sticker_sheets.json`: sheet catalog

| Template (also matches) | Sticker (mm) | Per sheet | Layout |
|---|---|---:|---|
| Avery L7651 (J8651, L7551, J8551) | 38.1 × 21.17 | 65 | verified |
| Avery L4732 (L4732REV, L7632) | 35.56 × 16.93 | 80 | verified |
| APLI 10199 / 8660 | 35.6 × 16.9 | 80 | **assumed** = L4732 |
| Avery L7656 (J8656, L7556) | 46 × 11.1 | 84 | verified |
| Avery L7636 (L4736REV, L4736) | 45.72 × 21.17 | 48 | verified |
| Avery L7654 (J8654) | 45.72 × 25.4 | 40 | verified |
| Avery L7159 (J8159) | 63.5 × 33.9 | 24 | **unverified** (source inconsistent) |
| Avery L7160 (J8160, L7560) | 63.5 × 38.1 | 21 | verified |
| Avery L7162 (J8162, L7562) | 99.1 × 33.9 | 16 | verified |
| Avery L7163 (J8163, L7563) | 99.1 × 38.1 | 14 | verified |
| Avery L7173 (J8173) | 99.1 × 57 | 10 | verified |
| Avery L7165 (J8165, L7565) | 99.1 × 67.7 | 8 | verified |

"Verified" means taken from a published template specification (the `source`
of each entry); `print_labels.py` warns when you use an unverified one. Even
verified values can be a few tenths of a mm off for your sheets, so always do
the test print of step 1.

APLI does not publish its layouts except as Word templates
([apli.com → Plantillas](https://www.apli.com/es/plantillas-de-etiquetas-imprimibles)).
To add one: open the template in Word, **Mailings → Labels → Options →
Details** shows top margin, side margin, vertical and horizontal pitch, label
size and number across/down; copy them into a new entry:

```json
{
  "names": ["APLI 1285"],
  "page": "A4", "label": [48.5, 25.4], "grid": [4, 11],
  "margin_left": 0.0, "margin_top": 0.0, "pitch": [48.5, 25.4],
  "corner_radius": 0.0, "verified": true,
  "source": "APLI Word template 01285 (measured values here)"
}
```

(The numbers above are placeholders, not APLI 1285's real margins.)

### `palette_design.py`: the color palette

```bash
python3 palette_design.py                       # evaluate the palette in use
python3 palette_design.py --search --swatches palette.png
```

Simulates photographs of every color: lighting of any color temperature, blur
mixing in letter black and holder white, glare, shading, noise and camera
color errors. Every label carries its own white (ArUco holder) and black
(marker) reference, so the reader white-balances each label separately and
then classifies with *observed ≈ a·color + b·white*. Reports, per palette,
contrast with black letters, printability (sRGB → CMYK → sRGB round trip),
pairwise color differences including for red-green color blindness, and the
misclassification rate. `--search` looks for a new palette under the same
constraints (`--min-contrast`, `--max-gamut-de`, `--min-chroma`).

Result for the current palette: 0.35 % of simulated photos misclassified with
fixed reference colors, 0.13 % when the app first calibrates the colors on
labels it has identified for sure in the same photo, against 2.3 % / 1.2 % for
"standard" red/orange/yellow/green/blue/purple. Remaining confusions are
mostly among green, cyan and blue, so the app should try the second most
likely color when the letters don't match.

### `ocr_font_benchmark.py`: OCR at low resolution

```bash
python3 ocr_font_benchmark.py --heights 6 8 10 12             # mono vs proportional font
python3 ocr_font_benchmark.py --marker-px 5 6 7 8 10 --label 35.6x16.9   # real label layout
```

Renders random codes with the generator's own font and layout, degrades them
like a small camera image (blur, position/scale error from the marker, contrast,
noise, JPEG) and reads them with template matching. Reports letters correct,
whole codes read without help, and the right code picked from 10 candidates
(the situation after ArUco + color lookup). It is a simulation, good for
comparing designs, not a prediction of real accuracy.

Results that shaped the design:

- The monospaced font reads better than the proportional one at every size
  (e.g. at 8 px letter height: 96 % vs 80 % of codes read without help).
- Sizing letters for 4-letter codes instead of 6 makes them 41 % taller on the
  same label; with a marker only 6 px wide, 4-letter codes still read 95 % of
  the time.
- With a candidate list of 10, the right code is picked 99–100 % of the time
  from 6 px letter height up.

### `read_labels.py`: read the labels in a photo

The proof of concept for the reader app. It finds every label in a photo,
identifies it, and gives its column and row.

```sh
python3 read_labels.py photo.jpg --annotate annotated.jpg
python3 read_labels.py photo.jpg --template L4732 --upto 2000 --format csv
```

| Option | Meaning |
|---|---|
| `--template NAME` / `--label WxH` | sticker size the labels were printed at (default `J8651`, 38.1×21.17 mm) |
| `--upto N` | labels printed so far; candidates are indices below N (default 20000, every 4-letter code) |
| `--format text\|csv\|json` | output format |
| `--annotate IMAGE` | copy of the photo with each label outlined (green ok, red flagged) and named |

How it works:

1. ArUco detection on the photo upscaled 2× and 3×. At OpenCV's default
   settings none of the 15–25 px markers were found.
2. An affine transform is fitted to the marker corners. This is deliberately
   not a homography: the perspective terms fitted to a 20 px marker are noise
   that grows 25 mm away. The label is rectified, then rescaled around the
   marker to whichever scale fits the letters best.
3. Each letter cell is matched against templates rendered by the generator
   itself.
4. The background color is normalized with the holder's white and the marker's
   black, then recalibrated on the labels that were identified with confidence.
5. Every index below `--upto` that has the detected ArUco id is scored by its
   letters and color. The best one wins.
6. Columns come from gaps in x; rows are counted top to bottom within each
   column.

`status` is `ok` when three things agree: the ArUco decode, a free read of the
letters (best CVCV/VCVC letters, ignoring the ArUco) and the seen color.
Otherwise it says what disagreed, and whether the runner-up was close
(`margin` < 0.5).

Results on a test photo of a drawer unit (flash, 1836×4080, labels 0–38 on
J8651, with all 20 000 four-letter codes as candidates):

| Photo scale | Marker width | Found | Correct | Wrong (all flagged as weak) |
|---|---|---|---|---|
| 100 % | 15–24 px | 39/39 | 39 | 0 |
| 75 % | 11–18 px | 39/39 | 39 | 0 |
| 50 % | 8–12 px | 30/39 | 29 | 1 |
| 35 % | 5–8 px | 9/39 | 8 | 1 |

Below about 10 px the limit is marker detection, not the letters. The free
read agreed with the decoded code on every label at full size. Orange vs
yellow is the closest color pair under flash: two orange labels near the flash
hot spot read as yellow. The letters still decided them correctly.

## Design notes for the reader app

1. Detect ArUco markers; each gives the label's position, scale and
   perspective.
2. Measure the label's color against its own white holder and black marker;
   once some labels are identified for sure, calibrate the six colors on them.
3. Candidates = `bucket_indices(color, aruco, total_labels)`; if the letters
   fit none of them, try the second most likely color.
4. The letters are at known positions relative to the marker
   (`label_geometry`), so compare each letter cell directly instead of
   segmenting the word; the code alternates vowels and consonants.
5. The index from the letters must reproduce the color and ArUco id seen.
