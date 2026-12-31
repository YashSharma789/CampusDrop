# CampusDrop

**Dev Duel · Beyond the Group Chat**

[Open CampusDrop on Render](https://campusdrop-3an8.onrender.com/) · [Local setup](#local-setup) · [Two-minute walkthrough](#two-minute-demo) · [Architecture](#how-the-project-fits-together) · [Verification](#verification)

When a student is in class, a friend can collect a parcel without borrowing the student's password or delivery OTP. The student names a friend and sets a deadline. The friend accepts, then presents a single-use QR pass and a physical campus ID at the gate. The owner can revoke permission until the handoff is confirmed.

## Try the pickup workflow

| Environment | How to start |
| --- | --- |
| [Live deployment](https://campusdrop-3an8.onrender.com/) | Use an issued campus ID and password. First-time students need a one-time activation code from an administrator. |
| [Local demo](#local-setup) | Run the app with sample data and switch roles from the avatar menu. No activation code or external database is needed. |

### Reviewer access

For a live walkthrough, use the [CampusDrop sign-in page](https://campusdrop-3an8.onrender.com/) with test accounts supplied privately by the team. Use separate browser profiles for the parcel owner, the friend and the security desk. Keep administrator credentials private.

For a walkthrough without credentials, [start the local demo](#local-setup) and follow the [two-minute pickup scenario](#two-minute-demo). The sample IDs below work only in the local demo.

**Try revoking a pass after the guard scans it.** Follow the [walkthrough](#two-minute-demo) and pause before the guard confirms. Revoke the invitation as the owner, then return to the guard and confirm. The server checks permission again and rejects the handoff. A successful scan alone cannot release a parcel.

## Backend and data

CampusDrop runs its own Python backend on Render. FastAPI handles authentication, role checks, parcel intake and pickup authorization. SQLAlchemy Core and psycopg connect the API to Render PostgreSQL. The browser and Expo app use the same API. The default local demo uses SQLite.

## Stack and credits

The web client uses HTML, CSS and JavaScript. The API uses FastAPI, Uvicorn, SQLAlchemy Core, psycopg, APScheduler and Python qrcode. PostgreSQL supports concurrent desks. SQLite supports local demos. The mobile client uses React, React Native, Expo, react-native-svg, react-native-safe-area-context, expo-status-bar and base64-js. Tests use unittest, HTTPX and optional Playwright. Optional label extraction uses Tesseract OCR. Bundled font, icon and jsQR notices are in licenses/. See requirements.txt and mobile/package-lock.json for dependencies.

## AI assistance disclosure

OpenAI ChatGPT and Codex assisted with architecture, interface design, backend and mobile implementation, troubleshooting, automated tests and documentation.

## Recording arrivals

The gate confirms physical arrival. Staff record the name on the label, for example Amazon, Flipkart or the courier, and a unique tracking number. Unknown senders can be recorded as “Unknown”. CampusDrop has no shopping account access, delivery prediction, inbox reading or courier OTP requirement. Accept only parcels that the campus is permitted to hold and release.

## Why switch from a group chat?

A gate message can tell a student a parcel arrived. It cannot establish who currently has permission to collect it, withdraw a forwarded screenshot, or settle competing handoffs. CampusDrop ties every pickup to a parcel, a current collector and an accountable handoff. The guard can log an arrival even when the student never entered an order.

## Test password mode on Windows

Extract the ZIP to a writable folder. With Python 3.12 installed, double-click **Start-Campus-Accounts.bat**. On first launch choose a private password for **ADMIN**. Enter ADMIN and that password in the browser. This mode stores local accounts in campus-v2.db. Stop the server with Ctrl+C before switching to the separate sample demo launcher.

## Activate a campus account

Campus passwords accept 6–128 characters. Choose a longer unique passphrase when possible. Five incorrect passwords for the same campus ID trigger a two-minute lock. A successful login, verified password reset or 15 minutes without another failure clears a partial count.


1. Sign in as an administrator and open **Accounts → Add account**. Check the physical campus ID against the institution's records. Choose Student, enter the ID and name, and confirm the check. Use a verified contact address only with consent.
2. Give the one-time code directly to the verified student. The student selects **Activate account or reset password** on the website or app, enters the campus ID and code, and creates a password. The code expires in 15 minutes. Each student can keep up to ten open expected deliveries.
3. For lost passwords or expired codes, verify the ID again and use **Accounts → Reset**. This signs out the account and invalidates its unused QR passes. The new code is shown only once. Administrator recovery is described below.
4. Staff accounts require an administrator or operator. Only approved staff should receive staff passwords. Existing staff accounts from older versions require manual review.

For an unregistered recipient, security records an unknown recipient on hold. The administrator verifies the person, creates a student record, assigns the parcel and clears the hold. A student without a working phone can collect through the audited two-person approval flow. The guard must wait for confirmation. All handoffs require network access.

## Administrator access in campus mode

- **Add a backup admin.** Open Accounts → Add account, select admin, verify the person's campus ID and enter your own current password. Hand the one-time code directly to that person. They have 15 minutes to activate their account and choose a password.
- **Change your password.** Open the account menu → Change password. After you save, sign in again on each device.
- **Recover access.** A different signed-in administrator can verify your ID and use Accounts → Reset with their own password. The code replaces your password immediately. If no administrator can sign in, the database operator must run `python manage.py reset CAMPUS_ID` with the deployment's database connection configured. See [DEPLOY.md](DEPLOY.md).
- **Replace an administrator.** Verify the replacement can sign in before disabling the previous administrator from Accounts. Disabled accounts retain their audit history. You cannot disable yourself or issue your own reset code. If an activation code was cancelled by disabling an account, issue a fresh code after re-enabling it.

## Website and mobile app

Use the browser for all roles. The [native Expo app](mobile/README.md) gives students an Android and iOS client for expected deliveries, friend pickup and QR passes. Both use the same server. See [deployment instructions](DEPLOY.md) for campus names, local accounts and optional email alerts. Deploy separate instances for different universities.

## Interface shortcuts

- Move the pointer across the campus illustration or a parcel to see the light follow it. Hover a parcel to highlight its pickup point, or hover a desk to see matching parcels. Tab through the controls for the same location cues.
- Scrolling reveals panels and moves the campus illustration slightly. A thin line at the top shows scroll progress. Touch devices retain the tap actions. No essential control depends on hovering.

- Toggle the moon or sun beside the bell to switch between Majestic Blue and Midnight Blue. This choice stays in your browser. Animations follow the device’s reduced motion setting.
- Press / to search and Escape to clear the query. Change the status menu to show ready or delegated parcels.
- Click a parcel card or its Details button for queue check-in, reservations and reports. Select a pickup point for a desk-specific view.
- In demo mode, tap a friend's name to fill their ID. Check details before sending or go back to edit.
- The QR decoder loads from the local server when scanning or uploading a pass. The scanner and fonts are bundled locally.

## Local setup

### Windows

1. Install Python 3.12 with the Python launcher and pip. Extract the entire ZIP to a writable folder.
2. Double-click **Start-CampusDrop.bat**. Allow internet access for the first dependency install. Keep the terminal open. The browser should open at http://127.0.0.1:8000.
3. The dashboard opens as Yash. Use the avatar at the top right to switch roles. On a narrow screen, tap the initials.
4. Stop the server with Ctrl+C. To start over with sample data, stop the demo and rename demo-v2.db. The next launch creates a new sample database.

If using PowerShell manually, open it in the folder containing app.py and run these commands. No activation or execution policy change is needed.

~~~powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
~~~

### macOS and Linux

With Python 3.11+ and venv installed, use the following commands.

~~~sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
~~~

Visit http://127.0.0.1:8000. To use a different port run the venv's python with -m uvicorn app:app --port 8080. Do not open index.html directly.

## Two-minute demo

| Demo identity | ID | What to show |
| --- | --- | --- |
| Yash Sharma | ST101 | Owner of the Amazon and Flipkart parcels |
| Ananya Rao | ST102 | Friend who can accept a request |
| Arjun Kumar | ST103 | Unrelated student with no access to those passes |
| Ravi Das | SEC01 | Security desk |
| Mira Singh | ADM01 | Administrator |

1. As Yash, click **Authorize friend** on the Amazon card. Enter ST102, select 30 minutes, review the name and send. The timer starts when the invitation is sent. The owner's previous QR is invalid immediately.
2. Switch to Ananya. Open **Friend pickups**, accept and confirm. Open **Show QR**. Copy the code, or capture just the QR with its quiet margin. Close the dialog.
3. Switch to Ravi. Choose **Verify pickup** and paste the code or upload the QR. With a second display you can also scan the QR live. Confirm the name and campus ID are Ananya and ST102. Compare the physical ID and tracking number, tick the checkbox, then confirm the handoff.
4. Try the same code again to show that the desk rejects it. Switch to Yash and open **History** to see the collector. Click the bell to see activity.
5. For a revocation demo, repeat with Flipkart. Have Yash revoke after Ananya accepts but before the handoff. Ananya's pass stops working even if the desk already opened the verification screen.

For simultaneous views, open separate tabs and select a different account in each. Each tab keeps its own session. The dashboard listens for server events and periodically refreshes as a fallback. Dialogs generally defer updates until closed. All handoffs recheck authorization on the server.

## Register an expected parcel

1. As Yash, choose **Add expected parcel** on the dashboard. Enter Amazon. You can add a tracking ID such as AMZ-9012 and a delivery date now or later.
2. Use **Edit** to update the notice or **Cancel** to remove it. This only changes CampusDrop. The date is an estimate entered by the student.
3. As Ravi, open **Expected parcels** and search by name, student ID, store or tracking number. Select **Receive** when the parcel is physically present. Verify the recipient and tracking ID against the label, enter the desk and shelf and confirm registration.
4. Switch back to Yash. The arrival appears in My parcels and the notice disappears. Pickup and delegation are available only after clearance. Standard gate registration also clears a matching notice when both student ID and tracking ID match.

The new table is created on startup. To keep an existing v2 demo, stop the server and copy demo-v2.db into the extracted folder beside app.py before starting. Keep a backup of your original database.

## Other flows

- **Register** as security. Look up ST101 or a registered phone number. Enter a courier, a new tracking number such as CD483902, a point and a shelf. Confirm the student before saving. A duplicate tracking number is rejected.
- **Optional OCR** appears when the server can find Tesseract with English language data on PATH. Restart after installing. Use a clear cropped image with separate lines such as Amazon, Student ST101 and Tracking ID: AMZ471295. Check every field. This is heuristic extraction. Images go to the local server for processing and are not stored by the app. Manual entry works without OCR.
- **Queue** under Details lets the current collector check in for 30 minutes. Staff see checked-in parcels first. The time estimate assumes two minutes per parcel. **Reserve pickup time** gives owners optional 15-minute windows for the next 24 hours, five bookings per desk per slot. Reservations are advisory and separate from walk-ins.
- **No phone** on an eligible parcel lets Ravi request a handoff after inspecting a physical ID. Enter the current collector's ID and reason. Switch to Mira and open **Review queue** to approve or reject. Switch back to Ravi, recheck the ID and confirm. The request expires ten minutes after creation or earlier if authorization ends. Approval alone leaves the parcel at the desk.
- **Issues** under Details lets an owner report a problem. A report on an open parcel suspends collection and cancels existing passes. Admin records a resolution in Issues and separately clears the hold after verification.
- **Unclaimed parcels** generate an in-app reminder at 24 hours. At 48 hours the server suspends pickup and cancels authorization. Try the seeded Blue Dart record in the admin review queue. After checking the facts, extend pickup by 48 hours or record a completed return to the courier.
- **Routine holds** for a known student can be cleared by security or an administrator. In the parcel register choose **Clear for pickup**, enter the reason, verify the recipient and restrictions, then select **Release hold**. The action is audited and opens a 48-hour pickup window. Unknown or reassigned recipients, disputes and expired holds require administrator review.
- **Unmatched or restricted parcels** can be logged on hold. Admin can correct the recipient and clear pickup once the physical label and any restrictions are checked. The app does not take payments.
- **Administration** includes an audit log, account creation and suspension, pickup locations and directions. The illustration is schematic.
- **Pass rules** allow one delegate at a time for 15, 30, 60 or 120 minutes. While an invitation is pending, neither student can collect. A decline, revocation or timeout restores owner access if the parcel remains ready. The friend can generate a pass only after acceptance. Each new pass replaces the previous one and lasts at most five minutes. Only a successful, ID-checked handoff consumes it. Never share a courier OTP.

## Optional local password mode

The launcher uses demo accounts with unrestricted role switching. Use synthetic data only. For local tests with passwords, stop the demo and use a separate PowerShell terminal in the project folder after setup.

~~~powershell
$env:CAMPUS_MODE = "campus"
.\.venv\Scripts\python.exe manage.py student S201 "Student One"
.\.venv\Scripts\python.exe manage.py student S202 "Student Two"
.\.venv\Scripts\python.exe manage.py security DESK1 "Desk Operator"
.\.venv\Scripts\python.exe manage.py admin ADMIN1 "Campus Admin"
.\.venv\Scripts\python.exe app.py
~~~

Each command prompts for a password. This creates campus-v2.db with no sample parcels. Use a fresh private browser window, sign in as DESK1 and register a parcel. Keep CAMPUS_MODE set to campus when relaunching manually. Do not use the demo launcher for this mode. Do not share database files or reuse CAMPUS_DB across modes.

## How the project fits together

~~~mermaid
flowchart TD
    Student[Student dashboard] --> API[FastAPI and role checks]
    Guard[Gate scanner] --> API
    Admin[Admin review] --> API
    API --> Auth[Campus ID and password]
    API --> Core[Parcel and authorization rules]
    Core --> DB[(SQLite or PostgreSQL)]
    Tick[Scheduled checks] --> DB
    DB --> Events[Activity and event stream]
    DB --> Outbox[Optional SMTP email]
~~~

| Source | Responsibility |
| --- | --- |
| static/ | Responsive UI, animations, two themes, local fonts, QR decoding, service worker |
| app.py | API requests, role checks, scheduler and live dashboard updates |
| accounts.py | Password hashing, sessions, one-time codes and first administrator |
| parcels.py | Parcel locking, collection, audit records, expiry and escalation |
| routes.py | REST routes calling the same handlers as the UI |
| storage.py and schema.sql | SQLAlchemy Core, database schema, constraints and locks |
| tasks.py | Optional SMTP delivery and retries |
| manage.py and migrate.py | Local account provisioning and v2 database transfer |

A scan previews the collector. Confirmation locks the parcel in PostgreSQL or starts an immediate write transaction in SQLite. The server rechecks the collector, authorization, expiry, pass or approval, and parcel status. It records collection, invalidates other access and logs the action in the same transaction. A unique collection per parcel and a conditional READY update protect against competing requests.

Open [API docs](http://127.0.0.1:8000/docs) or [health](http://127.0.0.1:8000/health) while running. Send POST /api/login with JSON `{"id":"ST101"}` in demo mode. Put the returned token directly in the Authorization header, without a prefix. GET /api/parcels returns the signed-in user's view. See test_campus.py for other request bodies.

## Verification

Run `python -m unittest -v` with the virtual environment's Python. Tests use temporary SQLite databases. They cover privacy, role checks, expiry, revocation, simultaneous collection, reservations, reports, escalations, manual approval, audit records and REST access. Email delivery uses a test double. See DEPLOY.md for PostgreSQL verification.

The browser needs a running server. Camera access requires browser permission and localhost or HTTPS. There is no offline handoff. Bundled jsQR, Lucide, Space Grotesk, IBM Plex Sans and IBM Plex Mono attribution is in licenses/. No Node build is required.


## Deployment and limitations

See [DEPLOY.md](DEPLOY.md) for PostgreSQL configuration, account provisioning and optional email alerts. Share test credentials privately with reviewers.

At higher load the full dashboard refreshes and single scheduler would be early bottlenecks. Paginate history, measure connection usage and move reminders to a dedicated worker before scaling horizontally. The in-process rate limits cover a single instance. A production pilot needs perimeter limits, operational review and verified recovery procedures.
