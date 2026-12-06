"""PraiseCharts dialect, on made-up content shaped like a real export."""
from chartport import chordpro, praisecharts, roadmap_text

SAMPLE = """{t:Made Up Song}\r
{su:Some Band / Some Band / Arr. Someone / Arr. Someone}\r
{k:D}\r
{d_tempo:81}\r
{d_ok:D}\r
{d_time:3/4}\r
{d_ccli:1234567}\r
{d_artist:Some Band / Some Band / Arr. Someone / Arr. Someone}\r
{d_author:Ann Writer / Ann Writer / Bob Writer / Bob Writer}\r
{d_album:Volume One}\r
{f:©2020 Example Publishing, Inc.. CCLI Song No. 1234567. Unauthorized distribution is prohibited. }\r

{c:Intro (2x)}
[D2][/][/][|][A/D][/][/][|]

{c:Verse 1}
Hel - [D2]lo the  [A/D]morning
And [G/D]all is  re - [A/D]stored

{c:Intro}

{soc}
{c:Chorus 1}
[G] Sing it [D/F#]out
{eoc}

{c:Intro}
{c:Interlude}
[E2][/][/][|]

{c:Tag}
[E]We are a - [D]maz - [A]ing
{define: D2 base-fret 1 frets x x 0 2 3 0}
"""


def test_detects_praisecharts():
    assert praisecharts.is_praisecharts(SAMPLE)
    assert not praisecharts.is_praisecharts("{title: X}\n{start_of_verse}\n[C]la\n{end_of_verse}\n")


def test_metadata():
    c = praisecharts.parse(SAMPLE)
    assert (c.title, c.key, c.tempo, c.time, c.ccli, c.album) == ("Made Up Song", "D", 81, "3/4", "1234567", "Volume One")
    assert c.artist == "Some Band, Arr. Someone"
    assert c.writers == ["Ann Writer", "Bob Writer"]
    assert c.copyright == "©2020 Example Publishing, Inc."


def test_sections_and_roadmap_from_document_order():
    c = praisecharts.parse(SAMPLE)
    assert [(s.code, s.label, s.kind) for s in c.sections] == [
        ("I", "Intro", "intro"), ("V1", "Verse 1", "verse"), ("C1", "Chorus 1", "chorus"),
        ("It", "Interlude", "interlude"), ("Tg", "Tag", "tag")]
    assert roadmap_text(c) == "I (x2), V1, I, C1, I, It, Tg"
    assert [s.roadmap_index for s in c.sections] == [0, 1, 3, 5, 6]


def test_lyrics_are_cleaned_and_joins_reported():
    c = praisecharts.parse(SAMPLE)
    verse = c.sections[1]
    assert chordpro._line(verse.lines[0]) == "Hel[D2]lo the [A/D]morning"
    assert chordpro._line(verse.lines[1]) == "And [G/D]all is re[A/D]stored"
    assert chordpro._line(c.sections[4].lines[0]) == "[E]We are a[D]maz[A]ing"
    assert any(w.startswith("joined split syllables: Hel-lo, re-stored") for w in c.warnings)


def test_rhythm_marks_are_kept():
    intro = praisecharts.parse(SAMPLE).sections[0]
    assert [ch.chord for ch in intro.lines[0].chords] == ["D2", "/", "/", "|", "A/D", "/", "/", "|"]


def test_round_trips_through_standard_chordpro():
    c = praisecharts.parse(SAMPLE)
    text = chordpro.to_chordpro(c)
    assert chordpro.to_chordpro(chordpro.parse(text)) == text
    back = chordpro.parse(text)
    assert (back.ccli, back.writers, back.album, roadmap_text(back)) == (c.ccli, c.writers, c.album, roadmap_text(c))


def test_label_without_anything_to_repeat_is_reported():
    c = praisecharts.parse("{t:X}\n{c:Bridge}\n\n{c:Verse 1}\n[C]la\n")
    assert any("Bridge" in w for w in c.warnings)
    assert roadmap_text(c) == "V1"
