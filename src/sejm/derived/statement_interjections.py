"""Transcriber's notes in parentheses inside the text of plenary turns -> interjections.

The stenographers put into the text of a turn, in parentheses, everything that is not the
speaker's own words:

- verbal interjections - "(Poseł Anna Nowak: Wstyd!)", "(Głos z sali: Jak zawsze.)",
  "(Część posłów skanduje: Konstytucja!)": a speaker label, a colon, what was said; also a
  recording a speaker plays - "(Poseł Anna Nowak odtwarza nagranie z telefonu: ...)";
- reactions of the chamber - "(Oklaski)", "(Dzwonek)", "(Gwar na sali, dzwonek)",
  "(Część posłów wstaje, długotrwałe oklaski)": comma-separated, each part a known reaction;
- procedural notes - "(Przewodnictwo w obradach obejmuje wicemarszałek Sejmu X)",
  "(Wicemarszałek wyłącza mikrofon, poseł przemawia przy wyłączonym mikrofonie)",
  "(Przerwa w posiedzeniu od godz. 10 min 39 do godz. 10 min 49)".

The speakers use parentheses too - "(druki nr 422 i 469)", "(Warmia)", "(...)" - so a note is
only taken when it is one of the three: a label-like speaker before the first colon, every
part a known reaction, or a known procedural opening. Everything else stays speech.

Notes may nest ("(Poseł X: Pan (...) kłamie)"): the outermost balanced parentheses are one
note. A note never spans paragraphs, so parentheses are matched within a paragraph, and one
left unclosed ("... Dziękuję bardzo. (Oklaski") ends with the paragraph.

A note is tried as verbal first (speaker before a colon), then procedural (known opening,
one tag), then as a reaction (every part known); a note that is none of these but starts with
the room or a group ("(Posłowie składają gratulacje ...)", "(Część posłów skanduje! ...)")
is a reaction tagged by what it mentions, "other" if nothing.
"""

import re
from dataclasses import dataclass, field

from sejm.derived.statement_speakers import (
    SpeakerInfo,
    is_label_like,
    parse_speaker_label,
)

INTERJECTION_KINDS = ("verbal", "reaction", "procedural")

# Reaction tags, matched against each comma-separated part of a note (lowercased).
_REACTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\boklaski\b"), "applause"),
    (re.compile(r"\bdzwonek\b"), "bell"),
    (re.compile(r"\bgwar\b"), "noise"),
    (re.compile(r"\bporuszenie\b"), "commotion"),
    (re.compile(r"\bwesołość\b"), "laughter"),
    (re.compile(r"\bwypowied(?:ź|zi) poza mikrofonem\b"), "off_microphone"),
    (re.compile(r"\buderza(?:ją)? w pulpity\b"), "desk_banging"),
    (re.compile(r"\bwsta(?:je|ją)\b"), "standing"),
    (re.compile(r"\bchwila ciszy\b"), "silence"),
    (re.compile(r"\bwychodz\w* z sali\b"), "walkout"),
    (re.compile(r"\b(?:skand|śpiew)\w*"), "chanting"),
]
# Procedural notes, matched against the whole note (lowercased): one tag per note.
_MARSHAL = r"^(?:wice)?marszałek(?: senior)?"
_PROCEDURES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^przewodnictwo w obradach obejmuje\b"), "chair_change"),
    (re.compile(r"^na posiedzeniu przewodnicz"), "chair_info"),
    (re.compile(rf"{_MARSHAL} wyłącza mikrofon\b"), "microphone_off"),
    (re.compile(rf"{_MARSHAL} włącza mikrofon\b"), "microphone_on"),
    (re.compile(rf"{_MARSHAL} .*uderza laską"), "gavel"),
    (re.compile(r"^(?:przerwa w posiedzeniu|chwila przerwy)\b"), "break"),
    (re.compile(r"^wznowienie posiedzenia\b"), "resumption"),
    (re.compile(r"^początek posiedzenia\b"), "opening"),
    (re.compile(r"^koniec posiedzenia\b"), "closing"),
    (re.compile(r"^orkiestra\b|\bhymn\w*\b"), "ceremony"),
    (re.compile(r"^sekretarz poseł odczytuje\b"), "roll_call"),
    (re.compile(r"^prezentacja\b"), "presentation"),
]
# The room, the gallery, a group of deputies - as a verbal note's speaker (whole prefix) or
# as the subject of any other note (start).
_ROOM = re.compile(r"^(?:Gło(?:s|sy)|Glos)(?: z (?:sali|galerii))?$")
_GROUP = re.compile(r"^(?:Posłowie|(?:Część|Cześć) posłów|Zebrani)\b")
# A verbal note's speaker: capitalised, short, no sentence punctuation.
_SPEAKER_PREFIX = re.compile(r"^[A-ZĄĆĘŁŃÓŚŹŻ][^.!?;()]{1,150}$")
# "(Poseł Anna Nowak odtwarza nagranie z telefonu: ...)" - a recording played by the speaker:
# the action is cut off the label, the note tagged "recording". The speaker may be unnamed
# ("Poseł odtwarza nagranie z telefonu komórkowego").
_PLAYBACK = re.compile(r"\s+odtwarza nagranie\b.*$")
_UNNAMED_DEPUTY = re.compile(r"^Pos(?:eł|łanka)$")


@dataclass(frozen=True)
class Interjection:
    char_offset: int  # of the opening parenthesis, in the turn text
    note_text: str  # without the parentheses
    kind: str
    event_types: list[str] = field(default_factory=list)
    speaker: SpeakerInfo | None = None
    content: str | None = None


def _note_spans(text: str) -> list[tuple[int, int, int]]:
    """(start, end, inner end) of every outermost pair of parentheses within a paragraph.
    end is exclusive; inner end is where the note's text stops - before the ')', or at the
    end of the paragraph for a note left unclosed."""
    spans = []
    depth = 0
    start = 0
    for i, ch in enumerate(text + "\n"):
        if ch == "(":
            if depth == 0:
                start = i
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
            if depth == 0:
                spans.append((start, i + 1, i))
        elif ch == "\n" and depth:
            spans.append((start, i, i))
            depth = 0
    return spans


def _tags(text: str) -> list[str]:
    return [tag for pattern, tag in _REACTIONS if pattern.search(text)]


def _reaction_tags(lowered: str) -> list[str] | None:
    """Tags of a note whose every comma-separated part is a known reaction, else None."""
    tags: list[str] = []
    for part in lowered.split(","):
        if not (part_tags := _tags(part)):
            return None
        tags.extend(t for t in part_tags if t not in tags)
    return tags


def _verbal(note: str, char_offset: int) -> Interjection | None:
    prefix, colon, content = note.partition(":")
    prefix = prefix.strip()
    if not colon or not _SPEAKER_PREFIX.match(prefix):
        return None
    tags = ["chanting"] if "chanting" in _tags(prefix.lower()) else []
    if playback := _PLAYBACK.search(prefix):
        prefix = prefix[: playback.start()]
        tags.append("recording")
    if _ROOM.match(prefix) or _GROUP.match(prefix):
        speaker = SpeakerInfo(prefix, "audience")
    elif playback and _UNNAMED_DEPUTY.match(prefix):
        speaker = SpeakerInfo(prefix, "deputy")
    else:
        speaker = parse_speaker_label(prefix)
        # An unknown speaker has to read like a label ("Przedstawiciel Komitetu ... Anna
        # Nowak"), so speech like "(Konstytucja mówi: ...)" stays speech.
        if speaker.speaker_type == "other" and not is_label_like(prefix):
            return None
    return Interjection(
        char_offset,
        note,
        "verbal",
        tags,
        speaker=speaker,
        content=content.strip() or None,
    )


def classify_note(note: str, char_offset: int = 0) -> Interjection | None:
    """A note (text inside the parentheses) as an interjection, None if it is speech."""
    note = note.strip()
    if not note:
        return None
    if verbal := _verbal(note, char_offset):
        return verbal
    lowered = note.lower()
    for pattern, tag in _PROCEDURES:
        if pattern.search(lowered):
            # "(Wicemarszałek wyłącza mikrofon, poseł przemawia ...)" - one note, one tag.
            return Interjection(char_offset, note, "procedural", [tag])
    if (tags := _reaction_tags(lowered)) is not None:
        return Interjection(char_offset, note, "reaction", tags)
    if _GROUP.match(note):
        return Interjection(char_offset, note, "reaction", _tags(lowered) or ["other"])
    return None


def extract_interjections(text: str | None) -> tuple[list[Interjection], str | None]:
    """Interjections of a turn text and the speech left without them (lines that held
    nothing but notes dropped, spaces tidied)."""
    if not text:
        return [], None
    found: list[Interjection] = []
    pieces: list[str] = []
    last = 0
    for start, end, inner_end in _note_spans(text):
        interjection = classify_note(text[start + 1 : inner_end], start)
        if interjection is None:
            continue
        found.append(interjection)
        pieces.append(text[last:start])
        last = end
    pieces.append(text[last:])
    lines = (
        re.sub(r"[^\S\n]+([.,;:!?])", r"\1", " ".join(line.split()))
        for line in "".join(pieces).split("\n")
    )
    speech = "\n".join(line for line in lines if line) or None
    return found, speech
