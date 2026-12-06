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
