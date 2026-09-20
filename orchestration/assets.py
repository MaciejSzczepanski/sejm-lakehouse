import dagster as dg

from test.greetings import build_greeting


@dg.asset
def greeting() -> str:
    """Example asset proving the orchestration layer can call into src/ business logic."""
    return build_greeting("Dagster")
