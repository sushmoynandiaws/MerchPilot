# MerchPilot

*Your AI-Powered Merchandising Partner.*

A local buying-house ERP for verifying purchase orders, reviewing changes and tracking production. An optional read-only order mailbox and a configurable AI gateway can suggest changes before review. All demo records are fictional. See [the requirements](erp.md) for the interview scenarios.

![Order overview](preview.png)

[Connect Gmail or IMAP and configure AI models](AUTOMATION.md) · [Eight workflows and security guide](OPERATIONS.md) · [Practice spreadsheet](MerchPilot-practice.xlsx)

## Product tour and sign-in

[Open the English and Bangla tour](http://127.0.0.1:8127/about/) or choose **About MerchPilot** from the account menu. The logo links to the same page. Visitors can examine four screenshots, try a quantity check and download the sample workbook without calling the ERP API. **Log in** opens [the sign-in page](http://127.0.0.1:8127/?login). On a demo installation, select a role. On a protected installation, enter the normal credentials. Signed-in users can continue with their own account. The dashboard and its bookmarks still use the existing root URL.

After changing `public/about`, run `npm run build` to update the installed page. Run `python package_page.py` to regenerate the two independent versions.

- **MerchPilot.html** includes the pictures, fonts, scripts, styling and workbook in one offline file.
- **MerchPilot-page.zip** contains just the tour for static hosting. Extract it to the site's document root. Both portable versions explain how to use a separate workspace for login. They contain no account system or database. When hosting the tour with the ERP, use the built-in `/about/` page for direct sign-in.

Only distribute the tour with fictional screenshots and the example workbook. Keep the full local demo private. The polo photograph is AI-generated. The screenshots are from the MerchPilot sample workspace. Inter and Noto Sans Bengali are distributed with their font licenses.

## Open the installed copy on Windows

Double-click **Open MerchPilot.cmd** or go to [the local dashboard](http://127.0.0.1:8127/). The launcher reuses a running local app. If it starts a server, keep its window open and use Ctrl+C to stop it. Data persists in `merchtrack.db`.

The installed workspace is empty and password-protected. Select your role and use the matching local credential. The training tour and test fixtures are separate. See [DEPLOY.md](DEPLOY.md) for Vercel, Neon and Oracle deployment and local access details.

## Market Intelligence

[Market Intelligence](https://merchpilot-ashen.vercel.app/lab/market/) tracks supplier quotes for yarn and fabric. Select a material or open a fabric from the Knowledge Library. Use **Add quote** for each supplier and date. Change the material name to start a new specification. Match count, GSM, width, finish and delivery terms before comparing.

- **Bangladesh price feed** checks the [Arista Fashion Bangladesh table](https://aristabd.com/tools/yarn-prices/#bangladesh) for 12 USD/kg local mill LC references and three [Fabricology](https://fabricologybd.com/) retail listings in BDT/yard. Arista publishes weekly. Fabric dates record when a listing was observed. These references cannot establish the current national wholesale price or guarantee a booking.
- The existing Neon job checks every 30 minutes. An open Lab can refresh the shared snapshot after 15 minutes. Open tabs poll it every minute. The monitor skips invalid, expired or missing quotes, labels cached values and keeps the last 90 daily points per item. A correction on the same date replaces the chart point and generates a change event.
- **Price alerts** shows the last 100 changes since tracking began. The first observation sets the baseline. Use **Enable desktop alerts** to opt in on this browser and keep a Market Intelligence tab open. Missed changes remain in the inbox. Private supplier quotes never enter this shared feed.
- Separate historical references cover two yarn counts from [Yarn Price BD](https://www.fashionshops10.com/BD/Dhaka/335446163841191/Yarn-Price-BD) and annual selling averages from [Envoy Textiles](https://envoytextiles.com/envoy/images/investors/ir/30%20June%202025%20Annual%20Report%202025.pdf#page=75). The threshold flag is an on-screen comparison of the last two dated observations. Feed alerts include every detected change regardless of that flag.
- The latest quote per supplier enters the comparison. Model up to 20 suppliers per group at a common rate. Lead time screens late offers. Material spend includes surplus from minimum quantities and one freight charge. Select a supplier to see required FOB, maximum unit rate and profit at a fixed buyer offer.
- The browser requests the last month of USD/BDT reference rates from [Frankfurter](https://frankfurter.dev/) without sending quote data. Use a manual rate if unavailable. The simulator recalculates BDT expenses and holds USD expenses constant in the FX-only scenario.
- Guest quotes last until reload. Signed-in learner quotes use the isolated Lab schema and are removed on account deletion. Never enter confidential supplier details. The comparator receives numeric terms and currency only and does not write ERP records.

## Career Lab

[Career Lab](https://merchpilot-ashen.vercel.app/lab/career/) opens without an ERP account. The role examples cover merchandising, ERP reporting, industrial engineering, quality, production and commercial work.

- **CV builder** offers single-column graduate and experienced layouts. Start from a fictional profile or import a text PDF or DOCX under 1 MB. Check every extracted field. Editing stays in the tab. Save draft uses this browser profile. Clear CV removes that local copy. Download and import send the CV to the Lab API for in-memory processing. Use Word or the browser print dialog for Bangla.
- **Question bank** has 180 decision, evidence and follow-up prompts across 60 situations, 608 technical questions based on the Knowledge Library and 280 worked variants of the 56 Calculator Hub exercises. Bookmarks stay in the browser.
- **Mock interview** uses a local TF-IDF nearest-neighbour model. It compares the learner's written answer with the practice bank and chooses a relevant follow-up within the role. The similarity indicator measures shared vocabulary only. It cannot reliably judge intent or correctness. Interview answers stay in the tab.
- **Practical test** uses a fictional PO revision, packing sheet, supplier email and QC log. Enter the requested SUM and subtraction formulas, or complete the provided Excel workbook and upload it. Formula text is checked without running uploaded code. The server grades ten tasks. Passing requires 80/100 and both critical decisions. This is repeatable practice without proctoring or identity verification.

A passed practice assessment can be shared with a Lab account. Only the anonymous score and skill breakdown are published. A new seven-day link replaces the previous one. Revoke access from Practical test. Deleting the Lab account also invalidates the report. The app stores no CV, mock answers or test responses in the portfolio.

## Textile Knowledge Library

Open the [Knowledge Library](https://merchpilot-ashen.vercel.app/lab/library/) without signing in. Try **ডেনিম ৩০০**, inspect the skew cases, or look up **KN04-2** in Garment SMV to start that worksheet in Costing Studio. A card's URL opens the same public example in another browser. Compare up to three cards in one section. Bookmarks store only card IDs in the current browser profile.

| Section | Training content |
|---|---|
| Fabrics | 16 constructions × 8 compositions × 4 count and weight pairs = 512 specifications |
| Printing | 26 methods × 10 artwork placements = 260 briefs |
| Washes | 18 finishes × 6 denim garments = 108 approval exercises |
| Trims | 52 parts × 6 sizes = 312 specifications |
| Garment SMV | 72 styles × 3 material routes = 216 examples from the public Studio catalog |
| Defects | 64 defects × 5 inspection contexts = 320 cases |

The 16 AI-generated swatches illustrate construction families. The fabric price model in `src/library-fabrics.ts` uses synthetic base rates, composition factors and weight or count adjustments. Prices in USD per kg or per linear metre are for practice only. Update the displayed source and date when changing the model. Confirm production specifications, actual standard minutes and prices with the factory.

Background reading includes [CottonWorks on weaving](https://cottonworks.com/learning-hub/weaving/basic-woven-fabric-designs/), [Coats on sewing](https://www.coats.com/en/info-hub/solving-your-sewing-problems/) and [ILO training on standard minutes](https://www.ilo.org/media/420056/download#page=33). The cases are original teaching examples. The page only requests the public Lab Studio catalog, with credentials omitted. Other sections remain usable if that request fails.

## Advanced Costing Studio

Open [Costing Studio](https://merchpilot-ashen.vercel.app/lab/studio/) to pick from 72 garment styles with three material and finishing routes each. All 216 are synthetic training templates priced in USD. Use the supplier comparison to see how minimum purchases affect order costs. Net consumption uses cut-panel area and GSM for knits, usable width and marker efficiency for woven styles, or net yarn grams for sweaters.

The local AI indexes the catalog using TF-IDF similarity and suggests the closest styles. Paste a brief or upload a selectable-text PDF up to 1 MB. Check the extracted quantities and rates before applying a draft. Other numbers are examples. Excel export is private and includes costs. To import, edit the exported Inputs sheet, keeping its field names and plain values. Calculations are rebuilt by the server.

Sign in with a Lab account to save numbered revisions under a reference and compare changes. A share link publishes one read-only quote for 1, 7 or 30 days. Anyone with the link can see the buyer projection. Replacing or revoking the link stops future reads. Private notes, rates and profit are excluded. Use fictional data only.

## Textile Calculator Hub

Open [Calculator Hub](https://merchpilot-ashen.vercel.app/lab/calculators/) from the Lab navigation. Pick a tool, switch between English and বাংলা, then calculate or try six practice problems. Excel keeps editable inputs in column E and an original result alongside each formula. The PDF is a bilingual snapshot.

The calculators use synthetic teaching examples. They run without an ERP session and never save or post results to an order. The AQL exercise needs the sample size and acceptance number from the buyer’s single-sampling plan. It checks one defect class and cannot authorize shipment.

Examples and unit rules live in `lab_calculator_content.py`. For yarn conversion and seam consumption, see [CottonWorks yarn numbering](https://cottonworks.com/wp-content/uploads/2017/11/TRI_1014_Yarn_Numbering_TB.pdf) and the [Coats thread consumption guide](https://www.coats.com/wp-content/uploads/2024/01/Thread-Consumption-Guide_tcm35-166622.pdf). The server uses the same steps to calculate and generate worksheets. Run `python -m pytest -q test_lab_calculators.py` and `npm test -- lab-calculators` after building the frontend.

## Merchandising operations

Open [Inquiries](http://127.0.0.1:8127/#Inquiries) to start with a buyer request, or choose **Create inquiry** on a pending message. Check the [T&A calendar](http://127.0.0.1:8127/#T%26A%20calendar) for deadlines. **Follow-ups** groups issues, assigned actions and upcoming milestones. The notification bell shows the current review workload.

Use **Excel import** to check the supplied [practice workbook](MerchPilot-practice.xlsx). Review each exception before importing. The [operations guide](OPERATIONS.md) explains what the sample contains, which roles can approve changes, how to configure reports and how email delivery works.

## Try the automation

1. Open **Mailbox** as Noor. Select **Load sample mail**. Use **Review & link** to verify the order, date, sender type and suggested changes. The samples contain fictional messages and use local rules.
2. In **AI gateway**, keep **Local rules** selected and choose **Run test**. The sandbox shows the fields and the source passages without editing an order.
3. See [connection setup and limitations](AUTOMATION.md) before configuring live services.

## Three-minute walkthrough

1. Select **GC-001**. Compare the original 1,000-piece PO, buyer request for 1,200 and supplier reply for 1,000. The quantity conflict prevents an incorrect approval.
2. Choose **Add evidence** and keep Supplier selected. Paste `We confirm 1,200 pieces.` Select **Suggest fields**. Check the quote and quantity, then **Save evidence**. Open **See source** and **Archive source**. Archiving and approval are separate actions.
3. Switch to Arif Hasan. On **Verification**, choose **Review fields**. Check the size breakdown and quantity, give a reason and approve. Open **History** to see the decision. **Original PO** still links to the first version.
4. Open **GC-002 → Production**. Sewing is 800 of 2,000 pieces. Recording 900 means 900 cumulative, not an additional 900. Only packing contributes to ready-to-ship progress.
5. On **GC-003**, verify the size total of 900 against the reported 950. Assign a follow-up. Open **Reports**, select Weekly, then export XLSX or PDF. The issue remains visible until corrected.

![Verification workspace](verification.png)

## Daily use

- **Partners** creates buyers and factories. **New order** requires a unique reference per buyer. Each line represents one style and colour. Enter sizes as `S:150, M:250, L:300, XL:200`. Enter packaging per piece, 0 if included, or leave blank if unknown.
- **Document inbox** attaches a buyer revision, supplier response or internal note to a specific line. Use a message's original date. On the same date the later entry wins. Only supplied fields change. Supplier targets with conditions remain unconfirmed. Reopen a document by clicking its number.
- **Review queue** lists missing data, conflicts, approvals and follow-ups. A quantity change also requires matching sizes. Pricing fields are reviewed together. Rejected evidence remains visible. To correct previously used evidence, add a new dated message.
- **Production** checks the sample sequence and upstream piece limits on the server. Sample rejection returns to revision and resubmission. In **Tasks**, a new task can depend on an earlier one.
- **Reports** shows current values for lines with activity in the chosen Dhaka calendar period plus all open issues, even if older. It is an action report, not a historical balance sheet. Daily covers the selected day. Weekly covers that day and the six preceding days. Exports use the current filters and live database values.
- **Ctrl+K** searches orders. Use Refresh after another person changes an order. Stale saves return a conflict, so copy any unsaved text before reloading.

## Development

Use Python 3.13, Node 22.12+ or 24, and Chrome for browser tests. Run inside this directory in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci
npm.cmd run build
# On a fresh checkout, provision a protected workspace once.
.\.venv\Scripts\python.exe tenants.py create local-workspace
.\.venv\Scripts\python.exe tenants.py serve local-workspace
```

On this already provisioned Windows installation run `.\Start-MerchPilot.ps1` to start the existing workspace. After a frontend edit, rebuild and refresh the browser. Restart the server after API edits. The build calls Node directly so the ampersand in the project folder works on Windows.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check *.py
npm.cmd run build
npm.cmd test
```

Tests use disposable databases. Playwright starts a separate server on port 8133. Do not use the live workspace as a test database.

**Reset local sample orders** after stopping the server. Run `.\.venv\Scripts\python.exe reset_demo.py --backup-and-reset`. It preserves the prior file as a timestamped database in this folder. To restore it, stop the server, preserve the current database and copy the backup to `merchtrack.db`.

## Configuration

- SQLite is the default. For a separate PostgreSQL workspace, first set ERP_PASSWORDS, ERP_VAULT_KEY and SESSION_SECRET, then run `docker compose up --build`, then visit [port 8128](http://127.0.0.1:8128/). Run `docker compose down` to stop it. The database uses a named volume. Set a URL-safe `PG_PASSWORD` before first launch to replace the local example value.
- `DATABASE_URL` accepts a SQLAlchemy URL. Tables are created on first start. Set `SEED_DEMO=0` before initialisation for an empty workspace. The application does not migrate existing schemas.
- For an unprovisioned database, before initial setup supply `ERP_PASSWORDS` as a JSON object with assistant, reviewer and manager keys, each at least 12 characters. Use separate random passwords. Keep secrets out of git. A random session secret resets sessions on each restart unless `SESSION_SECRET` is set. In a protected workspace, the manager can create individual staff accounts. The first employee disables shared assistant and merchandiser access.
- **Extraction** uses local rules by default. The gateway supports separately enabled document and mail processing. For optional local AI on manually entered content, point `OLLAMA_MODEL` at a model already available to Ollama. The default service is `http://localhost:11434`. Set `OLLAMA_URL` only to a trusted local endpoint. It receives up to 10,000 characters of source text. A service failure falls back to rules. Confirm the selected order, values, quotes and dates before saving. Use ISO dates such as `2027-03-25`. Multiple values in one message can confuse extraction.
- **PDF limits** are 3 MB, 25 pages and 60,000 extracted characters. Scans require manual transcription. Only extracted text and structured fields are stored. Reports use standard PDF fonts, so use XLSX for non-Latin text.

## Implementation notes

React, TypeScript and local CSS build into static assets served by FastAPI. SQLAlchemy stores order documents and line state together, with a version check and audit event in one transaction. Rules live in `domain.py`. The gateway records limited route metadata and usage. Mailbox imports are staged separately from orders. See [ERPNext](https://github.com/frappe/erpnext) as an open-source ERP reference. This is an independent implementation.

The prototype loads the whole workspace at once and targets small demo datasets. Before deploying with confidential data, configure TLS, harden secret storage, isolate attachment processing, test durable backups, plan schema migrations and conduct a privacy and access audit. Scanned-document OCR, external ERP synchronisation and split-factory orders remain outside this release.

## Advanced merchandising modules

Access the five modules from the existing ERP navigation. Select an inquiry or a purchase-order line where applicable. Entries are revisioned and stored in the same database; existing orders remain intact. Restart the local server after updating so the additive merchandising table is created. Back up the database with the server stopped before production deployment.

- **BOM**: enter material, supplier, UOM, consumption per piece, wastage, rate and available quantity. The sheet computes gross requirements, shortages and material cost. Use consistent units within each item and the order currency.
- **Costing**: save an up-to-date BOM first, then add conversion, other costs, commission and target margin. The sheet calculates total unit cost, breakeven price, FOB and profit at the entered offer. Do not add a component twice if it is already included in BOM materials.
- **Factory Sourcing**: maintain specialization, capacity windows, booking load, compliance expiry, certificate PDF evidence and ratings. Enter multiple quotations against an open inquiry and compare price, delivery and capacity; a reviewer can select a quote. The recommendation is a transparent rules-based ranking, not a live AI or compliance verification service.
- **Quality Control**: record inline and final inspections, buyer-approved AQL plan and acceptance counts, defect categories, measured tolerance and corrective action. Failed inspection holds shipment; an authorized final pass clears the hold. The plan and thresholds must come from the applicable buyer/inspection standard, not from this app.
- **Shipment Management**: book consignments, record forwarder, vessel/flight, container, ETD/ETA, tracking updates, commercial and customs PDF references, dispatch and delivery evidence. The system checks packed/confirmed quantities, prevents excess dispatch and honors QC holds. Carrier tracking is manually maintained until a real carrier integration is configured.

Run the regression tests before using real company data. The feature set supports local workflows; commercial production use still requires security, access, AQL and operational review.


## Phase 1 — Commercial, product development and sample lifecycle

The three additional screens use the same order-line and inquiry records, permissions and append-only revision history. No separate database is required. New order conversion carries the inquiry's merchandising revisions, including tech pack approvals, BOM and sample records, into the first PO line. Original records remain available for audit.

- **Tech Pack:** maintain season, garment type, fabric/GSM, colorway, size-specific measurements/tolerances, construction, care requirements, material list, optional PDF and JPEG. Approve the latest version as Merchandiser, then generate an order BOM from that approved revision. Comparing revisions shows changed specifications. A newer tech pack invalidates older tech-derived costing inputs until a current BOM is generated. Measurements are entered per size, not automatically graded.
- **Sample Management:** create Proto, Fit, Size Set, PP, TOP and Shipment sample rounds with factory, quantity, deadline and tech-pack revision. Record Made, Sent (courier + tracking), Received, then Merchandiser approval or change request with feedback/document evidence. Start the next round after a rejection or revised tech pack. An approved PP sample can release a PO line to the existing production workflow as Merchandiser. The legacy approval workflow remains available for existing orders.
- **Commercial & Finance:** record proforma quantities/prices/terms, master/transfer/back-to-back L/C and amendments (dates, amount, bank and document evidence), buyer and commission receivables, factory and other expense payables, and multiple partial settlements. The view shows planned cost-sheet profit, recorded sales/commission/expenses, billed contribution, cash movement, open invoices, overdue receivables/payables and aging buckets. It validates references, dates, invoice parties and remaining balances; print draft invoice PDFs and export CSV records. All values are in the applicable inquiry/order currency. Separate commission only if billed in addition to the buyer sale. This is a merchandising commercial register, not a general ledger or bank, tax or customs integration. A human must review draft documents and record payments; the app does not initiate them.

Use Reviewer/Merchandiser for tech-pack sign-off, sample decisions and production release, L/C and amendments, and settlement recording. Reporting staff can prepare non-approval records; managers retain read-only oversight. Back up before operating on a live database and complete security and financial workflow reviews before commercial deployment. Existing PDF fonts are Latin-oriented; CSV preserves multilingual field data.


## Phase 2–4 — operational ERP and isolated-company deployment

- **Procurement:** full-workspace staff register suppliers, purchase the materials and units in a saved current order BOM, record partial goods receipts, reserve available material stock against orders, issue or release reservations. The shared stock ledger separates incoming, on-hand, issued, reserved and available balances by supplier/item/unit and rejects over-receipt, over-reservation and excess issue. It is a purchasing/material register, not an inventory valuation or general ledger.
- **Advanced T&A:** create dependency-linked milestones for an order line using unique codes, planned dates and owners; record status/actual date, blocked tasks and completion. The timeline highlights the longest defined dependency path and overdue milestones. Daily production target/actual/variance is a planning log; approved cumulative production remains in the existing production module.
- **BI Dashboard:** see scoped order lines, risk, factory QC/on-time rates, buyer contribution and receivables by currency, merchandiser workload and overdue milestones. Missing data is not estimated; dated dispatches are required for the on-time rate. Export source rows as CSV.
- **AI Copilot:** query order delivery risk, QC, factory and finance information in Bangla/English. Data answers are deterministic and grounded in the authorized workspace, with order references. Optional AI classification sends the question only to a manually enabled, verified gateway provider; no database query or ERP records are sent, and no records or emails can be modified by Copilot.
- **Buyer/Factory portal:** protect the workspace in Security as Manager and provision a distinct named partner account for an existing buyer/factory. Share the partner sign-in URL only with that party and deliver the password securely yourself. Their portal shows sanitized status and final QC metrics for their assigned orders, with sample evidence photos when recorded. Buyer sample decisions and factory cumulative production updates enter a pending queue; a reviewer validates and applies them using existing workflow rules. Factory QC photo submissions remain evidence only and cannot produce an inspection pass. The portal has its own authenticated session state, active-account and version checks, credential hashes, login-rate control and per-order authorization. Use a separate browser profile for simultaneous internal and external logins. A public deployment requires TLS, secure cookies, security testing, file scanning and operational review.
- **Mobile QC:** use the dedicated touch-friendly screen for inline/final inspections, AQL acceptance numbers, measurements, corrective actions and camera JPEG evidence. The existing QC and shipment hold rules apply. Online web UI only; offline sync and automatic visual defect detection are not provided.
- **Carrier Tracking:** use an authorized DCSA 2.2 Track & Trace events endpoint. Set MERCH_CARRIER_EVENTS_URL to the complete HTTPS events URL, MERCH_CARRIER_TOKEN to the credential, and optionally MERCH_CARRIER_AUTH_HEADER (Authorization, API-Key, X-API-Key or Consumer-Key). Authorization uses Bearer. Choose an existing booking with its real carrier booking reference and optional container ID, view stored events, then explicitly fetch live events. The connector supports bounded cursor pagination, validates a matching booking/equipment reference, normalizes event timestamps and classifier, deduplicates event IDs and stores source metadata. It does not change shipment quantities. See https://reference.dcsa.org/content/standards/openapi-archive/tnt and https://dcsa.org/standards/track-and-trace. For multiple configured providers, set MERCH_CARRIER_PROVIDERS to a JSON object keyed by exact booking forwarder name, with url, token, and optional header per provider. Unknown forwarders are not routed to another provider. No carrier account or live API has been connected or tested; regression uses simulated responses.
- **Multi-company SaaS foundation:** use separate protected processes, databases, credential stores, vault keys and distinct session cookies per company instead of sharing an unscoped database. From the project folder run the Python commands below. Create requests three distinct local role passwords interactively and uses a clean database; the original workspace is untouched. Create does not deploy a public service. Each company is stored under .private/companies, excluded from source exports. Store its instance.json and database securely with appropriate filesystem ACLs and separate backups. For live carrier integration per-company, an operator may add a carrier object containing the carrier environment settings above inside that company's private instance.json. Shared/global carrier and Google credentials are cleared when activating an isolated company.

```powershell
.\.venv\Scripts\python.exe tenants.py create acme --name "Acme Buying House"
.\.venv\Scripts\python.exe tenants.py create beta --name "Beta Sourcing"
.\.venv\Scripts\python.exe tenants.py list
.\.venv\Scripts\python.exe tenants.py serve acme --port 8129
# In a different terminal:
.\.venv\Scripts\python.exe tenants.py serve beta --port 8130
```

The standalone instances listen on loopback. The hosted deployment offers invite-led onboarding, company-scoped database schemas and subscription billing through manual bank transfer verification. See [hosted customer workspaces](DEPLOY.md#hosted-customer-workspaces-and-billing) for setup.
