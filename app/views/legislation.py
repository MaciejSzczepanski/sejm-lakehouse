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
    "awaiting_print": "awaiting print",
    "awaiting_referral": "awaiting referral",
    "awaiting_first_reading": "awaiting first reading",
    "in_committee": "in committee",
    "awaiting_second_reading": "reported, awaiting second reading",
    "second_reading": "second reading",
    "at_senate": "in the Senate",
    "after_senate_position": "after the Senate's position",
    "at_president": "with the President",
    "at_tribunal": "at the Constitutional Tribunal",
    "vetoed": "vetoed (veto not voted on)",
    "signed": "signed",
    "rejected": "rejected",
    "veto_upheld": "veto upheld",
    "withdrawn": "withdrawn",
    "not_proceeded": "not proceeded with",
}
INITIATORS = {
    "government": "government",
    "deputies_coalition": "coalition deputies",
    "deputies_opposition": "opposition deputies",
    "deputies_mixed": "deputies of both sides",
    "deputies_unaffiliated": "unaffiliated deputies",
    "deputies_unknown": "deputies (side unknown)",
    "committee": "Sejm committee",
    "president": "President",
    "senate": "Senate",
    "citizens": "citizens",
}
OUTCOMES = {
    "enacted": "passed and signed",
    "open": "in progress",
    "rejected": "rejected",
    "veto_upheld": "veto upheld",
    "withdrawn": "withdrawn",
    "not_proceeded": "not proceeded with",
}
# Where a bill can freeze: the stages before the second reading, one panel of the chart each, with
# the short name of its median in the table.
FREEZER_PANELS = {
    "Awaiting first reading": ["awaiting_referral", "awaiting_first_reading"],
    "In committee": ["in_committee"],
    "Reported, awaiting second reading": ["awaiting_second_reading"],
}
PANEL_MEDIANS = ["1st reading", "committee", "2nd reading"]
SIDES = {
    "deputies_coalition": "coalition",
    "deputies_opposition": "opposition",
    "deputies_mixed": "mixed",
}
# Categorical slots, fixed per outcome (reference palette order).
OUTCOME_COLORS = ["#008a17", "#257de0", "#ec4647", "#6a4ce2", "#f2a600", "#9c9c9c"]

term = term_filter(
    query("select distinct term from marts.obt_sejm__legislative_process")[
        "term"
    ].to_list()
)

st.title("Legislative process")
st.caption(
    "Bills and their way through the Sejm, the Senate and to the President "
    "(`obt_sejm__legislative_process`, as of the last rebuild of the model)."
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
    "Applicant",
    [INITIATORS.get(i, i) for i in bills["initiator"].unique(maintain_order=True)],
    placeholder="all",
)
if initiators:
    bills = bills.filter(pl.col("initiator_label").is_in(initiators))

enacted = bills.filter(pl.col("outcome") == "enacted")
m = st.columns(4)
m[0].metric("Bills", fmt_int(len(bills)))
m[1].metric("Passed and signed", fmt_int(len(enacted)))
m[2].metric("In progress", fmt_int(bills["is_open"].sum()))
m[3].metric(
    "Median days to signature",
    fmt_int(enacted["days_total"].median()),
    help="From receipt to signature, bills passed and signed (days_total).",
)

st.subheader("Where the bills are")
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
        x=alt.X("bills:Q", title="Bills"),
        tooltip=[
            alt.Tooltip("stage_label:N", title="Stage"),
            alt.Tooltip("bills:Q", title="Bills"),
        ],
    )
    .properties(height=rows_height(len(stages)))
)
data_view(stages.select("stage_label", "bills"))

st.subheader("Fate of the bills by applicant")
st.caption(
    "Share of each applicant's bills that were enacted, are in progress or fell; the number of bills "
    "in brackets."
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
            title="Share of bills",
            axis=alt.Axis(format="%"),
        ),
        color=alt.Color(
            "outcome_label:N",
            scale=alt.Scale(domain=list(OUTCOMES.values()), range=OUTCOME_COLORS),
            legend=legend_top(),
        ),
        order=alt.Order("outcome_order:Q"),
        tooltip=[
            alt.Tooltip("initiator_label:N", title="Applicant"),
            alt.Tooltip("outcome_label:N", title="Outcome"),
            alt.Tooltip("bills:Q", title="Bills"),
            alt.Tooltip("initiator_bills:Q", title="All bills of the applicant"),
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

st.subheader("How long it takes")
DURATIONS = {
    "days_receipt_to_referral": "receipt → referral to first reading",
    "days_referral_to_first_reading": "referral → first reading",
    "days_in_committee": "first reading → committee report",
    "days_report_to_third_reading": "report → third reading",
    "days_in_senate": "in the Senate",
    "days_at_president": "with the President",
    "days_total": "receipt → signature (total)",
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
    alt.Tooltip("phase_label:N", title="Stage"),
    alt.Tooltip("median:Q", title="Median days"),
    alt.Tooltip("q1:Q", title="1st quartile"),
    alt.Tooltip("q3:Q", title="3rd quartile"),
    alt.Tooltip("bills:Q", title="Bills"),
]
show(
    (
        base.mark_rule(color=series_color(), strokeWidth=2).encode(
            x=alt.X("q1:Q", title="Days (median and interquartile range)"),
            x2="q3:Q",
            tooltip=tooltip,
        )
        + base.mark_point(color=series_color(), filled=True, size=90).encode(
            x="median:Q", tooltip=tooltip
        )
    ).properties(height=rows_height(len(DURATIONS)))
)
data_view(durations.select("phase_label", "median", "q1", "q3", "bills"))

st.subheader("Final vote: the lines of the clubs")
lines = query(
    """
    select club, line, count(*) as bills
    from (
        select unnest(final_vote_clubs_for) as club, 'for' as line from marts.obt_sejm__legislative_process where term = $1
        union all
        select unnest(final_vote_clubs_against), 'against' from marts.obt_sejm__legislative_process where term = $1
        union all
        select unnest(final_vote_clubs_abstained), 'abstained' from marts.obt_sejm__legislative_process where term = $1
        union all
        select unnest(final_vote_clubs_split), 'no line' from marts.obt_sejm__legislative_process where term = $1
    )
    group by all
    """,
    [term],
)
st.caption(
    "The club's line in the third reading of all bills of the term (majority of the members present). "
    "`niez.` stands for deputies outside any club. The applicant filter does not apply to this chart."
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
                title="Share of final votes",
                axis=alt.Axis(format="%"),
            ),
            # Diverging: for (blue) vs against (red), neutral greys between.
            color=alt.Color(
                "line:N",
                scale=alt.Scale(
                    domain=["for", "abstained", "no line", "against"],
                    range=["#257de0", "#c2c2c2", "#8a8a8a", "#ec4647"],
                ),
                legend=legend_top(),
            ),
            order=alt.Order("line_order:Q"),
            tooltip=[
                alt.Tooltip("club:N", title="Club"),
                alt.Tooltip("line:N", title="Line"),
                alt.Tooltip("bills:Q", title="Bills"),
            ],
        )
        .transform_calculate(
            line_order="indexof(['for', 'abstained', 'no line', 'against'], datum.line)"
        )
        .properties(height=rows_height(len(big), legend_room=LEGEND_TOP_ROOM))
    )
    data_view(lines.pivot(on="line", index="club", values="bills").fill_null(0))

st.subheader("The freezer: bills the Sejm is not working on")
frozen_after = bills["frozen_after_days"][0]
st.caption(
    "A frozen bill has a print number, has not reached the second reading, and the Sejm has done "
    f"nothing with it for at least {frozen_after} days. Work of the Sejm means referrals, readings, "
    "votings, reports, committee meetings with the print on the agenda and opinions of local "
    "governments. The government's position does not count. "
    f"The threshold of {frozen_after} days, about half a year, is an arbitrary choice."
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
    # A bill of both sides belongs to no club, so "mixed" is the same in both groupings.
    pl.when(pl.col("initiator") == "deputies_mixed")
    .then(pl.lit("mixed"))
    .otherwise(pl.col("sponsor_main_club_id").fill_null("tie between clubs"))
    .alias("club"),
)

if sponsored.is_empty():
    st.info(
        "The split into coalition, opposition and clubs covers only deputies' bills with a print, "
        "and the chosen data has none."
    )
else:
    by_club = (
        st.radio("Group by", ["Coalition / opposition", "Club"], horizontal=True)
        == "Club"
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
            pl.col(group).is_in(["coalition", *coalition]).not_(),
            pl.col(group) == "mixed",
            -pl.col("bills").cast(pl.Int64),
            group,
        )
    )
    st.dataframe(
        summary,
        hide_index=True,
        width="stretch",
        column_config={
            group: "Club" if by_club else "Sponsors",
            "bills": st.column_config.NumberColumn(
                "Bills", help="Deputies' bills with a print number."
            ),
            "waiting": st.column_config.NumberColumn(
                "Waiting", help="In progress, before the second reading."
            ),
            "frozen": st.column_config.NumberColumn(
                "Frozen now",
                help=f"The Sejm has not worked on them for at least {frozen_after} days.",
            ),
            "frozen_pct": st.column_config.NumberColumn(
                "Now, %", format="percent", help="Frozen now / all bills."
            ),
            "unfrozen": st.column_config.NumberColumn(
                "Earlier",
                help=(
                    f"Had a break of at least {frozen_after} days before the second reading, but it is over: "
                    "the Sejm returned to the bill or the bill was withdrawn."
                ),
            ),
            "old_enough": st.column_config.NumberColumn(
                f"{frozen_after}+ days old",
                help=(
                    f"Received at least {frozen_after} days ago. A younger bill cannot have been frozen yet."
                ),
            ),
            "ever_frozen_pct": st.column_config.NumberColumn(
                "Ever, %",
                format="percent",
                help=(
                    "Frozen at least once: (frozen now + earlier) / bills at least "
                    f"{frozen_after} days old."
                ),
            ),
            **{
                panel: st.column_config.NumberColumn(
                    f"Median: {short}",
                    format="%.0f",
                    help=f"Median days without work of the Sejm, bills at the stage: {panel}.",
                )
                for panel, short in zip(FREEZER_PANELS, PANEL_MEDIANS, strict=True)
            },
        },
    )

    example = summary.filter(pl.col("old_enough") > 0).head(1).to_dicts()
    st.caption(
        "“Ever” puts together the bills frozen now and those that were frozen earlier but the Sejm "
        f"returned to. It is a share of the bills at least {frozen_after} days old, because a younger "
        "one cannot have been frozen yet."
        + "".join(
            f" Example, {row[group]}: ({row['frozen']} now + {row['unfrozen']} earlier) "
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
        "A dot is a bill still waiting, the thick tick is the median of the group, the dashed line is "
        f"the threshold of {frozen_after} days, the number of bills is in brackets. Bills that moved "
        "on leave the chart, so the column “Ever” says more about how the clubs are treated."
        + (
            " The club of a bill is the one whose deputies gave the most signatures; an equal number is "
            "a “tie between clubs”. “Mixed” bills were signed by deputies of the coalition and the "
            "opposition."
            if by_club
            else ""
        )
        + (
            f" Without {fmt_int(no_print)} deputies' bills awaiting a print: their sponsors are known only "
            "from the print."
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
        title="Days without work of the Sejm",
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
                        alt.Tooltip("print_number:N", title="Print"),
                        alt.Tooltip("title:N", title="Title"),
                        alt.Tooltip("sponsor_clubs_list:N", title="Sponsors' clubs"),
                        alt.Tooltip(
                            "days_without_sejm_work:Q",
                            title="Days without work of the Sejm",
                        ),
                        alt.Tooltip(
                            "last_sejm_work_date:T",
                            title="Last work of the Sejm",
                            format="%-d %b %Y",
                        ),
                        alt.Tooltip("last_sejm_work_type:N", title="Kind of work"),
                    ],
                )
                + base.mark_tick(color=ink_color(), thickness=3, size=34).encode(
                    x=alt.X("median(days_without_sejm_work):Q"),
                    tooltip=[
                        alt.Tooltip("row:N", title="Group"),
                        alt.Tooltip(
                            "median(days_without_sejm_work):Q", title="Median days"
                        ),
                    ],
                )
                + alt.Chart(pl.DataFrame({"days": [frozen_after]}))
                .mark_rule(color=ink_color(), strokeDash=[6, 4], strokeWidth=1.5)
                .encode(
                    x="days:Q", tooltip=alt.Tooltip("days:Q", title="Freezer threshold")
                )
            ).properties(
                # taller rows than a bar's: each holds five lanes of dots
                height=44 * len(rows) + AXIS_ROOM + (LEGEND_TOP_ROOM if by_club else 0)
            )
        )

bills = bills.with_columns(pl.col("print_number").fill_null("–"))
st.markdown("**Bills before the second reading**")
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
        .then(pl.lit("not applicable"))
        .when(pl.col("sponsor_clubs_count") > 0)
        .then(pl.col("sponsor_clubs_list"))
        .when(pl.col("initiator") == "deputies_unaffiliated")
        .then(pl.lit("unaffiliated"))
        .otherwise(pl.lit("unknown"))
        .alias("sponsor_clubs_list"),
        "stage_label",
        pl.col("is_frozen")
        .replace_strict({True: "yes", False: "no"}, default="no print")
        .alias("is_frozen"),
        "last_sejm_work_date",
        "last_sejm_work_type",
        "receipt_date",
        "committees_list",
    ),
    hide_index=True,
    width="stretch",
    column_config={
        "print_number": "Print",
        "title": st.column_config.TextColumn("Title", width="medium"),
        "initiator_label": "Applicant",
        "sponsor_clubs_list": st.column_config.TextColumn(
            "Sponsors' clubs",
            help=(
                "Unknown: a deputies' bill without a print, the signatures are known only from the print. "
                "Not applicable: the bill was not submitted by deputies."
            ),
        ),
        "stage_label": "Stage",
        "days_without_sejm_work": st.column_config.NumberColumn("Days without work"),
        "is_frozen": "Frozen",
        "last_sejm_work_date": st.column_config.DateColumn(
            "Last work of the Sejm", format="D MMM YYYY"
        ),
        "last_sejm_work_type": "Kind of work",
        "receipt_date": st.column_config.DateColumn("Received", format="D MMM YYYY"),
        "committees_list": "Committees",
    },
)

with st.expander("All bills"):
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
            "print_number": "Print",
            "title": st.column_config.TextColumn("Title", width="large"),
            "initiator_label": "Applicant",
            "stage_label": "Stage",
            "outcome_label": "Outcome",
            "receipt_date": st.column_config.DateColumn(
                "Received", format="D MMM YYYY"
            ),
            "lifecycle_end_date": st.column_config.DateColumn(
                "End", format="D MMM YYYY"
            ),
            "days_total": "Days",
            "eli": "ELI",
        },
    )
