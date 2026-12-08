"""Build the Excel version of the tracker: a request log plus a live department status sheet.

This is the no-code option: put the workbook on SharePoint, point a Microsoft Form or
Power Automate flow at the "Request Log" table, and the status sheet updates by formula.

Usage:  python scripts/build_excel_tracker.py [output.xlsx]
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tracker import Tracker, models as m, sample_data  # noqa: E402

HEAD = PatternFill("solid", fgColor="1F3A5F")
WHITE = Font(color="FFFFFF", bold=True)
MONEY = '$#,##0;[Red]-$#,##0'


def style_header(ws, row: int, ncols: int) -> None:
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill, cell.font = HEAD, WHITE
        cell.alignment = Alignment(wrap_text=True, vertical="center")


def build(out: Path, today: date | None = None) -> Path:
    today = today or date.today()
    t = Tracker(":memory:")
    sample_data.load(t, today=today)
    wb = Workbook()

    # ---- How to use
    ws = wb.active
    ws.title = "How to use"
    lines = [
        ("Budget Change Request Tracker", True),
        ("Prototype with made-up sample data.", False),
        ("", False),
        ("1. Every request comes in through one intake point (Microsoft Form or shared budget mailbox).", False),
        ("2. Each request becomes one row in 'Request Log' with a reference number.", False),
        ("3. Finance moves the Status column: Submitted > Approved > Entered in Budget System > Confirmed by Department.", False),
        ("   Use 'Needs Info' to send a request back, and 'Rejected' to close it without a change.", False),
        ("4. Fill 'Approved By' when signing off. Rows turn red when open more than 5 days.", False),
        ("5. 'Department Status' shows who is done, who is waiting and the net dollar change - all by formula.", False),
        ("6. Power Automate sends the receipt, the 'please verify' email and reminders (see power_automate/SETUP.md).", False),
    ]
    for i, (txt, bold) in enumerate(lines, 1):
        ws.cell(row=i, column=1, value=txt).font = Font(bold=bold, size=14 if bold else 11)
    ws.column_dimensions["A"].width = 110

    # ---- Lists (dropdown sources)
    wl = wb.create_sheet("Lists")
    wl["A1"], wl["B1"] = "Status", "Request Type"
    for i, s in enumerate(m.STATUSES, 2):
        wl.cell(row=i, column=1, value=s)
    for i, s in enumerate(m.REQUEST_TYPES, 2):
        wl.cell(row=i, column=2, value=s)
    style_header(wl, 1, 2)
    wl.column_dimensions["A"].width = 28
    wl.column_dimensions["B"].width = 36

    # ---- Departments
    wd = wb.create_sheet("Departments")
    dheaders = ["Department", "Cost Center", "Manager", "Manager Email"]
    wd.append(dheaders)
    for d in t.departments():
        wd.append([d["name"], d["cost_center"], d["manager"], d["manager_email"]])
    style_header(wd, 1, 4)
    for col, w in zip("ABCD", (26, 12, 18, 30)):
        wd.column_dimensions[col].width = w
    nd = len(t.departments())
    wd.add_table(Table(displayName="Departments", ref=f"A1:D{nd + 1}",
                       tableStyleInfo=TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)))

    # ---- Request Log
    wr = wb.create_sheet("Request Log")
    headers = ["Request ID", "Submitted On", "Department", "Cost Center", "Request Type", "GL Account",
               "Amount", "Reason", "Submitted By", "Submitted Email", "Status", "Assigned Analyst",
               "Approved By", "Approved On", "Entered On", "Confirmed On", "Days Open", "Notes"]
    wr.append(headers)
    rows = t.requests()
    for i, r in enumerate(rows, 2):
        wr.append([r["request_code"], date.fromisoformat(r["submitted_on"]), r["department"], r["cost_center"],
                   r["request_type"], r["account"], r["amount"], r["reason"], r["submitted_by"],
                   r["submitted_email"], r["status"], r["assigned_analyst"], r["approved_by"],
                   date.fromisoformat(r["approved_on"]) if r["approved_on"] else None,
                   date.fromisoformat(r["entered_on"]) if r["entered_on"] else None,
                   date.fromisoformat(r["confirmed_on"]) if r["confirmed_on"] else None,
                   None, r["notes"]])
        # Days open: counts to today while open, stops at the confirmation date once closed.
        wr.cell(row=i, column=17, value=(
            f'=IF(OR(K{i}="{m.CONFIRMED}",K{i}="{m.REJECTED}"),'
            f'IF(P{i}="","",P{i}-B{i}),TODAY()-B{i})'))
    last = len(rows) + 1
    style_header(wr, 1, len(headers))
    widths = [14, 12, 24, 11, 30, 11, 12, 46, 16, 28, 24, 15, 16, 12, 12, 12, 10, 30]
    for i, w in enumerate(widths, 1):
        wr.column_dimensions[get_column_letter(i)].width = w
    for row in wr.iter_rows(min_row=2, max_row=last):
        row[1].number_format = row[13].number_format = row[14].number_format = row[15].number_format = "yyyy-mm-dd"
        row[6].number_format = MONEY
        row[16].number_format = "0"
    wr.add_table(Table(displayName="RequestLog", ref=f"A1:{get_column_letter(len(headers))}{last}",
                       tableStyleInfo=TableStyleInfo(name="TableStyleLight9", showRowStripes=True)))
    wr.freeze_panes = "B2"

    dv_status = DataValidation(type="list", formula1=f"=Lists!$A$2:$A${len(m.STATUSES) + 1}", allow_blank=False)
    dv_type = DataValidation(type="list", formula1=f"=Lists!$B$2:$B${len(m.REQUEST_TYPES) + 1}", allow_blank=False)
    dv_dept = DataValidation(type="list", formula1=f"=Departments!$A$2:$A${nd + 1}", allow_blank=False)
    for dv, col in ((dv_status, "K"), (dv_type, "E"), (dv_dept, "C")):
        wr.add_data_validation(dv)
        dv.add(f"{col}2:{col}1000")

    red = PatternFill("solid", fgColor="F8D7DA")
    amber = PatternFill("solid", fgColor="FFF3CD")
    green = PatternFill("solid", fgColor="D4EDDA")
    open_list = ",".join(f'$K2="{s}"' for s in m.OPEN_STATUSES)
    wr.conditional_formatting.add(f"A2:R{last}", FormulaRule(formula=[f"AND(OR({open_list}),$Q2>5)"], fill=red))
    wr.conditional_formatting.add(f"K2:K{last}", CellIsRule(operator="equal", formula=[f'"{m.NEEDS_INFO}"'], fill=amber))
    wr.conditional_formatting.add(f"K2:K{last}", CellIsRule(operator="equal", formula=[f'"{m.CONFIRMED}"'], fill=green))

    # ---- Department Status (all formulas)
    wsx = wb.create_sheet("Department Status", 1)
    sheaders = ["Department", "Manager", "Total", "Submitted", "Needs Info", "Approved",
                "Entered (awaiting confirmation)", "Confirmed", "Rejected", "Open", "Net Change ($)",
                "Oldest Open (days)", "Overall Status"]
    wsx.append(sheaders)
    for i in range(2, nd + 2):
        d = f"Departments!A{i}"
        wsx.cell(row=i, column=1, value=f"={d}")
        wsx.cell(row=i, column=2, value=f"=Departments!C{i}")
        wsx.cell(row=i, column=3, value=f"=COUNTIFS(RequestLog[Department],A{i})")
        for col, status in zip("DEFGHI", [m.SUBMITTED, m.NEEDS_INFO, m.APPROVED, m.ENTERED, m.CONFIRMED, m.REJECTED]):
            wsx[f"{col}{i}"] = f'=COUNTIFS(RequestLog[Department],A{i},RequestLog[Status],"{status}")'
        wsx[f"J{i}"] = f"=D{i}+E{i}+F{i}+G{i}"
        wsx[f"K{i}"] = (f'=SUMIFS(RequestLog[Amount],RequestLog[Department],A{i})'
                        f'-SUMIFS(RequestLog[Amount],RequestLog[Department],A{i},RequestLog[Status],"{m.REJECTED}")')
        wsx[f"L{i}"] = (f'=IF(J{i}=0,0,TODAY()-_xlfn.MINIFS(RequestLog[Submitted On],RequestLog[Department],A{i},'
                        f'RequestLog[Status],"<>{m.CONFIRMED}",RequestLog[Status],"<>{m.REJECTED}"))')
        wsx[f"M{i}"] = (f'=IF(C{i}=0,"Not Started",IF(E{i}+G{i}>0,"Waiting on Department",'
                        f'IF(J{i}>0,"In Progress","Complete")))')
        wsx[f"K{i}"].number_format = MONEY
        wsx[f"L{i}"].number_format = "0"
    tot = nd + 2
    wsx.cell(row=tot, column=1, value="Total").font = Font(bold=True)
    for col in "CDEFGHIJK":
        wsx[f"{col}{tot}"] = f"=SUM({col}2:{col}{tot - 1})"
        wsx[f"{col}{tot}"].font = Font(bold=True)
    wsx[f"K{tot}"].number_format = MONEY
    wsx[f"M{tot}"] = f'=COUNTIF(M2:M{tot - 1},"Complete")&" of "&COUNTA(A2:A{tot - 1})&" complete"'
    wsx[f"M{tot}"].font = Font(bold=True)
    style_header(wsx, 1, len(sheaders))
    for i, w in enumerate([26, 16, 8, 11, 11, 10, 16, 11, 10, 8, 15, 12, 22], 1):
        wsx.column_dimensions[get_column_letter(i)].width = w
    wsx.row_dimensions[1].height = 32
    wsx.freeze_panes = "B2"
    for txt, fill in (("Complete", green), ("Waiting on Department", amber), ("Not Started", red)):
        wsx.conditional_formatting.add(f"M2:M{tot - 1}", CellIsRule(operator="equal", formula=[f'"{txt}"'], fill=fill))

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "excel" / "Budget_Request_Tracker.xlsx"
    print(f"Wrote {build(target)}")
