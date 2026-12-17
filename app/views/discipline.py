import altair as alt
import polars as pl
import streamlit as st
from common import (
    club_scale,
    club_shapes,
    data_view,
    fmt_int,
    fmt_pct,
    fold_club,
    line_kind_filter,
    query,
    rows_height,
    show,
    term_filter,
)

term = term_filter()

st.title("Club discipline")
st.caption(
    "How often deputies vote against the line of their own club (`agg_sejm__deputy_daily_discipline`). "
    "Only votes cast count (absences do not), in votings in which the club had a line; a rebel vote "
    "is any choice other than the line. A renamed club is still one club. Deputies outside any club "
    "(`niez.`) have no line, so they are not here."
)

f1, f2 = st.columns([2, 3])
stem, suffix = line_kind_filter(f1)
line = f"voting_line_{stem}{suffix}"
votes_col = f"votes_line_{stem}{suffix}_count"
rebel_col = f"rebel_votes_line_{stem}{suffix}_count"

bounds = query(
    "select min(voted_date), max(voted_date) from marts.agg_sejm__deputy_daily_discipline where term = $1",
    [term],
).row(0)
if bounds[0] is None:
    st.info("No votings for this term.")
    st.stop()
date_from, date_to = f2.slider(
    "Period", min_value=bounds[0], max_value=bounds[1], value=bounds, format="MMM YYYY"
)

# Shared source: the days on which the deputy cast a vote and the club had a line.
BASE = f"""
    from marts.agg_sejm__deputy_daily_discipline
    where term = $1 and voted_date between $2 and $3 and {votes_col} > 0
"""
params = [term, date_from, date_to]

by_club = query(
    f"""
    select club_id as club, sum({votes_col}) as votes, sum({rebel_col}) as rebel_votes,
           count(distinct deputy_id) as deputies
    {BASE}
    group by all
    """,
    params,
).with_columns((pl.col("rebel_votes") / pl.col("votes")).alias("rebel_share"))

total_votes, total_rebel = by_club.select(pl.col("votes", "rebel_votes").sum()).row(0)
m1, m2, m3 = st.columns(3)
m1.metric("Votes cast in clubs with a line", fmt_int(total_votes))
m2.metric("Rebel votes", fmt_int(total_rebel))
m3.metric(
    "Share of rebel votes",
    fmt_pct(total_rebel / total_votes if total_votes else None, 2),
)

st.subheader("Clubs")
min_votes = st.number_input(
    "Show clubs with at least this many votes", min_value=0, value=5000, step=1000
)
clubs = by_club.filter(pl.col("votes") >= min_votes).sort(
    "rebel_share", descending=True
)
if clubs.is_empty():
    st.info("No club meets the condition.")
else:
    clubs = clubs.with_columns(fold_club("club").alias("color_club"))
    show(
        alt.Chart(clubs)
        .mark_bar(
            cornerRadiusTopRight=4, cornerRadiusBottomRight=4, height={"band": 0.8}
        )
        .encode(
            y=alt.Y("club:N", sort="-x", title=None),
            x=alt.X(
                "rebel_share:Q", title="Share of rebel votes", axis=alt.Axis(format="%")
            ),
            color=alt.Color(
                "color_club:N",
                scale=club_scale(clubs["color_club"].unique()),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("club:N", title="Club"),
                alt.Tooltip(
                    "rebel_share:Q", title="Share of rebel votes", format=".2%"
                ),
                alt.Tooltip("rebel_votes:Q", title="Rebel votes", format=",d"),
                alt.Tooltip("votes:Q", title="Votes cast", format=",d"),
                alt.Tooltip("deputies:Q", title="Deputies"),
            ],
        )
        .properties(height=rows_height(len(clubs)))
    )
    data_view(clubs.drop("color_club"))

st.subheader("Over time")
monthly = query(
    f"""
    select date_trunc('month', voted_date)::date as month, club_id as club,
           sum({votes_col}) as votes, sum({rebel_col}) as rebel_votes
    {BASE}
    group by all
    having sum({votes_col}) >= 100
    order by month
    """,
    params,
).with_columns((pl.col("rebel_votes") / pl.col("votes")).alias("rebel_share"))
largest = (
    monthly.group_by("club")
    .agg(pl.col("votes").sum())
    .sort(["votes", "club"], descending=[True, False])["club"]
    .to_list()
)
picked = st.multiselect(
    "Clubs",
    largest,
    default=largest[:3],
    # the order of the options depends on the filters above; without a key a new order would
    # reset the choice
    key=f"discipline_trend_clubs_{term}",
)
trend = monthly.filter(pl.col("club").is_in(picked))
st.caption(
    "The three largest clubs by default. Months with fewer than 100 votes of a club are left out; "
    "in a small club a few votes change the share visibly."
)
if not largest:
    st.info("Not enough data.")
elif trend.is_empty():
    st.info("Pick the clubs to compare.")
else:
    base = alt.Chart(trend).encode(
        x=alt.X("month:T", title=None, axis=alt.Axis(format="%b %Y")),
        y=alt.Y(
            "rebel_share:Q", title="Share of rebel votes", axis=alt.Axis(format="%")
        ),
        color=alt.Color(
            "club:N", scale=club_scale(trend["club"].unique()), title="Club"
        ),
        tooltip=[
            alt.Tooltip("club:N", title="Club"),
            alt.Tooltip("month:T", title="Month", format="%b %Y"),
            alt.Tooltip("rebel_share:Q", title="Share of rebel votes", format=".2%"),
            alt.Tooltip("rebel_votes:Q", title="Rebel votes", format=",d"),
            alt.Tooltip("votes:Q", title="Votes cast", format=",d"),
        ],
    )
    points = base.mark_point(size=60, filled=True).encode(
        shape=alt.Shape(
            "club:N", scale=club_shapes(trend["club"].unique()), title="Club"
        )
    )
    show((base.mark_line(strokeWidth=2) + points).properties(height=420))
    data_view(trend.pivot(on="club", index="month", values="rebel_share").sort("month"))

st.subheader("Deputies")
deputies = query(
    f"""
    select deputy_id, any_value(deputy_name) as deputy_name,
           string_agg(distinct club_id, ', ') as clubs,
           sum({votes_col}) as votes, sum({rebel_col}) as rebel_votes,
           sum({rebel_col}) / sum({votes_col}) as rebel_share
    {BASE}
    group by deputy_id
    order by rebel_votes desc
    """,
    params,
)
min_dep_votes = st.number_input(
    "Min. votes cast by the deputy", min_value=0, value=200, step=50
)
shown = deputies.filter(pl.col("votes") >= min_dep_votes)
st.dataframe(
    shown,
    hide_index=True,
    width="stretch",
    column_config={
        "deputy_id": None,
        "deputy_name": "Deputy",
        "clubs": "Club(s)",
        "votes": st.column_config.NumberColumn("Votes cast", format="localized"),
        "rebel_votes": st.column_config.NumberColumn("Rebel votes", format="localized"),
        "rebel_share": st.column_config.ProgressColumn(
            "Share of rebel votes",
            format="percent",
            min_value=0.0,
            max_value=shown.select(pl.col("rebel_share").max()).item() or 1.0,
        ),
    },
)

st.subheader("Rebel votes of a chosen deputy")
names = shown.drop_nulls("deputy_name").sort("deputy_name")
if names.is_empty():
    st.stop()
deputy_id = st.selectbox(
    "Deputy",
    names["deputy_id"].to_list(),
    format_func=dict(zip(names["deputy_id"], names["deputy_name"])).__getitem__,
)
votes = query(
    f"""
    select voted_at, sitting_number, voting_number, deputy_club as club, vote, {line} as club_line,
           voting_fraction{suffix} as club_fraction, title, topic
    from marts.obt_sejm__deputy_party_discipline
    where term = $1 and voted_date between $2 and $3 and deputy_id = $4
      and deputy_club = voting_club and deputy_club <> 'niez.'
      and {line} not in ('no_line', 'ABSENT') and vote <> 'ABSENT' and vote <> {line}
    order by voted_at desc
    """,
    [*params, deputy_id],
)
st.dataframe(
    votes,
    hide_index=True,
    width="stretch",
    column_config={
        "voted_at": st.column_config.DatetimeColumn("When", format="D MMM YYYY, HH:mm"),
        "sitting_number": "Sitting",
        "voting_number": "No.",
        "club": st.column_config.TextColumn(
            "Club", help="Under its name on the day of the voting."
        ),
        "vote": "Deputy's vote",
        "club_line": "Club line",
        "club_fraction": st.column_config.NumberColumn(
            "Club cohesion", format="percent"
        ),
        "title": st.column_config.TextColumn("Title", width="large"),
        "topic": st.column_config.TextColumn("Topic", width="large"),
    },
)
