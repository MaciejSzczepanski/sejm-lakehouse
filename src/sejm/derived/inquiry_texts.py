"""Interpellations and written questions (body HTML from the Sejm API) -> plain text.

The body ({kind}/{num}/body) is

    <h1>Interpelacja nr 4887</h1>
    <p class="int-recipient">do ministra klimatu i środowiska</p>
    <p class="int-title">w sprawie polowania dewizowego w rejonie Jeziora Miedwie ...</p>
    <p class="intAuthor">Zgłaszający: Patryk Jaskulski</p>
    <p class="intDateTresc">Data wpływu: 17-09-2024</p>
    <p>Szanowna Pani Minister,</p>
    <p>...</p>
    <ol>
    <li> <p>Kto jest dzierżawcą obwodu łowieckiego ...?</p> </li>
    ...

The header (number, recipient, title, authors, receipt date) repeats the listing's columns and
is dropped; the text is everything after it, the closing formula and signature included.
The stored HTML also carries the API's bot-protection scripts (F5 "TSPD") - scripts and
styles are dropped.

As in the statement and committee records, the text of a paragraph is one line and
paragraphs are separated by newlines. List items are paragraphs too, numbered like the list
("1. ...") or with "- " in an unordered one; a table row is a line with its cells separated
by " | ". Text inside a paragraph is joined as published, so inline markup (<strong>, <a>)
doesn't split words.
"""

import re
from typing import Literal

import polars as pl
from bs4 import BeautifulSoup, NavigableString, Tag

InquiryDocKind = Literal["interpellation", "written_question"]

OUTPUT_SCHEMA = pl.Schema(
    {
        "kind": pl.String,
        "term": pl.Int64,
        "num": pl.Int64,
        "text": pl.String,
        "char_count": pl.Int32,
    }
)

# Header elements of the body: number, recipient, title, authors and receipt date.
_HEADER_SELECTOR = "h1, p.int-recipient, p.int-title, p.intAuthor, p.intDateTresc"
# Elements whose text starts and ends a line.
_BLOCK_TAGS = frozenset(
    {
        "p", "div", "li", "tr", "table", "ol", "ul", "blockquote",
        "h1", "h2", "h3", "h4", "h5", "h6", "pre",
    }
)  # fmt: skip
_CELL_TAGS = frozenset({"td", "th"})
_HORIZONTAL_SPACE = re.compile(r"[^\S\n]+")
# Line break put in by the parser; newlines of the HTML source are only wrapping (spaces).
_BREAK = "\x00"


def _list_markers(root: Tag) -> None:
    """Put "1. " / "- " in front of list items, numbered from the list's start attribute."""
    for lst in root.find_all(["ol", "ul"]):
        start = str(lst.get("start", ""))
        number = int(start) if start.isdigit() else 1
        for item in lst.find_all("li", recursive=False):
            # <li> <p>...</p> </li>: the marker goes into the paragraph, or it would be a
            # line of its own
            target = item
            first = next(
                (c for c in item.children if isinstance(c, Tag) or c.strip()), None
            )
            if isinstance(first, Tag) and first.name in _BLOCK_TAGS - {"ol", "ul"}:
                target = first
            target.insert(
                0, NavigableString(f"{number}. " if lst.name == "ol" else "- ")
            )
            number += 1


def _normalize(text: str) -> str | None:
    text = text.replace("\n", " ").replace(_BREAK, "\n")
    lines = (_HORIZONTAL_SPACE.sub(" ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line) or None


def parse_inquiry_body(html: str | None) -> str | None:
    """Plain text of an inquiry body without its header; NULL when there is no text."""
    if html is None:
        return None
    soup = BeautifulSoup(html, "lxml")
    root = soup.body or soup
    for element in root.select(f"script, style, {_HEADER_SELECTOR}"):
        element.decompose()
    _list_markers(root)
    for br in root.find_all("br"):
        br.replace_with(_BREAK)
    for element in root.find_all(True):
        if element.name in _BLOCK_TAGS:
            element.insert_before(_BREAK)
            element.insert_after(_BREAK)
        elif element.name in _CELL_TAGS and element.find_previous_sibling(_CELL_TAGS):
            element.insert_before(" | ")
    return _normalize(root.get_text())


def build_texts(raw: pl.DataFrame, kind: InquiryDocKind) -> pl.DataFrame:
    """Inquiries of one kind -> one row per inquiry with text.

    Expects term, num and text_raw (body HTML, NULL while the API has no body); inquiries
    without text are left out.
    """
    return (
        raw.select(
            pl.lit(kind).alias("kind"),
            pl.col("term").cast(pl.Int64),
            pl.col("num").cast(pl.Int64),
            pl.col("text_raw")
            .map_elements(parse_inquiry_body, return_dtype=pl.String)
            .alias("text"),
        )
        .filter(pl.col("text").is_not_null())
        .with_columns(pl.col("text").str.len_chars().cast(pl.Int32).alias("char_count"))
        .select(OUTPUT_SCHEMA.names())
        .cast(dict(OUTPUT_SCHEMA))
    )
