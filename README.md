# Budget Request Tracker

**Live demo:** https://budget-request-tracker.streamlit.app/ (sample data; the free host sleeps when idle, so the first load can take about 30 seconds)

A prototype for running budget season from one place: every budget change request comes in
through a single intake point, gets a reference number, moves through sign-off, and goes back to
the department for confirmation. Finance can see at any moment which departments are done,
which are waiting, and what the net dollar change is.

It's built for a common problem in healthcare and multi-department finance teams. During budget
season, changes arrive by email from dozens of departments, it's hard to tell which ones have been
entered, and nobody is sure which departments are finished.

> All data in this repository is made up. Department names, people and amounts are samples.

![Status dashboard](docs/screenshots/01_status_dashboard.png)

## Screenshots

| Excel: department status by formula | Email to draft, with analyst review |
|---|---|
| ![Excel department status](docs/screenshots/05_excel_department_status.png) | ![Email to draft](docs/screenshots/02_email_to_draft.png) |
| **Work the queue: approve, send back, enter, confirm** | **Outbox: receipts, verify requests and reminders** |
| ![Work the queue](docs/screenshots/03_work_the_queue.png) | ![Outbox](docs/screenshots/04_outbox.png) |

## What it does

| Need | How the tracker handles it |
|---|---|
| One place for all requests | A single intake form (or shared mailbox). Each request gets an ID like `BR-FY27-0042` and an automatic receipt. |
| Know the status of everything | Each request moves through `Submitted > Approved > Entered in Budget System > Confirmed by Department`, with `Needs Info` and `Rejected` for exceptions. |
| Sign-off and an audit trail | Approval records who signed off and when. Every status change is logged with the person and a comment. |
| Confirm with the department | When a change is entered, the manager gets a "please verify" email. The request closes only when they confirm it. |
| See which departments are done | A status view per department: Not Started, In Progress, Waiting on Department, or Complete, with the oldest open item and net change. |
| Chase late items | Requests open more than 5 days are flagged, and one reminder email per manager lists everything they owe. |
| Requests sent as plain emails | An extractor turns the email into a draft request. An analyst checks the flagged fields and must enter their name before it's logged. |

## Three ways to use it

1. **Excel workbook** - `excel/Budget_Request_Tracker.xlsx`. A request log with dropdowns and
   overdue highlighting, plus a `Department Status` sheet that updates by formula. Works on its own
   or on SharePoint.
2. **Microsoft 365 automation** - [`power_automate/SETUP.md`](power_automate/SETUP.md) walks
   through Microsoft Forms intake, the Power Automate flows for receipts, verification and
   reminders, and an optional AI step with an approval before logging.
3. **Python demo app** - a Streamlit app with the full workflow, used to try the process end to end.

## Run the demo app

```bash
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

The first run creates `data/tracker.db` with 15 sample departments and 70 sample requests.
Use "Reset demo data" in the sidebar to start over.

Pages:
- **Status dashboard** - departments complete, open requests, net change, requests by stage,
  overdue items and a button that queues reminder emails
- **Submit a request** - the single intake form
- **Read a request email** - paste an email, get a draft, review the flagged fields, log it
- **Work the queue** - filter, open a request, approve, send back, enter or confirm, and see its history
- **Outbox** - every email the tracker would send

### Email extraction

By default, the extractor uses rules (regular expressions and keywords) and needs no network.
If `OPENAI_API_KEY` is set, it asks an OpenAI model for structured JSON instead, and then checks
the answer in code:

- the department must be on the department list
- the cost center must match that department
- the amount must agree with the amount found in the text
- any missing field goes on the review list

The request type is always flagged for a person to confirm. If the API call fails, it falls back
to the rules. In every case nothing is saved until an analyst reviews it.

## Rebuild the Excel workbook

```bash
python scripts/build_excel_tracker.py
```

## Tests

```bash
pytest -q
```

The tests cover the workflow rules (no entering before approval, no reopening closed requests,
sending back requires a reason), the department roll-up, overdue logic, amount parsing,
extraction flags and the sample data.

## Project layout

```
tracker/
  models.py         request fields, statuses and allowed transitions
  db.py             SQLite storage; every status change goes through Tracker.move()
  reporting.py      department status, summary numbers, overdue list
  notifications.py  receipt, needs-info, please-verify and reminder emails
  extract.py        email to draft request (rules, or an LLM checked by code)
  sample_data.py    made-up departments and requests
app/streamlit_app.py
scripts/build_excel_tracker.py
excel/Budget_Request_Tracker.xlsx
power_automate/SETUP.md
docs/process.md     workflow diagram and rules
tests/
```

## Workflow

See [`docs/process.md`](docs/process.md) for the diagram and the rules the tracker enforces.

## Scope

This is a prototype of the intake and tracking process. It doesn't connect to any budgeting or
accounting system; the "Entered in Budget System" step is marked by the analyst after they make the
change in the budgeting tool.

## License

MIT
