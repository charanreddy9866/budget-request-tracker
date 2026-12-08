"""Email text for each step. The app puts these in an outbox; Power Automate (or a person) sends them."""
from __future__ import annotations

from datetime import date


def _money(amount: float) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.0f}"


def receipt(row) -> tuple[str, str]:
    subject = f"[{row['request_code']}] Budget request received - {row['department']}"
    body = (
        f"Hi {row['submitted_by']},\n\n"
        f"We received your budget change request. Your reference number is {row['request_code']}.\n\n"
        f"  Department:   {row['department']} ({row['cost_center']})\n"
        f"  Type:         {row['request_type']}\n"
        f"  Account:      {row['account']}\n"
        f"  Amount:       {_money(row['amount'])}\n"
        f"  Reason:       {row['reason']}\n\n"
        "Financial Planning will review it and let you know when it has been entered.\n"
        "Please reply to this email with the reference number if anything above is wrong.\n\n"
        "Thank you,\nFinancial Planning"
    )
    return subject, body


def needs_info(row, what_is_missing: str) -> tuple[str, str]:
    subject = f"[{row['request_code']}] More information needed - {row['department']}"
    body = (
        f"Hi {row['submitted_by']},\n\n"
        f"Before we can process request {row['request_code']} ({_money(row['amount'])}, {row['account']}), "
        f"we need the following:\n\n  {what_is_missing}\n\n"
        "Please reply with the details and keep the reference number in the subject line.\n\n"
        "Thank you,\nFinancial Planning"
    )
    return subject, body


def please_verify(row) -> tuple[str, str]:
    subject = f"[{row['request_code']}] Entered in the budget - please verify"
    body = (
        f"Hi {row['submitted_by']},\n\n"
        f"Your request {row['request_code']} has been entered in the budget:\n\n"
        f"  {row['account']}: {_money(row['amount'])} ({row['request_type']})\n\n"
        "Please check your department's budget report and reply 'Confirmed' if it shows what you expected, "
        "or tell us what looks different.\n\n"
        "Thank you,\nFinancial Planning"
    )
    return subject, body


def reminder(manager: str, department: str, open_rows: list, today: date | None = None) -> tuple[str, str]:
    today = today or date.today()
    lines = []
    for r in open_rows:
        age = (today - date.fromisoformat(r["submitted_on"])).days
        lines.append(f"  {r['request_code']}  {r['status']:<26} {_money(r['amount']):>12}  ({age} days open)")
    subject = f"Budget requests still open - {department}"
    body = (
        f"Hi {manager},\n\n"
        f"These budget requests for {department} are still open:\n\n" + "\n".join(lines) +
        "\n\nItems waiting on 'Needs Info' or your confirmation need a reply from your team.\n\n"
        "Thank you,\nFinancial Planning"
    )
    return subject, body
