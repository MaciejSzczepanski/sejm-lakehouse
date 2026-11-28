"""Committee sitting records (HTML from the Sejm API) -> header text and speaker utterances.

The record of a sitting is

    <h2>Komisje:</h2><ul><li>Komisja Obrony Narodowej /nr 72/</li>...</ul>
    <h2>Mówcy:</h2><ul><li>Przewodniczący poseł Andrzej Szewiński /KO/</li>...</ul>
    <section class="transcript">
      <p>... header: who chaired, agenda, "W posiedzeniu udział wzięli" ...
      <p><b>Przewodniczący poseł Andrzej Szewiński (KO):</b><br>
      Dzień dobry.
      <p>Otwieram 72. posiedzenie Komisji Obrony Narodowej.
      <p><b>Sekretarz stanu w MON Cezary Tomczyk:</b><br>
      ...

A speaker turn starts at a <p> whose first child is a <b> label ending with ':' immediately
followed by <br>. Bold agenda items in the header can look the same; they are told apart by
starting with a dash or an enumeration ("– rozpatrzenie ...:", "1) części ...:",
"a) 700 ...:") instead of a name. The turn's text is the rest of that paragraph plus every
element up to the next turn; everything before the first turn is the header.

The <p> tags are never closed, so the HTML is parsed with lxml - html.parser would nest every
paragraph inside the previous one.

A joint sitting of several committees has one record, returned identically for each of them.
Utterances are therefore keyed by the record (transcript_key = sha256 of the HTML), not by the
committee sitting, so they are counted once.

Members of the government speak under their government title only - "Sekretarz stanu w MON
Cezary Tomczyk", no "poseł", no club - although many of them are deputies. The title goes to
government_function as it is (sekretarz stanu, not "deputy minister"): whether the speaker is
also a deputy isn't known here; mapping the name to a deputy id is left for later.

Civil servants of the ministries and KPRM (dyrektor, zastępca dyrektora, naczelnik, ...) are
government speakers too. They are recognised by a civil-service title at the start of the
label together with a ministry in it ("Ministerstwa Zdrowia", "w MSWiA", "KPRM") - a ministry
alone is not enough: "Przewodnicząca Zarządu Krajowego Związku Zawodowego Pracowników
Ministerstwa ..." is a trade unionist.
"""

import re
from dataclasses import asdict, dataclass

import polars as pl
from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString

from utils.hashing import to_sha256

SPEAKER_TYPES = (
    "deputy",
    "government",
    "sejm_presidium",
    "witness",
    "legislator",
    "senator",
    "unidentified",
    "other",
)
GOVERNMENT_FUNCTIONS = (
    # political
    "premier",
    "wicepremier",
    "minister",
    "sekretarz stanu",
    "podsekretarz stanu",
    "pełnomocnik rządu",
    # civil service of the ministries and KPRM
    "dyrektor",
    "zastępca dyrektora",
    "naczelnik",
    "pracownik ministerstwa",
)

TRANSCRIPT_SCHEMA = pl.Schema(
    {
        "committee_sitting_key": pl.String,
        "term": pl.Int64,
        "code": pl.String,
        "num": pl.Int64,
        "transcript_key": pl.String,
        "committees": pl.List(
            pl.Struct({"name": pl.String, "sitting_num": pl.Int64})
        ),
        "listed_speakers": pl.List(pl.String),
        "header_text": pl.String,
        "utterances_count": pl.Int32,
    }
)

SPEAKER_SCHEMA = pl.Schema(
    {
        "speaker_label": pl.String,
        "speaker_type": pl.String,
        "is_presiding": pl.Boolean,
        "deputy_name": pl.String,
        "club": pl.String,
        "outside_committee": pl.Boolean,
        "government_function": pl.String,
    }
)

UTTERANCE_SCHEMA = pl.Schema(
    {
        "utterance_key": pl.String,
        "transcript_key": pl.String,
        "term": pl.Int64,
        "seq": pl.Int32,
        **SPEAKER_SCHEMA,
        "text": pl.String,
        "char_count": pl.Int32,
    }
)

_HORIZONTAL_SPACE = re.compile(r"[^\S\n]+")
# Bold agenda items followed by <br>: "– rozpatrzenie ...:", "1) części budżetowej ...:",
# "a) 700 – Gospodarka mieszkaniowa:".
_AGENDA_ITEM = re.compile(r"^(?:[–−\-\d]|[a-z]{1,2}\)\s)")
_COMMITTEE_ITEM = re.compile(r"^(?P<name>.+?)\s*/\s*nr\s*(?P<num>\d+)\s*/$")

# --- speaker labels ------------------------------------------------------------------------
# Political functions, tried in order against the start of the label, first match wins - so
# "Wiceprezes Rady Ministrów, minister spraw zagranicznych" is wicepremier and "Sekretarz
# stanu w KPRM, pełnomocnik rządu ..." is sekretarz stanu. \b keeps "Ministerstwo" out of
# minister, and "podsekretarz" can't match the sekretarz pattern. "Minister pełnomocny" is a
# diplomatic rank (head of a permanent representation), not a member of the government.
# The records misspell "stanu" now and then ("Sekretarz stan", "Sekretarz sanu",
# "Podsekretarz w MKiŚ"); "Sekretarz Komisji" is Sejm staff and stays out.
_STANU = r"[Ss](?:tanu|tan|anu)\b"
_POLITICAL_FUNCTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^Prezes Rady Ministrów\b"), "premier"),
    (re.compile(r"^Wiceprezes Rady Ministrów\b"), "wicepremier"),
    (re.compile(r"^Minist(?:er|ra)\b(?! pełnomocn)"), "minister"),
    (re.compile(rf"^[Ss]ekretarz {_STANU}"), "sekretarz stanu"),
    (re.compile(rf"^[Pp]odsekretarz(?: {_STANU}|\b)"), "podsekretarz stanu"),
    (re.compile(r"^Pełnomocnik rządu\b"), "pełnomocnik rządu"),
]
# The secretary title after another function or after the name: "Szef Krajowej Administracji
# Skarbowej, sekretarz stanu w MF Marcin Łoboda", "Jerzy Szafranowicz podsekretarz stanu w MZ".
# A former one ("Świadek X, były sekretarz stanu") is not.
_SECRETARY_INSIDE = re.compile(
    r"(?:,\s*|\s)(?P<function>(?:pod)?sekretarz stanu)\b", re.IGNORECASE
)
_FORMER = re.compile(r"\b(?:był[ya]?|ówczesn\w*|b\.)\s*$", re.IGNORECASE)

# Civil-service titles at the start of the label, in order: zastępca dyrektora before
# dyrektor. Only counted with a ministry in the label (_MINISTRY).
_CIVIL_SERVICE_FUNCTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^Zastęp(?:ca|czyni) dyrektora\b", re.IGNORECASE), "zastępca dyrektora"),
    (
        re.compile(
            r"^(?:(?:p\.\s?o\.|pełniąc[ya] obowiązki)\s+)?(?:(?:wice)?dyrektor|"
            r"kierując[ya] departamentem)",
            re.IGNORECASE,
        ),
        "dyrektor",
    ),
    (re.compile(r"^(?:zastęp(?:ca|czyni) )?naczelni(?:k|czka)\b", re.IGNORECASE), "naczelnik"),
    (
        re.compile(
            r"^(?:główn\w+ |starsz\w+ )?(?:specjalist|radc|eksper|kierowni|doradc|"
            r"referendarz|inspektor|koordynator|księgow|szef(?:owa)? gabinetu|"
            r"pełnomocnik ministra)",
            re.IGNORECASE,
        ),
        "pracownik ministerstwa",
    ),
]
# A ministry or KPRM: full name in any case ("Ministerstwa", "w Ministerstwie", "Gabinetu
# Politycznego Ministra"), or the abbreviation the records use.
_MINISTRY = re.compile(
    r"Ministerstw|\bMinistra\b|Kancelari\w* Prezesa Rady Ministrów|\bKPRM\b|"
    r"\bM(?:SWiA|ON|Z|KiŚ|F|EN|EiN|I|KiDN|RPiPS|RPIPS|RiRW|C|RiT|S|AP|FiPR|SZ|NiSW|SiT|"
    r"GMiŻŚ|AiC|E|PiT|Sport)\b"
)

# "Przewodniczący poseł X (KO)", "Poseł X (PiS) – spoza składu Komisji", rarely "Poseł X –
# spoza składu Komisji (Demokracja)" or "Poseł X (PiS) reprezentująca ...". Only
# "Przewodniczący/a poseł" is a deputy - "Przewodniczący Rady ..." is a guest - and neither is
# "Poseł do PE / do Parlamentu Europejskiego" nor a foreign "Poseł Komisji ... Izby ...".
# The name ends at "(" or at a dash with whitespace around it, so a double-barrelled surname
# isn't split.
_DEPUTY = re.compile(
    r"^(?:(?P<presiding>Przewodnicząc[ya])\s+)?[Pp]os(?:eł|łanka)\s+(?!do\b|Komisji\b)"
    r"(?P<name>.+?)(?=\s*\(|\s+[–−-]\s+|$)\s*(?:\((?P<club>[^()]+)\))?(?P<note>.*)$"
)
_TRAILING_CLUB = re.compile(r"\(([^()]+)\)\s*$")
# "Wicemarszałek Sejmu RP Dorota Niedziela", "Wicemarszałek Sejmu poseł Monika Wielichowska",
# "Wicemarszałek Sejmu Krzysztof Bosak (Konfederacja)". Not the Senate, not a voivodeship.
_SEJM_PRESIDIUM = re.compile(
    r"^(?:Wice)?[Mm]arszałek Sejmu(?:\s+(?:RP|Rzeczypospolitej Polskiej))?\s+"
    r"(?:pos(?:eł|łanka)\s+)?"
    r"(?P<name>.+?)\s*(?:\((?P<club>[^()]+)\))?$"
)
_OTHER_TYPES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^Świadek\b"), "witness"),
    (re.compile(r"^Legislator(?:ka)?\b"), "legislator"),
    (re.compile(r"^Senator(?:ka)?\b"), "senator"),
    (re.compile(r"^Gło(?:s|sy)\s+(?:z|za|poza)\b"), "unidentified"),
]


@dataclass(frozen=True)
class SpeakerInfo:
    speaker_label: str
    speaker_type: str
    is_presiding: bool = False
    deputy_name: str | None = None
    club: str | None = None
    outside_committee: bool = False
    government_function: str | None = None


def _clean(value: str | None) -> str | None:
    value = value.strip() if value else None
    return value or None


def _political_function(label: str) -> str | None:
    for pattern, function in _POLITICAL_FUNCTIONS:
        if pattern.match(label):
            return function
    if (m := _SECRETARY_INSIDE.search(label)) and not _FORMER.search(
        label[: m.start("function")]
    ):
        return m["function"].lower()
    return None


def _civil_service_function(label: str) -> str | None:
    if not _MINISTRY.search(label):
        return None
    for pattern, function in _CIVIL_SERVICE_FUNCTIONS:
        if pattern.match(label):
            return function
    return None


def parse_speaker_label(label: str) -> SpeakerInfo:
    """Speaker type, committee/government function and deputy name of a turn label (without
    the trailing colon)."""
    outside = "spoza składu" in label

    if function := _political_function(label):
        return SpeakerInfo(
            label,
            "government",
            outside_committee=outside,
            government_function=function,
        )

    if m := _DEPUTY.match(label):
        club = m["club"]
        if club is None and (trailing := _TRAILING_CLUB.search(m["note"])):
            club = trailing.group(1)
        return SpeakerInfo(
            label,
            "deputy",
            is_presiding=m["presiding"] is not None,
            deputy_name=_clean(m["name"]),
            club=_clean(club),
            outside_committee=outside,
        )

    if m := _SEJM_PRESIDIUM.match(label):
        return SpeakerInfo(
            label,
            "sejm_presidium",
            deputy_name=_clean(m["name"]),
            club=_clean(m["club"]),
            outside_committee=outside,
        )

    if function := _civil_service_function(label):
        return SpeakerInfo(
            label,
            "government",
            outside_committee=outside,
            government_function=function,
        )

    for pattern, speaker_type in _OTHER_TYPES:
        if pattern.match(label):
            return SpeakerInfo(label, speaker_type, outside_committee=outside)
    return SpeakerInfo(label, "other", outside_committee=outside)


# --- HTML ----------------------------------------------------------------------------------


@dataclass
class ParsedSitting:
    committees: list[dict]
    listed_speakers: list[str]
    header_text: str | None
    # (label without the colon, text or None when the turn is empty)
    utterances: list[tuple[str, str | None]]


def _normalize(text: str) -> str | None:
    """Non-breaking and repeated spaces collapsed per line, empty lines dropped."""
    lines = (
        _HORIZONTAL_SPACE.sub(" ", line.replace("\xa0", " ")).strip()
        for line in text.split("\n")
    )
    return "\n".join(line for line in lines if line) or None


def _node_text(node: Tag | NavigableString) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    for br in node.find_all("br"):
        br.replace_with("\n")
    return node.get_text()


def _speaker_label(node: Tag | NavigableString) -> str | None:
    """Label of a turn-opening paragraph, None for any other node."""
    if not isinstance(node, Tag) or node.name != "p":
        return None
    children = [
        c
        for c in node.children
        if not (isinstance(c, NavigableString) and not c.strip())
    ]
    if len(children) < 2:
        return None
    bold, after = children[0], children[1]
    if not (isinstance(bold, Tag) and bold.name == "b"):
        return None
    if not (isinstance(after, Tag) and after.name == "br"):
        return None
    label = _normalize(bold.get_text(" "))
    if not label or not label.endswith(":") or _AGENDA_ITEM.match(label):
        return None
    return label[:-1].replace("\n", " ").rstrip()


def _list_after_heading(soup: BeautifulSoup, heading: str) -> list[str]:
    for h2 in soup.find_all("h2"):
        if h2.get_text(strip=True).rstrip(":").strip() == heading:
            ul = h2.find_next_sibling("ul")
            if ul is None:
                return []
            return [
                text
                for li in ul.find_all("li")
                if (text := _normalize(li.get_text(" "))) is not None
            ]
    return []


def _parse_committee_item(item: str) -> dict:
    if m := _COMMITTEE_ITEM.match(item):
        return {"name": m["name"], "sitting_num": int(m["num"])}
    return {"name": item, "sitting_num": None}


def parse_sitting_html(html: str) -> ParsedSitting:
    soup = BeautifulSoup(html, "lxml")
    committees = [
        _parse_committee_item(i) for i in _list_after_heading(soup, "Komisje")
    ]
    listed_speakers = _list_after_heading(soup, "Mówcy")

    transcript = soup.select_one("section.transcript")
    nodes = list(transcript.children) if transcript is not None else []

    header: list[str] = []
    turns: list[tuple[str, list[str]]] = []
    for node in nodes:
        if (label := _speaker_label(node)) is not None:
            # Drop the label and its <br>; the rest of the paragraph opens the turn.
            node.find("b").decompose()
            node.find("br").decompose()
            turns.append((label, [_node_text(node)]))
        elif turns:
            turns[-1][1].append(_node_text(node))
        else:
            header.append(_node_text(node))

    return ParsedSitting(
        committees=committees,
        listed_speakers=listed_speakers,
        header_text=_normalize("\n".join(header)),
        utterances=[
            (label, _normalize("\n".join(parts))) for label, parts in turns
        ],
    )


# --- tables --------------------------------------------------------------------------------


def build_tables(raw: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Published sitting records -> (transcripts, utterances).

    Expects committee_sitting_key, term, code, num and html (not NULL). transcripts has one
    row per committee sitting; utterances one row per turn of each distinct record.
    """
    raw = raw.with_columns(
        pl.col("committee_sitting_key").str.strip_chars(),
        pl.col("html")
        .map_elements(to_sha256, return_dtype=pl.String)
        .alias("transcript_key"),
    )
    records = raw.unique("transcript_key", keep="first").select(
        "transcript_key", "term", "html"
    )

    parsed: list[dict] = []
    turns: list[dict] = []
    for transcript_key, term, html in records.iter_rows():
        sitting = parse_sitting_html(html)
        parsed.append(
            {
                "transcript_key": transcript_key,
                "committees": sitting.committees,
                "listed_speakers": sitting.listed_speakers,
                "header_text": sitting.header_text,
                "utterances_count": len(sitting.utterances),
            }
        )
        turns.extend(
            {
                "transcript_key": transcript_key,
                "term": term,
                "seq": seq,
                "speaker_label": label,
                "text": text,
            }
            for seq, (label, text) in enumerate(sitting.utterances, start=1)
        )

    parsed_df = pl.DataFrame(
        parsed,
        schema={
            "transcript_key": pl.String,
            **{
                k: TRANSCRIPT_SCHEMA[k]
                for k in (
                    "committees",
                    "listed_speakers",
                    "header_text",
                    "utterances_count",
                )
            },
        },
    )
    transcripts = raw.join(parsed_df, on="transcript_key", how="left").select(
        TRANSCRIPT_SCHEMA.names()
    )

    turns_df = pl.DataFrame(
        turns,
        schema={
            "transcript_key": pl.String,
            "term": pl.Int64,
            "seq": pl.Int32,
            "speaker_label": pl.String,
            "text": pl.String,
        },
    )
    # ~180k turns but under 10k distinct labels - classify each label once.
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
            pl.concat_str(
                [pl.col("transcript_key"), pl.col("seq").cast(pl.String)],
                separator="|",
            )
            .map_elements(to_sha256, return_dtype=pl.String)
            .alias("utterance_key"),
            pl.col("text")
            .str.len_chars()
            .fill_null(0)
            .cast(pl.Int32)
            .alias("char_count"),
        )
        .sort("transcript_key", "seq")
        .select(UTTERANCE_SCHEMA.names())
    )
    return transcripts, utterances
