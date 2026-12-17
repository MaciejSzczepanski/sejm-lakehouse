import altair as alt
import polars as pl
import streamlit as st
from common import (
    club_scale,
    data_view,
    fmt_int,
    fold_club,
    query,
    rows_height,
    show,
    term_filter,
)

term = term_filter(
    query("select distinct term::bigint as term from marts.obt_sejm__statements")[
        "term"
    ].to_list()
)

st.title("Statements in the chamber")
st.caption(
    "Statements from the sittings of the Sejm (`obt_sejm__statements`), without the record of the "
    "proceedings (statement 0) and the texts only handed in for the record. The club is the deputy's "
    "club on the day of the sitting, `niez.` stands for deputies outside any club. Words are counted "
    "by the macro `count_tokens`."
)

bounds = query(
    "select min(sitting_date), max(sitting_date) from marts.obt_sejm__statements where term = $1",
    [term],
).row(0)
date_from, date_to = st.slider(
    "Period", min_value=bounds[0], max_value=bounds[1], value=bounds, format="MMM YYYY"
)
BASE = """
    from marts.obt_sejm__statements
    where term = $1 and sitting_date between $2 and $3
      and not is_proceedings_record and not coalesce(is_unspoken, false)
"""
params = [term, date_from, date_to]

totals = query(
    f"""
    select count(*) as statements, sum(speech_tokens_count) as tokens,
           sum(duration_seconds) / 3600 as hours, count(distinct deputy_id) as deputies
    {BASE}
    """,
    params,
).row(0, named=True)
m = st.columns(4)
m[0].metric("Statements", fmt_int(totals["statements"]))
m[1].metric("Words", fmt_int(totals["tokens"]))
m[2].metric("Hours of speech", fmt_int(totals["hours"]))
m[3].metric("Deputies who spoke", fmt_int(totals["deputies"]))

st.subheader("Who speaks")
by_speaker_kind = query(
    f"""
    select case
             when deputy_id is not null and club_id_at_sitting is not null then club_id_at_sitting
             when deputy_id is not null then 'niez.'
             when speaker_function is not null then 'government and others'
             else 'others'
           end as speaker_group,
           count(*) as statements, sum(speech_tokens_count) as tokens,
           count(distinct deputy_id) as deputies
    {BASE}
    group by all
    order by tokens desc
    """,
    params,
).with_columns(fold_club("speaker_group").alias("color_club"))
show(
    alt.Chart(by_speaker_kind)
    .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, height={"band": 0.8})
    .encode(
        y=alt.Y(
            "speaker_group:N", sort="-x", title=None, axis=alt.Axis(labelLimit=300)
        ),
        x=alt.X("tokens:Q", title="Words"),
        color=alt.Color(
            "color_club:N",
            scale=club_scale(by_speaker_kind["color_club"].unique()),
            legend=None,
        ),
        tooltip=[
            alt.Tooltip("speaker_group:N", title="Who"),
            alt.Tooltip("tokens:Q", title="Words", format=",d"),
            alt.Tooltip("statements:Q", title="Statements", format=",d"),
            alt.Tooltip("deputies:Q", title="Deputies"),
        ],
    )
    .properties(height=rows_height(len(by_speaker_kind)))
)
data_view(by_speaker_kind.drop("color_club"))

st.subheader("Reactions of the chamber to the clubs' statements")
reactions = query(
    f"""
    select club_id_at_sitting as club, count(*) as statements, sum(speech_tokens_count) as tokens,
           sum(applause_count) as applause, sum(laughter_count) as laughter,
           sum(commotion_count) as commotion, sum(deputy_interjections_count) as deputy_interjections,
           sum(bell_count) as bell
    {BASE} and club_id_at_sitting is not null
    group by all
    having count(*) >= 100
    order by tokens desc
    """,
    params,
)
st.caption("Per 1,000 words of a statement, clubs with at least 100 statements.")
per_k = reactions.with_columns(
    (pl.col(c).cast(pl.Float64) * 1000 / pl.col("tokens").cast(pl.Float64)).alias(c)
    for c in ["applause", "laughter", "commotion", "deputy_interjections", "bell"]
)
st.dataframe(
    per_k,
    hide_index=True,
    width="stretch",
    column_config={
        "club": "Club",
        "statements": st.column_config.NumberColumn("Statements", format="localized"),
        "tokens": st.column_config.NumberColumn("Words", format="localized"),
        "applause": st.column_config.NumberColumn("Applause", format="%.2f"),
        "laughter": st.column_config.NumberColumn("Laughter", format="%.2f"),
        "commotion": st.column_config.NumberColumn("Commotion", format="%.2f"),
        "deputy_interjections": st.column_config.NumberColumn(
            "Deputies' interjections", format="%.2f"
        ),
        "bell": st.column_config.NumberColumn("Marshal's bell", format="%.2f"),
    },
)

st.subheader("Who speaks the most")
speakers = query(
    f"""
    select deputy_id, any_value(deputy_name) as deputy_name,
           string_agg(distinct club_id_at_sitting, ', ') as clubs,
           count(*) as statements, sum(speech_tokens_count) as tokens,
           round(sum(duration_seconds) / 3600, 1) as hours,
           sum(applause_count) as applause,
           sum(deputy_interjections_count) as heckled,
           count(*) filter (where is_rapporteur) as as_rapporteur
    {BASE} and deputy_id is not null
    group by deputy_id
    order by tokens desc
    """,
    params,
)
st.dataframe(
    speakers,
    hide_index=True,
    width="stretch",
    column_config={
        "deputy_id": None,
        "deputy_name": "Deputy",
        "clubs": "Club(s)",
        "statements": st.column_config.NumberColumn("Statements", format="localized"),
        "tokens": st.column_config.NumberColumn("Words", format="localized"),
        "hours": st.column_config.NumberColumn("Hours"),
        "applause": st.column_config.NumberColumn("Applause"),
        "heckled": st.column_config.NumberColumn("Interjections heard"),
        "as_rapporteur": st.column_config.NumberColumn("As rapporteur"),
    },
)
