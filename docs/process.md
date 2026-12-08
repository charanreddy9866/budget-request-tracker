# Request workflow

```mermaid
flowchart LR
    A[Department manager<br/>submits request] --> B[Logged with ID<br/>receipt sent]
    B --> C{Finance review}
    C -->|missing details| D[Needs Info<br/>email to manager]
    D -->|manager replies| B
    C -->|not needed| R[Rejected]
    C -->|sign-off| E[Approved<br/>approver + date recorded]
    E --> F[Entered in budget system<br/>'please verify' email]
    F -->|manager checks report| G[Confirmed by Department]
    F -->|numbers look wrong| D
```

## Rules the tracker enforces

| Rule | Why |
|---|---|
| Every request gets a reference number and a receipt | The manager knows it arrived and can quote the ID |
| A request can't be entered before it is approved | Sign-off happens before the budget changes |
| Approval records the approver's name and date | There's an audit trail of who signed off |
| Sending a request back requires saying what is missing | The manager knows exactly what to send |
| Closed requests (Confirmed, Rejected) can't be reopened | Submit a new request instead, so history stays clean |
| A department is Complete only when every request is confirmed or rejected | "Done" means the department agreed the numbers are right |
| AI-extracted requests need an analyst's name before they are logged | The model drafts and a person decides |

## Department status

| Status | Meaning |
|---|---|
| Not Started | No requests from this department yet |
| Waiting on Department | Something needs their reply: missing information, or confirming an entered change |
| In Progress | Finance has open items to review or enter |
| Complete | Every request is confirmed or rejected |
