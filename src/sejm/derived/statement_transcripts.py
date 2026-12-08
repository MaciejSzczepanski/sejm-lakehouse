"""Sejm sitting statements (HTML from the Sejm API) -> agenda item and speaker utterances.

A statement (term{N}/proceedings/{sitting}/{date}/transcripts/{num}) is

    <h1>10. kadencja, 15. posiedzenie, 2. dzień (12-07-2024)</h1>
    <h2 class="punkt">11. punkt porządku dziennego:</h2>
    <p class="punkt-tytul">Pytania w sprawach bieżących.</p>
    <h2 class="mowca">Poseł Joanna Borowiak:</h2>
    <p>    Bardzo dziękuję.</p>
    <p>    (Przewodnictwo w obradach obejmuje wicemarszałek Sejmu Monika Wielichowska)</p>
    <p>    Wicemarszałek Monika Wielichowska:</p>
    <p>    Dziękuję bardzo.</p>
    <p>    Poseł Joanna Borowiak:</p>
    <p>    Mam ostatnie pytanie: ...</p>
    <br><a class="przebieg" href="0#043">Przebieg posiedzenia</a>

The <h2 class="mowca"> opens the statement speaker's turn. Short turns of others - mostly
the presiding marshal - are woven in as plain paragraphs holding only a label with a colon,
and the statement speaker comes back the same way. Such a paragraph is told apart from a
sentence ending with a colon ("Informuję, że dziś odbędą się posiedzenia Komisji:") by its
label: either one published as a heading on the same sitting day, or one that classifies as a
deputy, the Sejm presidium or a member of the government and reads like a label (ends with a
capitalised name, no '!' or '?').

Statement 0 of a day is the record of the presiding officers: their turns are
<p class="marsz">Wicemarszałek X:</p>, <p class="mowca-link"><a name="003" ...> marks where
statement 3 goes (its text is in that statement) and "Teksty wystąpień niewygłoszonych:" heads
a list of links to unspoken texts, closing an agenda item, up to the next turn. The numbers of the statements linked after a turn are kept
with it (statement_links) - the presiding officer's turn before a link is the one who gave
the floor; links to unspoken texts are not kept. A link is followed by the next turn's label,
now and then by a stage note ("(Przerwa w posiedzeniu ...)"), which stays with the turn
before, like the other notes in parentheses. Everything before the first turn
("(Wznowienie posiedzenia o godz. 9 min 10)") is the header.

The agenda heading is "22. punkt porządku dziennego:", "22. i 23. punkt ..." or
"22., 23. i 24. punkt ..."; statements of "Oświadczenia." have the title only.

Paragraph lines are hard-wrapped at ~78 characters: the text of a paragraph is joined into
one line, paragraphs are separated by newlines.

Speaker labels are read by statement_speakers; transcriber's notes in the text of a turn
("(Oklaski)", "(Głos z sali: ...)") are taken out as interjections by statement_interjections:
the turn keeps them in `text` and drops them from `speech_text`.
"""

import re
from dataclasses import asdict, dataclass

import polars as pl
from bs4 import BeautifulSoup, Tag

from sejm.derived.statement_interjections import extract_interjections
from sejm.derived.statement_speakers import (
    UNSPOKEN,
    is_known_speaker_label,
    parse_speaker_label,
)

KEY_COLUMNS = ("term", "sitting", "date", "num")

TRANSCRIPT_SCHEMA = pl.Schema(
    {
        "term": pl.Int64,
        "sitting": pl.Int64,
        "date": pl.Date,
        "num": pl.Int64,
        "agenda_items": pl.List(pl.Int64),
        "agenda_title": pl.String,
        "speaker_label": pl.String,
        "header_text": pl.String,
        "utterances_count": pl.Int32,
    }
)

SPEAKER_SCHEMA = pl.Schema(
    {
        "speaker_label": pl.String,
        "speaker_type": pl.String,
        "speaker_name": pl.String,
        "is_rapporteur": pl.Boolean,
        "is_secretary": pl.Boolean,
        "is_unspoken": pl.Boolean,
        "government_function": pl.String,
    }
)

UTTERANCE_SCHEMA = pl.Schema(
    {
        "term": pl.Int64,
        "sitting": pl.Int64,
        "date": pl.Date,
        "num": pl.Int64,
        "seq": pl.Int32,
        "is_statement_speaker": pl.Boolean,
        **SPEAKER_SCHEMA,
        "text": pl.String,
        "char_count": pl.Int32,
        "speech_text": pl.String,
        "speech_char_count": pl.Int32,
        "interjections_count": pl.Int32,
        "statement_links": pl.List(pl.Int64),
    }
)

INTERJECTION_SCHEMA = pl.Schema(
    {
        "term": pl.Int64,
        "sitting": pl.Int64,
        "date": pl.Date,
        "num": pl.Int64,
        "seq": pl.Int32,
        "interjection_seq": pl.Int32,
        "char_offset": pl.Int32,
        "kind": pl.String,
        "event_types": pl.List(pl.String),
        "note_text": pl.String,
        "speaker_label": pl.String,
        "speaker_type": pl.String,
        "speaker_name": pl.String,
        "government_function": pl.String,
        "content": pl.String,
    }
)

_AGENDA_HEADING = re.compile(r"^(?P<nums>[\d.,\si]+?)\s*punkt porządku dziennego:?$")
_UNSPOKEN_LIST = "Teksty wystąpień niewygłoszonych"

# --- HTML ----------------------------------------------------------------------------------


@dataclass
class ParsedStatement:
    agenda_items: list[int]
    agenda_title: str | None
    # label of <h2 class="mowca">, None in statement 0
    speaker_label: str | None
    header_text: str | None
    # (label without the colon, text or None when the turn is empty, numbers of the
    # statements linked after the turn - statement 0 only)
    utterances: list[tuple[str, str | None, list[int]]]


def _line(text: str) -> str:
    """Hard-wrapped paragraph text -> one line, non-breaking and repeated spaces collapsed."""
    return " ".join(text.replace("\xa0", " ").split())


def _join(parts: list[str]) -> str | None:
    return "\n".join(p for p in parts if p) or None


def _classes(tag: Tag) -> list[str]:
    return tag.get("class") or []


def _label_text(tag: Tag) -> str | None:
    """Text of a label paragraph or heading without the colon; None if it doesn't end in one."""
    text = _line(tag.get_text(" "))
    if not text.endswith(":") or text.startswith("("):
        return None
    return text[:-1].rstrip() or None


def _link_number(tag: Tag) -> int | None:
    """Number of the statement a <p class="mowca-link"><a name="003"> points to."""
    anchor = tag.find("a")
    name = anchor.get("name") if isinstance(anchor, Tag) else None
    return int(name) if isinstance(name, str) and name.isdigit() else None


def _agenda_items(heading: str) -> list[int]:
    if m := _AGENDA_HEADING.match(heading):
        return [int(n) for n in re.findall(r"\d+", m["nums"])]
    return []


def headline_labels(html: str) -> set[str]:
    """Labels published as headings in a statement (<h2 class="mowca">, <p class="marsz">,
    <p class="mowca-link">), without the colon - the known speakers of the sitting day."""
    soup = BeautifulSoup(html, "lxml")
    labels = set()
    for tag in soup.select("h2.mowca, p.marsz, p.mowca-link"):
        text = _line(tag.get_text(" ")).rstrip(":").rstrip()
        if text and not text.startswith("("):
            labels.add(text.removesuffix(UNSPOKEN))
    return labels


def parse_statement_html(
    html: str, known_labels: set[str] = frozenset()
) -> ParsedStatement:
    """known_labels: headline_labels of every statement of the sitting day; a plain paragraph
    holding one of them (or a label-like deputy / presidium / government label) opens a
    turn."""
    soup = BeautifulSoup(html, "lxml")
    root = soup.find("blockquote") or soup.body or soup

    agenda_items: list[int] = []
    agenda_title: str | None = None
    speaker_label: str | None = None
    header: list[str] = []
    turns: list[tuple[str, list[str], list[int]]] = []
    unspoken_list = False

    for node in root.children:
        if not isinstance(node, Tag):
            continue
        classes = _classes(node)
        if node.name == "h1" or node.name == "br" or node.name == "a":
            continue
        if node.name == "h2" and "punkt" in classes:
            agenda_items = _agenda_items(_line(node.get_text(" ")))
            continue
        if node.name == "p" and "punkt-tytul" in classes:
            agenda_title = _line(node.get_text(" ")) or None
            continue
        if node.name == "h2" and "mowca" in classes:
            if (label := _label_text(node)) is not None:
                speaker_label = label
                turns.append((label, [], []))
            continue
        if "mowca-link" in classes:
            if (
                turns
                and not unspoken_list
                and (number := _link_number(node)) is not None
            ):
                turns[-1][2].append(number)
            continue
        if "wyniki_glosowan" in classes:
            continue
        if "marsz" in classes and (label := _label_text(node)) is not None:
            # the list of unspoken texts of an agenda item runs up to the next turn
            unspoken_list = label == _UNSPOKEN_LIST
            if not unspoken_list:
                turns.append((label, [], []))
            continue

        text = _line(node.get_text(" "))
        if (
            node.name == "p"
            and (label := _label_text(node)) is not None
            and (
                label.removesuffix(UNSPOKEN) in known_labels
                or label == speaker_label
                or is_known_speaker_label(label)
            )
        ):
            turns.append((label, [], []))
            unspoken_list = False
        elif turns:
            turns[-1][1].append(text)
        else:
            header.append(text)

    return ParsedStatement(
        agenda_items=agenda_items,
        agenda_title=agenda_title,
        speaker_label=speaker_label,
        header_text=_join(header),
        utterances=[(label, _join(parts), links) for label, parts, links in turns],
    )


# --- tables --------------------------------------------------------------------------------


def build_tables(
    raw: pl.DataFrame,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Statements -> (transcripts, utterances, interjections).

    Expects the columns of raw.statements: term, proceeding_num, date, num, text_raw. Labels
    woven into a statement are recognised against the headings of every statement of the same
    sitting day in `raw`, so pass whole sitting days. transcripts has one row per statement
    with HTML, utterances one row per turn, interjections one row per transcriber's note
    taken out of a turn.
    """
    raw = raw.filter(pl.col("text_raw").is_not_null()).select(
        pl.col("term").cast(pl.Int64),
        pl.col("proceeding_num").cast(pl.Int64).alias("sitting"),
        "date",
        "num",
        "text_raw",
    )

    known: dict[tuple, set[str]] = {}
    for term, sitting, day, html in raw.select(
        "term", "sitting", "date", "text_raw"
    ).iter_rows():
        known.setdefault((term, sitting, day), set()).update(headline_labels(html))

    parsed: list[dict] = []
    turns: list[dict] = []
    notes: list[dict] = []
    for term, sitting, day, num, html in raw.iter_rows():
        statement = parse_statement_html(html, known[(term, sitting, day)])
        key = {"term": term, "sitting": sitting, "date": day, "num": num}
        parsed.append(
            {
                **key,
                "agenda_items": statement.agenda_items,
                "agenda_title": statement.agenda_title,
                "speaker_label": statement.speaker_label,
                "header_text": statement.header_text,
                "utterances_count": len(statement.utterances),
            }
        )
        own = (
            statement.speaker_label.removesuffix(UNSPOKEN)
            if statement.speaker_label
            else None
        )
        for seq, (label, text, links) in enumerate(statement.utterances, start=1):
            interjections, speech = extract_interjections(text)
            turns.append(
                {
                    **key,
                    "seq": seq,
                    "is_statement_speaker": own is not None
                    and label.removesuffix(UNSPOKEN) == own,
                    "speaker_label": label,
                    "text": text,
                    "speech_text": speech,
                    "interjections_count": len(interjections),
                    "statement_links": links,
                }
            )
            notes.extend(
                {
                    **key,
                    "seq": seq,
                    "interjection_seq": i,
                    "char_offset": note.char_offset,
                    "kind": note.kind,
                    "event_types": note.event_types,
                    "note_text": note.note_text,
                    "speaker_label": note.speaker and note.speaker.speaker_label,
                    "speaker_type": note.speaker and note.speaker.speaker_type,
                    "speaker_name": note.speaker and note.speaker.speaker_name,
                    "government_function": note.speaker
                    and note.speaker.government_function,
                    "content": note.content,
                }
                for i, note in enumerate(interjections, start=1)
            )

    transcripts = pl.DataFrame(parsed, schema=TRANSCRIPT_SCHEMA)
    turns_df = pl.DataFrame(
        turns,
        schema={
            **{k: UTTERANCE_SCHEMA[k] for k in (*KEY_COLUMNS, "seq")},
            "is_statement_speaker": pl.Boolean,
            "speaker_label": pl.String,
            "text": pl.String,
            "speech_text": pl.String,
            "interjections_count": pl.Int32,
            "statement_links": pl.List(pl.Int64),
        },
    )
    # Many turns, few distinct labels - classify each label once.
    speakers = pl.DataFrame(
        [
            asdict(parse_speaker_label(label))
            for label in turns_df["speaker_label"].unique().to_list()
        ],
        schema=SPEAKER_SCHEMA,
    )
    utterances = (
        turns_df.join(speakers, on="speaker_label", how="left")
        .with_columns(
            pl.col(source).str.len_chars().fill_null(0).cast(pl.Int32).alias(target)
            for source, target in (
                ("text", "char_count"),
                ("speech_text", "speech_char_count"),
            )
        )
        .sort(*KEY_COLUMNS, "seq")
        .select(UTTERANCE_SCHEMA.names())
    )
    interjections = pl.DataFrame(notes, schema=INTERJECTION_SCHEMA).sort(
        *KEY_COLUMNS, "seq", "interjection_seq"
    )
    return transcripts, utterances, interjections
