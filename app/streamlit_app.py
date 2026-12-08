"""Budget Request Tracker - demo app.

Run:  streamlit run app/streamlit_app.py
Data: a local SQLite file (data/tracker.db), filled with made-up sample data on first run.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tracker import Tracker, models as m, notifications as note, reporting  # noqa: E402
from tracker import extract as ex  # noqa: E402
from tracker import sample_data  # noqa: E402

DB_PATH = ROOT / "data" / "tracker.db"
FY = date.today().year + 1

st.set_page_config(page_title="Budget Request Tracker", layout="wide")


@st.cache_resource
def get_tracker() -> Tracker:
    DB_PATH.parent.mkdir(exist_ok=True)
    fresh = not DB_PATH.exists()
    t = Tracker(DB_PATH)
    if fresh:
        sample_data.load(t)
    return t


t = get_tracker()
depts = [dict(d) for d in t.departments()]
dept_names = [d["name"] for d in depts]
dept_by_name = {d["name"]: d for d in depts}


def money(x: float) -> str:
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def log_and_receipt(req: m.BudgetRequest) -> str:
    rid = t.submit(req)
    row = t.get(rid)
    subj, body = note.receipt(row)
    t.queue_email(rid, row["submitted_email"], subj, body, "receipt")
    return row["request_code"]


st.sidebar.title("Budget Request Tracker")
st.sidebar.caption("Prototype with made-up data")
page = st.sidebar.radio("Go to", ["Status dashboard", "Submit a request", "Read a request email",
                                  "Work the queue", "Outbox"])
if st.sidebar.button("Reset demo data"):
    get_tracker.clear()
    DB_PATH.unlink(missing_ok=True)
    st.rerun()

# ------------------------------------------------------------------ dashboard
if page == "Status dashboard":
    st.header("Where every department stands")
    s = reporting.summary(t)
    c = st.columns(5)
    c[0].metric("Departments complete", f"{s['complete']} of {s['departments']}")
    c[1].metric("Requests logged", s["requests"])
    c[2].metric("Still open", s["open"])
    c[3].metric("Net budget change", money(s["net_change"]))
    c[4].metric("Avg days to confirm", s["avg_days_to_confirm"] if s["avg_days_to_confirm"] is not None else "-")

    ds = reporting.department_status(t)
    st.subheader("By department")
    view = ds[["department", "overall_status", "total_requests", "open_requests",
               f"n_{m.NEEDS_INFO}", f"n_{m.ENTERED}", "net_change", "oldest_open_days", "manager"]].rename(columns={
        "overall_status": "Status", "total_requests": "Requests", "open_requests": "Open",
        f"n_{m.NEEDS_INFO}": "Needs info", f"n_{m.ENTERED}": "Awaiting their confirmation",
        "net_change": "Net change ($)", "oldest_open_days": "Oldest open (days)",
        "department": "Department", "manager": "Manager"})
    st.dataframe(view, hide_index=True, width="stretch",
                 column_config={"Net change ($)": st.column_config.NumberColumn(format="accounting")})

    st.subheader("Requests by stage")
    df = reporting.requests_frame(t)
    stage_counts = df["status"].value_counts().reindex(m.STATUSES, fill_value=0)
    st.bar_chart(stage_counts, horizontal=True)

    st.subheader("Overdue (open more than 5 days)")
    od = reporting.overdue(t, days=5)
    if od.empty:
        st.success("Nothing overdue.")
    else:
        st.dataframe(od[["request_code", "department", "status", "amount", "days_open", "assigned_analyst"]],
                     hide_index=True, width="stretch")
        if st.button("Queue reminder emails to department managers"):
            n = 0
            for dname, grp in od.groupby("department"):
                d = dept_by_name[dname]
                rows = [t.get(int(i)) for i in grp["id"]]
                subj, body = note.reminder(d["manager"], dname, rows)
                t.queue_email(None, d["manager_email"], subj, body, "reminder")
                n += 1
            st.success(f"Queued {n} reminder emails. See the Outbox.")

# ------------------------------------------------------------------ submit form
elif page == "Submit a request":
    st.header("Submit a budget change request")
    st.caption("This is the single intake point. Every request gets a reference number and a receipt.")
    with st.form("submit"):
        col1, col2 = st.columns(2)
        dname = col1.selectbox("Department", dept_names)
        rtype = col2.selectbox("Request type", m.REQUEST_TYPES)
        account = col1.text_input("GL account", placeholder="e.g. 62000")
        amount = col2.number_input("Amount ($, negative for a reduction)", step=1000.0, value=0.0)
        reason = st.text_area("Reason / justification")
        who = col1.text_input("Your name", value=dept_by_name[dname]["manager"] if dname else "")
        email = col2.text_input("Your email", value=dept_by_name[dname]["manager_email"] if dname else "")
        ok = st.form_submit_button("Submit")
    if ok:
        req = m.BudgetRequest(department=dname, cost_center=dept_by_name[dname]["cost_center"],
                              request_type=rtype, account=account, amount=amount, reason=reason,
                              submitted_by=who, submitted_email=email, fiscal_year=FY)
        try:
            code = log_and_receipt(req)
            st.success(f"Logged as {code}. A receipt is in the Outbox.")
        except ValueError as e:
            st.error(f"Not logged: {e}")

# ------------------------------------------------------------------ email intake
elif page == "Read a request email":
    st.header("Turn a request email into a draft")
    st.caption("The extractor fills in a draft. Nothing is logged until an analyst checks it and clicks Log.")
    sample = ("From: Owen Brooks\nSubject: FY budget change - Gastroenterology\n\n"
              "Hi team, please increase account 62000 by $18,500 for Gastroenterology.\n"
              "Reason: procedure volume is up and supply costs rose with it.\n\nThanks, Owen")
    text = st.text_area("Paste the email", value=sample, height=180)
    if st.button("Read email"):
        st.session_state["draft"] = ex.extract(text, depts)
    draft: ex.Draft | None = st.session_state.get("draft")
    if draft:
        st.info(f"Extracted by: {draft.source}. Check the highlighted fields before logging.")
        v = draft.values
        flag = lambda f: " (check)" if f in draft.needs_review else ""  # noqa: E731
        with st.form("review"):
            col1, col2 = st.columns(2)
            idx = dept_names.index(v["department"]) if v.get("department") in dept_names else 0
            dname = col1.selectbox("Department" + flag("department"), dept_names, index=idx)
            tidx = m.REQUEST_TYPES.index(v["request_type"]) if v.get("request_type") in m.REQUEST_TYPES else 0
            rtype = col2.selectbox("Request type" + flag("request_type"), m.REQUEST_TYPES, index=tidx)
            account = col1.text_input("GL account" + flag("account"), value=v.get("account") or "")
            amount = col2.number_input("Amount" + flag("amount"), value=float(v.get("amount") or 0), step=500.0)
            reason = st.text_area("Reason" + flag("reason"), value=v.get("reason") or "")
            reviewer = st.text_input("Reviewed by (analyst)")
            ok = st.form_submit_button("Log request")
        if ok:
            if not reviewer.strip():
                st.error("Enter the reviewing analyst's name before logging.")
            else:
                d = dept_by_name[dname]
                req = m.BudgetRequest(department=dname, cost_center=d["cost_center"], request_type=rtype,
                                      account=account, amount=amount, reason=reason,
                                      submitted_by=d["manager"], submitted_email=d["manager_email"],
                                      fiscal_year=FY, assigned_analyst=reviewer,
                                      notes=f"From email; extracted by {draft.source}; reviewed by {reviewer}")
                try:
                    code = log_and_receipt(req)
                    st.success(f"Logged as {code}. Receipt queued.")
                    del st.session_state["draft"]
                except ValueError as e:
                    st.error(f"Not logged: {e}")

# ------------------------------------------------------------------ queue
elif page == "Work the queue":
    st.header("Work the queue")
    col1, col2 = st.columns(2)
    fstatus = col1.selectbox("Status", ["All open"] + m.STATUSES)
    fdept = col2.selectbox("Department", ["All"] + dept_names)
    rows = t.requests(status=None if fstatus == "All open" else fstatus,
                      department=None if fdept == "All" else fdept)
    if fstatus == "All open":
        rows = [r for r in rows if r["status"] in m.OPEN_STATUSES]
    if not rows:
        st.info("No requests match.")
    else:
        table = pd.DataFrame([dict(r) for r in rows])[
            ["request_code", "department", "request_type", "account", "amount", "status",
             "submitted_on", "assigned_analyst", "approved_by"]].rename(columns={
                "request_code": "Request ID", "department": "Department", "request_type": "Type",
                "account": "Account", "amount": "Amount", "status": "Status", "submitted_on": "Submitted",
                "assigned_analyst": "Analyst", "approved_by": "Approved by"})
        st.dataframe(table, hide_index=True, width="stretch",
                     column_config={"Amount": st.column_config.NumberColumn(format="accounting")})
        pick = st.selectbox("Open a request", [r["request_code"] for r in rows])
        row = next(r for r in rows if r["request_code"] == pick)
        st.markdown(f"**{row['request_code']}** - {row['department']} - {row['request_type']} - "
                    f"account {row['account']} - **{money(row['amount'])}**  \n{row['reason']}")
        st.markdown(f"Status: **{row['status']}**")
        nexts = sorted(m.TRANSITIONS[row["status"]])
        if nexts:
            with st.form("move"):
                to = st.selectbox("Move to", nexts)
                actor = st.text_input("Your name (recorded as the approver / person making the change)")
                comment = st.text_input("Comment (required for Needs Info)")
                go = st.form_submit_button("Update")
            if go:
                try:
                    t.move(row["id"], to, actor, comment)
                    fresh = t.get(row["id"])
                    if to == m.NEEDS_INFO:
                        subj, body = note.needs_info(fresh, comment)
                        t.queue_email(row["id"], fresh["submitted_email"], subj, body, "needs_info")
                    elif to == m.ENTERED:
                        subj, body = note.please_verify(fresh)
                        t.queue_email(row["id"], fresh["submitted_email"], subj, body, "please_verify")
                    st.success(f"{pick} moved to {to}.")
                    st.rerun()
                except m.TransitionError as e:
                    st.error(str(e))
        st.subheader("History")
        st.dataframe(pd.DataFrame([dict(h) for h in t.history(row["id"])])[
            ["changed_on", "from_status", "to_status", "changed_by", "comment"]],
            hide_index=True, width="stretch")

# ------------------------------------------------------------------ outbox
elif page == "Outbox":
    st.header("Outbox")
    st.caption("Emails the tracker would send. In production, Power Automate sends these from the shared budget mailbox.")
    for e in t.outbox()[:50]:
        with st.expander(f"{e['created_on']}  [{e['kind']}]  to {e['to_email']}: {e['subject']}"):
            st.text(e["body"])
