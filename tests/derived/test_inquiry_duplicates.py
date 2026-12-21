"""Which inquiries are copies. The texts are shortened from inquiries of term 10."""

from datetime import date
from typing import Any

import polars as pl
import pytest

from sejm.derived.inquiry_duplicates import (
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


def promise_letter(promise: str) -> str:
    """A question about one election promise: little text besides the promise itself."""
    return (
        "W sobotę 9 września 2023 roku odbyła się konwencja programowa, na której "
        "zapowiedziano realizację 100 konkretów na pierwsze 100 dni rządów. Niestety do dnia "
        "dzisiejszego obiecane rozwiązania nie zostały wprowadzone w życie.\n"
        f"Na jakim etapie jest realizacja obietnicy „{promise}”? Kiedy obietnica zostanie "
        "wprowadzona w życie?"
    )


def numbered(words: int, changed: int = 0) -> str:
    """So many different words, the first `changed` of them replaced."""
    return " ".join(f"{'inne' if n < changed else 'słowo'}{n}" for n in range(words))


def inquiry(num: int, title: str, text: str | None, **fields: Any) -> dict[str, Any]:
    return {
        "num": num,
        "term": 10,
        "title": title,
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
    ("old", "new", "words"),
    [
        pytest.param("gminy Rząśnik", "gminy Kosów Lacki", 2, id="longer name"),
        pytest.param("sieci wodnej w gminie", "sieci w gminie", 1, id="dropped word"),
        pytest.param("Lelis, gmina Lelis", "Ruda, gmina Ruda", 1, id="repeated change"),
        pytest.param("Droga i droga", "Ulica i ulica", 1, id="capital letter"),
    ],
)
def test_words_of_an_edit(old: str, new: str, words: int):
    assert edit_words(tokenize(old), tokenize(new)) == words


@pytest.mark.parametrize(
    ("old", "new", "is_copy"),
    [
        pytest.param(numbered(100), numbered(100, changed=10), True, id="a tenth"),
        pytest.param(numbered(100), numbered(100, changed=11), False, id="more"),
        pytest.param(numbered(50), numbered(50, changed=10), False, id="short text"),
        pytest.param(numbered(300), numbered(300, changed=30), True, id="long text"),
        pytest.param(numbered(90), numbered(100), True, id="words added"),
        pytest.param(numbered(100), numbered(90), True, id="words dropped"),
    ],
)
def test_the_limit_is_a_share_of_the_longer_text(old: str, new: str, is_copy: bool):
    found = find(inquiry(1, "", old), inquiry(2, "", new))
    # Similar enough to be compared word by word: the limit decides, not the filter.
    assert found["max_similarity"].min() >= DEFAULT_SIMILARITY_THRESHOLD
    assert found["is_duplicate"].to_list() == [False, is_copy]


def test_the_same_letter_about_another_place_or_investment_is_a_copy():
    found = find(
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
        inquiry(
            1328,
            "budowy kanalizacji w gminie Wiśniew",
            letter("Budowa kanalizacji w gminie Wiśniew", "kanalizacyjną"),
        ),
    )
    assert found["original_num"].to_list() == [1322, 1322, 1322]
    assert found["is_duplicate"].to_list() == [False, True, True]
    assert found["cluster_size"].to_list() == [3, 3, 3]
    assert found["edit_words"].to_list() == [None, 6, 8]


def test_another_question_on_a_short_template_is_an_original():
    found = find(
        inquiry(
            2172,
            "ograniczenia outsourcingu w instytucjach publicznych",
            promise_letter("Ograniczymy outsourcing w instytucjach publicznych"),
        ),
        inquiry(
            2178,
            "obniżenia stawki podatku VAT",
            promise_letter("Obniżymy stawkę podatku VAT"),
        ),
    )
    # Similar enough to be compared word by word: the limit decides, not the filter.
    assert found["max_similarity"].min() >= DEFAULT_SIMILARITY_THRESHOLD
    assert found["original_num"].to_list() == [2172, 2178]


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
    # Of about 120 words 3 are changed each time.
    assert originals(*inquiries, max_edit_share=0.03) == {1: 1, 2: 1, 3: 3}
    assert originals(*inquiries[1:], max_edit_share=0.03) == {2: 2, 3: 2}
    # 3 is similar enough to 1 to be compared with it: the limit sets them apart.
    assert originals(*inquiries, max_edit_share=0.06) == {1: 1, 2: 1, 3: 1}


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
