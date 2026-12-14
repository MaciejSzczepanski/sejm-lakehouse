import altair as alt
import polars as pl
import streamlit as st
from common import (
    club_scale,
    data_view,
    fmt_int,
    fmt_pct,
    fold_club,
    query,
    show,
    term_filter,
)

KINDS = {
    "inquiries": "interpelacje i zapytania",
    "interpellations": "interpelacje",
    "written_questions": "zapytania pisemne",
}
MART_KIND = {
    "interpellations": "interpellation",
    "written_questions": "written_question",
}

term = term_filter(
    query("select distinct term from marts.obt_sejm__inquiry")["term"].to_list()
)

st.title("Interpelacje i zapytania pisemne")
st.caption(
    "Kontrola rządu przez posłów (`agg_sejm__club_daily_inquiries`, `obt_sejm__inquiry`). "
    "Duplikat to szablonowa kopia: ten sam autor złożył prawie identyczny tekst tego samego dnia."
)

f1, f2, f3 = st.columns(3)
kind = f1.radio("Rodzaj", list(KINDS), format_func=KINDS.get, horizontal=True)
unique_only = f2.toggle("Bez duplikatów", value=True)
per_member = f3.toggle(
    "Na posła klubu",
    value=True,
    help="Liczba podzielona przez średnią liczebność klubu w miesiącu - porównuje kluby różnej wielkości.",
)
count_col = f"{kind}_unique_count" if unique_only else f"{kind}_count"
kind_filter = "" if kind == "inquiries" else f"and kind = '{MART_KIND[kind]}'"

daily = query(
    f"""
    select date_trunc('month', date)::date as month, club_id,
           sum({count_col}) as n, avg(members_count) as members
    from marts.agg_sejm__club_daily_inquiries
    where term = $1
    group by all
    """,
    [term],
)
monthly = (
    daily.with_columns(fold_club("club_id").alias("club"))
    .group_by("month", "club")
    .agg(pl.col("n").sum(), pl.col("members").sum())
    .with_columns((pl.col("n") / pl.col("members")).alias("per_member"))
    .sort("month")
)
measure = "per_member" if per_member else "n"
measure_title = "Na posła klubu" if per_member else "Liczba"

st.subheader("Miesiąc po miesiącu")
st.caption(
    "Wspólna interpelacja posłów kilku klubów liczy się w każdym z nich. Mniejsze kluby i "
    "niezrzeszeni są zebrani w „Inne”."
)
base = alt.Chart(monthly).encode(
    x=alt.X("month:T", title=None, axis=alt.Axis(format="%m.%Y")),
    y=alt.Y(f"{measure}:Q", title=measure_title),
    color=alt.Color("club:N", scale=club_scale(monthly["club"].unique()), title="Klub"),
    tooltip=[
        alt.Tooltip("club:N", title="Klub"),
        alt.Tooltip("month:T", title="Miesiąc", format="%m.%Y"),
        alt.Tooltip("n:Q", title="Liczba", format=",d"),
        alt.Tooltip("per_member:Q", title="Na posła", format=".2f"),
    ],
)
show(
    (base.mark_line(strokeWidth=2) + base.mark_point(size=30, filled=True)).properties(
        height=320
    )
)
data_view(monthly.pivot(on="club", index="month", values=measure).sort("month"))

st.subheader("Kluby w całej kadencji")
clubs = query(
    f"""
    with months as (
        select club_id, any_value(club_name) as club_name, date_trunc('month', date) as month,
               sum({kind}_count) as all_n, sum({kind}_unique_count) as unique_n,
               sum({kind}_duplicated_count) as dup_n, sum({kind}_group_count) as group_n,
               avg(members_count) as members
        from marts.agg_sejm__club_daily_inquiries
        where term = $1
        group by club_id, month
    )
    select club_id, any_value(club_name) as club_name, sum(all_n) as all_n, sum(unique_n) as unique_n,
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
        "club_id": "Klub",
        "club_name": "Nazwa",
        "all_n": st.column_config.NumberColumn("Wszystkie", format="localized"),
        "unique_n": st.column_config.NumberColumn("Bez duplikatów", format="localized"),
        "dup_share": st.column_config.NumberColumn(
            "Udział duplikatów", format="percent"
        ),
        "group_share": st.column_config.NumberColumn(
            "Współautorskie", format="percent", help="Udział wśród nieduplikatów."
        ),
        "per_member_month": st.column_config.NumberColumn(
            "Na posła i miesiąc", format="%.2f"
        ),
        "avg_members": st.column_config.NumberColumn("Śr. liczebność"),
    },
)

st.subheader("Odpowiedzi")
answers = query(
    f"""
    select kind, count(*) as inquiries,
           avg(is_answered::int) as answered_share,
           median(days_to_first_answer) as median_days,
           avg((answer_delayed_days > 0)::int) as delayed_share
    from marts.obt_sejm__inquiry
    where term = $1 and is_inquiry_row {kind_filter}
    group by kind
    """,
    [term],
)
cols = st.columns(max(len(answers), 1))
for col, row in zip(cols, answers.iter_rows(named=True)):
    label = "Interpelacje" if row["kind"] == "interpellation" else "Zapytania pisemne"
    col.metric(
        f"{label}: z odpowiedzią",
        fmt_pct(row["answered_share"]),
        help=f"Z {fmt_int(row['inquiries'])}.",
    )
    col.metric(f"{label}: mediana dni do odpowiedzi", fmt_int(row["median_days"]))
    col.metric(f"{label}: odpowiedź po terminie", fmt_pct(row["delayed_share"]))

st.subheader("Autorzy")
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
        "deputy_name": "Poseł",
        "clubs": "Klub(y) przy wpływie",
        "inquiries": st.column_config.NumberColumn("Wszystkie", format="localized"),
        "unique_inquiries": st.column_config.NumberColumn(
            "Bez duplikatów", format="localized"
        ),
        "weighted": st.column_config.NumberColumn(
            "Ważone",
            format="%.1f",
            help="Współautorstwo dzielone przez liczbę autorów.",
        ),
        "coauthored": st.column_config.NumberColumn("Współautorskie"),
        "answered_share": st.column_config.NumberColumn(
            "Z odpowiedzią", format="percent"
        ),
    },
)

st.subheader("Wyszukiwarka")
phrase = st.text_input("Fraza w tytule", placeholder="np. szpital, CPK, wilki")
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
    st.caption(f"Znaleziono {len(found)} (pokazujemy do 500).")
    st.dataframe(
        found,
        hide_index=True,
        width="stretch",
        column_config={
            "receipt_date": st.column_config.DateColumn("Wpływ", format="DD.MM.YYYY"),
            "kind": "Rodzaj",
            "inquiry_number": "Nr",
            "title": st.column_config.TextColumn("Tytuł", width="large"),
            "authors": "Autorzy",
            "is_duplicate": "Duplikat",
            "answers": "Odpowiedzi",
        },
    )
