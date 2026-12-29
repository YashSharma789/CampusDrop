# CampusDrop student app

This Expo project targets Android and iOS. It shares the website's FastAPI backend. Students can register, edit and cancel expected deliveries, check arrivals, delegate pickup for 30 minutes, accept or decline invitations, revoke authorization and show single-use QR codes. The website includes the other duration choices, reservation tools, issue handling, staff scanner and administration. The app stores the signed-in session in memory. Reopening a closed app requires sign-in.

## Launch a local demo

Install a current Node.js LTS and set up the Python environment as described in the main README. On a trusted private Wi-Fi network, start the synthetic demo in PowerShell from the project root. Keep the terminal open. Everyone with network access to this port can switch demo roles. Stop the demo when finished.

~~~powershell
$env:CAMPUS_MODE="demo"
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m uvicorn app:app --host 0.0.0.0 --port 8000
~~~

In another terminal, use the computer's private IPv4 address from ipconfig in place of the example. Keep both devices on the same private network. For an Android emulator use 10.0.2.2. Use a matching Expo Go version for the demo or a development build.

~~~powershell
cd mobile
npm ci
$env:EXPO_PUBLIC_CAMPUS_URL="http://192.168.1.25:8000"
npx expo start
~~~

Open the app, select Yash and register a delivery. In the laptop browser at http://127.0.0.1:8000 switch to Ravi and receive the delivery. Pull to refresh the app, open the QR and scan it with the guard's browser. Never use an HTTP demo for real student data.

## Campus build

Set EXPO_PUBLIC_CAMPUS_URL to the HTTPS API origin before building. Only this public address belongs in the mobile environment. Follow DEPLOY.md for sign-in configuration. Google needs a native build with the registered callback scheme. Expo Go is for testing sample accounts or password sign-in. Use npx expo run:android with Android Studio or npx expo run:ios on macOS with Xcode. Test app links and physical scanning before distribution. The included source does not contain signing credentials or store releases.
