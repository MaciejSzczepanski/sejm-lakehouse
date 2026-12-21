import altair as alt
import polars as pl
import streamlit as st
from common import (
    club_scale,
    data_view,
    fmt_int,
    fmt_pct,
    query,
    show,
    term_filter,
)

KINDS = {
    "inquiries": "all",
    "interpellations": "interpellations",
    "written_questions": "written questions",
}
MART_KIND = {
    "interpellations": "interpellation",
    "written_questions": "written_question",
}
PANELS_PER_ROW = 3

term = term_filter(
    query("select distinct term from marts.obt_sejm__inquiry")["term"].to_list()
)

st.title("Interpellations and written questions")
st.caption(
    "How deputies hold the government to account (`agg_sejm__club_daily_inquiries`, `obt_sejm__inquiry`). "
    "A duplicate is a template copy: the same author filed an almost identical text on the same day."
)

f1, f2, f3 = st.columns(3)
kind = f1.radio("Kind", list(KINDS), format_func=KINDS.get, horizontal=True)
unique_only = f2.toggle("Without duplicates", value=True)
per_member = f3.toggle(
    "Per club member",
    value=True,
    help="The count divided by the average size of the club in the month, to compare clubs of different size.",
)
count_col = f"{kind}_unique_count" if unique_only else f"{kind}_count"
kind_filter = "" if kind == "inquiries" else f"and kind = '{MART_KIND[kind]}'"

monthly = query(
    f"""
    select date_trunc('month', date)::date as month, club_id as club,
           sum({count_col}) as n, avg(members_count) as members,
           sum({count_col}) / avg(members_count) as per_member
    from marts.agg_sejm__club_daily_inquiries
    where term = $1
    group by all
    order by month
    """,
    [term],
)
measure = "per_member" if per_member else "n"
measure_title = "per club member" if per_member else "in total"

st.subheader("Month by month")
# by size, not by the number of inquiries: the order then does not depend on the filters above
largest = (
    monthly.group_by("club")
    .agg(pl.col("members").sum())
    .sort(["members", "club"], descending=[True, False])["club"]
    .to_list()
)
picked = st.multiselect(
    "Clubs", largest, default=largest[:6], key=f"inquiries_trend_clubs_{term}"
)
trend = monthly.filter(pl.col("club").is_in(picked))
st.caption(
    f"Inquiries filed in a month, {measure_title}: one club in each panel, the other chosen ones in "
    "grey, all on the same scale. By default the six clubs with the most members over the term; "
    "`niez.` are the deputies outside any club. An inquiry filed jointly by deputies of several clubs "
    "counts in each of them. In a small club one active deputy changes the number per member visibly, "
    "and its peaks flatten the other panels."
)


def club_panel(club: str) -> alt.LayerChart:
    """The line of one club over the lines of the other chosen ones.

    Every panel draws all of them, which is also what keeps the axes of the panels the same.
    """
    x = alt.X("month:T", title=None, axis=alt.Axis(format="%Y", tickCount="year"))
    y = alt.Y(f"{measure}:Q", title=None, axis=alt.Axis(tickCount=4))
    others = (
        alt.Chart(trend.filter(pl.col("club") != club))
        .mark_line(strokeWidth=1, color="#9c9c9c", opacity=0.4)
        .encode(x=x, y=y, detail="club:N")
    )
    base = alt.Chart(trend.filter(pl.col("club") == club)).encode(x=x)
    line = base.mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=20)).encode(
        y=y, color=alt.Color("club:N", scale=club_scale([club]), legend=None)
    )
    # invisible, as high as the panel: the points are too small to aim at
    hover = base.mark_rule(strokeWidth=8, opacity=0).encode(
        tooltip=[
            alt.Tooltip("club:N", title="Club"),
            alt.Tooltip("month:T", title="Month", format="%b %Y"),
            alt.Tooltip("n:Q", title="Count", format=",d"),
            alt.Tooltip("per_member:Q", title="Per member", format=".2f"),
            alt.Tooltip("members:Q", title="Avg. members", format=".1f"),
        ]
    )
    return (others + line + hover).properties(
        title=alt.Title(club, anchor="start", offset=6), height=210
    )


if trend.is_empty():
    st.info("Pick the clubs to compare.")
else:
    panels = [c for c in largest if c in picked]
    for i in range(0, len(panels), PANELS_PER_ROW):
        row = panels[i : i + PANELS_PER_ROW]
        for col, club in zip(st.columns(PANELS_PER_ROW), row):
            with col:
                show(club_panel(club))
    data_view(trend.pivot(on="club", index="month", values=measure).sort("month"))

st.subheader("Clubs over the whole term")
clubs = query(
    f"""
    with months as (
        select club_id, date_trunc('month', date) as month,
               sum({kind}_count) as all_n, sum({kind}_unique_count) as unique_n,
               sum({kind}_duplicated_count) as dup_n, sum({kind}_group_count) as group_n,
               avg(members_count) as members
        from marts.agg_sejm__club_daily_inquiries
        where term = $1
        group by club_id, month
    )
    select club_id, sum(all_n) as all_n, sum(unique_n) as unique_n,
           sum(dup_n) / nullif(sum(all_n), 0) as dup_share,
           sum(group_n) / nullif(sum(unique_n), 0) as group_share,
           sum({"unique_n" if unique_only else "all_n"}) / nullif(sum(members), 0) as per_member_month,
           round(avg(members), 1) as avg_members
    from months
    group by club_id
    order by all_n desc
    """,
    [term],
)
st.dataframe(
    clubs,
    hide_index=True,
    width="stretch",
    column_config={
        "club_id": "Club",
        "all_n": st.column_config.NumberColumn("All", format="localized"),
        "unique_n": st.column_config.NumberColumn(
            "Without duplicates", format="localized"
        ),
        "dup_share": st.column_config.NumberColumn(
            "Share of duplicates", format="percent"
        ),
        "group_share": st.column_config.NumberColumn(
            "Co-authored",
            format="percent",
            help="Share among those that are not duplicates.",
        ),
        "per_member_month": st.column_config.NumberColumn(
            "Per member and month", format="%.2f"
        ),
        "avg_members": st.column_config.NumberColumn("Avg. members"),
    },
)

st.subheader("Answers")
answers = query(
    f"""
    select kind, count(*) as inquiries,
           avg(is_answered::int) as answered_share,
           median(days_to_first_answer) as median_days,
           avg((answer_delayed_days > 0)::int) as overdue_share
    from marts.obt_sejm__inquiry
    where term = $1 and is_inquiry_row {kind_filter}
    group by kind
    """,
    [term],
)
cols = st.columns(max(len(answers), 1))
for col, row in zip(cols, answers.iter_rows(named=True)):
    label = (
        "Interpellations" if row["kind"] == "interpellation" else "Written questions"
    )
    col.metric(
        f"{label}: answered",
        fmt_pct(row["answered_share"]),
        help=f"Of {fmt_int(row['inquiries'])}.",
    )
    col.metric(f"{label}: median days to answer", fmt_int(row["median_days"]))
    col.metric(
        f"{label}: overdue",
        fmt_pct(row["overdue_share"]),
        help="Still waiting for an answer from a recipient after the 21 days it has. "
        "An answer that came late does not count.",
    )

st.subheader("Authors")
authors = query(
    f"""
    select deputy_id, any_value(deputy_name) as deputy_name,
           string_agg(distinct club_id_at_receipt, ', ') as clubs,
           count(*) as inquiries,
           count(*) filter (where not is_duplicate) as unique_inquiries,
           sum(author_weight) as weighted,
           count(*) filter (where is_coauthored) as coauthored,
           avg(is_answered::int) as answered_share
    from marts.obt_sejm__inquiry
    where term = $1 {kind_filter}
    group by deputy_id
    order by {"unique_inquiries" if unique_only else "inquiries"} desc
    """,
    [term],
)
st.dataframe(
    authors,
    hide_index=True,
    width="stretch",
    column_config={
        "deputy_id": None,
        "deputy_name": "Deputy",
        "clubs": "Club(s) on receipt",
        "inquiries": st.column_config.NumberColumn("All", format="localized"),
        "unique_inquiries": st.column_config.NumberColumn(
            "Without duplicates", format="localized"
        ),
        "weighted": st.column_config.NumberColumn(
            "Weighted",
            format="%.1f",
            help="A co-authored inquiry is divided by the number of its authors.",
        ),
        "coauthored": st.column_config.NumberColumn("Co-authored"),
        "answered_share": st.column_config.NumberColumn("Answered", format="percent"),
    },
)

st.subheader("Search")
phrase = st.text_input(
    "Phrase in the title", placeholder="in Polish, e.g. szpital, CPK, wilki"
)
if phrase:
    found = query(
        f"""
        select receipt_date, kind, inquiry_number, title,
               string_agg(deputy_name, ', ' order by author_position) as authors,
               bool_or(is_duplicate) as is_duplicate, any_value(answers_count) as answers
        from marts.obt_sejm__inquiry
        where term = $1 {kind_filter} and title ilike '%' || $2 || '%'
        group by receipt_date, kind, inquiry_number, title
        order by receipt_date desc
        limit 500
        """,
        [term, phrase],
    )
    st.caption(f"Found {len(found)} (at most 500 are shown).")
    st.dataframe(
        found,
        hide_index=True,
        width="stretch",
        column_config={
            "receipt_date": st.column_config.DateColumn(
                "Received", format="D MMM YYYY"
            ),
            "kind": "Kind",
            "inquiry_number": "No.",
            "title": st.column_config.TextColumn("Title", width="large"),
            "authors": "Authors",
            "is_duplicate": "Duplicate",
            "answers": "Answers",
        },
    )
