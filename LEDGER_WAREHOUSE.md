# General ledger and warehouse

## Where to work

- Open **Commercial & Finance → General ledger** for the chart of accounts, account journal, trial balance, profit and loss, balance sheet and CSV exports. The start date filters journal movements and period profit. The as-of date controls closing balances.
- Use **Procurement** to register warehouse bins, receive a supplier lot into a bin, reserve stock against an order BOM, issue or release a reservation, return unused material against the original issue, transfer unreserved stock and post count adjustments. The same page records receipt-matched supplier bills and payments.
- Open **BOM** on an order line for available stock by material, lot and bin. **BI Dashboard** compares inventory in the books with the warehouse valuation by currency. Order Finance shows supplier bills for receipts on the selected line.

## Posting rules

| Source | Debit | Credit |
| --- | --- | --- |
| Buyer or commission invoice | Receivable | Sales or commission income |
| Factory or expense invoice | Factory or operating expense | Commercial payable |
| Collection or payment | Bank or cash on collection, payable on payment | Receivable on collection, bank or cash on payment |
| Goods receipt | Raw materials inventory | Goods received not invoiced |
| Supplier bill matched to a receipt | Goods received not invoiced | Materials supplier payable |
| Supplier payment | Materials supplier payable | Bank or cash |
| Material issue | Work in progress | Raw materials inventory |
| Return of issued material | Raw materials inventory | Work in progress |
| Stock count change | Inventory for an increase, adjustment expense for a decrease | Adjustment expense for an increase, inventory for a decrease |

Transfers, reservations and PO commitments do not change the books. Receipt cost is the PO unit price, and issue valuation follows the exact lots allocated to the reservation. The system keeps the currency and decimal precision of the source. Reviewers can post balanced manual journals, reverse an original manual journal, reverse a commercial settlement, or void a commercial invoice after its settlements are reversed. Control accounts are posted by their source registers. Managers close all posting dates through a selected day. A later correction posts in an open period.

Existing receipts without a bin appear under **MAIN/RECEIVING**. Existing reservations are replayed in historical receipt order. For new allocations, select a lot and bin explicitly or use the default earliest-expiry-first selection. Expired quantities remain in valuation and are excluded from available stock. Count adjustments and supplier bills or payments require reviewer access.

## Scope

These are transaction-currency books. Currency translation, tax filing, bank feeds, supplier credit notes and automatic conversion of work in progress to cost of sales are outside this implementation. Use a reviewed manual journal for WIP reclassification. Company-wide books and stock are accessible to full-workspace accounts. Very large histories will need performance benchmarking because reports replay their source records.
