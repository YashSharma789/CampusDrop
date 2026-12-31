# Standalone deployment

CampusDrop serves one institution per installation. Use a private PostgreSQL database for each institution and HTTPS for every hosted client. The website and Expo app use the same API. The sample account switcher is for the private demo only.

## Dev Duel deployment

The [live website](https://campusdrop-3an8.onrender.com/) runs on the Render service **CampusDrop**. Use this origin for the submission, the Expo client and sign-in tests. The service named `campusdrop-portal` is a separate deployment. The name in `render.yaml` is for provisioning and does not select the live server.

1. Check [service health](https://campusdrop-3an8.onrender.com/health) and confirm the application returns `{"ok":true}`. This verifies database connectivity only.
2. Verify sign-in with an issued test account on the same website. If a reset succeeds but login fails, check the browser hostname and confirm the operator and web service use the same PostgreSQL database before resetting again.
3. Before recording, test a pickup and a revoked pass with synthetic data. Keep credentials, connection strings and usable QR codes out of the recording.

## Local PostgreSQL with Docker Compose

Set PG_PASSWORD in your terminal to a long random alphanumeric value for the local database. Compose embeds it in a URL. Do not commit it. Run these commands from the extracted folder.

~~~sh
docker compose up --build -d
docker compose exec web python manage.py admin ADMIN1 "Desk Administrator"
~~~

Wait for startup before the second command. Enter a unique password twice when prompted. Sign in at http://127.0.0.1:8000 with ADMIN1. Under Accounts, add a security guard and two students. Use synthetic data. Stop with docker compose down to retain the database volume.

## Hosting

1. Provision PostgreSQL in the same region as the web server when possible. Use a private connection or a provider-approved TLS URL and a dedicated database user. Keep the URL and passwords in hosting secrets.
2. Deploy this folder as the repository root. Dockerfile starts serve.py. Leave any Docker command override blank. The included render.yaml targets a free web service with manual deployment. Check plan limits before a pilot. Sleep can delay scheduled notifications.
3. Set the environment variables below. For a fresh empty database the application creates its schema on startup. Run one web instance and one worker to avoid duplicate schedulers. Keep streaming enabled at the reverse proxy.
4. Check /health for {"ok":true}. A setup notice or awaiting_database means storage is missing. Confirm /api/config returns an empty accounts list. Sign in as ADMIN with the initial password, then remove INITIAL_ADMIN_PASSWORD from the host and redeploy. Sign in again to verify persistence. A web host without a shell can use this bootstrap option.
5. Verify student activation, password recovery, held parcels, friend pickup and pass reuse with synthetic records before inviting users. Configure campus-approved contact, privacy, backup and incident procedures. Keep request bodies and authorization headers out of logs. Check kiosk sign-out, browser camera permissions and real phone scanning.

| Variable | Purpose |
| --- | --- |
| CAMPUS_MODE | Set campus on hosted systems. |
| DATABASE_URL | PostgreSQL URI, including percent-encoded credentials. Required for the container. |
| INITIAL_ADMIN_PASSWORD | One-time secret for ADMIN on a new database. Use a random password of 12–128 characters. Ignored when an admin already exists. |
| CAMPUS_NAME | Display name for this installation. |
| CAMPUS_SCHEMA_READY | Set true only after applying the schema and mode row separately. |
| CAMPUS_DB | Local SQLite path when DATABASE_URL is absent. Keep demo and campus files separate. |
| SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM | Optional STARTTLS email settings. Default port 587. Leave unset to use the in-app activity feed alone. |

The application reads real environment variables. It does not load a dotenv file. A manually managed server can run python -m uvicorn app:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log behind an HTTPS proxy.

## Existing installations

Back up and test on an isolated copy first. Switching database providers requires a real data transfer. Changing the connection URL alone starts the app against the new database. Use a PostgreSQL backup and restore for PostgreSQL transfers. The supplied migrate.py is only for a stopped v2 SQLite source and empty PostgreSQL destination with matching CAMPUS_MODE. Run python migrate.py campus-v2.db before starting the destination. Reissue active passes, codes and delegations afterwards.

Review all existing student IDs and privileged roles against the campus roster, particularly accounts created under open registration. Existing roles and passwords are retained. Disable unauthorized identities, review their activity and invalidate old sessions before allowing traffic. An earlier externally authenticated account with no local password must be enrolled again. From a trusted operator terminal with the correct database environment, run python manage.py reset ADMIN to set an existing administrator's local password. This command only affects the named enabled account and revokes its sessions and QR passes. Existing passwords are not automatically strengthened. Verify ownership before resetting any account.

Remove outdated provider variables from the target environment. When replacing an older checkout, remove static/push-worker.js and use the new mobile lockfile. No external authentication provider is required.

For least privilege, an operator can first initialize the private campusdrop schema using schema.sql with AUTO_ID replaced by SERIAL, set search_path to campusdrop before executing it and insert (1,'campus') into instance. Give the runtime login schema and sequence usage, read access, insert-only writes to audit_logs, events and collections, insert/update permission on users, pickup_points, parcels, delegations, pickup_tokens, overrides, disputes and notifications, plus insert/update/delete on login_limits, sessions, queue_entries, reservations and expected_parcels. Set CAMPUS_SCHEMA_READY=true. Keep schema changes with the database administrator.

## Notifications and testing

The bell and live dashboard work without email. Optional SMTP sends generic update messages for events less than one day old, with up to five attempts. Configure a provider that supports your host's outbound network. Test with an inbox you control. Sending is best effort. The in-app record remains available.

Run python -m unittest -v with the project interpreter. To exercise PostgreSQL, set PG_TEST_URL to a disposable database before running the suite and python pg_migration_check.py. These tests create isolated schemas. Discard the test database afterwards. For browser checks, install Playwright in the same environment, run python -m playwright install chromium and python browser_check.py.

For pre-provisioned databases, apply the login_limits table and index from schema.sql and grant the application read and write access before upgrading. Standard startup creates them automatically.
