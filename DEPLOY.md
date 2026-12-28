# MerchPilot deployment

The frontend project is arise-59e8/merchpilot. Its public entry point is https://merchpilot-ashen.vercel.app/. The database is merchpilot in Neon project my-neon-project-merchpilot (Singapore). The database includes protected access and may contain audit events from validation. Business tables started empty. No live Oracle VM has been provisioned.

## Live backend on Neon Free

The production API runs as the Python 3.14 Function merchapi on the main branch in Singapore. Vercel proxies only /api paths. The native scheduler posts to /internal/scheduled and is authenticated using the Neon trigger header and matching event. There is no VM. Never run a second scheduler on this database.

To release a backend update with the Neon CLI 9.20 or later, run `python deploy/neon/publish.py .private/neon.env` from the repository root. The environment file must contain the original ERP_VAULT_KEY and SESSION_SECRET only. The database and S3 credentials are injected by Neon. Keep the secrets out of Git. The publish script stages an allowlist in a temporary sibling directory and disables environment pull. For dependency changes update deploy/neon/pyproject.toml and run `uv lock --project deploy/neon`.

PDF and JPEG evidence from merchandising records and portal submissions uses the private merchpilot-files bucket. Authorized viewers receive links valid for 30 minutes. Refresh the record for a new link and keep signed links private. The manager-only POST /api/storage/check verifies access with a temporary random object. Source email and extracted text remain in Postgres.

As Manager open Mailbox and choose Connect mailbox. Use a dedicated Gmail label named MerchPilot and a Google app password. The first sync reads up to 20 recent messages. An optional checkbox allows Gmail delivery. The manager must approve each draft and send it separately. No messages are sent by the schedule. Daily and weekly reports are opt-in. The trigger checks at :00 and :30 each hour. Avoid constant polling and monitor the free quotas. The Vercel Hobby deployment is intended for personal non-commercial demonstration.

## Automatic deployment

Every push to main starts [Test and deploy MerchPilot](https://github.com/sushmoynandiaws/MerchPilot/actions/workflows/neon.yml). The backend and Playwright jobs run in parallel against disposable SQLite workspaces. Both must pass before GitHub Actions can publish merchapi to Neon. The Neon job checks that the commit is still the main tip before publishing and verifies the release header and protected session through Vercel.

The GitHub Actions repository secret MERCHPILOT_NEON_API_KEY is a Neon API key scoped to this project. Keep ERP_VAULT_KEY and SESSION_SECRET in Neon. The workflow checks for those secret names before publishing. Restrict write access to trusted contributors who may change deployment code. For a retry, select Run workflow on the latest main revision. To roll back, revert the change and push the revert to main. A manual release with the private file above is reserved for provisioning or recovery.

Vercel remains connected directly to [sushmoynandiaws/MerchPilot](https://github.com/sushmoynandiaws/MerchPilot). Its production Deployment Checks require the GitHub jobs named `MerchPilot backend tests` and `MerchPilot browser tests` on the same commit. Keep those names aligned if changing the workflow. Vercel can build while tests run, but assigns the live domain only after both pass. Use a Git identity with deployment access to arise-59e8/merchpilot and verify the active release in Vercel Deployments. The Git integration handles the frontend deployment credentials.

## Connect the frontend

The Vercel project uses the repository root. Keep the production branch set to `main` in Vercel. The checked-in vercel.json runs npm ci, builds the Vite app and packages the public frontend with Python 3. Only web-release is published. Do not commit that directory, Vercel credentials, database URLs or keys. Check the commit SHA in Vercel Deployments after pushing.

The HTTPS destination in vercel.json points to the Neon Function. After a deployment, check /api/health and /api/session, sign in at /?login and sign out. Check /?portal and /about/. If the Vercel domain changes, update the trusted domain in deploy/neon/cloud.py and redeploy the API.

## Access and recovery

### Backup and restore rehearsal

Use the SQLite backup command for local workspaces. It takes an online snapshot, restores a disposable copy, and checks that copy before keeping the snapshot.

```powershell
.\.venv\Scripts\python.exe backup_workspace.py --source merchtrack.db
.\.venv\Scripts\python.exe backup_workspace.py --verify .private/backups/<snapshot>.db
```

Schedule the first command in your host scheduler if the workspace needs regular snapshots. Use a private destination with restricted access and retain the vault key separately. For Neon, use the project's recovery facilities and test recovery in a separate branch. The local command covers SQLite data, so object attachments and vault credentials need their own recovery procedure. Use **Security → Operations** to check the scheduler heartbeat, mailbox and uncertain deliveries.

The installed local copy uses SQLite with the training records removed. Its backup is .private/pre-cleanup.db. The local and Neon workspaces use separate credentials in .private/local-login.txt and .private/cloud-login.txt respectively. Leave Employee login blank, select the role and supply that role's password. Store them in a password manager. Do not commit or upload these files. Configure named accounts and two-factor authentication before processing real client data. Preserve the .private directory securely, especially the vault key.

For a clean checkout without any provisioned credentials, use python tenants.py create company-slug and then python tenants.py serve company-slug. The existing Windows installation already has credentials. The training tour and automated test fixtures do not seed the protected database. Tests must use disposable SQLite databases. Never point tests or reset scripts at Neon.


## Hosted customer workspaces and billing

In the original hosted workspace, sign in as Manager and open **Company Workspace**.
Set the Standard plan price and bank transfer instructions before selling a plan.
Create an invite with the customer's company name, unique URL slug and billing
email. Share the one-time link privately. The customer chooses their Manager
password and can add named staff accounts in **Security**. Invites expire after
three days. Replacing an invite invalidates its previous link.

A new company starts with a 14-day trial. Its Manager can request a Standard
invoice for 30 days, download it and submit a bank transaction reference.
The original workspace Manager verifies the actual deposit and records the
decision. Confirmation extends access once, starting from the later of the
current expiry date or the confirmation date in Dhaka. After expiry, the company
Manager can still sign in to pay and restore access. Collection is by external
bank transfer. No recurring charge is created.

Hosted ERP data is kept in individual PostgreSQL schemas. Files use
company-specific object prefixes and company URLs have independent sessions.
The platform subscription register stores company metadata and invoice history
separately from ERP records. Customers configure their own mailboxes and AI
provider keys. Shared SMTP, carrier and bank feed credentials apply to the
original workspace.

Set `MERCH_COMPANY_DIR` to a private writable directory to test onboarding
locally. Local test companies get separate SQLite files. The `tenants.py`
command still runs standalone workspaces independently of the billing console.
