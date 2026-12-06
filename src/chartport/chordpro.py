"""Write a `Chart` as ChordPro, and read ChordPro back into a `Chart`.

`parse(to_chordpro(chart))` gives back the same chart: titles, metadata,
roadmap, sections (label, code, kind, key, notes) and every chord's place in
its lyric. Section codes ("V1", "Pc", "Ta") are written as a `code` attribute
on the section directive because they can't be worked out from the label.

`parse()` also reads ChordPro from elsewhere: common abbreviations ({t}, {soc},
{c}), sections without environments (a {comment} label followed by lines, as
many sites export), and chords or notes outside any section.
"""
from __future__ import annotations

import re

from .model import Chart, ChordPos, Line, RoadmapEntry, Section
from .structure import _align_roadmap, _kind

STANDARD = {"verse", "chorus", "bridge"}


# ------------------------------------------------------------------ writing

def roadmap_text(chart: Chart) -> str:
    """'V1, C1, V3 (x2), Tg' - the arrangement as one line."""
    return ", ".join(e.code + (f" (x{e.repeats})" if e.repeats > 1 else "") for e in chart.roadmap)


def _line(line: Line) -> str:
    if line.chords_only:
        return " ".join(f"[{c.chord}]" for c in line.chords)
    text = line.lyrics
    # Insert from the right so earlier indexes stay valid; chords sharing an
    # index keep their left-to-right order.
    for c in sorted(enumerate(line.chords), key=lambda p: (p[1].index, p[0]), reverse=True):
        pos = c[1]
        i = min(pos.index, len(text))
        pad = " " if i == len(text) and text and not text.endswith(" ") else ""
        text = text[:i] + pad + f"[{pos.chord}]" + text[i:]
    return text


def _env(section: Section, custom: bool) -> str:
    if section.kind in STANDARD:
        return section.kind
    if custom and section.kind.replace("-", "").isalnum():
        return section.kind.replace("-", "")
    return "verse"


def _attr(value: str) -> str:
    return value.replace('"', "'")


def to_chordpro(chart: Chart, custom_sections: bool = False) -> str:
    """Render ChordPro.

    Verses, choruses and bridges use their own environments. Every other
    section (tag, turnaround, instrumental, ...) is a labelled verse by
    default, which every ChordPro reader understands; `custom_sections=True`
    writes `{start_of_tag}` etc. instead, for readers that accept them.
    The label is always the section's printed name ("Turnaround"), which is
    also the ProPresenter group name.
    """
    out: list[str] = []
    meta = [("title", chart.title), ("artist", chart.artist)]
    meta += [("composer", w) for w in chart.writers]
    meta += [("album", chart.album), ("key", chart.key),
             ("tempo", str(chart.tempo) if chart.tempo else ""), ("time", chart.time),
             ("copyright", chart.copyright)]
    out += [f"{{{k}: {v}}}" for k, v in meta if v]
    for name, value in [("ccli", chart.ccli), ("recorded_by", chart.recorded_by),
                        ("source_id", chart.source_id), ("roadmap", roadmap_text(chart))]:
        if value:
            out.append(f"{{meta: {name} {value}}}")

    for s in chart.sections:
        env = _env(s, custom_sections)
        out.append("")
        attrs = f'label="{_attr(s.label)}"'
        if s.code:
            attrs += f' code="{_attr(s.code)}"'
        out.append(f"{{start_of_{env}: {attrs}}}")
        if s.key:
            out.append(f"{{key: {s.key}}}")
        out += [f"{{comment: {n}}}" for n in s.notes]
        out += [_line(l) for l in s.lines]
        out.append(f"{{end_of_{env}}}")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ reading

DIRECTIVE = re.compile(r"^\{\s*([A-Za-z_][\w-]*)\s*(?:[:\s]\s*(.*?))?\s*\}\s*$")
ATTR = re.compile(r'(\w+)\s*=\s*"([^"]*)"')
CHORD = re.compile(r"\[([^\]]*)\]")
REPEATS = re.compile(r"^(.*?)\s*\(x(\d+)\)$")

ALIASES = {
    "t": "title", "st": "subtitle", "su": "subtitle", "k": "key",
    "c": "comment", "ci": "comment", "cb": "comment",
    "comment_italic": "comment", "comment_box": "comment", "highlight": "comment",
    "soc": "start_of_chorus", "eoc": "end_of_chorus",
    "sov": "start_of_verse", "eov": "end_of_verse",
    "sob": "start_of_bridge", "eob": "end_of_bridge",
    "sot": "start_of_tab", "eot": "end_of_tab",
    "sog": "start_of_grid", "eog": "end_of_grid",
}

# Codes as MultiTracks prints them, for sections whose code isn't written.
CODES = {
    "verse": "V", "chorus": "C", "bridge": "B", "intro": "I", "outro": "O", "tag": "Tg",
    "interlude": "It", "vamp": "Vp", "ending": "E", "pre-chorus": "Pc", "refrain": "Rf",
    "turnaround": "Ta", "instrumental": "Is", "breakdown": "Bd", "post-chorus": "Po",
    "solo": "S",
}


def parse_line(text: str) -> Line:
    """'My [Bb]Comfor[F]ter' -> Line('My Comforter', [Bb@3, F@9])."""
    lyrics, chords, pos = [], [], 0
    for m in CHORD.finditer(text):
        lyrics.append(text[pos:m.start()])
        chords.append(ChordPos(m.group(1).strip(), sum(map(len, lyrics))))
        pos = m.end()
    lyrics.append(text[pos:])
    line = Line("".join(lyrics), chords)
    if line.chords_only:
        line = Line("", [ChordPos(c.chord, 0) for c in chords])
    return line


def _code_for(section: Section) -> str:
    base = CODES.get(section.kind) or section.kind[:2].capitalize()
    num = re.search(r"(\d+)\s*$", section.label)
    return base + (num.group(1) if num else "")


def _roadmap(text: str) -> list[RoadmapEntry]:
    out = []
    for part in (p.strip() for p in text.split(",")):
        if not part:
            continue
        m = REPEATS.match(part)
        out.append(RoadmapEntry(m.group(1), int(m.group(2))) if m else RoadmapEntry(part))
    return out


def _section(label: str, env: str, code: str = "") -> Section:
    label = label.strip()
    kind = _kind(label) if label else env
    s = Section(code=code, name=label.upper(), label=label, kind=kind)
    return s


def parse(text: str) -> Chart:
    """Read ChordPro into a `Chart`. Unknown directives are ignored."""
    chart = Chart()
    current: Section | None = None
    implicit = False        # current section came from a {comment} label, not an environment
    in_tab = False

    for raw in text.splitlines():
        line = raw.rstrip()
        m = DIRECTIVE.match(line.strip()) if line.strip().startswith("{") else None
        if m:
            name = ALIASES.get(m.group(1).lower(), m.group(1).lower())
            value = (m.group(2) or "").strip()

            if name.startswith("start_of_"):
                env = name[len("start_of_"):]
                if env in ("tab", "grid"):
                    in_tab = True
                    continue
                attrs = dict(ATTR.findall(value))
                label = attrs.get("label", value if "=" not in value else "") or env.capitalize()
                current = _section(label, env, attrs.get("code", ""))
                chart.sections.append(current)
                implicit = False
            elif name.startswith("end_of_"):
                if name[len("end_of_"):] in ("tab", "grid"):
                    in_tab = False
                    continue
                current, implicit = None, False
            elif name == "comment":
                if current is not None and not (implicit and current.lines):
                    current.notes.append(value)
                else:   # a label for the lines that follow
                    current, implicit = _section(value, "verse"), True
                    chart.sections.append(current)
            elif name == "key":
                if current is not None and not implicit:
                    current.key = value
                elif not chart.key:
                    chart.key = value
            elif name in ("title", "artist", "time", "copyright", "album"):
                if not getattr(chart, name):
                    setattr(chart, name, value)
            elif name == "tempo":
                if value.isdigit():
                    chart.tempo = int(value)
            elif name in ("composer", "lyricist"):
                if value and value not in chart.writers:
                    chart.writers.append(value)
            elif name == "ccli":
                chart.ccli = value
            elif name == "meta":
                key, _, rest = value.partition(" ")
                rest = rest.strip()
                if key == "roadmap":
                    chart.roadmap = _roadmap(rest)
                elif key in ("recorded_by", "source_id", "ccli", "album"):
                    setattr(chart, key, rest)
                elif key in ("composer", "lyricist") and rest not in chart.writers:
                    chart.writers.append(rest)
            continue

        if in_tab:
            continue
        if not line.strip():
            if implicit:
                current, implicit = None, False
            continue
        if current is None:
            current, implicit = _section("", "verse"), True
            chart.sections.append(current)
        current.lines.append(parse_line(line))

    for s in chart.sections:
        if not s.code and s.label:
            s.code = _code_for(s)
    _align_roadmap(chart)
    return chart
