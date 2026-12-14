"""Presentation layer: a Streamlit app over the dbt marts in the DuckLake warehouse.

Run from the repo root with `make app` (reads the lake connection from ENV_FILE).
"""

import streamlit as st

st.set_page_config(
    page_title="Sejm w liczbach",
    page_icon=":material/account_balance:",
    layout="wide",
)

pages = {
    "": [
        st.Page(
            "views/overview.py",
            title="Przegląd",
            icon=":material/dashboard:",
            default=True,
        ),
    ],
    "Głosowania": [
        st.Page(
            "views/club_votes.py", title="Zgodność klubów", icon=":material/handshake:"
        ),
        st.Page(
            "views/discipline.py", title="Dyscyplina klubowa", icon=":material/rule:"
        ),
    ],
    "Legislacja": [
        st.Page(
            "views/legislation.py", title="Proces legislacyjny", icon=":material/gavel:"
        ),
    ],
    "Kontrola rządu": [
        st.Page(
            "views/inquiries.py",
            title="Interpelacje i zapytania",
            icon=":material/help:",
        ),
    ],
    "Debata": [
        st.Page(
            "views/statements.py",
            title="Wystąpienia",
            icon=":material/record_voice_over:",
        ),
        st.Page(
            "views/interjections.py", title="Okrzyki z sali", icon=":material/campaign:"
        ),
    ],
    "Komisje": [
        st.Page(
            "views/committees.py", title="Posiedzenia komisji", icon=":material/groups:"
        ),
    ],
}

st.navigation(pages).run()
