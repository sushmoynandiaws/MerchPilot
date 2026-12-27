# MerchPilot merchandising audit

| Module | Gap found | Implemented workflow |
| --- | --- | --- |
| Costing | An older calculation could still look current after its inputs changed. | Match costing to the current BOM revision and identify quotes requiring recalculation. |
| BOM | Procurement and costing had separate eligibility checks. | Share one validity check for quantity, currency, tech-pack revision and approval. Show stock available to reserve for full-workspace users. |
| Factory Sourcing | Selecting an old quote again could clear the agreed price. | Prevent duplicate selection and retain the selected quote reference and factory delivery target in the inquiry. |
| Quality Control | BI and portal could show an earlier final pass while a QC hold was active. | Show the active hold in both views. Keep corrective actions, reviewer release and shipment gates on the same order. |
| Shipment Management | Unused bookings could occupy quantity indefinitely. | Allow reviewer cancellation before dispatch. Keep the record, free its booked quantity and link carrier evidence by consignment. |
| Commercial & Finance | Changing the line currency could hide older balances and prevent settlement. | Settle against the source invoice currency. Display balances, aging and BI totals by currency. |
| Tech Pack | A new PO specification could leave an earlier PP release usable. | Require a release against the current approved revision. Open a linked PP action in Review and Follow-ups. |
| Sample Management | Approved PP samples and order release could get out of step after conversion or a new sample round. | Carry the specification into the converted PO, confirm the order factory before release and track the current round. |
| Procurement | Forms could offer materials from a superseded BOM. | Use current material requirements and reconcile BOM availability against receipts, material issues and reservations. |
| Advanced T&A | Milestones and production actuals lived in a separate register. | Surface milestones in Calendar and Follow-ups. Reconcile daily totals against order events and record only the additional quantity. |
| BI Dashboard | Due dates, hold status and finance totals could differ from operational screens. | Use the effective delivery target, active QC holds and currency-specific totals. |
| Partner Portals | An account could change after a submission was made. | Recheck active status, partner assignment and role before accepting. Refresh authorized views and use the latest recorded ETA. |
| Mobile QC | Changes entered on mobile were easy to miss elsewhere. | Use the shared inspection record, hold and corrective action. Include QA changes in cross-session refresh. |
| AI Copilot | Finance questions could miss historic currencies. | Use the same authorized BI figures and separate answers by invoice currency. |
| Carrier Tracking | Imported events were isolated from the ERP consignment view. | Deduplicate event IDs and share the latest observed carrier event with Shipment Management. Dispatch still requires an ERP record. |
| Company Workspace | A locally provisioned company could inherit the default document bucket. | Keep the existing separate database, vault key and session. Clear the inherited bucket in isolated company processes. |

Workspace refresh includes visible merchandising revisions, advanced records, portal submissions, and carrier event IDs. Closing or leaving a form allows the refreshed snapshot to load. Approval and dispatch remain server-side decisions.

Daily production expects the total for a day and stage. The system checks the existing order events before adding the difference. Historical register entries are visible as reported actuals. The verified actual and variance come from production events. This avoids silently reposting old entries.

Older PO lines already in production may use the legacy sample workflow. The revised release rules take effect when a managed PP round or tech-pack revision is recorded, or when a new PO inherits those records from an inquiry.

Production deployment uses the existing Vercel and Neon workflow. Carrier integration tests use a simulated provider. Full general-ledger posting, warehouse lot or bin tracking, automatic company provisioning on Neon, live carrier certification and load testing are outside this audit.
