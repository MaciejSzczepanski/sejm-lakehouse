"""Near-duplicate detection for interpellations and written questions, per deputy and day.

Deputies file templated inquiries in bulk - the same letter with only a municipality, a sports
federation or a contract number swapped, which could have been sent once, with a list. A
document is a copy when the same deputy filed a *nearly identical* text on the same receipt
date: comparing word by word, at most a tenth of it is changed.

Cosine similarity alone is not enough for that. Between 0.8 and 0.9 there are both copies and
different letters: a long name swapped in every paragraph lowers it as much as another question
does. And chaining similar pairs transitively merged hundreds of unrelated questions into one
cluster. So:

1. cosine (TF, no IDF) is only a cheap candidate filter;
2. the decision is a word-level diff: the words in the *distinct* edits between the two texts
   (a name swapped in five places counts once) are at most `max_edit_share` of the longer one.
   A share, because in a letter of 300 words another village and county and some rewording
   ("budowy" -> "modernizacji") easily make 10 words, and it is still the same letter;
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

import numpy as np
import polars as pl
from sklearn.feature_extraction.text import TfidfVectorizer

from sejm.derived.inquiry_texts import InquiryDocKind

# Candidate filter only - pairs below it are never diffed. No copy is lost to it: in term 10
# the least similar pair within the limit below is at 0.79.
DEFAULT_SIMILARITY_THRESHOLD = 0.75

# Calibrated on term 10. Up to it the letter is the same, about another place, institution or
# investment ("drogi" -> "kanalizacji"). Above it come short letters that share a template and
# ask about something else: "ograniczenia outsourcingu w instytucjach publicznych" ->
# "obniżenia stawki podatku VAT" is 10 of 98 words.
DEFAULT_MAX_EDIT_SHARE = 0.1

GROUP_KEYS = ["kind", "term", "deputy_id", "receipt_date"]

_WORD = re.compile(r"\w+")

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
    return _WORD.findall(doc.lower())


def edit_words(a: list[str], b: list[str]) -> int:
    """Words in the distinct edits turning token list `a` into `b`.

    Each non-equal diff opcode is an edit (old span -> new span) and weighs the longer of the
    two spans. Identical edits are counted once, so a municipality name swapped in every
    paragraph costs as much as swapping it once.
    """
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    edits = {
        (tuple(a[i1:i2]), tuple(b[j1:j2]))
        for op, i1, i2, j1, j2 in matcher.get_opcodes()
        if op != "equal"
    }
    return sum(max(len(old), len(new)) for old, new in edits)


def _cluster_group(
    docs: list[str], similarity_threshold: float, max_edit_share: float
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
        # Most similar original first; the first one within the limit wins.
        for leader in sorted(candidates, key=lambda c: -similarity[c]):
            words = edit_words(tokens[leader], tokens[i])
            longer = max(len(tokens[leader]), len(tokens[i]))
            if words / longer <= max_edit_share:
                original[i] = leader
                edits[i] = words
                break
        else:
            leaders.append(i)
    return original, edits, max_similarity


def flag_duplicates(
    authored: pl.DataFrame,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    max_edit_share: float = DEFAULT_MAX_EDIT_SHARE,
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
            group["doc"].to_list(), similarity_threshold, max_edit_share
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
    max_edit_share: float = DEFAULT_MAX_EDIT_SHARE,
) -> pl.DataFrame:
    """Raw inquiries of one kind -> duplicate flags per (inquiry, author)."""
    return flag_duplicates(
        explode_authors(prepare_documents(raw, kind)),
        similarity_threshold,
        max_edit_share,
    )
