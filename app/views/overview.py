import altair as alt
import polars as pl
import streamlit as st
from common import data_view, fmt_int, query, series_color, show, term_filter

term = term_filter()

st.title("Sejm in Numbers")
st.caption(
    "The Sejm is the lower house of the Polish parliament. This app shows its votings, bills, "
    "debates and committees from the dbt marts of a DuckLake warehouse (schema `marts`), built "
    "from the public Sejm API. Names, titles and quotes stay in Polish, as the Sejm publishes them."
)
st.caption(
    "The app picks up new data every 15 minutes. The term chosen in the sidebar applies to all pages."
)

totals = query(
    """
    select
        (select count(distinct (sitting_number, voting_number))
           from marts.obt_sejm__club_voting_comparison where term = $1) as votings,
        (select count(*) from marts.obt_sejm__statements
          where term = $1 and not is_proceedings_record) as statements,
        (select count(*) from marts.obt_sejm__inquiry where term = $1 and is_inquiry_row) as inquiries,
        (select count(*) from marts.obt_sejm__legislative_process where term = $1) as bills,
        (select count(*) from marts.obt_sejm__legislative_process
          where term = $1 and outcome = 'enacted') as enacted,
        (select count(*) from marts.obt_sejm__committee_sittings
          where term = $1 and is_meeting_row) as committee_meetings
    """,
    [term],
).row(0, named=True)

cols = st.columns(5)
cols[0].metric("Votings", fmt_int(totals["votings"]))
cols[1].metric("Statements in the chamber", fmt_int(totals["statements"]))
cols[2].metric("Inquiries", fmt_int(totals["inquiries"]))
cols[3].metric(
    "Bills",
    fmt_int(totals["bills"]),
    help="Bills in the register (stg_sejm__bills), the enacted ones included.",
)
cols[4].metric("Committee meetings", fmt_int(totals["committee_meetings"]))
if totals["bills"]:
    st.caption(
        f"Of {fmt_int(totals['bills'])} bills, {fmt_int(totals['enacted'])} were enacted."
    )

st.subheader("Activity month by month")
monthly = query(
    """
    select 'Votings' as activity, date_trunc('month', voted_date)::date as month,
           count(distinct (sitting_number, voting_number)) as n
    from marts.obt_sejm__club_voting_comparison where term = $1 group by all
    union all
    select 'Statements in the chamber', date_trunc('month', sitting_date)::date, count(*)
    from marts.obt_sejm__statements where term = $1 and not is_proceedings_record group by all
    union all
    select 'Inquiries', date_trunc('month', receipt_date)::date, count(*)
    from marts.obt_sejm__inquiry where term = $1 and is_inquiry_row group by all
    union all
    select 'Committee meetings', date_trunc('month', meeting_date)::date, count(*)
    from marts.obt_sejm__committee_sittings where term = $1 and is_meeting_row group by all
    union all
    select 'Bills submitted', date_trunc('month', receipt_date)::date, count(*)
    from marts.obt_sejm__legislative_process where term = $1 group by all
    order by activity, month
    """,
    [term],
)

if monthly.is_empty():
    st.info("No data for this term.")
else:
    # Measures of different scale: small multiples, each with its own y axis, sharing the
    # x domain so the months line up.
    first, last = monthly.select(
        pl.col("month").min().alias("first"), pl.col("month").max().alias("last")
    ).row(0)
    months = alt.Scale(domain=[first.isoformat(), last.isoformat()])
    for activity in monthly["activity"].unique(maintain_order=True):
        st.markdown(f"**{activity}**")
        show(
            alt.Chart(monthly.filter(pl.col("activity") == activity))
            .mark_bar(
                color=series_color(), cornerRadiusTopLeft=2, cornerRadiusTopRight=2
            )
            .encode(
                x=alt.X("yearmonth(month):T", title=None, scale=months),
                y=alt.Y("n:Q", title=None, axis=alt.Axis(tickCount=3)),
                tooltip=[
                    alt.Tooltip("activity:N", title="What"),
                    alt.Tooltip("yearmonth(month):T", title="Month", format="%b %Y"),
                    alt.Tooltip("n:Q", title="Count", format=",d"),
                ],
            )
            .properties(height=110)
        )
    data_view(monthly.pivot(on="activity", index="month", values="n").sort("month"))

st.subheader("Data freshness")
st.caption(
    "The latest event in each mart. Votings and statements come only with a sitting of the Sejm, so "
    "a gap of a few weeks is normal."
)
# Dates of events, never as_of_date: that is the build date, so it stays fresh even when the
# ingestion stops.
freshness = query(
    """
    select 'obt_sejm__club_voting_comparison' as mart, 'last voting' as what, max(voted_date) as last_date
    from marts.obt_sejm__club_voting_comparison where term = $1
    union all select 'obt_sejm__statements', 'last sitting day', max(sitting_date)
    from marts.obt_sejm__statements where term = $1
    union all select 'obt_sejm__inquiry', 'last inquiry received', max(receipt_date)
    from marts.obt_sejm__inquiry where term = $1
    union all select 'obt_sejm__committee_sittings', 'last meeting with a record', max(meeting_date)
    from marts.obt_sejm__committee_sittings where term = $1
    union all select 'obt_sejm__legislative_process', 'last stage of a bill', max(last_activity_date)
    from marts.obt_sejm__legislative_process where term = $1
    """,
    [term],
)
st.dataframe(
    freshness.with_columns(pl.col("last_date").cast(pl.Date)),
    hide_index=True,
    column_config={
        "mart": "Mart",
        "what": "What",
        "last_date": st.column_config.DateColumn("Date", format="D MMM YYYY"),
    },
)
