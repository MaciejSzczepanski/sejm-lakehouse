import altair as alt
import polars as pl
import streamlit as st
from common import data_view, fmt_int, fmt_pct, query, series_color, show, term_filter

term = term_filter(
    query("select distinct term from marts.obt_sejm__committee_sittings")[
        "term"
    ].to_list()
)

st.title("Committee meetings")
st.caption(
    "Meetings with a published record (`obt_sejm__committee_sittings`, "
    "`obt_sejm__committee_deputy_activity`). A joint meeting of several committees is a meeting of "
    "each of them; the totals for the whole Sejm count it once."
)

f1, f2 = st.columns([1, 3])
include_sub = f1.toggle("With subcommittees", value=False)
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
m[0].metric("Meetings", fmt_int(totals["meetings"]))
m[1].metric("Of these, joint", fmt_int(totals["joint"]))
m[2].metric(
    "Hours in session",
    fmt_int(totals["hours"]),
    help="Without the meetings for which the API gives no closing time.",
)
m[3].metric("Words in the records", fmt_int(totals["tokens"]))

st.subheader("Meetings per month")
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
        y=alt.Y("meetings:Q", title="Meetings"),
        tooltip=[
            alt.Tooltip("yearmonth(month):T", title="Month", format="%b %Y"),
            alt.Tooltip("meetings:Q", title="Meetings"),
        ],
    )
    .properties(height=220)
)
data_view(monthly)

st.subheader("Committees")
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
    "Members who spoke: the share of a committee's members who took the floor, over all its meetings. "
    "Government's share: turns of members of the government among all turns."
)
st.dataframe(
    committees,
    hide_index=True,
    width="stretch",
    column_config={
        "committee_code": "Code",
        "committee_name": st.column_config.TextColumn("Committee", width="large"),
        "meetings": st.column_config.NumberColumn("Meetings"),
        "joint": st.column_config.NumberColumn("Joint"),
        "hours": st.column_config.NumberColumn("Hours"),
        "avg_members": st.column_config.NumberColumn("Avg. members"),
        "members_spoken_share": st.column_config.ProgressColumn(
            "Members who spoke",
            format="percent",
            min_value=0.0,
            max_value=1.0,
        ),
        "government_share": st.column_config.NumberColumn(
            "Government's share of turns", format="percent"
        ),
        "outside_speakers": st.column_config.NumberColumn("Speakers from outside"),
    },
)

st.subheader("Deputies' activity in committees")
min_tokens = query(
    "select max(substantive_min_tokens) from marts.obt_sejm__committee_deputy_activity"
).item()
st.caption(
    "Each meeting of a committee the deputy belonged to on that day counts once (so does a joint "
    "meeting of several of their committees). “Spoke at” means at least one turn. A potentially "
    f"substantive turn has at least {min_tokens} words and was not given as the chair. Length only "
    "sifts out nods, remarks and short quarrels: a long polemic counts too, and investigative committees "
    "come out low, because witnesses are asked short questions."
)
skip_presiding = st.toggle(
    "Without chairing",
    value=True,
    help=(
        "Leaves out the turns given as the chair of a meeting, and the meetings at which the deputy "
        "spoke only as the chair. Substantive turns never include chairing."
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
        "Deputies who never spoke at ≥ 10 meetings of their committees",
        fmt_int(len(silent)),
    )
    m2.metric(
        "Median share of meetings at which a deputy spoke",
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
        "deputy_name": "Deputy",
        "clubs": "Club(s)",
        "substantive_utterances": st.column_config.NumberColumn(
            "Substantive turns",
            help=f"Turns of at least {min_tokens} words, without chairing.",
        ),
        "substantive_meetings": st.column_config.NumberColumn(
            "Meetings with a substantive turn",
            help="Meetings with at least one such turn, also outside the deputy's own committees.",
        ),
        "member_meetings": st.column_config.NumberColumn("Meetings of own committees"),
        "spoken_meetings": st.column_config.NumberColumn("Spoke at"),
        "spoken_outside": st.column_config.NumberColumn("Spoke at other committees"),
        "utterances": st.column_config.NumberColumn("Turns"),
        "presiding_utterances": None
        if skip_presiding
        else st.column_config.NumberColumn("Of these, chairing"),
        "spoken_share": st.column_config.ProgressColumn(
            "Share of meetings spoken at",
            format="percent",
            min_value=0.0,
            max_value=1.0,
        ),
    },
)
