"""Lint-time stand-ins for dbt_utils macros (see transform/.sqlfluff).

Each function returns SQL shaped like what the real macro renders for DuckDB, just
enough for sqlfluff to parse the surrounding model. Never used by dbt itself.
"""


def generate_surrogate_key(field_list: list[str]) -> str:
    fields = ", ".join(f"cast({field} as text)" for field in field_list)
    return f"md5(concat_ws('-', {fields}))"


def deduplicate(relation: str, partition_by: str, order_by: str) -> str:
    # as macros/deduplicate.sql renders it (dbt_utils' Postgres version)
    return (
        f"select distinct on ({partition_by}) * from {relation} "
        f"order by {partition_by}, {order_by}"
    )
