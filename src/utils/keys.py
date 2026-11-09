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
