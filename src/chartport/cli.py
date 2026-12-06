"""chartport command line.

    chartport convert CHARTS... [-o DIR] [-f cho|json]   write .cho / .json files
    chartport inspect CHART                              show what was read
    chartport check CHARTS... [--csv FILE]               batch report; lists files to review

CHARTS may be PDF files or folders (searched recursively). Identical files
(e.g. "song.pdf" and "song (1).pdf") are processed once.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

from . import __version__
from .chordpro import roadmap_text, to_chordpro
from .model import Chart
from .pdf import NOT_A_CHART, read_pdf


def _pdfs(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            found += sorted(q for q in p.rglob("*") if q.suffix.lower() == ".pdf")
        elif p.exists():
            found.append(p)
        else:
            print(f"chartport: no such file: {p}", file=sys.stderr)
    seen: dict[str, Path] = {}
    unique = []
    for p in found:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        if h in seen:
            print(f"skip  {p.name}  (same as {seen[h].name})", file=sys.stderr)
            continue
        seen[h] = p
        unique.append(p)
    return unique


def _read(p: Path) -> Chart | None:
    try:
        return read_pdf(p)
    except Exception as e:  # a broken PDF shouldn't stop a batch
        print(f"FAIL  {p.name}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def cmd_convert(a) -> int:
    out = Path(a.output) if a.output else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for p in _pdfs(a.charts):
        chart = _read(p)
        if chart is None:
            failed += 1
            continue
        if chart.warnings == [NOT_A_CHART]:
            print(f"skip  {p.name}  (not a chord chart)", file=sys.stderr)
            continue
        if a.format == "json":
            text, ext = json.dumps(chart.to_dict(), indent=2, ensure_ascii=False) + "\n", ".json"
        else:
            text, ext = to_chordpro(chart, custom_sections=a.custom_sections), ".cho"
        if a.stdout:
            sys.stdout.write(text)
            continue
        dest = (out or p.parent) / (p.stem + ext)
        dest.write_text(text, encoding="utf-8")
        flag = f"  ({len(chart.warnings)} warnings)" if chart.warnings else ""
        print(f"ok    {dest}{flag}")
        if a.verbose:
            for w in chart.warnings:
                print(f"        - {w}")
    return 1 if failed else 0


def cmd_inspect(a) -> int:
    chart = _read(Path(a.chart))
    if chart is None:
        return 1
    print(f"{chart.title} - {chart.artist}")
    print(f"key {chart.key or '?'}   tempo {chart.tempo or '?'}   time {chart.time or '?'}")
    if chart.copyright:
        print(f"(c) {chart.copyright}")
    print(f"roadmap: {roadmap_text(chart) or '(none)'}")
    print()
    for s in chart.sections:
        rm = f"#{s.roadmap_index + 1}" if s.roadmap_index is not None else "--"
        chords = sum(len(l.chords) for l in s.lines)
        notes = f"  [{'; '.join(s.notes)}]" if s.notes else ""
        print(f"  {rm:>4}  {s.code:<4} {s.label:<16} {len(s.lines):>2} lines {chords:>3} chords{notes}")
    if chart.warnings:
        print("\nwarnings:")
        for w in chart.warnings:
            print(f"  - {w}")
    return 0


def cmd_check(a) -> int:
    rows = []
    for p in _pdfs(a.charts):
        chart = _read(p)
        if chart is None:
            rows.append({"file": p.name, "status": "FAIL"})
            continue
        rows.append({
            "file": p.name, "status": "review" if chart.warnings else "ok",
            "title": chart.title, "artist": chart.artist, "key": chart.key,
            "tempo": chart.tempo or "", "time": chart.time,
            "sections": len(chart.sections), "roadmap": roadmap_text(chart),
            "warnings": " | ".join(chart.warnings),
        })
    ok = sum(r["status"] == "ok" for r in rows)
    for r in rows:
        if r["status"] != "ok":
            print(f"{r['status']:<7} {r['file']}")
            for w in (r.get("warnings") or "").split(" | "):
                if w:
                    print(f"          - {w}")
    print(f"\n{ok}/{len(rows)} charts read cleanly", file=sys.stderr)
    if a.csv:
        fields = ["file", "status", "title", "artist", "key", "tempo", "time",
                  "sections", "roadmap", "warnings"]
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    return 0 if ok == len(rows) else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="chartport", description="Convert PDF chord charts to ChordPro.")
    ap.add_argument("--version", action="version", version=f"chartport {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("convert", help="write .cho (or .json) files")
    c.add_argument("charts", nargs="+")
    c.add_argument("-o", "--output", help="output folder (default: next to each PDF)")
    c.add_argument("-f", "--format", choices=["cho", "json"], default="cho")
    c.add_argument("--custom-sections", action="store_true",
                   help="write {start_of_tag} etc. instead of labelled verses")
    c.add_argument("--stdout", action="store_true", help="print instead of writing files")
    c.add_argument("-v", "--verbose", action="store_true", help="list each file's warnings")
    c.set_defaults(func=cmd_convert)

    i = sub.add_parser("inspect", help="show what was read from one chart")
    i.add_argument("chart")
    i.set_defaults(func=cmd_inspect)

    k = sub.add_parser("check", help="read many charts and list the ones to review")
    k.add_argument("charts", nargs="+")
    k.add_argument("--csv", help="also write a CSV report")
    k.set_defaults(func=cmd_check)

    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    raise SystemExit(main())
