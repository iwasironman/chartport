"""Checks against real chart PDFs, which can't live in the repo (copyright).

Point CHARTPORT_SAMPLES at a folder of exported charts to run these:

    CHARTPORT_SAMPLES=~/Downloads pytest
"""
import os
import re
from pathlib import Path

import pytest

from functools import cache

from chartport import parse, read_pdf as _read_pdf, to_chordpro

from chartport.pdf import CHORD_RE

# Exported charts are named "Song-Artist-Album.<Key>.<n>.pdf"; skip other PDFs.
CHART_NAME = re.compile(r"\.[A-G][#b]?m?\.\d+( \(\d+\))?\.pdf$")

SAMPLES = Path(os.environ.get("CHARTPORT_SAMPLES", "")).expanduser()
PDFS = sorted(p for p in SAMPLES.glob("*.pdf") if CHART_NAME.search(p.name)) if os.environ.get("CHARTPORT_SAMPLES") else []

# Charts whose own content is inconsistent (not parser bugs).
KNOWN_CHART_ISSUES = {
    # The roadmap strip lists boxes the chart body doesn't have.
    "Light Of The World-Lauren Daigle-Light of the World",
}

read_pdf = cache(_read_pdf)

pytestmark = pytest.mark.skipif(not PDFS, reason="set CHARTPORT_SAMPLES to a folder of chart PDFs")


@pytest.mark.parametrize("pdf", PDFS, ids=[p.name for p in PDFS])
def test_sample_reads_cleanly(pdf):
    chart = read_pdf(pdf)
    assert chart.title and chart.key and chart.time
    assert chart.sections
    known_issue = any(pdf.name.startswith(k) for k in KNOWN_CHART_ISSUES)
    if not known_issue:
        assert chart.warnings == []
    for s in chart.sections:
        assert s.label and s.code
        for line in s.lines:
            for c in line.chords:
                assert CHORD_RE.match(c.chord), c.chord
    if chart.roadmap and not known_issue:
        assert all(s.roadmap_index is not None for s in chart.sections)
    assert to_chordpro(chart).startswith("{title:")


@pytest.mark.parametrize("pdf", PDFS[:1], ids=[p.name for p in PDFS[:1]])
def test_bytes_input_matches_path_input(pdf):
    assert read_pdf(pdf.read_bytes()) == read_pdf(pdf)


@pytest.mark.parametrize("pdf", PDFS, ids=[p.name for p in PDFS])
def test_chordpro_round_trip(pdf):
    chart = read_pdf(pdf)
    text = to_chordpro(chart)
    back = parse(text)
    assert to_chordpro(back) == text
    assert [(s.code, s.label, s.kind, s.notes, s.roadmap_index) for s in back.sections] == \
           [(s.code, s.label, s.kind, s.notes, s.roadmap_index) for s in chart.sections]
    assert [[c.chord for l in s.lines for c in l.chords] for s in back.sections] == \
           [[c.chord for l in s.lines for c in l.chords] for s in chart.sections]
    assert (back.title, back.artist, back.key, back.tempo, back.time, back.roadmap, back.warnings) == \
           (chart.title, chart.artist, chart.key, chart.tempo, chart.time, chart.roadmap, chart.warnings)
