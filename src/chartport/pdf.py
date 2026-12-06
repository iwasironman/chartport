"""Read a chord chart PDF (the two-column "roadmap" layout exported as HTML->PDF
by wkhtmltopdf) into a `Chart`.

How the layout encodes things (measured from real exports):

* Page 1 header: title (bold ~23pt), artist (grey ~10.8pt), and grey
  "Key: / Tempo: / Time:" fields; then the roadmap row of section badges
  (bold ~10.2pt) with repeat counts as small superscripts (bold ~8.5pt).
* Later pages: a smaller title (~14.8pt) and "Page: n/m" above y~75.
* Body: two columns. A section header is a badge code (bold ~10.2pt) and a
  name (bold ~14.8pt); performance notes are grey (~12.5pt); chords are
  bold black (~13.6pt) with extensions as smaller bold superscripts (~10.2pt)
  on the same row; lyrics are regular black (~13.6pt) on the row below.
* Sharps and flats are NOT text: they are drawn as small vector outlines in
  the chord row. A flat is narrower than a sharp, so width/height tells them
  apart.
* Words split around a chord are drawn as separate runs with no space
  character between them ("Comfor" "ter"), so the text is the characters
  joined, and only real space characters are spaces.
* Footer: "a product of ...", "(c) ... // mtID: n", "As recorded by: ...".
"""
from __future__ import annotations

import io
import re
from collections import Counter
from os import PathLike
from typing import BinaryIO, Iterable

import pdfplumber

from .model import Chart, ChordPos, Line, RoadmapEntry, Section

# Nominal sizes of this layout (pt) and how far off a size may be.
TITLE = 23.3      # shrinks for long titles
CONT_TITLE = 14.8
NAME = 14.8
CHORD = 13.6
LYRIC = 13.6
SMALL = 10.2      # section badge codes and chord superscripts
REPEAT = 8.5      # roadmap repeat counts
NOTE = 12.5
SIZE_TOL = 0.6

ROW_TOL = 1.5          # chars within this many pt of `top` share a row
CHORD_GAP = 4.0        # a horizontal gap wider than this splits chords
LYRIC_PAIR_MAX = 15.0  # a lyric row this close under a chord row goes with it
CONT_HEADER_Y = 75.0   # on pages 2+, everything above this is the page header
TITLE_MAX_Y = 70.0     # the page-1 title sits above this

# Root, quality/extensions (incl. 6/9), optional slash bass.
CHORD_RE = re.compile(r"^[A-G][#b]?[A-Za-z0-9()+#\-]*(?:/9[A-Za-z0-9]*)?(/[A-G][#b]?[A-Za-z0-9]*)?$")
FOOTER_MARKS = ("MultiTracks.com", "mtID", "As recorded by")
NOT_A_CHART = "not a chord chart in the supported layout (no Key/Time header)"

Source = "str | PathLike | bytes | BinaryIO"


# --------------------------------------------------------------------- helpers

def _near(a: float, b: float, tol: float = SIZE_TOL) -> bool:
    return abs(a - b) <= tol


def _bold(c: dict) -> bool:
    return "Bold" in c.get("fontname", "")


def _grey(c: dict) -> bool:
    col = c.get("non_stroking_color")
    if col is None:
        return False
    if isinstance(col, (int, float)):
        col = (col,)
    try:
        return max(float(v) for v in col) > 0.25
    except (TypeError, ValueError):
        return False


def _rows(items: Iterable[dict], tol: float = ROW_TOL) -> list[list[dict]]:
    """Group items into rows by `top`, each row sorted left to right."""
    rows: list[list[dict]] = []
    for it in sorted(items, key=lambda c: c["top"]):
        if rows and abs(it["top"] - rows[-1][0]["top"]) <= tol:
            rows[-1].append(it)
        else:
            rows.append([it])
    return [sorted(r, key=lambda c: c["x0"]) for r in rows]


def _text(chars: Iterable[dict]) -> str:
    return re.sub(r"\s+", " ", "".join(c["text"] for c in chars)).strip()


def _role(c: dict) -> str:
    """What a body character is, from its font, size and colour."""
    s = c["size"]
    if _grey(c):
        return "note" if not _bold(c) and _near(s, NOTE) else "grey"
    if _bold(c):
        if _near(s, NAME):
            return "name"
        if _near(s, CHORD):
            return "chord"
        if _near(s, SMALL):
            return "small"
        if _near(s, REPEAT):
            return "repeat"
        if s > NAME + 1.5:          # titles shrink to fit (23.3pt, 18.7pt, ...)
            return "title"
    elif _near(s, LYRIC):
        return "lyric"
    return "unknown"


def _label(name: str) -> str:
    """'VERSE 1' -> 'Verse 1', 'PRE-CHORUS' -> 'Pre-Chorus'."""
    return re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), name.strip())


def _kind(name: str) -> str:
    base = re.sub(r"[\s\d]+[a-z]?$", "", name.strip().lower()).strip()
    return re.sub(r"\s+", "-", base) or "section"


# ------------------------------------------------------------ accidentals

def _accidentals(page) -> list[dict]:
    """Sharp/flat outlines drawn in chord rows, as pseudo-characters."""
    out = []
    for cv in page.curves:
        w, h = cv["width"], cv["height"]
        # The outer outline of an accidental at chord size is ~5pt tall; the
        # inner holes (~1-2pt) and badge circles (~7-17pt square) don't fit.
        if not (0.30 * CHORD <= h <= 0.45 * CHORD and 1.5 <= w <= 0.35 * CHORD):
            continue
        ratio = w / h
        out.append({
            "text": "b" if ratio < 0.59 else "#",
            "x0": cv["x0"], "x1": cv["x1"], "top": cv["top"], "bottom": cv["bottom"],
            "size": SMALL, "accidental": True, "ambiguous": 0.56 < ratio < 0.62,
        })
    return out


# ------------------------------------------------------------- chord rows

def _chord_tokens(row: list[dict]) -> list[tuple[str, float]]:
    """A chord row's characters (+ superscripts + accidentals) -> [(chord, x0)]."""
    tokens: list[tuple[str, float]] = []
    cur: list[dict] = []
    prev_x1 = None
    for it in sorted(row, key=lambda c: c["x0"]):
        if it["text"].isspace():
            if cur:
                tokens.append(cur)
                cur = []
            prev_x1 = it["x1"]
            continue
        if cur and prev_x1 is not None and it["x0"] - prev_x1 > CHORD_GAP:
            tokens.append(cur)
            cur = []
        cur.append(it)
        prev_x1 = it["x1"]
    if cur:
        tokens.append(cur)
    return [("".join(c["text"] for c in t), t[0]["x0"]) for t in tokens]


def _merge_line(chords: list[tuple[str, float]], lyric_row: list[dict] | None) -> Line:
    if not lyric_row:
        return Line(lyrics="", chords=[ChordPos(c, 0) for c, _ in chords])
    # Collapse runs of spaces, keeping each character's x position.
    chars: list[tuple[str, float]] = []
    for c in lyric_row:
        t = " " if c["text"].isspace() else c["text"]
        if t == " " and (not chars or chars[-1][0] == " "):
            continue
        chars.append((t, c["x0"]))
    while chars and chars[-1][0] == " ":
        chars.pop()
    text = "".join(t for t, _ in chars)
    placed = []
    for chord, x in chords:
        idx = next((i for i, (_, cx) in enumerate(chars) if cx >= x - 2.5), len(chars))
        placed.append(ChordPos(chord, idx))
    return Line(lyrics=text, chords=placed)


# -------------------------------------------------------------- page parts

def _footer(page, chart: Chart) -> float:
    """Parse the footer into `chart`; return the y where it starts."""
    top = page.height
    for row in _rows(page.chars):
        t = _text(row)
        if not any(m in t for m in FOOTER_MARKS):
            continue
        top = min(top, row[0]["top"])
        m = re.search(r"(©.*?)\s*//\s*mtID:\s*(\d+)", t)
        if m:
            chart.copyright = chart.copyright or m.group(1).lstrip("© ").strip()
            chart.source_id = chart.source_id or m.group(2)
        elif "©" in t and not chart.copyright:
            chart.copyright = t[t.index("©"):].lstrip("© ").strip()
        m = re.search(r"As recorded by:\s*(.+)$", t)
        if m and not chart.recorded_by:
            chart.recorded_by = m.group(1).strip()
    return top - 1


def _first_page_header(chars: list[dict], width: float, chart: Chart) -> float:
    """Title, artist, key/tempo/time and roadmap; return where the body starts."""
    name_tops = [c["top"] for c in chars if _role(c) == "name"]
    first_name = min(name_tops) if name_tops else float("inf")

    title = [c for c in chars if _bold(c) and not _grey(c) and c["top"] < TITLE_MAX_Y
             and c["size"] > SMALL + 2]
    chart.title = _text(title)
    title_bottom = max((c["bottom"] for c in title), default=0.0)

    head_grey = [c for c in chars if _grey(c) and c["top"] < first_name - 5]
    artist = [c for c in head_grey if c["x0"] < width / 2 and not _bold(c)]
    chart.artist = _text(artist)
    meta = " ".join(_text(r) for r in _rows([c for c in head_grey if c["x0"] >= width / 2]))
    if m := re.search(r"Key:\s*(\S+)", meta):
        chart.key = m.group(1)
    if m := re.search(r"Tempo:\s*(\d+)", meta):
        chart.tempo = int(m.group(1))
    if m := re.search(r"Time:\s*(\d+\s*/\s*\d+)", meta):
        chart.time = m.group(1).replace(" ", "")
    header_bottom = max([title_bottom] + [c["bottom"] for c in head_grey])

    road = [c for c in chars
            if _role(c) in ("small", "repeat") and title_bottom < c["top"] < first_name - 8
            and not c["text"].isspace()]
    if road:
        chart.roadmap = _roadmap(road)
        header_bottom = max(header_bottom, max(c["bottom"] for c in road))
    return header_bottom + 1


def _roadmap(chars: list[dict]) -> list[RoadmapEntry]:
    codes = [c for c in chars if _role(c) == "small"]
    reps = [c for c in chars if _role(c) == "repeat"]
    entries: list[tuple[RoadmapEntry, dict]] = []    # (entry, last char of its code)
    for row in _rows(codes):
        cur: list[dict] = []
        for c in row:
            if cur and c["x0"] - cur[-1]["x1"] > 3.0:
                entries.append((RoadmapEntry(_text(cur)), cur[-1]))
                cur = []
            cur.append(c)
        if cur:
            entries.append((RoadmapEntry(_text(cur)), cur[-1]))
    for row in _rows(reps):
        for group in _split_by_gap(row, 2.0):
            r = group[0]
            owners = [(e, last) for e, last in entries
                      if 0 <= last["top"] - r["top"] <= 10 and last["x1"] <= r["x0"] + 1.5]
            if owners and _text(group).isdigit():
                e, _ = max(owners, key=lambda o: o[1]["x1"])
                e.repeats = int(_text(group))
    return [e for e, _ in entries]


def _split_by_gap(row: list[dict], gap: float) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for c in row:
        if groups and c["x0"] - groups[-1][-1]["x1"] <= gap:
            groups[-1].append(c)
        else:
            groups.append([c])
    return groups


def _column_items(chars: list[dict], accidentals: list[dict], chart: Chart, where: str) -> list[tuple]:
    """One column's body -> [(top, kind, payload)] in reading order."""
    by_role: dict[str, list[dict]] = {}
    for c in chars:
        by_role.setdefault(_role(c), []).append(c)

    items: list[tuple] = []
    used: set[int] = set()
    small = by_role.get("small", [])

    for row in _rows(by_role.get("name", [])):
        if not _text(row):
            continue
        top = min(c["top"] for c in row if not c["text"].isspace())
        code = [c for c in small
                if abs(c["top"] - (top + 2.6)) <= 2.0 and c["x1"] <= row[0]["x0"] + 1]
        used.update(id(c) for c in code)
        items.append((top, "header", (_text(code), _text(row))))

    supers = [c for c in small if id(c) not in used]
    chord_like = by_role.get("chord", []) + supers
    chord_rows = _rows(chord_like)
    for acc in accidentals:
        mid = (acc["top"] + acc["bottom"]) / 2
        home = next((r for r in chord_rows if r[0]["top"] - 1 <= mid <= r[0]["top"] + CHORD), None)
        if home is None:
            chart.warnings.append(f"{where}: a sharp/flat at y={acc['top']:.0f} is not in a chord row")
            continue
        if acc["ambiguous"]:
            chart.warnings.append(f"{where}: unsure whether the accidental at y={acc['top']:.0f} is a sharp or a flat")
        home.append(acc)
    for row in chord_rows:
        if any(not c["text"].isspace() for c in row):
            items.append((row[0]["top"], "chords", _chord_tokens(row)))

    for row in _rows(by_role.get("lyric", [])):
        if any(not c["text"].isspace() for c in row):
            items.append((row[0]["top"], "lyrics", row))
    for row in _rows(by_role.get("note", [])):
        if t := _text(row):
            items.append((row[0]["top"], "note", t))

    odd = Counter((round(c["size"], 1), "bold" if _bold(c) else "regular")
                  for c in by_role.get("unknown", []) + by_role.get("title", [])
                  if not c["text"].isspace())
    for (size, weight), n in odd.items():
        chart.warnings.append(f"{where}: {n} characters in an unexpected style ({weight} {size}pt) were skipped")

    items.sort(key=lambda it: it[0])
    return items


# ----------------------------------------------------------------- assembly

def _assemble(items: list[tuple], chart: Chart) -> None:
    current: Section | None = chart.sections[-1] if chart.sections else None
    i = 0
    while i < len(items):
        top, kind, payload = items[i]
        if kind == "header":
            code, name = payload
            current = Section(code=code, name=name, label=_label(name), kind=_kind(name))
            chart.sections.append(current)
            i += 1
            continue
        if current is None:
            current = Section(code="", name="", label="Untitled", kind="section")
            chart.sections.append(current)
            chart.warnings.append("content found before the first section header")
        if kind == "note":
            current.notes.append(payload)
        elif kind == "chords":
            lyric = None
            if i + 1 < len(items) and items[i + 1][1] == "lyrics" and items[i + 1][0] - top <= LYRIC_PAIR_MAX:
                lyric = items[i + 1][2]
                i += 1
            current.lines.append(_merge_line(payload, lyric))
        elif kind == "lyrics":
            current.lines.append(_merge_line([], payload))
        i += 1


def _align_roadmap(chart: Chart) -> None:
    """Tie each section box to its roadmap entry.

    Boxes follow the roadmap in order. An entry with repeats can have one box
    (played n times) or several consecutive boxes (variations), so a box
    whose code matches the previous entry stays with it while repeats remain.
    """
    rm = chart.roadmap
    if not rm:
        return
    boxes = [0] * len(rm)
    j = 0
    last: int | None = None
    for s in chart.sections:
        if last is not None and rm[last].code == s.code and boxes[last] < rm[last].repeats \
                and (j >= len(rm) or rm[j].code != s.code):
            s.roadmap_index = last
            boxes[last] += 1
            continue
        k = next((k for k in range(j, len(rm)) if rm[k].code == s.code), None)
        if k is None:
            chart.warnings.append(f"section {s.label!r} ({s.code}) is not in the roadmap")
            continue
        if k > j:
            skipped = ", ".join(e.code for e in rm[j:k])
            chart.warnings.append(f"roadmap entries without a section box: {skipped}")
        s.roadmap_index = k
        boxes[k] += 1
        last, j = k, k + 1
    if j < len(rm):
        chart.warnings.append("roadmap entries without a section box: " + ", ".join(e.code for e in rm[j:]))


def _check(chart: Chart) -> None:
    bad = sorted({c.chord for s in chart.sections for l in s.lines for c in l.chords
                  if not CHORD_RE.match(c.chord)})
    if bad:
        chart.warnings.append("chords that don't look like chords: " + ", ".join(bad))
    if not chart.title:
        chart.warnings.append("no title found")
    if not chart.sections:
        chart.warnings.append("no sections found - is this the two-column chart layout?")


# --------------------------------------------------------------------- API

def read_pdf(source) -> Chart:
    """Parse a chart PDF from a path, bytes, or a binary file object."""
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    chart = Chart()
    with pdfplumber.open(source) as pdf:
        for n, page in enumerate(pdf.pages):
            where = f"page {n + 1}"
            foot = _footer(page, chart)
            chars = [c for c in page.chars if c["top"] < foot]
            if n == 0:
                body_top = _first_page_header(chars, page.width, chart)
                if not (chart.key or chart.time):
                    # No Key/Time header: some other kind of PDF.
                    return Chart(title=chart.title, warnings=[NOT_A_CHART])
            else:
                body_top = CONT_HEADER_Y
            body = [c for c in chars if c["top"] >= body_top]
            accs = [a for a in _accidentals(page) if body_top <= a["top"] < foot]
            mid = page.width / 2
            for col, keep in (("left", lambda x: x < mid), ("right", lambda x: x >= mid)):
                items = _column_items([c for c in body if keep(c["x0"])],
                                      [a for a in accs if keep(a["x0"])],
                                      chart, f"{where} {col}")
                _assemble(items, chart)
    _align_roadmap(chart)
    _check(chart)
    return chart
