"""Made-up departments and requests for demos and tests. No real organization's data."""
from __future__ import annotations

import random
from datetime import date, timedelta

from . import models as m
from .db import Tracker

DEPARTMENTS = [
    ("Cardiology Clinic", "4100", "Dana Whitfield"),
    ("Dermatology", "4120", "Marcus Lee"),
    ("Endocrinology", "4140", "Priya Nair"),
    ("Family Medicine - East", "4200", "Tom Alvarez"),
    ("Family Medicine - West", "4210", "Grace Kim"),
    ("Gastroenterology", "4300", "Owen Brooks"),
    ("Internal Medicine", "4320", "Leah Patel"),
    ("Neurology", "4400", "Sam Ortega"),
    ("Orthopedics", "4500", "Nina Rossi"),
    ("Pediatrics", "4600", "Ellen Park"),
    ("Pulmonology", "4700", "Victor Hayes"),
    ("Behavioral Health", "4800", "Maya Chen"),
    ("Urgent Care", "4900", "Ray Duncan"),
    ("Practice Operations", "5100", "Carla Gomez"),
    ("Revenue Cycle", "5200", "Ian Foster"),
]

ACCOUNTS = {
    "Operating - Salaries & Wages": ["60100", "60150"],
    "Operating - Supplies": ["62000", "62100"],
    "Operating - Purchased Services": ["64000"],
    "Operating - Other Expense": ["66000"],
    "Operating - Revenue / Volume": ["40100"],
    "Capital - Equipment": ["17100"],
    "Capital - Renovation / Facilities": ["17200"],
    "Capital - IT": ["17300"],
}

REASONS = {
    "Operating - Salaries & Wages": ["Add 0.5 FTE medical assistant for expanded clinic hours",
                                     "Overtime running above plan due to two open positions"],
    "Operating - Supplies": ["Higher visit volume increasing exam supplies",
                             "Vendor price increase on injectables"],
    "Operating - Purchased Services": ["New interpreter services contract",
                                       "Equipment maintenance agreement renewal"],
    "Operating - Other Expense": ["Staff education and certification costs"],
    "Operating - Revenue / Volume": ["New provider starting in March adds visits",
                                     "Lower visits expected during renovation"],
    "Capital - Equipment": ["Replace ultrasound unit past useful life", "Two new exam tables"],
    "Capital - Renovation / Facilities": ["Reconfigure check-in area"],
    "Capital - IT": ["Replace 12 workstations at end of life"],
}

ANALYSTS = ["J. Rivera", "K. Shah", "A. Moore"]


def _email(name: str) -> str:
    first, last = name.lower().split()[0], name.lower().split()[-1]
    return f"{first}.{last}@example.org"


def load(tracker: Tracker, today: date | None = None, n_requests: int = 70, seed: int = 7) -> None:
    today = today or date.today()
    rng = random.Random(seed)
    for name, cc, mgr in DEPARTMENTS:
        tracker.upsert_department(name, cc, mgr, _email(mgr))

    # Leave two departments with no requests so the dashboard shows "Not Started".
    active = DEPARTMENTS[:-2]
    for _ in range(n_requests):
        name, cc, mgr = rng.choice(active)
        rtype = rng.choice(m.REQUEST_TYPES)
        capital = rtype.startswith("Capital")
        amount = rng.choice([1, 1, 1, -1]) * rng.randrange(5, 250 if capital else 90) * 1000
        submitted = today - timedelta(days=rng.randint(1, 35))
        rid = tracker.submit(m.BudgetRequest(
            department=name, cost_center=cc, request_type=rtype,
            account=rng.choice(ACCOUNTS[rtype]), amount=amount,
            reason=rng.choice(REASONS[rtype]), submitted_by=mgr, submitted_email=_email(mgr),
            fiscal_year=today.year + 1, submitted_on=submitted, assigned_analyst=rng.choice(ANALYSTS),
        ))
        # Walk each request part of the way through the workflow.
        stage = rng.choices(["sub", "info", "appr", "ent", "conf", "rej"], [12, 8, 12, 18, 45, 5])[0]
        day = submitted
        def step(to, actor, comment=""):
            nonlocal day
            day = min(today, day + timedelta(days=rng.randint(1, 4)))
            tracker.move(rid, to, actor, comment, on=day)
        if stage == "info":
            step(m.NEEDS_INFO, "Financial Planning", "Please attach the vendor quote")
        elif stage == "rej":
            step(m.REJECTED, "Financial Planning", "Already included in the base budget")
        elif stage in ("appr", "ent", "conf"):
            step(m.APPROVED, "Budget Director")
            if stage in ("ent", "conf"):
                step(m.ENTERED, "Financial Planning", "Entered in budget system")
            if stage == "conf":
                step(m.CONFIRMED, mgr, "Looks right")
