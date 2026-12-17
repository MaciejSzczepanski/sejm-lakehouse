import altair as alt
import polars as pl
import streamlit as st
from common import data_view, fmt_int, query, series_color, show, term_filter

term = term_filter()

st.title("Sejm w liczbach")
st.caption(
    "Warstwa prezentacji nad martami dbt (schemat `marts` w hurtowni DuckLake). "
    "Dane odświeżają się w aplikacji co 15 minut; wybór kadencji w panelu bocznym "
    "obowiązuje na wszystkich stronach."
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
cols[0].metric("Głosowania", fmt_int(totals["votings"]))
cols[1].metric("Wystąpienia na sali", fmt_int(totals["statements"]))
cols[2].metric("Interpelacje i zapytania", fmt_int(totals["inquiries"]))
cols[3].metric(
    "Projekty ustaw",
    fmt_int(totals["bills"]),
    help="Projekty w rejestrze (stg_sejm__bills); w tym uchwalone i podpisane.",
)
cols[4].metric("Posiedzenia komisji", fmt_int(totals["committee_meetings"]))
if totals["bills"]:
    st.caption(
        f"Z {fmt_int(totals['bills'])} projektów ustaw weszło w życie {fmt_int(totals['enacted'])}."
    )

st.subheader("Aktywność miesiąc po miesiącu")
monthly = query(
    """
    select 'Głosowania' as activity, date_trunc('month', voted_date)::date as month,
           count(distinct (sitting_number, voting_number)) as n
    from marts.obt_sejm__club_voting_comparison where term = $1 group by all
    union all
    select 'Wystąpienia na sali', date_trunc('month', sitting_date)::date, count(*)
    from marts.obt_sejm__statements where term = $1 and not is_proceedings_record group by all
    union all
    select 'Interpelacje i zapytania', date_trunc('month', receipt_date)::date, count(*)
    from marts.obt_sejm__inquiry where term = $1 and is_inquiry_row group by all
    union all
    select 'Posiedzenia komisji', date_trunc('month', meeting_date)::date, count(*)
    from marts.obt_sejm__committee_sittings where term = $1 and is_meeting_row group by all
    union all
    select 'Projekty ustaw (wpływ)', date_trunc('month', receipt_date)::date, count(*)
    from marts.obt_sejm__legislative_process where term = $1 group by all
    order by activity, month
    """,
    [term],
)

if monthly.is_empty():
    st.info("Brak danych dla tej kadencji.")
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
                    alt.Tooltip("activity:N", title="Co"),
                    alt.Tooltip("yearmonth(month):T", title="Miesiąc", format="%m.%Y"),
                    alt.Tooltip("n:Q", title="Liczba", format=",d"),
                ],
            )
            .properties(height=110)
        )
    data_view(monthly.pivot(on="activity", index="month", values="n").sort("month"))

st.subheader("Świeżość danych")
freshness = query(
    """
    select 'obt_sejm__club_voting_comparison' as mart, 'ostatnie głosowanie' as what, max(voted_date) as last_date
    from marts.obt_sejm__club_voting_comparison where term = $1
    union all select 'obt_sejm__statements', 'ostatni dzień posiedzenia', max(sitting_date)
    from marts.obt_sejm__statements where term = $1
    union all select 'obt_sejm__inquiry', 'ostatni wpływ', max(receipt_date)
    from marts.obt_sejm__inquiry where term = $1
    union all select 'obt_sejm__committee_sittings', 'ostatnie posiedzenie z zapisem', max(meeting_date)
    from marts.obt_sejm__committee_sittings where term = $1
    union all select 'obt_sejm__legislative_process', 'stan na (as_of_date)', max(as_of_date)
    from marts.obt_sejm__legislative_process where term = $1
    """,
    [term],
)
st.dataframe(
    freshness.with_columns(pl.col("last_date").cast(pl.Date)),
    hide_index=True,
    column_config={
        "mart": "Mart",
        "what": "Co",
        "last_date": st.column_config.DateColumn("Data", format="DD.MM.YYYY"),
    },
)
