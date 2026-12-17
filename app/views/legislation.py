import altair as alt
import polars as pl
import streamlit as st
from common import (
    AXIS_ROOM,
    LEGEND_TOP_ROOM,
    data_view,
    fmt_int,
    ink_color,
    legend_top,
    query,
    rows_height,
    series_color,
    show,
    side_scale,
    term_filter,
)

STAGES = {
    "awaiting_print": "czeka na druk",
    "awaiting_referral": "czeka na skierowanie",
    "awaiting_first_reading": "czeka na I czytanie",
    "in_committee": "w komisji",
    "awaiting_second_reading": "po sprawozdaniu komisji, czeka na II czytanie",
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
# Where a bill can freeze: the stages before II reading, one panel of the chart each, with
# the short name of its median in the table.
FREEZER_PANELS = {
    "Czeka na I czytanie": ["awaiting_referral", "awaiting_first_reading"],
    "W komisjach": ["in_committee"],
    "Po sprawozdaniu, czeka na II czytanie": ["awaiting_second_reading"],
}
PANEL_MEDIANS = ["I czyt.", "komisje", "II czyt."]
SIDES = {
    "deputies_coalition": "koalicja",
    "deputies_opposition": "opozycja",
    "deputies_mixed": "mieszane",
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

st.subheader("Zamrażarka: projekty, nad którymi Sejm nie pracuje")
frozen_after = bills["frozen_after_days"][0]
st.caption(
    f"Projekt mrożony ma numer druku, nie doszedł do II czytania, a Sejm od co najmniej "
    f"{frozen_after} dni nic z nim nie zrobił. Za pracę Sejmu liczą się skierowania, czytania, "
    "głosowania, sprawozdania, posiedzenia komisji z tym drukiem w porządku obrad i opinie "
    "samorządów. Stanowisko rządu się nie liczy. "
    f"Próg {frozen_after} dni, czyli około pół roku, to arbitralny wybór."
)

waiting = bills.filter(pl.col("is_open")).with_columns(
    pl.col("current_stage")
    .replace_strict(
        {stage: panel for panel, stages in FREEZER_PANELS.items() for stage in stages},
        default=None,
    )
    .alias("panel")
)
# A term without a coalition in the seed has no sides, so none of its bills is here.
sponsored = bills.filter(
    pl.col("initiator").is_in(list(SIDES)) & pl.col("print_number").is_not_null()
).with_columns(
    pl.col("initiator").replace_strict(SIDES, default=None).alias("side"),
    # A bill of both sides belongs to no club, so "mieszane" is the same in both groupings.
    pl.when(pl.col("initiator") == "deputies_mixed")
    .then(pl.lit("mieszane"))
    .otherwise(pl.col("sponsor_main_club_id").fill_null("remis klubów"))
    .alias("club"),
)

if sponsored.is_empty():
    st.info(
        "Podział na koalicję, opozycję i kluby dotyczy tylko projektów poselskich z drukiem, "
        "a w wybranych danych takich nie ma."
    )
else:
    by_club = (
        st.radio("Grupuj według", ["Koalicja / opozycja", "Klub"], horizontal=True)
        == "Klub"
    )
    group = "club" if by_club else "side"
    coalition = query(
        "select distinct club_id from seeds.coalition_clubs where term = $1", [term]
    )["club_id"].to_list()
    sponsored = sponsored.join(
        waiting.select("bill_key", "panel"), on="bill_key", how="left"
    )
    summary = (
        sponsored.group_by(group)
        .agg(
            pl.len().alias("bills"),
            pl.col("panel").count().alias("waiting"),
            pl.col("is_frozen").sum().alias("frozen"),
            pl.col("is_frozen").mean().round(2).alias("frozen_pct"),
            (pl.col("was_ever_frozen") & ~pl.col("is_frozen")).sum().alias("unfrozen"),
            pl.col("was_ever_frozen").count().alias("old_enough"),
            pl.col("was_ever_frozen").mean().round(2).alias("ever_frozen_pct"),
            *[
                pl.col("days_without_sejm_work")
                .filter(pl.col("panel") == panel)
                .median()
                .alias(panel)
                for panel in FREEZER_PANELS
            ],
        )
        # Coalition first; the sides in their fixed order, the clubs by the number of bills.
        .sort(
            pl.col(group).is_in(["koalicja", *coalition]).not_(),
            pl.col(group) == "mieszane",
            -pl.col("bills").cast(pl.Int64),
            group,
        )
    )
    st.dataframe(
        summary,
        hide_index=True,
        width="stretch",
        column_config={
            group: "Klub" if by_club else "Wnioskodawcy",
            "bills": st.column_config.NumberColumn(
                "Projekty", help="Projekty poselskie z numerem druku."
            ),
            "waiting": st.column_config.NumberColumn(
                "Stoją", help="W toku, przed II czytaniem."
            ),
            "frozen": st.column_config.NumberColumn(
                "Mrożone teraz",
                help=f"Sejm nie pracuje nad nimi od co najmniej {frozen_after} dni.",
            ),
            "frozen_pct": st.column_config.NumberColumn(
                "Teraz, %", format="percent", help="Mrożone teraz / wszystkie projekty."
            ),
            "unfrozen": st.column_config.NumberColumn(
                "Wcześniej",
                help=(
                    f"Miały przed II czytaniem przerwę co najmniej {frozen_after} dni, ale już "
                    "się skończyła: Sejm wrócił do projektu albo projekt wycofano."
                ),
            ),
            "old_enough": st.column_config.NumberColumn(
                f"Mają {frozen_after} dni",
                help=(
                    f"Wpłynęły co najmniej {frozen_after} dni temu. Młodszy projekt nie mógł "
                    "jeszcze zostać zamrożony."
                ),
            ),
            "ever_frozen_pct": st.column_config.NumberColumn(
                "Choć raz, %",
                format="percent",
                help=(
                    "Mrożone choć raz: (mrożone teraz + wcześniej) / projekty, które mają co "
                    f"najmniej {frozen_after} dni."
                ),
            ),
            **{
                panel: st.column_config.NumberColumn(
                    f"Mediana: {short}",
                    format="%.0f",
                    help=f"Dni bez pracy Sejmu, mediana projektów na etapie: {panel}.",
                )
                for panel, short in zip(FREEZER_PANELS, PANEL_MEDIANS, strict=True)
            },
        },
    )

    example = summary.filter(pl.col("old_enough") > 0).head(1).to_dicts()
    st.caption(
        "„Choć raz” łączy projekty mrożone teraz i te, które były mrożone wcześniej, ale Sejm do "
        "nich wrócił. To odsetek projektów, które mają już co najmniej "
        f"{frozen_after} dni, bo młodszy nie mógł jeszcze zostać zamrożony."
        + "".join(
            f" Przykład, {row[group]}: ({row['frozen']} teraz + {row['unfrozen']} wcześniej) "
            f"/ {row['old_enough']} = {row['ever_frozen_pct']:.0%}."
            for row in example
        )
    )

    no_print = bills.filter(
        pl.col("is_open")
        & (pl.col("applicant_type") == "DEPUTIES")
        & pl.col("print_number").is_null()
    ).height
    st.caption(
        "Kropka to projekt, który nadal stoi, gruba kreska to mediana grupy, linia "
        f"przerywana to próg {frozen_after} dni, w nawiasie liczba projektów. Projekty, które "
        "ruszyły, znikają z wykresu, więc o traktowaniu klubów więcej mówi kolumna „Choć raz”."
        + (
            " Klub projektu to ten, którego posłowie złożyli najwięcej podpisów; przy równej "
            "liczbie to „remis klubów”. „Mieszane” podpisali posłowie koalicji i opozycji."
            if by_club
            else ""
        )
        + (
            f" Bez {fmt_int(no_print)} projektów poselskich czekających na druk: ich "
            "wnioskodawców poznajemy dopiero z druku."
            if no_print
            else ""
        )
    )
    dots = sponsored.filter(pl.col("panel").is_not_null()).select(
        "print_number",
        "title",
        "side",
        "sponsor_clubs_list",
        "panel",
        "days_without_sejm_work",
        "last_sejm_work_date",
        "last_sejm_work_type",
        pl.col(group).alias("group"),
    )
    longest = max(dots["days_without_sejm_work"].to_list(), default=frozen_after)
    days = alt.X(
        "days_without_sejm_work:Q",
        title="Dni bez pracy Sejmu",
        # one scale for all panels, so that they compare
        scale=alt.Scale(domain=[0, longest], nice=True),
        axis=alt.Axis(tickCount=10),
    )
    for panel in FREEZER_PANELS:
        points = dots.filter(pl.col("panel") == panel)
        if points.is_empty():
            continue
        points = points.with_columns(
            pl.format("{} ({})", "group", pl.len().over("group")).alias("row"),
            # spread the dots of a row over five lanes: many bills wait the same time
            (
                pl.int_range(pl.len()).over("group", order_by="days_without_sejm_work")
                % 5
            ).alias("lane"),
        )
        rows = [
            row
            for g in summary[group]
            for row in points.filter(pl.col("group") == g)["row"].unique()
        ]
        st.markdown(f"**{panel}**")
        base = alt.Chart(points).encode(
            y=alt.Y(
                "row:N",
                sort=rows,
                title=None,
                axis=alt.Axis(labelLimit=200, labelOverlap=False),
            )
        )
        show(
            (
                base.mark_circle(size=70, opacity=0.75).encode(
                    x=days,
                    yOffset=alt.YOffset(
                        "lane:O", scale=alt.Scale(domain=list(range(5)))
                    ),
                    color=alt.Color(
                        "side:N",
                        scale=side_scale(),
                        # in the other view the rows name the sides
                        legend=legend_top() if by_club else None,
                    ),
                    tooltip=[
                        alt.Tooltip("print_number:N", title="Druk"),
                        alt.Tooltip("title:N", title="Tytuł"),
                        alt.Tooltip(
                            "sponsor_clubs_list:N", title="Kluby wnioskodawców"
                        ),
                        alt.Tooltip(
                            "days_without_sejm_work:Q", title="Dni bez pracy Sejmu"
                        ),
                        alt.Tooltip(
                            "last_sejm_work_date:T",
                            title="Ostatnia praca Sejmu",
                            format="%d.%m.%Y",
                        ),
                        alt.Tooltip("last_sejm_work_type:N", title="Rodzaj"),
                    ],
                )
                + base.mark_tick(color=ink_color(), thickness=3, size=34).encode(
                    x=alt.X("median(days_without_sejm_work):Q"),
                    tooltip=[
                        alt.Tooltip("row:N", title="Grupa"),
                        alt.Tooltip(
                            "median(days_without_sejm_work):Q", title="Mediana dni"
                        ),
                    ],
                )
                + alt.Chart(pl.DataFrame({"days": [frozen_after]}))
                .mark_rule(color=ink_color(), strokeDash=[6, 4], strokeWidth=1.5)
                .encode(
                    x="days:Q", tooltip=alt.Tooltip("days:Q", title="Próg mrożenia")
                )
            ).properties(
                # taller rows than a bar's: each holds five lanes of dots
                height=44 * len(rows) + AXIS_ROOM + (LEGEND_TOP_ROOM if by_club else 0)
            )
        )

bills = bills.with_columns(pl.col("print_number").fill_null("–"))
st.markdown("**Projekty przed II czytaniem**")
st.dataframe(
    waiting.filter(
        pl.col("panel").is_not_null() | (pl.col("current_stage") == "awaiting_print")
    )
    .sort("days_without_sejm_work", descending=True)
    .select(
        pl.col("print_number").fill_null("–"),
        "title",
        "days_without_sejm_work",
        "initiator_label",
        # Who signed is known from the print; the other applicants have no clubs at all.
        pl.when(pl.col("applicant_type") != "DEPUTIES")
        .then(pl.lit("nie dotyczy"))
        .when(pl.col("sponsor_clubs_count") > 0)
        .then(pl.col("sponsor_clubs_list"))
        .when(pl.col("initiator") == "deputies_unaffiliated")
        .then(pl.lit("niezrzeszeni"))
        .otherwise(pl.lit("brak danych"))
        .alias("sponsor_clubs_list"),
        "stage_label",
        pl.col("is_frozen")
        .replace_strict({True: "tak", False: "nie"}, default="bez druku")
        .alias("is_frozen"),
        "last_sejm_work_date",
        "last_sejm_work_type",
        "receipt_date",
        "committees_list",
    ),
    hide_index=True,
    width="stretch",
    column_config={
        "print_number": "Druk",
        "title": st.column_config.TextColumn("Tytuł", width="medium"),
        "initiator_label": "Wnioskodawca",
        "sponsor_clubs_list": st.column_config.TextColumn(
            "Kluby wnioskodawców",
            help=(
                "Brak danych: projekt poselski bez druku, podpisy poznajemy dopiero z druku. "
                "Nie dotyczy: projektu nie złożyli posłowie."
            ),
        ),
        "stage_label": "Etap",
        "days_without_sejm_work": st.column_config.NumberColumn("Dni bez pracy"),
        "is_frozen": "Mrożony",
        "last_sejm_work_date": st.column_config.DateColumn(
            "Ostatnia praca Sejmu", format="DD.MM.YYYY"
        ),
        "last_sejm_work_type": "Rodzaj",
        "receipt_date": st.column_config.DateColumn("Wpływ", format="DD.MM.YYYY"),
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
