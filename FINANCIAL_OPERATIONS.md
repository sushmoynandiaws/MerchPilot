# Financial operations

Open **Commercial & Finance → General ledger → FX, tax & bank feeds**. The BI dashboard links to the same records. Procurement includes supplier credit notes and displays the credited amount beside the original bill balance.

## FX

Managers record the rate as reporting-currency units per one transaction-currency unit, with an effective date and source reference. The converted account balances use the most recent effective rate on each posting date. The report lists missing dates and withholds incomplete totals. BI uses BDT as its reporting currency. The FX exchange form records actual amounts sold and bought against bank and FX clearing in the two currencies. The native-currency trial balance remains separately balanced. This is a management translation report with clearing balances. Automatic month-end revaluation and realized FX gain classification require separate policy and account treatment.

## Tax

Managers enter effective tax codes, rates and rounding precision. Select an eligible code on a commercial invoice or receipt-matched supplier bill. Amounts are tax exclusive. The invoice total, open balances and tax accounts use its saved code and amount. The filing worksheet groups posted output and recoverable input tax by code, period and currency. Export it for review and submission through the relevant authority portal. Record the actual acknowledgment reference after submitting. That action snapshots the worksheet, prevents backdating affected tax postings into the filed period and transfers net tax to the filed settlement account. Reviewers record remittance against that filing.

Tax authority submission, filing format mapping, local eligibility rules and refunds require a jurisdiction-specific integration and review. The worksheet is a transaction extract. It does not decide tax eligibility.

## Bank feeds

Use statement CSV with headers `transaction_id,date,amount,description`. Description is optional. Amount is signed with inflows positive. Dates use ISO format. Imports are idempotent for bank name, currency and transaction ID. Each line can be matched once to a ledger bank movement with the same currency and amount within seven days. Imports and matches do not post money or initiate payments.

An operator may configure read-only statement connections through the server environment variable `MERCH_BANK_FEEDS`. It maps a bank label to `url`, `currency` and `token`. Use a trusted HTTPS statement gateway. The integration issues a GET with a Bearer token and expects a JSON array of up to 500 rows using the CSV field names. The UI lists configured labels and supports on-demand sync. A live connection needs an authorized statement endpoint and a read-only credential.

## Supplier credits and dispatch cost

A reviewer can apply a price allowance credit to the outstanding supplier bill. The credit reduces the payable, reverses the corresponding recoverable tax and posts the net amount to supplier purchase credits. The lot and its receipt valuation remain traceable at original cost. Quantity returns to a supplier and refunds against paid bills use a separate workflow.

Dispatch posts a proportional share of the order line's remaining tracked material WIP to COGS by currency, using the new units dispatched divided by the units remaining before dispatch. The final shipment clears the order's remaining tracked material WIP. The journal and shipment post in one transaction. Prior shipments and manual cost journals are retained. The automatic calculation covers linked material issues and returns and does not allocate payroll or factory overhead. Reconcile prior manual WIP reclassifications before using the automatic workflow on those orders.
