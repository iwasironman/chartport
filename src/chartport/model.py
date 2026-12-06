"""The parsed chart: plain dataclasses, JSON-friendly via `Chart.to_dict()`."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class ChordPos:
    """A chord placed in a lyric line: `index` is the character it sits over."""
    chord: str
    index: int


@dataclass
class Line:
    """One line of a section: lyrics with chords, lyrics only, or chords only."""
    lyrics: str = ""
    chords: list[ChordPos] = field(default_factory=list)

    @property
    def chords_only(self) -> bool:
        return not self.lyrics.strip() and bool(self.chords)


@dataclass
class Section:
    code: str            # roadmap badge, e.g. "V1", "C1", "Tg"
    name: str            # as printed, e.g. "VERSE 1"
    label: str           # display / ProPresenter group name, e.g. "Verse 1"
    kind: str            # verse, chorus, bridge, intro, tag, instrumental, ...
    notes: list[str] = field(default_factory=list)   # "Piano in", "Full band", ...
    lines: list[Line] = field(default_factory=list)
    roadmap_index: int | None = None   # which roadmap entry this box belongs to
    key: str = ""        # set when the section modulates away from the song key


@dataclass
class RoadmapEntry:
    code: str
    repeats: int = 1


@dataclass
class Chart:
    title: str = ""
    artist: str = ""
    key: str = ""
    tempo: int | None = None
    time: str = ""
    copyright: str = ""
    recorded_by: str = ""
    source_id: str = ""          # the exporter's song id (mtID), if printed
    ccli: str = ""               # CCLI song number
    writers: list[str] = field(default_factory=list)
    album: str = ""
    roadmap: list[RoadmapEntry] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Chart":
        d = dict(d)
        d["roadmap"] = [RoadmapEntry(**e) for e in d.get("roadmap", [])]
        secs = []
        for s in d.get("sections", []):
            s = dict(s)
            s["lines"] = [Line(lyrics=l.get("lyrics", ""),
                               chords=[ChordPos(**c) for c in l.get("chords", [])])
                          for l in s.get("lines", [])]
            secs.append(Section(**s))
        d["sections"] = secs
        return cls(**d)
