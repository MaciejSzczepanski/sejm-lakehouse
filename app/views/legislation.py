import altair as alt
import polars as pl
import streamlit as st
from common import (
    LEGEND_TOP_ROOM,
    data_view,
    fmt_int,
    legend_top,
    query,
    rows_height,
    series_color,
    show,
    term_filter,
)

STAGES = {
    "awaiting_print": "czeka na druk",
    "awaiting_referral": "czeka na skierowanie (zamrażarka)",
    "awaiting_first_reading": "czeka na I czytanie",
    "in_committee": "w komisji",
    "second_reading": "II czytanie",
    "at_senate": "w Senacie",
    "after_senate_position": "po stanowisku Senatu",
    "at_president": "u Prezydenta",
    "at_tribunal": "w Trybunale",
    "vetoed": "weto (bez głosowania nad nim)",
    "signed": "podpisana",
    "rejected": "odrzucona",
    "veto_upheld": "weto utrzymane",
    "withdrawn": "wycofana",
    "not_proceeded": "nie procedowana",
}
INITIATORS = {
    "government": "Rada Ministrów",
    "deputies_coalition": "posłowie koalicji",
    "deputies_opposition": "posłowie opozycji",
    "deputies_mixed": "posłowie obu stron",
    "deputies_unaffiliated": "posłowie niezrzeszeni",
    "deputies_unknown": "posłowie (strona nieustalona)",
    "committee": "komisja sejmowa",
    "president": "Prezydent",
    "senate": "Senat",
    "citizens": "obywatele",
}
OUTCOMES = {
    "enacted": "uchwalona i podpisana",
    "open": "w toku",
    "rejected": "odrzucona",
    "veto_upheld": "weto utrzymane",
    "withdrawn": "wycofana",
    "not_proceeded": "nie procedowana",
}
# Categorical slots, fixed per outcome (reference palette order).
OUTCOME_COLORS = ["#008a17", "#257de0", "#ec4647", "#6a4ce2", "#f2a600", "#9c9c9c"]

term = term_filter(
    query("select distinct term from marts.obt_sejm__legislative_process")[
        "term"
    ].to_list()
)

st.title("Proces legislacyjny")
st.caption(
    "Projekty ustaw i ich droga przez Sejm, Senat i do Prezydenta "
    "(`obt_sejm__legislative_process`, stan z ostatniego przebudowania modelu)."
)

bills = query(
    """
    select * exclude (final_vote_clubs_for, final_vote_clubs_against,
                      final_vote_clubs_abstained, final_vote_clubs_split,
                      referred_committee_codes, sponsor_clubs),
           coalesce(outcome, 'open') as outcome_or_open,
           array_to_string(sponsor_clubs, ', ') as sponsor_clubs_list,
           array_to_string(referred_committee_names, '; ') as committees_list
    from marts.obt_sejm__legislative_process
    where term = $1
    """,
    [term],
).with_columns(
    pl.col("initiator")
    .replace_strict(INITIATORS, default=pl.col("initiator"))
    .alias("initiator_label"),
    pl.col("current_stage")
    .replace_strict(STAGES, default=pl.col("current_stage"))
    .alias("stage_label"),
    pl.col("outcome_or_open")
    .replace_strict(OUTCOMES, default=pl.col("outcome_or_open"))
    .alias("outcome_label"),
)

initiators = st.multiselect(
    "Wnioskodawca",
    [INITIATORS.get(i, i) for i in bills["initiator"].unique(maintain_order=True)],
    placeholder="wszyscy",
)
if initiators:
    bills = bills.filter(pl.col("initiator_label").is_in(initiators))

enacted = bills.filter(pl.col("outcome") == "enacted")
m = st.columns(4)
m[0].metric("Projekty", fmt_int(len(bills)))
m[1].metric("Uchwalone i podpisane", fmt_int(len(enacted)))
m[2].metric("W toku", fmt_int(bills["is_open"].sum()))
m[3].metric(
    "Mediana dni od wpływu do podpisu",
    fmt_int(enacted["days_total"].median()),
    help="days_total ustaw uchwalonych i podpisanych.",
)

st.subheader("Gdzie są projekty")
stages = (
    bills.group_by("current_stage", "stage_label")
    .len("bills")
    .with_columns(
        pl.col("current_stage")
        .replace_strict(list(STAGES), list(range(len(STAGES))), default=99)
        .alias("order")
    )
    .sort("order")
)
show(
    alt.Chart(stages)
    .mark_bar(
        color=series_color(),
        cornerRadiusTopRight=4,
        cornerRadiusBottomRight=4,
        height={"band": 0.8},
    )
    .encode(
        y=alt.Y(
            "stage_label:N",
            sort=stages["stage_label"].to_list(),
            title=None,
            axis=alt.Axis(labelLimit=300, labelOverlap=False),
        ),
        x=alt.X("bills:Q", title="Projekty"),
        tooltip=[
            alt.Tooltip("stage_label:N", title="Etap"),
            alt.Tooltip("bills:Q", title="Projekty"),
        ],
    )
    .properties(height=rows_height(len(stages)))
)
data_view(stages.select("stage_label", "bills"))

st.subheader("Los projektów według wnioskodawcy")
st.caption(
    "Udział projektów każdego wnioskodawcy, które weszły w życie, są w toku albo odpadły; "
    "w nawiasie liczba projektów."
)
outcome_order = list(OUTCOMES)
fate = (
    bills.group_by("initiator_label", "outcome_or_open", "outcome_label")
    .len("bills")
    .with_columns(
        pl.col("bills").sum().over("initiator_label").alias("initiator_bills"),
        pl.col("outcome_or_open")
        .replace_strict(outcome_order, list(range(len(outcome_order))), default=99)
        .alias("outcome_order"),
    )
    .with_columns(
        (
            pl.col("initiator_label")
            + " ("
            + pl.col("initiator_bills").cast(pl.String)
            + ")"
        ).alias("initiator_axis")
    )
)
initiator_order = (
    fate.select("initiator_axis", "initiator_bills")
    .unique()
    .sort("initiator_bills", descending=True)["initiator_axis"]
    .to_list()
)
show(
    alt.Chart(fate)
    .mark_bar(height={"band": 0.8}, stroke="white", strokeWidth=2)
    .encode(
        y=alt.Y(
            "initiator_axis:N",
            sort=initiator_order,
            title=None,
            axis=alt.Axis(labelLimit=300, labelOverlap=False),
        ),
        x=alt.X(
            "bills:Q",
            stack="normalize",
            title="Udział projektów",
            axis=alt.Axis(format="%"),
        ),
        color=alt.Color(
            "outcome_label:N",
            scale=alt.Scale(domain=list(OUTCOMES.values()), range=OUTCOME_COLORS),
            legend=legend_top(),
        ),
        order=alt.Order("outcome_order:Q"),
        tooltip=[
            alt.Tooltip("initiator_label:N", title="Wnioskodawca"),
            alt.Tooltip("outcome_label:N", title="Wynik"),
            alt.Tooltip("bills:Q", title="Projekty"),
            alt.Tooltip("initiator_bills:Q", title="Wszystkie projekty wnioskodawcy"),
        ],
    )
    .properties(height=rows_height(len(initiator_order), legend_room=LEGEND_TOP_ROOM))
)
data_view(
    fate.pivot(on="outcome_label", index="initiator_label", values="bills")
    .fill_null(0)
    .select(
        "initiator_label",
        *[o for o in OUTCOMES.values() if o in fate["outcome_label"].to_list()],
    )
)

st.subheader("Jak długo to trwa")
DURATIONS = {
    "days_receipt_to_referral": "wpływ → skierowanie do I czytania",
    "days_referral_to_first_reading": "skierowanie → I czytanie",
    "days_in_committee": "I czytanie → sprawozdanie komisji",
    "days_report_to_third_reading": "sprawozdanie → III czytanie",
    "days_in_senate": "w Senacie",
    "days_at_president": "u Prezydenta",
    "days_total": "wpływ → podpis (całość)",
}
durations = (
    bills.select("initiator_label", *DURATIONS)
    .unpivot(index="initiator_label", variable_name="phase", value_name="days")
    .drop_nulls("days")
    .group_by("phase")
    .agg(
        pl.col("days").median().alias("median"),
        pl.col("days").quantile(0.25).alias("q1"),
        pl.col("days").quantile(0.75).alias("q3"),
        pl.len().alias("bills"),
    )
    .with_columns(pl.col("phase").replace_strict(DURATIONS).alias("phase_label"))
)
order = [DURATIONS[k] for k in DURATIONS]
base = alt.Chart(durations).encode(
    y=alt.Y("phase_label:N", sort=order, title=None, axis=alt.Axis(labelLimit=300))
)
tooltip = [
    alt.Tooltip("phase_label:N", title="Etap"),
    alt.Tooltip("median:Q", title="Mediana dni"),
    alt.Tooltip("q1:Q", title="1. kwartyl"),
    alt.Tooltip("q3:Q", title="3. kwartyl"),
    alt.Tooltip("bills:Q", title="Projekty"),
]
show(
    (
        base.mark_rule(color=series_color(), strokeWidth=2).encode(
            x=alt.X("q1:Q", title="Dni (mediana i rozstęp międzykwartylowy)"),
            x2="q3:Q",
            tooltip=tooltip,
        )
        + base.mark_point(color=series_color(), filled=True, size=90).encode(
            x="median:Q", tooltip=tooltip
        )
    ).properties(height=rows_height(len(DURATIONS)))
)
data_view(durations.select("phase_label", "median", "q1", "q3", "bills"))

st.subheader("Głosowanie końcowe: linie klubów")
lines = query(
    """
    select club, line, count(*) as bills
    from (
        select unnest(final_vote_clubs_for) as club, 'za' as line from marts.obt_sejm__legislative_process where term = $1
        union all
        select unnest(final_vote_clubs_against), 'przeciw' from marts.obt_sejm__legislative_process where term = $1
        union all
        select unnest(final_vote_clubs_abstained), 'wstrzymał się' from marts.obt_sejm__legislative_process where term = $1
        union all
        select unnest(final_vote_clubs_split), 'bez linii' from marts.obt_sejm__legislative_process where term = $1
    )
    group by all
    """,
    [term],
)
st.caption(
    "Linia klubu w III czytaniu wszystkich projektów kadencji (większość obecnych członków). "
    "Filtr wnioskodawcy nie dotyczy tego wykresu."
)
if not lines.is_empty():
    big = (
        lines.group_by("club")
        .agg(pl.col("bills").sum())
        .filter(pl.col("bills") >= 20)["club"]
    )
    lines = lines.filter(pl.col("club").is_in(big.to_list()))
    show(
        alt.Chart(lines)
        .mark_bar(height={"band": 0.8}, stroke="white", strokeWidth=2)
        .encode(
            y=alt.Y(
                "club:N",
                title=None,
                sort=alt.EncodingSortField("bills", op="sum", order="descending"),
                axis=alt.Axis(labelOverlap=False),
            ),
            x=alt.X(
                "bills:Q",
                stack="normalize",
                title="Udział głosowań końcowych",
                axis=alt.Axis(format="%"),
            ),
            # Diverging: for (blue) vs against (red), neutral greys between.
            color=alt.Color(
                "line:N",
                scale=alt.Scale(
                    domain=["za", "wstrzymał się", "bez linii", "przeciw"],
                    range=["#257de0", "#c2c2c2", "#8a8a8a", "#ec4647"],
                ),
                legend=legend_top(),
            ),
            order=alt.Order("line_order:Q"),
            tooltip=[
                alt.Tooltip("club:N", title="Klub"),
                alt.Tooltip("line:N", title="Linia"),
                alt.Tooltip("bills:Q", title="Projekty"),
            ],
        )
        .transform_calculate(
            line_order="indexof(['za', 'wstrzymał się', 'bez linii', 'przeciw'], datum.line)"
        )
        .properties(height=rows_height(len(big), legend_room=LEGEND_TOP_ROOM))
    )
    data_view(lines.pivot(on="line", index="club", values="bills").fill_null(0))

st.subheader("Zamrażarka: projekty w toku bez ruchu")
bills = bills.with_columns(pl.col("print_number").fill_null("–"))
frozen = bills.filter(pl.col("is_open")).sort(
    "days_since_last_activity", descending=True, nulls_last=True
)
st.dataframe(
    frozen.select(
        "print_number",
        "title",
        "initiator_label",
        "stage_label",
        "receipt_date",
        "last_activity_date",
        "days_since_last_activity",
        "sponsor_clubs_list",
        "committees_list",
    ),
    hide_index=True,
    width="stretch",
    column_config={
        "print_number": "Druk",
        "title": st.column_config.TextColumn("Tytuł", width="large"),
        "initiator_label": "Wnioskodawca",
        "stage_label": "Etap",
        "receipt_date": st.column_config.DateColumn("Wpływ", format="DD.MM.YYYY"),
        "last_activity_date": st.column_config.DateColumn(
            "Ostatni krok", format="DD.MM.YYYY"
        ),
        "days_since_last_activity": st.column_config.NumberColumn("Dni bez ruchu"),
        "sponsor_clubs_list": "Kluby wnioskodawców",
        "committees_list": "Komisje",
    },
)

with st.expander("Wszystkie projekty"):
    st.dataframe(
        bills.select(
            "print_number",
            "title",
            "initiator_label",
            "stage_label",
            "outcome_label",
            "receipt_date",
            "lifecycle_end_date",
            "days_total",
            "eli",
        ),
        hide_index=True,
        width="stretch",
        column_config={
            "print_number": "Druk",
            "title": st.column_config.TextColumn("Tytuł", width="large"),
            "initiator_label": "Wnioskodawca",
            "stage_label": "Etap",
            "outcome_label": "Wynik",
            "receipt_date": st.column_config.DateColumn("Wpływ", format="DD.MM.YYYY"),
            "lifecycle_end_date": st.column_config.DateColumn(
                "Koniec", format="DD.MM.YYYY"
            ),
            "days_total": "Dni",
            "eli": "ELI",
        },
    )
