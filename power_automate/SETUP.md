# Running the tracker on Microsoft 365 (no code)

The Python app is the demo. In a finance team that already lives in Microsoft 365, the same
workflow can run on tools the team has: Microsoft Forms, an Excel table on SharePoint,
Power Automate and Outlook. This page shows how to set it up with the workbook in
`excel/Budget_Request_Tracker.xlsx`.

## What you need

- A SharePoint site (or a Teams channel's Files tab) for the workbook
- A shared mailbox for budget requests, for example `budget-requests@yourorg`
- Power Automate (included with most Microsoft 365 business plans)
- Microsoft Forms (optional, but it gives cleaner input than free-text email)

## 1. Put the workbook on SharePoint

1. Upload `Budget_Request_Tracker.xlsx` to the site's document library.
2. Delete the sample rows from the `RequestLog` table, keeping the header row. The
   `Department Status` sheet will show every department as Not Started.
3. Replace the `Departments` table with your real departments, cost centers and managers.

## 2. Build the intake form

Create a Microsoft Form called "Budget Change Request" with these questions:

| Question | Type | Notes |
|---|---|---|
| Department | Choice | Same names as the `Departments` table |
| Request type | Choice | Same list as `Lists!B2:B9` |
| GL account | Text | Restrict to numbers |
| Amount | Number | Negative for a reduction |
| Reason / justification | Long text | Required |
| Supporting file | File upload | Optional: quotes, staffing plans |

Share the form link in the budget kickoff email so every request starts in the same place.

## 3. Flow A: log the request and send a receipt

Trigger: **When a new response is submitted** (Microsoft Forms)

1. **Get response details**.
2. **Get a row** from the `Departments` table where Department equals the form's department,
   to look up the cost center and manager.
3. **Compose** the request ID. One simple pattern is
   `concat('BR-FY27-', formatNumber(add(length(body('List_rows_present_in_a_table')?['value']), 1), '0000'))`
   after a **List rows present in a table** step on `RequestLog`.
4. **Add a row into a table** (`RequestLog`): fill the columns from the form, set Status to
   `Submitted` and Submitted On to `utcNow()`.
5. **Send an email (V2)** from the shared mailbox to the submitter, with the request ID in the
   subject: `[BR-FY27-0042] Budget request received - Cardiology Clinic`. Use the receipt text in
   `tracker/notifications.py` as the template.

If requests also arrive as plain emails, add a second trigger, **When a new email arrives in a
shared mailbox (V2)**, and send the body through the AI step below before step 4.

## 4. Flow B: ask the department to verify

Trigger: **When a row is modified** in `RequestLog`. With Excel, use a scheduled flow that
runs every 30 minutes and lists rows where Status is `Entered in Budget System` and a helper
column `Verify Sent` is blank.

1. **Send an email (V2)** to Submitted Email: "Your request BR-FY27-0042 has been entered in the
   budget. Please check your department report and reply 'Confirmed'."
2. **Update a row**: set `Verify Sent` to today so the email only goes once.

## 5. Flow C: weekly reminders

Trigger: **Recurrence**, Monday at 8:00 AM.

1. **List rows present in a table** on `RequestLog` with a filter for open statuses.
2. **Filter array** to rows where `Days Open` is greater than 5.
3. **Apply to each** department in the filtered list: send the manager one email listing their open
   items and what each is waiting on (see `notifications.reminder`).
4. Send the Financial Planning manager a summary copy.

## 6. Optional AI step: read free-text emails

For requests that come in as ordinary emails, add an AI step between the trigger and
**Add a row**:

- **AI Builder** (Extract information from text, or a custom prompt), or an **HTTP** action to
  Azure OpenAI.
- Prompt it to return JSON with department, cost center, request type, account, amount and
  reason, and to return `null` for anything the email does not state.
- Send the extracted draft to an analyst with **Start and wait for an approval**. Only add the
  row after the analyst approves or corrects it.

This mirrors the app's rule: the AI drafts, and a person signs off before anything is logged.

## 7. Status view

The `Department Status` sheet updates by formula and needs no flow. For a shareable view, connect
Power BI to the workbook and build a page with:

- a card for "x of y departments complete"
- a table of departments by overall status and oldest open item
- a bar chart of requests by stage
- the net budget change by department
