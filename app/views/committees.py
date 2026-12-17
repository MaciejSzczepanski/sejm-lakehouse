import altair as alt
import polars as pl
import streamlit as st
from common import data_view, fmt_int, fmt_pct, query, series_color, show, term_filter

term = term_filter(
    query("select distinct term from marts.obt_sejm__committee_sittings")[
        "term"
    ].to_list()
)

st.title("Posiedzenia komisji")
st.caption(
    "Posiedzenia z opublikowanym zapisem (`obt_sejm__committee_sittings`, "
    "`obt_sejm__committee_deputy_activity`). Posiedzenie wspólne kilku komisji jest posiedzeniem "
    "każdej z nich; sumy dla całego Sejmu liczą je raz."
)

f1, f2 = st.columns([1, 3])
include_sub = f1.toggle("Z podkomisjami", value=False)
sub_filter = "" if include_sub else "and not is_subcommittee"

totals = query(
    f"""
    select count(*) filter (where is_meeting_row) as meetings,
           count(*) filter (where is_meeting_row and is_joint) as joint,
           sum(epoch(meeting_duration)) filter (where is_meeting_row) / 3600 as hours,
           sum(tokens_count) filter (where is_meeting_row) as tokens
    from marts.obt_sejm__committee_sittings
    where term = $1 {sub_filter}
    """,
    [term],
).row(0, named=True)
m = st.columns(4)
m[0].metric("Posiedzenia", fmt_int(totals["meetings"]))
m[1].metric("W tym wspólne", fmt_int(totals["joint"]))
m[2].metric(
    "Godziny obrad",
    fmt_int(totals["hours"]),
    help="Bez posiedzeń, dla których API nie podaje godziny końca.",
)
m[3].metric("Słowa w zapisach", fmt_int(totals["tokens"]))

st.subheader("Posiedzenia w miesiącu")
monthly = query(
    f"""
    select date_trunc('month', meeting_date)::date as month, count(*) as meetings
    from marts.obt_sejm__committee_sittings
    where term = $1 and is_meeting_row {sub_filter}
    group by all order by month
    """,
    [term],
)
show(
    alt.Chart(monthly)
    .mark_bar(color=series_color(), cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
    .encode(
        x=alt.X("yearmonth(month):T", title=None),
        y=alt.Y("meetings:Q", title="Posiedzenia"),
        tooltip=[
            alt.Tooltip("yearmonth(month):T", title="Miesiąc", format="%m.%Y"),
            alt.Tooltip("meetings:Q", title="Posiedzenia"),
        ],
    )
    .properties(height=220)
)
data_view(monthly)

st.subheader("Komisje")
committees = query(
    f"""
    select committee_code, any_value(committee_name) as committee_name,
           count(*) as meetings,
           count(*) filter (where is_joint) as joint,
           round(sum(epoch(meeting_duration)) / 3600, 1) as hours,
           round(avg(members_count), 1) as avg_members,
           sum(members_spoken_count) / nullif(sum(members_count), 0) as members_spoken_share,
           sum(government_utterances_count) / nullif(sum(utterances_count), 0) as government_share,
           sum(outside_speakers_count) as outside_speakers
    from marts.obt_sejm__committee_sittings
    where term = $1 {sub_filter}
    group by committee_code
    order by meetings desc
    """,
    [term],
)
st.caption(
    "Aktywność członków: odsetek członków komisji, którzy zabrali głos, liczony po wszystkich "
    "posiedzeniach. Udział rządu: tury wypowiedzi członków rządu wśród wszystkich tur."
)
st.dataframe(
    committees,
    hide_index=True,
    width="stretch",
    column_config={
        "committee_code": "Kod",
        "committee_name": st.column_config.TextColumn("Komisja", width="large"),
        "meetings": st.column_config.NumberColumn("Posiedzenia"),
        "joint": st.column_config.NumberColumn("Wspólne"),
        "hours": st.column_config.NumberColumn("Godziny"),
        "avg_members": st.column_config.NumberColumn("Śr. skład"),
        "members_spoken_share": st.column_config.ProgressColumn(
            "Członkowie zabierający głos",
            format="percent",
            min_value=0.0,
            max_value=1.0,
        ),
        "government_share": st.column_config.NumberColumn(
            "Udział rządu w turach", format="percent"
        ),
        "outside_speakers": st.column_config.NumberColumn("Mówcy spoza składu"),
    },
)

st.subheader("Aktywność posłów w komisjach")
min_tokens = query(
    "select max(substantive_min_tokens) from marts.obt_sejm__committee_deputy_activity"
).item()
st.caption(
    "Każde posiedzenie komisji, w której poseł był członkiem w dniu posiedzenia, liczy się raz "
    "(posiedzenie wspólne kilku jego komisji też raz). „Zabrał głos” - przynajmniej jedna tura. "
    f"Wypowiedź potencjalnie merytoryczna to tura od {min_tokens} słów, wygłoszona nie w roli "
    "prowadzącego. Długość tylko odsiewa przytaknięcia, wtrącenia i krótkie spory: długa "
    "polemika też się liczy, a komisje śledcze wypadają nisko, bo świadków pyta się krótko."
)
skip_presiding = st.toggle(
    "Bez prowadzenia obrad",
    value=True,
    help=(
        "Pomija tury wygłoszone w roli prowadzącego posiedzenie oraz posiedzenia, na których "
        "poseł mówił tylko w tej roli. Wypowiedzi merytoryczne nigdy nie obejmują prowadzenia."
    ),
)
if skip_presiding:
    # meetings only chaired leave the denominator too, or their chairs would look silent
    presiding_filter = (
        "and (not has_spoken or utterances_count > presiding_utterances_count)"
    )
    utterances = "utterances_count - presiding_utterances_count"
else:
    presiding_filter = ""
    utterances = "utterances_count"
deputies = (
    query(
        f"""
    select deputy_id, any_value(deputy_name) as deputy_name,
           string_agg(distinct club_id_at_meeting, ', ') as clubs,
           sum(substantive_utterances_count) as substantive_utterances,
           count(*) filter (where substantive_utterances_count > 0) as substantive_meetings,
           count(*) filter (where participation_type <> 'outside') as member_meetings,
           count(*) filter (where participation_type <> 'outside' and has_spoken) as spoken_meetings,
           count(*) filter (where participation_type = 'outside' and has_spoken) as spoken_outside,
           sum({utterances}) as utterances,
           sum(presiding_utterances_count) as presiding_utterances
    from marts.obt_sejm__committee_deputy_activity
    where term = $1 and is_deputy_meeting_row {sub_filter} {presiding_filter}
    group by deputy_id
    """,
        [term],
    )
    .with_columns(
        (pl.col("spoken_meetings") / pl.col("member_meetings")).alias("spoken_share")
    )
    .sort("substantive_utterances", "substantive_meetings", descending=True)
)

if not deputies.is_empty():
    m1, m2 = st.columns(2)
    silent = deputies.filter(
        (pl.col("member_meetings") >= 10) & (pl.col("spoken_meetings") == 0)
    )
    m1.metric(
        "Posłowie, którzy nie zabrali głosu na ≥ 10 posiedzeniach swoich komisji",
        fmt_int(len(silent)),
    )
    m2.metric(
        "Mediana odsetka posiedzeń z zabraniem głosu",
        fmt_pct(
            deputies.filter(pl.col("member_meetings") >= 10)["spoken_share"].median()
        ),
    )
st.dataframe(
    deputies,
    hide_index=True,
    width="stretch",
    column_config={
        "deputy_id": None,
        "deputy_name": "Poseł",
        "clubs": "Klub(y)",
        "substantive_utterances": st.column_config.NumberColumn(
            "Merytoryczne wypowiedzi",
            help=f"Tury od {min_tokens} słów, bez prowadzenia obrad.",
        ),
        "substantive_meetings": st.column_config.NumberColumn(
            "Posiedzenia z merytoryczną",
            help="Posiedzenia z przynajmniej jedną taką wypowiedzią, także poza własnymi komisjami.",
        ),
        "member_meetings": st.column_config.NumberColumn("Posiedzenia jego komisji"),
        "spoken_meetings": st.column_config.NumberColumn("Zabrał głos"),
        "spoken_outside": st.column_config.NumberColumn(
            "Głos w komisjach spoza składu"
        ),
        "utterances": st.column_config.NumberColumn("Tury wypowiedzi"),
        "presiding_utterances": None
        if skip_presiding
        else st.column_config.NumberColumn("W tym prowadząc"),
        "spoken_share": st.column_config.ProgressColumn(
            "Odsetek z zabraniem głosu", format="percent", min_value=0.0, max_value=1.0
        ),
    },
)
