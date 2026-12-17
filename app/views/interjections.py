import altair as alt
import polars as pl
import streamlit as st
from common import (
    DIVERGING_HIGH,
    DIVERGING_LOW,
    SEQUENTIAL_SCHEME,
    club_scale,
    data_view,
    diverging_mid,
    fmt_int,
    fold_club,
    query,
    rows_height,
    show,
    surface_color,
    term_filter,
)

term = term_filter(
    query("select distinct term from marts.obt_sejm__statement_interjections")[
        "term"
    ].to_list()
)

st.title("Interjections")
st.caption(
    "Stenographers' notes in the statements (`obt_sejm__statement_interjections`, "
    "`agg_sejm__deputy_pair_interjections`, `agg_sejm__presiding_officer_interjections`): who called "
    "out what, and to whom. Clubs are those of the day of the sitting, `niez.` stands for deputies "
    "outside any club."
)

bounds = query(
    "select min(sitting_date), max(sitting_date) from marts.obt_sejm__statement_interjections where term = $1",
    [term],
).row(0)
date_from, date_to = st.slider(
    "Period", min_value=bounds[0], max_value=bounds[1], value=bounds, format="MMM YYYY"
)
params = [term, date_from, date_to]

st.subheader("Which club interrupts which")
MEASURES = {
    "ratio": "vs expected",
    "share": "share of the club's interjections",
    "count": "number of interjections",
}
c1, c2, c3 = st.columns([3, 2, 2])
measure = c1.radio(
    "Measure",
    list(MEASURES),
    format_func=MEASURES.get,
    horizontal=True,
    help=(
        "Vs expected: how many times more often the club in the row interrupts the club in the "
        "column than would follow from how much the first interrupts and the second is interrupted "
        "overall, so the size and activity of both cancel out. Share: what part of the row club's "
        "interjections is aimed at the column club (a row adds up to 100%). Number: the interjections "
        "themselves, coloured on a logarithmic scale."
    ),
)
speeches_only = c2.toggle(
    "Only in statements",
    value=True,
    help=(
        "Without the interjections in the presiding officer's turns and in the record of the "
        "proceedings (statement 0). The Marshal and Deputy Marshals hear many interjections while "
        "presiding, and those are not aimed at their club."
    ),
)
show_values = c3.toggle("Values in the cells", value=True)
speech_filter = (
    "and interrupted_is_statement_speaker and not is_proceedings_record"
    if speeches_only
    else ""
)

matrix = query(
    f"""
    select coalesce(interjector_club_id_at_sitting, 'niez.') as interjector_club,
           coalesce(interrupted_club_id_at_sitting, 'niez.') as interrupted_club,
           count(*) as interjections
    from marts.obt_sejm__statement_interjections
    where term = $1 and sitting_date between $2 and $3
      and interjection_kind = 'verbal' and interjector_deputy_id is not null
      and interrupted_deputy_id is not null
      {speech_filter}
    group by all
    """,
    params,
)
# Club size over the sitting days of the period, and the side it was on.
sizes = query(
    """
    with days as (
        select distinct sitting_date from marts.obt_sejm__statements
        where term = $1 and sitting_date between $2 and $3
    )
    select c.club_id as club,
           sum(c.members_count) as member_days,
           avg(c.members_count) as avg_members,
           bool_or(k.club_id is not null) as is_coalition
    from marts.agg_sejm__club_daily_inquiries c
    join days d on d.sitting_date = c.date
    left join seeds.coalition_clubs k
      on k.term = c.term and k.club_id = c.club_id and c.date between k.valid_from and k.valid_to
    where c.term = $1
    group by c.club_id
    """,
    params,
)

if matrix.is_empty():
    st.info("No interjections in this period.")
    st.stop()

# Coalition first, then the opposition, each by size; 'niez.' and clubs without a size last.
activity = (
    pl.concat(
        [
            matrix.select(pl.col("interjector_club").alias("club"), "interjections"),
            matrix.select(pl.col("interrupted_club").alias("club"), "interjections"),
        ]
    )
    .group_by("club")
    .agg(pl.col("interjections").sum())
    .join(sizes, on="club", how="left")
    .sort(
        [
            pl.col("club") == "niez.",
            pl.col("is_coalition").fill_null(False),
            pl.col("avg_members").fill_null(0),
        ],
        descending=[False, True, True],
    )
)
all_clubs = activity["club"].to_list()
clubs = st.multiselect(
    "Clubs",
    all_clubs,
    default=activity.filter(pl.col("interjections") >= 150)["club"].to_list(),
    help="By default the clubs with at least 150 interjections (made and heard together).",
)
coalition = set(sizes.filter(pl.col("is_coalition"))["club"].to_list())
st.caption(
    "Order: the coalition clubs first ("
    + ", ".join(c for c in clubs if c in coalition)
    + "), then the others, each group by size."
)

cells = (
    matrix.filter(
        pl.col("interjector_club").is_in(clubs)
        & pl.col("interrupted_club").is_in(clubs)
    )
    .with_columns(
        pl.col("interjections").sum().over("interjector_club").alias("row_total"),
        pl.col("interjections").sum().over("interrupted_club").alias("col_total"),
    )
    .with_columns(
        (
            pl.col("row_total").cast(pl.Float64)
            * pl.col("col_total")
            / pl.col("interjections").sum()
        ).alias("expected"),
        (pl.col("interjections") / pl.col("row_total")).alias("share"),
    )
    .with_columns((pl.col("interjections") / pl.col("expected")).alias("ratio"))
)
if cells.is_empty():
    st.info("Pick the clubs.")
    st.stop()

MIN_EXPECTED = 5
if measure == "ratio":
    cells = cells.filter(pl.col("expected") >= MIN_EXPECTED)
    value, title = "ratio", "× expected"
    label = pl.col("ratio").round(1).cast(pl.String) + "×"
    strong = pl.col("ratio").log(2).abs() >= 1.2
    scale = alt.Scale(
        type="log",
        domain=[0.25, 1, 4],
        range=[DIVERGING_LOW, diverging_mid(), DIVERGING_HIGH],
        clamp=True,
    )
    legend = alt.Legend(title=title, values=[0.25, 0.5, 1, 2, 4], format="~g")
    st.caption(
        "Red: the club in the row interrupts the club in the column more often than the activity of "
        "both would suggest (2× means twice as often); blue: less often. Empty cells: too few "
        f"interjections to tell (expected number below {MIN_EXPECTED})."
    )
elif measure == "share":
    value, title = "share", "Share of the club's interjections"
    label = (pl.col("share") * 100).round(0).cast(pl.Int64).cast(pl.String) + "%"
    strong = pl.col("share") >= 0.6 * pl.col("share").max()
    top_share = cells.select(pl.col("share").max()).item()
    scale = alt.Scale(scheme=SEQUENTIAL_SCHEME, domain=[0, top_share])
    legend = alt.Legend(title=title, format="%")
    st.caption("Each row adds up to 100%: whom the club interrupts.")
else:
    value, title = "interjections", "Interjections"
    label = pl.col("interjections").map_elements(fmt_int, return_dtype=pl.String)
    strong = pl.col("interjections").log() >= 0.7 * pl.col("interjections").max().log()
    scale = alt.Scale(type="log", scheme=SEQUENTIAL_SCHEME)
    legend = alt.Legend(title=title)
    st.caption(
        "Logarithmic scale: each next shade is several times more interjections."
    )
cells = cells.with_columns(label.alias("label"), strong.alias("strong"))

order = [c for c in all_clubs if c in clubs]
x = alt.X(
    "interrupted_club:N",
    sort=order,
    title="Interrupted club",
    axis=alt.Axis(labelAngle=-40, orient="top", labelOverlap=False),
)
y = alt.Y(
    "interjector_club:N",
    sort=order,
    title="Interrupting club",
    axis=alt.Axis(labelOverlap=False),
)
base = alt.Chart(cells).encode(
    x=x,
    y=y,
    tooltip=[
        alt.Tooltip("interjector_club:N", title="Interrupting"),
        alt.Tooltip("interrupted_club:N", title="Interrupted"),
        alt.Tooltip("interjections:Q", title="Interjections", format=",d"),
        alt.Tooltip("expected:Q", title="Expected number", format=",.0f"),
        alt.Tooltip("ratio:Q", title="× expected", format=".2f"),
        alt.Tooltip("share:Q", title="Share of the club's interjections", format=".1%"),
    ],
)
heat = base.mark_rect(stroke=surface_color(), strokeWidth=2).encode(
    color=alt.Color(f"{value}:Q", scale=scale, legend=legend)
)
if show_values:
    heat += base.mark_text(fontSize=12).encode(
        text="label:N",
        color=alt.condition("datum.strong", alt.value("#ffffff"), alt.value("#191919")),
    )
show(heat.properties(height=38 * len(order) + 120))
data_view(
    cells.pivot(on="interrupted_club", index="interjector_club", values=value)
    .sort(pl.col("interjector_club").replace_strict(order, list(range(len(order)))))
    .select(
        "interjector_club",
        *[c for c in order if c in cells["interrupted_club"].to_list()],
    ),
    f"Data ({MEASURES[measure]})",
)

st.subheader("Adjusted for the size of the club")
left, right = st.columns(2)
given = (
    matrix.filter(pl.col("interjector_club").is_in(clubs))
    .group_by(pl.col("interjector_club").alias("club"))
    .agg(pl.col("interjections").sum())
    .join(sizes, on="club")
    .with_columns(
        (pl.col("interjections") * 10 / pl.col("member_days")).alias("rate"),
        fold_club("club").alias("color_club"),
    )
    .sort("rate", descending=True)
)
heard = query(
    """
    with heard as (
        select coalesce(interrupted_club_id_at_sitting, 'niez.') as club, count(*) as interjections
        from marts.obt_sejm__statement_interjections
        where term = $1 and sitting_date between $2 and $3
          and interjection_kind = 'verbal' and interjector_deputy_id is not null
          and interrupted_deputy_id is not null
          and interrupted_is_statement_speaker and not is_proceedings_record
        group by 1
    ),
    words as (
        select coalesce(club_id_at_sitting, 'niez.') as club, sum(speech_tokens_count) as words
        from marts.obt_sejm__statements
        where term = $1 and sitting_date between $2 and $3
          and deputy_id is not null and not is_proceedings_record
          and not coalesce(is_unspoken, false)
        group by 1
    )
    select club, interjections, words::bigint as words,
           interjections * 1000.0 / words as rate
    from heard join words using (club)
    """,
    params,
).filter(pl.col("club").is_in(clubs))
heard = heard.with_columns(fold_club("club").alias("color_club")).sort(
    "rate", descending=True
)


def rate_bars(df: pl.DataFrame, title: str, tooltip: list) -> None:
    show(
        alt.Chart(df)
        .mark_bar(
            cornerRadiusTopRight=4, cornerRadiusBottomRight=4, height={"band": 0.8}
        )
        .encode(
            y=alt.Y("club:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False)),
            x=alt.X("rate:Q", title=title),
            color=alt.Color(
                "color_club:N", scale=club_scale(df["color_club"].unique()), legend=None
            ),
            tooltip=[alt.Tooltip("club:N", title="Club"), *tooltip],
        )
        .properties(height=rows_height(len(df)))
    )


with left:
    st.markdown("**Who interrupts:** interjections per club member per 10 sitting days")
    rate_bars(
        given,
        "Interjections per member per 10 sitting days",
        [
            alt.Tooltip("rate:Q", title="Per member per 10 days", format=".2f"),
            alt.Tooltip("interjections:Q", title="Interjections", format=",d"),
            alt.Tooltip("avg_members:Q", title="Avg. members", format=".0f"),
        ],
    )
    data_view(
        given.select("club", "interjections", "avg_members", "member_days", "rate")
    )
with right:
    st.markdown(
        "**Who is interrupted:** deputies' interjections per 1,000 words of the club's statements"
    )
    rate_bars(
        heard,
        "Interjections per 1,000 words",
        [
            alt.Tooltip("rate:Q", title="Per 1,000 words", format=".2f"),
            alt.Tooltip("interjections:Q", title="Interjections", format=",d"),
            alt.Tooltip("words:Q", title="Words of statements", format=",d"),
        ],
    )
    data_view(heard.select("club", "interjections", "words", "rate"))
st.caption(
    "Who interrupts: the interjections of the matrix above (with the switch “Only in statements”), "
    "divided by the club's members summed over the sitting days. Who is interrupted: always only the "
    "interjections in statements, because the denominator is the words of the club's statements."
)

st.subheader("Pairs of deputies who interrupt each other the most")
st.caption(
    "Without the interjections in the presiding officer's turns - those are in the next section."
)
pairs = query(
    """
    select deputy_pair_key, any_value(deputy_pair_label) as pair,
           string_agg(distinct a_club_id_at_sitting, ', ') as a_clubs,
           string_agg(distinct b_club_id_at_sitting, ', ') as b_clubs,
           sum(interjections_count) as interjections,
           sum(a_to_b_count) as a_to_b, sum(b_to_a_count) as b_to_a,
           count(distinct sitting_date) as days,
           bool_or(is_same_club) as ever_same_club
    from marts.agg_sejm__deputy_pair_interjections
    where term = $1 and sitting_date between $2 and $3
    group by deputy_pair_key
    order by interjections desc
    limit 200
    """,
    params,
)
st.dataframe(
    pairs.drop("deputy_pair_key"),
    hide_index=True,
    width="stretch",
    column_config={
        "pair": "Pair (A – B)",
        "a_clubs": "Club A",
        "b_clubs": "Club B",
        "interjections": st.column_config.NumberColumn("Interjections"),
        "a_to_b": st.column_config.NumberColumn("A → B"),
        "b_to_a": st.column_config.NumberColumn("B → A"),
        "days": st.column_config.NumberColumn("Days"),
        "ever_same_club": "Same club",
    },
)

st.subheader("Who interrupts the presiding officer")
st.caption(
    "Interjections in the turns of the Marshal and Deputy Marshals while they preside. Not every one "
    "is aimed at them: some answer a question or address other deputies. The numbers are not adjusted "
    "for how long each of them presided. What the presiding officers call out themselves is not here, "
    "because the record notes it as separate statements."
)
left, right = st.columns(2)
presiding_hecklers = query(
    """
    select interjector_deputy_id, any_value(interjector_name) as name,
           string_agg(distinct interjector_club_id_at_sitting, ', ') as clubs,
           sum(interjections_count) as interjections,
           coalesce(sum(interjections_count) filter (where is_same_club), 0) as at_own_club,
           count(distinct sitting_date) as days
    from marts.agg_sejm__presiding_officer_interjections
    where term = $1 and sitting_date between $2 and $3
    group by interjector_deputy_id
    order by interjections desc
    limit 200
    """,
    params,
)
presiding_pairs = query(
    """
    select any_value(interjector_name) as name,
           string_agg(distinct interjector_club_id_at_sitting, ', ') as clubs,
           any_value(presiding_name) as presiding,
           sum(interjections_count) as interjections,
           count(distinct sitting_date) as days
    from marts.agg_sejm__presiding_officer_interjections
    where term = $1 and sitting_date between $2 and $3
    group by interjector_deputy_id, presiding_deputy_id
    order by interjections desc
    limit 5
    """,
    params,
)
with left:
    st.markdown("**In total:** all presiding officers")
    st.dataframe(
        presiding_hecklers.drop("interjector_deputy_id"),
        hide_index=True,
        width="stretch",
        column_config={
            "name": "Deputy",
            "clubs": "Club(s)",
            "interjections": st.column_config.NumberColumn("Interjections"),
            "at_own_club": st.column_config.NumberColumn("At own club"),
            "days": st.column_config.NumberColumn("Days"),
        },
    )
with right:
    st.markdown("**Top 5 pairs:** deputy → Marshal or Deputy Marshal")
    st.dataframe(
        presiding_pairs,
        hide_index=True,
        width="stretch",
        column_config={
            "name": "Deputy",
            "clubs": "Club(s)",
            "presiding": "Presiding",
            "interjections": st.column_config.NumberColumn("Interjections"),
            "days": st.column_config.NumberColumn("Days"),
        },
    )

st.subheader("Who interrupts the most")
st.caption("Without the interjections in the presiding officer's turns.")
hecklers = query(
    """
    select interjector_deputy_id, any_value(interjector_name) as name,
           string_agg(distinct interjector_club_id_at_sitting, ', ') as clubs,
           count(*) as interjections,
           count(*) filter (where is_same_club) as at_own_club,
           sum(interjection_tokens_count) as tokens,
           count(distinct sitting_date) as days
    from marts.obt_sejm__statement_interjections
    where term = $1 and sitting_date between $2 and $3
      and interjection_kind = 'verbal' and interjector_deputy_id is not null
      and not is_in_presiding_turn
    group by interjector_deputy_id
    order by interjections desc
    limit 200
    """,
    params,
)
st.dataframe(
    hecklers.drop("interjector_deputy_id"),
    hide_index=True,
    width="stretch",
    column_config={
        "name": "Deputy",
        "clubs": "Club(s)",
        "interjections": st.column_config.NumberColumn("Interjections"),
        "at_own_club": st.column_config.NumberColumn("At own club"),
        "tokens": st.column_config.NumberColumn("Words"),
        "days": st.column_config.NumberColumn("Days"),
    },
)

st.subheader("Search the interjections")
c1, c2 = st.columns([3, 1])
phrase = c1.text_input(
    "Phrase in the interjection", placeholder="in Polish, e.g. wstyd, kłamstwo"
)
kind = c2.selectbox(
    "Kind",
    ["verbal", "reaction", "procedural"],
    format_func={
        "verbal": "verbal",
        "reaction": "reaction of the chamber",
        "procedural": "procedural",
    }.__getitem__,
)
found = query(
    """
    select sitting_date, interjector_label, interjector_club_id_at_sitting as interjector_club,
           interrupted_label, interrupted_club_id_at_sitting as interrupted_club,
           coalesce(interjection_text, note_text) as text, agenda_title
    from marts.obt_sejm__statement_interjections
    where term = $1 and sitting_date between $2 and $3 and interjection_kind = $4
      and ($5 = '' or coalesce(interjection_text, note_text) ilike '%' || $5 || '%')
    order by sitting_date desc, statement_number desc, utterance_number desc, interjection_number desc
    limit 500
    """,
    [*params, kind, phrase or ""],
)
st.caption("The latest 500 matches.")
st.dataframe(
    found,
    hide_index=True,
    width="stretch",
    column_config={
        "sitting_date": st.column_config.DateColumn("Day", format="D MMM YYYY"),
        "interjector_label": "Who",
        "interjector_club": "Their club",
        "interrupted_label": "To whom",
        "interrupted_club": "Club of the interrupted",
        "text": st.column_config.TextColumn("Text", width="large"),
        "agenda_title": st.column_config.TextColumn("Agenda item", width="medium"),
    },
)
