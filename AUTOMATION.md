# MerchPilot automation guide

[Mailbox](http://127.0.0.1:8127/#Mailbox) · [AI gateway](http://127.0.0.1:8127/#AI%20gateway) · [Main guide](README.md)

An order email arrives in a dedicated folder. MerchPilot reads the message, suggests a PO and fields, and highlights issues. The reporting assistant checks the source and saves evidence. The merchandiser reviews the proposed changes in Verification. An incoming email alone cannot change confirmed order values, approve a sample, or send a reply.

## Try it with no account

Open **Mailbox → Load sample mail** from the reporting assistant account. The three sample emails are fictional. The first suggests 1,200 pieces for PO-7801. The second has no matching PO and asks for confirmation. The third has a fabric weight for PO-7802. Select an email to see the source and check each suggestion. Loading the same examples twice leaves a single copy of each.

![Sample order mailbox](mailbox.png)

In **AI gateway → Extraction sandbox**, select **Local rules → Run test**. Change the sample text and retest. This demo uses no external provider. You can use the mailbox without enabling AI.

![Local extraction test](gateway.png)

## Protect the workspace first

1. For a clean pilot, start a separate database with `SEED_DEMO=0` before the first start. Set `DATABASE_URL` to a new database. The existing local demo contains fictional orders. Password setup keeps those orders.
2. On a trusted local PC, choose the profile at the bottom of the sidebar. Choose **Maya Karim · Manager → Mailbox → Set passwords**. Choose a different password for each role, at least 12 characters each. Keep them in a password manager. This disables demo switching, signs out old sessions and has no self-service recovery. Use the same steps in **AI gateway** if preferred.
3. Sign back in as **Manager** to connect services. Use **Reporting assistant** for processing, **Merchandiser** for approvals. The shared mailbox is available to unrestricted non-production accounts. Staff with assigned buyers can review the evidence linked to their own orders. Use a dedicated test mailbox with permission.
4. Administrators can instead configure `ERP_PASSWORDS` before first setup as described in the [main guide](README.md). Database passwords set via the UI take precedence. Keep environment credentials available when restarting a workspace that relies on them.

## Connect one order mailbox

Create a label or folder named **MerchPilot** in the email account first. Add a filter that labels only incoming order correspondence. Start with a few fictional messages. Pick one of these connections.

### Gmail with Google sign-in

1. In [Google Cloud](https://console.cloud.google.com/), enable the Gmail API and configure the OAuth consent screen, audience and test users as appropriate. Create a web application OAuth client. See [OAuth web applications](https://developers.google.com/identity/protocols/oauth2/web-server).
2. Register the exact callback shown in **Connect mailbox**. The default is `http://127.0.0.1:8127/api/google/callback`. With the supplied Docker port use `http://127.0.0.1:8128/api/google/callback`. Keep the hostname and port consistent.
3. Supply `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` to the server process using secure environment configuration. Restart MerchPilot. Never put client secrets in the frontend, source archive or chat.
4. As Manager, open **Mailbox → Connect mailbox → Gmail · Google sign-in**. Enter the existing label name, choose **Continue to Google**, and consent in Google. The app requests `gmail.readonly`. This permission covers the mailbox. The application narrows its [message listing](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list) to your chosen label.

### Gmail with an app password

1. If the account allows app passwords, follow [Google’s app password instructions](https://support.google.com/accounts/answer/185833?hl=en). Check that IMAP is allowed by your administrator. See [Gmail IMAP](https://developers.google.com/workspace/gmail/imap/imap-smtp).
2. Choose **Mailbox → Connect mailbox → Gmail · imap.gmail.com (IMAP)**. Enter the account email, a dedicated app password and the exact label. Use **Verify and connect**. Keep your normal account password private.
3. For another approved IMAP server, set `ERP_IMAP_HOST` to its hostname on the server, restart and select **IMAP**. This connector requires TLS on port 993 and password-based IMAP login. Providers requiring OAuth-only access need a supported OAuth connector.

### What gets imported

- One account and one existing folder per workspace. The first scan reads up to 20 recent messages, then checks about every five minutes in batches of up to 20 while the server is running. Errors delay the next check to about 15 minutes. Windows sleep or stopping the server pauses background checks.
- Use **Sync now**, pause, resume or disconnect as Manager. Disconnect removes the stored connection and preserves imported records. Revoke OAuth access or the app password at the provider to invalidate credentials there too.
- Gmail access is read-only. IMAP selects the folder in read-only mode with BODY.PEEK. The connector does not delete, mark as read or send. A separate [SMTP workflow](OPERATIONS.md) handles approved outbound reminders and reports. The ERP deduplicates by mailbox plus Message-ID, falling back to a provider identifier.
- The importer reads plain text or cleaned HTML and up to five attachments. It skips raw messages over 4,500,000 bytes. Text PDFs can have up to 25 pages. PDF and XLSX files are limited to 3 MB each. Check the original when text exceeds 58,000 characters.
- Excel attachments use visible, value-only sheets (up to 10 sheets, 1,000 data rows and 30 columns per sheet). Use headings such as PO, Quantity, Currency and Unit price. Formula cells require manual review. The reader never creates orders from the spreadsheet.
- On a pending message, **Read with cloud OCR** sends only the selected scan to the configured gateway when manual processing is enabled. PNG, JPEG, WebP and scanned PDFs with one image per page (up to four pages) are supported. Scan bytes are encrypted until read. Check extracted text before linking evidence. Earlier imports cannot recover skipped attachments or missing reply headers.

### Review conversations and reply

1. Open **Mailbox → Conversation**. Gmail thread IDs or email reply headers group messages in the selected folder. The newest 30 active messages appear chronologically. **Analyse thread with AI** sends up to the latest 10,000 characters to the configured provider. Check the source quotes.
2. **Incoming changes** compares the latest suggestions from known buyer and factory contacts against the current order line. Review uncertain senders and ambiguous matches manually. An exact line match creates one review action in **Follow-ups**, due on the first pending message’s receipt date in Dhaka. It is also visible in **Orders**, **Data quality**, **Monitoring**, **Data exceptions** and new scheduled workbooks for unrestricted users. Linking or dismissing mail refreshes this view. Previously generated reports remain snapshots.
3. Choose **Smart reply** on a message or a mail review action. The first draft is local. **Rewrite with AI** includes recent messages from this sender for the matched order. Check the locked sender address, subject and body before selecting **Queue for approval**. The manager checks the source in **Follow-ups → Email drafts**, approves and sends separately. A changed conversation or order requires a fresh draft. When headers are available, the reply keeps the original message chain.
- **Pending** lists incoming mail. The app checks PO reference, line colour and partner email. A sender match is a hint. Verify the actual sender, original date and terms. Multiple quantities, prices, dates or fabric weights can leave fields blank. Check packaging charges, conditional commitments and requests separately.
- **Review & link** saves evidence against a selected line. **Create PO** requires a person to complete and save the new order. **Dismiss** removes a message from Pending and **Restore** returns it. Check **Linked** to see who filed it and which order received it. No action here changes the provider inbox.

## Phase 2 — PO changes and follow-ups

1. Open **Orders → PO revisions** on a style and colour. The current proposal compares the original PO, the last approved value of each field and the latest eligible or disputed request. Where approval is missing, the baseline uses the original value. Follow document numbers to verify the actual buyer and supplier evidence. The selector shows previous approvals with their reviewer and reason. Older approvals can lack field-level evidence links. Their documents and events are still available.
2. Use **Calculate impact** to vary only the quantity. The preview estimates order value before packaging, gross material including waste, material and total cost changes, delivery risk and packing rate. The PO gap uses line purchases, including outstanding purchases. Check stock, lots and actual receipts separately. Daily packing assumes calendar days including today. These figures are estimates at existing rates.
3. Return to **Verification** to resolve conflicts and approve grouped fields as a merchandiser. An approval requires a reason and the current order version. An approved quantity or currency change can make BOM and costing records outdated. Save a revised BOM and recost before committing more material. Existing purchases, shipments, ledger postings and invoices remain intact.
4. Check the bell or **BI Dashboard → Follow-up priorities** for work due today or in the next three calendar days. Overdue items appear in the manager’s escalation list after the due date in Dhaka. **Follow-ups → Workload** opens the owner's tasks. Completing or rescheduling the source action updates all views on refresh.
5. For full-access users, **Follow-ups → Reply tracking** checks the recipient address and message references in newly imported mail. Verify the reply before resolving the task. An unthreaded response, a different sender or mail outside the connected folder requires manual review. After 48 hours without a matched reply, select **Prepare reminder**. Review and send through the existing approval workflow. A reply detected before approval or sending blocks the queued reminder. These are in-app alerts. No automatic external messages are sent.
6. Use **Reports → PO revisions** for approvals in a selected date range and **Reports → Follow-ups** for current open order actions. Daily and weekly workbooks also include these sheets. Scheduled Follow-ups include inquiries. Previous exports remain unchanged.

## Phase 3 — Copilot, briefing and analytics

- Open **AI Copilot** and ask a question in Bangla or English. You can ask for priority orders, past factory delays, outstanding balances or the impact of changing a PO’s quantity. Follow up with a new quantity to reuse the same PO. Open the source order to review its evidence and calculations. Optional cloud classification sends the current question to the configured provider.
- **Daily Briefing** shows current overdue tasks, upcoming deadlines, shipment risks and matched replies. Select an owner to focus the view. The workbook covers the signed-in user's visible workspace. Daily and weekly report snapshots also include a Daily priorities sheet.
- **BI Dashboard → Advanced analytics** filters production and dated dispatches by period, factory, buyer and owner. Receivables are current balances ranked within their invoice currency. New dispatches retain their delivery target and quantity for performance reporting. Older dispatches use the available order data.

## Phase 4 — capacity, profit, supplier performance and delivery

- Open **Factory Sourcing → Factory capacity plan** to see available pieces. Enter bookings outside MerchPilot in **External booked pieces**. Approved PO load counts unpacked pieces once, in the window containing the planned inspection date or delivery target. Overdue work rolls to today. Preview quotations against the same availability calculation. To revise a capacity window, save a new entry using the same start and end dates.
- Open **Costing** or **Commercial & Finance** for a PO line or inquiry and calculate a **Profit simulator** scenario. The baseline uses the approved selling price where available and the current BOM and costing for that reference. Profit subtracts cost and commission before tax. Simulations preserve order terms and ledger postings.
- Open **Procurement → Supplier performance** to compare purchase lines due in the selected period. On time in full means the accepted receipts reached the PO quantity by the due date. Record the rejected quantity at receiving to track quality separately. A fully rejected delivery uses zero accepted quantity and a positive rejected quantity. Vendor price is shown per material, unit and currency.
- Open **Delivery prediction** from an order, Shipment Management or BI Dashboard. The forecast uses the last 14 completed calendar days of observed packing, the current T&A plan, outstanding bookings and order holds. A minimum of three days with recorded packing is required for a pace-based forecast. Consignment ETA is shown separately from projected dispatch. Daily Briefing and Copilot use the same forecast.

## Phase 5 — operations and AI monitoring

- **AI Gateway → AI request monitoring** counts completed workflow calls through primary and backup routes. It reports fallback use, unavailable providers, congestion, budget limits, provider attempts and end-to-end P95 latency. The range follows the gateway’s activity filter. Each view uses up to 5,000 recent calls, and older monitoring data is pruned after 90 days. Monitoring stores workflow and timing metadata. Prompts, results and credentials stay out of these counters. Provider tests remain in the existing activity log.
- **Security → Operations** shows login patterns that need review, the last automation check, mailbox status and deliveries to reconcile. A local worker heartbeat becomes stale after 10 minutes. The hosted scheduler runs every 30 minutes and its heartbeat becomes stale after 75 minutes. Follow the linked workspace screens to investigate.

## Configure the AI gateway

1. As Manager open **AI gateway → Add provider**. Select OpenAI or Gemini. Enter a provider API key in the app and choose **Load models**, or type a model ID. Use a model that can return JSON through the chat completions interface. See [OpenAI chat completions](https://platform.openai.com/docs/api-reference/chat/create) and [Gemini compatibility](https://ai.google.dev/gemini-api/docs/openai).
2. Choose **Verify and save**. This makes a small live generation request that may incur charges. A failed test keeps the prior routing order. Up to five verified routes are supported. To use an approved compatible provider, set the HTTPS API base, including its version path, in `ERP_AI_BASE_URL` and restart the server. The base must use port 443.
3. The first route is primary. Add another for fallback. Promote a verified route, reorder backups or change a model. Test **Test primary** or **Test fallback** with fictional text. Explicit model tests send the test text to a provider even with automatic cloud processing off. **Test fallback** skips the primary.
4. In **Cloud processing**, opt in separately for manual documents and new synced emails. Both default to off. Up to the first 10,000 characters of extracted text, including PDF text, can go to any enabled route. Adding a route to an active chain makes it eligible immediately. Only use providers approved for the data.
   Manual cloud processing also covers OCR (one uploaded image or up to four scanned pages), follow-up rewrites and Copilot question classification. From **Mailbox → Analyse message**, the default view uses saved suggestions. Select **Cloud analysis → Analyse message** for a one-time review of that message. This leaves the original and automatic sync policy unchanged. Review quoted text and values before saving evidence.
5. **Route activity** shows the latest 40 attempts with model, status, time, latency and tokens when provided. Keys and message text are excluded. A failed route goes into cooldown. The gateway tries the next eligible model and retains local rules on failure. AI suggestions must cite a matching passage. Human review is still required.

## Operations and limits

- Run one application worker. Its background thread handles polling. Use separate, monitored job workers with durable checkpoints before scaling to multiple application instances.
- Live credentials and staged message bodies are encrypted. By default the key lives in `.private/merchtrack.key` or the Docker `keys` volume. Alternatively provide a stable Fernet key in `ERP_VAULT_KEY` before setup. Securely back up the key separately from the database. Losing it can make encrypted data unreadable.
- Sender, subject, file names and routing metadata are stored as ordinary database fields. Once linked, extracted evidence is also stored in the order database. Restrict database, backup and filesystem access. Do not share the working directory or copy the live database into a portfolio.
- This is a single-workspace pilot. Set up individual employee accounts, authenticator login and buyer permissions as described in [Operations](OPERATIONS.md). Before handling confidential company data, configure HTTPS, attachment isolation, retention controls, backups and a tested restore procedure. Use HTTPS-only cookies and a managed secret store for deployment. Test against a dedicated mailbox before allowing real order data.

## Further improvements

| Priority | Feature | What success looks like |
|---|---|---|
| 1 | T&A scheduling | Extend the current calendar with factory holidays, working days and dependent lead times. |
| 2 | Costing and margin | Combine bill of materials, consumption, wastage, sewing, packaging, freight and exchange rates. Show margin before and after a buyer price change. Flag missing costs. |
| 3 | Supplier scorecard | Show on-time, in-full deliveries, rejection rate and sample lead time per supplier. Make each metric traceable to its orders. |
| 4 | Quality inspections and corrective actions | Capture defects by batch, inspection outcome, photos, owner and deadline. Require a passed reinspection before releasing a blocked shipment. |
| 5 | Buyer and factory portals | Restrict every external user to assigned orders. Give them a controlled upload and approval workflow with an audit trail. |


For an interview demo, open the T&A calendar. Show an overdue sample, its effect on a shipment and the person who must act today. Track how many risks were found before the promised delivery date.
