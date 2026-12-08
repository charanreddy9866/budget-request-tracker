"""Data model for budget change requests and the status workflow."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

# Workflow stages, in order. A request moves left to right; "Needs Info" can
# send it back to the department, and "Rejected" closes it without a change.
SUBMITTED = "Submitted"
NEEDS_INFO = "Needs Info"
APPROVED = "Approved"
ENTERED = "Entered in Budget System"
CONFIRMED = "Confirmed by Department"
REJECTED = "Rejected"

STATUSES = [SUBMITTED, NEEDS_INFO, APPROVED, ENTERED, CONFIRMED, REJECTED]
OPEN_STATUSES = {SUBMITTED, NEEDS_INFO, APPROVED, ENTERED}
CLOSED_STATUSES = {CONFIRMED, REJECTED}

# Allowed moves. Anything not listed here is refused, so the log can't skip
# the sign-off step or reopen a closed request by accident.
TRANSITIONS: dict[str, set[str]] = {
    SUBMITTED: {NEEDS_INFO, APPROVED, REJECTED},
    NEEDS_INFO: {SUBMITTED, REJECTED},
    APPROVED: {ENTERED, NEEDS_INFO},
    ENTERED: {CONFIRMED, NEEDS_INFO},
    CONFIRMED: set(),
    REJECTED: set(),
}

REQUEST_TYPES = [
    "Operating - Salaries & Wages",
    "Operating - Supplies",
    "Operating - Purchased Services",
    "Operating - Other Expense",
    "Operating - Revenue / Volume",
    "Capital - Equipment",
    "Capital - Renovation / Facilities",
    "Capital - IT",
]


class TransitionError(ValueError):
    """Raised when a status change is not allowed by the workflow."""


@dataclass
class BudgetRequest:
    department: str
    cost_center: str
    request_type: str
    account: str
    amount: float
    reason: str
    submitted_by: str
    submitted_email: str
    fiscal_year: int
    id: Optional[int] = None
    request_code: Optional[str] = None
    status: str = SUBMITTED
    submitted_on: date = field(default_factory=date.today)
    assigned_analyst: str = ""
    approved_by: str = ""
    approved_on: Optional[date] = None
    entered_on: Optional[date] = None
    confirmed_on: Optional[date] = None
    notes: str = ""

    def validate(self) -> list[str]:
        """Return a list of problems; an empty list means the request is complete."""
        problems = []
        for name in ("department", "cost_center", "request_type", "account", "reason",
                     "submitted_by", "submitted_email"):
            if not str(getattr(self, name) or "").strip():
                problems.append(f"{name.replace('_', ' ')} is required")
        if self.request_type and self.request_type not in REQUEST_TYPES:
            problems.append(f"request type '{self.request_type}' is not a known type")
        if self.amount is None or self.amount == 0:
            problems.append("amount must be a non-zero number (use a negative number for a reduction)")
        if self.submitted_email and "@" not in self.submitted_email:
            problems.append("submitted email does not look like an email address")
        return problems
