"""SQLite storage for the request log, with the workflow rules enforced in one place."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator, Optional

from . import models as m

SCHEMA = """
CREATE TABLE IF NOT EXISTS departments (
    name TEXT PRIMARY KEY,
    cost_center TEXT NOT NULL,
    manager TEXT NOT NULL,
    manager_email TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_code TEXT UNIQUE,
    fiscal_year INTEGER NOT NULL,
    department TEXT NOT NULL REFERENCES departments(name),
    cost_center TEXT NOT NULL,
    request_type TEXT NOT NULL,
    account TEXT NOT NULL,
    amount REAL NOT NULL,
    reason TEXT NOT NULL,
    submitted_by TEXT NOT NULL,
    submitted_email TEXT NOT NULL,
    submitted_on TEXT NOT NULL,
    status TEXT NOT NULL,
    assigned_analyst TEXT DEFAULT '',
    approved_by TEXT DEFAULT '',
    approved_on TEXT,
    entered_on TEXT,
    confirmed_on TEXT,
    notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL REFERENCES requests(id),
    changed_on TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    changed_by TEXT NOT NULL,
    comment TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER REFERENCES requests(id),
    created_on TEXT NOT NULL,
    to_email TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    kind TEXT NOT NULL
);
"""


class Tracker:
    """All reads and writes go through this class so the workflow rules always apply."""

    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.conn
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ---------- departments ----------
    def upsert_department(self, name: str, cost_center: str, manager: str, manager_email: str) -> None:
        with self._tx() as c:
            c.execute(
                "INSERT INTO departments(name, cost_center, manager, manager_email) VALUES (?,?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET cost_center=excluded.cost_center, "
                "manager=excluded.manager, manager_email=excluded.manager_email",
                (name, cost_center, manager, manager_email),
            )

    def departments(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM departments ORDER BY name").fetchall()

    # ---------- requests ----------
    def submit(self, req: m.BudgetRequest, actor: Optional[str] = None) -> int:
        problems = req.validate()
        if not self.conn.execute("SELECT 1 FROM departments WHERE name=?", (req.department,)).fetchone():
            problems.append(f"department '{req.department}' is not on the department list")
        if problems:
            raise ValueError("; ".join(problems))
        with self._tx() as c:
            cur = c.execute(
                "INSERT INTO requests(fiscal_year, department, cost_center, request_type, account, amount, "
                "reason, submitted_by, submitted_email, submitted_on, status, assigned_analyst, notes) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (req.fiscal_year, req.department, req.cost_center, req.request_type, req.account,
                 float(req.amount), req.reason, req.submitted_by, req.submitted_email,
                 req.submitted_on.isoformat(), m.SUBMITTED, req.assigned_analyst, req.notes),
            )
            rid = cur.lastrowid
            code = f"BR-FY{req.fiscal_year % 100:02d}-{rid:04d}"
            c.execute("UPDATE requests SET request_code=? WHERE id=?", (code, rid))
            c.execute(
                "INSERT INTO history(request_id, changed_on, from_status, to_status, changed_by, comment) "
                "VALUES (?,?,?,?,?,?)",
                (rid, req.submitted_on.isoformat(), None, m.SUBMITTED, actor or req.submitted_by, "Request received"),
            )
        return rid

    def get(self, request_id: int) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
        if row is None:
            raise KeyError(f"request {request_id} not found")
        return row

    def requests(self, status: Optional[str] = None, department: Optional[str] = None) -> list[sqlite3.Row]:
        sql, args = "SELECT * FROM requests WHERE 1=1", []
        if status:
            sql += " AND status=?"
            args.append(status)
        if department:
            sql += " AND department=?"
            args.append(department)
        return self.conn.execute(sql + " ORDER BY id", args).fetchall()

    def history(self, request_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM history WHERE request_id=? ORDER BY id", (request_id,)
        ).fetchall()

    def assign(self, request_id: int, analyst: str) -> None:
        with self._tx() as c:
            c.execute("UPDATE requests SET assigned_analyst=? WHERE id=?", (analyst, request_id))

    def move(self, request_id: int, to_status: str, actor: str, comment: str = "",
             on: Optional[date] = None) -> None:
        """Change a request's status if the workflow allows it, and record who did it."""
        on = on or date.today()
        row = self.get(request_id)
        current = row["status"]
        if to_status not in m.TRANSITIONS.get(current, set()):
            raise m.TransitionError(f"{row['request_code']}: cannot move from '{current}' to '{to_status}'")
        if to_status == m.APPROVED and not actor.strip():
            raise m.TransitionError("approval needs the approver's name")
        if to_status == m.NEEDS_INFO and not comment.strip():
            raise m.TransitionError("say what information is missing when sending a request back")
        sets = {"status": to_status}
        if to_status == m.APPROVED:
            sets.update(approved_by=actor, approved_on=on.isoformat())
        elif to_status == m.ENTERED:
            sets["entered_on"] = on.isoformat()
        elif to_status == m.CONFIRMED:
            sets["confirmed_on"] = on.isoformat()
        assignments = ", ".join(f"{k}=?" for k in sets)
        with self._tx() as c:
            c.execute(f"UPDATE requests SET {assignments} WHERE id=?", (*sets.values(), request_id))
            c.execute(
                "INSERT INTO history(request_id, changed_on, from_status, to_status, changed_by, comment) "
                "VALUES (?,?,?,?,?,?)",
                (request_id, on.isoformat(), current, to_status, actor, comment),
            )

    # ---------- outbox ----------
    def queue_email(self, request_id: Optional[int], to_email: str, subject: str, body: str,
                    kind: str, on: Optional[date] = None) -> None:
        with self._tx() as c:
            c.execute(
                "INSERT INTO outbox(request_id, created_on, to_email, subject, body, kind) VALUES (?,?,?,?,?,?)",
                (request_id, (on or date.today()).isoformat(), to_email, subject, body, kind),
            )

    def outbox(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM outbox ORDER BY id DESC").fetchall()
