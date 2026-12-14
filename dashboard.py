"""Local, read-only view of file integrity history."""
import sqlite3
from contextlib import closing

import streamlit as st

from integrity import connect, database, drift

st.set_page_config(page_title="File integrity monitor", page_icon="🔍", layout="wide")
st.title("File integrity monitor")
st.caption("SHA-256  /  Local history  /  All times in UTC")


@st.fragment(run_every=5)
def overview():
    if not database().is_file():
        st.info("Create a baseline first. Run python fim.py init FOLDER in a terminal.")
        return
    try:
        with closing(connect(readonly=True)) as db:
            db.execute("BEGIN")
            root, started, checked = db.execute("SELECT * FROM monitor").fetchone()
            count = db.execute("SELECT COUNT(*) FROM current_files").fetchone()[0]
            total = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            diff = drift(db)
            rows = db.execute("SELECT time,kind,path,previous,digest FROM events "
                              "ORDER BY id DESC LIMIT 500").fetchall()
    except sqlite3.Error:
        st.error("Cannot read history. Check FIM_DB and initialize the monitor.")
        return
    st.text(root)
    st.caption(f"Baseline {started}  ·  Last successful scan {checked}")
    a, b, c = st.columns(3)
    a.metric("Tracked files", count)
    b.metric("Baseline differences", len(diff))
    c.metric("Recorded events", total)
    st.subheader("Changes since baseline")
    columns = ["Change", "File", "Previous SHA-256", "Current SHA-256"]
    if diff:
        st.dataframe([dict(zip(columns, row)) for row in diff], hide_index=True)
    else:
        st.success("The last scan matched the original baseline.")
    st.subheader("Recent activity")
    st.caption("Latest 500 events. Keep python fim.py watch running to record changes.")
    kind = st.selectbox("Event type", ["All", "created", "modified", "deleted"])
    query = st.text_input("Filter by file path")
    visible = [dict(zip(["UTC", *columns], row)) for row in rows
               if (kind == "All" or row[1] == kind) and query.casefold() in row[2].casefold()]
    if visible:
        st.dataframe(visible, hide_index=True)
    else:
        st.info("No matching events.")


overview()
