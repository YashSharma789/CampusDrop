# CampusDrop

A mobile-friendly parcel register for campus gates. Students choose who may collect a parcel. Desk staff verify a single-use pass, compare the physical campus ID and record the handoff.

**Start with the Windows steps below and use the two-minute demo.** For a password-protected pilot, PostgreSQL, Supabase or Firebase, see [DEPLOY.md](DEPLOY.md).

The gate confirms physical arrival. Staff record the name on the label, for example Amazon, Flipkart or the courier, and a unique tracking number. Unknown senders can be recorded as “Unknown”. CampusDrop has no shopping account access, delivery prediction, inbox reading or courier OTP requirement. Accept only parcels that the campus is permitted to hold and release.

## Website and mobile app

Use the browser for all roles. The [native Expo app](mobile/README.md) gives students an Android and iOS client for expected deliveries, friend pickup and QR passes. Both use the same server. See [deployment instructions](DEPLOY.md) for campus names, email domains and optional Google sign-in. Deploy separate instances for different universities.

## Interface shortcuts

- Move the pointer across the campus illustration or a parcel to see the light follow it. Hover a parcel to highlight its pickup point, or hover a desk to see matching parcels. Tab through the controls for the same location cues.
- Scrolling reveals panels and moves the campus illustration slightly. A thin line at the top shows scroll progress. Touch devices retain the tap actions. No essential control depends on hovering.

- Toggle the moon or sun beside the bell to switch between Majestic Blue and Midnight Blue. This choice stays in your browser. Animations follow the device’s reduced motion setting.
- Press / to search and Escape to clear the query. Change the status menu to show ready or delegated parcels.
- Click a parcel card or its Details button for queue check-in, reservations and reports. Select a pickup point for a desk-specific view.
- In demo mode, tap a friend's name to fill their ID. Check details before sending or go back to edit.
- The QR decoder loads from the local server when scanning or uploading a pass. Only the optional Firebase push feature loads external scripts.

## Start on Windows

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

For macOS or Linux with Python 3.11+ and venv installed, use the following commands.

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
    API --> Auth[Local accounts or Supabase Auth]
    API --> Core[Parcel and authorization rules]
    Core --> DB[(SQLite or PostgreSQL)]
    Tick[Scheduled checks] --> DB
    DB --> Events[Activity and event stream]
    DB --> Outbox[Optional Firebase push]
~~~

| Source | Responsibility |
| --- | --- |
| static/ | Responsive UI, animations, two themes, local fonts, QR decoding, service worker |
| app.py | Authentication, scoped views, validation, handoff and audit transactions, scheduler and live updates |
| routes.py | REST routes calling the same handlers as the UI |
| storage.py and schema.sql | SQLAlchemy Core, database schema, constraints and locks |
| tasks.py | Optional Firebase notification delivery and retries |
| manage.py and migrate.py | Local account provisioning and v2 database transfer |

A scan previews the collector. Confirmation locks the parcel in PostgreSQL or starts an immediate write transaction in SQLite. The server rechecks the collector, authorization, expiry, pass or approval, and parcel status. It records collection, invalidates other access and logs the action in the same transaction. A unique collection per parcel and a conditional READY update protect against competing requests.

Open [API docs](http://127.0.0.1:8000/docs) or [health](http://127.0.0.1:8000/health) while running. Send POST /api/login with JSON `{"id":"ST101"}` in demo mode. Put the returned token directly in the Authorization header, without a prefix. GET /api/parcels returns the signed-in user's view. See test_campus.py for other request bodies.

## Verification

Run `python -m unittest -v` with the virtual environment's Python. Tests use temporary SQLite databases. They cover privacy, role checks, expiry, revocation, simultaneous collection, reservations, reports, escalations, manual approval, audit records and REST access. Cloud requests use test doubles. See DEPLOY.md for PostgreSQL verification.

The browser needs a running server. Camera access requires browser permission and localhost or HTTPS. There is no offline handoff. Bundled jsQR, Lucide, Space Grotesk, IBM Plex Sans and IBM Plex Mono attribution is in licenses/. No Node build is required.
