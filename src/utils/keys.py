from datetime import date


def parse_sitting_day_key(key: str) -> tuple[str, str, date]:
    """Parse a 'term_sittingNr_date' key (shared by core/statements/voting) into (term, sitting_nr, date)."""
    term, sitting_nr, sitting_date = key.split("_")
    try:
        return term, sitting_nr, date.fromisoformat(sitting_date)
    except ValueError as e:
        raise ValueError(f"Invalid date in sitting day key {key!r}: {e}") from e


def parse_term_date_key(key: str) -> tuple[str, date]:
    """Parse a 'term_date' key (interpellation_day partitions) into (term, date)."""
    term, sent_date = key.split("_")
    try:
        return term, date.fromisoformat(sent_date)
    except ValueError as e:
        raise ValueError(f"Invalid date in term/date key {key!r}: {e}") from e


def parse_inquiry_day_key(key: str) -> tuple[str, str, date]:
    """Parse a 'kind_term_date' key (inquiry_day partitions) into (kind, term, date).

    The kind itself contains underscores ('written_question'), so the split has to come from
    the right. Both raw inquiry tables feed one intermediate table, and their own partition
    sets share the plain 'term_date' format - encoding the kind here is what keeps the two
    from colliding on a single _dagster_partition_key value.
    """
    kind, term, sent_date = key.rsplit("_", 2)
    try:
        return kind, term, date.fromisoformat(sent_date)
    except ValueError as e:
        raise ValueError(f"Invalid date in inquiry day key {key!r}: {e}") from e
