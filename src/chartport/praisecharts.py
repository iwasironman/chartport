"""Read PraiseCharts' ChordPro dialect into a `Chart`.

PraiseCharts exports ChordPro with its own conventions:

* metadata in custom directives: {d_tempo}, {d_time}, {d_ccli}, {d_author},
  {d_album}, {d_artist}, {su}, and the copyright in an {f} footer;
* artist and writer lists that repeat every name ("A / A / B / B");
* sections given as {c:Label} followed by lines; choruses wrapped in
  {soc}/{eoc} with the label as the first comment inside;
* no roadmap: the play order is the document order, a label with no lines
  under it ("{c:Intro}") repeats an earlier section, and "(2x)" in a label
  is a repeat count;
* split syllables ("A - [D2]mazing") and runs of spaces in lyrics.

`parse()` turns that into the same `Chart` the PDF reader produces, with a
roadmap built from the document order. Each syllable it joins is listed in
`chart.warnings` so a person can check it.
"""
from __future__ import annotations

import re

from . import chordpro
from .model import Chart, RoadmapEntry
from .structure import _align_roadmap, _kind

DIRECTIVE = re.compile(r"^\{\s*([A-Za-z_][\w-]*)\s*(?::\s*(.*?))?\s*\}\s*$")
REPEAT_LABEL = re.compile(r"^(.*?)\s*\((\d+)\s*x\)\s*$|^(.*?)\s*\(x\s*(\d+)\)\s*$", re.I)
# "A - [D2]mazing", "re - [G/D]lieved", "a - [D]maz - [A]ing"
SPLIT_SYLLABLE = re.compile(r"(\w+) +- +((?:\[[^\]]*\])*)(?=\w)")
COPYRIGHT = re.compile(r"^(.*?)\s*\.?\s*CCLI Song No", re.I)


def is_praisecharts(text: str) -> bool:
    """True if the text looks like a PraiseCharts ChordPro export."""
    return bool(re.search(r"^\{d_(tempo|time|ccli|author|artist|album|ok)\s*:", text, re.M)) \
        or "PraiseCharts" in text[:2000]


def _names(value: str) -> list[str]:
    """'A / A / B / Arr. C' -> ['A', 'B', 'Arr. C'] (order kept, repeats dropped)."""
    out: list[str] = []
    for part in (p.strip() for p in value.split("/")):
        if part and part not in out:
            out.append(part)
    return out


def _split_label(label: str) -> tuple[str, int]:
    """'Intro (2x)' -> ('Intro', 2)."""
    m = REPEAT_LABEL.match(label.strip())
    if not m:
        return label.strip(), 1
    base = m.group(1) if m.group(1) is not None else m.group(3)
    count = m.group(2) or m.group(4)
    return base.strip(), int(count)


def _join_syllables(line: str, joined: list[str]) -> str:
    def fix(m: re.Match) -> str:
        nxt = re.match(r"\w+", line[m.end():])
        joined.append(f"{m.group(1)}-{nxt.group(0) if nxt else ''}")
        return m.group(1) + m.group(2)
    return SPLIT_SYLLABLE.sub(fix, line)


def _standardise(text: str) -> tuple[str, Chart, list[str]]:
    """Rewrite PraiseCharts ChordPro as standard ChordPro with explicit sections.

    Returns the text, a Chart holding the metadata, and the joined syllables.
    """
    meta = Chart()
    joined: list[str] = []
    out: list[str] = []
    open_env: str | None = None     # "verse" or "chorus" while a section is open
    chorus_pending = False          # {soc} seen, waiting for its label

    def close():
        nonlocal open_env
        if open_env:
            out.append(f"{{end_of_{open_env}}}")
            open_env = None

    def open_section(env: str, label: str):
        nonlocal open_env
        close()
        out.append(f'{{start_of_{env}: label="{label.replace(chr(34), chr(39))}"}}')
        open_env = env

    for raw in text.splitlines():
        line = raw.strip()
        m = DIRECTIVE.match(line) if line.startswith("{") else None
        if m:
            name, value = m.group(1).lower(), (m.group(2) or "").strip()
            if name in ("soc", "start_of_chorus"):
                close()
                chorus_pending = True
            elif name in ("eoc", "end_of_chorus"):
                if chorus_pending:
                    open_section("chorus", "Chorus")
                    chorus_pending = False
                close()
            elif name in ("c", "comment", "ci", "cb", "comment_italic", "comment_box"):
                if chorus_pending:
                    open_section("chorus", value)
                    chorus_pending = False
                elif open_env == "chorus":
                    out.append(f"{{comment: {value}}}")
                else:
                    open_section("verse", value)
            elif name in ("t", "title"):
                meta.title = meta.title or value
            elif name in ("k", "key"):
                if open_env:
                    out.append(f"{{key: {value}}}")
                else:
                    meta.key = meta.key or value
            elif name in ("d_tempo", "tempo"):
                if value.isdigit():
                    meta.tempo = int(value)
            elif name in ("d_time", "time"):
                meta.time = value
            elif name in ("d_ccli", "ccli"):
                meta.ccli = value
            elif name in ("d_author", "composer", "lyricist"):
                meta.writers += [n for n in _names(value) if n not in meta.writers]
            elif name in ("d_album", "album"):
                meta.album = value
            elif name in ("d_artist", "su", "st", "subtitle", "artist"):
                meta.artist = meta.artist or ", ".join(_names(value))
            elif name in ("f", "footer", "copyright"):
                cm = COPYRIGHT.match(value)
                meta.copyright = (cm.group(1) if cm else value).strip()
            # {define}, {d_ok} and anything else: not needed
            continue

        if not line:
            continue
        if chorus_pending:
            open_section("chorus", "Chorus")
            chorus_pending = False
        if open_env is None:
            open_section("verse", "")
        line = _join_syllables(raw.rstrip(), joined)
        line = re.sub(r" {2,}", " ", line).strip()
        out.append(line)
    close()
    return "\n".join(out) + "\n", meta, joined


def parse(text: str) -> Chart:
    """Read a PraiseCharts ChordPro export into a Chart with a roadmap."""
    body, meta, joined = _standardise(text)
    raw = chordpro.parse(body)

    chart = Chart(title=meta.title, artist=meta.artist, key=meta.key, tempo=meta.tempo, time=meta.time,
                  copyright=meta.copyright, ccli=meta.ccli, writers=meta.writers, album=meta.album)

    # Sections with lines are the chart's boxes; a label with no lines repeats
    # the earlier box with that name. The document order is the roadmap.
    by_label: dict[str, object] = {}
    for s in raw.sections:
        base, repeats = _split_label(s.label)
        if s.lines:
            s.label, s.name, s.kind = base, base.upper(), _kind(base) if base else "verse"
            s.code = chordpro._code_for(s) if base else "V"
            chart.sections.append(s)
            by_label.setdefault(base.lower(), s)
            code = s.code
        else:
            target = by_label.get(base.lower())
            if target is None:
                chart.warnings.append(f"section {s.label!r} has no lines and nothing earlier to repeat")
                continue
            code = target.code
        if chart.roadmap and chart.roadmap[-1].code == code and not s.lines:
            chart.roadmap[-1].repeats += repeats
        else:
            chart.roadmap.append(RoadmapEntry(code, repeats))

    _align_roadmap(chart)
    if joined:
        chart.warnings.append("joined split syllables: " + ", ".join(joined))
    return chart
