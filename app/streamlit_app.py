"""Presentation layer: a Streamlit app over the dbt marts in the DuckLake warehouse.

Run from the repo root with `make app` (reads the lake connection from ENV_FILE).
"""

import streamlit as st

st.set_page_config(
    page_title="Sejm in Numbers",
    page_icon=":material/account_balance:",
    layout="wide",
)

pages = {
    "": [
        st.Page(
            "views/overview.py",
            title="Overview",
            icon=":material/dashboard:",
            default=True,
        ),
    ],
    "Votings": [
        st.Page(
            "views/club_votes.py", title="Club agreement", icon=":material/handshake:"
        ),
        st.Page("views/discipline.py", title="Club discipline", icon=":material/rule:"),
    ],
    "Legislation": [
        st.Page(
            "views/legislation.py", title="Legislative process", icon=":material/gavel:"
        ),
    ],
    "Government oversight": [
        st.Page(
            "views/inquiries.py",
            title="Inquiries",
            icon=":material/help:",
        ),
    ],
    "Debate": [
        st.Page(
            "views/statements.py",
            title="Statements",
            icon=":material/record_voice_over:",
        ),
        st.Page(
            "views/interjections.py", title="Interjections", icon=":material/campaign:"
        ),
    ],
    "Committees": [
        st.Page(
            "views/committees.py", title="Committee meetings", icon=":material/groups:"
        ),
    ],
}

st.navigation(pages).run()
