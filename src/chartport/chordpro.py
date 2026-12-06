"""Write a `Chart` as ChordPro."""
from __future__ import annotations

from .model import Chart, Line, Section

STANDARD = {"verse", "chorus", "bridge"}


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
    meta = [("title", chart.title), ("artist", chart.artist), ("key", chart.key),
            ("tempo", str(chart.tempo) if chart.tempo else ""), ("time", chart.time),
            ("copyright", chart.copyright)]
    out += [f"{{{k}: {v}}}" for k, v in meta if v]
    if chart.recorded_by:
        out.append(f"{{meta: recorded_by {chart.recorded_by}}}")
    if chart.source_id:
        out.append(f"{{meta: source_id {chart.source_id}}}")
    if chart.roadmap:
        out.append(f"{{meta: roadmap {roadmap_text(chart)}}}")

    for s in chart.sections:
        env = _env(s, custom_sections)
        out.append("")
        label = s.label.replace('"', "'")
        out.append(f'{{start_of_{env}: label="{label}"}}')
        out += [f"{{comment: {n}}}" for n in s.notes]
        out += [_line(l) for l in s.lines]
        out.append(f"{{end_of_{env}}}")
    return "\n".join(out) + "\n"
