# CampusDrop setup and deployment

For a local showcase, follow README.md. The Windows launcher always starts a demo on loopback. Everyone with demo access can switch roles. Use synthetic data and keep that server private.

## Choose a configuration

| Use | Identity | Storage |
| --- | --- | --- |
| Local demo | Sample accounts | demo-v2.db |
| Private local test | IDs and passwords set by an administrator | campus-v2.db |
| Docker Compose | IDs and passwords set by an administrator | PostgreSQL volume |
| Hosted pilot | Approved accounts with verified Supabase email and password | PostgreSQL, including Supabase Postgres |

The server reads environment variables at startup. Set them in the shell or hosting provider. Python does not load a .env file automatically. Run one app process with one worker because its scheduler runs in the application. It checks for due work every 15 seconds and catches up on startup. A sleeping host will delay notifications. A collection request checks its own deadline even if a job has yet to run.

| Variable | Meaning |
| --- | --- |
| CAMPUS_MODE | Set to campus for every non-demo instance. |
| CAMPUS_DB | Optional SQLite file path. Keep demo and campus databases separate. |
| DATABASE_URL | PostgreSQL URI. Takes precedence over CAMPUS_DB. Set CAMPUS_MODE explicitly. |
| SUPABASE_URL | Supabase project URL for verified email and password authentication. Leave unset for local passwords. |
| SUPABASE_PUBLISHABLE_KEY | Required alongside SUPABASE_URL. Use the project's publishable key. |
| ADMIN_EMAIL | First verified Supabase administrator's email, provisioned on startup only when no admin exists. |
| FCM_ACCOUNT_JSON | Optional service account JSON string kept exclusively on the server. |
| FCM_WEB_JSON | Optional Firebase web configuration JSON string with a public vapidKey. |
| PORT | Container HTTP port. Default is 8000. |

## Docker Compose with local passwords

From the extracted folder containing compose.yaml, set PG_PASSWORD in the shell to a fresh, long random alphanumeric password. Compose interpolates it into a PostgreSQL URL. Use a password manager or a private shell environment and keep it out of version control.

~~~sh
docker compose up --build -d
docker compose exec web python manage.py admin ADMIN1 "Desk Admin"
~~~

Wait for the web service to become ready before running manage.py. Enter a unique password of at least 12 characters twice. Open http://127.0.0.1:8000 and sign in as ADMIN1. Use Accounts to create two students and a guard, then sign in as the guard to register a parcel. The container includes English Tesseract for optional label reading. Use `docker compose down` to stop services and keep the database volume.

## Hosted setup with Supabase and Render

1. Create a private PostgreSQL database and a dedicated database user. It needs rights to create the campusdrop schema and its objects, or ownership of a precreated campusdrop schema. Keep this schema outside any public data API. Use the provider's TLS connection URI, URL-encoding special characters in the password. The same project can supply Supabase Auth and PostgreSQL.
2. Enable email and password sign-in with verification in Supabase. Create the initial administrator in Auth and confirm that the account controls its email. Use a trusted administrator's verified address for ADMIN_EMAIL. Use a fresh database for this setup.
3. Point a Render Blueprint at a repository whose root contains this folder's contents, including Dockerfile and render.yaml. Supply the four prompted values for the database, Supabase URL, publishable key and admin email. The template specifies one free web service and manual deployments. Select always-on hosting if reminders must run on schedule. No hosted service or credentials are bundled.
4. Check /health over HTTPS. On /api/config, accounts should be empty and supabase true. Sign in with the verified admin email. Provision matching student and security emails in Accounts and in Supabase Auth. Only enabled users with matching verified addresses can sign in. Creating a CampusDrop account does not send an Auth invitation. This setup uses email and password without institutional SSO. Remove ADMIN_EMAIL from the runtime configuration once bootstrapped.
5. Confirm that real account suspension, recovery and email changes follow campus policy. Sessions last up to eight hours. Disable a departed user's local account promptly. Test using synthetic records before any pilot.

For another hosting provider, build Dockerfile with the same variables. Keep HTTPS and streaming responses enabled at the reverse proxy. The container requires DATABASE_URL. For a manual deployment, run `python -m uvicorn app:app --host 0.0.0.0 --port 8000 --workers 1` behind the proxy with campus mode configured.

## Optional notifications

In-app activity and the bell work without third-party credentials. To enable web push, configure Firebase Cloud Messaging HTTP v1 and its web push key pair. Store the service account JSON in the host's secret store as FCM_ACCOUNT_JSON. Set FCM_WEB_JSON to the web app's public configuration with apiKey, projectId, messagingSenderId, appId and the public vapidKey. The browser can read these fields. Keep the private VAPID key and service credentials out of the web config.

Restart and opt in through the account menu on an HTTPS origin. The browser loads the Firebase modules from www.gstatic.com on opt-in. Test a student arrival from a different browser and check delivery with the app in the background. Messages use generic text. The server retries failed deliveries up to five total attempts. Delivery is best effort. In-app records remain authoritative. SMS and email delivery are outside this build.

## Storage and migration

Older demo.db and campus.db files remain untouched. This release starts new v2 databases. There is no automatic v1 import. Keep older data backed up separately.

To move an existing **v2** SQLite instance to an empty PostgreSQL destination, stop all writers, back up the source and destination, and set DATABASE_URL and the matching CAMPUS_MODE in a private terminal. Before starting the new server, run `python migrate.py campus-v2.db` with the project environment. Use the actual source path. A populated destination is refused. The copy keeps users, parcels, history, disputes and reservations. It ends active authorizations, cancels pending approvals, revokes active passes and suppresses old unsent pushes. Sessions, device registrations and walk-in check-ins are omitted. Sign in again and renew access. Check record counts, sign-in and a test registration before switching traffic. Retain the stopped source for rollback. Keep the same authentication method during migration.

## Repeatable verification

- Run `python -m unittest -v` in the project environment. To exercise PostgreSQL, set PG_TEST_URL to a disposable database URI before running the suite and then run `python pg_migration_check.py`. The checks create unique schemas. Discard the isolated database afterwards.
- For optional browser tests, install Playwright in the same Python environment with `python -m pip install playwright` and `python -m playwright install chromium`. Run `python browser_check.py`. This starts temporary demo servers and uses synthetic data. CHROMIUM_PATH can specify an existing Chromium executable.
- Test physical camera scanning on the actual guard device. Run one concurrent collection attempt, a revoked authorization, a disputed parcel, an expired approval and a return before opening a desk. Confirm the collector's physical ID and tracking label for every handoff. Stop if the network is unavailable.
- Before accepting real records, obtain campus approval, review account provisioning and data retention, restrict database and log access, test backups and restores, configure perimeter rate and upload limits, and arrange monitoring and incident response. Check campus policy for COD, lost IDs and courier returns. Review security and load limits before scaling. Run cloud sign-in and push tests with your actual provider configuration.

## University configuration and Google sign-in

Use one hostname, backend, private database and Supabase Auth project per institution. Each installation has its own approved users and pickup locations. Do not share an installation across unrelated institutions. Set CAMPUS_NAME to the institution's display name. Optionally set CAMPUS_DOMAINS to an exact comma-separated allowlist such as example.edu,students.example.edu. Include the administrator's domain. If omitted, verified emails still need an enabled local account.

For Google, create an OAuth web client in Google Cloud, using the callback shown by Supabase Auth for Google. Enable Google in Supabase Auth with that client ID and secret. Keep the secret in Supabase. Set the site's HTTPS origin as the Site URL. Add the exact website URL ending in / and campusdrop://auth to allowed redirects. Set GOOGLE_LOGIN=true on the server and restart. Both email/password and Google use verified email matching. Provision an enabled CampusDrop account for each verified address. Test a first-time Google identity and a rejected address before rollout.

The web and native clients generate a random PKCE verifier for each attempt. Supabase returns a short-lived authorization code. Only the server exchanges it with the verifier and issues the CampusDrop session. Keep query strings out of access logs. Use a campus-specific native scheme and application ID before distributing multiple independent campus builds. Update both the app configuration and the redirect in App.js together.

## Pre-provisioned PostgreSQL

Set CAMPUS_SCHEMA_READY=true only after installing schema.sql (replace AUTO_ID with SERIAL in PostgreSQL) in the private campusdrop schema and inserting the campus mode row in instance. This skips DDL at startup and checks the mode before writing. Use a dedicated database login with schema USAGE, SELECT on instance, data access on application tables and sequence USAGE. Keep schema ownership and migrations separate. Leave this variable unset for a new local database.
