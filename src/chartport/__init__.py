"""chartport: convert exported PDF chord charts to ChordPro.

Library use (e.g. from a web app handling uploads):

    from chartport import read_pdf, to_chordpro

    chart = read_pdf(uploaded_bytes)       # path, bytes or binary file object
    if chart.warnings:
        ...                                # show them for review
    cho = to_chordpro(chart)
    data = chart.to_dict()                 # JSON-ready: metadata, roadmap, sections
    again = parse(cho)                     # ChordPro back into a Chart
"""
from .chordpro import parse, roadmap_text, to_chordpro
from .model import Chart, ChordPos, Line, RoadmapEntry, Section
from .pdf import read_pdf

__all__ = ["Chart", "ChordPos", "Line", "RoadmapEntry", "Section",
           "parse", "read_pdf", "roadmap_text", "to_chordpro"]
__version__ = "0.2.0"
