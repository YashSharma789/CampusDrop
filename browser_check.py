"""Optional Playwright regression tests using a disposable local demo database."""

import os, sys, tempfile, subprocess, socket, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright


def run(browser, workflow):
    with tempfile.TemporaryDirectory() as folder:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        env = dict(
            os.environ, CAMPUS_MODE="demo", CAMPUS_DB=str(Path(folder) / "test.db")
        )
        for name in ("DATABASE_URL", "RENDER"):
            env.pop(name, None)
        if workflow is campus_access:
            env.update(
                CAMPUS_MODE="campus",
                INITIAL_ADMIN_PASSWORD="Demo administrator only",
                SMTP_HOST="",
                CAMPUS_SCHEMA_READY="false",
            )
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app:app",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=Path(__file__).parent,
            env=env,
        )
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Demo exited")
                try:
                    with urllib.request.urlopen(url + "/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.2)
            else:
                raise RuntimeError("Demo startup timed out")
            p = browser.new_page(reduced_motion="reduce")
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.set_default_timeout(10000)
            p.goto(url)
            try:
                workflow(p, str(Path(folder) / "qr.png"))
                if errors:
                    raise RuntimeError(errors)
            finally:
                p.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


def campus_access(p, qr):
    def act(a):
        p.locator('[data-action="' + a + '"]').first.click()

    def fill(k, v):
        p.locator("form [name=" + k + "]").first.fill(v)

    def submit():
        p.locator("form button[type=submit],form button.primary").first.click()

    def logout():
        act("account")
        act("logout")
        p.locator("form[data-form=login]").wait_for()

    fill("id", "ADMIN")
    fill("password", "Demo administrator only")
    submit()
    act("users")
    act("create")
    fill("student", "ST900")
    fill("name", "Test Student")
    p.locator("dialog input[name=checked]").check()
    submit()
    code = p.locator("dialog input[readonly]").input_value()
    act("Close")
    logout()
    p.set_viewport_size({"width": 390, "height": 844})
    act("showSignUp")
    assert p.locator("select[name=role]").count() == 0
    fill("id", "ST900")
    fill("code", code)
    fill("password", "Example student only")
    submit()
    act("addExpected")
    fill("carrier", "Demo courier")
    submit()
    p.locator(".incomingRow").first.wait_for()
    logout()
    fill("id", "ST900")
    fill("password", "Example student only")
    submit()
    p.locator(".incomingRow").first.wait_for()
    print("Campus access passed")


def expected(p, qr):
    p.set_viewport_size({"width": 390, "height": 850})

    def act(a):
        p.locator('[data-action="' + a + '"]').first.click()

    def submit():
        p.locator("dialog form button").first.click()

    def fill(k, v):
        p.locator("dialog input[name=" + k + "]").fill(v)

    def role(uid):
        act("account")
        p.locator('dialog [data-id="' + uid + '"]').click()
        p.wait_for_function("state.user.id==='" + uid + "'")

    act("addExpected")
    fill("carrier", "Test Shop")
    submit()
    act("editExpected")
    fill("tracking", "IN-1234")
    fill("eta", "2027-01-03")
    submit()
    p.locator(".incomingRow").get_by_text("IN-1234", exact=False).wait_for()
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    role("SEC01")
    act("deskExpected")
    p.locator("#findExpected").fill("IN-1234")
    act("receiveExpected")
    p.locator("[name=labelChecked]").check()
    fill("shelf", "T-03")
    submit()
    p.get_by_text("Confirm registration").wait_for()
    submit()
    p.get_by_text("Parcel registered", exact=False).first.wait_for()
    role("ST101")
    p.wait_for_function(
        "state.expected.length===0 && state.parcels.some(p=>p.tracking==='IN-1234'&&p.status==='READY')"
    )
    print("Expected delivery flow passed")


def delegation(p, qr):
    p.wait_for_selector("article")
    p.locator("[data-action=theme]").click()
    p.set_viewport_size({"width": 390, "height": 840})

    def click(s):
        p.locator(s).first.click()

    def act(a):
        click('[data-action="' + a + '"]')

    def submit():
        click("dialog form button")

    def fill(k, v):
        p.locator("input[name=" + k + "]").fill(v)

    def switch(id):
        act("account")
        click('[data-id="' + id + '"]')
        p.wait_for_selector("dialog", state="hidden")

    def wait(t):
        p.get_by_text(t, exact=False).first.wait_for()

    try:
        act("invite")
        act("chooseStudent")
        submit()
        wait("Send request")
        act("edit")
        submit()
        wait("Send request")
        submit()
        wait("Requested")
        switch("ST102")
        click("nav button:nth-child(2)")
        act("accept")
        submit()
        wait("Authorized")
        act("pass")
        wait("Pickup pass")
        p.locator(".qr").screenshot(path=qr)
        code = p.locator("dialog .center h2").inner_text()
        act("Close")
        switch("SEC01")
        act("scan")
        p.locator("input[type=file]").set_input_files(qr)
        wait("Check campus ID")
        p.locator("input[type=checkbox]").check()
        submit()
        wait("Handoff confirmed")
        act("scan")
        fill("code", code)
        submit()
        wait("Invalid, expired")
        act("Close")
        act("register")
        for k, v in [
            ("student", "ST101"),
            ("carrier", "Delhivery"),
            ("tracking", "DEL432313"),
            ("shelf", "Z-4"),
        ]:
            fill(k, v)
        submit()
        wait("Confirm registration")
        submit()
        wait("Parcel registered")
        switch("ST101")
        act("details")
        act("book")
        submit()
        wait("Reserved for")
        act("details")
        act("report")
        fill("issue", "Lost box")
        submit()
        wait("Issue open")
        switch("ADM01")
        click("nav button:nth-child(2)")
        act("resolve")
        fill("resolution", "Located on shelf Z-4")
        submit()
        wait("Issue resolved")
        print("Browser flow OK")
    except Exception:
        print(p.locator("body").inner_text()[-650:])
        raise


def review(p, qr):
    p.set_viewport_size({"width": 390, "height": 850})

    def click(s):
        p.locator(s).first.click()

    def act(a):
        click('[data-action="' + a + '"]')

    def fill(k, v):
        p.locator("input[name=" + k + "]").fill(v)

    def submit():
        click("dialog form button")

    def check():
        p.locator("dialog input[type=checkbox]").first.check()

    def role(id):
        act("account")
        click('dialog [data-id="' + id + '"]')
        p.wait_for_function("state.user.id==='" + id + "'")

    def wait(t):
        p.get_by_text(t, exact=False).first.wait_for()

    try:
        role("SEC01")
        act("override")
        fill("reason", "Phone battery empty")
        fill("student", "ST101")
        check()
        submit()
        wait("Emergency pickup")
        role("ADM01")
        click('[data-id="Review"]')
        act("review")
        check()
        submit()
        wait("Approved for this guard")
        role("SEC01")
        act("manual")
        check()
        submit()
        wait("Handoff confirmed")
        role("ADM01")
        click('[data-id="Review"]')
        act("release")
        fill("reason", "ID confirmed")
        check()
        submit()
        wait("Cleared for pickup")
        act("audit")
        wait("Phone battery empty")
        act("Close")
        act("pointForm")
        fill("point", "South")
        fill("description", "By the hall")
        submit()
        wait("Desk saved")
        act("users")
        act("create")
        fill("student", "ST204")
        fill("name", "New student")
        submit()
        wait("Account created")
        role("SEC01")
        act("register")
        check()
        fill("carrier", "Blue Dart")
        fill("tracking", "BD-Z101")
        fill("shelf", "D5")
        submit()
        wait("Confirm registration")
        submit()
        wait("Unassigned")
        role("ADM01")
        click('[data-id="Review"]')
        act("correct")
        fill("student", "ST101")
        fill("reason", "Checked label")
        submit()
        wait("Confirm assignment")
        submit()
        wait("Assigned and held")
        print("Review flow passed")
    except Exception:
        print(p.locator("body").inner_text()[-700:])
        raise


if __name__ == "__main__":
    with sync_playwright() as w:
        browser = w.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            run(browser, campus_access)
            run(browser, expected)
            run(browser, delegation)
            run(browser, review)
        finally:
            browser.close()
