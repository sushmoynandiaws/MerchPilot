# MerchPilot

*Your AI-Powered Merchandising Partner.*

See [Operations](OPERATIONS.md) for the eight added merchandising workflows, access boundaries and a tested demo. [Automation](AUTOMATION.md) covers the AI gateway and mailbox. This planning document records the original project scope.

**ERP reporting and data verification for a garments buying house**

Build an interview prototype that helps a reporting assistant answer three questions. What did the buyer order? What has the supplier confirmed? What needs attention today?

The prototype uses fictional orders based on the Green Channels Ltd. internship description and screening questions. It runs independently of any company ERP. The schedule, permissions and approval rules below are proposed demo choices.

## 1. First release

An assistant can enter a purchase order (PO), compare it with buyer and supplier updates, flag mistakes, track samples and production, and export a daily or weekly report. A merchandiser reviews proposed changes before they affect confirmed records.

**Main demo.** A buyer increases an order from 1,000 to 1,200 pieces. The supplier confirms only 1,000. The system preserves the original PO, highlights the 200-piece gap and assigns a follow-up. A corrected supplier confirmation and a reviewer decision resolve the issue. The report shows who approved the change and when.

| Priority | Deliverable |
|---|---|
| Essential | Manual PO entry, source history, field comparison, issue resolution, approval, sample status, production progress, dashboard and Excel export |
| Demo enhancements | AI suggestions from pasted emails, text-based PDF import and printable PDF reports |
| Later | Scanned-document OCR, mailbox sync, scheduled reminders, live ERP integration and multi-factory split orders |

If time runs short, keep manual entry, approval and reporting fully functional. Deliver AI and PDF features in the next iteration.

## 2. People and screens

| User | Responsibilities |
|---|---|
| Reporting assistant | Enter drafts, attach evidence, log production, investigate mismatches and request review |
| Merchandiser | Review evidence, approve or reject changes, assign follow-ups and verify resolutions |
| Manager | View confirmed data, pending requests, overdue work and exported reports |

| Screen | Main actions |
|---|---|
| Dashboard | Filter by buyer, factory, owner and date. Open the orders behind each count. |
| Orders | Search by PO or style, create an order, select a buyer and factory, and enter colour and size quantities. |
| Order details | Compare original PO, latest buyer request, supplier confirmation and approved record side by side. View a dated history. |
| Document inbox | Paste an email or upload a text PDF, check extracted fields against the source and correct them before review. |
| Issue and approval queue | Filter missing, conflicting or overdue items. Open evidence, set an owner and due date, then approve, reject or request clarification. |
| Reports | Preview a daily or weekly report and download the filtered results. |

Show status text and icons as well as colour. For example, display **Quantity mismatch · 200 pcs** with a link to both source records.

## 3. Order workflow

1. **Register the PO.** Capture the buyer, PO number, style, factory, colour, size breakdown, quantity, currency, unit price and requested delivery date. Save the original document as a distinct version.
2. **Record updates.** Keep buyer requests, supplier replies and internal notes separate. Store the date of the message and the time it was entered. A late upload of an older message must not overwrite a newer request.
3. **Compare fields.** Show the proposed change, current value, evidence and reason for each alert. Missing information stays unknown. A conditional promise stays conditional.
4. **Review changes.** An assistant can save a draft with issues. A reviewer can record a buyer revision while supplier confirmation is pending. Block confirmation of disputed fields until the evidence agrees. Preserve unaffected fields.
5. **Track production.** Use the sequence below for each style and colour. A reviewer must approve the sample before bulk production can begin.
6. **Report and follow up.** Keep unresolved items visible with an owner, next action and due date. Log the reviewer, timestamp and reason for every decision.

```text
Fabric approved -> Sample made -> Sent -> Received -> Approved
                                             |
                                       Changes needed
                                             |
                                     Revised sample -> Sent again

Approved sample -> Cutting -> Sewing -> Finishing -> Packing -> Shipped
```

**Counting rule.** Store cumulative quantities per stage and order line. Stages can overlap. If 2,000 pieces are cut and 800 are sewn, sewing is 40% complete. Never add those two counts as total output. Use packed quantity for overall ready-to-ship progress and show shipped quantity separately.

## 4. Rules and acceptance tests

Turn the 18 business scenarios from the screening exercise into repeatable tests. Questions 10 and 20 test pattern recognition and following instructions, so they need no ERP module.

| Question | Test case | Expected behaviour |
|---|---|---|
| 01 | Supplier targets 15 January subject to yarn availability | Record a conditional target and retain the condition. Leave confirmation pending. |
| 02 | Navy approved, black needs changes | Allow only the navy line to proceed. |
| 03 | USD 5.20 excludes packaging, packaging cost unknown | Show the base price and flag the missing cost. Leave the total unknown. |
| 04 | Buyer requests delivery before 20 March | Preserve the strict deadline and leave the supplier date blank. |
| 05 | Buyer revises 1,000 to 1,200, supplier confirms 1,000 | Flag a 200-piece shortfall. Preserve all three messages. |
| 06 | 800 of 2,000 pieces produced | Show 40% complete and 1,200 remaining for that stage. |
| 07 | Sample sent 10 February, received 14 February | Show received, awaiting approval. |
| 08 | Colour and quantity known, sizes missing | Save known fields and request the size breakdown. Never invent a split. |
| 09 | Fabric approved, sample not made | Show sample production as the next task. Lock bulk production. |
| 11 | Document missing from archive | Flag it for verification. Do not infer approval or rejection. |
| 12 | Task A incomplete, B depends on A, C depends on B | Block B and C on the server and in the interface. |
| 13 | Original reference DE 2387-AF-026 | Reject transposed digits or letters such as DE 2387-FA-026. |
| 14 | PO says 210 GSM, entry says 201 GSM | Flag fabric weight and display both values. |
| 15 | PO specifies 1,850 pieces, USD 4.65, 25 March | Check all three fields independently. Highlight any changed field. |
| 16 | Sizes total 150 + 250 + 300 + 200, reported total 950 | Show 900 calculated, 950 reported and 50 excess reported. |
| 17 | Updates dated 12, 5, 18 and 9 January | Sort by source date to show 5, 9, 12 and 18 January. |
| 18 | User asks for original quantity after a revision | Retrieve the original customer PO and link to it. |
| 19 | Two sources disagree on delivery | Open a conflict, retain the last confirmed date and ask for clarification. |

Also test duplicate PO imports, zero quantities, negative prices, output above the approved quantity, missing currency, repeated approval clicks and two people editing the same version.

## 5. Technical design

| Layer | Suggested tools | Purpose |
|---|---|---|
| Web app | React, TypeScript, Tailwind CSS, Recharts | Forms, comparison tables, progress charts and review screens |
| API | Python, FastAPI, Pydantic | Input validation, permissions, workflow and reporting |
| Database | PostgreSQL, SQLAlchemy, Alembic | Versioned orders, review history and schema changes |
| Documents | pypdf, openpyxl, ReportLab | Read text PDFs and generate Excel and PDF reports |
| Optional AI | Ollama with a local model | Extract suggested values from sample emails and PO text |
| Development | Docker Compose, pytest, Playwright | Reproducible setup, rule tests and browser tests |

### Core data

- **Users, buyers and factories** hold roles and contact details. Use fictional data in every demo.
- **Orders and order lines** store the buyer's PO reference, style, factory, currency, colour and size quantities. Enforce one PO per buyer and reference, with revisions stored separately.
- **Documents and proposed changes** store source type, version, source date, file or text, field, old value, proposed value and supporting excerpt.
- **Samples and production updates** track each line's approval history, stage, cumulative quantity and reporting time.
- **Issues and tasks** store severity, responsible person, deadline, dependency, resolution and linked evidence.
- **Approval events** record the old and new values, reviewer, reason and timestamp. Apply a reviewed change and write its audit event in one database transaction.

Use decimal values for money and integers for piece counts. Store timestamps in UTC and display them in Asia/Dhaka. Keep date-only deadlines separate from timestamps.

### AI and data safeguards

1. Accept pasted emails and text-based PDFs. If a PDF has no readable text, flag it for manual entry.
2. Ask the local model for structured fields with a supporting quote and page number where available. Return null when evidence is missing.
3. Treat document text as untrusted input. The extraction model has no permissions to update the database, send email or approve orders.
4. Run deterministic checks in Python. Require human review even when every suggested field matches.
5. Enforce permissions on the API, reject stale edits, limit upload sizes and keep documents out of public folders and logs. Escape spreadsheet values that could execute as formulas.

## 6. Seven-day prototype schedule

| Day | Build | End-of-day check |
|---|---|---|
| 1 | Create the app, database, demo roles and seed data. Sketch the order comparison screen. | Start locally and open three fictional orders. |
| 2 | Build buyer, factory, PO, order line and source entry forms. | Enter an original PO and a revision without losing the original. |
| 3 | Implement field comparison, issue tracking, review decisions and audit history. | Reproduce the 200-piece gap and resolve it with evidence. |
| 4 | Add sample approvals, dependencies, production counts and overdue tasks. | Block black while navy proceeds. Show 800 / 2,000 as 40%. |
| 5 | Build dashboard filters, daily and weekly reports, and Excel export. | Match exported rows and totals to the filtered dashboard. |
| 6 | Add email extraction, text PDF import and printable reports if the core flow passes. | Review a suggested update. Repeat the workflow with AI disabled. |
| 7 | Run tests, fix defects, reset demo data and prepare the README and interview walkthrough. | Complete the demo from a clean setup without editing the database manually. |

## 7. Interview demo and release checklist

Prepare three independent demo orders so the figures stay consistent.

| Order | Scenario | What to show |
|---|---|---|
| GC-001 | 1,000 confirmed vs 1,200 requested | Source evidence, 200-piece alert, corrected confirmation and audit history |
| GC-002 | 2,000 ordered, 800 sewn | 40% sewing progress, stage counts and pending shipment |
| GC-003 | 950 reported, sizes total 900 | 50-piece discrepancy, owner, due date and open issue in the report |

**Three-minute walkthrough.** Start on the dashboard, open GC-001, compare the messages, resolve the mismatch as reviewer, show GC-002 progress and export a report that still flags GC-003.

- [ ] All 18 business scenarios pass automated tests.
- [ ] An assistant cannot approve a change through the API.
- [ ] The original PO remains accessible after approval.
- [ ] Repeated imports and approvals do not double-count quantities.
- [ ] Reports separate confirmed values from pending requests and include the reporting period, outstanding issues, owners and deadlines.
- [ ] The demo works with synthetic data and no external account or AI service.
- [ ] The README explains local setup, test commands, demo roles, data reset and known limitations.
