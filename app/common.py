"""Shared pieces of the Streamlit app: the lake connection, cached queries, club colours and
the filters every page reuses.

The app reads only the `marts` schema (plus `seeds`), through a READ_ONLY attach of the lake,
so it can never write to it.
"""

from collections.abc import Iterable, Sequence
from itertools import cycle

import altair as alt
import duckdb
import polars as pl
import streamlit as st
from altair.typing import ChartType
from streamlit.delta_generator import DeltaGenerator

from utils.db import LAKE, connect_lake

# Queries are cached this long; a dbt run shows up in the app at most this late.
CACHE_TTL_SECONDS = 15 * 60


@st.cache_resource(show_spinner=False)
def _lake() -> duckdb.DuckDBPyConnection:
    """One in-memory DuckDB per app process with the lake attached read-only."""
    return connect_lake(read_only=True)


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner="Zapytanie do hurtowni…")
def query(sql: str, params: Sequence | None = None) -> pl.DataFrame:
    """Run SQL against the lake and return a polars frame.

    Every call gets its own cursor: Streamlit serves sessions from several threads, and a
    DuckDB connection must not be shared between them. A cursor does not inherit `USE lake`,
    hence the explicit USE.
    """
    cur = _lake().cursor()
    try:
        cur.execute(f"USE {LAKE}")
        df = cur.sql(sql, params=list(params) if params else None).pl()
    finally:
        cur.close()
    return _plain_numbers(df)


def _plain_numbers(df: pl.DataFrame) -> pl.DataFrame:
    """Decimal columns as Int64 / Float64.

    DuckDB sums BIGINT into HUGEINT and polars reads that as Decimal with scale 0, which
    then divides as an integer (2 / 3 = 0). Every count here fits in Int64.
    """
    return df.with_columns(
        pl.col(name).cast(pl.Int64 if dtype.scale == 0 else pl.Float64)
        for name, dtype in df.schema.items()
        if isinstance(dtype, pl.Decimal)
    )


# --- clubs -----------------------------------------------------------------------------

OTHER_CLUBS = "Inne"

# Categorical slots of the reference palette (dataviz skill, validated light and dark).
_SLOTS_LIGHT = [
    "#257de0",
    "#f47230",
    "#00b894",
    "#f2a600",
    "#ee7fac",
    "#008a17",
    "#6a4ce2",
    "#ec4647",
]
_SLOTS_DARK = [
    "#338ced",
    "#e76624",
    "#00a888",
    "#d28e05",
    "#e24d8b",
    "#0aac23",
    "#9887ef",
    "#eb6263",
]
_OTHER_LIGHT, _OTHER_DARK = "#9c9c9c", "#666666"

# A colour belongs to a club, never to its rank in a chart, so filtering never repaints the
# survivors. Renamed clubs of one lineage share a slot (they never sit side by side in time);
# every club not listed - small ones, 'niez.' - folds into OTHER_CLUBS.
CLUB_SLOTS: dict[str, int] = {
    "PiS": 0,
    "KO": 1,
    "Polska2050": 2,
    "Polska2050-TD": 2,
    "Konfederacja": 3,
    "Razem": 4,
    "PSL": 5,
    "PSL-TD": 5,
    "KP": 5,
    "PSL-Kukiz15": 5,
    "Centrum": 6,
    "Lewica": 7,
}


def _is_dark() -> bool:
    theme = getattr(st.context, "theme", None)
    return getattr(theme, "type", None) == "dark"


def fold_club(col: str) -> pl.Expr:
    """The club itself if it has a colour of its own, else OTHER_CLUBS."""
    return (
        pl.when(pl.col(col).is_in(list(CLUB_SLOTS)))
        .then(pl.col(col))
        .otherwise(pl.lit(OTHER_CLUBS))
    )


def club_scale(clubs: Iterable[str]) -> alt.Scale:
    """Colour scale for the clubs present in a chart, each in its fixed colour."""
    slots = _SLOTS_DARK if _is_dark() else _SLOTS_LIGHT
    other = _OTHER_DARK if _is_dark() else _OTHER_LIGHT
    domain = sorted(
        {c for c in clubs if c is not None},
        key=lambda c: (c == OTHER_CLUBS, CLUB_SLOTS.get(c, 99), c),
    )
    return alt.Scale(
        domain=domain,
        range=[slots[CLUB_SLOTS[c]] if c in CLUB_SLOTS else other for c in domain],
    )


def club_shapes(clubs: Iterable[str]) -> alt.Scale:
    """Point shapes for the clubs present in a chart, to go with club_scale().

    The clubs without a colour are all the same grey, so each gets a shape of its own; the
    coloured ones are circles. The domain is that of club_scale(), so the two share a legend.
    """
    domain = club_scale(clubs).domain
    shapes = cycle(["square", "triangle-up", "diamond", "cross", "triangle-down"])
    return alt.Scale(
        domain=domain,
        range=["circle" if c in CLUB_SLOTS else next(shapes) for c in domain],
    )


# Sides of the Sejm: each takes the colour of its largest club, bills signed by both a third.
_SIDE_SLOTS = {"koalicja": 1, "opozycja": 0, "mieszane": 2}


def side_scale() -> alt.Scale:
    """Colour scale of the coalition, the opposition and the bills of both."""
    slots = _SLOTS_DARK if _is_dark() else _SLOTS_LIGHT
    return alt.Scale(
        domain=list(_SIDE_SLOTS), range=[slots[s] for s in _SIDE_SLOTS.values()]
    )


def ink_color() -> str:
    """Primary text colour, for marks that annotate the data (a median, a threshold)."""
    return "#efefef" if _is_dark() else "#191919"


def series_color() -> str:
    """Colour of a single-series chart (slot 1)."""
    return (_SLOTS_DARK if _is_dark() else _SLOTS_LIGHT)[0]


SEQUENTIAL_SCHEME = "blues"

# Diverging pair of the reference palette: blue (less) <-> red (more), grey midpoint.
DIVERGING_LOW = "#2370cd"
DIVERGING_HIGH = "#ec4647"


def diverging_mid() -> str:
    """Neutral midpoint of a diverging scale ("nothing"), stepped for the theme."""
    return "#383838" if _is_dark() else "#efefef"


def surface_color() -> str:
    """Chart surface: the gap drawn between adjacent cells and bars."""
    return "#191919" if _is_dark() else "#ffffff"


# Polish number and date formatting in Vega (1 000,5 and "sty 2024" instead of 1,000.5 and
# "Jan 2024").
_PL_LOCALE = {
    "number": {
        "decimal": ",",
        "thousands": "\u00a0",
        "grouping": [3],
        "currency": ["", " zł"],
    },
    "time": {
        "dateTime": "%A, %e %B %Y, %X",
        "date": "%d.%m.%Y",
        "time": "%H:%M:%S",
        "periods": ["AM", "PM"],
        "days": [
            "niedziela",
            "poniedziałek",
            "wtorek",
            "środa",
            "czwartek",
            "piątek",
            "sobota",
        ],
        "shortDays": ["nie", "pon", "wto", "śro", "czw", "pią", "sob"],
        "months": [
            "styczeń",
            "luty",
            "marzec",
            "kwiecień",
            "maj",
            "czerwiec",
            "lipiec",
            "sierpień",
            "wrzesień",
            "październik",
            "listopad",
            "grudzień",
        ],
        "shortMonths": [
            "sty",
            "lut",
            "mar",
            "kwi",
            "maj",
            "cze",
            "lip",
            "sie",
            "wrz",
            "paź",
            "lis",
            "gru",
        ],
    },
}

# Streamlit draws charts with autosize "fit": the height given to a chart includes its
# axes and legend, so a chart of n bars needs room for them on top of the rows.
ROW_HEIGHT = 28
AXIS_ROOM = 60


def rows_height(rows: int, legend_room: int = 0) -> int:
    """Height of a horizontal bar chart with `rows` bars, axes and legend included."""
    return ROW_HEIGHT * max(rows, 3) + AXIS_ROOM + legend_room


# Room legend_top() takes above the plot (one row of entries).
LEGEND_TOP_ROOM = 40


def legend_top() -> alt.Legend:
    """Legend of a stacked bar: one row above the plot, in the order of the segments, with
    square symbols large enough to tell the colours apart and labels never cut short."""
    return alt.Legend(
        title=None,
        orient="top",
        direction="horizontal",
        symbolType="square",
        symbolSize=220,
        symbolStrokeWidth=0,
        labelFontSize=13,
        labelLimit=0,
        columnPadding=18,
    )


def show(chart: ChartType) -> None:
    """Render an Altair chart full width, with Polish number formats."""
    st.altair_chart(chart.configure(locale=_PL_LOCALE), width="stretch")


# --- filters ---------------------------------------------------------------------------


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def _terms() -> list[int]:
    return query("select term from seeds.terms order by term desc")["term"].to_list()


def term_filter(available: Sequence[int] | None = None) -> int:
    """Term picked in the sidebar; one choice for all pages (kept in session_state).

    `available` narrows the choice to the terms a page has data for. A page that falls back
    to another term does not overwrite the choice: back on a page with that term, it is
    picked again. Only a change made by the user is remembered.
    """
    terms = [t for t in _terms() if available is None or t in available]
    if not terms:
        st.warning("Brak danych w hurtowni dla żadnej kadencji.")
        st.stop()
    current = st.session_state.get("term")
    index = terms.index(current) if current in terms else 0
    term = st.sidebar.selectbox(
        "Kadencja", terms, index=index, format_func=lambda t: f"{t}. kadencja"
    )
    if current is None or current in terms or term != terms[index]:
        st.session_state["term"] = term
    if current is not None and current not in terms:
        st.sidebar.caption(
            f"Ta strona ma dane tylko z kadencji: {', '.join(map(str, terms))}."
        )
    return term


# The four ways a club's line in a voting is read (fct_sejm__club_voting_lines):
# (column stem, suffix) -> label.
LINE_KINDS: dict[tuple[str, str], str] = {
    ("majority", "_wo_absent"): "większość obecnych członków klubu",
    ("majority", ""): "większość wszystkich członków (nieobecni się liczą)",
    ("most_votes", "_wo_absent"): "najczęstsza opcja wśród obecnych",
    ("most_votes", ""): "najczęstsza opcja (nieobecni się liczą)",
}


def line_kind_filter(container: DeltaGenerator) -> tuple[str, str]:
    """Definition of a club's line; returns (stem, suffix) for building column names."""
    return container.selectbox(
        "Linia klubu",
        list(LINE_KINDS),
        format_func=LINE_KINDS.__getitem__,
        help=(
            "Jak wyznaczyć stanowisko klubu w głosowaniu. Głosowanie, w którym żadna opcja "
            "nie spełnia warunku, nie ma linii i nie wchodzi do mianownika."
        ),
    )


# --- small helpers ---------------------------------------------------------------------


def data_view(df: pl.DataFrame, label: str = "Dane") -> None:
    """Table view of a chart: every value readable without the tooltip."""
    with st.expander(label):
        st.dataframe(df, hide_index=True, width="stretch")


def fmt_int(value) -> str:
    return "–" if value is None else f"{value:,.0f}".replace(",", " ")


def fmt_pct(value, digits: int = 1) -> str:
    return "–" if value is None else f"{value * 100:.{digits}f}%".replace(".", ",")
