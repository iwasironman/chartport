"""Section names and roadmap alignment, shared by the PDF and ChordPro readers."""
from __future__ import annotations

import re

from .model import Chart


def _label(name: str) -> str:
    """'VERSE 1' -> 'Verse 1', 'PRE-CHORUS' -> 'Pre-Chorus'."""
    return re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), name.strip())


def _kind(name: str) -> str:
    base = re.sub(r"[\s\d]+[a-z]?$", "", name.strip().lower()).strip()
    return re.sub(r"\s+", "-", base) or "section"


# Roadmap shorthand some charts use for a kind of section whose boxes carry their own numbered codes
# ("Pr" in the roadmap, "Pc1", "Pc2" on the boxes).
ROADMAP_KINDS = {"pr": "pre-chorus", "pc": "pre-chorus", "p": "pre-chorus", "t": "tag", "tg": "tag"}


def _resolve_shorthand(chart: Chart) -> None:
    """Rename roadmap entries that name no box ("Pr", "T") to the boxes of that kind, in the order the
    boxes appear: the first "Pr" becomes "Pc1", the next "Pc2", and so on. With more entries than
    boxes, the boxes are used again in turn."""
    rm = chart.roadmap
    shown = {s.code for s in chart.sections}
    for short in {e.code for e in rm if e.code not in shown}:
        kind = ROADMAP_KINDS.get(short.lower())
        if not kind:
            continue
        named = {e.code for e in rm}
        boxes = [s.code for s in chart.sections if s.kind == kind and s.code not in named]
        if not boxes:
            continue
        n = 0
        for e in rm:
            if e.code == short:
                e.code = boxes[n % len(boxes)]
                n += 1


def _align_roadmap(chart: Chart) -> None:
    """Tie each section box to its roadmap entry.

    Boxes follow the roadmap in order. An entry with repeats can have one box
    (played n times) or several consecutive boxes (variations), so a box
    whose code matches the previous entry stays with it while repeats remain.
    """
    rm = chart.roadmap
    if not rm:
        return
    _resolve_shorthand(chart)
    # A roadmap entry repeating a section shown earlier needs no box of its own.
    shown = {s.code for s in chart.sections}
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
            missing = [e.code for e in rm[j:k] if e.code not in shown]
            if missing:
                chart.warnings.append(f"roadmap entries without a section box: {', '.join(missing)}")
        s.roadmap_index = k
        boxes[k] += 1
        last, j = k, k + 1
    missing = [e.code for e in rm[j:] if e.code not in shown]
    if missing:
        chart.warnings.append("roadmap entries without a section box: " + ", ".join(missing))
