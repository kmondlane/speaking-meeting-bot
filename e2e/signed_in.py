"""Staying signed in, in real browsers: two addresses, two devices, and time.

Run after e2e/run.py, whose stand-ins and helpers it uses, with the web app
built the same way (DIADI_BACKEND_URL=http://localhost:7014). It starts the
backend and its own copy of the web app, told that its address is
http://localhost:3100. http://127.0.0.1:3100 is the same copy under another
name, as Cloud Run's second address is, and its cookies are apart in the same
way. Time is made to pass by moving the times in the stand-in's database.

    E2E_OUT=e2e-out/signed-in poetry run python e2e/signed_in.py
"""

import asyncio
import base64
import hashlib
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

PORT = "3100"
HOME = f"http://localhost:{PORT}"
OTHER = f"http://127.0.0.1:{PORT}"
os.environ["WEB_URL"] = HOME
os.environ["E2E_ENV"] = "development"
os.environ.setdefault("E2E_OUT", "e2e-out/signed-in")

import run  # noqa: E402  (reads the settings above)
from playwright.async_api import Page, async_playwright, expect  # noqa: E402

WAIT = run.WAIT
ANA = f"ana-{run.RUN}@example.com"
COOKIE = "diadi_session"


def start_web() -> subprocess.Popen:
    log = open(run.OUT / "web.log", "w")
    web = subprocess.Popen(
        ["npx", "next", "start", "-p", PORT, "-H", "0.0.0.0"],
        cwd=run.ROOT / "web",
        env=dict(os.environ, DIADI_APP_URL=HOME, PORT=PORT),
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"{HOME}/sign-in", timeout=2) as answer:
                if answer.status == 200:
                    return web
        except Exception:
            time.sleep(1)
    raise RuntimeError("the web app never answered")


class Database:
    """The running backend's own file, to move its times."""

    def __init__(self, path: Path):
        self.path = path

    def run(self, sql: str, *values) -> list:
        db = sqlite3.connect(self.path, timeout=15)
        try:
            rows = db.execute(sql, values).fetchall()
            db.commit()
            return rows
        finally:
            db.close()

    def ago(self, **by) -> str:
        return (datetime.now(timezone.utc) - timedelta(**by)).isoformat()

    def forget_the_wait(self) -> None:
        """One link a minute goes to an address; here a minute is long."""
        self.run("UPDATE sign_in_tokens SET created_at = ?", self.ago(hours=2))

    def age(self, cookie: str, column: str, **by) -> None:
        changed = self.run(
            f"UPDATE user_sessions SET {column} = ? WHERE token_hash = ? RETURNING id",
            self.ago(**by),
            hashlib.sha256(cookie.encode()).hexdigest(),
        )
        assert changed, "no session behind that cookie"


async def cookie_of(page: Page, address: str = HOME) -> str:
    found = [c for c in await page.context.cookies(address) if c["name"] == COOKIE]
    return found[0]["value"] if found else ""


async def picture(page: Page, label: str) -> None:
    jpg = await page.screenshot(type="jpeg", quality=60, full_page=True)
    (run.OUT / f"{label}.jpg").write_bytes(jpg)
    if os.environ.get("E2E_LOG_SHOTS"):
        print(f"=====SHOT signed-in-{label}.jpg", flush=True)
        print(base64.b64encode(jpg).decode(), flush=True)
        print("=====END", flush=True)


async def asked_to_sign_in(page: Page) -> None:
    await expect(page.get_by_role("heading", name="Sign in to Diadi")).to_be_visible(timeout=30_000)


async def signs_in(page: Page, db: Database, name: str = "") -> None:
    db.forget_the_wait()
    await run.sign_in_from(page, ANA, name)


async def walk(pw, report: run.Report, db: Database) -> None:
    steps = run.Walk("signed-in", report)
    profile = run.OUT / "profile"
    shutil.rmtree(profile, ignore_errors=True)
    size = {"viewport": {"width": 1280, "height": 800}}

    async def open_laptop():
        context = await pw.chromium.launch_persistent_context(str(profile), **size)
        page = context.pages[0] if context.pages else await context.new_page()
        steps.watch("laptop", page)
        return context, page

    laptop_context, laptop = await open_laptop()
    webkit = await pw.webkit.launch()
    iphone = dict(pw.devices["iPhone 13"])
    iphone.pop("default_browser_type", None)

    async def another_phone(who: str = "phone") -> Page:
        page = await (await webkit.new_context(**iphone)).new_page()
        steps.watch(who, page)
        return page

    phone = await another_phone()
    devices = laptop.get_by_role("region", name="Devices")

    async def comes_back_to_the_page():
        await laptop.goto(f"{HOME}/partners?from=mail")
        await asked_to_sign_in(laptop)
        await picture(laptop, "sign-in")
        await signs_in(laptop, db, "Ana")
        await laptop.wait_for_url(f"{HOME}/partners?from=mail", timeout=WAIT)
        await expect(laptop.get_by_role("link", name="Account: Ana")).to_be_visible(timeout=WAIT)

    async def closes_and_reopens():
        nonlocal laptop_context, laptop, devices
        await laptop_context.close()
        laptop_context, laptop = await open_laptop()
        devices = laptop.get_by_role("region", name="Devices")
        await laptop.goto(f"{HOME}/hub")
        await expect(laptop.get_by_role("link", name="Account: Ana")).to_be_visible(timeout=WAIT)

    async def other_address():
        # A page, with its query, and signed in there: it is the same place.
        await laptop.goto(f"{OTHER}/account?from=chat")
        assert laptop.url == f"{HOME}/account?from=chat", laptop.url
        await expect(laptop.get_by_text(f"Signed in as {ANA}")).to_be_visible(timeout=WAIT)
        # What pages fetch isn't moved: /api answers at both.
        answer = await laptop.context.request.get(f"{OTHER}/api/health", max_redirects=0)
        assert answer.status == 200, answer.status
        for path in ("/voices/alfie.mp3", "/favicon.ico"):
            answer = await laptop.context.request.get(f"{OTHER}{path}", max_redirects=0)
            assert answer.status == 200, (path, answer.status)
        # An invite link sent with the other address still leads to its page.
        invited = await laptop.context.request.get(f"{OTHER}/invite/some-token?a=b", max_redirects=0)
        assert invited.status == 307, invited.status
        assert invited.headers["location"] == f"{HOME}/invite/some-token?a=b", invited.headers
        # And no address can be made to send anyone somewhere else.
        away = await laptop.context.request.get(f"{OTHER}//elsewhere.example/x", max_redirects=0)
        to = away.headers.get("location", "")
        assert not to or to.startswith((HOME + "/", OTHER + "/", "/")) and "//" not in to[8:], to

    async def sign_in_link_with_the_other_address():
        # The phone asks at the other address, is moved before it asks, and so
        # is the browser that asked when the link opens.
        await phone.goto(f"{OTHER}/goals")
        await asked_to_sign_in(phone)
        assert phone.url.startswith(HOME), phone.url
        db.forget_the_wait()
        await phone.get_by_label("Email", exact=True).fill(ANA)
        await phone.get_by_role("button", name="Email me a sign-in link").click()
        link = phone.get_by_role("link", name="Open the sign-in link (local development only)")
        href = await link.get_attribute("href", timeout=WAIT)

        # A mail scanner opens it first, scripts and all: it isn't used up.
        scanner = await (await webkit.new_context(**iphone)).new_page()
        await scanner.goto(f"{HOME}{href}")
        await expect(scanner.get_by_text("requested in a different browser")).to_be_visible(timeout=WAIT)
        await scanner.context.close()

        await phone.goto(f"{OTHER}{href}")
        await phone.wait_for_url(f"{HOME}/goals", timeout=WAIT)
        assert await cookie_of(phone)

    async def been_at_the_other_address_before():
        # It has a cookie there and nothing of its own: it moves like anyone.
        visitor = await another_phone("visitor")
        try:
            seen = await visitor.context.request.get(f"{OTHER}/api/auth/me")
            assert seen.ok and await cookie_of(visitor, OTHER)
            await visitor.goto(f"{OTHER}/sign-in?next=%2Fgoals")
            assert visitor.url == f"{HOME}/sign-in?next=%2Fgoals", visitor.url
        finally:
            steps.pages.pop("visitor")
            await visitor.context.close()

    async def without_an_account_at_the_other_address():
        # It added someone there before the addresses became one.
        guest = await another_phone("guest")
        try:
            added = await guest.context.request.post(
                f"{OTHER}/api/partners", data={"name": "Bo"}, max_redirects=0
            )
            assert added.ok, (added.status, await added.text())
            await guest.goto(f"{OTHER}/partners")
            await expect(guest.get_by_test_id("person-Bo")).to_be_visible(timeout=WAIT)
            assert guest.url.startswith(OTHER), guest.url
        finally:
            steps.pages.pop("guest")
            await guest.context.close()

    async def sees_both_devices():
        await laptop.goto(f"{HOME}/account")
        rows = devices.get_by_role("listitem")
        await expect(rows).to_have_count(2, timeout=WAIT)
        await expect(rows.first).to_contain_text("This device")
        await expect(rows.nth(1)).to_contain_text("Safari on iPhone")
        await expect(rows.nth(1)).to_contain_text("Last used")
        await picture(laptop, "settings-laptop")
        await phone.goto(f"{HOME}/account")
        await expect(phone.get_by_role("region", name="Devices").get_by_role("listitem")).to_have_count(
            2, timeout=WAIT
        )
        await picture(phone, "settings-phone")

    async def signs_the_phone_out():
        await phone.goto(f"{HOME}/partners")
        await expect(phone.get_by_role("link", name="Account: Ana")).to_be_visible(timeout=WAIT)
        await devices.get_by_role("button", name="Sign out Safari on iPhone").click()
        await expect(devices.get_by_role("listitem")).to_have_count(1, timeout=WAIT)
        # Nobody touches the phone: it finds out by itself.
        await asked_to_sign_in(phone)
        assert phone.url.endswith("/sign-in?next=%2Fpartners"), phone.url

    async def signs_out_everywhere_else():
        await signs_in(phone, db)
        await phone.wait_for_url("**/partners", timeout=WAIT)
        second = await another_phone("second phone")
        try:
            await second.goto(f"{HOME}/sign-in")
            await signs_in(second, db)
            await second.wait_for_url("**/hub", timeout=WAIT)
            await laptop.reload()
            await expect(devices.get_by_role("listitem")).to_have_count(3, timeout=WAIT)
            await devices.get_by_role("button", name="Sign out everywhere else").click()
            await expect(devices.get_by_role("listitem")).to_have_count(1, timeout=WAIT)
            await asked_to_sign_in(phone)
            await asked_to_sign_in(second)
            await laptop.reload()
            await expect(laptop.get_by_text(f"Signed in as {ANA}")).to_be_visible(timeout=WAIT)
        finally:
            steps.pages.pop("second phone")
            await second.context.close()

    async def a_new_link_before_deleting():
        db.age(await cookie_of(laptop), "created_at", hours=3)
        await laptop.goto(f"{HOME}/account")
        await laptop.get_by_role("button", name="Change your email").click()
        await expect(laptop.get_by_text(f"First, open a link we email to {ANA}.")).to_be_visible(timeout=WAIT)
        await laptop.get_by_role("button", name="Delete my account").click()
        await expect(laptop.get_by_role("button", name="Delete everything")).to_have_count(0)
        await picture(laptop, "new-link-first")
        db.forget_the_wait()
        await laptop.get_by_role("button", name="Email me a link").last.click()
        await laptop.get_by_role("link", name="Open the sign-in link (local development only)").click()
        await laptop.wait_for_url(f"{HOME}/account", timeout=WAIT)
        await laptop.get_by_role("button", name="Delete my account").click()
        await expect(laptop.get_by_role("button", name="Delete everything")).to_be_visible(timeout=WAIT)
        await laptop.get_by_role("button", name="Keep my account").click()
        await expect(devices.get_by_role("listitem")).to_have_count(1)

    async def the_link_goes_stale_while_the_page_is_open():
        await laptop.get_by_role("button", name="Delete my account").click()
        db.age(await cookie_of(laptop), "created_at", hours=3)
        await laptop.get_by_role("button", name="Delete everything").click()
        await expect(laptop.get_by_role("button", name="Email me a link")).to_be_visible(timeout=WAIT)

    async def a_session_from_before():
        # As the version before left it: the cookie is the row's id.
        account = db.run("SELECT id FROM accounts WHERE email = ?", ANA)[0][0]
        old = "7d9c2f0e-1111-4222-8333-444455556666"
        db.run(
            "INSERT INTO user_sessions (id, created_at, last_seen_at, account_id) VALUES (?, ?, ?, ?)",
            old, db.ago(days=9), db.ago(days=1), account,
        )
        before = await another_phone("before")
        try:
            await before.context.add_cookies([{"name": COOKIE, "value": old, "url": HOME}])
            await before.goto(f"{HOME}/hub")
            await expect(before.get_by_role("link", name="Account: Ana")).to_be_visible(timeout=WAIT)
            new = await cookie_of(before)
            assert new and new != old, new
            await before.goto(f"{HOME}/partners")
            await expect(before.get_by_role("link", name="Account: Ana")).to_be_visible(timeout=WAIT)
            assert await cookie_of(before) == new
            # A deploy starts the server from a copy up to a minute old, which
            # may not have the new cookie yet.
            forgotten = db.run(
                "UPDATE user_sessions SET token_hash = NULL WHERE id = ? RETURNING id", old
            )
            assert forgotten == [(old,)]
            await before.goto(f"{HOME}/goals")
            await expect(before.get_by_role("link", name="Account: Ana")).to_be_visible(timeout=WAIT)
            assert await cookie_of(before) == new
        finally:
            steps.pages.pop("before")
            await before.context.close()

    async def unused_for_a_month():
        db.age(await cookie_of(laptop), "last_seen_at", days=31)
        await laptop.goto(f"{HOME}/goals?tab=kept")
        await asked_to_sign_in(laptop)
        await expect(laptop).to_have_url(re.compile(r"/sign-in\?next=%2Fgoals%3Ftab%3Dkept$"))
        await signs_in(laptop, db)
        await laptop.wait_for_url(f"{HOME}/goals?tab=kept", timeout=WAIT)

    async def signs_out_here():
        await laptop.goto(f"{HOME}/account")
        copied = await cookie_of(laptop)
        await laptop.get_by_role("button", name="Sign out of this device").click()
        await asked_to_sign_in(laptop)
        # A copy of the cookie is worth nothing.
        thief = await webkit.new_context(**iphone)
        try:
            await thief.add_cookies([{"name": COOKIE, "value": copied, "url": HOME}])
            me = await (await thief.request.get(f"{HOME}/api/auth/me")).json()
            assert me["signed_in"] is False, me
        finally:
            await thief.close()

    async def another_site_changes_nothing():
        # A page elsewhere sends a form to Diadi. Browsers leave the cookie
        # out, and the answer must not put another one in its place.
        await laptop.goto(f"{HOME}/sign-in?next=%2Faccount")
        await signs_in(laptop, db)
        await laptop.wait_for_url(f"{HOME}/account", timeout=WAIT)
        mine = await cookie_of(laptop)
        await laptop.goto("about:blank")
        await laptop.set_content(
            f'<form method="post" action="{HOME}/api/auth/sign-out"><button>Win</button></form>'
        )
        async with laptop.expect_response("**/api/auth/sign-out") as sent:
            await laptop.get_by_role("button", name="Win").click()
        assert (await sent.value).status == 403
        assert await cookie_of(laptop) == mine
        await laptop.goto(f"{HOME}/account")
        await expect(laptop.get_by_text(f"Signed in as {ANA}")).to_be_visible(timeout=WAIT)
        await laptop.get_by_role("button", name="Sign out of this device").click()
        await asked_to_sign_in(laptop)

    async def goes_on_without_an_account():
        await laptop.goto(f"{HOME}/partners/new")
        await laptop.get_by_role("link", name="Continue without an account").click()
        await expect(laptop.get_by_role("heading", name="Who are we supporting?")).to_be_visible(timeout=WAIT)
        await laptop.goto(f"{HOME}/hub")
        await expect(laptop.get_by_role("heading", name="Welcome to Diadi")).to_be_visible(timeout=WAIT)

    try:
        await steps.step("Signing in leads back to the page that was opened", comes_back_to_the_page, True)
        await steps.step("The browser is closed and opened again: still signed in", closes_and_reopens)
        await steps.step("The other address leads to the one address", other_address)
        await steps.step("A sign-in link works from the other address, and a mail scanner doesn't use it up", sign_in_link_with_the_other_address)
        await steps.step("A browser that was at the other address before moves too", been_at_the_other_address_before)
        await steps.step("A browser with people of its own at the other address keeps them", without_an_account_at_the_other_address)
        await steps.step("Settings lists both devices", sees_both_devices)
        await steps.step("The laptop signs the phone out, and the phone asks to sign in", signs_the_phone_out)
        await steps.step("Sign out everywhere else", signs_out_everywhere_else)
        await steps.step("Deleting and changing the email ask for a new link first", a_new_link_before_deleting)
        await steps.step("They ask again when that link has gone stale", the_link_goes_stale_while_the_page_is_open)
        await steps.step("Someone signed in before this version stays signed in", a_session_from_before)
        await steps.step("Unused for a month: sign in, then back to the page", unused_for_a_month)
        await steps.step("Signing out ends the session on the server", signs_out_here)
        await steps.step("A form on another site can't sign anyone out", another_site_changes_nothing)
        await steps.step("Diadi still works without an account", goes_on_without_an_account)
    except run.Abort:
        pass
    finally:
        steps.print_findings()
        await laptop_context.close()
        await webkit.close()


async def main() -> int:
    shutil.rmtree(run.OUT / "server", ignore_errors=True)
    (run.OUT / "server" / "backup").mkdir(parents=True, exist_ok=True)
    report = run.Report()
    server = run.Server(run.OUT / "server" / "backup" / "diadi.db")
    server.start()
    web = None
    try:
        web = start_web()
        async with async_playwright() as pw:
            await walk(pw, report, Database(run.OUT / "server" / "disk-1" / "diadi.db"))
    finally:
        if web:
            os.killpg(web.pid, signal.SIGTERM)
        server.stop()
        report.write()
    print((run.OUT / "report.md").read_text())
    return 1 if report.failed or not report.rows else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
