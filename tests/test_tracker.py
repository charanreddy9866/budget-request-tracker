import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tracker import Tracker, models as m, notifications as note, reporting, sample_data  # noqa: E402
from tracker.extract import rule_based_extract, _parse_amount  # noqa: E402

TODAY = date(2026, 11, 30)


@pytest.fixture
def t():
    tr = Tracker(":memory:")
    tr.upsert_department("Cardiology Clinic", "4100", "Dana Whitfield", "dana.whitfield@example.org")
    tr.upsert_department("Pediatrics", "4600", "Ellen Park", "ellen.park@example.org")
    return tr


def make(**kw):
    base = dict(department="Cardiology Clinic", cost_center="4100", request_type="Operating - Supplies",
                account="62000", amount=12000, reason="Higher visit volume", submitted_by="Dana Whitfield",
                submitted_email="dana.whitfield@example.org", fiscal_year=2027, submitted_on=date(2026, 11, 20))
    base.update(kw)
    return m.BudgetRequest(**base)


def test_submit_assigns_code_and_history(t):
    rid = t.submit(make())
    row = t.get(rid)
    assert row["request_code"] == "BR-FY27-0001"
    assert row["status"] == m.SUBMITTED
    assert [h["to_status"] for h in t.history(rid)] == [m.SUBMITTED]


def test_incomplete_request_is_refused(t):
    with pytest.raises(ValueError, match="amount"):
        t.submit(make(amount=0))
    with pytest.raises(ValueError, match="not on the department list"):
        t.submit(make(department="Made Up Dept"))


def test_full_workflow_records_signoff_dates(t):
    rid = t.submit(make())
    t.move(rid, m.APPROVED, "Budget Director", on=date(2026, 11, 22))
    t.move(rid, m.ENTERED, "Analyst", on=date(2026, 11, 23))
    t.move(rid, m.CONFIRMED, "Dana Whitfield", on=date(2026, 11, 24))
    row = t.get(rid)
    assert row["approved_by"] == "Budget Director"
    assert (row["approved_on"], row["entered_on"], row["confirmed_on"]) == ("2026-11-22", "2026-11-23", "2026-11-24")
    assert len(t.history(rid)) == 4


def test_cannot_skip_signoff_or_reopen(t):
    rid = t.submit(make())
    with pytest.raises(m.TransitionError):
        t.move(rid, m.ENTERED, "Analyst")          # must be approved first
    t.move(rid, m.REJECTED, "Budget Director", "Duplicate")
    with pytest.raises(m.TransitionError):
        t.move(rid, m.APPROVED, "Budget Director")  # closed stays closed


def test_needs_info_requires_comment(t):
    rid = t.submit(make())
    with pytest.raises(m.TransitionError, match="missing"):
        t.move(rid, m.NEEDS_INFO, "Analyst", "")
    t.move(rid, m.NEEDS_INFO, "Analyst", "Attach the quote")
    assert t.get(rid)["status"] == m.NEEDS_INFO


def test_department_status_rollup(t):
    a = t.submit(make())
    t.submit(make(amount=-5000))
    t.move(a, m.APPROVED, "Budget Director", on=date(2026, 11, 21))
    t.move(a, m.ENTERED, "Analyst", on=date(2026, 11, 22))
    ds = reporting.department_status(t, today=TODAY).set_index("department")
    assert ds.loc["Cardiology Clinic", "overall_status"] == "Waiting on Department"
    assert ds.loc["Cardiology Clinic", "net_change"] == 7000
    assert ds.loc["Cardiology Clinic", "oldest_open_days"] == 10
    assert ds.loc["Pediatrics", "overall_status"] == "Not Started"


def test_rejected_amounts_excluded_and_complete_status(t):
    a = t.submit(make(department="Pediatrics", cost_center="4600"))
    b = t.submit(make(department="Pediatrics", cost_center="4600", amount=99000))
    t.move(b, m.REJECTED, "Budget Director", "Not needed")
    for s, who in ((m.APPROVED, "Budget Director"), (m.ENTERED, "Analyst"), (m.CONFIRMED, "Ellen Park")):
        t.move(a, s, who)
    row = reporting.department_status(t, today=TODAY).set_index("department").loc["Pediatrics"]
    assert row["overall_status"] == "Complete"
    assert row["net_change"] == 12000


def test_overdue_list(t):
    t.submit(make(submitted_on=date(2026, 11, 10)))
    t.submit(make(submitted_on=date(2026, 11, 29)))
    od = reporting.overdue(t, days=5, today=TODAY)
    assert list(od["days_open"]) == [20]


def test_emails_include_reference_and_amount(t):
    rid = t.submit(make(amount=-4500))
    subj, body = note.receipt(t.get(rid))
    assert "BR-FY27-0001" in subj and "-$4,500" in body
    subj, body = note.please_verify(t.get(rid))
    assert "verify" in subj.lower()


@pytest.mark.parametrize("text,expected", [
    ("increase by $18,500", 18500), ("reduce by $2,000", -2000), ("add $45k", 45000),
    ("($7,250)", -7250), ("about $1.2M", 1_200_000), ("no money mentioned", None),
])
def test_parse_amount(text, expected):
    assert _parse_amount(text) == expected


def test_rule_extract_and_review_flags(t):
    depts = [dict(d) for d in t.departments()]
    email = ("Please increase account 62000 by $18,500 for Cardiology Clinic.\n"
             "Reason: visit volume is up and supply use rose with it.")
    d = rule_based_extract(email, depts)
    assert d.values["department"] == "Cardiology Clinic" and d.values["cost_center"] == "4100"
    assert d.values["account"] == "62000" and d.values["amount"] == 18500
    assert d.values["request_type"] == "Operating - Supplies"
    assert "request_type" in d.needs_review      # a person always confirms the type
    assert "amount" not in d.needs_review

    vague = rule_based_extract("Can we get more money next year?", depts)
    assert {"department", "amount", "account"} <= set(vague.needs_review)


def test_sample_data_loads_and_is_consistent():
    tr = Tracker(":memory:")
    sample_data.load(tr, today=TODAY)
    s = reporting.summary(tr, today=TODAY)
    assert s["departments"] == 15 and s["requests"] == 70
    ds = reporting.department_status(tr, today=TODAY)
    assert (ds["overall_status"] == "Not Started").sum() == 2
    for r in tr.requests(status=m.CONFIRMED):
        assert r["approved_by"] and r["entered_on"] and r["confirmed_on"]
