# Labels proof of concept: can a photo identify every container?

**Date:** 2026-12-13
**Verdict: GO.** In one flash photo of a real drawer unit, all 39 labels were
found and identified correctly, and each was placed in its column and row. No
label was misidentified. When the photo was shrunk until reading began to
fail, every wrong answer was flagged as uncertain, never reported as
confident.

This report is written as input for `BLUEPRINT.md`. It summarizes the label
format as it now stands, what the experiment showed, and what it implies for
the reader app. The code it refers to lives in this repository; `README.md`
documents each script.

---

## 1. The label format being tested

Each container gets a sticker with three redundant identifiers:

| Element | Definition | Role |
|---|---|---|
| **Letter code** | 4 letters, alternating consonant/vowel (CVCV or VCVC). Consonants `BCDFGHJKLMNPRSTVWXYZ` (Q dropped, X kept), vowels `AEIOU`. Grows to 5, then 6 letters only when the 4-letter space runs out. | What a human reads and remembers ("orange CEXA"). OCR target. |
| **Background color** | One of six: yellow `#EBE600`, blue `#78A5F0`, orange `#F0960F`, cyan `#4BD2D2`, pink `#FF5AA5`, green `#5AC378`. Chosen for contrast with black ink, with the black/white marker and with each other in uncontrolled light (including color-vision deficiency). | Human search cue; a hint for the reader. |
| **ArUco marker** | `DICT_4X4_100`, id 0–99, on a white square holder to the right of the letters. | Locates the label in the photo and gives its scale and rotation. Acts as a bucket hash that narrows the candidates. |

### Layout

The letters and the marker form one group, centered on the label. The font is
a custom monospaced, monoline "license plate" style. Monospacing puts every
letter at a known position relative to the marker, so the reader can examine
each letter cell directly instead of segmenting the word.

### Numbering

Every label is an **index** (0, 1, 2, …). Code, color and ArUco id are all
computed from it (`inventory_codes.py`), and the mapping works in both
directions: code → index too.

- **Codes:** a keyed permutation, so consecutive indices get unrelated-looking
  codes (0 = MUJI, 1 = EYAY, 2 = DEKU, …).

  | Indices | Code length | How many |
  |---|---|---|
  | 0–19 999 | 4 letters | 20 000 |
  | 20 000–269 999 | 5 letters | 250 000 |
  | 270 000–2 269 999 | 6 letters | 2 000 000 |

  A short blocklist reserves offensive words. Those indices are skipped and
  never printed; 19 of the 20 000 4-letter codes are reserved.
- **Color:** cycles with the index (`index % 6`), so labels stuck on in order
  on neighbouring drawers have different colors.
- **ArUco id:** pseudo-random but perfectly balanced. In every block of 600
  indices, each (color, ArUco) pair occurs exactly once, so a bucket holds
  about `N / 600` labels when N labels have been issued.

### Printing

Labels are printed in index order on standard sticker sheets
(`print_labels.py`, with a catalog of Avery/APLI layouts). A sheet number
determines exactly which indices it holds.

---

## 2. The experiment

- **Labels:** indices 0–38, printed on one Avery J8651 sheet (38.1 × 21.17 mm
  stickers). On this size the letters are 8.3 mm tall and the marker is
  6.3 mm wide.
- **Setup:** the labels were stuck in index order on the fronts of 39 plastic
  drawers in three stacks of 13, 14 and 12. The stacks have different drawer
  heights, so the rows do not line up across them. The drawers also carry
  white handwritten-style name tags and visible clutter.
- **Photo:** a phone, with flash, taken face-on from far enough to frame the
  whole unit plus the shelf above and below: 1836 × 4080 px. In the photo the markers are only
  **15–24 px** wide and the letters about 25–30 px tall.
- **Reader:** `read_labels.py`, an offline Python/OpenCV script (the pipeline
  is in §4).
- **Candidates:** to make the test harder than reality, the reader assumed
  that all **20 000** four-letter labels exist, not just the 39 that were
  printed.

---

## 3. Results

### Full-resolution photo

| Measure | Result |
|---|---|
| Markers detected | **39 / 39** |
| Labels correctly identified (out of 20 000 candidates) | **39 / 39** |
| Letters read on their own (best CVCV/VCVC letters, ignoring the ArUco) agree with the final answer | **39 / 39** |
| Background color classified correctly | 37 / 39 (two orange labels at the flash hot spot looked yellow; identified correctly anyway) |
| Grid position (column = stack, row = top to bottom within the stack) | correct for all 39 |
| Run time | about 16 s on a desktop CPU, single-threaded Python, not optimized |

### The same photo at lower resolution (a stand-in for smaller or more distant labels)

| Scale | Marker width | Detected | Correct | Wrong |
|---|---|---|---|---|
| 100 % | 15–24 px | 39 | 39 | 0 |
| 75 % | 11–18 px | 39 | 39 | 0 |
| 50 % | 8–12 px | 30 | 29 | 1, flagged as uncertain |
| 35 % | 5–8 px | 9 | 8 | 1, flagged as uncertain |

Reading fails at the **marker detection** step first, at roughly 10 px of
marker width. Once a marker is found, the letters are read reliably. The
50 % image (918 × 2040) has about as many pixels as a portrait 1080p video
frame.

---

## 4. What we learned, technically

1. **The detector needs tuning: by default OpenCV finds none of these
   markers.** Its minimum-perimeter setting rejects them. Lowering it found
   27/39. Upscaling the image 2× and 3× before detecting, and merging the
   results, found 39/39. There were zero false detections across all runs.

2. **Fit the transform as affine, not perspective, from the small marker.**
   Four corners of a 20 px square are located to about ±1 px. Projective
   terms fitted to them are mostly noise, and they grow when extrapolated to
   letters 25 mm away; text landed up to a whole letter cell off. An affine
   fit is stable. Then a small search over x/y scale around the marker
   (±12 % / ±6 %), keeping whichever scale makes the letters fit best,
   absorbs the rest, including printer misregistration.

   | Alignment method | Correct (of 39) |
   |---|---|
   | Perspective transform | 34 |
   | Affine | 35 |
   | Affine + scale search | 39 |

3. **Match whole letter cells against templates rendered from the generator
   itself.** The reader and the printer share one definition of the font and
   layout, so nothing is trained or hand-tuned. Comparing on the brightest
   RGB channel separates black ink from every palette color.

4. **Decoding is a lookup, not open-ended OCR.**
   - The candidates are the indices below the number of labels issued
     (`--upto`) whose label has the detected ArUco id.
   - Each candidate is scored by how well its letters fit, plus a small color
     term.
   - With 20 000 labels issued, that is 200 candidates per marker; in a real
     home with a few hundred labels it is a handful.

5. **Confidence comes for free and is honest.** A label is reported `ok` only
   when three independent signals agree: the ArUco-constrained decode, the
   free letter read, and the seen color.
   - Both wrong answers in the degraded tests had a winning margin below 0.1,
     where the correct answers ranged from 0.6 to 1.6.
   - Both were flagged.
   - A threshold on margin plus agreement is enough to decide when the app
     should ask the user.

6. **Color is a hint, not a key.**
   - Normalizing each label against its own white holder and black marker,
     then recalibrating the six colors on the labels already identified,
     works well.
   - Orange vs yellow is the weakest pair. Under flash glare the red channel
     saturates and orange drifts toward yellow.
   - The decoder should never trust color alone. In this test the letters
     overruled the color for those two labels and were right.

7. **Grid position:** clustering label centers by x gives the stacks
   (columns), and sorting by y gives the drawer order. Rows are counted per
   stack because drawer heights differ between stacks: "row 8" in two stacks
   is not at the same height.

---

## 5. Implications for the BLUEPRINT

### Keep as decided

- The label format: 4-letter CVCV/VCVC code, six-color background, ArUco
  4×4_100 on a white holder, letters and marker centered as a group, the
  monospaced font.
- Index-based numbering, with code, color and ArUco derived from the index.
  The photo yields the index, and the index is the database key.
- Printing in index order, with colors cycling, and sticking labels on in
  order. In the photo, neighbouring drawers never share a color.

### Capture guidance (for users and for the app UI)

- **Marker width:** aim for **≥ 12 px** in the image. On J8651 stickers that
  means at least about 2 px per mm of label. It is safe at ≥ 15 px.
- **Framing:** a 4080 px-tall phone still framing the whole drawer unit (as in the test) is
  comfortably enough. A 1080p video frame of the same framing is at the
  limit (about 75 % of labels found).
  - Real-time mode should either move closer, use 4K frames, or fire a full
    resolution still when the user asks.
- **Flash:** it works. Labels at its hot spot lose some color but keep their
  letters.

### Reader app architecture (validated steps)

1. Detect ArUco on an upscaled image, with a lowered minimum marker size.
2. Fit an affine transform from the marker, rectify the label, and refine the
   scale against the letter cells.
3. Score letters per cell against rendered templates.
4. Normalize color using the holder white and marker black, then calibrate
   the palette on the labels already identified in the same photo.
5. Decode by scoring the candidates in the bucket that matches the ArUco id
   (and the color, if confident), using the issued-label count as the upper
   bound.
6. Report a confidence level; ask the user when the margin is low or the
   signals disagree.
7. Derive spatial structure (stacks, order) from label positions. Mapping
   that to the container hierarchy (room → closet → shelf → drawer) is a
   data-model step: the photo gives "drawer is below drawer", not "drawer is
   in shelf".

### Data model notes

- Store the highest issued index; it bounds the candidate search and makes
  decoding faster and safer.
- Reserved (blocklisted) indices are never printed, and decoding never
  returns them.
- A photo gives the relative arrangement of the labels it sees. It can be
  used to propose or verify parent/child and sibling order, not to define the
  hierarchy on its own.

---

## 6. Limits of this test (still to be done)

- **One photo**, with one lighting setup (phone flash, indoor) and a
  face-on view.
  - Not yet tested: oblique angles, rotated or upside-down labels (supported
    in principle by the marker's orientation), motion blur, daylight or warm
    light without flash, partial occlusion, curved surfaces.
- **Only 4-letter codes.** The 5- and 6-letter layouts use smaller letters;
  they are supported by the reader but not photographed yet.
- **Speed:** 16 s per 7.5 MP photo in unoptimized Python, and the scale
  search is the cost. For real time, track labels across frames and refine
  each one only once. Detection alone is fast.
- **Grid:** column/row assumes upright stacks of drawers. Shelves with labels
  side by side would need row clustering too.
- **Sample size:** 39 labels is a go/no-go signal, not an error-rate
  estimate. The next step is a few hundred labels across several rooms and
  lighting conditions.

---

## Appendix: the labels in the photo

Indices 0–38, in index order:
MUJI EYAY DEKU SITU IJUY IKEH HOVO FASU OTOV CEXU MONU AMEL WUJU LIKA OCOT
IGOH RONE UFAZ IPEK OJIM ERUJ LITU REYO HUBU UNOF OJEW LIGO XOBU LEGE GEXU
DIGI MUVU CUNE EWAT XONU KOPO WUGE ILEL XAFU.

Reproduce the experiment on a photo of your own labels with:
`python3 read_labels.py photo.jpg --annotate annotated.jpg`
