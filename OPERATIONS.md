# MerchPilot · Merchandising operations

*Your AI-Powered Merchandising Partner.*

[Open workspace](http://127.0.0.1:8127/) · [Setup](README.md) · [Mailbox and AI](AUTOMATION.md) · [Practice workbook](MerchPilot-practice.xlsx)

## Five-minute interview walkthrough

1. Open **Data quality → Conflict**. In the original demo, PO-7801 has a 1,200-piece request and a 1,000-piece supplier response. Choose **Verify** to inspect the evidence and see the difference. The reviewer must resolve the issue before confirming quantity.
2. Open **Excel import** and choose `MerchPilot-practice.xlsx`. Click **Check workbook**. With the original seed data, rows 2 and 3 are two valid colours on one new PO. Six other rows show a wrong size sum, omitted packaging, missing style, two duplicate rows and a conflict with an existing request. Click **Exceptions** for the workbook of issues. Preview leaves orders unchanged. Import only in a test workspace.
3. Open **Mailbox → Load sample mail** as the demo reporting assistant. Select **New workwear order → Analyse message**. Check what was requested. Return to the pending message, choose **Create inquiry**, pick the buyer and complete the product details. Use the buyer's actual terms and keep uncertain fields empty.
4. Open **T&A calendar**. Filter by the order reference, show the week, and open **Edit plan** to inspect planned dates. Choose **Follow-ups → Overdue only → Draft** for a delayed item. Review the wording and recipient. **Queue for approval** saves a draft. In demo mode sending is disabled.
5. Choose **Report automation → Generate weekly**. Download the workbook, compare packing and shipment with the preceding seven days, then review outstanding tasks by owner. The **Review** button shows the management summary.
6. Switch to Maya Karim. Review queued email drafts and check the export record in **Security → Activity**. For a presentation leave the workspace in demo mode.

![Follow-up center with fictional orders](follow.png)

## 1 · Inquiry and quotation

**Inquiries → New inquiry** records buyer, style, colour, specification, quantity, currency, target price, owner and next follow-up. Use an existing partner or add one through **Partners**. A reporting assistant or merchandiser can save progress. The history retains the author and earlier commercial terms.

Move to **Quotation**, **Negotiation** or **Sample** with a factory and quote. Set the agreed unit price separately. A confirmed conversion also requires quantity, requested delivery, actual PO reference, PO date and buyer evidence. Conversion creates one order and links the source mail if present. It keeps the original inquiry. Approval of the order's commercial values still follows Verification. **Closed** requires a reason.

## 2 · Follow-ups

The action list includes open issues, assigned tasks and incomplete milestones due within three days, plus late shipment plans. Filter by owner, due status or PO. Use **Tasks** on an order to assign, change or complete an action. **Waiting** counts calendar days since the assignment, latest source date, or milestone deadline. It is not a measure of time since the recipient opened an email.

**Draft** prepares an English reminder using the actual order and next action. **Rewrite with AI** is available to unrestricted users when manual cloud processing is enabled. It rebuilds the draft from order data. Review the draft before editing and queuing it. The server checks that the issue is still open and the order version has not changed before approval or sending.

## 3 · Time and Action calendar

Every order line gets six dates. The app uses confirmed delivery when available and otherwise uses the buyer's requested date. A strict “before” date moves the target back one day. These defaults are illustrative and use calendar days in Dhaka.

| Milestone | Days before target | Completion evidence |
|---|---:|---|
| Fabric approval | 35 | Fabric step recorded |
| Sample submission | 28 | Sent, received or approved sample |
| Buyer approval | 21 | Approved sample |
| Production start | 18 | Cutting has started |
| Inspection | 3 | Explicit inspection completion with a note |
| Shipment | 0 | Shipped quantity reaches approved quantity |

Assign a plan owner and adjust dates in sequence. Custom dates stay fixed until **Restore automatic dates** is selected. An explicit shipment date later than the active target is flagged. The bell and sidebar refresh counts every minute while the tab is visible. Changing a plan does not approve production or amend a delivery commitment.

## 4 · Spreadsheet validation

Use the first sheet of the downloaded template. Limits are 3 MB, 1,000 order lines per workbook and 40 lines per PO. Use plain values, one worksheet for input, one style and colour per line and ISO delivery dates. Formula and error cells are rejected. Required columns run from Buyer through Delivery. Sizes, packaging, fabric weight and line totals are optional. Provide packaging per unit when checking totals, using zero if included.

Preview compares supplied values with the latest buyer request. It checks duplicate keys, registered partners, mandatory fields, currency, totals, size breakdowns and line consistency. A bad row blocks its entire PO. The importer revalidates the file before writing, skips existing orders and saves eligible new POs in one transaction. The import date is used as the source date. If you need the signed PO date, create the PO from the source instead.

## 5 · Data quality

One record is one order line. Completeness is the proportion without missing data or confirmation flags. A complete record can still conflict with another source. The dashboard also checks for repeated PO lines and repeated active evidence with equivalent text, type, date and values. Duplicate spreadsheet rows are reported during preview before they enter the ERP.

![Data quality dashboard](quality.png)

## 6 · Report automation and outgoing email

The manager can switch on daily and weekly schedules with a local time and weekday. The schedule is off by default. The server checks every 30 seconds and creates a single snapshot per scheduled day and frequency after the chosen time. It must be running that day. Missed prior days are not backfilled. Manual generation remains available to accounts with all-buyer access. Snapshots cover the workspace. Use **Reports** for filtered and date-specific PDF or XLSX exports.

The management summary accompanies four worksheets covering period comparisons, workload by owner, packing gaps and line-level monitoring. Activity is compared with the immediately preceding period of equal length. Pending items and production gaps reflect their state when the snapshot was generated.

For live delivery, protect the workspace and supply these environment variables to the server process before starting it. Store credentials outside project files.

| Setting | Value |
|---|---|
| `ERP_SMTP_HOST` | Approved sending server |
| `ERP_SMTP_USER` | Account email used for authentication and sender |
| `ERP_SMTP_PASSWORD` | Dedicated sending credential or app password |
| `ERP_SMTP_PORT` | 465 for implicit TLS, otherwise STARTTLS, usually 587 |

The mailbox connection is independent from SMTP. The manager checks the recipient and content and chooses **Approve draft**. Reopen the approved item, verify the recipient and attachment, check the authorization box and click **Send email**. The system does not send on a timer. The send action is single-use. **Sent** means the SMTP server accepted it. For **Check delivery** or a stalled **Sending** status, confirm delivery externally before creating another draft.

## 7 · Communication assistant

Paste text in **AI assistant** or open **Analyse message** in the mailbox. The review groups quoted statements, highlights discrepancies, lists missing details and suggests the next action. Imported messages use the existing extraction with local checks. A fresh analysis can use a verified model when the manager has enabled manual cloud processing. The app checks model excerpts against the supplied text. Ambiguous wording still requires a person to check the full email. Analysis never updates an order.

## 8 · Access, two-factor login and audit

In demo mode, roles are public. Keep fictional data only. To activate staff accounts, select **Manager → AI gateway → Set passwords**. Save the three passwords securely and sign in again as Manager.

**Security → Employees → New employee** creates an individual login. Creating the first employee disables shared assistant and merchandiser logins. The original manager account remains the administrator. Use lowercase login names. An employee enters their login and password at sign-in. The department stored on the server controls their role. To suspend access, edit the employee and clear **Active account**. Changes invalidate existing employee sessions.

| Department | Permissions |
|---|---|
| Reporting | Enter evidence, manage inquiries, import new POs, update progress, prepare reminders and export reports |
| Merchandising | Reporting permissions plus approval and rejection decisions |
| Production | Assigned production counts and milestone visibility with prices, contacts, documents, action history and commercial notes masked |
| Manager | Read orders, manage staff and connections, schedule reports, review and dispatch messages |

Leaving every buyer unchecked grants access to all buyers. Select named buyers to restrict order scope. Restricted users cannot open the shared mailbox, gateway or workspace snapshots. They can read evidence linked to their assigned orders unless they are in Production. Check buyer assignment before linking an email.

In a protected account choose **Security → Set up two-factor login**. Enter the displayed private setup key into an authenticator app as a six-digit time-based account with a 30-second period. Store the key securely and confirm with the current code. Sign in with a fresh code. A manager can reset an employee's authenticator. Keep an offline recovery copy of the manager's setup key because there is no self-service manager reset.

**Security → Operations** shows recent failed sign-ins and account-level rate limits, mailbox and scheduler status, and sends that need reconciliation. The workspace and partner portal each allow eight attempts per account and connection address in a five-minute window shared by all backend instances. The table shows activity that needs review after five failures or a rate limit. It lists up to 100 accounts with recent failures. Two-factor sign-in accepts a code at most once across instances.

**Security → Activity** records login, writes, protected workspace reads, email detail access, report downloads, scheduling and delivery outcomes. Search for an employee name or `xlsx`. Order history stores change details. The activity table is local to the database and is not a tamper-proof audit service. Before handling confidential data, review access and retention, use HTTPS, isolate document processing and verify database and vault restoration.

Implementation references include [PyOTP](https://pyauth.github.io/pyotp/), [openpyxl](https://openpyxl.readthedocs.io/en/stable/) and [Python SMTP](https://docs.python.org/3/library/smtplib.html).

## Factory floor

Open **Factory floor** from the Production tab of an approved order line. A manager, merchandiser or production operator can assign pieces to a production line by approved size and print a Code 128 label for each bundle. Record Cutting and Sewing, have QA pass the bundle, then record Finishing and Packing. A hold blocks the next operation. Final order QC and the commercial shipment release still apply. The Productivity view reports scanned pieces and pieces per recorded work hour by operator, line and operation.

1. Configure the scanner in USB HID or Bluetooth keyboard mode, enable Code 128 and set the suffix to Enter. Choose **Focus scanner**, then scan the label. MerchPilot opens the matching order line and bundle. Review the current step and confirm the operation separately.
2. Install the thermal printer with its manufacturer's driver. Set its label stock to **50 × 30 mm** or **4 × 2 in** and match that size in **Thermal label size**. Choose **Print label**, then send the PDF to that printer at **Actual size / 100%**.
3. Print one label and scan it back. Check the displayed PO, bundle ID and current step. If the printer shifts or skips labels, check the stock dimensions and media calibration in the printer driver.

Start bundle tracking before entering cutting counts on a new allocation. Once allocated, the order's production counters are driven by bundle scans. Keep order and size commitments at or above the pieces allocated to the floor.

For fabric traceability, issue inspected rolls to the factory allocation in **Procurement**. In **Factory floor → Traceability**, save a cutting lay before creating bundles. Record cut pieces by size and fabric consumed from each issue. Use one fabric and supplier shade lot per lay. Select the lay on each new bundle.

In the consignment's **Export documents**, link packed bundle barcodes and piece counts by carton. The saved links follow the packing list. A roll or bundle hold identifies the affected cartons and blocks release for that consignment. After clearing a hold, Commercial reviews and signs off again. Search by roll ID, barcode or shade lot under **Find affected cartons**, including cartons already dispatched. Existing allocations with production or packing can finish through their original workflow.

The manager registers operators, supplies approved BDT hourly rates and approves daily attendance. Finance posts payroll from the approved timecards and individually records payment or reverses an unpaid posting. The ledger records wages expense, net wages payable and any approved deductions payable. Payroll remains a company expense. The recorded work minutes used for productivity do not change paid attendance minutes.

Use company-approved pay rates, attendance and overtime rules, allowances and deductions. The payroll register records approved inputs and accounting events. It does not initiate payments or file statutory returns.

### Shift planning and QC rework

- In **Factory floor → Bundles**, allocate work to a production line. Open **Shifts** and plan the operation, start and end in Dhaka time, break minutes, planned operators, SMV per piece and target efficiency. Overnight shifts use consecutive dates. A plan can be revised until output or downtime is recorded.
- The shift target is net planned minutes × operators × target efficiency ÷ SMV, rounded down. Log downtime during production time outside scheduled breaks to see the adjusted target. Record each bundle against its shift on the scan form. A started shift can also be selected when logging late output.
- QA puts the bundle on hold and opens a rework ticket. Production records the repair, then QA reinspects and passes it or sends it back for another repair. The original Sewing shift shows rework pieces, QA-cleared pieces and repair minutes separately from production output.
- Open **Reports → Shift performance** for the same figures. The period covers shifts by their start date. Use the CSV, XLSX or PDF buttons to export the report.

### Line balancing and hourly production

- In **Factory floor → Shifts**, add the stations inside an operation. The sum of their SMVs and operators must match the shift. The slowest station pace sets the shift target. Where one operator transfer improves that pace, the shift shows the proposed move and projected hourly capacity. Supervisors can edit staffing before the shift records activity, subject to skills and machine availability.
- Add the scheduled break start to place break minutes in the correct hours. When the start is blank, the dashboard spreads those minutes proportionally. Downtime is assigned to its actual clock hours and can identify the station that stopped the line.
- A bundle scan counts in its Dhaka completion hour. For late entry, select the shift and enter the actual completion time. Older late scans without a usable time are shown separately and still count toward the shift total. The dashboard flags the largest shortfall among closed hours against their downtime-adjusted targets.
- **Reports → Shift performance** includes balance and bottleneck information. **Reports → Hourly production** exports the same hourly data shown on the factory floor.

### Operation bulletin, qualifications and station handoffs

1. In **Factory floor → Bulletins**, select the stage and save the ordered operations with their code, station name, machine and SMV. A manager or QA reviewer approves the draft. Approved revisions are reusable on orders and factory splits with the same buyer, style and stage. A shift keeps its selected revision when a new one is approved.
2. In **Skill matrix**, a manager or Production supervisor records the operator's qualification against the operation code and machine with assessment evidence. In **Shifts**, select an approved bulletin and assign qualified operators to every station. Capacity uses the bulletin SMVs. Any suggested transfer is checked against the recipient station's qualifications. After station activity, a shift's staffing history is locked.
3. In **Bundles**, release the scanned bundle to its first station. Record one handoff per station in sequence with the assigned operator. Use the actual Dhaka completion time when entering historical work. A subsequent finished or running shift can continue the bundle using the same approved revision. The normal output scan is enabled once the route is complete. It adds the quantity to production once.
4. **Shifts** and **Reports → Station WIP** show the waiting pieces by station on the originating shift and station completions on the shift that performed them. **Hourly production** counts only the final output scan. Whole bundles move as a unit. Split pieces into separate bundles at allocation if they will follow different handoffs.

### Partial bundle split and merge

- In **Factory floor > Bundles**, scan a bundle, open **Split bundle** and enter the pieces that can move. QA can place the remainder on hold at the same checkpoint. Print the two replacement labels. Scanning an old label opens its lineage and the replacement labels.
- Scan the released bundle to finish its next station. The held bundle stays in the station count and appears in the **QC hold pcs** column of **Shifts** and **Reports > Station WIP**. QA can clear it separately. Clearing a partial hold does not skip a later bundle inspection.
- Merge active, unheld bundles from the same allocation, cutting lay and station checkpoint with **Merge bundles**. Print the new label. Cuts, staging, and output already recorded against an older barcode remain on that barcode's history. Only active labels may record new production. Packed labels remain in place for carton and shipment traceability.

### Offline barcode capture

- Sign in and load the factory order line while connected. Keep that Factory floor tab open during an outage. Scan barcodes from the loaded line, then record station release or completion, bundle QC, production output, split or merge. Enter the actual Dhaka completion time for delayed output on an ended shift.
- **Floor sync** shows pending operations. They stay in the current browser profile and replay in order when the network returns while the signed-in workspace is open. A pending queue survives a browser restart and retries after the same user signs back in. Use a trusted device. Clearing browser site data removes pending operations.
- Split and merge issue numeric temporary barcodes immediately. Use **Print temporary label** and scan those labels on the device that created them while offline. After sync, the same printed barcode opens its official bundle in every authorized workspace session. Station totals and reports show confirmed figures.
- If another device changed a barcode, sync pauses and shows the rejected operation. Review the latest state, then discard the rejected operation and its dependent entries before recording the work again. A lost reply can be retried safely using the original request.
