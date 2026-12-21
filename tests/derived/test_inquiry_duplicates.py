"""Which inquiries are copies. The texts are shortened from written questions of term 10."""

from datetime import date
from typing import Any

import polars as pl
import pytest

from sejm.derived.inquiry_duplicates import (
    DEFAULT_MAX_EDIT_WORDS,
    DEFAULT_SIMILARITY_THRESHOLD,
    edit_words,
    find_inquiry_duplicates,
    tokenize,
)

DAY = date(2024, 9, 27)


def letter(task: str, infrastructure: str = "drogową") -> str:
    """A question about one investment, on the template of deputy 243."""
    return (
        "Szanowny Panie Ministrze,\n"
        "położona w powiecie siedleckim gmina Przesmyki, określając swoje główne potrzeby "
        "rozwojowe, szczególną uwagę zwróciła na kwestie inwestycji w infrastrukturę "
        f"{infrastructure}. W drugiej edycji programu przyznano środki na realizację zadania "
        f"pn. „{task}“. Rządowy Fundusz Polski Ład ma na celu zwiększenie skali inwestycji "
        "publicznych przez bezzwrotne dofinansowanie inwestycji realizowanych przez jednostki "
        "samorządu terytorialnego.\n"
        f"1. Jaki jest zakres zadania pn. „{task}“? Proszę o informacje dotyczące opisu "
        "inwestycji, terminów jej realizacji oraz zaangażowanych środków finansowych.\n"
        "2. Czy podczas podjętych prac zostały zidentyfikowane trudności w realizacji "
        "przedmiotowego zadania?\n"
        "3. Czy realizacja zadania przyczyniła się do pobudzenia aktywności inwestycyjnej "
        "gminy, rozwoju lokalnej przedsiębiorczości, poprawy warunków życia obywateli, "
        "powstania nowych miejsc pracy, jak również wsparcia zrównoważonego rozwoju?"
    )


def inquiry(num: int, title: str, text: str | None, **fields: Any) -> dict[str, Any]:
    return {
        "num": num,
        "term": 10,
        "title": f"Zapytanie w sprawie {title}",
        "receipt_date": DAY,
        "from": ["243"],
        "text": text,
        **fields,
    }


def find(*inquiries: dict[str, Any], **limits: Any) -> pl.DataFrame:
    raw = pl.DataFrame(inquiries, schema_overrides={"text": pl.String})
    return find_inquiry_duplicates(raw, "written_question", **limits).sort("num")


def originals(*inquiries: dict[str, Any], **limits: Any) -> dict[int, int]:
    """Number of each inquiry -> number of its original."""
    found = find(*inquiries, **limits)
    return dict(found.select("num", "original_num").iter_rows())


@pytest.mark.parametrize(
    ("old", "new", "words", "plain_words"),
    [
        pytest.param("gminy Rząśnik", "gminy Kosów Lacki", 2, 0, id="name"),
        pytest.param("nr MS/4877/DLPK", "nr MS/4876/DLPK", 1, 0, id="number"),
        pytest.param("przebudowy drogi", "przebudowy dróg", 1, 0, id="ending"),
        pytest.param("sieci drogowej", "sieci wodnej", 1, 1, id="subject"),
        pytest.param(
            "powiecie siedleckim", "powiecie mińskim", 1, 1, id="lower-case name"
        ),
        pytest.param(
            "Lelis, gmina Lelis", "Ruda, gmina Ruda", 1, 0, id="repeated change"
        ),
        pytest.param(
            "Budowa drogi: budowa",
            "Naprawa drogi: naprawa",
            1,
            1,
            id="capitalised in one place only",
        ),
    ],
)
def test_words_of_an_edit(old: str, new: str, words: int, plain_words: int):
    assert edit_words(tokenize(old), tokenize(new)) == (words, plain_words)


def test_a_long_name_makes_a_copy():
    roads = (
        inquiry(
            1322,
            "przebudowy drogi w miejscowości Stare Rzewuski",
            letter("Przebudowa drogi w miejscowości Stare Rzewuski"),
        ),
        inquiry(
            1323,
            "przebudowy dróg w miejscowościach Wólka Łysowska i Zawady",
            letter("Przebudowa dróg w miejscowościach Wólka Łysowska i Zawady"),
        ),
    )
    found = find(*roads)
    assert found["original_num"].to_list() == [1322, 1322]
    assert found["is_duplicate"].to_list() == [False, True]
    assert found["cluster_size"].to_list() == [2, 2]
    # The name is counted here, and it alone is over the limit of all words.
    assert found["edit_words"].to_list() == [None, 6]
    assert DEFAULT_MAX_EDIT_WORDS < 6
    assert originals(*roads, max_plain_words=0) == {1322: 1322, 1323: 1323}


def test_another_subject_on_the_same_template_is_an_original():
    found = find(
        inquiry(1, "przebudowy drogi w Rzewuskach", letter("Przebudowa drogi")),
        inquiry(
            2,
            "budowy świetlicy wiejskiej w Zawadach",
            letter("Budowa świetlicy wiejskiej", "kulturalną"),
        ),
    )
    # Similar enough to be compared word by word.
    assert found["max_similarity"].min() >= DEFAULT_SIMILARITY_THRESHOLD
    assert found["original_num"].to_list() == [1, 2]


def test_a_copy_of_a_copy_only_is_an_original():
    first = letter("Przebudowa drogi")
    second = (
        first.replace("główne", "ważne")
        .replace("opisu", "przebiegu")
        .replace("trudności", "problemy")
    )
    third = (
        second.replace("zakres", "koszt")
        .replace("terminów", "etapów")
        .replace("podjętych", "wykonanych")
    )
    inquiries = [
        inquiry(num, "przebudowy drogi", text)
        for num, text in enumerate((first, second, third), start=1)
    ]
    assert originals(*inquiries) == {1: 1, 2: 1, 3: 3}
    assert originals(*inquiries[1:]) == {2: 2, 3: 2}
    # 3 is similar enough to 1 to be compared with it: the limit sets them apart.
    assert originals(*inquiries, max_edit_words=6) == {1: 1, 2: 1, 3: 1}


def test_only_inquiries_of_one_deputy_and_day_are_compared():
    text = letter("Przebudowa drogi")
    found = find(
        inquiry(1, "przebudowy drogi", text),
        inquiry(2, "przebudowy drogi", text, **{"from": ["243", "81"]}),
        inquiry(3, "przebudowy drogi", text, receipt_date=date(2024, 9, 28)),
    )
    assert set(found.select("num", "deputy_id", "original_num").iter_rows()) == {
        (1, 243, 1),
        (2, 243, 1),
        (2, 81, 2),
        (3, 243, 3),
    }


def test_inquiries_without_a_text_are_not_compared():
    found = find(
        inquiry(1, "przebudowy drogi", None), inquiry(2, "przebudowy drogi", None)
    )
    assert found["original_num"].to_list() == [1, 2]
    assert found["has_text"].to_list() == [False, False]
    assert found["max_similarity"].to_list() == [None, None]
