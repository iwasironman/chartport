# chartport

Convert exported PDF chord charts to [ChordPro](https://www.chordpro.org/), keeping
the arrangement: section names, the roadmap with repeat counts, and performance
notes ("Piano in", "Build last bar").

It reads the two-column "roadmap" chart layout (HTML rendered to PDF by
wkhtmltopdf) used by MultiTracks.com chart exports. Only convert charts you are
licensed to use.

It is built to be used two ways:

* **CLI** for batch conversion and checking.
* **Library** for a web app (e.g. a church practice/service-planning site):
  `read_pdf()` takes a path, bytes or an uploaded file object and returns a
  `Chart` with structured data and a list of warnings to show for review.

## Install

```
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
```

## CLI

```
chartport check ~/Downloads/charts            # read everything, list files that need review
chartport check ~/Downloads/charts --csv report.csv
chartport convert ~/Downloads/charts -o cho/  # write .cho files
chartport convert song.pdf -f json --stdout   # structured data
chartport inspect song.pdf                    # what was read: sections, roadmap, notes, warnings
```

Folders are searched recursively; identical files (`song.pdf`, `song (1).pdf`)
are processed once. Other PDFs in the folder are reported as "not a chord chart"
and skipped.

## Library

```python
from chartport import parse, read_pdf, to_chordpro

chart = read_pdf(upload.read())
chart.title, chart.key, chart.tempo, chart.time
chart.roadmap        # [RoadmapEntry(code="V1", repeats=1), RoadmapEntry("C2", 2), ...]
chart.sections       # [Section(code="V1", label="Verse 1", kind="verse", notes=[...], lines=[...],
                     #          roadmap_index=0), ...]
chart.warnings       # [] when it read cleanly
to_chordpro(chart)   # ChordPro text
parse(text)          # ChordPro back into a Chart (round-trips to_chordpro exactly)
chart.to_dict()      # JSON-ready; Chart.from_dict() reverses it
```

`Section.label` is the printed section name in title case ("Verse 1",
"Turnaround"), which matches the ProPresenter group name when the lyrics are
imported from the same chart. `roadmap_index` ties each section box to its
roadmap entry, so the arrangement order and repeat counts are available for
building setlists and bar maps.

## PraiseCharts ChordPro

PraiseCharts sells charts as ChordPro in its own dialect. `praisecharts.parse()`
reads it into the same `Chart`: metadata from its `{d_...}` directives (tempo,
time, CCLI number, writers, album), repeated names removed, sections from
`{c:Label}` lines, a roadmap built from the document order (a label with no
lines repeats an earlier section; "(2x)" is a repeat count), split syllables
("A - [D2]mazing") joined and listed in `warnings` for checking.

```python
from chartport import praisecharts
if praisecharts.is_praisecharts(text):
    chart = praisecharts.parse(text)
```

## ChordPro output

Each section carries its roadmap code (`code="V1"`) so `parse()` can tie it back
to the roadmap. A section that modulates gets its own `{key: ...}` line.
`parse()` also reads ChordPro from other sources: abbreviations (`{t}`, `{soc}`,
`{c}`), and sections given only as a `{comment}` label followed by lines.

```
{title: ...}
{key: E}
{tempo: 71}
{time: 4/4}
{meta: roadmap V1, C1, Ta, V2, C1, Vp, V3 (x2), Tg, Vp, C2 (x2), Tg (x2), O, E}

{start_of_verse: label="Verse 1" code="V1"}
{comment: Piano in}
How I [E]long
...
{end_of_verse}
```

Verses, choruses and bridges use their own environments. Other sections
(tag, turnaround, instrumental, vamp, ...) are labelled verses so every
ChordPro reader accepts them; `--custom-sections` writes `{start_of_tag}`
etc. instead.

Chords sit exactly where the PDF puts them. The exporter aligns a chord with
the vowel it lands on, so you will see `To br[Esus4]eathe` rather than
`To [Esus4]breathe`; both render the same way.

## How it reads the PDF

Text comes from the PDF's text layer, classified by font, size and colour
(chords, superscript extensions, lyrics, notes, section badges). Two things
need special handling:

* **Sharps and flats are drawn as vector shapes, not text.** They are found
  among the page's curves by size and told apart by shape: a flat is narrower
  than a sharp.
* **Words split around a chord** ("Comfor" "ter") are separate runs with no
  space between them, so only real space characters count as spaces.

Anything unexpected (unknown font styles, accidentals outside a chord row,
sections missing from the roadmap, chords that don't parse) is reported in
`chart.warnings` instead of being silently dropped.

## Tests

```
pytest                                   # unit tests, no PDFs needed
CHARTPORT_SAMPLES=~/Downloads pytest     # also check every exported chart in a folder
```

Chart PDFs are copyrighted, so none are included in the repo.

## License

MIT
