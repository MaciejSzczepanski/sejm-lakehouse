"""Speaker labels of plenary statements -> speaker type, name and function.

Plenary labels carry no club. Deputies are "Poseł X", "Poseł Sprawozdawca X", "Sekretarz
Poseł X" and "Poseł X (tekst niewygłoszony)"; the presidium is "Marszałek" (bare),
"Wicemarszałek X" or "Marszałek Senior X"; members of the government go by their title, read
with the political functions of the committee records (committee_transcripts). Used for the
turn labels (statement_transcripts) and the speakers of verbal interjections
(statement_interjections), which add "audience" for the room, the gallery or a group.
"""

import re
from dataclasses import dataclass

from sejm.derived.committee_transcripts import political_function

SPEAKER_TYPES = ("deputy", "sejm_presidium", "government", "audience", "other")

UNSPOKEN = " (tekst niewygłoszony)"

_DEPUTY = re.compile(
    r"^(?P<secretary>Sekretarz\s+)?Pos(?:eł|łanka)"
    r"(?P<rapporteur>\s+Sprawozdaw(?:ca|czyni))?\s+(?P<name>.+)$"
)
# "Marszałek", "Wicemarszałek Dorota Niedziela", "Marszałek Senior Marek Sawicki"; not the
# Senate.
_SEJM_PRESIDIUM = re.compile(
    r"^(?:Wice)?[Mm]arszałek(?:\s+Senior)?(?:\s+Sejmu)?(?!\s+Senatu)(?:\s+(?P<name>.+))?$"
)
# A label reads "<title> <Name>" - no exclamation or question, last word capitalised (bare
# "Marszałek" included).
_LABEL_LIKE = re.compile(r"^[^!?]+\s?\b[A-ZĄĆĘŁŃÓŚŹŻ][\w\-]*$")


@dataclass(frozen=True)
class SpeakerInfo:
    speaker_label: str
    speaker_type: str
    speaker_name: str | None = None
    is_rapporteur: bool = False
    is_secretary: bool = False
    is_unspoken: bool = False
    government_function: str | None = None


def parse_speaker_label(label: str) -> SpeakerInfo:
    """Speaker type, name and function of a plenary label (without the trailing colon)."""
    core = label.removesuffix(UNSPOKEN)
    unspoken = core != label

    if m := _DEPUTY.match(core):
        return SpeakerInfo(
            label,
            "deputy",
            speaker_name=m["name"].strip(),
            is_rapporteur=m["rapporteur"] is not None,
            is_secretary=m["secretary"] is not None,
            is_unspoken=unspoken,
        )
    if m := _SEJM_PRESIDIUM.match(core):
        return SpeakerInfo(
            label,
            "sejm_presidium",
            speaker_name=m["name"].strip() if m["name"] else None,
            is_unspoken=unspoken,
        )
    if function := political_function(core):
        return SpeakerInfo(
            label,
            "government",
            is_unspoken=unspoken,
            government_function=function,
        )
    return SpeakerInfo(label, "other", is_unspoken=unspoken)


def is_label_like(label: str) -> bool:
    """Reads like a speaker label: ends with a capitalised name, no '!' or '?'."""
    return _LABEL_LIKE.match(label) is not None


def is_known_speaker_label(label: str) -> bool:
    """Label-like and a deputy, the Sejm presidium or a member of the government."""
    return is_label_like(label) and parse_speaker_label(label).speaker_type != "other"
