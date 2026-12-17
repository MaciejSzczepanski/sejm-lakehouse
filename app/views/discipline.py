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

st.title("Dyscyplina klubowa")
st.caption(
    "Głosy posłów wbrew linii własnego klubu (`agg_sejm__deputy_daily_discipline`). Liczą się "
    "tylko głosy oddane (bez nieobecności) w głosowaniach, w których klub miał linię; głos "
    "„wbrew” to inna opcja niż linia. Klub po zmianie nazwy to nadal jeden klub. "
    "Niezrzeszeni (`niez.`) nie są klubem i nie mają linii, więc ich tu nie ma."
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
    st.info("Brak głosowań dla tej kadencji.")
    st.stop()
date_from, date_to = f2.slider(
    "Okres", min_value=bounds[0], max_value=bounds[1], value=bounds, format="MM.YYYY"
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
m1.metric("Głosy oddane w klubach z linią", fmt_int(total_votes))
m2.metric("Głosy wbrew linii", fmt_int(total_rebel))
m3.metric(
    "Udział głosów wbrew linii",
    fmt_pct(total_rebel / total_votes if total_votes else None, 2),
)

st.subheader("Kluby")
min_votes = st.number_input(
    "Pokaż kluby z co najmniej tyloma głosami", min_value=0, value=5000, step=1000
)
clubs = by_club.filter(pl.col("votes") >= min_votes).sort(
    "rebel_share", descending=True
)
if clubs.is_empty():
    st.info("Żaden klub nie spełnia warunku.")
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
                "rebel_share:Q", title="Głosy wbrew linii", axis=alt.Axis(format="%")
            ),
            color=alt.Color(
                "color_club:N",
                scale=club_scale(clubs["color_club"].unique()),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("club:N", title="Klub"),
                alt.Tooltip("rebel_share:Q", title="Wbrew linii", format=".2%"),
                alt.Tooltip("rebel_votes:Q", title="Głosy wbrew", format=",d"),
                alt.Tooltip("votes:Q", title="Głosy oddane", format=",d"),
                alt.Tooltip("deputies:Q", title="Posłowie"),
            ],
        )
        .properties(height=rows_height(len(clubs)))
    )
    data_view(clubs.drop("color_club"))

st.subheader("W czasie")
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
    "Kluby",
    largest,
    default=largest[:3],
    # the order of the options depends on the filters above; without a key a new order would
    # reset the choice
    key=f"discipline_trend_clubs_{term}",
)
trend = monthly.filter(pl.col("club").is_in(picked))
st.caption(
    "Domyślnie trzy największe kluby. Miesiące z mniej niż 100 głosami klubu są pominięte; "
    "w małym klubie kilka głosów wyraźnie zmienia udział."
)
if not largest:
    st.info("Za mało danych.")
elif trend.is_empty():
    st.info("Wybierz kluby do porównania.")
else:
    base = alt.Chart(trend).encode(
        x=alt.X("month:T", title=None, axis=alt.Axis(format="%m.%Y")),
        y=alt.Y("rebel_share:Q", title="Głosy wbrew linii", axis=alt.Axis(format="%")),
        color=alt.Color(
            "club:N", scale=club_scale(trend["club"].unique()), title="Klub"
        ),
        tooltip=[
            alt.Tooltip("club:N", title="Klub"),
            alt.Tooltip("month:T", title="Miesiąc", format="%m.%Y"),
            alt.Tooltip("rebel_share:Q", title="Wbrew linii", format=".2%"),
            alt.Tooltip("rebel_votes:Q", title="Głosy wbrew", format=",d"),
            alt.Tooltip("votes:Q", title="Głosy oddane", format=",d"),
        ],
    )
    points = base.mark_point(size=60, filled=True).encode(
        shape=alt.Shape(
            "club:N", scale=club_shapes(trend["club"].unique()), title="Klub"
        )
    )
    show((base.mark_line(strokeWidth=2) + points).properties(height=420))
    data_view(trend.pivot(on="club", index="month", values="rebel_share").sort("month"))

st.subheader("Posłowie")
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
    "Min. głosów oddanych posła", min_value=0, value=200, step=50
)
shown = deputies.filter(pl.col("votes") >= min_dep_votes)
st.dataframe(
    shown,
    hide_index=True,
    width="stretch",
    column_config={
        "deputy_id": None,
        "deputy_name": "Poseł",
        "clubs": "Klub(y)",
        "votes": st.column_config.NumberColumn("Głosy oddane", format="localized"),
        "rebel_votes": st.column_config.NumberColumn("Wbrew linii", format="localized"),
        "rebel_share": st.column_config.ProgressColumn(
            "Udział wbrew",
            format="percent",
            min_value=0.0,
            max_value=shown.select(pl.col("rebel_share").max()).item() or 1.0,
        ),
    },
)

st.subheader("Głosowania wbrew linii wybranego posła")
names = shown.drop_nulls("deputy_name").sort("deputy_name")
if names.is_empty():
    st.stop()
deputy_id = st.selectbox(
    "Poseł",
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
        "voted_at": st.column_config.DatetimeColumn("Kiedy", format="DD.MM.YYYY HH:mm"),
        "sitting_number": "Pos.",
        "voting_number": "Nr",
        "club": st.column_config.TextColumn(
            "Klub", help="Pod nazwą z dnia głosowania."
        ),
        "vote": "Głos posła",
        "club_line": "Linia klubu",
        "club_fraction": st.column_config.NumberColumn(
            "Spójność klubu", format="percent"
        ),
        "title": st.column_config.TextColumn("Tytuł", width="large"),
        "topic": st.column_config.TextColumn("Temat", width="large"),
    },
)
