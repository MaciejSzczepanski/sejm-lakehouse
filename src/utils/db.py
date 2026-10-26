import os

from sqlalchemy.engine import URL


def build_database_url(prefix: str = "WAREHOUSE_PG") -> str:
    """SQLAlchemy URL from {prefix}_HOST/PORT/USERNAME/PASSWORD/DB environment variables.

    URL.create escapes special characters in the password, so no manual quoting is needed.
    """
    url = URL.create(
        "postgresql+psycopg",
        username=os.environ[f"{prefix}_USERNAME"],
        password=os.environ[f"{prefix}_PASSWORD"],
        host=os.environ.get(f"{prefix}_HOST", "localhost"),
        port=int(os.environ.get(f"{prefix}_PORT", "5432")),
        database=os.environ[f"{prefix}_DB"],
    )
    return url.render_as_string(hide_password=False)
