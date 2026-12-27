# Management audit

| Area | Gap verified | Workflow added |
| --- | --- | --- |
| Data quality | A line was flagged without the owner, due date or link to its source. | Show approval, evidence, conflict, duplicate and partner-master checks. Show the owner, due date and next action where available. Open the exact evidence, order line, or partner. Export the same current checks as a report. |
| Reports | Monitoring snapshots were used for work that needed actual-period movements. | Keep the monitoring snapshot. Add daily production changes, current exceptions and a milestone date window. Filter by buyer, factory and owner, open the source order line, and export CSV, PDF or XLSX. |
| Partners | Only creation was supported. Names with different casing could be added twice. | Add contact details, display name, code, country, active status and revision history. Existing records keep the original partner name as their reference. New commitments validate active partners. |
| Excel import | A checked workbook could be out of date at commit and successful uploads had no batch register. | Recheck the submitted workbook and classifications at commit. Link successful batches and matched rows to ERP orders. Support all-or-nothing validation or importing only complete, valid new POs. |

Production movements use the existing recorded event day in Asia/Dhaka, consistent with the workspace production chart. Monitoring combines current order values with activity in the selected window. Data exceptions are live. A milestone report uses milestone due dates. An export from the UI checks that its report preview still reflects the same data before creating the file.

Archive keeps historical orders, evidence, and partner access to existing work. To revoke external access, deactivate the account in Partner Portals. Reopening the partner does not provision new portal accounts. Partner display names and codes aid search, while the existing order and buyer-assignment keys remain stable.

Excel imports create new purchase orders. A workbook row that refers to an existing order is compared with ERP evidence. Differences go to the exceptions workbook for review. The import screen links to completed batches and the orders created from them.

Tested against isolated data. Load benchmarking with a large order history, partner-merge migrations, and an external master-data integration are outside this release.
