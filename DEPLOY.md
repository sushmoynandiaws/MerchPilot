# MerchPilot deployment

The frontend project is arise-59e8/merchpilot. Its public entry point is https://merchpilot-ashen.vercel.app/. The database is merchpilot in Neon project my-neon-project-merchpilot (Singapore). The database includes protected access and may contain audit events from validation. Business tables started empty. No live Oracle VM has been provisioned.

## Oracle backend

1. Create the Oracle Cloud account and select a home region with Always Free capacity. Prefer Singapore for the existing database. Choose an Always Free eligible Ubuntu VM and disk within the account's free allocation. Do not upgrade the plan automatically. Keep the SSH private key on your PC. Restrict SSH to administrators and allow web traffic on TCP 80 and 443. The API container port and PostgreSQL do not need any inbound VM rules.
2. Install Docker Engine and the Compose plugin on the VM. Point a DNS hostname you control at the VM. Verify the SSH host key. Extract MerchPilot-api.zip into a private deployment folder. Create a .private directory with mode 700. Transfer only .private/oracle.env from the local PC using SSH to that directory. Set the remote file mode to 600. Never copy the login files or local databases to the VM.
3. In the deployment folder, put API_HOST=your.actual.hostname in .env, using the bare domain without https or a trailing slash. Run the following on the VM.

```sh
docker compose -f oracle-compose.yaml config --quiet
docker compose -f oracle-compose.yaml up -d --build
docker compose -f oracle-compose.yaml ps
```

Check https://your.actual.hostname/api/health and /api/session. Expect ok true, demo false and role null. Do not proceed if certificate validation fails. The configuration uses Caddy for HTTPS, a single FastAPI process, secure session cookies and Neon pooled TLS. Keep the vault key stable. Run only one scheduler. ERP_RUN_JOBS defaults to 0 in the supplied environment to avoid continuous database activity. To enable background mailbox and report schedules set it to 1 on the VM and recreate the API container. Monitor Neon usage when polling is on.

## Automatic deployment

Vercel is connected directly to [sushmoynandiaws/MerchPilot](https://github.com/sushmoynandiaws/MerchPilot). A push to main triggers a production build. Use a Git identity with deployment access to arise-59e8/merchpilot. A push can succeed on GitHub while Vercel blocks an unauthorized commit author. Check the Vercel status on the commit and compare it with the active production deployment. No GitHub Actions workflow or static Vercel token is required.

## Connect the frontend

The Vercel project uses the repository root. Keep the production branch set to `main` in Vercel. The checked-in vercel.json runs npm ci, builds the Vite app and packages the public frontend with Python 3. Only web-release is published. Do not commit that directory, Vercel credentials, database URLs or keys. Check the commit SHA in Vercel Deployments after pushing.

Sign-in is intentionally disabled until the Oracle HTTPS endpoint is verified. When it is ready, add the following top-level property to the root vercel.json, replacing the example hostname, then push to main.

```json
"rewrites": [{"source": "/api/:path*", "destination": "https://your.actual.hostname/api/:path*"}]
```

The packaging script reads this route to enable login on Vercel. Verify /api/session on Vercel, sign in at /?login, check empty orders, verify the portal at /?portal, and sign out. Use /about/ for the public introduction. If you change the Vercel domain also update ERP_PUBLIC_ORIGIN and ERP_HOSTS. Register the exact Vercel /api/google/callback URL with Google if using Gmail.

## Access and recovery

The installed local copy uses SQLite with the training records removed. Its backup is .private/pre-cleanup.db. The local and Neon workspaces use separate credentials in .private/local-login.txt and .private/cloud-login.txt respectively. Leave Employee login blank, select the role and supply that role's password. Store them in a password manager. Do not commit or upload these files. Configure named accounts and two-factor authentication before processing real client data. Preserve the .private directory securely, especially the vault key.

For a clean checkout without any provisioned credentials, use python tenants.py create company-slug and then python tenants.py serve company-slug. The existing Windows installation already has credentials. The training tour and automated test fixtures do not seed the protected database. Tests must use disposable SQLite databases. Never point tests or reset scripts at Neon.
