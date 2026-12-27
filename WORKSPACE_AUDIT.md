# MerchPilot workspace audit

Scope covers the eight Workspace pages and the services that write their records. It includes selected handoffs to quality control, dispatch and reporting. It is a workflow review, not a compliance or load certification.

| Page | Observed gap | Change and check |
| --- | --- | --- |
| Overview | Other sessions could leave old totals visible. | Compare the signed-in user's visible record revisions on focus and every 30 seconds while visible. The action list opens the corresponding filtered queue. With order filters active, hide workspace-wide shortcuts that cannot honor those filters. |
| Inquiries | Pre-order work was absent from Follow-ups. | Assign one entry per active inquiry. Close or convert removes it. A converted PO links back to the inquiry and its history. |
| Orders | The earliest date could hide matches on other lines. | Match the line's effective target and its owners. Display requested, approved, packed and shipped figures separately. Open the selected line's plan, QC or shipments. |
| Document inbox | Finding unapplied or unarchived sources required opening individual orders. | Search source text and references. Filter archive, rejection and approval use independently. Open the exact evidence before archiving it. |
| Review queue | New notes could move old issue deadlines. | Preserve opening dates for continuing issues. Explicit assignments set their own due dates. Search by responsible person or issue and open the relevant action. |
| Production | A revised quantity could leave the old approval usable. | Block new output against unresolved production changes. Check delivery and QC at dispatch through both count updates and consignment dispatch. Earlier production stays recorded. |
| T&A calendar | Inspection progress and manual plans could contradict QC. | A failed inspection takes precedence over the checkbox. A final pass by a reviewer completes inspection. Flag unfinished milestones due today, overdue or planned after delivery. |
| Follow-ups | Drafts could be queued after a PO changed. | Verify the source version at queue time and again at approval or dispatch. Show inquiry, issue, task and milestone work in one list. Include inquiry workload in new daily and weekly summaries. |

## Operating rules

- The approved delivery date drives the plan. Until approval, a buyer request for delivery before a date targets the previous calendar day. Buyer revisions stay visible for review. A pending delivery change blocks dispatch.
- A QC failure blocks shipment. Its corrective action carries the assigned owner and deadline. Recording production and shipping remain distinct operations.
- Order and inquiry edits use optimistic versions. If a form is already open, close it to refresh and review intervening changes before retrying. Cross-tab notifications carry no customer data.
- Order totals are whole-PO totals. Production rows represent individual lines. One line may have several independent issues and milestones. Do not sum the shortcut counts.
- Inquiry actions open the inquiry directly. Email drafts remain tied to order actions and require existing approval and mail configuration.

## Verification and remaining risks

Run the Python test suite, build the frontend and run Playwright using the isolated test database. The regression checks are in test_erp.py, test_work.py, test_merch.py, e2e/flow.spec.ts and e2e/work.spec.ts.

For older records without a stored issue opening date, the system falls back to the relevant source timestamp. This cannot reconstruct every historical transition. Revisions cover orders, inquiries and visible outbox status. Live refresh requires a working connection. The server still reads full visible order aggregates for these checks. Benchmark with representative order volumes and simultaneous users before a large rollout. Formal security testing, disaster recovery drills and live delivery of email to external recipients are outside this check.
