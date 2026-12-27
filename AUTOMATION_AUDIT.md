# MerchPilot automation audit

| Area | Workflow | Shared state and controls |
| --- | --- | --- |
| Mailbox | Connect, scan, search, classify and review | One mailbox operation runs at a time across workers. Pending evidence is matched against current orders and retained partner contacts. Linked orders and inquiries are accessible from the message. |
| AI assistant | Analyse text or a mailbox record and stage evidence for review | Local analysis is the interface default. Explicit cloud analysis requires full access and the document-processing policy. The evidence editor uses the original message and the current order revision. |
| Report automation | Schedule daily and weekly snapshots and review delivery | Reports use workspace orders, milestones and data exceptions. The scheduler generates one draft per slot. Follow-up drafts use the order revision to prevent duplicate or stale sends. An uncertain delivery requires a recorded reconciliation. |
| AI gateway | Manage provider priority, run tests and inspect route usage | Workspace policy caps provider attempts per request and optionally over a rolling 24-hour period. The same routing policy applies to authorised cloud analyses and sandbox requests. Provider health checks have separate usage. |
| Security | View and revoke active sessions | Session revocation takes effect across backend instances. Access checks continue to use the workspace role and buyer scope. Operational actions and session revocations appear in the audit trail. |

The report clock uses Asia/Dhaka. Keep Gmail OAuth, SMTP and AI provider credentials in the deployment's server-side configuration. Scheduled reports produce drafts for manager approval. Review the recipient and workbook before delivery.

Deploying database-backed sessions requires users with older sessions to sign in again. The backend creates the session and job lease tables at startup.
