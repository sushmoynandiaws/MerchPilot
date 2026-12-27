# Partner merge

Open **Partners → Details → Merge duplicate** on the record you want to consolidate. Select the partner to keep, enter a reason and review the linked-order count. A full-workspace reviewer or manager can confirm. Buyer-to-buyer and factory-to-factory merges are supported. A buyer merge stops if both sides use the same PO reference.

The source becomes a searchable alias. The retained partner groups orders in Orders and Reports. Reports also identify the recorded partner name. PO IDs, invoice party names, existing external access and evidence references remain tied to the original record. Both partner histories show the merge event.

Excel recognizes either name when comparing a workbook with an existing PO. New workbook POs use the active retained partner and require the appropriate buyer assignment. Review the workbook again if a merge changes its preview. Partner merge is an explicit operation. Review the retained record and the PO conflicts before confirming.

## Repeat the load test

Run `python load_partner_merge.py --orders 10000 --workers 8` using the project's Python environment. The script creates a temporary SQLite database with two lines and two production events per PO. It runs twelve movement reports and twelve 1,000-row Excel previews before the merge and repeats both workloads after it. It checks order IDs, line links, the merge count, and the resulting workspace snapshot. It prints p50, p95, maximum response time, and the workspace response size. The sample is synthetic and local.
