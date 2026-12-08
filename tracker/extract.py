"""Turn a free-text request email into a draft request.

Two extractors share one output shape:
  * rule_based_extract - regex and keyword matching, no network, always available
  * llm_extract        - OpenAI structured output, used only if OPENAI_API_KEY is set

Neither one saves anything. Both return a draft plus a list of fields a person
must check, and the app only logs the request after an analyst reviews it.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from . import models as m

FIELDS = ["department", "cost_center", "request_type", "account", "amount", "reason"]

_TYPE_KEYWORDS = [
    ("Capital - IT", ["laptop", "server", "software license", "it equipment", "network"]),
    ("Capital - Renovation / Facilities", ["renovation", "construction", "facility", "remodel", "build-out"]),
    ("Capital - Equipment", ["equipment", "ultrasound", "scanner", "monitor", "machine", "capital"]),
    ("Operating - Salaries & Wages", ["fte", "salary", "salaries", "overtime", "position", "staffing", "wages", "hire"]),
    ("Operating - Supplies", ["supplies", "supply", "medical supplies", "office supplies"]),
    ("Operating - Purchased Services", ["contract", "consultant", "service agreement", "purchased service", "vendor"]),
    ("Operating - Revenue / Volume", ["volume", "visits", "revenue", "patient days", "encounters"]),
]


@dataclass
class Draft:
    values: dict
    needs_review: list[str] = field(default_factory=list)
    source: str = "rules"

    def to_request(self, submitted_by: str, submitted_email: str, fiscal_year: int) -> m.BudgetRequest:
        v = self.values
        return m.BudgetRequest(
            department=v.get("department") or "", cost_center=v.get("cost_center") or "",
            request_type=v.get("request_type") or "", account=v.get("account") or "",
            amount=float(v.get("amount") or 0), reason=v.get("reason") or "",
            submitted_by=submitted_by, submitted_email=submitted_email, fiscal_year=fiscal_year,
        )


def _parse_amount(text: str) -> float | None:
    match = re.search(r"(-|\(|reduce\w*\s+(?:by\s+)?|cut\s+(?:by\s+)?|decrease\w*\s+(?:by\s+)?)?\$\s?([\d,]+(?:\.\d+)?)\s*([kKmM])?\)?",
                      text)
    if not match:
        return None
    value = float(match.group(2).replace(",", ""))
    if match.group(3):
        value *= 1_000 if match.group(3).lower() == "k" else 1_000_000
    if match.group(1):
        value = -value
    return value


def rule_based_extract(text: str, departments: list[dict]) -> Draft:
    lower = text.lower()
    values: dict = {k: None for k in FIELDS}
    review: list[str] = []

    # Department: exact name match first, then cost center number.
    for d in departments:
        if d["name"].lower() in lower:
            values["department"], values["cost_center"] = d["name"], d["cost_center"]
            break
    if not values["department"]:
        for d in departments:
            if d["cost_center"] in text:
                values["department"], values["cost_center"] = d["name"], d["cost_center"]
                break

    acct = re.search(r"\b(?:account|acct|gl)\s*#?:?\s*(\d{4,6}(?:-\d+)?)", text, re.I)
    if acct:
        values["account"] = acct.group(1)

    values["amount"] = _parse_amount(text)

    for rtype, words in _TYPE_KEYWORDS:
        if any(w in lower for w in words):
            values["request_type"] = rtype
            break

    reason = re.search(r"(?:reason|because|due to|justification)[:\s]+(.+?)(?:\n\n|$)", text, re.I | re.S)
    if reason:
        values["reason"] = " ".join(reason.group(1).split())[:400]

    for k in FIELDS:
        if values[k] in (None, ""):
            review.append(k)
    # Type and reason are guesses even when found, so always ask a person to confirm them.
    for k in ("request_type",):
        if k not in review:
            review.append(k)
    return Draft(values=values, needs_review=review, source="rules")


_LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "department": {"type": ["string", "null"]},
        "cost_center": {"type": ["string", "null"]},
        "request_type": {"type": ["string", "null"], "enum": m.REQUEST_TYPES + [None]},
        "account": {"type": ["string", "null"]},
        "amount": {"type": ["number", "null"]},
        "reason": {"type": ["string", "null"]},
        "uncertain_fields": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["department", "cost_center", "request_type", "account", "amount", "reason", "uncertain_fields"],
    "additionalProperties": False,
}


def llm_extract(text: str, departments: list[dict], model: str = "gpt-4o-mini") -> Draft:
    """Ask an LLM to fill the fields, then check its answer in code before showing it."""
    from openai import OpenAI  # optional dependency

    client = OpenAI()
    dept_list = "\n".join(f"- {d['name']} (cost center {d['cost_center']})" for d in departments)
    prompt = (
        "Extract a budget change request from the email below. Use only facts stated in the email. "
        "If a field is not stated, return null and list it in uncertain_fields. "
        "Amounts that reduce the budget are negative.\n\n"
        f"Known departments:\n{dept_list}\n\nEmail:\n{text}"
    )
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_schema",
                         "json_schema": {"name": "budget_request", "schema": _LLM_SCHEMA, "strict": True}},
        temperature=0,
    )
    data = json.loads(resp.choices[0].message.content)
    review = set(data.pop("uncertain_fields", []))

    # Code checks the model's output: unknown departments, mismatched cost centers and
    # missing values all go to the review list instead of being trusted.
    names = {d["name"]: d["cost_center"] for d in departments}
    if data.get("department") not in names:
        review.add("department")
    elif data.get("cost_center") != names[data["department"]]:
        data["cost_center"] = names[data["department"]]
        review.add("cost_center")
    for k in FIELDS:
        if data.get(k) in (None, ""):
            review.add(k)
    rule_amount = _parse_amount(text)
    if rule_amount is not None and data.get("amount") is not None and abs(rule_amount) != abs(data["amount"]):
        review.add("amount")
    review.add("request_type")
    return Draft(values={k: data.get(k) for k in FIELDS}, needs_review=sorted(review), source=f"llm:{model}")


def extract(text: str, departments: list[dict]) -> Draft:
    """Use the LLM when a key is configured; fall back to rules on any error."""
    if os.getenv("OPENAI_API_KEY"):
        try:
            return llm_extract(text, departments)
        except Exception as exc:  # network, quota, parsing - never block intake
            draft = rule_based_extract(text, departments)
            draft.source = f"rules (LLM unavailable: {type(exc).__name__})"
            return draft
    return rule_based_extract(text, departments)
