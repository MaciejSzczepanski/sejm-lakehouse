import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import DuckLakeResource
from sejm.derived.inquiry_duplicates import (
    DEFAULT_MAX_EDIT_WORDS,
    DEFAULT_SIMILARITY_THRESHOLD,
    GROUP_KEYS,
    find_inquiry_duplicates,
)
from sejm.derived.inquiry_texts import InquiryDocKind, build_texts

# kind -> raw table
_RAW_SOURCES: dict[InquiryDocKind, str] = {
    "interpellation": "interpellations",
    "written_question": "written_questions",
}


class InquiryDuplicatesConfig(dg.Config):
    # Cosine pre-filter: only pairs at or above it are diffed word by word.
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD
    # A copy differs from its original by at most this many words (distinct edits).
    max_edit_words: int = DEFAULT_MAX_EDIT_WORDS


_RAW_DEPS = [dg.AssetKey(["raw", table]) for table in _RAW_SOURCES.values()]


def _latest_versions(kind: InquiryDocKind, columns: str) -> str:
    """The raw tables are appended a new version of an inquiry on every change: the latest
    version of each inquiry of the term ($term), as stg_sejm__interpellations picks it."""
    return f"""
SELECT DISTINCT ON (num) {columns}
FROM raw.{_RAW_SOURCES[kind]}
WHERE term = $term
ORDER BY num, last_modified DESC, _loaded_at DESC
"""


def _load_bodies(
    lake: DuckLakeResource, kind: InquiryDocKind, term: int
) -> pl.DataFrame:
    """Body HTML of one kind and term. Going through the IO manager's load_input would
    `select *`, pulling the replies/links/recipient_details JSON for every row as well."""
    query = f"""
WITH latest AS ({_latest_versions(kind, "term, num, text_raw")})
SELECT term, num, text_raw
FROM latest
WHERE text_raw IS NOT NULL
"""
    with lake.connect() as con:
        return con.sql(query, params={"term": term}).pl()


def _load_documents(
    lake: DuckLakeResource, kind: InquiryDocKind, term: int
) -> pl.DataFrame:
    """Only the columns the comparison needs: the listing's, with the parsed text."""
    query = f"""
WITH latest AS ({_latest_versions(kind, 'term, num, title, receipt_date, "from"')})
SELECT
    r.num,
    r.term,
    r.title,
    r.receipt_date,
    from_json(r."from", '["VARCHAR"]') AS "from",
    t.text
FROM latest AS r
LEFT JOIN derived.inquiry_texts AS t
    ON t.kind = $kind AND r.term = t.term AND r.num = t.num
"""
    with lake.connect() as con:
        return con.sql(query, params={"term": term, "kind": kind}).pl()


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="derived",
    group_name="inquiries",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    deps=_RAW_DEPS,
)
def inquiry_texts(
    context: dg.AssetExecutionContext, lake: DuckLakeResource
) -> pl.DataFrame | None:
    """Plain text of interpellations and written questions, one row per inquiry with a body:
    the body HTML without its header, a paragraph per line. The whole term is reparsed on
    every run; the IO manager replaces the partition."""
    term = int(context.partition_key)
    texts: list[pl.DataFrame] = []
    for kind in _RAW_SOURCES:
        parsed = build_texts(_load_bodies(lake, kind, term), kind)
        context.log.info(f"{kind}: {parsed.height} texts for term {term}")
        texts.append(parsed)
    result = pl.concat(texts)
    if result.is_empty():
        return None
    context.add_output_metadata(
        {
            "texts": {
                kind: int((result["kind"] == kind).sum()) for kind in _RAW_SOURCES
            },
            "median_char_count": int(result["char_count"].median()),
        }
    )
    return result


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="derived",
    group_name="inquiries",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    deps=[*_RAW_DEPS, inquiry_texts],
)
def inquiry_duplicates(
    context: dg.AssetExecutionContext,
    config: InquiryDuplicatesConfig,
    lake: DuckLakeResource,
) -> pl.DataFrame | None:
    """Near-duplicate flags per (inquiry, author): same deputy, same receipt date, title + body
    differing from the original by at most `max_edit_words` words. Interpellations and written
    questions are compared separately."""
    term = int(context.partition_key)

    # One kind at a time, so only one corpus of parsed texts is held in memory.
    results: list[pl.DataFrame] = []
    for kind in _RAW_SOURCES:
        raw = _load_documents(lake, kind, term)
        if raw.is_empty():
            context.log.info(f"{kind}: no rows for term {term}, skipping")
            continue
        flagged = find_inquiry_duplicates(
            raw,
            kind,
            similarity_threshold=config.similarity_threshold,
            max_edit_words=config.max_edit_words,
        )
        compared_groups = (
            flagged.filter(pl.col("max_similarity").is_not_null())
            .group_by(GROUP_KEYS)
            .len()
        )
        context.log.info(
            f"{kind}: {raw.height} inquiries, {flagged.height} (inquiry, author) rows, "
            f"{compared_groups.height} groups compared, largest group "
            f"{compared_groups['len'].max() if compared_groups.height else 0}, "
            f"{flagged['is_duplicate'].sum()} duplicates"
        )
        results.append(flagged)

    if not results:
        return None
    result = pl.concat(results)
    context.add_output_metadata(
        {
            "similarity_threshold": config.similarity_threshold,
            "max_edit_words": config.max_edit_words,
            "duplicate_share": int(result["is_duplicate"].sum()) / result.height,
        }
    )
    return result
