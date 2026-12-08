"""Status views: which departments are done, what's open, and how long things take."""
from __future__ import annotations

from datetime import date

import pandas as pd

from . import models as m


def requests_frame(tracker) -> pd.DataFrame:
    rows = [dict(r) for r in tracker.requests()]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    for col in ("submitted_on", "approved_on", "entered_on", "confirmed_on"):
        df[col] = pd.to_datetime(df[col])
    return df


def department_status(tracker, today: date | None = None) -> pd.DataFrame:
    """One row per department: counts by stage, net dollar change, oldest open item and overall status.

    Overall status:
      Not Started  - no requests yet
      Waiting on Department - something is in Needs Info or waiting for their confirmation
      In Progress  - open items that finance is working on
      Complete     - every request is confirmed or rejected
    """
    today = pd.Timestamp(today or date.today())
    depts = pd.DataFrame([dict(d) for d in tracker.departments()])
    df = requests_frame(tracker)
    out = []
    for _, d in depts.iterrows():
        sub = df[df["department"] == d["name"]] if not df.empty else df
        counts = {s: int((sub["status"] == s).sum()) if not sub.empty else 0 for s in m.STATUSES}
        open_mask = sub["status"].isin(m.OPEN_STATUSES) if not sub.empty else []
        open_items = sub[open_mask] if not sub.empty else sub
        total = len(sub)
        if total == 0:
            overall = "Not Started"
        elif counts[m.NEEDS_INFO] or counts[m.ENTERED]:
            overall = "Waiting on Department"
        elif len(open_items):
            overall = "In Progress"
        else:
            overall = "Complete"
        net = float(sub.loc[sub["status"] != m.REJECTED, "amount"].sum()) if total else 0.0
        oldest = int((today - open_items["submitted_on"].min()).days) if len(open_items) else 0
        out.append({
            "department": d["name"], "cost_center": d["cost_center"], "manager": d["manager"],
            "overall_status": overall, "total_requests": total, "open_requests": len(open_items),
            **{f"n_{s}": counts[s] for s in m.STATUSES},
            "net_change": net, "oldest_open_days": oldest,
        })
    order = {"Waiting on Department": 0, "In Progress": 1, "Not Started": 2, "Complete": 3}
    res = pd.DataFrame(out)
    return res.sort_values(by=["overall_status", "oldest_open_days"],
                           key=lambda s: s.map(order) if s.name == "overall_status" else -s).reset_index(drop=True)


def summary(tracker, today: date | None = None) -> dict:
    """Headline numbers for the top of the dashboard."""
    df = requests_frame(tracker)
    ds = department_status(tracker, today)
    if df.empty:
        return {"departments": len(ds), "complete": 0, "requests": 0, "open": 0,
                "net_change": 0.0, "avg_days_to_confirm": None}
    done = df.dropna(subset=["confirmed_on"])
    avg = float((done["confirmed_on"] - done["submitted_on"]).dt.days.mean()) if len(done) else None
    return {
        "departments": len(ds),
        "complete": int((ds["overall_status"] == "Complete").sum()),
        "requests": len(df),
        "open": int(df["status"].isin(m.OPEN_STATUSES).sum()),
        "net_change": float(df.loc[df["status"] != m.REJECTED, "amount"].sum()),
        "avg_days_to_confirm": round(avg, 1) if avg is not None else None,
    }


def overdue(tracker, days: int = 5, today: date | None = None) -> pd.DataFrame:
    """Open requests older than `days`, oldest first - the list reminders are built from."""
    today = pd.Timestamp(today or date.today())
    df = requests_frame(tracker)
    if df.empty:
        return df
    df = df[df["status"].isin(m.OPEN_STATUSES)].copy()
    df["days_open"] = (today - df["submitted_on"]).dt.days
    return df[df["days_open"] > days].sort_values("days_open", ascending=False)
