#!/usr/bin/env python3
"""
Map a label index (0, 1, 2, ...) to its letter code, background color and
ArUco id, and a letter code back to its index.

Letter codes
  Codes alternate consonants and vowels (CVCV... or VCVC...). Indices are used
  in tiers: first all 4-letter codes, then 5-letter, then 6-letter ones:

      indices       0 ..    19 999   4 letters   (CVCV, VCVC)
      indices  20 000 ..   269 999   5 letters   (CVCVC, VCVCV)
      indices 270 000 .. 2 269 999   6 letters   (CVCVCV, VCVCVC)

  Inside a tier, the index goes through a keyed pseudo-random permutation
  (a small Feistel network with cycle walking, i.e. format-preserving
  encryption), so consecutive indices get unrelated-looking codes. The
  permutation is a bijection, so a code maps back to exactly one index.

Color and ArUco id
  Indices are grouped in blocks of 600 = 6 colors x 100 ArUco ids. Inside a
  block the color cycles through COLOR_ORDER (consecutive labels never share
  a color), and for each color the ArUco id runs through a permutation of
  0..99 that is different for every block and color. So every
  (color, ArUco) bucket receives exactly one label per block: after any number
  of labels the bucket sizes differ by at most one, and neighbouring labels
  get unrelated ArUco ids.

  Since color and ArUco id follow from the index, and the index follows from
  the letters, they also act as a check on an OCR reading: a reading whose
  color or ArUco id disagrees with the letters is wrong.

Reserved codes
  A code containing a word from BLOCKED_WORDS is never printed; its index is
  reserved and the generator refuses it. Adding words later never changes the
  code of any other index.

DO NOT CHANGE CONSONANTS, VOWELS, COLOR_ORDER, SCHEME_KEY or the algorithm
once labels have been printed: every mapping would change. (BLOCKED_WORDS
may grow.)

Command line (see --help):
  python inventory_codes.py 1235          # index -> code, color, ArUco
  python inventory_codes.py RASO          # code -> index, color, ArUco
  python inventory_codes.py 0-19 RASO     # any mix of indices, ranges and codes
  python inventory_codes.py RASO --template L4732   # plus sheet / row / column
  python inventory_codes.py 0-99 --format csv
  python inventory_codes.py --self-test
"""

from __future__ import annotations

import argparse
import hashlib
from dataclasses import dataclass

CONSONANTS = "BCDFGHJKLMNPRSTVWXYZ"    # 20 (no Q: hard to say without U, confusable with G/O)
VOWELS = "AEIOU"                        # 5
# Consecutive labels cycle through the colors in this order, chosen so
# neighbours contrast strongly (warm/cool alternation).
COLOR_ORDER = ("yellow", "blue", "orange", "cyan", "pink", "green")
N_ARUCO = 100
SCHEME_KEY = b"inventory-labels-v1"
FEISTEL_ROUNDS = 8

# Codes containing any of these are reserved (never printed). Only words that
# alternate consonants and vowels can occur. Spanish and English.
BLOCKED_WORDS = (
    "CACA", "CAGA", "CAGO", "CULO", "JOTO", "KAKA", "MAMADA", "MAMON", "MARICA",
    "MECO", "NAZI", "NIGA", "PEDO", "PENE", "PENIS", "PITO", "POPO", "PUTA",
    "PUTO", "RAPE", "SEMEN", "TETA", "ANUS", "HOMO",
)


# ---------------------------------------------------------------------------
# Code space
# ---------------------------------------------------------------------------

def _patterns(length: int) -> list[str]:
    """The two alternating patterns of a length, consonant-first first."""
    cv = "".join("C" if i % 2 == 0 else "V" for i in range(length))
    vc = "".join("V" if i % 2 == 0 else "C" for i in range(length))
    return [cv, vc]


def _pattern_size(pattern: str) -> int:
    n = 1
    for p in pattern:
        n *= len(CONSONANTS) if p == "C" else len(VOWELS)
    return n


LENGTHS = (4, 5, 6)
TIER_SIZE = {n: sum(_pattern_size(p) for p in _patterns(n)) for n in LENGTHS}
TIER_START = {}
_start = 0
for _n in LENGTHS:
    TIER_START[_n] = _start
    _start += TIER_SIZE[_n]
TOTAL = _start


def _rank_to_code(length: int, rank: int) -> str:
    for pattern in _patterns(length):
        size = _pattern_size(pattern)
        if rank < size:
            letters = []
            for p in reversed(pattern):       # mixed radix, last letter fastest
                alphabet = CONSONANTS if p == "C" else VOWELS
                rank, d = divmod(rank, len(alphabet))
                letters.append(alphabet[d])
            return "".join(reversed(letters))
        rank -= size
    raise ValueError("rank out of range")


def _code_to_rank(code: str) -> int:
    offset = 0
    for pattern in _patterns(len(code)):
        ok = all((c in CONSONANTS) if p == "C" else (c in VOWELS) for c, p in zip(code, pattern))
        if ok:
            rank = 0
            for c, p in zip(code, pattern):
                alphabet = CONSONANTS if p == "C" else VOWELS
                rank = rank * len(alphabet) + alphabet.index(c)
            return offset + rank
        offset += _pattern_size(pattern)
    raise ValueError(f"{code!r} is not a valid code: letters must alternate between "
                     f"consonants ({CONSONANTS}) and vowels ({VOWELS})")


# ---------------------------------------------------------------------------
# Keyed permutation of range(n): Feistel network + cycle walking
# ---------------------------------------------------------------------------

def _round_fn(tweak: bytes, rnd: int, value: int, bits: int) -> int:
    h = hashlib.blake2b(value.to_bytes(8, "big") + bytes([rnd]) + tweak,
                        key=SCHEME_KEY, digest_size=8).digest()
    return int.from_bytes(h, "big") & ((1 << bits) - 1)


class Permutation:
    """A keyed bijection of range(n) that looks random."""

    def __init__(self, n: int, tweak: bytes):
        self.n = n
        self.tweak = tweak
        bits = max(2, (n - 1).bit_length())
        self.half = (bits + 1) // 2           # Feistel on 2*half bits >= n
        self.mask = (1 << self.half) - 1

    def _enc(self, x: int) -> int:
        left, right = x >> self.half, x & self.mask
        for r in range(FEISTEL_ROUNDS):
            left, right = right, left ^ _round_fn(self.tweak, r, right, self.half)
        return (left << self.half) | right

    def _dec(self, y: int) -> int:
        left, right = y >> self.half, y & self.mask
        for r in reversed(range(FEISTEL_ROUNDS)):
            left, right = right ^ _round_fn(self.tweak, r, left, self.half), left
        return (left << self.half) | right

    def forward(self, x: int) -> int:
        if not 0 <= x < self.n:
            raise ValueError("out of range")
        x = self._enc(x)
        while x >= self.n:                     # cycle walking
            x = self._enc(x)
        return x

    def inverse(self, y: int) -> int:
        if not 0 <= y < self.n:
            raise ValueError("out of range")
        y = self._dec(y)
        while y >= self.n:
            y = self._dec(y)
        return y


_CODE_PERM = {n: Permutation(TIER_SIZE[n], b"code" + bytes([n])) for n in LENGTHS}
_ARUCO_PERMS: dict[tuple[int, int], Permutation] = {}


def _aruco_perm(block: int, color_slot: int) -> Permutation:
    key = (block, color_slot)
    if key not in _ARUCO_PERMS:
        _ARUCO_PERMS[key] = Permutation(
            N_ARUCO, b"aruco" + block.to_bytes(4, "big") + bytes([color_slot]))
    return _ARUCO_PERMS[key]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Label:
    index: int
    code: str
    color: str
    aruco: int
    reserved: bool          # code contains a blocked word: do not print


def _check_index(index: int) -> None:
    if not 0 <= index < TOTAL:
        raise ValueError(f"index must be in 0..{TOTAL - 1}")


def index_to_code(index: int) -> str:
    _check_index(index)
    for n in LENGTHS:
        if index < TIER_START[n] + TIER_SIZE[n]:
            return _rank_to_code(n, _CODE_PERM[n].forward(index - TIER_START[n]))
    raise AssertionError


def code_to_index(code: str) -> int:
    code = code.strip().upper()
    if len(code) not in LENGTHS:
        raise ValueError(f"codes have {LENGTHS[0]} to {LENGTHS[-1]} letters")
    n = len(code)
    return TIER_START[n] + _CODE_PERM[n].inverse(_code_to_rank(code))


def index_to_color(index: int) -> str:
    _check_index(index)
    return COLOR_ORDER[index % len(COLOR_ORDER)]


def index_to_aruco(index: int) -> int:
    _check_index(index)
    block, r = divmod(index, len(COLOR_ORDER) * N_ARUCO)
    t, slot = divmod(r, len(COLOR_ORDER))
    return _aruco_perm(block, slot).forward(t)


def is_reserved(code: str) -> bool:
    return any(w in code for w in BLOCKED_WORDS)


def label(index: int) -> Label:
    code = index_to_code(index)
    return Label(index, code, index_to_color(index), index_to_aruco(index), is_reserved(code))


def label_for_code(code: str) -> Label:
    return label(code_to_index(code))


def bucket_indices(color: str, aruco: int, upto: int) -> list[int]:
    """All indices < upto whose label has this color and ArUco id (the reader's
    candidate list). One per block of 600, so this is cheap."""
    slot = COLOR_ORDER.index(color)
    out = []
    per_block = len(COLOR_ORDER) * N_ARUCO
    for block in range((upto + per_block - 1) // per_block):
        t = _aruco_perm(block, slot).inverse(aruco)
        i = block * per_block + t * len(COLOR_ORDER) + slot
        if i < upto:
            out.append(i)
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def self_test() -> None:
    import random
    from collections import Counter
    rng = random.Random(0)
    # Round trips, including tier boundaries.
    samples = [0, 1, TIER_SIZE[4] - 1, TIER_SIZE[4], TIER_START[6] - 1, TIER_START[6], TOTAL - 1]
    samples += [rng.randrange(TOTAL) for _ in range(3000)]
    for i in samples:
        c = index_to_code(i)
        assert code_to_index(c) == i, (i, c)
    # The whole 4-letter tier is a bijection.
    codes4 = {index_to_code(i) for i in range(TIER_SIZE[4])}
    assert len(codes4) == TIER_SIZE[4]
    # Buckets are balanced for any prefix.
    for upto in (37, 600, 1000, 4321):
        cnt = Counter((index_to_color(i), index_to_aruco(i)) for i in range(upto))
        sizes = [cnt.get((c, a), 0) for c in COLOR_ORDER for a in range(N_ARUCO)]
        assert max(sizes) - min(sizes) <= 1, upto
        for c, a in [(COLOR_ORDER[0], 0), (COLOR_ORDER[3], 57)]:
            assert bucket_indices(c, a, upto) == [i for i in range(upto)
                                                  if index_to_color(i) == c and index_to_aruco(i) == a]
    reserved = sum(is_reserved(index_to_code(i)) for i in range(TIER_SIZE[4]))
    print(f"self-test passed; {reserved} of {TIER_SIZE[4]} 4-letter codes are reserved")


def _expand(item: str) -> list[int | str]:
    """'1235' -> [1235]; '100-103' -> [100..103]; 'RASO' -> ['RASO']."""
    item = item.strip()
    if item.isdigit():
        return [int(item)]
    if "-" in item and all(p.strip().isdigit() for p in item.split("-", 1)):
        a, b = (int(p) for p in item.split("-", 1))
        if b < a:
            raise ValueError(f"range {item!r} goes backwards")
        if b - a >= 100_000:
            raise ValueError(f"range {item!r} is too long (max 100 000)")
        return list(range(a, b + 1))
    if item.isalpha():
        return [item.upper()]
    raise ValueError(f"{item!r} is neither an index, a range like 100-110, nor a letter code")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Look up inventory labels: index -> letter code, color and ArUco id, "
                    "and letter code -> index.",
        epilog="examples:\n"
               "  inventory_codes.py 1235            index -> code, color, ArUco\n"
               "  inventory_codes.py RASO            code -> index, color, ArUco\n"
               "  inventory_codes.py 0-19 RASO 42    any mix of indices, ranges and codes\n"
               "  inventory_codes.py RASO --template L4732   also: where it is on the sheet\n"
               "  inventory_codes.py 0-99 --format csv > labels.csv",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("items", nargs="*", metavar="INDEX|FROM-TO|CODE",
                    help="label indices, index ranges (inclusive) or letter codes")
    ap.add_argument("--format", choices=["text", "csv", "json"], default="text")
    ap.add_argument("--template", help="also show sheet and position on this sticker sheet "
                                       "(see print_labels.py --list-templates)")
    ap.add_argument("--self-test", action="store_true", help="check the scheme and exit")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return
    if not a.items:
        ap.print_help()
        return

    layout = None
    if a.template:
        from print_labels import find_template      # only needed for --template
        layout = find_template(a.template)

    rows, errors = [], []
    for item in a.items:
        try:
            for x in _expand(item):
                lb = label(x) if isinstance(x, int) else label_for_code(x)
                row = {"index": lb.index, "code": lb.code, "color": lb.color,
                       "aruco": lb.aruco, "reserved": lb.reserved}
                if layout:
                    sheet, slot = divmod(lb.index, layout.per_sheet)
                    r, c = divmod(slot, layout.cols)
                    row.update(sheet=sheet, row=r + 1, column=c + 1)
                rows.append(row)
        except ValueError as e:
            errors.append(f"{item}: {e}")

    if a.format == "json":
        import json
        print(json.dumps(rows, indent=2))
    elif a.format == "csv":
        import csv
        import sys
        if rows:
            w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    else:
        if rows:
            head = f"{'index':>8}  {'code':<6}  {'color':<6}  {'ArUco':>5}"
            if layout:
                head += f"  {'sheet':>5}  {'row':>3}  {'col':>3}"
            print(head)
        for row in rows:
            line = f"{row['index']:>8d}  {row['code']:<6}  {row['color']:<6}  {row['aruco']:>5d}"
            if layout:
                line += f"  {row['sheet']:>5d}  {row['row']:>3d}  {row['column']:>3d}"
            if row["reserved"]:
                line += "  RESERVED (not printed)"
            print(line)
    if errors:
        import sys
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
