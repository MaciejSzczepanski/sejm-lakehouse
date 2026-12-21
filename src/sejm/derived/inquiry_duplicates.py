"""Near-duplicate detection for interpellations and written questions, per deputy and day.

Deputies file templated inquiries in bulk - the same text with only a municipality, a sports
federation or a contract number swapped. A document is a copy when the same deputy filed a
*nearly identical* text on the same receipt date: comparing word by word, at most a handful
of words differ.

Cosine similarity alone is not enough for that. A long shared boilerplate (e.g. a paragraph
on the Polski Ład programme) keeps the cosine above 0.9 even when the investment the question
is about is entirely different, and chaining such pairs transitively merged hundreds of
unrelated questions into one cluster. So:

1. cosine (TF, no IDF) is only a cheap candidate filter;
2. the decision is a word-level diff: the words in the *distinct* edits between the two texts
   (a name swapped in five places counts once). A copy has at most `max_edit_words` of them,
   or at most `max_plain_words` without names, numbers and changed endings: a ministry with
   a long name would use up the first limit on its own, though the question is the same;
3. clustering is leader-based, not transitive: documents are visited in `num` order and each
   one is compared with the originals (cluster leaders) found so far, never with other
   copies, so a cluster cannot drift away from its original.

Grain of the output is (inquiry, author): a co-authored inquiry is evaluated separately for
every co-author, because whether it is a copy depends on what that deputy filed that day.
Its keys (inquiry_author_key, inquiry_key, deputy_key) are generated in dbt staging, from
kind, term, num and deputy_id.
"""

import difflib
import re
from functools import cache

import numpy as np
import polars as pl
from sklearn.feature_extraction.text import TfidfVectorizer

from sejm.derived.inquiry_texts import InquiryDocKind

# Candidate filter only - pairs below it are never diffed. No copy is lost to it: in term 10
# the least similar pair within the limits below is at 0.83.
DEFAULT_SIMILARITY_THRESHOLD = 0.8

# Calibrated on term-10 written questions. 1-2 words: almost only a place / institution name
# swapped. 3-4: a name swap plus small rewording ("ile środków" -> "jakie środki"), sometimes
# already a different subject ("infrastruktury drogowej" -> "edukacyjnej"). 5+: mostly
# different investments built on the same template.
DEFAULT_MAX_EDIT_WORDS = 4

# A changed subject can fit in 3: the word in two forms ("drogowej", "drogową" ->
# "edukacyjnej", "edukacyjną") and the county ("sokołowskim" -> "siedleckim").
DEFAULT_MAX_PLAIN_WORDS = 2

GROUP_KEYS = ["kind", "term", "deputy_id", "receipt_date"]

_WORD = re.compile(r"\w+")
_NO_DIACRITICS = str.maketrans("ąćęłńóśźż", "acelnoszz")
# Polish endings, without diacritics.
_ENDING = re.compile(
    r"(i?ach|i?ami|i?emu|i?ego|[iy]mi|[iy]ch|i?ej|i?om|ow|ie|ia|iu|[aeiouy])$"
)

OUTPUT_COLUMNS = [
    "kind",
    "term",
    "num",
    "deputy_id",
    "receipt_date",
    "title",
    "authors_count",
    "has_text",
    "cluster_size",
    "original_num",
    "is_duplicate",
    "edit_words",
    "max_similarity",
]


def prepare_documents(raw: pl.DataFrame, kind: InquiryDocKind) -> pl.DataFrame:
    """One row per inquiry with the `doc` string that gets compared.

    Expects columns num, term, title, receipt_date, from (list of deputy ids as strings) and
    text (body without its header, derived.inquiry_texts; NULL when the API has no body yet).
    The header is left out on purpose: number, author list and receipt date differ between
    every two documents and say nothing about whether two texts are the same.
    """
    return raw.with_columns(
        pl.lit(kind).alias("kind"),
        pl.col("text").is_not_null().alias("has_text"),
        # NULL whenever text is NULL - title alone is too short to call a copy.
        pl.concat_str(
            [pl.col("title").fill_null(""), pl.col("text")],
            separator="\n",
        ).alias("doc"),
        pl.col("from").list.len().cast(pl.Int32).alias("authors_count"),
    ).drop("text")


def explode_authors(docs: pl.DataFrame) -> pl.DataFrame:
    """One row per (inquiry, author)."""
    return (
        docs.explode("from", empty_as_null=True)
        .rename({"from": "deputy_id"})
        .filter(pl.col("deputy_id").is_not_null())
        .with_columns(pl.col("deputy_id").cast(pl.Int64))
        .unique(subset=["kind", "term", "num", "deputy_id"], keep="first")
    )


def tokenize(doc: str) -> list[str]:
    return _WORD.findall(doc)


def _is_name(word: str) -> bool:
    """A name or a number. The first word of a sentence passes for a name too, and a name in
    lower case ("siedleckim") doesn't: neither is worth a language model here."""
    return word[0].isupper() or any(char.isdigit() for char in word)


@cache  # the same words come back in thousands of pairs
def _stem(word: str) -> str:
    """The word without its ending and diacritics: "drogi" and "dróg" are both "drog"."""
    word = word.lower().translate(_NO_DIACRITICS)
    return _ENDING.sub("", word) if len(word) > 4 else word


def _plain_words(words: list[str], other: list[str]) -> int:
    """Words of one side of an edit that are neither a name nor on the `other` side in
    another form."""
    other_stems = {_stem(word) for word in other}
    return sum(not _is_name(word) and _stem(word) not in other_stems for word in words)


def edit_words(a: list[str], b: list[str]) -> tuple[int, int]:
    """Words in the distinct edits turning token list `a` into `b`: all of them, and the plain
    ones, which leave out names, numbers and changed endings.

    Each non-equal diff opcode is an edit (old span -> new span) and weighs the longer of the
    two spans. Identical edits are counted once, so a municipality name swapped in every
    paragraph costs as much as swapping it once.
    """
    lower_a, lower_b = [w.lower() for w in a], [w.lower() for w in b]
    matcher = difflib.SequenceMatcher(None, lower_a, lower_b, autojunk=False)
    edits: dict[tuple[tuple[str, ...], tuple[str, ...]], int] = {}
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        edit = tuple(lower_a[i1:i2]), tuple(lower_b[j1:j2])
        old, new = a[i1:i2], b[j1:j2]
        plain = max(_plain_words(old, new), _plain_words(new, old))
        # An edit can be capitalised in one place only, e.g. at the start of a sentence.
        edits[edit] = max(edits.get(edit, 0), plain)
    return sum(max(len(old), len(new)) for old, new in edits), sum(edits.values())


def _cluster_group(
    docs: list[str],
    similarity_threshold: float,
    max_edit_words: int,
    max_plain_words: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For one group's documents, ordered by num: index of each one's original (itself for
    originals), words edited relative to it (-1 for originals) and max cosine to any other
    document of the group."""
    n = len(docs)
    original = np.arange(n)
    edits = np.full(n, -1)
    # No IDF: with hundreds of copies of one template IDF would down-weight the shared text.
    # Without it the cosine of two documents doesn't depend on the rest of the corpus, so
    # fitting per group is exact and keeps the vocabulary small.
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, use_idf=False)
    try:
        X = vectorizer.fit_transform(docs)
    except ValueError:  # empty vocabulary - nothing to compare on
        return original, edits, np.zeros(n)

    tokens = [tokenize(doc) for doc in docs]
    max_similarity = np.empty(n)
    leaders: list[int] = []
    for i in range(n):
        similarity = (X[i] @ X.T).toarray().ravel()
        similarity[i] = -1.0
        max_similarity[i] = similarity.max()

        candidates = [
            leader for leader in leaders if similarity[leader] >= similarity_threshold
        ]
        # Most similar original first; the first one within the edit budget wins.
        for leader in sorted(candidates, key=lambda c: -similarity[c]):
            words, plain_words = edit_words(tokens[leader], tokens[i])
            if words <= max_edit_words or plain_words <= max_plain_words:
                original[i] = leader
                edits[i] = words
                break
        else:
            leaders.append(i)
    return original, edits, max_similarity


def flag_duplicates(
    authored: pl.DataFrame,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    max_edit_words: int = DEFAULT_MAX_EDIT_WORDS,
    max_plain_words: int = DEFAULT_MAX_PLAIN_WORDS,
) -> pl.DataFrame:
    """Add cluster_size, original_num, is_duplicate, edit_words and max_similarity to
    (inquiry, author) rows."""
    comparable = authored.filter(pl.col("has_text")).filter(
        pl.len().over(GROUP_KEYS) >= 2
    )

    flagged: list[pl.DataFrame] = []
    for group in comparable.partition_by(GROUP_KEYS, maintain_order=False):
        group = group.sort("num")
        original, edits, max_similarity = _cluster_group(
            group["doc"].to_list(),
            similarity_threshold,
            max_edit_words,
            max_plain_words,
        )
        nums = group["num"].to_numpy()
        flagged.append(
            group.select(*GROUP_KEYS, "num").with_columns(
                pl.Series("original_num", nums[original], dtype=pl.Int64),
                pl.Series("edit_words", edits, dtype=pl.Int32),
                pl.Series("max_similarity", max_similarity, dtype=pl.Float64),
            )
        )

    if flagged:
        clusters = pl.concat(flagged).with_columns(
            pl.len().over(GROUP_KEYS + ["original_num"]).alias("cluster_size"),
            pl.when(pl.col("edit_words") >= 0).then(pl.col("edit_words")),
        )
    else:
        clusters = pl.DataFrame(
            schema={
                **{k: authored.schema[k] for k in GROUP_KEYS},
                "num": authored.schema["num"],
                "original_num": authored.schema["num"],
                "edit_words": pl.Int32,
                "max_similarity": pl.Float64,
                "cluster_size": pl.UInt32,
            }
        )

    return (
        authored.join(clusters, on=GROUP_KEYS + ["num"], how="left")
        .with_columns(
            pl.col("cluster_size").fill_null(1).cast(pl.Int32),
            pl.col("original_num").fill_null(pl.col("num")),
        )
        .with_columns((pl.col("num") != pl.col("original_num")).alias("is_duplicate"))
        .select(OUTPUT_COLUMNS)
    )


def find_inquiry_duplicates(
    raw: pl.DataFrame,
    kind: InquiryDocKind,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    max_edit_words: int = DEFAULT_MAX_EDIT_WORDS,
    max_plain_words: int = DEFAULT_MAX_PLAIN_WORDS,
) -> pl.DataFrame:
    """Raw inquiries of one kind -> duplicate flags per (inquiry, author)."""
    return flag_duplicates(
        explode_authors(prepare_documents(raw, kind)),
        similarity_threshold,
        max_edit_words,
        max_plain_words,
    )
