import altair as alt
import polars as pl
import streamlit as st
from common import (
    CLUB_SLOTS,
    SEQUENTIAL_SCHEME,
    club_scale,
    club_shapes,
    data_view,
    fmt_int,
    fmt_pct,
    line_kind_filter,
    query,
    show,
    term_filter,
)

term = term_filter()

st.title("Club agreement in votings")
st.caption(
    "How often two clubs had the same line in a voting (`agg_sejm__club_pair_votings`). The "
    "denominator is the votings in which both clubs had a line; shares are computed from sums, "
    "not averaged. `niez.` stands for the deputies outside any club."
)

f1, f2, f3 = st.columns([2, 1, 2])
stem, suffix = line_kind_filter(f1)
min_both = f2.number_input(
    "Min. shared votings",
    min_value=1,
    value=50,
    step=10,
    help="Pairs with fewer votings in which both clubs had a line are not shown.",
)
both_col = f"both_{stem}_lines{suffix}_count"
same_col = f"same_{stem}_line{suffix}_count"

bounds = query(
    "select min(first_voting_date) lo, max(last_voting_date) hi "
    "from marts.agg_sejm__club_pair_votings where term = $1",
    [term],
).row(0)
if bounds[0] is None:
    st.info("No votings for this term.")
    st.stop()
date_from, date_to = f3.slider(
    "Period (sittings)",
    min_value=bounds[0],
    max_value=bounds[1],
    value=bounds,
    format="MMM YYYY",
)

pairs = query(
    f"""
    select club, compared_club,
           sum(votings_count) as votings,
           sum({both_col}) as both_lines,
           sum({same_col}) as same_line,
           sum({same_col}) / nullif(sum({both_col}), 0) as same_share
    from marts.agg_sejm__club_pair_votings
    where term = $1 and first_voting_date between $2 and $3
    group by all
    """,
    [term, date_from, date_to],
)

club_votings = (
    pairs.group_by("club")
    .agg(pl.col("both_lines").max().alias("n"))
    # by name on a tie: options in a changed order would reset the choice of clubs
    .sort(["n", "club"], descending=[True, False])
)
default_clubs = club_votings.filter(pl.col("n") >= 200)["club"].to_list()
clubs = st.multiselect("Clubs", club_votings["club"].to_list(), default=default_clubs)

st.subheader("Agreement matrix")
matrix = pairs.filter(
    pl.col("club").is_in(clubs)
    & pl.col("compared_club").is_in(clubs)
    & (pl.col("both_lines") >= min_both)
)
order = club_votings.filter(pl.col("club").is_in(clubs))["club"].to_list()
if matrix.is_empty():
    st.info("No pairs meet the conditions.")
else:
    heat = (
        alt.Chart(matrix)
        .mark_rect(stroke="white", strokeWidth=2)
        .encode(
            x=alt.X(
                "compared_club:N",
                sort=order,
                title=None,
                axis=alt.Axis(labelAngle=-40, labelOverlap=False),
            ),
            y=alt.Y(
                "club:N", sort=order, title=None, axis=alt.Axis(labelOverlap=False)
            ),
            color=alt.Color(
                "same_share:Q",
                scale=alt.Scale(scheme=SEQUENTIAL_SCHEME, domain=[0, 1]),
                legend=alt.Legend(title="Same line", format="%"),
            ),
            tooltip=[
                alt.Tooltip("club:N", title="Club"),
                alt.Tooltip("compared_club:N", title="Compared with"),
                alt.Tooltip("same_share:Q", title="Same line", format=".1%"),
                alt.Tooltip("same_line:Q", title="Votings in agreement", format=",d"),
                alt.Tooltip(
                    "both_lines:Q", title="Both clubs with a line", format=",d"
                ),
            ],
        )
        .properties(height=max(260, 34 * len(order)))
    )
    show(heat)
    data_view(
        matrix.pivot(on="compared_club", index="club", values="same_share")
        .select(["club", *[c for c in order if c in matrix["compared_club"].to_list()]])
        .sort(
            pl.col("club").replace_strict(order, list(range(len(order))), default=99)
        ),
        "Data (share of votings with the same line)",
    )

st.subheader("Agreement of one club with the others over time")
c1, c2 = st.columns([1, 3])
if not order:
    st.info("Pick the clubs above.")
    st.stop()
club = c1.selectbox("Club", order)
others = [c for c in order if c != club]
# The clubs of the coalition vote nearly the same, so their lines lie on one another: by
# default the first of them (in the order of CLUB_SLOTS) stands for all.
coalition = query(
    "select distinct club_id from seeds.coalition_clubs where term = $1", [term]
)["club_id"].to_list()
coloured = [c for c in CLUB_SLOTS if c in others]
against = c2.multiselect(
    "Compared clubs",
    others,
    default=[c for c in coloured if c in coalition][:1]
    + [c for c in coloured if c not in coalition],
    help="The choice is the clubs picked above the matrix.",
)
trend = query(
    f"""
    select date_trunc('month', first_voting_date)::date as month, compared_club,
           sum({both_col}) as both_lines, sum({same_col}) as same_line,
           sum({same_col}) / nullif(sum({both_col}), 0) as same_share
    from marts.agg_sejm__club_pair_votings
    where term = $1 and club = $2 and first_voting_date between $3 and $4
    group by all
    having sum({both_col}) >= 10
    order by month
    """,
    [term, club, date_from, date_to],
).filter(pl.col("compared_club").is_in(against))
st.caption(
    (
        "The coalition clubs vote almost alike, so by default one of them stands for all. "
        if coalition
        else ""
    )
    + "The vertical axis fits the chosen clubs and need not start at zero. Months with fewer than 10 "
    "shared votings with a line are left out."
)
if not against:
    st.info("Pick the clubs to compare.")
elif trend.is_empty():
    st.info("Not enough data.")
else:
    base = alt.Chart(trend).encode(
        x=alt.X("month:T", title=None, axis=alt.Axis(format="%b %Y")),
        y=alt.Y(
            "same_share:Q",
            title="Same line",
            axis=alt.Axis(format="%"),
            scale=alt.Scale(zero=False),
        ),
        color=alt.Color(
            "compared_club:N",
            scale=club_scale(trend["compared_club"].unique()),
            title="Compared club",
        ),
        tooltip=[
            alt.Tooltip("compared_club:N", title="Club"),
            alt.Tooltip("month:T", title="Month", format="%b %Y"),
            alt.Tooltip("same_share:Q", title="Same line", format=".1%"),
            alt.Tooltip("both_lines:Q", title="Both clubs with a line", format=",d"),
        ],
    )
    points = base.mark_point(size=60, filled=True).encode(
        shape=alt.Shape(
            "compared_club:N",
            scale=club_shapes(trend["compared_club"].unique()),
            title="Compared club",
        )
    )
    show((base.mark_line(strokeWidth=2) + points).properties(height=420))
    data_view(
        trend.pivot(on="compared_club", index="month", values="same_share").sort(
            "month"
        )
    )

st.subheader("Votings in which the clubs differed")
compared = st.selectbox(
    "Compare with", [c for c in club_votings["club"].to_list() if c != club]
)
diff = query(
    f"""
    select voted_at, sitting_number, voting_number, title, topic,
           voting_line_{stem}{suffix} as club_line,
           compared_voting_line_{stem}{suffix} as compared_line,
           voting_fraction{suffix} as club_fraction,
           compared_voting_fraction{suffix} as compared_fraction
    from marts.obt_sejm__club_voting_comparison
    where term = $1 and club = $2 and compared_club = $3
      and voted_date between $4 and $5
      and has_both_{stem}_lines{suffix} and not is_same_{stem}_line{suffix}
    order by voted_at desc
    """,
    [term, club, compared, date_from, date_to],
)
agreement = pairs.filter(
    (pl.col("club") == club) & (pl.col("compared_club") == compared)
)
if not agreement.is_empty():
    row = agreement.row(0, named=True)
    st.caption(
        f"{club} and {compared}: the same line in {fmt_pct(row['same_share'])} of "
        f"{fmt_int(row['both_lines'])} votings in which both had a line; different in {fmt_int(len(diff))}."
    )
st.dataframe(
    diff,
    hide_index=True,
    width="stretch",
    column_config={
        "voted_at": st.column_config.DatetimeColumn("When", format="D MMM YYYY, HH:mm"),
        "sitting_number": "Sitting",
        "voting_number": "No.",
        "title": st.column_config.TextColumn("Title", width="large"),
        "topic": st.column_config.TextColumn("Topic", width="large"),
        "club_line": club,
        "compared_line": compared,
        "club_fraction": st.column_config.NumberColumn(
            f"Cohesion of {club}", format="percent"
        ),
        "compared_fraction": st.column_config.NumberColumn(
            f"Cohesion of {compared}", format="percent"
        ),
    },
)
