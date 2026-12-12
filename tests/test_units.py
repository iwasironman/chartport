"""Tests on synthetic layout data - no PDFs needed."""
from chartport.chordpro import _line, parse, parse_line, roadmap_text, to_chordpro
from chartport.model import Chart, ChordPos, Line, RoadmapEntry, Section
from chartport.pdf import CHORD_RE, _align_roadmap, _chord_tokens, _kind, _label, _merge_line


def ch(text, x0, width=8.0, size=13.6, top=100.0, **kw):
    return {"text": text, "x0": x0, "x1": x0 + width, "top": top, "size": size, **kw}


def test_chord_tokens_split_on_spaces_and_gaps():
    row = [ch("C", 10), ch("#", 18, 3, accidental=True), ch("m", 21), ch("7", 29, 4, size=10.2),
           ch(" ", 33, 3),
           ch("E", 36), ch("/", 44, 4), ch("G", 48), ch("#", 56, 3, accidental=True),
           # no space char, but a wide gap -> a new chord
           ch("A", 80), ch("2", 88, 4, size=10.2)]
    assert _chord_tokens(row) == [("C#m7", 10), ("E/G#", 36), ("A2", 80)]


def test_merge_line_places_chords_and_joins_split_words():
    # "Comfor" "ter" are separate runs with a gap but no space character.
    lyric = [ch(t, x, 5) for t, x in zip("My Comfor", [0, 6, 12, 18, 24, 30, 36, 42, 48])]
    lyric += [ch(t, x, 5) for t, x in zip("ter", [60, 66, 72])]
    line = _merge_line([("Bb", 18), ("F", 60)], lyric)
    assert line.lyrics == "My Comforter"
    assert _line(line) == "My [Bb]Comfor[F]ter"


def test_chord_past_end_of_lyric():
    lyric = [ch(t, x, 5) for t, x in zip("me ", [0, 6, 12])]
    assert _line(_merge_line([("B/D#", 0), ("C#m7", 30)], lyric)) == "[B/D#]me [C#m7]"


def test_chords_only_line():
    assert _line(Line("", [ChordPos("Cb", 0), ChordPos("Db", 0)])) == "[Cb] [Db]"


def test_label_and_kind():
    assert _label("VERSE 1") == "Verse 1"
    assert _label("PRE-CHORUS") == "Pre-Chorus"
    assert _kind("VERSE 1") == "verse"
    assert _kind("PRE-CHORUS 2") == "pre-chorus"
    assert _kind("TAG") == "tag"


def sec(code):
    return Section(code=code, name=code, label=code, kind="verse")


def test_roadmap_alignment_with_repeated_boxes():
    chart = Chart(roadmap=[RoadmapEntry("V1"), RoadmapEntry("Is", 4), RoadmapEntry("C", 2), RoadmapEntry("V1")],
                  sections=[sec("V1"), sec("Is"), sec("Is"), sec("Is"), sec("C"), sec("C"), sec("V1")])
    _align_roadmap(chart)
    assert [s.roadmap_index for s in chart.sections] == [0, 1, 1, 1, 2, 2, 3]
    assert chart.warnings == []


def test_roadmap_alignment_reports_missing_boxes():
    chart = Chart(roadmap=[RoadmapEntry("V1"), RoadmapEntry("C"), RoadmapEntry("B")],
                  sections=[sec("V1"), sec("B")])
    _align_roadmap(chart)
    assert [s.roadmap_index for s in chart.sections] == [0, 2]
    assert any("C" in w for w in chart.warnings)


def test_chordpro_output():
    chart = Chart(title="Song", key="E", tempo=71, time="4/4",
                  roadmap=[RoadmapEntry("V1"), RoadmapEntry("Tg", 2)],
                  sections=[Section("V1", "VERSE 1", "Verse 1", "verse", ["Piano in"],
                                    [Line("How I long", [ChordPos("E", 6)])]),
                            Section("Tg", "TAG", "Tag", "tag", [], [Line("", [ChordPos("A2", 0)])])])
    out = to_chordpro(chart)
    assert "{tempo: 71}" in out
    assert "{meta: roadmap V1, Tg (x2)}" in out
    assert '{start_of_verse: label="Verse 1" code="V1"}\n{comment: Piano in}\nHow I [E]long\n{end_of_verse}' in out
    assert '{start_of_verse: label="Tag" code="Tg"}' in out
    assert '{start_of_tag: label="Tag" code="Tg"}' in to_chordpro(chart, custom_sections=True)
    assert roadmap_text(chart) == "V1, Tg (x2)"


def test_dict_round_trip():
    chart = Chart(title="Song", roadmap=[RoadmapEntry("C", 2)],
                  sections=[Section("C", "CHORUS", "Chorus", "chorus", [], [Line("la", [ChordPos("G", 0)])])])
    assert Chart.from_dict(chart.to_dict()) == chart


def test_chord_pattern():
    for good in ["C", "C#m7", "Bbmaj7sus2", "E/G#", "C6/9", "D6/9/A", "Cb5/Eb", "Asus4", "Dm7b5", "G(add9)"]:
        assert CHORD_RE.match(good), good
    for bad in ["Total", "H7", "$1,234.00", "c"]:
        assert not CHORD_RE.match(bad), bad


def test_parse_line():
    line = parse_line("My [Bb]Comfor[F]ter")
    assert line.lyrics == "My Comforter"
    assert [(c.chord, c.index) for c in line.chords] == [("Bb", 3), ("F", 9)]
    assert parse_line("[Cb] [Db]") == Line("", [ChordPos("Cb", 0), ChordPos("Db", 0)])


def test_round_trip_keeps_everything():
    chart = Chart(title="Song", artist="Band", key="E", tempo=71, time="6/8", copyright="2020 Someone",
                  ccli="1234567", writers=["A Writer", "B Writer"], album="Live", recorded_by="Band",
                  source_id="99",
                  roadmap=[RoadmapEntry("V1"), RoadmapEntry("Ta", 2), RoadmapEntry("C")],
                  sections=[Section("V1", "VERSE 1", "Verse 1", "verse", ["Piano in"],
                                    [Line("How I long", [ChordPos("E", 6)])]),
                            Section("Ta", "TURNAROUND", "Turnaround", "turnaround", [],
                                    [Line("", [ChordPos("A2", 0), ChordPos("E", 0)])]),
                            Section("C", "CHORUS", "Chorus", "chorus", [],
                                    [Line("Sing it", [ChordPos("F#", 0)])], key="F#")])
    from chartport.structure import _align_roadmap
    _align_roadmap(chart)
    back = parse(to_chordpro(chart))
    assert back == chart


def test_parse_other_chordpro():
    text = """{t:Amazing}\r
{su:Someone}
{k:D}
{tempo: 81}
{c:Intro (2x)}
[D2][/][/][|]

{c:Verse 1}
A - [D2]mazing [A/D]grace

{soc}
{c:Chorus 1}
[G] Amazing
{eoc}
{define: D2 base-fret 1 frets x x 0 2 3 0}
"""
    c = parse(text)
    assert (c.title, c.key, c.tempo) == ("Amazing", "D", 81)
    assert [s.label for s in c.sections] == ["Intro (2x)", "Verse 1", "Chorus"]
    assert c.sections[1].kind == "verse" and c.sections[1].code == "V1"
    assert c.sections[2].notes == ["Chorus 1"]
    assert [ch.chord for ch in c.sections[0].lines[0].chords] == ["D2", "/", "/", "|"]


def test_section_key_and_song_key():
    c = parse("{key: D}\n{start_of_verse: label=\"Verse\"}\n{key: E}\n[E]la\n{end_of_verse}\n")
    assert c.key == "D" and c.sections[0].key == "E"


def _cho(roadmap, boxes):
    return "\n".join([f"{{title: T}}", f"{{meta: roadmap {roadmap}}}"] +
                     [f'{{start_of_verse: label="{label}" code="{code}"}}\nla\n{{end_of_verse}}' for label, code in boxes])


def test_roadmap_shorthand_names_the_numbered_boxes():
    # Roadmap "Pr" and "T"; boxes "Pre Chorus 1/2" (Pc1, Pc2) and "Tag 1/2": matched in box order.
    c = parse(_cho("V1, Pr, C, V2, Pr, C, T, T, T",
                   [("Verse 1", "V1"), ("Pre Chorus 1", "Pc1"), ("Chorus", "C"), ("Verse 2", "V2"),
                    ("Pre Chorus 2", "Pc2"), ("Chorus", "C"), ("Tag 1", "Tg1"), ("Tag 2", "Tg2"), ("Tag 1", "Tg1")]))
    assert roadmap_text(c) == "V1, Pc1, C, V2, Pc2, C, Tg1, Tg2, Tg1" and c.warnings == []


def test_roadmap_shorthand_reuses_boxes_when_there_are_more_entries():
    c = parse(_cho("Pr, C, Pr, C, Pr", [("Pre Chorus 1", "Pc1"), ("Chorus", "C"), ("Pre Chorus 2", "Pc2")]))
    assert roadmap_text(c) == "Pc1, C, Pc2, C, Pc1"


def test_unknown_roadmap_codes_still_warn():
    c = parse(_cho("V1, Zz", [("Verse 1", "V1")]))
    assert any("Zz" in w for w in c.warnings)
