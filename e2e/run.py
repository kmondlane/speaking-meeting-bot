"""Walk two people through Diadi in real browsers, end to end.

Starts the real backend (e2e/standin_server.py) and expects the built web app
on WEB_URL. Alice starts talks and Bob is invited. Two passes:

- desktop (Chromium, 1280x800): both sign in, the whole talk, check-ins,
  health, follow-ups and notes, the "new note" marks, the WhatsApp chat
  (both opt in, Diadi makes one group, messages sync both ways, against a
  stand-in for the WAHA gateway), a redeploy that
  restores the database from its backup, changing an email, and deleting
  both accounts.
- phone (WebKit as an iPhone 13): no accounts, the whole talk on a small
  screen, and deleting a talk.

The meeting and the bot are stand-ins: this script plays the bot over the
real /pipecat websocket, sending the same bytes the bot's serializer sends.

Two ways to run the backend:

- E2E_ENV=development (default): the source tree's standin_server.py, with
  the sign-in link handed back to the page.
- E2E_ENV=production with E2E_BACKEND_IMAGE set: the backend's own Docker
  image in production mode. Sign-in and email-change links are read out of
  the mail the app sends to a stand-in for Resend, its database lives on the
  container's own disk, and a redeploy is a new container that restores from
  the backup on a mounted folder, as on Cloud Run.

Every step is recorded as passed or failed, with a screenshot of each
browser, and the run goes on after a failure where it can. Results go to
E2E_OUT (default e2e-out): report.md, screenshots, and the server logs.
Exit status is 1 if any step failed.
"""

import asyncio
import base64
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

import people_page  # beside this file
import pytz
from playwright.async_api import Page, async_playwright, expect
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

import safety_first  # beside this file

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WEB = os.environ.get("WEB_URL", "http://localhost:3000").rstrip("/")
API = os.environ.get("API_URL", "http://localhost:7014").rstrip("/")
WS = API.replace("http", "ws", 1)
OUT = Path(os.environ.get("E2E_OUT", "e2e-out")).resolve()
RUN = str(int(time.time()))
MEETING = "https://meet.google.com/abc-defg-hij"
GOAL = "Agree on the launch date and who does what"
# The hourly scheduler's token for the weekly note, made up for this run.
REMINDERS_TOKEN = "standin-reminders-token"
# Alice's account on the phone pass, apart from the desktop one.
PHONE_ALICE = f"alice-phone-{RUN}@example.com"
CHAT_KEY = base64.urlsafe_b64encode(os.urandom(32)).decode()
WAIT = 15_000
# Longer than the walk through Home's feed takes, by a good margin.
FEED_WALK_SECONDS = 300
PIPECAT_TOKEN = "standin-pipecat-token"
# As in e2e/standin_server.py, which answers for the model.
OWN_WORDS = (
    "Happy New Year, Dana! Youve been like a sister to me this year. I love you and cant wait "
    "for the lake. singing in the car and geting lost."
)
OWN_RIGHT = (
    "Happy New Year, Dana! You've been like a sister to me this year. I love you and can't wait "
    "for the lake, singing in the car and getting lost."
)
MODE = os.environ.get("E2E_ENV", "development")
IMAGE = os.environ.get("E2E_BACKEND_IMAGE", "")
INBOX_PORT = os.environ.get("E2E_INBOX_PORT", "7015")
INBOX = f"http://127.0.0.1:{INBOX_PORT}"
# A stand-in for WAHA, the WhatsApp gateway (e2e/standin_server.py). The
# numbers are in the 555-01xx range, which is set aside for fiction.
WAHA_PORT = os.environ.get("E2E_WAHA_PORT", "7016")
WAHA = f"http://127.0.0.1:{WAHA_PORT}"
ALICE_PHONE = "+1 555 010 0001"
BOB_PHONE = "+15550100002"
# The production run puts a local TLS proxy in front of the web app, as Cloud
# Run's front end is, so Secure cookies behave as on the real site.
LOCAL_TLS = WEB.startswith("https://")


class Abort(Exception):
    """A step the rest of the pass depends on failed."""


# ---------------------------------------------------------------------------
# The backend
# ---------------------------------------------------------------------------


class Server:
    """The real backend, started fresh, stopped the way a redeploy stops it."""

    def __init__(self, backup_path: Path):
        self.backup_path = backup_path
        self.backup_dir = str(backup_path.parent)
        self.proc = None
        self.count = 0
        self.name = ""
        self.log = None

    def _env(self, data: str) -> dict:
        env = dict(
            DIADI_ENV=MODE,
            # The same name after every restart, so the walk's own calls are
            # still its own to delete (core/recording_deletion.py).
            DIADI_DEPLOYMENT="e2e",
            DIADI_DB_PATH=f"{data}/diadi.db",
            DIADI_DB_BACKUP_PATH=f"{self.backup_dir}/diadi.db",
            DIADI_DB_BACKUP_INTERVAL="5",
            CORS_ALLOW_ORIGINS=WEB,
            DIADI_APP_URL=WEB,
            BASE_URL=API,
            PIPECAT_INTERNAL_TOKEN=PIPECAT_TOKEN,
            PORT=API.rsplit(":", 1)[-1],
            STANDIN_WAHA_PORT=WAHA_PORT,
            # A chat that changed is read again after seconds, not minutes.
            STANDIN_REREAD_SECONDS="2",
            # Alice links WhatsApp from her account page (first_run).
            # The phone pass links it again from a second account of hers.
            DIADI_WHATSAPP_OWNERS=f"alice-{RUN}@example.com,{PHONE_ALICE}",
            # A key for the messages Alice brings in, made for this run only:
            # production has no development key to fall back on.
            DIADI_CHAT_KEY=CHAT_KEY,
        )
        if MODE == "production":
            env.update(
                STANDIN_EMAIL_PORT=INBOX_PORT,
                DIADI_REMINDERS="on",
                DIADI_REMINDERS_TOKEN=REMINDERS_TOKEN,
                BOT_API_ENABLED="false",
                DIADI_COOKIE_SAMESITE="lax",
                DIADI_TRUSTED_PROXY_HOPS="2",
            )
        return env

    def start(self) -> None:
        self.count += 1
        self.name = f"diadi-backend-{RUN}-{self.count}"
        log = open(OUT / "server" / f"server-{self.count}.log", "w")
        if IMAGE:
            # The real image, as deployed: its database on the container's
            # own disk (gone with the container) and the backup on a mount.
            self.backup_dir = "/backup"
            cmd = ["docker", "run", "-d", "--name", self.name, "--network", "host",
                   "-v", f"{self.backup_path.parent}:/backup"]
            for key, value in self._env("/data").items():
                cmd += ["-e", f"{key}={value}"]
            cmd += [IMAGE, "python", "e2e/standin_server.py"]
            subprocess.run(cmd, check=True, stdout=log, stderr=subprocess.STDOUT)
            self.log = log
            self.proc = None
        else:
            data = OUT / "server" / f"disk-{self.count}"
            data.mkdir(parents=True, exist_ok=True)
            self.backup_dir = str(self.backup_path.parent)
            self.proc = subprocess.Popen(
                [sys.executable, str(ROOT / "e2e" / "standin_server.py")],
                cwd=ROOT,
                env=dict(os.environ, **self._env(str(data))),
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        deadline = time.time() + 90
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(f"backend exited with {self.proc.returncode}")
            if IMAGE and not self._container_running():
                self._collect_logs()
                raise RuntimeError("backend container exited")
            try:
                with urllib.request.urlopen(f"{API}/health", timeout=2) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.5)
        raise RuntimeError("backend never answered /health")

    def _container_running(self) -> bool:
        out = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Running}}", self.name],
            capture_output=True, text=True,
        )
        return out.stdout.strip() == "true"

    def _collect_logs(self) -> None:
        subprocess.run(["docker", "logs", self.name], stdout=self.log, stderr=subprocess.STDOUT)
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)

    def stop(self) -> None:
        if IMAGE:
            # docker stop sends SIGTERM and waits, as Cloud Run does.
            subprocess.run(["docker", "stop", "-t", "30", self.name], capture_output=True)
            self._collect_logs()
            return
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


# ---------------------------------------------------------------------------
# The bot, played over the real websocket
# ---------------------------------------------------------------------------


class StandinBot:
    def __init__(self):
        self.ws = None
        self.received: list = []
        self._reader = None

    async def connect(self, client_id: str) -> None:
        import websockets

        self.ws = await websockets.connect(
            f"{WS}/pipecat/{client_id}?token={PIPECAT_TOKEN}", max_size=None
        )
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        try:
            async for message in self.ws:
                self.received.append(message if isinstance(message, bytes) else message.encode())
        except Exception:
            pass

    async def send(self, *events: dict) -> None:
        from tests.diadi_bot_side import bot_serializes_events

        frames = await asyncio.to_thread(bot_serializes_events, list(events))
        for frame in frames:
            await self.ws.send(frame)

    async def wait_for(self, needle: bytes, since: int, timeout: float) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if any(needle in m for m in self.received[since:]):
                return True
            await asyncio.sleep(0.25)
        return False

    async def close(self) -> None:
        if self.ws:
            await self.ws.close()
        if self._reader:
            self._reader.cancel()


# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------


class Report:
    def __init__(self):
        self.rows: list = []

    def add(self, walk: str, step: str, ok: bool, detail: str = "") -> None:
        self.rows.append((walk, step, ok, detail))
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {walk}: {step}" + (f"\n    {detail}" if detail else ""), flush=True)

    def write(self) -> None:
        lines = ["# Diadi end-to-end run", "", "| Pass | Step | Result |", "|---|---|---|"]
        for walk, step, ok, detail in self.rows:
            result = "pass" if ok else "FAIL: " + detail.replace("|", "/").replace("\n", " ")[:300]
            lines.append(f"| {walk} | {step} | {result} |")
        (OUT / "report.md").write_text("\n".join(lines) + "\n")

    @property
    def failed(self) -> bool:
        return any(not ok for _, _, ok, _ in self.rows)


def shown(locator):
    """The first visible match: pages render separate phone and desktop layouts."""
    return locator.locator("visible=true").first



# Colors and contrast, shared by AUDIT_JS and CONTRAST_JS.
_COLOR_JS = r"""
  // Measure settled colors, not a hover or step change halfway through its transition.
  const moving = document.getAnimations().filter((a) => a instanceof CSSTransition);
  await Promise.race([
    Promise.all(moving.map((a) => a.finished.catch(() => null))),
    new Promise((r) => setTimeout(r, 800)),
  ]);
  const parse = (c) => {
    const m = c && c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number);
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
  };
  const over = (top, under) => {
    const a = top[3];
    return [0, 1, 2].map((i) => top[i] * a + under[i] * (1 - a)).concat([1]);
  };
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const shown = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const cs = getComputedStyle(el);
    return cs.visibility !== "hidden" && cs.display !== "none";
  };
  const background = (el) => {
    const layers = [];
    let opacity = 1;
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const cs = getComputedStyle(n);
      opacity *= parseFloat(cs.opacity || "1");
      if (cs.backgroundImage && cs.backgroundImage !== "none") return null;
      const c = parse(cs.backgroundColor);
      if (c && c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
    }
    let bg = [255, 255, 255, 1];
    for (let i = layers.length - 1; i >= 0; i--) bg = over(layers[i], bg);
    return { bg, opacity };
  };
  // [ratio, needed] for an element's own text on what's behind it (WCAG AA).
  const contrastOf = (el) => {
    const cs = getComputedStyle(el);
    const fg = parse(cs.color);
    const b = background(el);
    if (!fg || !b) return null;
    const text = over([fg[0], fg[1], fg[2], fg[3] * b.opacity], b.bg);
    const size = parseFloat(cs.fontSize), bold = parseInt(cs.fontWeight, 10) >= 700;
    return [ratio(text, b.bg), size >= 24 || (bold && size >= 18.66) ? 3 : 4.5];
  };
"""

AUDIT_JS = (
    r"""
async (phone) => {"""
    + _COLOR_JS
    + r"""
  const label = (el) => (el.getAttribute("aria-label") || el.innerText || el.value || el.getAttribute("title") || "").trim().replace(/\s+/g, " ").slice(0, 50);
  const out = { contrast: [], targets: [] };
  for (const el of document.querySelectorAll("body *")) {
    if (["SCRIPT", "STYLE", "SVG", "PATH", "NOSCRIPT"].includes(el.tagName.toUpperCase())) continue;
    const own = Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!own || !shown(el)) continue;
    if (el.closest("[aria-hidden='true'],[disabled],[aria-disabled='true']")) continue;
    const measured = contrastOf(el);
    if (!measured) continue;
    const [r, need] = measured;
    if (r < need) out.contrast.push(`${r.toFixed(1)}:1 (needs ${need}) "${el.innerText.trim().replace(/\s+/g, " ").slice(0, 40)}"`);
  }
  if (phone) {
    const sel = "a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=switch],[role=checkbox],[role=tab]";
    for (const el of document.querySelectorAll(sel)) {
      if (!shown(el)) continue;
      const r = el.getBoundingClientRect();
      // Skip links and visually hidden file inputs are 1px on purpose.
      if (r.width <= 2 && r.height <= 2) continue;
      // Weeks of days can't each be 44px: WCAG's 24px, and arrow keys too.
      if (el.dataset.day && Math.min(r.width, r.height) >= 24) continue;
      const small = Math.min(r.width, r.height);
      if (small < 44) out.targets.push(`${Math.round(r.width)}x${Math.round(r.height)} ${el.tagName.toLowerCase()} "${label(el)}"`);
    }
  }
  return out;
}
"""
)

# The contrast of one element's text, for steps that must not let a finding
# through (the audit above only reports).
CONTRAST_JS = (
    r"""
async (el) => {"""
    + _COLOR_JS
    + r"""
  const measured = contrastOf(el);
  return measured && { ratio: measured[0], need: measured[1], text: el.innerText.trim() };
}
"""
)


async def assert_readable(locator) -> None:
    """Fail if the element's text is below WCAG AA contrast (4.5:1, or 3:1 when large)."""
    found = await locator.evaluate(CONTRAST_JS)
    assert found, "couldn't measure the contrast"
    assert found["ratio"] >= found["need"], (
        f"{found['ratio']:.1f}:1 (needs {found['need']}) {found['text']!r}"
    )


async def unfold(page: Page, name: str):
    """Open a folded section of a person's page, if it isn't already open."""
    region = page.get_by_role("region", name=name, exact=True)
    fold = region.locator("details").first
    await expect(fold).to_be_visible(timeout=WAIT)
    if await fold.get_attribute("open") is None:
        await region.locator("summary").first.click()
    await expect(fold).to_have_attribute("open", "")
    return region


class Walk:
    def __init__(self, name: str, report: Report):
        self.name = name
        self.report = report
        self.pages: dict = {}
        self.errors: dict = {}
        self.console: dict = {}
        self.n = 0
        # Design checks that report, not fail: contrast, tap size, narrow screens.
        self.findings: dict = {}
        (OUT / name).mkdir(parents=True, exist_ok=True)

    def watch(self, who: str, page: Page) -> None:
        self.pages[who] = page
        self.errors[who] = []
        page.on("pageerror", lambda e: self.errors[who].append(str(e)))
        self.console[who] = []
        page.on(
            "console",
            lambda m: self.console[who].append(m.text[:400]) if m.type == "error" else None,
        )

    def note(self, kind: str, path: str, what: str) -> None:
        self.findings.setdefault((kind, path), set()).add(what)

    async def audit(self) -> None:
        for page in self.pages.values():
            try:
                found = await page.evaluate(AUDIT_JS, self.name == "phone")
            except Exception:
                continue
            path = re.sub(r"/[0-9a-f-]{16,}|/[A-Za-z0-9_-]{20,}", "/:id", urllib.parse.urlparse(page.url).path)
            for what in found["contrast"]:
                self.note("contrast", path, what)
            for what in found["targets"]:
                self.note("tap target under 44px", path, what)

    def print_findings(self) -> None:
        lines = [f"## Design checks: {self.name}", ""]
        for (kind, path), whats in sorted(self.findings.items()):
            lines.append(f"- {kind} on {path}: {len(whats)}")
            lines += [f"    - {w}" for w in sorted(whats)[:25]]
        text = "\n".join(lines) + "\n"
        print("=====FINDINGS\n" + text + "=====END FINDINGS", flush=True)
        with open(OUT / "findings.md", "a") as f:
            f.write(text + "\n")

    async def narrow(self, page: Page, paths: list) -> None:
        """Open each page at 320px wide (the smallest common phone) and note sideways scrolling."""
        size = page.viewport_size
        await page.set_viewport_size({"width": 320, "height": 640})
        try:
            for path in paths:
                try:
                    await page.goto(f"{WEB}{path}")
                    await page.wait_for_timeout(1500)
                    wide = await page.evaluate(
                        """() => {
                          const extra = document.documentElement.scrollWidth - innerWidth;
                          // The innermost elements that stick out past the right edge.
                          const out = Array.from(document.querySelectorAll('body *')).filter((el) => {
                            const r = el.getBoundingClientRect();
                            return r.width && r.right > innerWidth + 1;
                          });
                          const leaves = out.filter((el) => !out.some((o) => o !== el && el.contains(o)));
                          const name = leaves.slice(0, 3).map((el) =>
                            el.tagName.toLowerCase() + '.' + String(el.className || '').split(' ').slice(0, 3).join('.') +
                            ' "' + (el.innerText || el.getAttribute('placeholder') || el.getAttribute('aria-label') || '')
                              .trim().replace(/\\s+/g, ' ').slice(0, 30) + '" right=' + Math.round(el.getBoundingClientRect().right)
                          ).join('; ');
                          return [extra, name];
                        }"""
                    )
                    shown_path = re.sub(r"/[0-9a-f-]{16,}|/[A-Za-z0-9_-]{20,}", "/:id", path)
                    if wide[0] > 1:
                        self.note("320px sideways scroll", shown_path, f"{wide[0]}px too wide; widest: {wide[1]}")
                    else:
                        self.note("320px fits", shown_path, "ok")
                except Exception as exc:
                    self.note("320px check could not run", path, str(exc)[:120])
        finally:
            if size:
                await page.set_viewport_size(size)

    async def _shoot(self, label: str) -> None:
        for who, page in self.pages.items():
            try:
                await page.screenshot(path=str(OUT / self.name / f"{self.n:02d}-{label}-{who}.png"))
                if os.environ.get("E2E_LOG_SHOTS") and (self.name == "phone" or "FAILED" in label):
                    jpg = await page.screenshot(type="jpeg", quality=45, full_page=True)
                    print(f"=====SHOT {self.name}-{self.n:02d}-{label}-{who}.jpg", flush=True)
                    print(base64.b64encode(jpg).decode(), flush=True)
                    print("=====END", flush=True)
            except Exception:
                pass

    async def step(self, label: str, fn, critical: bool = False) -> bool:
        self.n += 1
        slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:50]
        before = {who: len(errs) for who, errs in self.errors.items()}
        try:
            await fn()
            # Content wider than the screen means sideways scrolling.
            for who, page in self.pages.items():
                wide = await page.evaluate(
                    "document.documentElement.scrollWidth - window.innerWidth"
                )
                if wide > 1:
                    raise AssertionError(
                        f"{who}'s page {page.url} is {wide}px wider than the window"
                    )
            new_errors = [
                f"{who}: {e}" for who, errs in self.errors.items() for e in errs[before.get(who, 0):]
            ]
            if new_errors:
                raise AssertionError("page errors: " + "; ".join(new_errors)[:600])
            await self._shoot(slug)
            await self.audit()
            self.report.add(self.name, label, True)
            return True
        except Exception as exc:
            await self._shoot(slug + "-FAILED")
            detail = f"{type(exc).__name__}: {exc}".strip()
            for who, page in self.pages.items():
                try:
                    tree = await page.locator("body").aria_snapshot()
                    (OUT / self.name / f"{self.n:02d}-{slug}-{who}.aria.txt").write_text(
                        f"{page.url}\n{tree}"
                    )
                    detail += f"\n    {who} at {page.url}"
                    for line in self.console.get(who, [])[-4:]:
                        detail += f"\n      console: {line}"
                    print(f"----- {who} page at {page.url} -----\n{tree[:6000]}\n-----", flush=True)
                except Exception:
                    pass
            self.report.add(self.name, label, False, detail[:1500])
            traceback.print_exc()
            if critical:
                raise Abort(label)
            return False


# ---------------------------------------------------------------------------
# Shared pieces of both passes
# ---------------------------------------------------------------------------


def mailed_link(to: str, subject: str, after: int = 0) -> str:
    """The link in the newest mail with this subject the app sent to an
    address (production run: the stand-in inbox in place of Resend)."""
    import json as _json

    deadline = time.time() + 15
    while time.time() < deadline:
        with urllib.request.urlopen(f"{INBOX}/emails?to={to}", timeout=5) as r:
            mails = [m for m in _json.loads(r.read()) if m["subject"] == subject][after:]
        if mails:
            found = re.search(r"https?://\S+", mails[-1]["text"])
            if found:
                return found.group(0)
        time.sleep(0.5)
    raise AssertionError(f'no "{subject}" mail reached {to}')


async def prep_seen_by(page: Page, state: dict) -> dict:
    """The private note and the file names this browser gets for the talk,
    asked of the real API with the browser's own cookie and the invite link.
    The invite page stops showing preparation once a talk ends, so the API is
    the only place left to look."""
    return await page.evaluate(
        """async ([id, token]) => {
          const q = `?invite_token=${encodeURIComponent(token)}`;
          const get = async (path) => {
            const r = await fetch(`/api/talks/${id}/${path}${q}`, { credentials: "include" });
            if (!r.ok) throw new Error(`${path}: ${r.status}`);
            return r.json();
          };
          const note = await get("prep");
          const files = await get("files");
          return { note: note.text, files: files.files.map((f) => f.name) };
        }""",
        [state["talk_id"], state["token"]],
    )


def _standin_session(status: str) -> None:
    """Set the stand-in WhatsApp gateway's session status (STOPPED, WORKING...)."""
    request = urllib.request.Request(
        f"{WAHA}/_standin/session",
        data=json.dumps({"status": status}).encode(),
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(request, timeout=5).close()


_WRITTEN = [0]


def choose_for_gemma(partner_id: str) -> None:
    """Have the one person tried with Gemma at Amazon, or nobody ("")."""
    request = urllib.request.Request(
        f"{WAHA}/_standin/choose",
        data=json.dumps({"partner_id": partner_id}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=5):
        pass


def reads_say_at_risk(said: bool) -> None:
    """Have the stand-in for the model say that someone may be at risk, or not."""
    request = urllib.request.Request(
        f"{WAHA}/_standin/risk",
        data=json.dumps({"said": said}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=5):
        pass


def whatsapp_message(chat_id: str, text: str, from_me: bool = False) -> dict:
    """Someone writes in a one-to-one WhatsApp chat on the linked phone: the
    stand-in adds it to that chat and posts the gateway's signed event."""
    # Each a second after the one before, so their order is never in doubt.
    _WRITTEN.append(max(int(time.time()) - 600, _WRITTEN[-1] + 1))
    ask = urllib.request.Request(
        f"{WAHA}/_standin/incoming",
        data=json.dumps({"chat_id": chat_id, "phone": chat_id.split("@")[0], "text": text,
                         "from_me": from_me, "timestamp": _WRITTEN[-1]}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(ask, timeout=15) as r:
        return json.loads(r.read())


def whatsapp_call(chat_id: str, video: bool = False) -> dict:
    """Someone calls the linked phone on WhatsApp."""
    ask = urllib.request.Request(
        f"{WAHA}/_standin/incoming",
        data=json.dumps({"group_id": chat_id, "phone": chat_id.split("@")[0], "text": "",
                         "call": "video" if video else "voice",
                         "timestamp": int(time.time())}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(ask, timeout=15) as r:
        return json.loads(r.read())


def whatsapp_reaction(
    chat_id: str, message_id: str, emoji: str, at: int, from_me: bool = False
) -> dict:
    """Someone reacts to a message on WhatsApp; an empty emoji takes it back."""
    ask = urllib.request.Request(
        f"{WAHA}/_standin/incoming",
        data=json.dumps({"chat_id": chat_id, "phone": chat_id.split("@")[0], "react_to": message_id,
                         "emoji": emoji, "from_me": from_me, "timestamp": at}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(ask, timeout=15) as r:
        return json.loads(r.read())


def waha_calls(op: str) -> list:
    """What Diadi asked of the stand-in WhatsApp gateway, oldest first."""
    import json as _json

    with urllib.request.urlopen(f"{WAHA}/_standin/calls", timeout=5) as r:
        return [c for c in _json.loads(r.read()) if c["op"] == op]


def waha_sent(chat_id: str, text: str) -> bool:
    deadline = time.time() + 15
    while time.time() < deadline:
        if any(c["chat_id"] == chat_id and c["text"] == text for c in waha_calls("send_text")):
            return True
        time.sleep(0.3)
    return False


def mail_count(to: str, subject: str) -> int:
    import json as _json

    with urllib.request.urlopen(f"{INBOX}/emails?to={to}", timeout=5) as r:
        return len([m for m in _json.loads(r.read()) if m["subject"] == subject])


async def sign_in_from(page: Page, email: str, name: str = "") -> None:
    if name:
        await page.locator("#sign-in-name").fill(name)
    await page.get_by_label("Email", exact=True).fill(email)
    before = mail_count(email, "Your Diadi sign-in link") if MODE == "production" else 0
    await page.get_by_role("button", name="Email me a sign-in link").click()
    await expect(page.get_by_text("Check your email")).to_be_visible(timeout=WAIT)
    if MODE == "production":
        # No link on the page in production: open the one in the mail.
        dev = page.get_by_role("link", name="Open the sign-in link (local development only)")
        assert await dev.count() == 0, "production showed the development sign-in link"
        await page.goto(mailed_link(email, "Your Diadi sign-in link", before))
    else:
        await page.get_by_role("link", name="Open the sign-in link (local development only)").click()


async def choose_a_voice(page: Page, name: str) -> None:
    """The six voices, one clip at a time, and a choice made by keyboard."""
    # Sound can't be heard here, and WebKit on Linux may not decode MP3: the
    # clips are fetched, and playing them is a stand-in that never ends.
    await page.evaluate(
        """() => {
            window.clips = [];
            HTMLMediaElement.prototype.play = function () {
                window.clips.push(this);
                this.sounding = true;
                return Promise.resolve();
            };
            HTMLMediaElement.prototype.pause = function () { this.sounding = false; };
        }"""
    )
    voices = page.get_by_role("radiogroup", name="Which voice should it have?")
    await expect(voices.get_by_role("radio")).to_have_count(6)
    # Nobody has chosen, so it is the Neutral Mediator's own.
    await expect(voices.get_by_role("radio", name=re.compile("^Jacqueline"))).to_be_checked()
    await voices.get_by_role("button", name="Play Alfie").click()
    await expect(voices.get_by_role("button", name="Stop Alfie")).to_be_visible()
    await voices.get_by_role("button", name=f"Play {name}").press("Enter")
    await expect(voices.get_by_role("button", name=f"Stop {name}")).to_be_visible()
    await expect(voices.get_by_role("button", name="Play Alfie")).to_be_visible()
    sounding = await page.evaluate("window.clips.filter((c) => c.sounding).map((c) => c.src)")
    assert len(sounding) == 1 and sounding[0].endswith(f"/voices/{name.lower()}.mp3"), sounding
    await voices.get_by_role("button", name=f"Stop {name}").click()
    assert not await page.evaluate("window.clips.some((c) => c.sounding)")
    # Playing isn't choosing.
    await expect(voices.get_by_role("radio", name=re.compile("^Jacqueline"))).to_be_checked()
    for clip in await voices.get_by_role("button", name=re.compile("^Play ")).all():
        voice = (await clip.get_attribute("aria-label")).removeprefix("Play ").lower()
        answer = await page.request.get(f"{WEB}/voices/{voice}.mp3")
        assert answer.ok and "audio" in answer.headers["content-type"], (voice, answer.status)
    # Arrow keys move between the voices: Jacqueline, Saira, Ailsa.
    await voices.get_by_role("radio", name=re.compile("^Jacqueline")).focus()
    await page.keyboard.press("ArrowDown")
    await page.keyboard.press("ArrowDown")
    await expect(voices.get_by_role("radio", name=re.compile(f"^{name}"))).to_be_checked()


async def open_setting(page: Page, label: str) -> None:
    """Open one of the things already set on the call setup screen."""
    row = page.get_by_role("button", name=re.compile(f"^{re.escape(label)}: "))
    await expect(row).to_be_visible(timeout=WAIT)
    if await row.get_attribute("aria-expanded") == "false":
        await row.click()
    await expect(row).to_have_attribute("aria-expanded", "true")


async def make_talk(
    page: Page, walk: Walk, state: dict, anonymous: bool = False, sound: bool = False
) -> None:
    async def what_is_missing():
        await page.goto(f"{WEB}/hub")
        # The way in most people take: Call on a computer, New > Call on a phone.
        new = page.get_by_role("button", name="New message or call")
        call = page.get_by_role("link", name="Call", exact=True)
        await expect(new.or_(call).locator("visible=true").first).to_be_visible(timeout=WAIT)
        if await new.is_visible():
            await new.click()
        await shown(call).click()
        await page.wait_for_url("**/talks/new", timeout=WAIT)
        await expect(page.get_by_role("heading", name="Set up a call")).to_be_visible(timeout=WAIT)
        # Only a person and a meeting are asked for; the rest is already set.
        await expect(page.get_by_role("button", name="Goal: Talk things through together")).to_be_visible(
            timeout=WAIT
        )
        await expect(
            page.get_by_role("button", name="What's kept: Transcript only, for 30 days")
        ).to_be_visible()
        await expect(page.get_by_role("button", name="Facilitator: Neutral")).to_be_visible()
        # Quiet by default: insults and the five-minute line, nothing else.
        await expect(
            page.get_by_role("button", name="When Diadi may step in: If it gets insulting, and 1 more")
        ).to_be_visible()
        await expect(page.get_by_role("button", name="Voice: Jacqueline")).to_be_visible()
        # There is no call yet, so there is no invite link to copy.
        assert "/invite/" not in await page.content(), "setup showed an invite link before there was a call"
        go = page.get_by_role("button", name="Continue to call prep")
        await go.click()
        await expect(page.get_by_text("Add the name of the person you'll talk with.")).to_be_visible()
        await expect(page.locator("#partnerName")).to_be_focused()
        await page.locator("#partnerName").fill("Bob")
        await page.locator("#meeting-link").fill("https://example.com/call")
        await go.click()
        await expect(page.locator("#meeting-link-error")).to_contain_text("Google Meet, Zoom or Teams")
        await expect(page.locator("#meeting-link")).to_be_focused()
        # The platform comes from the link; nobody has to say it.
        await page.locator("#meeting-link").fill(MEETING)
        await expect(page.locator("#meeting-link-hint")).to_contain_text("Google Meet")
        await expect(page.get_by_role("link", name="Open it to check")).to_have_attribute("href", MEETING)

    async def set_up():
        await open_setting(page, "Your name")
        await page.locator("#creatorName").fill("Alice")
        await open_setting(page, "About the two of you")
        await page.locator("#relationshipContext").fill("Co-founders, three years in")
        await open_setting(page, "Goal")
        await page.locator("#goal").fill(GOAL)
        await open_setting(page, "When")
        await page.get_by_role("button", name="15 min").click()
        # The kind of call only presets the rows, and the default is what they show.
        disagreement = page.get_by_role("button", name="Working through a disagreement")
        await expect(disagreement).to_have_attribute("aria-pressed", "true")
        await page.get_by_role("button", name="Deciding something").click()
        await expect(page.get_by_role("button", name="Facilitator: Decision Catalyst")).to_be_visible()
        await disagreement.click()
        await expect(page.get_by_role("button", name="Facilitator: Neutral")).to_be_visible()
        # The kind of call never changes when Diadi may step in: each person picks.
        await open_setting(page, "When Diadi may step in")
        await expect(page.get_by_text("Neither of you sees the other")).to_be_visible()
        for name, ticked in (
            ("If it gets insulting", True),
            ("When five minutes are left", True),
            ("After a long silence", False),
            ("To open the call by asking each of us a question", False),
        ):
            box = page.get_by_role("checkbox", name=name)
            await (expect(box).to_be_checked() if ticked else expect(box).not_to_be_checked())
        await page.get_by_role("checkbox", name="To open the call by asking each of us a question").check()
        # A long silence too: Bob ticks it as well, so the quiet-moment card shows.
        await page.get_by_role("checkbox", name="After a long silence").check()
        if sound:
            await open_setting(page, "What's kept")
            await page.get_by_role("button", name="Sound and transcript", exact=True).click()
        await open_setting(page, "Voice")
        await choose_a_voice(page, "Ailsa")
        # Closed, the row still says and plays the voice.
        await page.get_by_role("button", name="Voice: Ailsa").click()
        await expect(page.get_by_role("radiogroup", name="Which voice should it have?")).to_have_count(0)
        await expect(page.get_by_role("button", name="Play Ailsa")).to_be_visible()
        await open_setting(page, "Privacy and behaviour")
        # Privacy and live analysis switches: "Don't use our names" starts off, the
        # two live analysis switches start on.
        anon = page.get_by_role("switch", name="Don't use our names")
        await expect(anon).to_have_attribute("aria-checked", "false")
        for name in ("Room tone", "Talking time"):
            await expect(page.get_by_role("switch", name=name)).to_have_attribute("aria-checked", "true")
        await anon.click()
        await expect(anon).to_have_attribute("aria-checked", "true")
        if not anonymous:
            await anon.click()
            await expect(anon).to_have_attribute("aria-checked", "false")
        await _midshot(page, walk, "setup")
        async with page.expect_response(
            lambda r: r.url.rstrip("/").endswith("/talks") and r.request.method == "POST"
        ) as created:
            await page.get_by_role("button", name="Continue to call prep").click()
        body = await (await created.value).json()
        assert (await created.value).status == 201, body
        # The create response holds only ids; the switches are in the request.
        facilitator = (await created.value).request.post_data_json["facilitator"]
        assert facilitator["anonymous_mode"] is anonymous, facilitator
        assert facilitator["sentiment_analysis"] and facilitator["tension_alerts"], facilitator
        assert facilitator["dialogue_equity"], facilitator
        # For older calls only: what both pick is what counts.
        assert facilitator["activity"] == "background", facilitator
        assert (await created.value).request.post_data_json["step_in"] == [
            "insults",
            "time",
            "silence",
            "lead",
        ]
        assert facilitator["kind"] == "disagreement", facilitator
        assert facilitator["voice"] == "ailsa", facilitator
        sent = (await created.value).request.post_data_json
        assert (sent["platform"], sent["meeting_url"]) == ("meet", MEETING), sent
        assert (sent["goal"], sent["duration_minutes"]) == (GOAL, 15), sent
        keep = "sound" if sound else "transcript"
        assert sent["recording"] == {"keep": keep, "days": 30}, sent
        state["anonymous"] = anonymous
        state["keep"] = keep
        state["talk_id"] = body["id"]
        state["token"] = body["invite_token"]
        await page.wait_for_url(f"**/talks/{state['talk_id']}", timeout=WAIT)

    async def waiting_room():
        await expect(page.get_by_role("heading", name="Call prep")).to_be_visible(timeout=WAIT)
        await expect(shown(page.get_by_text(re.compile(r"Waiting for Bob")))).to_be_visible(timeout=WAIT)

    async def its_links():
        # Two links, each named for what it is. The invite link is the call's own.
        links = page.get_by_role("region", name="Links for this call")
        invite = links.get_by_role("textbox", name="Invite link")
        await expect(invite).to_have_value(f"{WEB}/invite/{state['token']}")
        await expect(links.get_by_role("textbox", name="Meeting link")).to_have_value(MEETING)
        # Agreeing to the recording comes first, then sending the invite.
        await expect(page.get_by_role("heading", name="1. Agree to the recording")).to_be_visible()
        await expect(page.get_by_role("heading", name="2. Send the invite")).to_be_visible()
        # The message is theirs to change and send: a name and the link.
        message = links.get_by_role("textbox", name="Message to Bob")
        await expect(message).to_have_value(
            f"Hi Bob, I've set up a call for us on Diadi: {WEB}/invite/{state['token']}"
        )
        send = links.get_by_role("link", name="Send on WhatsApp")
        href = await send.get_attribute("href")
        assert href.startswith("https://wa.me/") and state["token"] in urllib.parse.unquote(href), href
        await expect(links.get_by_role("link", name="Open meeting")).to_have_attribute("href", MEETING)
        await expect(links).to_contain_text("Let Diadi in only when everyone there knows.")
        state["invite_link"] = await invite.input_value()
        # It opens for the person who set the call up, too.
        tab = await page.context.new_page()
        try:
            await tab.goto(state["invite_link"])
            await expect(shown(tab.get_by_role("heading", name="You're Invited."))).to_be_visible(timeout=WAIT)
            # A call that is only set up isn't counted on Bob's page.
            await tab.goto(f"{WEB}/partners")
            await open_person(tab, "Bob")
            calls = tab.get_by_role("region", name="Calls together", exact=True)
            await expect(calls.locator("summary").first).to_contain_text("None held yet", timeout=WAIT)
        finally:
            await tab.close()

    await walk.step("Alice opens New > Call: one screen, which says what is missing", what_is_missing, True)
    await walk.step("Alice sets up the call", set_up, True)
    await walk.step("Alice's talk page says it is waiting for Bob", waiting_room)
    await walk.step("Call prep shows the invite link and the meeting link, and both work", its_links)


async def answer_safety_question(page: Page, other_sees: str) -> None:
    """The private question before a call: saying yes shows where to turn, and
    the answer goes nowhere."""
    changed = []

    def note_request(request) -> None:
        if request.method != "GET":
            changed.append(request.url)

    address = page.url
    page.on("request", note_request)
    question = shown(page.get_by_test_id("safety-question"))
    await question.locator("summary").click()
    await expect(question).to_contain_text("Your answer isn't saved or shown to anyone.")
    await question.get_by_role("button", name="Yes").click()
    await expect(question).to_contain_text("You don't have to have this call.")
    await expect(question).to_contain_text("1-800-799-7233")
    await expect(question).to_contain_text(other_sees)
    await question.locator("summary").click()
    page.remove_listener("request", note_request)
    assert not changed, changed
    assert page.url == address, page.url


async def invite_and_start(alice: Page, bob: Page, walk: Walk, state: dict, bot: StandinBot) -> None:
    async def bob_accepts():
        await bob.goto(state["invite_link"])
        await expect(shown(bob.get_by_role("heading", name="You're Invited."))).to_be_visible(timeout=WAIT)
        await expect(shown(bob.get_by_test_id("what-facilitated-means"))).to_contain_text("Diadi, an AI, joins the two of you")
        # It stays quiet unless both let it step in, and Bob chooses for himself.
        await expect(shown(bob.get_by_test_id("what-facilitated-means"))).to_contain_text(
            "It stays quiet unless you call on it, or you both let it step in."
        )
        await expect(shown(bob.get_by_text(GOAL))).to_be_visible()
        await _midshot(bob, walk, "invite")
        await answer_safety_question(bob, "They can see if you decline")
        await shown(bob.get_by_placeholder("Enter your name")).fill("Bob")
        # Accepting needs their own agreement to the recording.
        await expect(shown(bob.get_by_test_id("recording-facts"))).to_contain_text("MeetingBaas")
        # Who processes it is in view too; only the rest is under "More".
        for said in ("Deepgram", "OpenAI", "Cartesia", "for 30 days"):
            await expect(shown(bob.get_by_test_id("recording-facts"))).to_contain_text(said)
        heading = (
            "only the transcript is kept"
            if state["keep"] == "transcript"
            else "The sound of this call is recorded"
        )
        await expect(shown(bob.get_by_test_id("recording-facts"))).to_contain_text(heading)
        kept = shown(bob.get_by_text("keeps the call's details"))
        await expect(bob.get_by_text("keeps the call's details").locator("visible=true")).to_have_count(0)
        await shown(bob.get_by_text("More", exact=True)).click()
        await expect(kept).to_be_visible()
        await shown(bob.get_by_role("button", name="Accept", exact=True)).click()
        await expect(shown(bob.get_by_role("alert").filter(has_text="agree to the recording"))).to_be_visible()
        await shown(bob.get_by_role("checkbox", name=re.compile("recorded and transcribed"))).check()
        # "Remember our calls" is a box of its own: unticked, and not needed.
        await expect(shown(bob.get_by_role("checkbox", name=re.compile("Remember our calls")))).not_to_be_checked()
        # Bob answers the step-in question for himself; Alice's answer isn't shown.
        await expect(shown(bob.get_by_text("When may Diadi step in without being asked?"))).to_be_visible()
        await expect(shown(bob.get_by_role("checkbox", name="If it gets insulting"))).to_be_checked()
        await expect(
            shown(bob.get_by_role("checkbox", name="To open the call by asking each of us a question"))
        ).not_to_be_checked()
        await shown(bob.get_by_role("checkbox", name="After a long silence")).check()
        await shown(bob.get_by_role("button", name="Accept", exact=True)).click()
        await expect(bob.get_by_role("heading", name="You're All Set!")).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_role("link", name="Open the meeting")).to_have_attribute("href", MEETING)

    async def prep():
        chat = "[12/01/26, 09:14] Bob: Can we talk about the launch plan this week?\n"
        # Bob shares a chat export and keeps a private note.
        await bob.locator("#add-file-shared").set_input_files(
            {"name": "WhatsApp Chat.txt", "mimeType": "text/plain", "buffer": chat.encode()}
        )
        shared_bob = bob.get_by_test_id("shared-files")
        await expect(shared_bob.get_by_text("WhatsApp Chat.txt")).to_be_visible(timeout=WAIT)
        note = "I want to say I'm stretched thin."
        state["bob_note"] = note
        await bob.locator("#prep-note").fill(note)
        await bob.get_by_role("button", name="Save notes").click()
        await expect(bob.get_by_test_id("private-prep").get_by_text("Saved", exact=True)).to_be_visible(
            timeout=WAIT
        )
        await bob.reload()
        await expect(bob.locator("#prep-note")).to_have_value(note, timeout=WAIT)
        # Alice sees the shared file, not Bob's note, and adds a private file of her own.
        await alice.reload()
        shared_alice = alice.get_by_test_id("shared-files")
        await expect(shared_alice.get_by_text("WhatsApp Chat.txt")).to_be_visible(timeout=WAIT)
        await expect(alice.locator("#prep-note")).to_have_value("")
        await alice.locator("#add-file-private").set_input_files(
            {"name": "my notes.md", "mimeType": "text/markdown", "buffer": b"Ask about the timeline"}
        )
        await expect(alice.get_by_test_id("private-prep").get_by_text("my notes.md")).to_be_visible(
            timeout=WAIT
        )
        await expect(shared_alice.get_by_text("my notes.md")).to_have_count(0)
        await bob.reload()
        await expect(shared_bob.get_by_text("WhatsApp Chat.txt")).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_text("my notes.md")).to_have_count(0)

    async def get_ready():
        """Talk setup extras (session_setup_identity_11, _12, _7, _2, _4).
        Bob wasn't brought in from WhatsApp, so nothing is read from a chat."""
        await alice.get_by_role("link", name=re.compile("Get ready with Diadi")).click()
        await alice.wait_for_url(re.compile(r".*/talks/[A-Za-z0-9_-]+/prepare$"), timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Get ready")).to_be_visible(timeout=WAIT)
        # What Diadi reads to help is said before anything is asked of it.
        await expect(alice.get_by_text("Diadi reads your private notes and any WhatsApp chat with Bob")).to_be_visible()
        await answer_safety_question(alice, "They can tell if the call doesn't happen.")
        await alice.get_by_role("button", name="Look for where it could get hard").click()
        point = alice.get_by_role("article", name="Timing")
        await expect(point).to_contain_text("Could we pick a date", timeout=WAIT)
        await expect(alice.get_by_test_id("friction-basis")).to_contain_text("Bob's own words aren't part of this")
        assert "%" not in await alice.get_by_role("main").inner_text()
        await _midshot(alice, walk, "get-ready")

        await alice.get_by_role("tab", name="Opening lines").click()
        await alice.get_by_role("button", name="Suggest opening lines").click()
        lines = alice.get_by_role("list", name="Suggested opening lines").get_by_role("listitem")
        await expect(lines).to_have_count(3, timeout=WAIT)
        await lines.first.get_by_role("button", name="Add to my notes").click()
        await expect(lines.first.get_by_role("button", name="Added to your notes")).to_be_visible(timeout=WAIT)
        await alice.get_by_role("button", name="Warmer").click()
        await expect(alice.get_by_text("I'm glad we're doing this.")).to_be_visible(timeout=WAIT)

        await alice.get_by_role("tab", name="Draft and check").click()
        await alice.get_by_label("What you want to say").fill(
            "Bob, it feels like you don't care about my time when plans change."
        )
        await alice.get_by_role("button", name="Check how it might land").click()
        landing = alice.get_by_role("region", name="How it might land")
        await expect(landing).to_contain_text("Needs care", timeout=WAIT)
        await expect(landing).to_contain_text("Strong")
        await _midshot(alice, walk, "tone-check")
        await alice.get_by_role("button", name="Use this change").click()
        await expect(alice.get_by_label("What you want to say")).to_have_value(
            re.compile("I feel stretched when plans change late")
        )
        await alice.get_by_role("button", name="Keep in my private notes").click()
        await expect(alice.get_by_role("button", name="Kept in your notes")).to_be_visible(timeout=WAIT)

        await alice.get_by_role("link", name="Back to the call").click()
        await alice.wait_for_url(re.compile(r".*/talks/[A-Za-z0-9_-]+$"), timeout=WAIT)
        note = alice.locator("#prep-note")
        await expect(note).to_have_value(re.compile("Opening line: "), timeout=WAIT)
        await expect(note).to_have_value(re.compile("I feel stretched when plans change late"))

        # Bob gets ready from his invite page; his never reads anyone's chat.
        await bob.get_by_role("link", name=re.compile("Get ready with Diadi")).click()
        await bob.wait_for_url(re.compile(r".*/invite/[^/]+/prepare$"), timeout=WAIT)
        await expect(bob.get_by_text("For your call with Alice")).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_text("Diadi reads your private notes. Nothing here reaches Alice")).to_be_visible()
        await bob.get_by_role("button", name="Look for where it could get hard").click()
        await expect(bob.get_by_test_id("friction-basis")).to_contain_text("Alice's own words aren't part of this", timeout=WAIT)
        await bob.get_by_role("link", name="Back to the call").click()
        await bob.wait_for_url(re.compile(r".*/invite/[^/]+$"), timeout=WAIT)

    async def rehearses():
        """Rehearsal (session_setup_identity_15, _10, _17): Diadi plays Bob,
        always labelled as a rehearsal."""
        talk_url = alice.url
        await alice.goto(f"{talk_url}/prepare")
        await alice.get_by_role("link", name=re.compile("Rehearse with Diadi")).click()
        await alice.wait_for_url(re.compile(r".*/talks/[A-Za-z0-9_-]+/rehearse$"), timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Rehearse")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text("It's a rehearsal, not Bob")).to_be_visible()
        await alice.get_by_role("radio", name=re.compile("Pushes back")).click()
        await alice.get_by_role("radio", name=re.compile("^More")).click()
        await alice.get_by_role("radio", name=re.compile("A hard moment")).click()
        await _midshot(alice, walk, "rehearsal-setup")
        await alice.get_by_role("button", name="Start rehearsal").click()
        lines = alice.get_by_role("list", name="Rehearsal").get_by_role("listitem")
        await expect(lines.first).to_contain_text("Diadi as Bob", timeout=WAIT)
        await expect(lines.first).to_contain_text("not sure March 3 works")
        await expect(alice.get_by_test_id("rehearsal-label")).to_contain_text(
            "A rehearsal: Diadi is playing Bob, not Bob."
        )
        await alice.get_by_label("What you say").fill("It matters to me that we pick a date today.")
        await alice.get_by_role("button", name="Send").click()
        await expect(alice.get_by_test_id("coaching-note")).to_contain_text("Naming what matters", timeout=WAIT)
        await expect(alice.get_by_text("Could we at least agree what would make us move it?")).to_be_visible()
        assert "%" not in await alice.get_by_role("main").inner_text()
        await _midshot(alice, walk, "rehearsal")
        await alice.goto(talk_url)
        await expect(alice.get_by_role("link", name=re.compile("Get ready with Diadi"))).to_be_visible(timeout=WAIT)

    async def alice_starts():
        # Alice agrees to the recording too; until then there's no starting.
        await expect(shown(alice.get_by_text("Almost ready."))).to_be_visible(timeout=20_000)
        await _midshot(alice, walk, "recording-agreement")
        await alice.get_by_role("checkbox", name=re.compile("recorded and transcribed")).check()
        remember = alice.get_by_role("checkbox", name=re.compile("Remember our calls"))
        await expect(remember).not_to_be_checked()
        await remember.check()
        await alice.get_by_role("button", name="Agree", exact=True).click()
        await expect(shown(alice.get_by_text("You are Ready."))).to_be_visible(timeout=20_000)
        async with alice.expect_response(
            lambda r: r.url.endswith(f"/talks/{state['talk_id']}/start")
        ) as started:
            await shown(alice.get_by_role("button", name="Start Call")).click()
        body = await (await started.value).json()
        assert (await started.value).status == 200, body
        assert "client_id" not in body and "bot_id" not in body, body
        import json as _json

        # A test-only route, behind the server's API key like the bot API.
        lookup = urllib.request.Request(
            f"{API}/_standin/talks/{state['talk_id']}/bot",
            headers={"x-meeting-baas-api-key": "standin"},
        )
        with urllib.request.urlopen(lookup) as r:
            state["client_id"] = _json.loads(r.read())["client_id"]
        assert state["client_id"], "the stand-in server has no bot for this talk"
        await alice.wait_for_url(f"**/talks/{state['talk_id']}/live", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Call with Bob")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text(re.compile(r"This call (hasn't started|has ended)"))).to_have_count(0)
        await expect(alice.get_by_text("Diadi is listening")).to_be_visible()

    async def bob_during():
        await bob.reload()
        await expect(bob.get_by_text("Your call is under way. Join with the meeting link.")).to_be_visible(
            timeout=WAIT
        )
        await expect(bob.get_by_role("link", name="Open the meeting")).to_be_visible()
        # Nothing to fill in during a call, and the folded help is there.
        await expect(bob.get_by_label("Your WhatsApp number")).to_have_count(0)
        await expect(bob.get_by_text("If you don't feel safe")).to_be_visible()

    async def bot_talks():
        await bot.connect(state["client_id"])
        talk_id = state["talk_id"]
        await bot.send(
            {"type": "ai_status", "data": {"status": "intervening"}, "session_id": talk_id},
            {"type": "speaker_durations", "data": {"durations_ms": {"0": 42000, "1": 18000}}, "session_id": talk_id},
        )
        await expect(
            alice.get_by_role("status", name=re.compile(r"Diadi speaking", re.I))
        ).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_role("progressbar", name="Talk balance").first).to_be_visible(timeout=WAIT)
        # The balance is in words, for the eye and for a screen reader.
        bar = alice.get_by_role("progressbar", name="Talk balance").first
        await expect(bar).to_have_attribute("aria-valuetext", "Uneven", timeout=WAIT)
        await expect(alice.get_by_text("Uneven", exact=True).first).to_be_visible()
        await expect(alice.get_by_text(re.compile(r"\d%"))).to_have_count(0)
        await _midshot(alice, walk, "live-room")
        # Speaking timer from the same durations.
        await expect(alice.get_by_test_id("speaking-timer")).to_contain_text("0:42 speaking", timeout=WAIT)
        if state.get("anonymous"):
            await expect(alice.get_by_test_id("anonymous-note")).to_be_visible()
            await expect(alice.get_by_text("Person A", exact=True).first).to_be_visible(timeout=WAIT)
        # Room tone from the bot's tension reading.
        await bot.send({"type": "tension", "data": {"level": 0.9}, "session_id": talk_id})
        await expect(alice.get_by_test_id("room-tone")).to_contain_text("Tense", timeout=WAIT)
        # A status the screen doesn't know (this broke the whole page before).
        await bot.send({"type": "ai_status", "data": {"status": "thinking"}, "session_id": talk_id})
        await expect(
            alice.get_by_role("status", name=re.compile(r"Diadi ready", re.I))
        ).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Call with Bob")).to_be_visible()
        await bot.send({"type": "ai_status", "data": {"status": "listening"}, "session_id": talk_id})
        await expect(
            alice.get_by_role("status", name=re.compile(r"Diadi listening", re.I))
        ).to_be_visible(timeout=WAIT)

    async def nudge_on_silence():
        # Nobody has spoken since the talk time arrived; after 15 seconds the
        # facilitator offers a quiet prompt on screen.
        dialog = alice.get_by_role("dialog")
        await expect(dialog).to_contain_text("Taking a moment", timeout=40_000)
        # Bob's page shows the same card, in the page: Pause and End stay usable.
        card = bob.get_by_role("region", name="A note from your facilitator")
        await expect(card).to_contain_text("Taking a moment")
        await expect(bob.get_by_role("button", name="Pause the facilitator")).to_be_enabled()
        await dialog.get_by_role("button", name="Continue").first.click()
        await expect(dialog).to_have_count(0, timeout=WAIT)

    async def pause_reaches_bot():
        # Either person stops the facilitator at once; it comes back only when
        # both agree (PRD 7.6). Alice pauses and asks; Bob agrees.
        since = len(bot.received)
        # Pausing asks first (session_setup_identity_21); Cancel leaves it on.
        await alice.get_by_role("button", name="Pause Diadi").click()
        confirm = alice.get_by_role("alertdialog", name="Pause the facilitator?")
        await expect(confirm).to_contain_text("both agree", timeout=WAIT)
        await _midshot(alice, walk, "pause-confirm")
        await confirm.get_by_role("button", name="Cancel").click()
        await expect(confirm).to_have_count(0)
        await expect(alice.get_by_text("Diadi is listening")).to_be_visible()
        await alice.get_by_role("button", name="Pause Diadi").click()
        await confirm.get_by_role("button", name="Pause it").click()
        await expect(alice.get_by_text("Diadi is paused")).to_be_visible(timeout=WAIT)
        assert await bot.wait_for(b"pause", since, 10), "the bot never got the pause"
        since = len(bot.received)
        await alice.get_by_role("button", name="Resume Diadi").click()
        await expect(alice.get_by_role("button", name="Waiting for agreement")).to_be_visible(timeout=WAIT)
        assert not await bot.wait_for(b"resume", since, 2), "the bot resumed on one person's say-so"
        await bob.goto(f"{WEB}/invite/{state['token']}")
        await expect(bob.get_by_text(re.compile(r"wants to bring the facilitator back"))).to_be_visible(timeout=WAIT)
        await bob.get_by_role("button", name="Agree to resume").click()
        assert await bot.wait_for(b"resume", since, 10), "the bot never got the resume"
        await expect(alice.get_by_text("Diadi is listening")).to_be_visible(timeout=WAIT)

    async def bob_pauses_from_invite():
        # The invited partner can stop the facilitator too, from the invite
        # page, and Alice then agrees to bring it back from the live page.
        await bob.goto(f"{WEB}/invite/{state['token']}")
        pause = bob.get_by_role("button", name="Pause the facilitator")
        await expect(pause).to_be_enabled(timeout=WAIT)
        # The button shows as soon as the talk loads, while the account and
        # WhatsApp parts are still loading and re-rendering the page. On the
        # phone pass a tap in that moment once sent nothing, so wait for the
        # page to settle, as a person would, and tie the tap to its request.
        await bob.wait_for_load_state("networkidle")
        since = len(bot.received)

        def is_pause(request) -> bool:
            return request.method == "POST" and "/pause" in request.url

        try:
            async with bob.expect_request(is_pause, timeout=5_000):
                await pause.click()
        except PlaywrightTimeoutError:
            # Still lost: tap again so the rest of the walk runs, and say so
            # in the findings rather than hiding it.
            walk.note("lost tap", "/invite/:id", "Pause the facilitator sent no request; tapped again")
            async with bob.expect_request(is_pause, timeout=WAIT):
                await pause.click()
        assert await bot.wait_for(b"pause", since, 10), "the bot never got Bob's pause"
        await expect(bob.get_by_role("button", name="Resume the facilitator")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text("Diadi is paused")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text(re.compile(r"paused the facilitator"))).to_be_visible(timeout=WAIT)
        since = len(bot.received)
        await bob.get_by_role("button", name="Resume the facilitator").click()
        await expect(bob.get_by_role("button", name="Waiting for agreement")).to_be_visible(timeout=WAIT)
        assert not await bot.wait_for(b"resume", since, 2), "the bot resumed on Bob's say-so alone"
        await alice.get_by_role("button", name="Agree to Resume").click()
        assert await bot.wait_for(b"resume", since, 10), "the bot never got the resume"
        await bob.reload()
        await expect(bob.get_by_role("button", name="Pause the facilitator")).to_be_visible(timeout=WAIT)

    await walk.step("Bob opens the invite and accepts", bob_accepts, True)
    await walk.step("Bob shares a chat export and keeps a private note; Alice adds a private file", prep)
    await walk.step("Alice gets ready: where it could get hard, opening lines and a tone check", get_ready)
    await walk.step("Alice rehearses with Diadi playing Bob, labelled as a rehearsal", rehearses)
    await walk.step("Alice sees Bob is ready and starts the talk", alice_starts, True)
    await walk.step("Bob's invite page gives him the meeting link during the talk", bob_during)
    await walk.step("The bot joins and Alice sees its status and the talk balance", bot_talks)
    await walk.step("A quiet moment brings an on-screen nudge", nudge_on_silence)
    await walk.step("Pause reaches the bot at once; resume waits for both", pause_reaches_bot)
    await walk.step("Bob can pause from his invite page, and Alice agrees to resume", bob_pauses_from_invite)


async def spoken_nudge(
    alice: Page, bob: Page, walk: Walk, state: dict, bot: StandinBot
) -> None:
    async def run():
        # Both left put-downs ticked, the one thing it steps in for unasked here
        # (rising tension is never offered). Each put-down is called out aloud,
        # one step further each time; the fourth offers a break.
        dialog = alice.get_by_role("dialog")
        steps = (b"ang on", b"Same for both", b"Let me try", b"take a break")
        for n, said in enumerate(steps):
            if n:
                await alice.wait_for_timeout(21_000)  # InterventionEngine.CONDUCT_GAP
            since = len(bot.received)
            await bot.send(
                {"type": "conduct", "data": {"kind": "insult", "speaker": "Bob"}, "session_id": state["talk_id"]}
            )
            assert await bot.wait_for(said, since, 10), f"put-down {n + 1} wasn't called out aloud"
            # Clear the cards before the break one.
            for _ in range(3):
                await expect(dialog).to_be_visible(timeout=WAIT)
                if await dialog.get_by_role("button", name="Let's take a break").count():
                    break
                await dialog.get_by_role("button", name=re.compile("^(Understood|Continue|Got it|Skip)$")).first.click()
                await alice.wait_for_timeout(500)
                if not await dialog.count():
                    break
        await expect(dialog.get_by_role("button", name="Let's take a break")).to_be_visible(timeout=WAIT)
        await _midshot(alice, walk, "break-card")
        # The break really pauses Diadi, for both of them.
        since = len(bot.received)
        await dialog.get_by_role("button", name="Let's take a break").click()
        assert await bot.wait_for(b"pause", since, 10), "the break button didn't pause Diadi"
        assert await bot.wait_for(b"take a break", since, 10), "Diadi never said it was a break"
        await expect(alice.get_by_text("Diadi is paused")).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_role("button", name="Resume the facilitator")).to_be_visible(timeout=WAIT)
        # Both agree to come back, so the rest of the call runs as before.
        since = len(bot.received)
        await bob.get_by_role("button", name="Resume the facilitator").click()
        await alice.get_by_role("button", name="Agree to Resume").click()
        assert await bot.wait_for(b"resume", since, 10), "the bot never got the resume"
        await expect(alice.get_by_text("Diadi is listening")).to_be_visible(timeout=WAIT)

    await walk.step("Put-downs are called out aloud, step by step; the break card pauses Diadi", run)


# What Alice writes down after the call.
AGREED = ("Launch on March 3", "Friday check-ins", "Alice drafts the launch plan by Friday")


async def end_and_recap(alice: Page, walk: Walk, state: dict, bot: StandinBot) -> None:
    async def end():
        await alice.get_by_role("button", name="End Call").click()
        await alice.wait_for_url(f"**/talks/{state['talk_id']}", timeout=WAIT)
        await expect(alice.get_by_text("CALL SUMMARY")).to_be_visible(timeout=60_000)
        # Both agreed to it, so the summary is written from the transcript and
        # says AI wrote it. What it lists was said; what nobody said is dropped.
        await expect(alice.get_by_text("You talked about which weekend to go for.")).to_be_visible(
            timeout=WAIT * 2
        )
        await expect(alice.get_by_text("AI wrote this from the call's transcript.")).to_be_visible()
        await expect(alice.get_by_text("Settle on the second weekend").first).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text("Bob books the room").first).to_be_visible()
        await expect(alice.get_by_text("Bob pays for the flights")).to_have_count(0)
        transcript = alice.get_by_test_id("transcript")
        await expect(transcript).to_contain_text("let's settle the second weekend", timeout=WAIT * 2)
        await expect(transcript).to_contain_text("Diadi deletes it on")
        if state["keep"] == "transcript":
            # Only the transcript was to be kept: the rest is asked to be deleted.
            for _ in range(30):
                answer = await alice.request.get(
                    f"{API}/_standin/talks/{state['talk_id']}/bot",
                    headers={"x-meeting-baas-api-key": "standin"},
                )
                if (await answer.json())["deletion_asked"]:
                    break
                await alice.wait_for_timeout(500)
            else:
                raise AssertionError("MeetingBaas wasn't asked to delete the recording")
        # The folded help is on every recap, so it says nothing about this call.
        await alice.get_by_text("If you don't feel safe").click()
        await expect(alice.get_by_text("1-800-799-7233")).to_be_visible()
        await alice.wait_for_timeout(1500)
        assert alice.url.endswith(f"/talks/{state['talk_id']}"), f"moved on to {alice.url}"
        await bot.close()

    async def follow_ups():
        card = alice
        for agreed in AGREED:
            await alice.get_by_label("Something you agreed").fill(agreed)
            await alice.get_by_role("button", name="Add agreement").click()
            await expect(alice.get_by_text(agreed, exact=True)).to_be_visible(timeout=WAIT)
        await expect(card.get_by_role("button", name="Mark done").first).to_be_visible(timeout=WAIT)
        await card.get_by_role("button", name="Mark done").first.click()
        await expect(card.get_by_role("button", name="Reopen").first).to_be_visible(timeout=WAIT)
        await card.get_by_role("button", name="Add a note").first.click()
        await card.get_by_placeholder("A quick update for both of you").fill("Booked the venue")
        await card.get_by_role("button", name="Send").click()
        await expect(alice.get_by_text("Booked the venue")).to_be_visible(timeout=WAIT)

    async def check_in():
        for question, answer in (
            ("I felt heard", "Mostly"),
            ("Bob understood what matters to me", "Mostly"),
            ("We moved forward", "Somewhat"),
        ):
            await alice.get_by_role("radiogroup", name=question).get_by_role("radio", name=answer).click()
        await alice.get_by_role("button", name="Check in").click()
        await expect(alice.get_by_text("Thanks for checking in")).to_be_visible(timeout=WAIT)

    async def remember():
        # She ticked it before the call; Bob accepted without it.
        await expect(alice.get_by_role("switch", name="Remember our calls")).to_be_checked(timeout=WAIT)
        await expect(alice.get_by_text("On for you. Bob hasn't turned it on yet.")).to_be_visible(
            timeout=WAIT
        )

    await walk.step("Alice ends the talk and gets a summary of what was said", end, True)
    await walk.step("Alice writes down what they agreed, marks one done and adds a note", follow_ups)
    await walk.step("Alice checks in on how the talk felt", check_in)
    await walk.step("Alice's Remember our calls is on from before the call, Bob's is off", remember)



async def alice_sees_bobs_profile(alice: Page, walk: Walk, state: dict) -> None:
    async def profile_and_artifacts():
        # Bob's page: health in words inside the ring, the status and why,
        # one next thing, the goals, and the rest folded to a heading and a
        # short line each.
        await alice.goto(f"{WEB}/partners")
        await open_person(alice, "Bob")
        await expect(alice.get_by_role("heading", name="Bob", exact=True)).to_be_visible(timeout=WAIT)
        word = alice.get_by_test_id("health-word")
        await expect(word).to_have_text(re.compile(r"^(Flourishing|Steady|Needs care|Strained|Too early to tell)$"), timeout=WAIT)
        await expect(alice.get_by_role("main")).not_to_contain_text("%")
        standing = alice.get_by_role("region", name="Where things stand")
        await expect(standing).to_contain_text(re.compile(r"You had a call today|since your last call"))
        await expect(standing.get_by_role("link", name="Write to Bob")).to_be_visible()
        await expect(standing.get_by_role("link", name="Plan a call with Bob")).to_be_visible()
        await expect(alice.get_by_test_id("last-contact")).to_have_text(
            re.compile(r"^Last contact: (just now|\d+ min ago) \(call\)$"), timeout=WAIT
        )
        calls = alice.get_by_role("region", name="Calls together", exact=True)
        await expect(calls.locator("summary").first).to_contain_text("1 call")
        # A fold opens and shuts from the keyboard, and keeps its heading.
        journey = alice.get_by_role("region", name="Journey")
        await expect(journey.get_by_role("heading", name="Journey")).to_be_visible(timeout=WAIT)
        happened = journey.get_by_role("heading", name="What happened")
        await expect(happened).to_be_hidden()
        await journey.locator("summary").focus()
        await alice.keyboard.press("Enter")
        await expect(happened).to_be_visible(timeout=WAIT)
        await alice.keyboard.press("Enter")
        await expect(happened).to_be_hidden()
        await expect(alice.get_by_role("link", name="The whole journey")).to_have_count(0)
        # Alice changes what she calls him, and it shows wherever she sees
        # him (Home names only who needs her now), but not on his side; then
        # she changes it back.
        await alice.get_by_role("button", name="Change Bob's name").click()
        form = alice.get_by_role("form", name="Change Bob's name")
        await form.get_by_label("Name", exact=True).fill("Bobby from work")
        await _midshot(alice, walk, "rename")
        await form.get_by_role("button", name="Save").click()
        await expect(alice.get_by_role("heading", name="Bobby from work", exact=True)).to_be_visible(timeout=WAIT)
        await expect(standing.get_by_role("link", name="Write to Bobby", exact=True)).to_be_visible(timeout=WAIT)
        bobs_page = alice.url
        for page_of_hers in ("/partners", "/write", "/goals", "/talks"):
            await alice.goto(f"{WEB}{page_of_hers}")
            await expect(
                shown(alice.get_by_role("main").get_by_text(re.compile(r"\bBobby\b")))
            ).to_be_visible(timeout=WAIT)
        await alice.goto(bobs_page)
        await alice.get_by_role("button", name="Change Bobby from work's name").click()
        await alice.locator("#partner-name").fill("Bob")
        await alice.locator("#partner-name").press("Enter")
        await expect(alice.get_by_role("heading", name="Bob", exact=True)).to_be_visible(timeout=WAIT)
        # Naming Bob for the talk made him one of Alice's people, so she can
        # write to him too. She hasn't brought a chat in, so nothing is read.
        await expect(alice.get_by_role("region", name="WhatsApp history")).to_contain_text("No messages with Bob kept yet")
        await expect(alice.get_by_role("region", name="Growth path")).to_have_count(0)

        artifacts = await unfold(alice, "Files")
        files = artifacts.get_by_role("list", name="Files")
        await expect(files.get_by_role("listitem")).to_have_count(2, timeout=WAIT)
        await expect(files.get_by_role("listitem").filter(has_text="WhatsApp Chat.txt")).to_contain_text("Visible to both")
        await expect(files.get_by_role("listitem").filter(has_text="my notes.md")).to_contain_text("Only you")
        await artifacts.get_by_role("tab", name="Private").click()
        await expect(files.get_by_role("listitem")).to_have_count(1)
        await expect(files).to_contain_text("my notes.md")
        await _midshot(alice, walk, "profile")

        # Everyone's artifacts, by person: Bob's private note never shows.
        everyones = artifacts.get_by_role("link", name="Everyone's")
        await assert_readable(everyones)
        await everyones.click()
        await alice.wait_for_url("**/artifacts", timeout=WAIT)
        bob_files = alice.get_by_role("region", name="Bob")
        await expect(bob_files).to_contain_text("1 shared, 1 only yours", timeout=WAIT)
        await assert_readable(bob_files.get_by_text("B", exact=True))
        await expect(alice.get_by_role("main")).not_to_contain_text(state["bob_note"])

    await walk.step("Alice's page for Bob shows health in words, where things stand and their files", profile_and_artifacts)


async def bob_after(bob: Page, walk: Walk, state: dict) -> None:
    async def recap():
        await bob.goto(f"{WEB}/invite/{state['token']}")
        await expect(bob.get_by_text(re.compile(r"\d+ new notes?")).first).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_text("Booked the venue")).to_be_visible()
        await expect(bob.get_by_text("Launch on March 3").first).to_be_visible()
        # The same summary Alice reads, saying who wrote it.
        summary = bob.get_by_role("region", name="Call summary")
        await expect(summary).to_contain_text("You talked about which weekend to go for.")
        await expect(summary).to_contain_text("It can be wrong.")
        await bob.get_by_text("If you don't feel safe").click()
        await expect(bob.get_by_text("1-800-799-7233")).to_be_visible()

    async def reply():
        await bob.get_by_role("button", name="Running late").first.click()
        await expect(bob.get_by_text("Running late on this").first).to_be_visible(timeout=WAIT)

    async def check_in():
        for question, answer in (
            ("I felt heard", "Somewhat"),
            ("Alice understood what matters to me", "Mostly"),
            ("We moved forward", "Mostly"),
        ):
            await bob.get_by_role("radiogroup", name=question).get_by_role("radio", name=answer).click()
        await bob.get_by_role("button", name="Check in").click()
        await expect(bob.get_by_text("You've both checked in on this call.")).to_be_visible(timeout=WAIT)

    async def remember_and_health():
        await bob.get_by_role("switch", name="Remember our calls").click()
        await expect(bob.get_by_text("You've both turned it on for this call.")).to_be_visible(timeout=WAIT)
        await bob.reload()
        await expect(bob.get_by_role("heading", name="How you two are doing")).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_text(re.compile(r"\d+ new notes?"))).to_have_count(0)

    await walk.step("Bob opens his invite link after the talk and sees a new-note mark", recap)
    await walk.step("Bob answers on a follow-up", reply)
    await walk.step("Bob checks in too", check_in)
    await walk.step("Bob turns on Remember and both see the shared health status", remember_and_health)



async def whatsapp(alice: Page, bob: Page, walk: Walk, state: dict) -> None:
    """Both opt in to a WhatsApp chat; Diadi makes one group of the two of
    them, and messages go both ways (the gateway is a stand-in)."""
    import json as _json

    consent = re.compile(r"^Add me to a WhatsApp chat with ")

    async def confirms(page: Page, digits: str):
        """Send the message on screen from this phone, as WhatsApp would."""
        text = await shown(page.get_by_test_id("whatsapp-proof")).inner_text()
        assert waha_calls("create_group") == [], "a group was made before both numbers were confirmed"
        assert whatsapp_message(f"{digits}@c.us", text)["outcome"] == "number confirmed"

    async def alice_joins():
        await alice.goto(f"{WEB}/talks/{state['talk_id']}")
        await shown(alice.get_by_label("Your WhatsApp number")).fill(ALICE_PHONE)
        await shown(alice.get_by_label(consent)).check()
        await shown(alice.get_by_role("button", name="Join the WhatsApp chat")).click()
        await confirms(alice, "15550100001")
        await expect(alice.get_by_text("Waiting for Bob to join")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text("Your number ending in 001")).to_be_visible()
        assert waha_calls("create_group") == [], "a group was made before both opted in"

    async def bob_joins():
        await bob.goto(f"{WEB}/invite/{state['token']}")
        await expect(shown(bob.get_by_text("has joined. Add your number to start the chat."))).to_be_visible(
            timeout=WAIT
        )
        await shown(bob.get_by_label("Your WhatsApp number")).fill(BOB_PHONE)
        await shown(bob.get_by_label(consent)).check()
        await shown(bob.get_by_role("button", name="Join the WhatsApp chat")).click()
        await confirms(bob, "15550100002")
        await expect(bob.get_by_text("Chat created on WhatsApp")).to_be_visible(timeout=WAIT)
        made = waha_calls("create_group")
        assert len(made) == 1, made
        assert made[0]["phones"] == ["15550100001", "15550100002"], made
        state["group_id"] = made[0]["group_id"]
        welcome = [c for c in waha_calls("send_text") if c["chat_id"] == state["group_id"]]
        deadline = time.time() + 10
        while not welcome and time.time() < deadline:
            time.sleep(0.3)
            welcome = [c for c in waha_calls("send_text") if c["chat_id"] == state["group_id"]]
        assert welcome and welcome[0]["text"].startswith("Hi "), welcome

    async def alice_writes():
        await alice.reload()
        thread = shown(alice.get_by_role("listitem", name="WhatsApp chat"))
        await thread.get_by_label("Write in the WhatsApp chat").fill("See you Friday")
        await thread.get_by_role("button", name="Send", exact=True).click()
        await expect(thread.get_by_text("See you Friday")).to_be_visible(timeout=WAIT)
        assert waha_sent(state["group_id"], "Alice: See you Friday"), "Alice's note never reached the group"

    async def bob_writes_on_whatsapp():
        ask = urllib.request.Request(
            f"{WAHA}/_standin/incoming",
            data=_json.dumps({
                "group_id": state["group_id"],
                "phone": "15550100002",
                "text": "Written on WhatsApp: on my way",
            }).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(ask, timeout=15) as r:
            answer = _json.loads(r.read())
        assert answer.get("outcome") == "note added", answer
        await alice.reload()
        thread = shown(alice.get_by_role("listitem", name="WhatsApp chat"))
        await expect(thread.get_by_text("Written on WhatsApp: on my way")).to_be_visible(timeout=WAIT)
        await expect(thread.get_by_text("via WhatsApp")).to_be_visible()

    async def account_shows_link():
        # Alice owns this Diadi's WhatsApp: she sees which number is linked.
        await alice.goto(f"{WEB}/account")
        row = alice.get_by_role("group", name="WhatsApp")
        await expect(row.get_by_text("Active")).to_be_visible(timeout=WAIT)
        await expect(row.get_by_text(re.compile("number ending 0009 \\(Diadi\\)"))).to_be_visible()
        # Bob doesn't own it and keeps no chats: nothing about WhatsApp.
        await bob.goto(f"{WEB}/account")
        await expect(bob.get_by_role("button", name="Delete my account")).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_role("link", name="Manage sync")).to_have_count(0)
        await expect(bob.get_by_text("0009")).to_have_count(0)
        await expect(bob.get_by_role("button", name="Connect phone number")).to_have_count(0)

    await walk.step("Alice opts in to a WhatsApp chat with Bob and waits for him", alice_joins)
    await walk.step("Bob opts in from his invite page and Diadi makes one group of the two", bob_joins)
    await walk.step("Alice's note in Diadi reaches the WhatsApp group", alice_writes)
    await walk.step("Bob's WhatsApp message shows up in Alice's follow-ups", bob_writes_on_whatsapp)
    await walk.step("The account page shows the linked number to its owner and nothing of it to Bob", account_shows_link)


NEXT_GOAL = "Plan the March launch week together"
NEXT_TIME = "2030-01-15T17:00"  # a datetime-local value; both pages share the browser's zone
WEEKLY_SUBJECT = "Something in Diadi for this week"


async def talk_request(alice: Page, bob: Page, walk: Walk, state: dict) -> None:
    """Async: Bob asks for the next talk, Alice accepts a time and sets it up."""

    async def bob_asks():
        await bob.goto(f"{WEB}/invite/{state['token']}")
        await shown(bob.get_by_role("button", name="Ask Alice for a call")).click()
        await bob.locator("#talk-request-goal").fill(NEXT_GOAL)
        await bob.get_by_label("Suggested time 1").fill(NEXT_TIME)
        await bob.locator("#talk-request-note").fill("Half an hour is enough")
        await bob.get_by_role("button", name="Send request").click()
        await expect(bob.get_by_text("Waiting for an answer")).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_role("button", name="Withdraw")).to_be_visible()

    async def weekly_note():
        # Bob's request is waiting, so there is something to say.
        email = state["alice_email"]
        await alice.goto(f"{WEB}/account")
        section = alice.get_by_role("region", name="Weekly note")
        await expect(section).to_contain_text("never who or what", timeout=WAIT)
        switch = section.get_by_role("switch", name="Send me the weekly note")
        await expect(switch).to_have_attribute("aria-checked", "false")
        await switch.click()
        await expect(switch).to_have_attribute("aria-checked", "true", timeout=WAIT)
        request = urllib.request.Request(
            f"{API}/weekly-note/send",
            data=b"",
            headers={"x-reminders-token": REMINDERS_TOKEN},
        )
        with urllib.request.urlopen(request, timeout=30) as r:
            assert json.loads(r.read()) == {"sent": 1, "failed": 0}
        with urllib.request.urlopen(f"{INBOX}/emails?to={email}", timeout=5) as r:
            note = [m for m in json.loads(r.read()) if m["subject"] == WEEKLY_SUBJECT][-1]
        assert "1 request for a call" in note["text"], note["text"]
        said = note["text"].split("See them on Home")[0]  # the links hold random letters
        assert "Bob" not in said and NEXT_GOAL not in said, note["text"]
        assert note["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
        stop = note["headers"]["List-Unsubscribe"].strip("<>")
        await alice.goto(stop)
        await alice.get_by_role("button", name="Stop the weekly note").click()
        await expect(alice.get_by_role("heading", name="Stopped")).to_be_visible(timeout=WAIT)
        await alice.get_by_role("link", name="Open Settings").click()
        await expect(switch).to_have_attribute("aria-checked", "false", timeout=WAIT)

    async def alice_accepts():
        await alice.goto(f"{WEB}/talks/{state['talk_id']}")
        await expect(shown(alice.get_by_text(NEXT_GOAL))).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text("Half an hour is enough", exact=False)).to_be_visible()
        await shown(alice.get_by_role("button", name=re.compile(r"^Accept "))).click()
        await expect(alice.get_by_role("link", name="Set up this call")).to_be_visible(timeout=WAIT)

    async def bob_sees_answer():
        await bob.reload()
        await expect(bob.get_by_text(re.compile(r"^Accepted for "))).to_be_visible(timeout=WAIT)
        await expect(bob.get_by_text("Alice will set up the call and send you the link.")).to_be_visible()

    async def alice_sets_up():
        await alice.get_by_role("link", name="Set up this call").click()
        await expect(alice.get_by_role("heading", name="Set up a call")).to_be_visible(timeout=WAIT)
        await expect(alice.locator("#partnerName")).to_have_value("Bob", timeout=WAIT)
        await expect(alice.get_by_role("button", name=f"Goal: {NEXT_GOAL}")).to_be_visible()
        await open_setting(alice, "When")
        await expect(alice.locator("#scheduledAt")).to_have_value(NEXT_TIME)
        await alice.locator("#meeting-link").fill(MEETING)
        async with alice.expect_response(
            lambda r: r.url.rstrip("/").endswith("/talks") and r.request.method == "POST"
        ) as created:
            await alice.get_by_role("button", name="Continue to call prep").click()
        body = await (await created.value).json()
        assert (await created.value).status == 201, body
        state["next_talk_id"] = body["id"]
        await alice.wait_for_url(f"**/talks/{body['id']}", timeout=WAIT)
        await alice.goto(f"{WEB}/talks/{state['talk_id']}")
        await expect(alice.get_by_text(re.compile(r"^Call set up"))).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_role("link", name="Open the next call")).to_have_attribute(
            "href", f"/talks/{body['id']}"
        )

    await walk.step("Bob asks Alice for the next talk, with a time and a note", bob_asks)
    # Only the production pass has a mail inbox, and only Alice with an account.
    if MODE == "production" and state.get("alice_email"):
        await walk.step("Alice turns on the weekly note, gets one and stops it", weekly_note)
    await walk.step("Alice sees Bob's request and accepts the time", alice_accepts)
    await walk.step("Bob sees that Alice accepted", bob_sees_answer)
    await walk.step("Alice sets up the next talk with Bob's goal and time filled in", alice_sets_up)


async def profile(alice: Page, walk: Walk) -> None:
    """Your profile and settings (user_hq_profile_1, _2, diadi_home_hub_1),
    counted from what really happened."""

    async def counts_what_happened():
        await alice.goto(f"{WEB}/account")
        await expect(alice.get_by_role("heading", name="Settings", exact=True)).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_test_id("count-Calls held")).to_have_text("1", timeout=WAIT)
        await expect(alice.get_by_test_id("count-People")).to_have_text("1")
        assert "%" not in await alice.get_by_role("main").inner_text()
        await _midshot(alice, walk, "profile")
        # Her calls are a link away.
        await alice.get_by_role("link", name="All your calls").click()
        await alice.wait_for_url("**/talks", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Your calls")).to_be_visible(timeout=WAIT)

    async def keeps_the_facilitator_role():
        # The old addresses lead to Settings.
        for old in ("you", "settings"):
            await alice.goto(f"{WEB}/{old}")
            await alice.wait_for_url("**/account", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Settings", exact=True)).to_be_visible(timeout=WAIT)
        await alice.get_by_role("radio", name=re.compile("Empathetic")).click()
        await expect(alice.get_by_text("Saved", exact=True)).to_be_visible(timeout=WAIT)
        await alice.reload()
        await expect(alice.get_by_role("radio", name=re.compile("Empathetic"))).to_have_attribute(
            "aria-checked", "true", timeout=WAIT
        )
        await expect(alice.get_by_role("region", name="Data and privacy")).to_contain_text(
            "Only you see the analysis"
        )
        await _midshot(alice, walk, "settings")

    await walk.step("Settings counts what happened between Alice and Bob", counts_what_happened)
    await walk.step("Alice picks the facilitator role her new talks start with", keeps_the_facilitator_role)


async def goals(alice: Page, walk: Walk, state: dict) -> None:
    """The Goals hub: each talk's goal, with what was agreed to tick off, and
    the next talk coming up (Stitch diadi_home_hub_3, _4, _6, _7)."""

    async def alice_ticks_off_a_step():
        await alice.goto(f"{WEB}/hub")
        await alice.get_by_role("link", name="Goals").first.click()
        await alice.wait_for_url("**/goals", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Goals", exact=True)).to_be_visible(timeout=WAIT)
        card = alice.get_by_role("article", name=GOAL)
        await expect(card).to_contain_text("With Bob", timeout=WAIT)
        progress = card.get_by_test_id("goal-progress")
        await expect(progress).to_have_text(re.compile(r"^[0-5] of 5 done$|^All 5 done$"))
        before = await progress.inner_text()
        step = card.get_by_role("checkbox", name="Friday check-ins")
        was = await step.get_attribute("aria-checked")
        await step.click()
        await expect(step).to_have_attribute("aria-checked", "false" if was == "true" else "true", timeout=WAIT)
        await expect(progress).not_to_have_text(before, timeout=WAIT)
        assert "%" not in await alice.get_by_role("main").inner_text()
        await _midshot(alice, walk, "goals")
        # The next talk, set up from Bob's request, is under Planned.
        await alice.get_by_role("tab", name="Planned").click()
        await expect(alice.get_by_role("region", name="Next up")).to_contain_text(NEXT_GOAL, timeout=WAIT)
        await expect(alice.get_by_role("article", name=GOAL)).to_have_count(0)
        # Search narrows to what matches.
        await alice.get_by_role("tab", name="All").click()
        await alice.get_by_label("Search goals").fill("no such goal")
        await expect(alice.get_by_text("No goals match.")).to_be_visible()

    await walk.step("Alice ticks off what she and Bob agreed, on her Goals", alice_ticks_off_a_step)


async def events(alice: Page, walk: Walk, state: dict) -> None:
    """Coming up and scheduling (Stitch diadi_home_hub_8), here from Alice's own
    talks. No calendar sync: only talks with a time."""

    async def alice_sees_the_next_talk():
        await alice.get_by_role("link", name="Home", exact=True).locator("visible=true").click()
        await alice.wait_for_url("**/hub", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Home", exact=True)).to_be_visible(timeout=WAIT)
        feed = alice.get_by_role("region", name="Feed", exact=True)
        card = feed.get_by_role("article", name=f"{NEXT_GOAL}, Bob")
        await expect(card.get_by_test_id("coming-up-when")).to_contain_text(re.compile(r"Jan 15|15 Jan"), timeout=WAIT)
        await expect(card.get_by_role("link", name="Open the call with Bob")).to_be_visible()

    async def alice_schedules_a_talk():
        # The "+" offers a message first, or a call.
        await alice.get_by_role("button", name="Start a message or a call").click()
        start = alice.get_by_role("group", name="Start something")
        await expect(start.get_by_role("link", name="Write")).to_have_attribute("href", "/write")
        await start.get_by_role("link", name="Call").click()
        await alice.wait_for_url("**/talks/new", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Set up a call")).to_be_visible(timeout=WAIT)
        # The short form's old address is the same screen, with the time open.
        await alice.goto(f"{WEB}/events/new")
        await alice.wait_for_url("**/talks/new?when=later", timeout=WAIT)
        await expect(alice.locator("#scheduledAt")).to_be_visible(timeout=WAIT)
        await alice.get_by_role("button", name="Bob", exact=True).click()
        await open_setting(alice, "Goal")
        await alice.locator("#goal").fill("Weekly check-in")
        await alice.locator("#meeting-link").fill(MEETING)
        day = """(days) => { const d = new Date(); d.setDate(d.getDate() + days);
                 const p = (n) => String(n).padStart(2, "0");
                 return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T18:30`; }"""
        await alice.locator("#scheduledAt").fill(await alice.evaluate(day, -1))
        await open_setting(alice, "Facilitator")
        await alice.get_by_role("radio", name=re.compile("Deep Empath")).click()
        # A time that has passed is said where it is, even with its row closed.
        await alice.get_by_role("button", name=re.compile("^When: ")).click()
        await alice.get_by_role("button", name="Continue to call prep").click()
        await expect(alice.locator("#scheduledAt-error")).to_contain_text("That time has passed")
        await alice.locator("#scheduledAt").fill(await alice.evaluate(day, 1))
        await _midshot(alice, walk, "schedule")
        await alice.get_by_role("button", name="Continue to call prep").click()
        await alice.wait_for_url(re.compile(r".*/talks/[A-Za-z0-9_-]+$"), timeout=WAIT)
        talk = await alice.evaluate(
            f"async () => (await fetch('/api/talks/{alice.url.rsplit('/', 1)[-1]}', {{credentials: 'include'}})).json()"
        )
        assert talk["goal"] == "Weekly check-in", talk
        assert talk["facilitator"]["persona"] == "deep_empath", talk["facilitator"]
        assert talk["scheduled_at"], talk
        # The old addresses lead to Home.
        for old in ("events", "coming-up"):
            await alice.goto(f"{WEB}/{old}")
            await alice.wait_for_url("**/hub", timeout=WAIT)
        card = alice.get_by_role("article", name="Weekly check-in, Bob")
        await expect(card.get_by_test_id("coming-up-when")).to_contain_text("Tomorrow, 6:30", timeout=WAIT)
        await _midshot(alice, walk, "coming-up")

    await walk.step("Alice's Home shows the next talk at its agreed time", alice_sees_the_next_talk)
    await walk.step("Alice schedules a talk with Bob for tomorrow", alice_schedules_a_talk)


# ---------------------------------------------------------------------------
# The two passes
# ---------------------------------------------------------------------------


# A 1x1 PNG, for a partner's picture.
PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


# Zones that change their clocks, for the export step (export_time_zone).
DST_ZONES = ("America/New_York", "Australia/Sydney", "Europe/London", "America/Santiago")


def export_time_zone(at: int = 1741860000) -> str:
    """A zone whose offset today differs from its offset at `at` (Dana's
    March messages in the stand-in), so the export step crosses a clock
    change on any machine and in CI. Falls back to New York, still not UTC."""
    now = datetime.datetime.now(datetime.timezone.utc)
    then = datetime.datetime.fromtimestamp(at, datetime.timezone.utc)
    for name in DST_ZONES:
        zone = pytz.timezone(name)
        if now.astimezone(zone).utcoffset() != then.astimezone(zone).utcoffset():
            return name
    return DST_ZONES[0]


async def open_graph(page: Page, timeout: int = WAIT):
    """Home's graph, opened from the small one at the top to a day at a time."""
    graph = page.get_by_test_id("activity-graph")
    toggle = graph.get_by_role("button", name="Your past 90 days", exact=True)
    await expect(toggle).to_be_visible(timeout=timeout)
    if await toggle.get_attribute("aria-expanded") != "true":
        await toggle.click()
    await expect(toggle).to_have_attribute("aria-expanded", "true")
    return graph


async def open_person(page: Page, name: str) -> None:
    """From People, to someone's own page."""
    await page.get_by_test_id(f"person-{name}").get_by_role("link").first.click()


async def clear_of_midnight(zone: str) -> None:
    """Waits for the new day when it is minutes off. What made_up_feed makes is
    for the day it was made on, so a walk over midnight would lose "today"."""
    now = datetime.datetime.now(pytz.timezone(zone))
    left = 86_400 - (now.hour * 3600 + now.minute * 60 + now.second)
    if left <= FEED_WALK_SECONDS:
        print(f"waiting {left}s for the new day", flush=True)
        await asyncio.sleep(left + 2)


def made_up_feed(zone: str, people: int = 98) -> tuple[list[dict], dict[str, str]]:
    """What needs attention from that many made-up people, as GET /coming-up
    finds it, and the area of Home each belongs to."""
    first = ("Juniper", "Marlow", "Tamsin", "Orrin", "Wren", "Isolde", "Caspian",
             "Linnea", "Bram", "Odette", "Fenn", "Sorrel", "Alder", "Maeve")
    last = ("", " B.", " F.", " K.", " P.", " T.", " V.", *(f" {n}" for n in range(people // len(first))))
    names = [f"{first[n % len(first)]}{last[n // len(first)]}" for n in range(people)]
    now = datetime.datetime.now(datetime.timezone.utc)
    today = now.astimezone(pytz.timezone(zone)).date()
    midnight = pytz.timezone(zone).localize(
        datetime.datetime.combine(today + datetime.timedelta(days=1), datetime.time())
    )
    items: list[dict] = []
    area_of: dict[str, str] = {}

    def add(who: int, area: str, type: str, **fields) -> None:
        item = {
            "id": f"{type}:{len(items)}", "type": type, "partner_id": f"p_{who}",
            "partner_name": names[who], "has_photo": False, "can_write": True,
            "yearly": False, "way": "message", **fields,
        }
        items.append(item)
        area_of[item["id"]] = area

    def ago(**kwargs) -> str:
        return (now - datetime.timedelta(**kwargs)).isoformat()

    def day(ahead: int) -> str:
        return (today + datetime.timedelta(days=ahead)).isoformat()

    def message(who: int, title: str, usual_days, asks: bool, **waited) -> None:
        add(who, "Waiting for you", "open_thread", kind="message", title=title,
            usual_days=usual_days, asks=asks, at=ago(**waited))

    add(0, "Today", "call", title="Plan the garden together", stage="live",
        talk_status="in_progress", at=ago(minutes=5), open_path="/talks/made-up")
    add(1, "Today", "open_thread", kind="message", title="Board games at mine tonight at 8, can you make it?",
        at=ago(minutes=20), today=True, asks=True, ends_at=midnight.isoformat())
    message(2, "Are we still on for Saturday?", 1, True, hours=20)
    add(4, "Waiting for you", "open_thread", kind="request", title="Sort out the summer", at=ago(days=1))
    message(3, "Can you send me the address again?", 6, True, days=2)
    message(5, "Loved the photos, thank you for sending them", 2, False, days=1)
    add(6, "Today", "date", title="Birthday", date=day(0), yearly=True)
    add(7, "Next 7 days", "date", title="Garden lunch", date=day(3))
    add(8, "Next 7 days", "date", title="Moving day", date=day(6))
    add(5, "Next 7 days", "date", title="Dinner with the neighbours", date=day(1))
    add(9, "Worth a look", "drifting", usual_days=7, by="contact", at=ago(days=4), last_at=ago(days=25), way="call",
        status="strained", status_label="Strained", reason="A tense exchange on 2 Dec wasn't settled in the chat.")
    add(3, "Worth a look", "unsettled", usual_days=6, at=ago(days=8), status="needs_care",
        status_label="Needs care", reason="A tense exchange on 21 Dec wasn't settled in the chat.")
    add(10, "Worth a look", "drifting", usual_days=2, by="contact", at=ago(days=1), last_at=ago(days=9))
    add(2, "Worth a look", "open_thread", kind="goal", title="Call more often on Sundays", at=ago(days=6),
        open_path="/talks/new")
    add(11, "New from your chats", "insight", title="You two plan things best in the morning.", at=ago(hours=6))
    add(12, "Later", "date", title="Concert", date=day(12))
    words = ("How did the interview go?", "The recipe worked, by the way", "Did you find your keys?",
             "Thinking of getting a dog")
    seen = ("They ask about your work more than they used to.", "You both keep coming back to the lake trip.",
            "They thanked you for listening last week.")
    for who in range(13, len(names)):
        kind = who % 4
        if kind == 0:
            title = words[who // 4 % len(words)]
            message(who, title, (1, 6, 30, None)[who // 4 % 4], title.endswith("?"), hours=30 + who)
        elif kind == 1:
            add(who, "Worth a look", "drifting", usual_days=3 + who % 30, by="contact",
                at=ago(days=1 + who % 20), last_at=ago(days=40 + who))
        elif kind == 2:
            add(who, "New from your chats", "insight", title=seen[who % len(seen)], at=ago(hours=8 + who))
        else:
            # Home lists dates up to 60 days ahead.
            add(who, "Later", "date", title=("Birthday", "Weekend away")[who // 4 % 2], date=day(9 + who // 2 % 49))
    return items, area_of


def feed_order(items: list[dict], zone: str) -> list[dict]:
    """In the order the server gives them (core/feed.py)."""
    from app.diadi_models import ComingUpItem
    from core import feed, moments

    moments.set_zone(zone)
    return [item.model_dump() for item in feed.in_order(ComingUpItem(**item) for item in items)]


async def _midshot(page: Page, walk: Walk, label: str) -> None:
    """A screenshot partway through a step, for checking a state against its design."""
    await page.wait_for_timeout(300)
    await page.screenshot(
        path=str(OUT / walk.name / f"{walk.n:02d}-mid-{label}.png"), full_page=True
    )


async def _look(page: Page, walk: Walk, label: str, size: tuple[int, int]) -> None:
    """A picture of a page at a size, in the log too. Everyone in it is made up."""
    before = page.viewport_size
    await page.set_viewport_size({"width": size[0], "height": size[1]})
    try:
        await _midshot(page, walk, f"{label}-{size[0]}")
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), label
        if os.environ.get("E2E_LOG_SHOTS"):
            jpg = await page.screenshot(type="jpeg", quality=60, full_page=True)
            print(f"=====SHOT {walk.name}-{walk.n:02d}-{label}-{size[0]}.jpg", flush=True)
            print(base64.b64encode(jpg).decode(), flush=True)
            print("=====END", flush=True)
    finally:
        await page.set_viewport_size(before)


async def not_the_owner(browser, size: dict, walk: Walk) -> None:
    """Someone who can't link WhatsApp: the welcome leads with adding a
    person by hand, and offers no WhatsApp button that goes nowhere."""
    context = await browser.new_context(**size)
    page = await context.new_page()
    walk.watch("guest", page)

    async def welcome_leads_with_add_someone():
        await page.goto(f"{WEB}/")
        await page.get_by_role("link", name="Sign in to keep this on any device").click()
        await expect(page.get_by_role("heading", name="Sign in to Diadi")).to_be_visible(timeout=WAIT)
        await sign_in_from(page, f"guest-{RUN}@example.com", "Gail")
        await page.wait_for_url("**/hub", timeout=WAIT)
        main = page.get_by_role("main")
        await expect(main.get_by_role("link", name=re.compile("^Add someone"))).to_be_visible(timeout=WAIT)
        # The card's own text may mention a WhatsApp export; no button leads to
        # linking or importing from a phone.
        await expect(main.get_by_role("link", name=re.compile("from WhatsApp"))).to_have_count(0)
        await expect(main.locator('a[href^="/account#whatsapp"], a[href="/partners/import"]')).to_have_count(0)

    async def adds_someone_with_their_export():
        await page.get_by_role("main").get_by_role("link", name=re.compile("^Add someone")).click()
        await page.get_by_label("Their name").fill("Hana")
        await page.get_by_role("button", name="Next").click()
        await page.get_by_role("button", name="Add Hana and their chat export").click()
        await page.wait_for_url("**/history/export", timeout=WAIT)
        await expect(page.get_by_text("We suggest you tell Hana yourself")).to_be_visible(timeout=WAIT)
        export = (
            "13/03/2025, 09:41 - Hana: Are we still on for Sunday?\n"
            "14/03/2025, 10:02 - Gail: Yes, see you then.\n"
        )
        await page.get_by_label("Your WhatsApp chat export").set_input_files(
            {"name": "WhatsApp Chat with Hana.txt", "mimeType": "text/plain", "buffer": export.encode()}
        )
        await expect(page.get_by_role("status")).to_contain_text("2 messages added", timeout=WAIT)
        await page.get_by_role("button", name="Back to Hana's history").click()
        await page.wait_for_url("**/history", timeout=WAIT)
        dated = re.compile(r"Export added .+\. Messages up to .*2025")
        whatsapp = page.get_by_role("region", name="WhatsApp", exact=True)
        await expect(whatsapp).to_contain_text(dated, timeout=WAIT)
        await expect(page.get_by_role("link", name=re.compile("Add a newer export"))).to_be_visible()
        await page.goto(page.url.removesuffix("/history"))
        panel = await unfold(page, "WhatsApp history")
        await expect(panel).to_contain_text(dated, timeout=WAIT)
        await expect(panel.get_by_role("link", name="Add a newer export")).to_be_visible()
        # The chat is kept, so there's a way to delete it.
        await page.goto(f"{WEB}/account")
        await page.get_by_role("link", name="Manage sync").click()
        await expect(
            page.get_by_role("list", name="Chats Diadi keeps").get_by_role("listitem")
        ).to_contain_text("from an export", timeout=WAIT)
        # Nothing about the owner's phone, and nothing claims to be live.
        await expect(page.get_by_role("region", name="How chats are kept")).to_contain_text("Kept encrypted")
        await expect(page.get_by_role("main")).not_to_contain_text("WhatsApp linked")
        await expect(page.get_by_test_id("sync-live")).to_have_count(0)

    try:
        await walk.step("Someone who can't link WhatsApp is led to add a person", welcome_leads_with_add_someone)
        await walk.step("They add someone by hand with a chat export, and see how old it is", adds_someone_with_their_export)
    finally:
        walk.pages.pop("guest", None)
        await context.close()


async def first_run(alice: Page, walk: Walk) -> None:
    """A new account opens on the welcome; Alice adds someone by hand, before
    any talk (docs/diadi-first-run.md, step 1), and removes them again."""
    carol: dict = {}

    async def welcome():
        await alice.goto(f"{WEB}/hub")
        await expect(alice.get_by_role("heading", name="Welcome to Diadi")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_role("link", name=re.compile("Bring in my people from WhatsApp"))).to_be_visible()
        # Where "Start a talk" was: a message, or a call.
        await expect(alice.get_by_role("main").get_by_role("link", name="Plan a call")).to_be_visible()
        await expect(alice.get_by_role("main").get_by_role("link", name="Write a message")).to_be_visible()
        await alice.get_by_role("link", name="Add someone yourself").click()
        await expect(alice.get_by_role("heading", name="Who are we supporting?")).to_be_visible(timeout=WAIT)

    async def adds_carol():
        # Next without a name says so, and stays on the first step.
        await alice.get_by_role("button", name="Next").click()
        await expect(alice.get_by_text("Add their name.")).to_be_visible()
        await alice.get_by_test_id("partner-photo-input").set_input_files(
            {"name": "carol.png", "mimeType": "image/png", "buffer": PIXEL_PNG}
        )
        await alice.get_by_label("Their name").fill("Carol")
        await alice.get_by_role("button", name="Next").click()
        await expect(alice.get_by_role("heading", name="Relationship context")).to_be_visible()
        await alice.get_by_label("Your bond with Carol").fill("My sister. We keep putting off the talk about Mum's care.")
        await alice.get_by_role("button", name="Family").click()
        await expect(alice.get_by_role("button", name="Family")).to_have_attribute("aria-pressed", "true")
        await alice.get_by_role("button", name="Add Carol", exact=True).click()
        await alice.wait_for_url(re.compile(r".*/partners/p_[0-9a-f]+$"), timeout=WAIT)
        carol["id"] = alice.url.rsplit("/", 1)[-1]
        await expect(alice.get_by_role("heading", name="Carol", exact=True)).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_test_id("partner-photo")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text("Family", exact=True)).to_be_visible()
        start = alice.get_by_role("region", name="Start with Carol")
        await expect(start.get_by_role("link", name="Write to Carol")).to_be_visible()
        await expect(alice.get_by_text("Too early to tell").first).to_be_visible()

    async def start_talk_with_carol():
        await alice.get_by_role("link", name="Plan a call with Carol").click()
        await expect(alice.locator("#partnerName")).to_have_value("Carol", timeout=WAIT)
        await expect(alice.get_by_role("button", name="Carol", exact=True)).to_have_attribute("aria-pressed", "true")

    async def hub_and_list_show_carol():
        # Somebody added, but nothing kept yet: Home says so, and draws no days.
        await alice.goto(f"{WEB}/hub")
        graph = alice.get_by_test_id("activity-graph")
        await expect(graph).to_contain_text("No messages or calls in the past 90 days", timeout=WAIT)
        await expect(graph.get_by_role("link", name="Bring in a chat")).to_be_visible()
        await expect(graph.get_by_role("button")).to_have_count(0)
        nothing = alice.get_by_role("heading", name="Nothing needs you right now")
        await expect(nothing).to_be_visible(timeout=WAIT)
        # With no days yet, what needs you comes first and the graph after it.
        assert (await nothing.bounding_box())["y"] < (await graph.bounding_box())["y"]
        await expect(alice.get_by_test_id("people-health")).to_have_count(0)
        await _midshot(alice, walk, "home-empty")
        await alice.goto(f"{WEB}/partners")
        await expect(alice.get_by_role("heading", name="Your people")).to_be_visible(timeout=WAIT)
        card = alice.get_by_test_id("person-Carol")
        await expect(card.get_by_role("link", name="Write to Carol")).to_be_visible()
        # Nothing says a call is needed, so none is put in front of her.
        await expect(card.get_by_role("link", name="Plan a call with Carol")).to_have_count(0)
        await expect(card).not_to_contain_text("call")

    async def links_whatsapp():
        # The stand-in's session has no phone yet.
        _standin_session("STOPPED")
        started = len(waha_calls("start_session"))
        try:
            await alice.goto(f"{WEB}/hub")
            await alice.get_by_role("link", name=re.compile("Bring in my people from WhatsApp")).click()
            await alice.wait_for_url(re.compile(r".*/account#whatsapp$"), timeout=WAIT)
            await expect(alice.get_by_role("heading", name="WhatsApp", exact=True)).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_role("heading", name="Link WhatsApp")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_text("What linking means")).to_be_visible()
            # Integrations come before the delete card, which stays last.
            above = await alice.evaluate(
                """() => {
                  const integrations = document.getElementById('integrations-heading');
                  const del = Array.from(document.querySelectorAll('h3, h2, div'))
                    .find((el) => el.textContent.trim() === 'Delete your account');
                  return !!(integrations && del &&
                    integrations.compareDocumentPosition(del) & Node.DOCUMENT_POSITION_FOLLOWING);
                }"""
            )
            assert above, "Integrations should come before Delete your account"
            await _midshot(alice, walk, "connect")
            await alice.get_by_role("button", name="Connect phone number").click()
            await expect(alice.get_by_role("heading", name="Scan with your phone")).to_be_visible(timeout=WAIT)
            qr = alice.get_by_test_id("whatsapp-qr")
            await expect(qr).to_be_visible(timeout=WAIT)
            assert await qr.evaluate("img => img.naturalWidth") > 0, "the code to scan didn't load"
            await expect(alice.get_by_text("Tap Link a device")).to_be_visible()
            await _midshot(alice, walk, "scan")
            # The phone scans the code.
            _standin_session("WORKING")
            await expect(alice.get_by_role("heading", name="WhatsApp linked")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_text("Linked to the number ending 0009 (Diadi).")).to_be_visible()
            await _midshot(alice, walk, "linked")
            # Done folds the card into one Connected Services row.
            await alice.get_by_role("button", name="Done").click()
            row = alice.get_by_role("group", name="WhatsApp")
            await expect(row.get_by_text("Active")).to_be_visible(timeout=WAIT)
            await expect(row.get_by_text(re.compile("number ending 0009 \\(Diadi\\)"))).to_be_visible()
            await expect(alice.get_by_role("heading", name="WhatsApp linked")).to_have_count(0)
            assert len(waha_calls("start_session")) == started + 1, waha_calls("start_session")
            assert waha_calls("qr"), "Diadi never asked for the code to scan"
        finally:
            _standin_session("WORKING")

    async def brings_people_in():
        # From the linked WhatsApp row, Alice picks two of her chats. Nothing
        # is ticked to start, groups aren't offered, and nothing is read from
        # a chat she doesn't pick (docs/diadi-first-run.md, step 3).
        read_before = len(waha_calls("chat_messages"))
        await alice.goto(f"{WEB}/account")
        bring_in = alice.get_by_role("group", name="WhatsApp").get_by_role("link", name="Bring in my people")
        await assert_readable(bring_in)
        await bring_in.click()
        await alice.wait_for_url("**/partners/import", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Select WhatsApp History")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text("Number ending 0009")).to_be_visible(timeout=WAIT)
        chats = alice.get_by_role("list", name="Your chats")
        await expect(chats.get_by_role("switch")).to_have_count(3, timeout=WAIT)
        await expect(chats.get_by_text("Book club")).to_have_count(0)
        for name in ("Dana", "Eli", "Fran"):
            await expect(chats.get_by_role("switch", name=name)).not_to_be_checked()
        await expect(alice.get_by_role("button", name="Pick who to bring in")).to_be_disabled()
        await expect(alice.get_by_text("nothing from the rest")).to_be_visible()
        await _midshot(alice, walk, "pick")
        await chats.get_by_role("switch", name="Dana").check()
        await chats.get_by_role("switch", name="Eli").check()
        await expect(alice.get_by_text("2 picked", exact=True)).to_be_visible()
        await alice.get_by_role("button", name="Bring in 2 people").click()
        await alice.wait_for_url("**/partners/import/progress", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Your people are in")).to_be_visible(timeout=WAIT)
        steps = alice.get_by_test_id("import-step")
        await expect(steps.filter(has_text="Dana")).to_contain_text("12 messages, back to")
        await expect(steps.filter(has_text="Eli")).to_contain_text("1 message, back to")
        # Diadi reads each chat by itself once it is in: Dana's is read before
        # Alice has opened her page, and Eli's single message is too few.
        await expect(steps.filter(has_text="Dana").get_by_test_id("import-read")).to_have_text("Diadi has read the chat.", timeout=WAIT)
        await expect(steps.filter(has_text="Eli").get_by_test_id("import-read")).to_contain_text("Too few messages")
        reads = await alice.evaluate(
            "async () => (await (await fetch('/api/whatsapp/import', {credentials: 'include'})).json())"
            ".people.map((p) => [p.name, p.read])"
        )
        assert sorted(reads) == [["Dana", "ready"], ["Eli", "too_few"]], reads
        await _midshot(alice, walk, "imported")
        read = [c["chat_id"] for c in waha_calls("chat_messages")[read_before:]]
        assert sorted(read) == ["15550100021@c.us", "15550100022@c.us"], read
        await alice.get_by_role("link", name="See your people").click()
        await alice.wait_for_url("**/partners", timeout=WAIT)
        for name in ("Dana", "Eli"):
            await expect(alice.get_by_test_id(f"person-{name}")).to_be_visible(timeout=WAIT)
        # Eli's chat is below the bar: the page says once that it is too early
        # to say more, and shows nothing read into it.
        await open_person(alice, "Eli")
        await expect(alice.get_by_test_id("too-early")).to_contain_text(
            "too early to say more about you and Eli", timeout=WAIT
        )
        await expect(alice.get_by_role("region", name="Insight")).to_have_count(0)
        await alice.goto(f"{WEB}/partners")

    async def fills_in_danas_history():
        # Dana's history: what the phone gave, then an export for older
        # messages. The two overlap; the overlap counts once.
        await open_person(alice, "Dana")
        # The profile shows the history in short before the full page.
        chat = alice.get_by_role("region", name="WhatsApp history")
        await expect(chat.get_by_test_id("chat-kept")).to_have_text("12", timeout=WAIT)
        await unfold(alice, "WhatsApp history")
        await expect(chat.get_by_role("button", name="Sync again")).to_be_visible()
        await chat.get_by_role("link", name=re.compile("Chat history")).click()
        await alice.wait_for_url("**/history", timeout=WAIT)
        await expect(alice.get_by_role("heading", name=re.compile("Sync history with"))).to_contain_text("Dana")
        whatsapp = alice.get_by_role("region", name="WhatsApp")
        # Brought in from the phone, so it stays current by itself.
        await expect(whatsapp.get_by_test_id("chat-source")).to_have_text("Live", timeout=WAIT)
        await assert_readable(whatsapp.get_by_test_id("chat-source"))
        await expect(alice.get_by_text("new ones from either of you as they arrive")).to_be_visible()
        await expect(whatsapp.get_by_test_id("messages-kept")).to_have_text("12")
        read_before = len(waha_calls("chat_messages"))
        # A double (or triple) tap lands before the button disables: three
        # clicks in one task, so React can't re-render between them, still
        # send a single sync.
        syncs: list[str] = []

        def on_request(request):
            if request.method == "POST" and request.url.endswith("/history/sync"):
                syncs.append(request.url)

        alice.on("request", on_request)
        try:
            await whatsapp.get_by_role("button", name="Sync again").evaluate(
                "(button) => { button.click(); button.click(); button.click(); }"
            )
            # "Last synced" shows from the first import too: wait for the read itself.
            for _ in range(100):
                if len(waha_calls("chat_messages")) > read_before:
                    break
                await asyncio.sleep(0.1)
            await expect(whatsapp.get_by_text("Last synced just now")).to_be_visible(timeout=WAIT)
        finally:
            alice.remove_listener("request", on_request)
        assert len(syncs) == 1, syncs
        assert len(waha_calls("chat_messages")) == read_before + 1
        await expect(whatsapp.get_by_text("Last synced just now")).to_be_visible(timeout=WAIT)
        await expect(whatsapp.get_by_role("button", name="Sync again")).to_be_enabled(timeout=WAIT)
        await expect(whatsapp.get_by_test_id("messages-kept")).to_have_text("12")

        # Dana's photo is counted, not opened, and so is each reaction; one
        # taken back isn't.
        dana = "15550100021@c.us"
        shared = alice.get_by_test_id("chat-shared")
        await expect(shared.get_by_role("row", name=re.compile("^Photos 0 1$"))).to_be_visible(timeout=WAIT)
        await expect(shared.get_by_role("row", name=re.compile("^Reactions"))).to_have_count(0)
        for ask, outcome in (
            ((dana, "d2", "\U0001f602", 1741863700), "reaction kept"),
            ((dana, "d3", "\u2764\ufe0f", 1765900100, True), "reaction kept"),
            ((dana, "d1", "\U0001f44d", 1741860100, True), "reaction kept"),
            ((dana, "d1", "", 1741860200, True), "reaction taken back"),
        ):
            answer = whatsapp_reaction(*ask)
            assert answer.get("outcome") == outcome, answer
        await alice.reload()
        await expect(shared.get_by_role("row", name=re.compile("^Reactions 1 1$"))).to_be_visible(timeout=WAIT)
        await assert_readable(shared.get_by_role("row", name=re.compile("^Reactions")))
        await shared.get_by_text("Day by day").click()
        await expect(shared.get_by_text("Dana: 1 photo")).to_be_visible()
        await _midshot(alice, walk, "shared-counts")

        # The export is read in a browser set to a zone whose clocks have
        # changed between Dana's March messages and today, whatever zone this
        # machine or CI is in, so the overlap must line up across the change.
        zone = export_time_zone()
        context = await alice.context.browser.new_context(
            viewport=alice.viewport_size,
            ignore_https_errors=LOCAL_TLS,
            timezone_id=zone,
            storage_state=await alice.context.storage_state(),
        )
        try:
            page = await context.new_page()
            await page.goto(alice.url)
            await adds_danas_export(page, zone)
        finally:
            await context.close()

    async def adds_danas_export(page: Page, zone: str):
        await page.get_by_role("link", name=re.compile("Add a chat export")).click()
        await page.wait_for_url("**/history/export", timeout=WAIT)
        await expect(page.get_by_role("heading", name=re.compile("How to export"))).to_be_visible(timeout=WAIT)
        await expect(page.get_by_text("Open your chat with Dana")).to_be_visible()
        await _midshot(page, walk, "export-guide")
        # The export is in the phone's local time: this browser's.
        assert await page.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone") == zone
        local = await page.evaluate(
            """() => [1741860000, 1741863600].map((s) => {
                const d = new Date(s * 1000), p = (n) => String(n).padStart(2, "0");
                return `${p(d.getDate())}/${p(d.getMonth() + 1)}/${d.getFullYear()}, ${p(d.getHours())}:${p(d.getMinutes())}`;
            })"""
        )
        export = (
            "01/01/2025, 09:00 - Messages and calls are end-to-end encrypted.\n"
            "01/01/2025, 09:00 - Dana: Happy new year! Lunch soon?\n"
            f"{local[0]} - Dana: Are we still on for Sunday?\n"
            f"{local[1]} - Alice: Yes! I'll bring the kids.\n"
        )
        async with page.expect_file_chooser() as chooser:
            await page.get_by_role("button", name="Got it, I have my file").click()
        await (await chooser.value).set_files(
            {"name": "WhatsApp Chat with Dana.txt", "mimeType": "text/plain", "buffer": export.encode()}
        )
        await expect(page.get_by_role("status")).to_contain_text("1 message added", timeout=WAIT)
        await page.get_by_role("button", name="Back to Dana's history").click()
        await page.wait_for_url("**/history", timeout=WAIT)
        whatsapp = page.get_by_role("region", name="WhatsApp")
        await expect(whatsapp.get_by_test_id("messages-kept")).to_have_text("13", timeout=WAIT)
        await expect(whatsapp).to_contain_text("2025")
        await _midshot(page, walk, "history")

    async def manages_sync():
        # Manage sync (Stitch _5): leave a word out, forget one chat.
        await alice.goto(f"{WEB}/account")
        manage = alice.get_by_role("group", name="WhatsApp").get_by_role("link", name="Manage sync")
        await assert_readable(manage)
        await manage.click()
        await alice.wait_for_url("**/account/whatsapp", timeout=WAIT)
        await expect(alice.get_by_role("region", name="Linked phone")).to_contain_text("Number ending 0009", timeout=WAIT)
        kept = alice.get_by_role("list", name="Chats Diadi keeps")
        await expect(kept.get_by_role("listitem")).to_have_count(2, timeout=WAIT)
        await expect(kept.get_by_role("listitem").filter(has_text="Dana")).to_contain_text("13 messages, from your phone")
        await expect(kept.get_by_role("listitem").filter(has_text="Eli")).to_contain_text("1 message, from your phone")

        await alice.get_by_label("A word to leave out").fill("Kids")
        await alice.get_by_role("button", name="Add word").click()
        await alice.get_by_role("group", name="Confirm").get_by_role("button", name="Leave it out").click()
        await expect(alice.get_by_role("status")).to_contain_text("1 kept message was deleted", timeout=WAIT)
        await expect(alice.get_by_role("list", name="Words left out")).to_contain_text("kids")
        await expect(kept.get_by_role("listitem").filter(has_text="Dana")).to_contain_text("12 messages", timeout=WAIT)
        await _midshot(alice, walk, "manage-sync")

        await kept.get_by_role("checkbox", name=re.compile("Eli")).check()
        bar = alice.get_by_role("group", name="With the selected people")
        await bar.get_by_role("button", name="Delete messages").click()
        await bar.get_by_role("button", name="Delete for good").click()
        await expect(kept.get_by_role("listitem")).to_have_count(1, timeout=WAIT)
        await expect(kept).not_to_contain_text("Eli")
        # Eli stays someone Alice knows; only the chat is gone.
        await alice.goto(f"{WEB}/partners")
        await expect(alice.get_by_test_id("person-Eli")).to_be_visible(timeout=WAIT)

    async def sees_everyone_at_a_glance():
        # People opens with a circle for each kind of relationship, drawn as a
        # wreath, above the list of people. A circle or a status narrows it.
        await alice.goto(f"{WEB}/hub")
        await alice.get_by_role("link", name="People", exact=True).locator("visible=true").click()
        await alice.wait_for_url("**/partners", timeout=WAIT)
        health = alice.get_by_test_id("people-health")
        await expect(health).to_contain_text("Things are steady with Dana", timeout=WAIT)
        assert "%" not in await health.inner_text()
        people = alice.get_by_role("region", name="Your people")
        await expect(people.get_by_test_id("person-Eli")).to_be_visible()
        await expect(people.get_by_role("link", name="Add someone")).to_be_visible()
        family = health.get_by_role("button", name=re.compile("^Family:"))
        await family.click()
        family_list = alice.get_by_role("region", name="Family", exact=True)
        await expect(family_list.get_by_test_id("person-Dana")).to_be_visible()
        await expect(family_list.get_by_test_id("person-Eli")).to_have_count(0)
        statuses = health.get_by_role("group", name="Filter by status")
        # A status nobody has isn't offered: no zeros.
        await expect(statuses.get_by_role("button")).to_have_count(1)
        await statuses.get_by_role("button", name=re.compile("^Steady")).click()
        await expect(
            alice.get_by_role("region", name="Family: steady")
        ).to_be_visible()
        await _midshot(alice, walk, "people-health")
        await alice.get_by_role("button", name="Show everyone").click()
        await expect(people.get_by_test_id("person-Eli")).to_be_visible()

        # Only the kinds of relationship Alice has get a circle: Dana is
        # family and Eli has no type yet, so no Friend, Professional, Life
        # Partner or Co-Parent circle is drawn.
        circles = health.get_by_role("list", name="Circles").get_by_role("button")
        await expect(circles).to_have_count(2)
        await expect(circles.nth(0)).to_have_accessible_name(re.compile("^Family:"))
        await expect(circles.nth(1)).to_have_accessible_name(re.compile("^Everyone else:"))
        # A type given elsewhere (another tab, or a guess from a chat read)
        # reaches People without a reload: Eli becomes a friend, Dana a
        # co-parent too, and is in both circles.
        listed = await alice.evaluate(
            "async () => (await (await fetch('/api/partners', {credentials: 'include'})).json()).partners"
        )
        by_name = {p["name"]: p for p in listed}

        async def describe(name: str, tags: list[str]) -> None:
            person = by_name[name]
            answer = await alice.evaluate(
                """async ([id, context, tags]) => (await fetch(`/api/partners/${id}/relationship`, {
                    method: 'PUT', credentials: 'include',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({relationship_context: context, tags}),
                })).status""",
                [person["id"], person["relationship_context"], tags],
            )
            assert answer == 200, answer

        await describe("Eli", ["Friend"])
        await describe("Dana", [*by_name["Dana"]["tags"], "Co-Parent"])
        later = WAIT * 3  # the next look at /people/changes
        await expect(circles).to_have_count(3, timeout=later)
        for i, kind in enumerate(("Co-Parent", "Family", "Friend")):
            await expect(circles.nth(i)).to_have_accessible_name(re.compile(f"^{kind}:"))
        await health.get_by_role("button", name=re.compile("^Co-Parent:")).click()
        co_parents = alice.get_by_role("region", name="Co-Parent", exact=True)
        await expect(co_parents.get_by_test_id("person-Dana")).to_be_visible()
        # Taken away again while it is picked: the circle goes, and so does
        # the narrowing, so the list shows everyone.
        await describe("Dana", by_name["Dana"]["tags"])
        await expect(circles).to_have_count(2, timeout=later)
        await expect(people.get_by_test_id("person-Eli")).to_be_visible()
        await describe("Eli", by_name["Eli"]["tags"])
        await expect(
            health.get_by_role("button", name=re.compile("^Everyone else:"))
        ).to_be_visible(timeout=later)

    async def sees_each_day_on_home():
        # Home's graph: one for each of the past 90 days, from the chats
        # Alice brought in and what Dana just wrote. It says exactly what Diadi counted, day by day.
        await alice.goto(f"{WEB}/hub")
        graph = alice.get_by_test_id("activity-graph")
        # It starts small, a picture of the days with nothing to press inside,
        # and a tap opens it to a day at a time; another closes it again.
        toggle = graph.get_by_role("button", name="Your past 90 days", exact=True)
        await expect(toggle).to_have_attribute("aria-expanded", "false", timeout=WAIT)
        await expect(graph.get_by_test_id("activity-small")).to_be_visible()
        await expect(graph.locator("button[data-day]")).to_have_count(0)
        small = (await graph.bounding_box())["height"]
        assert small < 150, f"the small graph is {small}px tall"
        await _midshot(alice, walk, "home-graph-small")
        await toggle.click()
        await expect(toggle).to_have_attribute("aria-expanded", "true")
        await expect(graph.locator("button[data-day]")).to_have_count(90)
        await expect(graph.get_by_test_id("activity-small")).to_have_count(0)
        await toggle.click()
        await expect(toggle).to_have_attribute("aria-expanded", "false")
        await expect(graph.locator("button[data-day]")).to_have_count(0)
        await open_graph(alice)
        kept = await alice.evaluate(
            """async () => (await (await fetch('/api/activity?tz=' + encodeURIComponent(
                Intl.DateTimeFormat().resolvedOptions().timeZone), {credentials: 'include'})).json()).days"""
        )
        assert kept, "Dana just wrote, but no day has any history"
        # Where nothing was kept there is no leaf: no made-up days.
        leaves = graph.locator('button[data-day]:not([data-level="0"])')
        await expect(leaves).to_have_count(len(kept), timeout=WAIT)
        await expect(graph.locator("button[data-day]")).to_have_count(90)
        for i, d in enumerate(kept):
            many = f"{d['messages']} message{'' if d['messages'] == 1 else 's'}"
            await expect(leaves.nth(i)).to_have_accessible_name(re.compile(rf": {many}\b"))
        # The graph speaks for itself: no totals in words.
        assert "In touch on" not in await graph.inner_text()
        # Tapping a day says what it had; so does hovering, and the arrow keys.
        said = graph.get_by_test_id("activity-day")
        # At rest there are only leaves: the months show while you're on it.
        axis = graph.get_by_test_id("activity-axis")
        await expect(axis).to_have_css("opacity", "0")
        # It goes right across the screen, beside the rail on desktop.
        wide = await graph.evaluate(
            "el => [el.getBoundingClientRect().width, document.querySelector('main').clientWidth]"
        )
        assert abs(wide[0] - wide[1]) < 2, wide
        day = kept[-1]
        await leaves.last.click()
        await expect(axis).to_have_css("opacity", "1")
        # Only Dana wrote that day, so it stood as she did, and the key says
        # what the others mean.
        assert day["tone"] == "steady" and day["standing"] == {"steady": 1}, day
        await expect(said).to_contain_text(re.compile("Strained.*Needs care.*Steady.*Flourishing"))
        await expect(said).to_contain_text(f"{day['messages']} message")
        await expect(said).to_contain_text(str(int(day["date"][-2:])))
        await expect(leaves.last).to_have_accessible_name(re.compile(rf"{day['messages']} message"))
        await _midshot(alice, walk, "home-graph")
        await alice.keyboard.press("Escape")
        await expect(said).to_have_count(0)
        if walk.name == "desktop":
            await alice.mouse.move(0, 0)
            await leaves.last.hover()
            await expect(said).to_contain_text(f"{day['messages']} message")
            # The leaf moves as the cursor goes through it, its button doesn't,
            # and with the cursor gone it comes back to rest.
            leaf = leaves.last.locator("> span")
            at = await leaves.last.bounding_box()
            middle = at["y"] + at["height"] / 2
            await alice.mouse.move(at["x"] - 120, middle)
            await alice.mouse.move(at["x"] + at["width"], middle, steps=8)
            await expect(leaf).to_have_attribute("style", re.compile("matrix"))
            assert await leaves.last.bounding_box() == at, "The day moved, not only its leaf"
            await alice.mouse.move(0, 0)
            await expect(leaf).to_have_css("transform", "none", timeout=WAIT)
        # A day with more than one person, from a set answer
        # (tests/test_activity.py has how it's worked out).
        toned = {**day, "tone": "needs_care", "standing": {"strained": 1, "steady": 1}}

        async def set_answer(route):
            await route.fulfill(json={"days": [toned]})

        await alice.route("**/api/activity?*", set_answer)
        await alice.reload()
        await open_graph(alice)
        await expect(leaves).to_have_count(1, timeout=WAIT)
        await expect(leaves).to_have_attribute("data-tone", "needs_care")
        await expect(leaves).to_have_accessible_name(
            re.compile(r"Needs care on average: 1 strained, 1 steady$")
        )
        await leaves.click()
        await expect(said).to_contain_text("Needs care on average")
        await expect(said).to_contain_text("1 strained, 1 steady")
        await _midshot(alice, walk, "home-graph-tone")
        await alice.unroute("**/api/activity?*", set_answer)

        # With days to show, the small graph comes before what needs you, and
        # a new insight isn't "waiting for you" (a set answer, so both kinds
        # are there).
        item = {
            "partner_id": "p_set", "partner_name": "Dana", "has_photo": False, "can_write": True,
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "yearly": False,
        }
        items = [
            {**item, "id": "message", "type": "open_thread", "kind": "message", "title": "See you at 11?"},
            {**item, "id": "insight", "type": "insight", "title": "You plan Sundays together."},
        ]

        async def set_list(route):
            await route.fulfill(json={"items": items})

        await alice.route("**/api/coming-up", set_list)
        await alice.reload()
        needs = alice.get_by_role("region", name="Feed", exact=True)
        await expect(needs).to_contain_text("See you at 11?", timeout=WAIT)
        await expect(needs).to_contain_text("You plan Sundays together.")
        await expect(graph.get_by_test_id("activity-small")).to_be_visible(timeout=WAIT)
        assert (await graph.bounding_box())["y"] < (await needs.bounding_box())["y"]
        areas = alice.get_by_role("navigation", name="Feed and areas")
        await areas.get_by_role("link", name="Waiting for you 1", exact=True).click()
        waiting = alice.get_by_role("region", name="Waiting for you", exact=True)
        await expect(waiting).to_contain_text("See you at 11?")
        await expect(waiting).not_to_contain_text("You plan Sundays together.")
        await areas.get_by_role("link", name="New from your chats 1", exact=True).click()
        fresh = alice.get_by_role("region", name="New from your chats", exact=True)
        await expect(fresh).to_contain_text("You plan Sundays together.")
        await alice.unroute("**/api/coming-up", set_list)
        # The wreaths moved to People; Coming up is here, and has no tab.
        await expect(alice.get_by_test_id("people-health")).to_have_count(0)
        await expect(alice.get_by_role("heading", name="Home", exact=True)).to_be_visible()
        await expect(alice.get_by_role("link", name="Coming up")).to_have_count(0)

    async def home_opens_on_the_feed():
        # A long list from many made-up people, put in order by the server's own
        # core/feed.py. Home opens on all of it, and each area is a tap away.
        zone = await alice.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone")
        await clear_of_midnight(zone)
        items, area_of = made_up_feed(zone)
        stamp = 1
        listed: list[dict] = []

        async def set_list(route):
            listed[:] = feed_order(items, zone)
            await route.fulfill(json={"items": listed})

        async def set_stamp(route):
            await route.fulfill(json={"stamp": f"set-{stamp}"})

        async def shot(label: str) -> None:
            """What fits on the screen, as someone sees it without scrolling."""
            await alice.wait_for_timeout(400)
            await alice.screenshot(path=str(OUT / walk.name / f"{walk.n:02d}-mid-{label}.png"))
            if os.environ.get("E2E_LOG_SHOTS"):
                jpg = await alice.screenshot(type="jpeg", quality=82)
                print(f"=====SHOT {walk.name}-{walk.n:02d}-{label}.jpg", flush=True)
                print(base64.b64encode(jpg).decode(), flush=True)
                print("=====END", flush=True)

        areas = alice.get_by_role("navigation", name="Feed and areas")
        feed = alice.get_by_role("region", name="Feed", exact=True)
        cards = alice.locator("main article")

        async def people() -> list[str]:
            return await cards.evaluate_all(
                "all => all.map((el) => el.getAttribute('aria-label').split(', ').pop())"
            )

        await alice.route("**/api/coming-up", set_list)
        await alice.route("**/api/people/changes", set_stamp)
        before = alice.viewport_size
        try:
            await alice.goto(f"{WEB}/hub")
            await expect(cards).to_have_count(len(items), timeout=WAIT)
            assert await people() == [i["partner_name"] for i in listed]
            # Without scrolling: the row, and the start of the feed clear of the
            # phone's bottom bar.
            bar = alice.get_by_role("navigation", name="Bottom navigation")
            floor = (await bar.bounding_box())["y"] if walk.name == "phone" else before["height"]
            row, first = await areas.bounding_box(), await cards.first.bounding_box()
            print(f"{walk.name}: row at {row['y']:.0f}, first card at {first['y']:.0f} of {floor:.0f}", flush=True)
            assert await alice.evaluate("scrollY") == 0
            assert row["y"] + row["height"] < floor and first["y"] + 80 < floor, (row, first, floor)
            await shot("feed")

            # Each card says its area, and each area has as many as the row says.
            await expect(cards.filter(has_text="Are we still on for Saturday?")).to_contain_text("Waiting for you")
            # Tomorrow's dinner comes before everyone who is waiting.
            await expect(cards.nth(3)).to_contain_text("Tomorrow")
            for title in ("Today", "Waiting for you", "Next 7 days", "New from your chats", "Worth a look", "Later"):
                own = [i["partner_name"] for i in listed if area_of[i["id"]] == title]
                await areas.get_by_role("link", name=f"{title} {len(own)}", exact=True).click()
                await expect(alice.get_by_role("region", name=title, exact=True)).to_be_visible()
                await expect(cards).to_have_count(len(own))
                assert await people() == own, title

            # From far down, the row is still there, and a tap leads to the start
            # of the area, for the eye and for the keyboard.
            await areas.get_by_role("link", name="Feed", exact=True).click()
            await expect(cards).to_have_count(len(items))
            await alice.evaluate("window.scrollTo(0, 4000)")
            await alice.wait_for_function("Math.abs(scrollY - 4000) < 2")
            assert abs((await areas.bounding_box())["y"]) < 2, await areas.bounding_box()
            await shot("feed-far-down")
            look = areas.get_by_role("link", name=re.compile("^Worth a look"))
            if walk.name == "desktop":
                await look.focus()
                await alice.keyboard.press("Enter")
            else:
                await look.click()
            await alice.wait_for_url("**/hub?area=worth-a-look", timeout=WAIT)
            worth = alice.get_by_role("region", name="Worth a look", exact=True)
            await expect(worth.get_by_role("heading", name="Worth a look", exact=True)).to_be_focused()
            row, first = await areas.bounding_box(), await cards.first.bounding_box()
            assert abs(row["y"]) < 2 and 0 <= first["y"] - row["height"] < 40, (row, first)
            # A tense exchange not settled comes before who it's only been quiet with.
            await expect(cards.nth(0)).to_contain_text("Strained")
            await expect(cards.nth(0)).to_contain_text("The last time was")
            await expect(cards.nth(1)).to_contain_text("Needs care")
            await expect(cards.nth(2)).to_contain_text("Longer than usual")
            await shot("area")

            # Back is the feed where she left it. The address works by itself.
            # More than once, as Safari found the place again only most times.
            for left in (4000, 2500, 5200):
                await alice.go_back()
                await expect(feed).to_be_visible()
                await expect(cards).to_have_count(len(items))
                if left != 4000:
                    await alice.evaluate("(y) => window.scrollTo(0, y)", left)
                    await look.click()
                    await expect(worth).to_be_visible()
                    await alice.go_back()
                    await expect(feed).to_be_visible()
                await alice.wait_for_timeout(300)
                at = await alice.evaluate("scrollY")
                assert abs(at - left) < 60, f"back at {at}, not {left}"
                await alice.go_forward()
                await expect(worth).to_be_visible()
            await expect(worth).to_be_visible()
            await alice.reload()
            await expect(worth).to_be_visible(timeout=WAIT)
            await expect(areas.get_by_role("link", name=re.compile("^Worth a look"))).to_have_attribute(
                "aria-current", "page"
            )
            await alice.set_viewport_size({"width": 320, "height": 640})
            wide = await alice.evaluate("document.documentElement.scrollWidth - innerWidth")
            assert wide <= 0, f"{wide}px too wide at 320"
            await alice.set_viewport_size(before)

            # Something comes while she reads: nothing moves until she asks.
            await areas.get_by_role("link", name="Feed", exact=True).click()
            await expect(cards).to_have_count(len(items))
            was = await people()
            items.append(
                {**items[1], "id": "message:posy", "partner_id": "p_posy", "partner_name": "Posy",
                 "title": "Film tonight at 7, are you in?",
                 "at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
            )
            stamp = 2
            new = areas.get_by_role("link", name="Feed 1 new", exact=True)
            await expect(new).to_be_visible(timeout=WAIT * 3)
            assert await people() == was
            await expect(alice.get_by_role("status").filter(has_text="1 new")).to_have_count(1)
            await shot("feed-new")
            await new.click()
            await expect(new).to_have_count(0)
            await expect(cards).to_have_count(len(items))
            assert await people() == [i["partner_name"] for i in listed]
            assert (await people())[1] == "Posy"

            # Coming back after more than a minute away, she isn't in the middle
            # of reading: what came is in its place without asking.
            items.append(
                {**items[1], "id": "message:rowan", "partner_id": "p_rowan", "partner_name": "Rowan",
                 "title": "Shall we eat at 8 tonight?",
                 "at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
            )
            stamp = 3
            await expect(new).to_be_visible(timeout=WAIT * 3)
            await alice.evaluate(
                """() => {
                    const away = (hidden) => {
                        Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
                        document.dispatchEvent(new Event('visibilitychange'));
                    };
                    away(true);
                    const real = Date.now.bind(Date);
                    Date.now = () => real() + 61_000;
                    away(false);
                }"""
            )
            await expect(new).to_have_count(0, timeout=WAIT)
            await expect(cards).to_have_count(len(items))
            assert await people() == [i["partner_name"] for i in listed]
            assert (await people())[1] == "Rowan"
            await alice.reload()
            await expect(cards).to_have_count(len(items), timeout=WAIT)

            # "Got it" puts one away, and leads on to the next.
            await areas.get_by_role("link", name=re.compile("^New from your chats")).click()
            many = sum(i["type"] == "insight" for i in items)
            await expect(cards).to_have_count(many)
            gone, after = (await people())[:2]
            items[:] = [i for i in items if i["partner_name"] != gone or i["type"] != "insight"]
            await cards.first.get_by_role("button", name="Got it").click()
            await expect(cards).to_have_count(many - 1)
            await expect(cards.first.get_by_role("link", name=f"Open {after}'s page")).to_be_focused()

            # With five times as many people it is still quick.
            items[:], area_of = made_up_feed(zone, 500)
            started = time.monotonic()
            await alice.goto(f"{WEB}/hub")
            await expect(cards).to_have_count(len(items), timeout=WAIT * 2)
            opened = time.monotonic() - started
            tap = """async (title) => {
                const row = document.querySelector('nav[aria-label="Feed and areas"]');
                const link = [...row.querySelectorAll('a')].find((a) => a.textContent.startsWith(title));
                const cards = () => document.querySelectorAll('main article').length;
                const before = cards();
                const frame = () => new Promise((done) => requestAnimationFrame(done));
                const from = performance.now();
                link.click();
                while (cards() === before && performance.now() - from < 10000) await frame();
                await frame();
                return performance.now() - from;
            }"""
            to_area = await alice.evaluate(tap, "Later")
            await expect(cards).to_have_count(sum(area == "Later" for area in area_of.values()))
            to_feed = await alice.evaluate(tap, "Feed")
            await expect(cards).to_have_count(len(items))
            print(f"{walk.name}: {len(items)} cards from 500 people: opened in {opened:.1f}s, "
                  f"a tap to an area {to_area:.0f}ms, back to the feed {to_feed:.0f}ms", flush=True)
            assert to_area < 1500 and to_feed < 3000, (to_area, to_feed)

            # An area with nothing left in it says so, and leads back.
            items[:] = items[:3]
            await alice.goto(f"{WEB}/hub?area=later")
            await expect(alice.get_by_role("heading", name="Nothing here right now")).to_be_visible(timeout=WAIT)
            await alice.get_by_role("button", name="Back to the feed").click()
            await expect(cards).to_have_count(3)
        finally:
            await alice.set_viewport_size(before)
            await alice.unroute("**/api/coming-up", set_list)
            await alice.unroute("**/api/people/changes", set_stamp)
        await alice.goto(f"{WEB}/hub")

    async def reads_danas_chat_for_alice_alone():
        # People shows what Diadi noticed in a line, for Alice alone, with the
        # pair's status in words and one next thing to do.
        await alice.goto(f"{WEB}/partners")
        dana_card = alice.get_by_test_id("person-Dana")
        await expect(dana_card.get_by_test_id("person-insight")).to_contain_text(
            "Plans with the kids come up most between you.", timeout=WAIT
        )
        await expect(dana_card).to_contain_text("Only you see this")
        await expect(dana_card).to_contain_text("Steady")
        await expect(dana_card).to_contain_text("Next: Fix a regular Sunday")
        await expect(dana_card).to_contain_text(re.compile(r"Last contact .+ \(message\)"))
        await expect(dana_card.get_by_role("link", name="Write to Dana")).to_be_visible()
        await expect(dana_card.get_by_role("link", name="Plan a call with Dana")).to_have_count(0)
        search = alice.get_by_role("searchbox", name="Search people")
        await search.fill("eli")
        await expect(dana_card).to_have_count(0)
        await expect(alice.get_by_test_id("person-Eli")).to_be_visible()
        await search.fill("nobody here")
        await expect(alice.get_by_test_id("no-search-results")).to_be_visible()
        await search.fill("")
        await expect(alice.get_by_test_id("person-Eli").get_by_test_id("person-insight")).to_have_count(0)
        assert "%" not in await alice.get_by_role("region", name="Your people").inner_text()
        await _midshot(alice, walk, "people-cards")

        # Diadi reads the chat for Alice, cites the messages each point comes
        # from, and turns a suggested goal into a talk (Stitch _25, _21, _27).
        await alice.goto(f"{WEB}/partners")
        await open_person(alice, "Dana")
        await alice.wait_for_url(re.compile(r".*/partners/p_[0-9a-f]+$"), timeout=WAIT)
        dana_id = alice.url.rsplit("/", 1)[-1]
        insight = alice.get_by_role("region", name="Insight")
        await expect(insight).to_contain_text("Plans with the kids come up most between you.", timeout=WAIT)
        await expect(insight).to_contain_text("Only you see this")
        await insight.get_by_role("button", name=re.compile(r"From 2 messages")).click()
        # The stand-in cites the first and the last message it read: Dana's photo is last.
        await expect(insight.get_by_role("list", name="Where this comes from")).to_contain_text("[photo]")
        await _midshot(alice, walk, "insight")

        # The relationship is filled in from the chat for Alice to check,
        # says where it came from, and is hers once she edits it.
        bond = alice.get_by_test_id("relationship")
        await expect(bond).to_contain_text("Family. We plan Sundays with the kids together.", timeout=WAIT)
        await expect(bond.get_by_role("list", name="Tags")).to_contain_text("Family")
        await expect(bond).to_contain_text("Filled in from your chat for you to check. Only you see it.")
        await bond.get_by_role("button", name="Edit").click()
        form = alice.get_by_role("form", name="How you know Dana")
        await expect(form.get_by_role("button", name="Family")).to_have_attribute("aria-pressed", "true")
        await form.get_by_label("How you know Dana").fill("My cousin. We plan Sundays with the kids.")
        await form.get_by_role("button", name="Save").click()
        await expect(bond).to_contain_text("My cousin. We plan Sundays with the kids.", timeout=WAIT)
        await expect(bond.get_by_text("Filled in from your chat")).to_have_count(0)
        suggested = await alice.evaluate(
            "async (id) => (await (await fetch(`/api/partners/${id}`, {credentials: 'include'})).json())"
            ".relationship_suggested",
            dana_id,
        )
        assert suggested is False, suggested

        # On a phone: the status, the next thing and the goals, then the
        # rest folded, with nothing wider than the screen.
        size = alice.viewport_size
        await alice.set_viewport_size({"width": 360, "height": 780})
        keep = alice.get_by_role("region", name="Keep in mind", exact=True)
        tops = []
        for part in (
            alice.get_by_role("heading", name="How you two are doing"),
            insight,
            alice.get_by_test_id("partner-goals"),
            keep,
        ):
            await expect(part).to_be_visible(timeout=WAIT)
            tops.append((await part.bounding_box())["y"])
        assert tops == sorted(tops), tops
        assert await keep.locator("details").first.get_attribute("open") is None
        assert await alice.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        await alice.set_viewport_size(size)

        # The growth path is folded under the goals, the chat counts and the
        # journey in their own folds, from the same read, for Alice alone.
        # The step's goal is the one suggested above, so it isn't said twice.
        await expect(alice.get_by_role("article", name="Suggested goal with Dana")).to_contain_text(
            "Agree on a regular Sunday together", timeout=WAIT
        )
        growth = await unfold(alice, "Growth path")
        await expect(growth).to_contain_text("Sunday plans", timeout=WAIT)
        await expect(growth.get_by_role("list", name="Next steps")).to_have_count(0)
        await expect(growth).to_contain_text("Only you see this")
        journey = await unfold(alice, "Journey")
        await expect(journey.get_by_text("No calls yet.")).to_be_visible()
        await expect(journey.get_by_test_id("moment")).to_contain_text("Sunday plans")
        await expect(journey).to_contain_text("Only you see this")
        await expect(
            alice.get_by_role("region", name="WhatsApp history").get_by_label("Your chat, counted")
        ).to_contain_text("Who starts")
        assert "%" not in await alice.get_by_role("main").inner_text()

        await growth.get_by_role("link", name="Steps and sources").click()
        await expect(alice.get_by_role("heading", name="Growth path")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_role("article", name="Fix a regular Sunday")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_text("You make plans together, often about the kids.")).to_be_visible()
        assert "%" not in await alice.get_by_role("main").inner_text()
        await _midshot(alice, walk, "growth-path")

        # The read says a message is enough for this step, so a message is
        # what's offered, and Write starts from what the step is about.
        step = alice.get_by_role("article", name="Fix a regular Sunday")
        await expect(step.get_by_test_id("step-way")).to_have_count(0)
        await expect(step.get_by_role("link")).to_have_text(["Write to Dana"])
        await step.get_by_role("link", name="Write to Dana").click()
        await alice.wait_for_url(re.compile(r".*/write\?partner="), timeout=WAIT)
        await expect(alice.get_by_test_id("write-about")).to_contain_text(
            "Agree on a regular Sunday together", timeout=WAIT
        )
        await expect(alice.locator("#your-message")).to_have_value("")
        assert "Sunday" not in alice.url, "what it's about shouldn't travel in the address"
        await alice.go_back()

        goal = alice.get_by_role("region", name="A goal for the two of you")
        await expect(goal).to_contain_text("Only you see this goal. It stays yours unless you bring it into a call.", timeout=WAIT)
        await goal.get_by_role("link", name="Plan a call with Dana").click()
        await alice.wait_for_url(re.compile(r".*/talks/new\?partner="), timeout=WAIT)
        await expect(alice.locator("#partnerName")).to_have_value("Dana", timeout=WAIT)
        await open_setting(alice, "About the two of you")
        # Typing the start of a name offers your people; picking one fills it in.
        # Until then it's someone else, who doesn't get Dana's description.
        await alice.locator("#partnerName").fill("Da")
        await expect(alice.get_by_role("button", name="Dana", exact=True)).to_have_attribute("aria-pressed", "false")
        await expect(alice.locator("#relationshipContext")).to_have_value("")
        await alice.get_by_role("option", name=re.compile("Dana")).click()
        await expect(alice.locator("#partnerName")).to_have_value("Dana")
        # What Alice wrote about Dana is already there for her to edit.
        await expect(alice.locator("#relationshipContext")).to_have_value(
            "My cousin. We plan Sundays with the kids.", timeout=WAIT
        )
        # Her goal came from the chat and Dana would see it, so it is open to read.
        await expect(alice.locator("#goal")).to_have_value("Agree on a regular Sunday together", timeout=WAIT)
        await expect(alice.get_by_test_id("goal-prefilled")).to_be_visible()
        assert "Sunday" not in alice.url, "the goal shouldn't travel in the address"

        await alice.goto(f"{WEB}/partners/{dana_id}/journey")
        # The journey's old address leads to it on Dana's page.
        await alice.wait_for_url(re.compile(rf".*/partners/{dana_id}#journey$"), timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Journey")).to_be_in_viewport(timeout=WAIT)
        await expect(alice.get_by_test_id("moment")).to_contain_text("Sunday plans", timeout=WAIT)
        await expect(alice.get_by_test_id("moment")).to_be_in_viewport(timeout=WAIT)
        await _midshot(alice, walk, "journey")

        # Nobody else can ask for it: another browser, without Alice's session.
        other = await alice.context.browser.new_context(ignore_https_errors=LOCAL_TLS)
        try:
            stranger = await other.new_page()
            await stranger.goto(f"{WEB}/hub")
            status = await stranger.evaluate(
                f"async () => (await fetch('/api/partners/{dana_id}/analysis')).status"
            )
            assert status == 404, status
        finally:
            await other.close()

    async def dana_writes_and_diadi_keeps_up():
        # Live sync (core/live_sync.py): Dana writes on WhatsApp, the gateway
        # tells Diadi a message came, and Diadi reads that chat again from
        # the phone by itself. Alice presses nothing.
        # Another tab stays open on Home, to see its graph keep up.
        home = await alice.context.new_page()
        walk.watch("alice-home", home)
        await home.goto(f"{WEB}/hub")
        home_graph = home.get_by_test_id("activity-graph")
        await expect(home_graph).to_be_visible(timeout=WAIT)
        # Her first day may be the one Dana is about to write: until then Home
        # says there are none, and has no small graph to open.
        if await home_graph.get_by_role("button", name="Your past 90 days", exact=True).count():
            await open_graph(home)
        leaves = home_graph.locator('button[data-day]:not([data-level="0"])')
        before = await leaves.count()
        await alice.goto(f"{WEB}/partners")
        await open_person(alice, "Dana")
        chat = alice.get_by_role("region", name="WhatsApp history")
        await expect(chat.get_by_test_id("chat-kept")).to_have_text("12", timeout=WAIT)
        read_before = len(waha_calls("chat_messages"))
        answer = whatsapp_message("15550100021@c.us", "Shall I bring a cake on Sunday?")
        assert answer.get("outcome") == "chat will be read", answer
        # The page finds out by itself too: no reload, no "Sync again".
        await expect(chat.get_by_test_id("chat-kept")).to_have_text("13", timeout=60_000)
        # And so does Home's graph, in the other tab, with no reload.
        await open_graph(home, timeout=60_000)
        await expect(leaves).to_have_count(before + 1, timeout=60_000)
        walk.pages.pop("alice-home", None)
        await home.close()
        assert len(waha_calls("chat_messages")) == read_before + 1, waha_calls("chat_messages")
        await unfold(alice, "WhatsApp history")
        await chat.get_by_role("link", name=re.compile("Chat history")).click()
        await alice.wait_for_url("**/history", timeout=WAIT)
        whatsapp = alice.get_by_role("region", name="WhatsApp")
        await expect(whatsapp.get_by_test_id("chat-source")).to_have_text("Live", timeout=WAIT)
        await expect(whatsapp.get_by_test_id("messages-kept")).to_have_text("13")
        await _midshot(alice, walk, "live-sync")

        # A message in a chat Alice didn't bring in (Fran) is not read, and
        # neither is Eli's, whose chat she had Diadi forget.
        for other in ("15550100023@c.us", "15550100022@c.us"):
            answer = whatsapp_message(other, "Not for Diadi")
            assert answer.get("outcome") != "chat will be read", answer
        await asyncio.sleep(6)
        assert len(waha_calls("chat_messages")) == read_before + 1, waha_calls("chat_messages")

        await alice.goto(f"{WEB}/account/whatsapp")
        await expect(alice.get_by_test_id("sync-live")).to_have_text("Live: new messages keep coming in", timeout=WAIT)

    async def alice_gets_help_writing_to_dana():
        # Private coaching between talks (docs/DIADI_PRD.md, 2.1): from the
        # chat Alice brought in, Diadi suggests what she could write next.
        # Only she sees it, and she sends it herself. Dana asks something
        # first; the messages arrive by live sync while People is open.
        await alice.goto(f"{WEB}/partners")
        card = alice.get_by_test_id("person-Dana")
        await expect(card).to_be_visible(timeout=WAIT)
        dana = "15550100021@c.us"
        # People finds out without a reload (hooks/use-people-changes.ts): the
        # statuses, the wreaths and the chat lines are fetched again.
        async with alice.expect_response(
            lambda r: r.url.endswith("/partners") and r.request.method == "GET", timeout=60_000
        ):
            whatsapp_message(dana, "Yes please!", from_me=True)
            whatsapp_message(dana, "Lemon or chocolate?")
            whatsapp_message(dana, "Lemon", from_me=True)
            whatsapp_message(dana, "Lemon it is.")
            whatsapp_message(dana, "Are we still on for 11 on Sunday?")

        # The reason in a line and the action on Dana's card, with no
        # reload since the messages came.
        await expect(card.get_by_test_id("person-suggestion")).to_contain_text(
            "Dana asked if Sunday is still on", timeout=60_000
        )
        await expect(card.get_by_test_id("person-suggestion")).to_contain_text("Only you see this")
        await expect(card.get_by_role("link", name="Reply to Dana")).to_be_visible()
        # A question to answer doesn't need a call.
        await expect(card.get_by_role("button", name="Plan a call")).to_have_count(0)
        await _midshot(alice, walk, "people-suggestion")

        # Dana's page leads with it, with the messages it comes from.
        await card.get_by_role("link").first.click()
        await alice.wait_for_url(re.compile(r".*/partners/p_[0-9a-f]+$"), timeout=WAIT)
        dana_id = alice.url.rsplit("/", 1)[-1]
        nxt = alice.get_by_test_id("next-with")
        await expect(nxt).to_contain_text("Reply to Dana", timeout=WAIT)
        # A reply is shown as one: Dana's message, then the answer.
        await expect(nxt.get_by_test_id("reply-to")).to_contain_text("Are we still on for 11 on Sunday?")
        await expect(nxt).to_contain_text("Diadi never sends anything to Dana")
        await _midshot(alice, walk, "next-with")
        await nxt.get_by_role("link", name="Write it").click()

        # Write starts with the suggested words, which Alice can change.
        await alice.wait_for_url(re.compile(r".*/write\?partner=.*"), timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Write to Dana")).to_be_visible(timeout=WAIT)
        message = alice.locator("#your-message")
        await expect(message).to_have_value("Yes, still on for Sunday! We'll bring the kids.", timeout=WAIT)
        # One section: what Diadi found is a topic there, switched on, and the
        # words it started from aren't shown a second time.
        section = alice.get_by_role("region", name="Your message")
        topics = section.get_by_test_id("topics")
        await expect(topics.get_by_test_id("topic").first).to_have_attribute("aria-pressed", "true")
        await expect(topics.get_by_test_id("topic-on")).to_have_count(1)
        await expect(topics.get_by_test_id("topic-on")).to_contain_text("Dana asked if Sunday is still on")
        await expect(topics).not_to_contain_text("We'll bring the kids")
        # Beside the message, what helps: how things stand and why, the last
        # messages and what's waiting. Only Alice sees it.
        beside = alice.get_by_test_id("write-context")
        await expect(beside.get_by_test_id("write-status")).to_be_visible(timeout=WAIT)
        await expect(beside.get_by_test_id("write-latest")).to_contain_text(
            "Are we still on for 11 on Sunday?", timeout=WAIT
        )
        await expect(beside).to_contain_text("Only you see this. Dana never does.")
        # And things she could say, each a topic from messages it cites; one
        # that names a place nobody wrote never shows. Dana's question is one
        # topic, though the suggestion and an idea are both about it.
        await expect(topics.get_by_test_id("topic")).to_have_text(["Sunday at 11", "The lemon cake"], timeout=WAIT)
        await expect(topics.get_by_role("button", name=re.compile("From [0-9]+ message"))).to_be_visible()
        await message.fill("Yes, still on for Sunday! See you at 11.")
        # All of the words are hers now, and it is still about the same.
        await expect(topics.get_by_test_id("topic-on")).to_have_count(1)
        # Diadi never sends: the button opens Alice's own WhatsApp at her chat
        # with Dana, with the text in the message box.
        send = alice.get_by_role("link", name="Open in WhatsApp")
        href = await send.get_attribute("href")
        # Dana's message goes on top as a quote, since a link can't make a reply.
        assert href == "https://wa.me/15550100021?text=" + urllib.parse.quote(
            "> Are we still on for 11 on Sunday?\nYes, still on for Sunday! See you at 11.", safe="!'()*"
        ), href
        quote = alice.get_by_role("checkbox", name=re.compile("Quote Dana's message"))
        await quote.uncheck()
        href = await send.get_attribute("href")
        assert href == "https://wa.me/15550100021?text=" + urllib.parse.quote(
            "Yes, still on for Sunday! See you at 11.", safe="!'()*"
        ), href
        await quote.check()
        # The number is in that link and nowhere else on the page.
        assert (await alice.content()).count("5550100021") == 1
        await expect(section).to_contain_text("Diadi never sends anything to Dana")
        assert not waha_calls("send_text") or all(
            c["chat_id"] != dana for c in waha_calls("send_text")
        ), "Diadi wrote to Dana itself"
        await alice.get_by_role("button", name="How might this land?").click()
        await expect(alice.get_by_test_id("message-check")).to_contain_text("Needs care", timeout=WAIT)
        await _midshot(alice, walk, "write")

        # In her own words: Diadi drafts, and says when a call is better.
        # The day the model made up is left for her to fill in.
        await message.fill("I can't make Sunday and want another day")
        await alice.get_by_role("button", name="Help me word it").click()
        drafts = alice.get_by_test_id("drafts")
        await expect(drafts).to_contain_text("Could we do [day] instead?", timeout=WAIT)
        await expect(drafts).to_contain_text("Nothing you asked here is kept.")
        await drafts.get_by_role("button", name="Use this").first.click()
        await expect(message).to_have_value("I can't make Sunday after all. Could we do [day] instead?")
        # It took the place of words Alice typed, which she can have back, even
        # after touching the suggestion.
        await message.press_sequentially(" ")
        await alice.get_by_role("button", name="Bring my words back").click()
        await expect(message).to_have_value("I can't make Sunday and want another day")
        await drafts.get_by_role("button", name="Use this").first.click()
        await expect(message).to_have_value("I can't make Sunday after all. Could we do [day] instead?")
        # With the day still open, it can't be copied or opened in WhatsApp.
        for name in ("Copy", "Open in WhatsApp"):
            await alice.get_by_role("button", name=name, exact=True).click()
            await expect(alice.get_by_test_id("fill-in-first")).to_have_text("Fill in [day] first.")
        await expect(alice.get_by_role("link", name="Open in WhatsApp")).to_have_count(0)
        await _midshot(alice, walk, "write-fill-in")
        # The gap is selected: typing fills it.
        await alice.keyboard.type("Tuesday")
        await expect(message).to_have_value("I can't make Sunday after all. Could we do Tuesday instead?")
        await expect(alice.get_by_test_id("fill-in-first")).to_have_count(0)
        assert "Tuesday" in (await send.get_attribute("href") or "")
        # It still answers Dana's question, until Alice says it doesn't.
        replying = alice.locator("[data-testid=reply-to]:has(button)")
        await expect(replying).to_contain_text("Are we still on for 11 on Sunday?")
        await alice.get_by_role("button", name="Don't send it as a reply").click()
        await expect(replying).to_have_count(0)
        # Words that fit anyone, with nothing from the chat to make them about
        # Dana: Diadi asks rather than padding.
        await message.fill("Spend more time on shared interests")
        await alice.get_by_role("button", name="Help me word it").click()
        missing = drafts.get_by_test_id("draft-missing")
        await expect(missing).to_contain_text("What would you like to do with Dana?", timeout=WAIT)
        await expect(drafts).not_to_contain_text("We should spend more time together!")
        await _midshot(alice, walk, "write-missing")
        # A message for a day gone by: Diadi says so instead of showing nothing.
        await message.fill("Wish Dana luck for the quiz")
        await alice.get_by_role("button", name="Help me word it").click()
        await expect(missing).to_contain_text("That day looks to have passed.", timeout=WAIT)
        await expect(drafts).not_to_contain_text("Good luck at the quiz!")
        await expect(drafts).not_to_contain_text("didn't find enough")
        await _midshot(alice, walk, "write-day-passed")
        await message.fill("Tell Dana she was wrong about the rota")
        await alice.get_by_role("button", name="Help me word it").click()
        await expect(drafts).to_contain_text("This one goes better out loud.", timeout=WAIT)
        await expect(drafts.get_by_role("button", name="Plan a call with Dana")).to_be_visible()

        # The Write list puts the person Diadi has something for first.
        await alice.goto(f"{WEB}/write")
        await expect(alice.get_by_role("heading", name="Write", exact=True)).to_be_visible(timeout=WAIT)
        rows = alice.get_by_role("list", name="Your people").get_by_role("listitem")
        await expect(rows.first).to_contain_text("Dana asked if Sunday is still on", timeout=WAIT)
        await expect(alice.get_by_test_id("write-to-Eli")).to_contain_text("Start from your own words")

        # Nobody else can ask for a draft: another browser, without her session.
        other = await alice.context.browser.new_context(ignore_https_errors=LOCAL_TLS)
        try:
            stranger = await other.new_page()
            await stranger.goto(f"{WEB}/hub")
            status = await stranger.evaluate(
                "async () => (await fetch('/api/partners/" + dana_id + "/write/draft', {method: 'POST', "
                "headers: {'Content-Type': 'application/json'}, credentials: 'include', "
                "body: JSON.stringify({about: 'hello'})})).status"
            )
            assert status == 404, status
        finally:
            await other.close()

        # Alice answers on WhatsApp herself: the suggestion is put away.
        whatsapp_message(dana, "Yes! See you at 11.", from_me=True)
        await alice.goto(f"{WEB}/partners/{dana_id}")
        await expect(alice.get_by_test_id("next-with")).to_have_count(0, timeout=60_000)

    async def alice_has_her_own_words_put_right():
        # A message Alice has written comes back with its mistakes put right and
        # nothing left out, others keep what she wrote, and more are a press away.
        ids = await _dana_and_eli()
        await alice.goto(f"{WEB}/write?partner={ids['Dana']}")
        message = alice.locator("#your-message")
        drafts = alice.get_by_test_id("drafts")
        options = drafts.get_by_test_id("draft")
        idea = alice.get_by_role("button", name="The lemon cake", exact=True)
        await expect(idea).to_be_visible(timeout=60_000)
        # There are things to say, so nothing says that there are none.
        await expect(alice.get_by_test_id("suggestions-none")).to_have_count(0)
        await message.fill(OWN_WORDS)
        help_me = alice.get_by_role("button", name="Help me word it")
        await help_me.click()
        await expect(options).to_have_count(2, timeout=WAIT)
        await expect(options.first).to_contain_text(OWN_RIGHT)
        await expect(options.first).to_contain_text("Your words, corrected")
        await expect(options.nth(1)).to_contain_text("I love you")
        await expect(options.nth(1)).not_to_contain_text("Suggests a day")
        for size in ((1280, 800), (390, 844)):
            await _look(alice, walk, "own-words", size)
        # Others go under these, which stay.
        await drafts.get_by_role("button", name="More options").click()
        await expect(options).to_have_count(3, timeout=WAIT)
        await expect(options.first).to_contain_text(OWN_RIGHT)
        await expect(options.nth(2)).to_be_in_viewport()
        # The same button for the same words asks for more too: there are none.
        await help_me.click()
        await expect(drafts).to_contain_text("Diadi has no others for this one.", timeout=WAIT)
        await expect(options).to_have_count(3)
        await _look(alice, walk, "own-words-more", (390, 844))
        await options.first.get_by_role("button", name="Use this").click()
        await expect(message).to_have_value(OWN_RIGHT)
        await expect(options).to_have_count(3)
        await alice.get_by_role("button", name="Bring my words back").click()
        await expect(message).to_have_value(OWN_WORDS)

        # What a message was started from stays with it when the words change.
        await message.fill("")
        await idea.click()
        await alice.get_by_role("button", name="Start from this").click()
        await expect(message).to_have_value("Lemon cake it is, I'll bake it.")
        await message.fill("I baked it we good")
        async with alice.expect_request(lambda r: r.url.endswith("/write/draft")) as sent:
            await help_me.click()
        assert len((await sent.value).post_data_json["started_from"]) == 1
        await expect(options).to_have_count(2, timeout=WAIT)
        await expect(options.first).to_contain_text("I baked it, we're good")
        await expect(options.nth(1)).to_contain_text("I baked the lemon cake")
        await expect(drafts.get_by_test_id("draft-missing")).to_have_count(0)
        for size in ((1280, 800), (390, 844)):
            await _look(alice, walk, "started-from", size)
        # Switched off, it no longer goes along; her words still get a wording.
        await idea.click()
        await expect(message).to_have_value("I baked it we good")
        async with alice.expect_request(lambda r: r.url.endswith("/write/draft")) as sent:
            await help_me.click()
        assert (await sent.value).post_data_json["started_from"] == []
        await expect(options).to_have_count(1, timeout=WAIT)
        await expect(options.first).to_contain_text("I baked it, we're good")

    async def alice_picks_topics_and_says_what_to_change():
        # What Diadi found is switched on and off beside the message, one or
        # several, and never touches what Alice wrote. Then she says what to
        # change in it.
        ids = await _dana_and_eli()
        await alice.goto(f"{WEB}/write?partner={ids['Dana']}")
        message = alice.locator("#your-message")
        drafts = alice.get_by_test_id("drafts")
        options = drafts.get_by_test_id("draft")
        help_me = alice.get_by_role("button", name="Help me word it")
        cake = alice.get_by_role("button", name="The lemon cake", exact=True)
        sunday = alice.get_by_role("button", name="Sunday at 11", exact=True)
        on = alice.get_by_test_id("topic-on")
        await expect(cake).to_be_visible(timeout=60_000)
        await expect(help_me).to_be_disabled()
        # From the keyboard too.
        await cake.focus()
        await alice.keyboard.press("Space")
        await expect(cake).to_have_attribute("aria-pressed", "true")
        await expect(on).to_contain_text("You two settled on lemon.")
        for size in ((1280, 800), (390, 844)):
            await _look(alice, walk, "one-topic", size)
        await sunday.click()
        await expect(on).to_have_count(2)
        # Nothing typed: one message for both.
        async with alice.expect_request(lambda r: r.url.endswith("/write/draft")) as sent:
            await help_me.click()
        assert [t["in_box"] for t in (await sent.value).post_data_json["started_from"]] == [False, False]
        await expect(options.first).to_contain_text("See you Sunday at 11", timeout=WAIT)
        await expect(options.first).to_contain_text("Lemon cake it is")
        # Typed words stay as they are when a topic goes on or off, and are in
        # the message that takes up both.
        await message.fill("Hope the new flat isnt too cold")
        await sunday.click()
        await expect(on).to_have_count(1)
        await sunday.click()
        await expect(message).to_have_value("Hope the new flat isnt too cold")
        await help_me.click()
        both = "Hope the new flat isn't too cold. Lemon cake it is, and see you Sunday at 11"
        await expect(options.first).to_contain_text(both, timeout=WAIT)
        await expect(options.nth(1)).to_contain_text("Your words, corrected")
        for size in ((1280, 800), (390, 844), (320, 640)):
            await _look(alice, walk, "two-topics", size)

        # One of those offered, changed the way she says, goes under it.
        await options.first.get_by_role("button", name="Change it").click()
        line = options.first.get_by_label("What should change?")
        await expect(line).to_be_focused()
        await line.fill("mention I'm free after 3")
        await line.press("Enter")
        await expect(options).to_have_count(3, timeout=WAIT)
        await expect(options.nth(1)).to_contain_text(f"{both}. I'm free after 3")
        await expect(options.nth(1)).to_contain_text("Changed: mention I'm free after 3")
        # The keyboard stays by the one that was changed.
        await expect(options.first.get_by_role("button", name="Change it")).to_be_focused()
        await expect(message).to_have_value("Hope the new flat isnt too cold")

        # In the box: change after change, and back through them one by one.
        mine = "See you Sunday, I'll bring the lemon cake"
        later = f"{mine}. I'm free after 3"
        await message.fill(mine)
        change = alice.get_by_role("button", name="Change it").first
        await change.click()
        box = alice.get_by_test_id("change-it").get_by_label("What should change?")
        await box.fill("mention I'm free after 3")
        await box.press("Enter")
        await expect(message).to_have_value(later, timeout=WAIT)
        await expect(box).to_have_value("")
        await box.fill("warmer")
        await alice.get_by_role("button", name="Apply").click()
        await expect(message).to_have_value(later.replace("See you", "Can't wait to see you"), timeout=WAIT)
        for size in ((1280, 800), (390, 844), (320, 640)):
            await _look(alice, walk, "change-it", size)
        await alice.get_by_role("button", name="Put it back").click()
        await expect(message).to_have_value(later)
        await alice.get_by_role("button", name="Bring my words back").click()
        await expect(message).to_have_value(mine)
        await expect(alice.get_by_test_id("write-replaced")).to_have_count(0)
        # What she writes while Diadi is at it is never written over.
        hold = asyncio.Event()

        async def later_on(route):
            await hold.wait()
            await route.continue_()

        await alice.route("**/write/change", later_on)
        try:
            await box.fill("warmer")
            await box.press("Enter")
            await message.fill(f"{mine}. And candles")
            hold.set()
            await expect(alice.get_by_test_id("change-it")).to_contain_text("You wrote more meanwhile", timeout=WAIT)
            await expect(message).to_have_value(f"{mine}. And candles")
            await expect(box).to_have_value("warmer")
        finally:
            hold.set()
            await alice.unroute("**/write/change")
        # With nothing in the box there is nothing to change, and the first
        # letters of what comes next go in the box.
        await message.fill("")
        await expect(change).to_be_disabled()
        await message.press_sequentially("Hi Dana")
        await expect(message).to_have_value("Hi Dana")
        await expect(message).to_be_focused()

    async def no_topics_where_someone_may_be_at_risk():
        # A read that ends while the page is open can find that someone may be at
        # risk. Then what was found before is no longer offered, nor sent along.
        ids = await _dana_and_eli()
        read = {"risk": False}

        async def analysis(route):
            answer = await route.fetch()
            found = await answer.json()
            if read["risk"]:
                found |= {"safety": True, "suggestions": []}
            await route.fulfill(response=answer, json={**found, "updating": not read["risk"]})

        await alice.route("**/partners/*/analysis", analysis)
        try:
            await alice.goto(f"{WEB}/write?partner={ids['Dana']}")
            cake = alice.get_by_role("button", name="The lemon cake", exact=True)
            await expect(cake).to_be_visible(timeout=60_000)
            await cake.click()
            await expect(alice.get_by_test_id("topic-on")).to_have_count(1)
            read["risk"] = True
            await expect(alice.get_by_test_id("suggestions-safety")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_test_id("topics")).to_have_count(0)
            await expect(alice.get_by_role("button", name="Help me word it")).to_be_disabled()
        finally:
            await alice.unroute("**/partners/*/analysis")

    async def what_a_message_is_about_stays():
        # A read of the chat can end while Alice writes, and no longer find what
        # the page opened with. Her message is still about it.
        ids = await _dana_and_eli()
        read = {"again": False}

        async def analysis(route):
            answer = await route.fetch()
            found = await answer.json()
            found["suggestions"] = [] if read["again"] else [{
                "id": "set1", "kind": "thanks", "reason": "Dana brought the cake tin back.",
                "draft": "Thanks for bringing the cake tin back!", "goal": None, "cites": ["set-message"],
                "reply_to": None, "around": [],
            }]
            # Asked for again until the read is over.
            await route.fulfill(response=answer, json={**found, "updating": not read["again"]})

        await alice.route("**/partners/*/analysis", analysis)
        try:
            await alice.goto(f"{WEB}/write?partner={ids['Dana']}&s=set1")
            message = alice.locator("#your-message")
            await expect(message).to_have_value("Thanks for bringing the cake tin back!", timeout=WAIT)
            on = alice.get_by_test_id("topic-on")
            await expect(on).to_contain_text("Dana brought the cake tin back.")
            await message.fill("Got it, youre a star")
            async with alice.expect_response(lambda r: r.url.endswith("/analysis")):
                read["again"] = True
            await expect(alice.get_by_role("button", name="The lemon cake", exact=True)).to_be_visible(timeout=WAIT)
            await alice.wait_for_timeout(3000)
            await expect(on).to_contain_text("Dana brought the cake tin back.")
            async with alice.expect_request(lambda r: r.url.endswith("/write/draft")) as sent:
                await alice.get_by_role("button", name="Help me word it").click()
            (about,) = (await sent.value).post_data_json["started_from"]
            assert about == {"id": "set1", "cites": ["set-message"], "in_box": True}, about
        finally:
            await alice.unroute("**/partners/*/analysis")

    async def _dana_and_eli() -> dict:
        listed = await alice.evaluate(
            "async () => (await (await fetch('/api/partners', {credentials: 'include'})).json()).partners"
        )
        return {p["name"]: p["id"] for p in listed}

    async def _write_until_read_by(partner_id: str, who: str) -> None:
        """Open Write until it says who read the chat ("" for the usual model).
        A chat read in the last STANDIN_REREAD_SECONDS isn't read again yet, and
        live sync's own read of the step before may only just have ended."""
        read_by = alice.get_by_test_id("read-by")
        for tries_left in range(9, -1, -1):
            await alice.goto(f"{WEB}/write?partner={partner_id}")
            await expect(alice.get_by_role("heading", name="Write to Dana")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_test_id("write-context")).to_be_visible(timeout=WAIT)
            try:
                if who:
                    await expect(read_by).to_have_text(f"Your chat was read by {who}.", timeout=4000)
                else:
                    # From the server too: the page starts without the line.
                    said = await alice.evaluate(
                        "async () => (await (await fetch('/api/partners/" + partner_id + "/analysis', "
                        "{credentials: 'include'})).json())"
                    )
                    assert said["status"] == "ready" and not said["read_by"], said["read_by"]
                    await alice.reload()
                    await expect(alice.get_by_test_id("write-context")).to_be_visible(timeout=WAIT)
                    await expect(read_by).to_have_count(0, timeout=4000)
                return
            except AssertionError:
                if not tries_left:
                    raise
                await asyncio.sleep(1)

    async def tries_gemma_with_dana():
        # The people chosen for Gemma (docs/diadi-gemma.md): Write says who read
        # the chat, and keeps what Diadi wrote beside what Alice sent off.
        ids = await _dana_and_eli()
        message = alice.locator("#your-message")
        kept = alice.get_by_role("region", name="What you changed")
        copy = alice.get_by_role("button", name="Copy", exact=True)
        copied = alice.get_by_role("button", name="Copied")
        used = "Can't do Sunday, sorry! Tuesday?"
        choose_for_gemma(ids["Dana"])
        await _write_until_read_by(ids["Dana"], "Gemma")
        await expect(kept).to_have_count(0)
        # Browsers differ in who may copy: here every copy works.
        await alice.evaluate(
            "Object.defineProperty(navigator, 'clipboard', "
            "{value: {writeText: async () => {}}, configurable: true})"
        )
        await message.fill("I can't make Sunday and want another day")
        await alice.get_by_role("button", name="Help me word it").click()
        drafts = alice.get_by_test_id("drafts")
        await expect(drafts).to_contain_text(
            "A message you use is, beside what you change in it, until you delete it.", timeout=WAIT
        )
        await drafts.get_by_role("button", name="Use this").first.click()
        await message.fill(used)
        await copy.click()
        await expect(copied).to_be_visible(timeout=WAIT)
        await expect(kept).to_contain_text("1 of 1 message", timeout=WAIT)
        # Words of her own, put in place of Diadi's, aren't kept.
        await message.fill("Did you get my note?")
        await copy.click()
        await expect(copied).to_be_visible(timeout=WAIT)
        await unfold(alice, "What you changed")
        pairs = alice.get_by_test_id("write-changes")
        for shown_there in (
            "Gemma wrote", "I can't make Sunday after all. Could we do [day] instead?", "You copied", used
        ):
            await expect(pairs).to_contain_text(shown_there)
        await expect(pairs.get_by_role("listitem")).to_have_count(1)
        await _midshot(alice, walk, "what-you-changed")

    async def gemma_is_for_dana_alone():
        ids = await _dana_and_eli()
        read_by = alice.get_by_test_id("read-by")
        kept = alice.get_by_role("region", name="What you changed")
        try:
            await alice.goto(f"{WEB}/write?partner={ids['Eli']}")
            await expect(alice.get_by_role("heading", name="Write to Eli")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_test_id("write-context")).to_be_visible(timeout=WAIT)
            await expect(read_by).to_have_count(0)

            await alice.goto(f"{WEB}/write?partner={ids['Dana']}")
            await expect(kept).to_be_visible(timeout=WAIT)
            await unfold(alice, "What you changed")
            await alice.get_by_role("button", name="Delete these").click()
            await expect(kept).to_have_count(0, timeout=WAIT)
        finally:
            choose_for_gemma("")
        # Taken off the list: read again by the usual model, which isn't named.
        await _write_until_read_by(ids["Dana"], "")

    async def wishes_people_a_merry_christmas():
        # A holiday's page (core/occasions.py), from set answers so it is
        # Christmas whatever the day: the banner on Home under the graph, then
        # who wished Alice, who is left and who is done, and a message to Dana.
        listed = await alice.evaluate(
            "async () => (await (await fetch('/api/partners', {credentials: 'include'})).json()).partners"
        )
        dana_id = next(p["id"] for p in listed if p["name"] == "Dana")
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()

        def someone(partner_id: str, name: str, tag: str = "", **stands) -> dict:
            return {
                "partner_id": partner_id, "name": name, "has_photo": False,
                "tags": [tag] if tag else [], "said": False, "said_by": None, "said_at": None,
                "wished_you_at": None, "waiting": False, "skipped": False, **stands,
            }

        people = [
            someone(dana_id, "Dana", "Family", wished_you_at=now, waiting=True),
            someone("p_set1", "Marlow Finch", "Family"),
            someone("p_set2", "Tamsin", "Friend"),
            someone("p_set3", "Orrin Vale", "Professional"),
            someone("p_set4", "Juniper", "Friend", said=True, said_by="message", said_at=now),
            someone("p_set5", "Bram"),
        ]
        marks, asked, insisted = [], [], []

        cake = "Dana! Your lemon cake got us through the whole move."

        async def set_holiday(route):
            request = route.request
            if request.method == "POST":
                # A message from the chat (core/holiday_messages.py): one for
                # Dana, something else when asked again, and nothing to go on
                # with Marlow until Alice says what.
                person = next(p for p in people if p["partner_id"] == request.url.split("/")[-2])
                ask = request.post_data_json
                asked.append((person["name"], ask["about"], ask["not_this"]))
                if ask["anyway"]:
                    insisted.append(person["name"])
                words = {
                    "Dana": [
                        f"Merry Christmas {cake}",
                        "Merry Christmas Dana! I still think of that bench by the lake, and how you "
                        "made us all stay until the light went. It was the best evening of my summer.",
                        "thank you for lending me the good ladder, twice. merry christmas",
                    ],
                }.get(person["name"], [])
                # Held back with Bram, until it's asked for, and with Orrin even then.
                held = person["name"] == "Orrin Vale" or (
                    person["name"] == "Bram" and not ask["anyway"]
                )
                if ask["not_this"]:
                    words = ["Merry Christmas Dana! Same bench by the lake next summer?"]
                elif ask["about"]:
                    words = ["Merry Christmas, Marlow! I still have the map you drew me of the harbour."]
                elif person["name"] == "Bram" and not held:
                    words = ["Merry Christmas, Bram! That tent held up in the end."]
                drafts = [
                    {"text": text, "why": "The cake", "reply_to": None, "cites": ["c1"], "around": ["c1"]}
                    for text in words
                ]
                if person["name"] == "Dana":
                    await asyncio.sleep(3)
                await route.fulfill(
                    json={
                        "status": "ready", "uses_chat": True, "live": None,
                        "drafts": drafts,
                        "held_back": held,
                        "missing": None if words or held else "What's a memory you share, or something to thank them for?",
                        "quotes": {
                            "c1": {"from_me": False, "sent_at": now, "text": "I left a lemon cake on your step"}
                        },
                    }
                )
                return
            if request.method == "PUT":
                person = next(p for p in people if p["partner_id"] == request.url.rsplit("/", 1)[-1])
                mark = request.post_data_json["mark"]
                marks.append((person["name"], mark))
                person |= {
                    "said": mark == "said", "said_by": "you" if mark == "said" else None,
                    "skipped": mark == "skipped", "waiting": False,
                }
                await route.fulfill(status=204)
                return
            summary = {
                "id": "christmas-2026", "name": "Christmas", "wish": "a merry Christmas",
                "greetings": ["Merry Christmas", "Happy Christmas", "Happy holidays"],
                "people_count": sum(not p["skipped"] for p in people),
                "said_count": sum(p["said"] for p in people),
                "waiting_count": sum(p["waiting"] for p in people),
            }
            whole = request.url.endswith("/occasions")
            await route.fulfill(json={"occasions": [summary]} if whole else {**summary, "people": people})

        holiday = re.compile(r"/api/occasions(/|$)")
        await alice.route(holiday, set_holiday)
        await alice.goto(f"{WEB}/hub")
        banner = alice.get_by_test_id("occasion-banner")
        await expect(banner).to_contain_text("1 person wished you a merry Christmas", timeout=WAIT)
        graph = alice.get_by_test_id("activity-graph")
        await expect(graph.get_by_test_id("activity-small")).to_be_visible(timeout=WAIT)
        above, below = await graph.bounding_box(), await banner.bounding_box()
        gap = below["y"] - (above["y"] + above["height"])
        assert 0 <= gap < 60, f"the banner is {gap}px under the graph"
        await walk._shoot("holiday-banner")
        await banner.click()

        await alice.wait_for_url("**/occasions/christmas-2026", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Christmas", exact=True)).to_be_visible(timeout=WAIT)
        progress = alice.get_by_test_id("holiday-progress")
        await expect(progress).to_have_text("1 of 6 wished a merry Christmas")
        waiting = alice.get_by_role("region", name="Wished you a merry Christmas")
        await expect(waiting.get_by_role("listitem")).to_have_count(1)
        dana = waiting.get_by_test_id("holiday-Dana")
        rest = alice.get_by_role("region", name="Everyone else")
        await expect(rest.get_by_role("listitem")).to_have_count(4)
        await expect(alice.get_by_text("Already wished")).to_be_visible()
        await _midshot(alice, walk, "holiday")

        # Writing starts from something in their chat, and shows which message.
        await dana.get_by_role("button", name="Write to Dana").click()
        message = dana.get_by_label("Your message to Dana")
        # The plain greeting is there, and it says that more is coming.
        await expect(message).to_have_value("Merry Christmas, Dana!")
        await expect(dana.get_by_text("Writing your messages")).to_be_visible()
        options = dana.get_by_test_id("holiday-options")
        await expect(options.get_by_role("button")).to_have_count(3, timeout=WAIT)
        await expect(dana.get_by_text("Writing your messages")).to_have_count(0)
        # Nothing is put in the box until she picks one.
        await expect(message).to_have_value("Merry Christmas, Dana!")
        await _midshot(alice, walk, "holiday-options")
        await options.get_by_role("button", name="lemon cake").click()
        await expect(message).to_have_value(f"Merry Christmas {cake}")
        # Sending it is what comes next, without looking for it.
        await expect(dana.get_by_role("link", name="Open in WhatsApp")).to_be_in_viewport()
        await expect(dana.get_by_role("button", name="From 1 message")).to_be_visible()
        await dana.get_by_role("button", name="Happy holidays").click()
        await expect(message).to_have_value(f"Happy holidays {cake}")
        # Another greeting goes where hers was, in her capitals.
        await expect(options.get_by_role("button", name="good ladder")).to_have_text(
            "thank you for lending me the good ladder, twice. happy holidays"
        )
        await walk._shoot("holiday-options")
        # Others are asked for only when she asks, and hers stays in the box.
        await dana.get_by_role("button", name="More options").dblclick()
        await expect(options).to_contain_text("Same bench by the lake", timeout=WAIT)
        await expect(message).to_have_value(f"Happy holidays {cake}")
        await options.get_by_role("button", name="Same bench").click()
        await expect(message).to_have_value("Happy holidays Dana! Same bench by the lake next summer?")
        assert [(name, about) for name, about, _ in asked] == [("Dana", ""), ("Dana", "")], asked
        assert cake in asked[1][2] and "good ladder" in asked[1][2], asked
        # Closed and opened again, the latest are there, and nobody is asked.
        await dana.get_by_role("button", name="Write to Dana").click()
        await expect(options).to_have_count(0)
        await dana.get_by_role("button", name="Write to Dana").click()
        await expect(options).to_contain_text("Same bench by the lake", timeout=WAIT)
        await expect(message).to_have_value("Happy holidays Dana! Same bench by the lake next summer?")
        assert len(asked) == 2, asked
        # Alice picks the greeting, and her own words stay when she changes it.
        await message.fill("")
        await dana.get_by_role("button", name="Happy holidays").click()
        await expect(message).to_have_value("Happy holidays, Dana!")
        await message.press("End")
        await message.press_sequentially(" See you Sunday.")
        await dana.get_by_role("button", name="Merry Christmas").click()
        await expect(message).to_have_value("Merry Christmas, Dana! See you Sunday.")
        # One of them in place of her own words: those come back with a tap.
        await options.get_by_role("button", name="Same bench").click()
        await expect(message).to_have_value("Merry Christmas Dana! Same bench by the lake next summer?")
        await dana.get_by_role("button", name="Bring my words back").click()
        await expect(message).to_have_value("Merry Christmas, Dana! See you Sunday.")
        await expect(dana.get_by_role("button", name="Bring my words back")).to_have_count(0)
        # What she began is still there after WhatsApp made the page reload.
        await alice.reload()
        await dana.get_by_role("button", name="Write to Dana").click(timeout=WAIT)
        await expect(message).to_have_value("Merry Christmas, Dana! See you Sunday.")
        send = dana.get_by_role("link", name="Open in WhatsApp")
        await expect(send).to_have_attribute(
            "href",
            "https://wa.me/15550100021?text="
            + urllib.parse.quote("Merry Christmas, Dana! See you Sunday.", safe="!'()*"),
            timeout=WAIT,
        )
        # What she began isn't written over: help with it is asked for.
        assert len(asked) == 2, asked
        await _midshot(alice, walk, "holiday-write")

        # Done by hand, she stays where she was, and it can be undone.
        await dana.get_by_role("button", name="Done: you wished Dana well").click()
        await expect(dana).to_contain_text("You wished them well")
        await expect(progress).to_have_text("2 of 6 wished a merry Christmas")
        await dana.get_by_role("button", name="Undo").click()
        await expect(progress).to_have_text("1 of 6 wished a merry Christmas")
        await alice.get_by_role("group", name="Show").get_by_role("button", name="Friend").click()
        await expect(alice.get_by_test_id("holiday-Tamsin")).to_be_visible()
        await expect(alice.get_by_test_id("holiday-Dana")).to_have_count(0)
        tamsin = alice.get_by_test_id("holiday-Tamsin")
        # Left out without asking Diadi for a message first.
        await tamsin.get_by_role("button", name="Leave out Tamsin").click()
        assert not any(name == "Tamsin" for name, _, _ in asked), asked
        await expect(progress).to_have_text("1 of 5 wished a merry Christmas")
        # Pressed by mistake, one tap where it was puts her back.
        await tamsin.get_by_role("button", name="Put Tamsin back").click()
        await expect(progress).to_have_text("1 of 6 wished a merry Christmas")
        await tamsin.get_by_role("button", name="Leave out Tamsin").click()
        await expect(progress).to_have_text("1 of 5 wished a merry Christmas")
        assert marks == [
            ("Dana", "said"), ("Dana", "not_said"),
            ("Tamsin", "skipped"), ("Tamsin", "not_said"), ("Tamsin", "skipped"),
        ], marks
        await alice.get_by_role("group", name="Show").get_by_role("button", name="All", exact=True).click()
        # Held back, it says so, and can still be asked for.
        bram = alice.get_by_test_id("holiday-Bram")
        await bram.get_by_role("button", name="Write to Bram").click()
        await expect(bram.get_by_text("Diadi held back on this one.")).to_be_visible(timeout=WAIT)
        words = bram.get_by_label("Your message to Bram")
        await expect(words).to_have_value("Merry Christmas, Bram!")
        await _midshot(alice, walk, "holiday-held-back")
        assert insisted == [], insisted
        await bram.get_by_role("button", name="Write some anyway").dblclick()
        await bram.get_by_role("button", name="That tent held up").click(timeout=WAIT)
        await expect(words).to_have_value("Merry Christmas, Bram! That tent held up in the end.")
        await bram.get_by_role("button", name="Write to Bram").click()
        # Asked for once and still no, only her own words bring Diadi back to it.
        orrin = alice.get_by_test_id("holiday-Orrin Vale")
        await orrin.get_by_role("button", name="Write to Orrin").click()
        await orrin.get_by_role("button", name="Write some anyway").click(timeout=WAIT)
        await expect(orrin.get_by_text("Diadi has no message for this one.")).to_be_visible(timeout=WAIT)
        await expect(orrin.get_by_role("button", name="Help me word it")).to_be_disabled()
        await orrin.get_by_label("Your message to Orrin").press("End")
        await orrin.get_by_label("Your message to Orrin").press_sequentially(" Good year.")
        await expect(orrin.get_by_role("button", name="Help me word it")).to_be_enabled()
        await orrin.get_by_role("button", name="Write to Orrin").click()
        assert insisted == ["Bram", "Orrin Vale"], insisted
        # A picture of the whole page with a message being written.
        marlow = alice.get_by_test_id("holiday-Marlow Finch")
        await marlow.get_by_role("button", name="Write to Marlow").click()
        # Nothing to go on: the greeting is there, and Diadi asks for a memory.
        words = marlow.get_by_label("Your message to Marlow")
        await expect(marlow.get_by_test_id("draft-missing")).to_contain_text("What's a memory", timeout=WAIT)
        await expect(words).to_have_value("Merry Christmas, Marlow!")
        # Closed and opened again, it isn't asked again.
        before = len(asked)
        await marlow.get_by_role("button", name="Write to Marlow").click()
        await expect(words).to_have_count(0)
        await marlow.get_by_role("button", name="Write to Marlow").click()
        await expect(marlow.get_by_test_id("draft-missing")).to_be_visible(timeout=WAIT)
        assert len(asked) == before, asked
        await words.press("End")
        await words.press_sequentially(" the map of the harbour")
        await marlow.get_by_role("button", name="Help me word it").click()
        await expect(marlow.get_by_test_id("holiday-options")).to_contain_text("map you drew me", timeout=WAIT)
        assert asked[-1] == ("Marlow Finch", "Merry Christmas, Marlow! the map of the harbour", ""), asked
        await walk._shoot("holiday-page")
        await alice.goto(f"{WEB}/partners")
        await alice.unroute(holiday, set_holiday)

    async def keeps_dana_in_mind():
        # What Dana's chat shows about her, with its source, and Alice's own
        # notes. Either can be put away, and only Alice sees them. A date Dana
        # mentions shows there too; anything about health never does.
        later = datetime.datetime.now() + datetime.timedelta(days=30)
        whatsapp_message("15550100021@c.us", f"Maya's recital is on {later.day} {later:%B %Y}")
        await alice.goto(f"{WEB}/partners")
        await open_person(alice, "Dana")
        await alice.wait_for_url(re.compile(r".*/partners/p_[0-9a-f]+$"), timeout=WAIT)
        # Live sync brings the message in and Diadi reads the chat again.
        for _ in range(60):
            found = await alice.evaluate(
                "async (id) => (await (await fetch(`/api/partners/${id}/analysis`, "
                "{credentials: 'include'})).json()).dates.length",
                alice.url.rsplit("/", 1)[1],
            )
            if found:
                break
            await asyncio.sleep(1)
        await alice.reload()
        keep = await unfold(alice, "Keep in mind")
        await expect(keep).to_contain_text("Only you see this", timeout=WAIT)
        dates = keep.get_by_role("list", name="Dates")
        await expect(dates).to_contain_text("Maya's recital", timeout=WAIT)
        await expect(dates.get_by_test_id("date-when")).to_contain_text(str(later.day))
        await expect(keep).not_to_contain_text("allergic")
        learned = keep.get_by_role("list", name="About Dana")
        await expect(learned).to_contain_text("Dana plans ahead and likes to know the time.", timeout=WAIT)
        await expect(learned.get_by_role("list", name="Where this comes from")).to_be_visible()
        await keep.get_by_role("button", name="Add a note").click()
        await keep.get_by_label("A note about Dana").fill("Loves lemon")
        await keep.get_by_role("button", name="Save note").click()
        notes = keep.get_by_role("list", name="Your notes")
        await expect(notes).to_contain_text("Loves lemon", timeout=WAIT)
        await keep.get_by_role("button", name="Edit note: Loves lemon").click()
        await keep.get_by_label("Your note about Dana").fill("Loves lemon cake")
        await keep.get_by_role("button", name="Save note").click()
        await expect(notes).to_contain_text("Loves lemon cake", timeout=WAIT)
        # Alice says the insight doesn't look right: it goes, and Undo brings it back.
        insight = alice.get_by_role("region", name="Insight")
        await insight.get_by_role("button", name="This doesn't look right", exact=True).click()
        await expect(insight).to_have_count(0, timeout=WAIT)
        taken = alice.get_by_role("status").filter(has_text="Taken away:")
        await taken.get_by_role("button", name="Undo", exact=True).click()
        await expect(insight).to_have_count(1, timeout=WAIT)
        # What helps in getting on with Dana, from the chat, with its source.
        tips = keep.get_by_role("list", name="Goes down well")
        await expect(tips).to_contain_text("Giving Dana a time as well as a day")
        await expect(keep).not_to_contain_text("therapy")
        # A link of her own: not just any address.
        await keep.get_by_role("button", name="Add a link").click()
        await keep.get_by_label("Web address").fill("javascript:alert(1)")
        await keep.get_by_role("button", name="Save link").click()
        await expect(keep.get_by_role("alert")).to_contain_text("doesn't look like a web address", timeout=WAIT)
        await keep.get_by_label("Web address").fill("example.com/lemon-cake")
        await keep.get_by_label("What it is").fill("A cake to try")
        await keep.get_by_role("button", name="Save link").click()
        links = keep.get_by_role("list", name="Your links")
        await expect(links.get_by_role("link", name=re.compile("A cake to try"))).to_have_attribute(
            "href", "https://example.com/lemon-cake", timeout=WAIT
        )
        await _midshot(alice, walk, "keep-in-mind")
        await links.get_by_role("button", name="Remove link: A cake to try").click()
        await expect(links).to_have_count(0, timeout=WAIT)
        # Put away by mistake, brought back, then put away for good.
        await tips.get_by_role("button", name=re.compile("Put away: Giving Dana")).click()
        await expect(tips).to_have_count(0, timeout=WAIT)
        await keep.get_by_role("button", name="Undo").click()
        await expect(tips).to_have_count(1, timeout=WAIT)
        await tips.get_by_role("button", name=re.compile("Put away: Giving Dana")).click()
        await expect(tips).to_have_count(0, timeout=WAIT)
        await keep.get_by_role("button", name=re.compile("Put away: Dana plans ahead")).click()
        await expect(learned).to_have_count(0, timeout=WAIT)
        await keep.get_by_role("button", name="Put away: Maya's recital").click()
        await expect(dates).to_have_count(0, timeout=WAIT)
        await keep.get_by_role("button", name=re.compile("Remove note: Loves")).click()
        await expect(notes).to_have_count(0, timeout=WAIT)

    async def dana_calls_on_whatsapp():
        # Dana calls the linked phone: it goes on Alice's journey with Dana,
        # without claiming it was answered. Fran, whose chat isn't kept, doesn't.
        assert whatsapp_call("15550100023@c.us").get("outcome") == "not a kept chat"
        answer = whatsapp_call("15550100021@c.us", video=True)
        assert answer.get("outcome") == "call kept", answer
        await alice.goto(f"{WEB}/partners")
        await open_person(alice, "Dana")
        journey = alice.get_by_role("region", name="Journey")
        call = journey.get_by_test_id("whatsapp-call")
        await expect(call).to_have_count(1, timeout=WAIT)
        await expect(call).to_contain_text("Dana called you")
        await expect(call).to_contain_text("Video call")
        await expect(journey).to_contain_text("Only you see the WhatsApp calls")
        await unfold(alice, "Journey")
        await call.scroll_into_view_if_needed()
        await _midshot(alice, walk, "whatsapp-call")

    async def keeps_a_proposed_goal():
        # With no goal open with Dana, Diadi proposes one from her chat, and
        # says which messages it comes from. Eli's chat was forgotten and
        # nothing is proposed with him.
        await alice.goto(f"{WEB}/goals")
        card = alice.get_by_role("article", name="Suggested goal with Dana")
        await expect(card).to_contain_text("Agree on a regular Sunday together", timeout=WAIT)
        await expect(alice.get_by_test_id("goal-proposal")).to_have_count(1)
        await card.get_by_role("button", name="From 1 message").click()
        await expect(card.get_by_role("list", name="Where this comes from")).to_be_visible()
        assert "%" not in await alice.get_by_role("main").inner_text()
        await _midshot(alice, walk, "goals-suggested")

        # The same on Dana's page, where Alice puts it in her own words.
        await alice.goto(f"{WEB}/partners")
        await open_person(alice, "Dana")
        card = alice.get_by_role("article", name="Suggested goal with Dana")
        await expect(card).to_contain_text("Only you see this", timeout=WAIT)
        await _midshot(alice, walk, "partner-goal-suggested")
        await card.get_by_role("button", name="Edit").click()
        await card.get_by_label("Your goal, in your words").fill("Pick one Sunday a month for us")
        await _midshot(alice, walk, "partner-goal-edit")
        await card.get_by_role("button", name="Save goal").click()
        kept = alice.get_by_role("region", name="Your goal with Dana")
        await expect(kept).to_contain_text("Pick one Sunday a month for us", timeout=WAIT)
        await expect(alice.get_by_test_id("goal-proposal")).to_have_count(0)
        await _midshot(alice, walk, "partner-goal-kept")

        # It is on her Goals too, and starts a talk with her words in.
        await alice.goto(f"{WEB}/goals")
        goal = alice.get_by_role("article", name="Pick one Sunday a month for us")
        await expect(goal.get_by_test_id("goal-progress")).to_have_text("Only you see this", timeout=WAIT)
        await expect(goal.get_by_role("link", name="Write to Dana")).to_be_visible()
        await _midshot(alice, walk, "goals-kept")
        await goal.get_by_role("link", name="Plan a call").click()
        await alice.wait_for_url(re.compile(r".*/talks/new\?partner="), timeout=WAIT)
        assert "Sunday" not in alice.url, "the goal shouldn't travel in the address"
        await open_setting(alice, "Goal")
        await expect(alice.locator("#goal")).to_have_value("Pick one Sunday a month for us", timeout=WAIT)
        # It is about Dana: picking someone else doesn't carry it to them.
        await open_setting(alice, "About the two of you")
        await alice.get_by_role("button", name="Eli", exact=True).click()
        # Neither is what she wrote about Dana: Eli has no description yet.
        await expect(alice.locator("#relationshipContext")).to_have_value("")
        await expect(alice.locator("#goal")).to_have_value("", timeout=WAIT)
        # Picked again, Dana has her goal back.
        await alice.get_by_role("button", name="Dana", exact=True).click()
        await expect(alice.locator("#goal")).to_have_value("Pick one Sunday a month for us")

        await alice.goto(f"{WEB}/goals")
        await goal.get_by_role("button", name="Remove").click()
        await expect(goal).to_have_count(0, timeout=WAIT)

        # A goal of her own is only kept: no call is planned.
        await alice.get_by_role("button", name="Add goal").click()
        form = alice.get_by_role("region", name="Add a goal")
        await form.get_by_label("With").select_option(label="Dana")
        await form.get_by_label("Your goal", exact=True).fill("Cook together once a month")
        await _midshot(alice, walk, "goals-add")
        await form.get_by_role("button", name="Save goal").click()
        goal = alice.get_by_role("article", name="Cook together once a month")
        await expect(goal.get_by_test_id("goal-progress")).to_have_text("Only you see this", timeout=WAIT)
        await expect(goal).to_contain_text("With Dana")
        await expect(form).to_have_count(0)
        assert alice.url.endswith("/goals"), alice.url
        await goal.get_by_role("button", name="Remove").click()
        await expect(goal).to_have_count(0, timeout=WAIT)

        # Dana's page always has her goals, with no goal kept as well, and
        # "Add goal", whose goal is with her.
        await alice.goto(f"{WEB}/partners")
        await open_person(alice, "Dana")
        goals = alice.get_by_test_id("partner-goals")
        await expect(goals).to_contain_text("Goals with Dana", timeout=WAIT)
        await expect(goals.get_by_role("region", name="Your goal with Dana")).to_have_count(0)
        await goals.get_by_role("button", name="Add goal").click()
        form = goals.get_by_role("region", name="Add a goal with Dana")
        await expect(form.get_by_label("With")).to_have_count(0)
        await form.get_by_label("Your goal", exact=True).fill("Walk the dog together")
        await form.get_by_role("button", name="Save goal").click()
        kept = goals.get_by_role("region", name="Your goal with Dana")
        await expect(kept).to_contain_text("Walk the dog together", timeout=WAIT)
        await expect(kept).to_contain_text("Only you see it, unless you bring it into a call.")
        await _midshot(alice, walk, "partner-goal-added")
        # Still there after a reload, and gone from her page once removed.
        await alice.reload()
        kept = alice.get_by_role("region", name="Your goal with Dana")
        await expect(kept).to_contain_text("Walk the dog together", timeout=WAIT)
        await kept.get_by_role("button", name="Remove").click()
        await expect(kept).to_have_count(0, timeout=WAIT)
        await expect(alice.get_by_test_id("partner-goals")).to_be_visible()

    async def adds_fran_by_typing():
        # Typing a name finds people on the linked WhatsApp; picking one fills
        # in the rest, from WhatsApp and Diadi's read of the chat only.
        ready = asyncio.Event()
        ready.set()

        async def picture(route):
            await ready.wait()
            await route.fulfill(status=200, content_type="image/png", body=PIXEL_PNG)

        await alice.route("**/whatsapp/picture", picture)
        try:
            await alice.goto(f"{WEB}/partners/new")
            people = alice.get_by_role("list", name="People from your WhatsApp")
            rows = people.get_by_role("checkbox")
            fran = people.get_by_role("checkbox", name=re.compile("Last message"))
            # Nothing typed: only people who aren't in Diadi yet, ten to start.
            await expect(alice.get_by_role("heading", name="Not in Diadi yet")).to_be_visible(timeout=WAIT)
            await expect(people.get_by_role("checkbox", name=re.compile("Frances Grey"))).to_be_visible(timeout=WAIT)
            await expect(rows).to_have_count(10)
            await expect(alice.get_by_text("Showing 10 of 17")).to_be_visible()
            await expect(people.get_by_text("Dana")).to_have_count(0)
            await _midshot(alice, walk, "add-from-whatsapp")
            # Someone already in shows as such, with a way to their page.
            name = alice.get_by_label("Their name")
            await name.fill("dan")
            await expect(rows).to_have_count(0)
            await expect(alice.get_by_role("link", name=re.compile("Dana.*Already in Diadi"))).to_be_visible()
            await name.fill("fr")
            await expect(rows).to_have_count(2)
            await expect(people.get_by_text("Stranger")).to_have_count(0)
            await _midshot(alice, walk, "add-typing")
            # By keyboard: the first match is Fran, from the chats.
            await fran.press("Space")
            await expect(fran).to_be_checked()
            await expect(alice.get_by_role("button", name="Change their picture, from WhatsApp")).to_be_visible(timeout=WAIT)
            # Enter in the search brings nobody in.
            await name.press("Enter")
            await expect(alice.get_by_role("button", name="Bring in Fran")).to_be_enabled()
            # Dana's kept chat may be looked at meanwhile (live sync); Fran's isn't.
            assert "15550100023@c.us" not in [c["chat_id"] for c in waha_calls("chat_messages")], (
                "Fran's chat was read before Alice brought it in"
            )
            await _midshot(alice, walk, "add-picked")
            # Not them after all: the picture goes too.
            await alice.get_by_role("button", name="Clear", exact=True).click()
            await expect(fran).not_to_be_checked()
            await expect(alice.get_by_role("button", name="Add a picture (optional)")).to_be_visible()
            # Picked again and brought in before the picture has come: it is
            # still kept, as the last check here sees.
            ready.clear()
            await fran.click()
            await alice.get_by_role("button", name="Bring in Fran").click()
            await expect(alice.get_by_role("heading", name="Relationship context")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_test_id("prefill-status")).to_contain_text("Filled in from your WhatsApp chat", timeout=WAIT)
            await assert_readable(alice.get_by_test_id("prefill-status"))
            await expect(alice.get_by_label("Your bond with Fran")).to_have_value(
                "Family. We plan Sundays with the kids together."
            )
            await expect(alice.get_by_role("button", name="Family")).to_have_attribute("aria-pressed", "true")
            ready.set()
            await _midshot(alice, walk, "add-filled-in")
            # Clearing what Diadi filled in clears it for good.
            await alice.get_by_label("Your bond with Fran").fill("")
            await alice.get_by_role("button", name="Family").click()
            await alice.get_by_role("button", name="Done").click()
            await alice.wait_for_url(re.compile(r".*/partners/p_[0-9a-f]+$"), timeout=WAIT)
            await expect(alice.get_by_role("heading", name="Fran", exact=True)).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_test_id("partner-photo").first).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_text("We plan Sundays with the kids together")).to_have_count(0)
        finally:
            ready.set()
            await alice.unroute("**/whatsapp/picture")

    async def adds_several_at_once():
        # The rest of Alice's WhatsApp: everyone loaded, one ticked off again,
        # then everyone, loaded or not.
        await alice.goto(f"{WEB}/partners/new")
        rows = alice.get_by_role("list", name="People from your WhatsApp").get_by_role("checkbox")
        await expect(alice.get_by_text("Showing 10 of 16")).to_be_visible(timeout=2 * WAIT)
        await alice.get_by_role("checkbox", name="Select 10 loaded").click()
        await expect(alice.get_by_role("button", name="Bring in 10 people")).to_be_visible()
        gus = rows.filter(has_text="Gus")
        await gus.click()
        await expect(gus).not_to_be_checked()
        await expect(alice.get_by_role("checkbox", name="Select 10 loaded")).to_have_attribute("aria-checked", "mixed")
        await expect(alice.get_by_role("button", name="Bring in 9 people")).to_be_visible()
        await _midshot(alice, walk, "add-several")
        # More load unticked, and the first of them has the focus.
        await alice.get_by_role("button", name="Load 6 more").click()
        await expect(rows).to_have_count(16)
        await expect(rows.nth(10)).to_be_focused()
        await expect(rows.nth(10)).not_to_be_checked()
        await expect(alice.get_by_role("button", name="Bring in 9 people")).to_be_visible()
        # A search keeps who was ticked, and clearing it brings the list back
        # as it was.
        await alice.get_by_label("Their name").fill("zz")
        await expect(rows).to_have_count(0)
        await expect(alice.get_by_role("button", name="Bring in 9 people")).to_be_visible()
        await alice.get_by_label("Their name").fill("")
        await expect(rows).to_have_count(16)
        # Everyone, from a fresh start with ten loaded.
        await alice.reload()
        await expect(alice.get_by_text("Showing 10 of 16")).to_be_visible(timeout=2 * WAIT)
        await alice.get_by_role("button", name="Select everyone (16)").click()
        await expect(alice.get_by_role("button", name="Bring in 16 people")).to_be_visible()
        await alice.get_by_role("button", name="Load 6 more").click()
        await expect(rows.nth(15)).to_be_checked()
        for left_out in ("Tomas", "Uma"):
            await rows.filter(has_text=left_out).click()
        await alice.get_by_label("Their name").fill("hana")
        await expect(rows).to_have_count(1)
        await assert_readable(alice.get_by_role("button", name="Bring in 14 people"))
        await _midshot(alice, walk, "add-everyone")
        await alice.get_by_role("button", name="Bring in 14 people").click()
        await alice.wait_for_url("**/partners/import/progress", timeout=2 * WAIT)
        await expect(alice.get_by_role("heading", name="Your people are in")).to_be_visible(timeout=WAIT)
        people = await alice.evaluate(
            "async () => (await (await fetch('/api/whatsapp/import', {credentials: 'include'})).json())"
            ".people.map((p) => [p.partner_id, p.name])"
        )
        names = {name for _, name in people}
        assert {"Gus", "Hana", "Frances Grey"} <= names and not {"Tomas", "Uma"} & names, names
        # With Dana and Fran from before; Eli's chat was forgotten.
        assert len(people) == 14 + 2, names
        # Out again, so the walk goes on with only the people it knows.
        for partner_id, name in people:
            if name not in ("Dana", "Eli", "Fran"):
                gone = await alice.evaluate(
                    "async (id) => (await fetch(`/api/partners/${id}`, {method: 'DELETE', credentials: 'include'})).status",
                    partner_id,
                )
                assert gone in (200, 204), gone

    async def clears_a_wrong_at_risk():
        # "Someone may not be safe" stays, whatever later reads say, until Alice
        # clears it on Dana's page. Only a read with a newer message brings it back.
        dana = (await _dana_and_eli())["Dana"]
        opener = alice.get_by_test_id("clear-at-risk")
        sure = alice.get_by_test_id("clear-at-risk-sure")
        yes = sure.get_by_role("button", name="Yes, nobody is at risk", exact=True)
        keep = sure.get_by_role("button", name="Keep it", exact=True)
        # The card "How you two are doing".
        card = alice.get_by_role("heading", name="How you two are doing", exact=True).locator("xpath=../../..")
        before = alice.viewport_size

        async def analysis() -> dict:
            return await alice.evaluate(
                "async (id) => (await (await fetch(`/api/partners/${id}/analysis`, {credentials: 'include'})).json())",
                dana,
            )

        async def read_once_more(at_risk: bool, message: str = "") -> bool:
            """The answer of a new read: after a message, or of the same ones."""
            reads_say_at_risk(at_risk)
            last = (await analysis())["analysed_at"]
            if message:
                assert whatsapp_message("15550100021@c.us", message).get("outcome") == "chat will be read"
            for _ in range(60):
                await asyncio.sleep(1)
                if not message:
                    await alice.evaluate(
                        "async (id) => (await fetch(`/api/partners/${id}/analysis/read`, "
                        "{method: 'POST', credentials: 'include'})).status",
                        dana,
                    )
                now = await analysis()
                if now["analysed_at"] != last and not now["updating"] and now["status"] == "ready":
                    return now["safety"]
            raise AssertionError(f"Dana's chat wasn't read again: {now['status']}")

        async def reason_box(card) -> dict:
            return await card.get_by_text("someone may not be safe").first.bounding_box()

        async def shot(label: str) -> None:
            await _midshot(alice, walk, label)
            if os.environ.get("E2E_LOG_SHOTS"):
                jpg = await card.screenshot(type="jpeg", quality=70)
                print(f"=====SHOT {walk.name}-{walk.n:02d}-{label}.jpg", flush=True)
                print(base64.b64encode(jpg).decode(), flush=True)
                print("=====END", flush=True)

        try:
            assert await read_once_more(True, "Are you home later?") is True
            assert await read_once_more(False, "Never mind, all good") is True
            await alice.goto(f"{WEB}/partners/{dana}")
            await expect(opener).to_be_visible(timeout=WAIT)
            await expect(card).to_contain_text("suggests nothing here")
            # The usual model says only that someone may not be safe, not where.
            await expect(card.get_by_test_id("raised-by-unknown")).to_be_visible(timeout=WAIT)

            # Home and People have her first, and offer only her page.
            await alice.goto(f"{WEB}/hub")
            first = alice.locator("main article").first
            await expect(first).to_have_attribute("data-testid", "coming-up-safety", timeout=WAIT)
            await expect(first).to_contain_text("Dana")
            assert await alice.locator("main article").filter(has_text="Dana").count() == 1
            await first.get_by_role("link", name="See why Dana needs a look").click()
            await alice.wait_for_url(f"**/partners/{dana}", timeout=WAIT)
            await alice.goto(f"{WEB}/partners")
            row = alice.locator("[data-testid^=person-]").first
            await expect(row).to_have_attribute("data-testid", "person-Dana", timeout=WAIT)
            await expect(row).to_contain_text("Needs a look")
            await expect(row.get_by_role("link", name=re.compile("Write|Call"))).to_have_count(0)

            # Read by the two at Amazon, it says which messages raised it: folded,
            # by keyboard too, with who wrote and what was said around them.
            choose_for_gemma(dana)
            try:
                assert await read_once_more(True, "He has my keys and I'm scared to go home") is True
                # A read begun before that message came names the one before it.
                for _ in range(30):
                    now = await analysis()
                    if any("scared" in now["raised_quotes"][c]["text"] for c in now["raised_by"]):
                        break
                    await read_once_more(True)
            finally:
                choose_for_gemma("")
            await alice.goto(f"{WEB}/partners/{dana}")
            raised = card.get_by_test_id("raised-by")
            toggle = raised.get_by_role("button", name=re.compile(r"^From \d+ messages?$"))
            await expect(toggle).to_have_attribute("aria-expanded", "false", timeout=WAIT)
            await expect(card).not_to_contain_text("scared to go home")
            assert (await reason_box(card))["y"] < (await toggle.bounding_box())["y"]
            await toggle.focus()
            await alice.keyboard.press("Enter")
            await expect(raised.get_by_role("list")).to_contain_text("scared to go home")
            cited = raised.get_by_role("listitem").filter(has_text="this is what it comes from")
            await expect(cited.first).to_contain_text("Dana")
            assert await raised.get_by_role("listitem").count() > await cited.count()
            await alice.keyboard.press("Tab")
            await expect(opener).to_be_focused()
            for width, height in ((390, 844), (1280, 800)):
                await _look(alice, walk, "safety-page-open", (width, height))
            await toggle.click()
            await expect(raised.get_by_role("list")).to_have_count(0)
            await expect(opener).to_have_text("Clear this: nobody is at risk")
            # Under the reason, or it reads as Diadi saying that nobody is.
            reason = card.get_by_text("someone may not be safe").first
            assert (await reason.bounding_box())["y"] < (await opener.bounding_box())["y"]

            sizes = [(320, 640), (390, 844)] + ([(1280, 800)] if walk.name == "desktop" else [])
            for width, height in sizes:
                await alice.set_viewport_size({"width": width, "height": height})
                await shot(f"at-risk-{width}")
                await opener.click()
                await expect(sure).to_contain_text("may say this again")
                for button in (yes, keep):
                    box = await button.bounding_box()
                    assert box and box["height"] >= 44 and box["x"] >= 0 and box["x"] + box["width"] <= width, box
                await shot(f"at-risk-sure-{width}")
                await keep.click()
                await expect(sure).to_have_count(0)

            # By keyboard: the focus goes along, first to the answer that changes nothing.
            await opener.focus()
            await alice.keyboard.press("Enter")
            await expect(keep).to_be_focused()
            await alice.keyboard.press("Enter")
            await expect(opener).to_be_focused()
            await alice.keyboard.press("Enter")
            await expect(keep).to_be_focused()

            # It fails: that is said, nothing changed, and it can be pressed again.
            clearing = "**/api/partners/*/analysis/clear"
            pressed = []

            async def fails(route):
                pressed.append("failed")
                await route.fulfill(status=503, json={"detail": "Diadi couldn't do that just now"})

            async def slowly(route):
                pressed.append("sent")
                await asyncio.sleep(1)
                await route.continue_()

            await alice.route(clearing, fails)
            await yes.click()
            await expect(sure.get_by_role("alert")).to_have_text("Diadi couldn't do that just now", timeout=WAIT)
            await expect(yes).to_be_enabled()
            await shot("at-risk-failed")
            await alice.unroute(clearing, fails)
            assert (await analysis())["safety"] is True

            # Pressed twice, it is asked once, and the status comes back.
            await alice.route(clearing, slowly)
            if walk.name == "desktop":
                await yes.focus()
                await alice.keyboard.press("Enter")
                await alice.keyboard.press("Enter")
            else:
                await yes.dblclick()
            await expect(yes).to_be_disabled()
            await expect(sure).to_have_count(0, timeout=WAIT)
            await expect(opener).to_have_count(0)
            await alice.unroute(clearing, slowly)
            assert pressed == ["failed", "sent"], pressed
            await expect(card).not_to_contain_text("may not be safe")
            await expect(card).not_to_contain_text("Needs a look")
            await alice.wait_for_timeout(1500)
            await shot("at-risk-cleared")

            # The same messages can't bring it back, nor can a newer one by itself.
            assert await read_once_more(True) is False
            assert await read_once_more(False, "See you Sunday") is False
            # A read that sees danger with a newer message there can.
            assert await read_once_more(True, "Call me?") is True
            await alice.reload()
            await expect(opener).to_be_visible(timeout=WAIT)
        finally:
            reads_say_at_risk(False)
            if before:
                await alice.set_viewport_size(before)

    async def removes_imported_people():
        # Removing someone deletes what was brought in for them.
        for name in ("Dana", "Eli", "Fran"):
            await alice.goto(f"{WEB}/partners")
            await open_person(alice, name)
            await alice.get_by_role("button", name=f"Remove {name}").click()
            await alice.get_by_role("button", name="Remove", exact=True).click()
            await alice.wait_for_url("**/partners", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Nobody here yet")).to_be_visible(timeout=WAIT)
        left = await alice.evaluate(
            "async () => (await (await fetch('/api/whatsapp/import', {credentials: 'include'})).json()).people"
        )
        assert left == [], left

    async def removes_carol():
        await alice.goto(f"{WEB}/partners/{carol['id']}")
        await alice.get_by_role("button", name="Remove Carol").click()
        await alice.get_by_role("button", name="Remove", exact=True).click()
        await alice.wait_for_url("**/partners", timeout=WAIT)
        await expect(alice.get_by_role("heading", name="Nobody here yet")).to_be_visible(timeout=WAIT)
        await alice.goto(f"{WEB}/hub")
        await expect(alice.get_by_role("heading", name="Welcome to Diadi")).to_be_visible(timeout=WAIT)

    await walk.step("A new account opens on the welcome, not an empty hub", welcome)
    await walk.step("Alice adds Carol by hand, with a picture and a tag, before any talk", adds_carol)
    await walk.step("Starting a talk from Carol's page picks Carol for the call", start_talk_with_carol)
    await walk.step("Home has nothing to show yet and People shows Carol while there are no talks", hub_and_list_show_carol)
    await walk.step("Alice removes Carol and the welcome comes back", removes_carol)
    await walk.step("From the welcome, Alice links WhatsApp with the code shown in Diadi", links_whatsapp)
    await walk.step("Alice brings in two people from her WhatsApp chats", brings_people_in)
    await walk.step("Alice syncs Dana again and adds an export for older messages", fills_in_danas_history)
    await walk.step("Diadi reads Dana's chat for Alice alone, citing each point", reads_danas_chat_for_alice_alone)
    await walk.step("People shows everyone at a glance, and a circle or a status narrows the list", sees_everyone_at_a_glance)
    await walk.step("Alice leaves a word out and forgets Eli's chat in Manage sync", manages_sync)
    await walk.step("Dana writes on WhatsApp and Diadi keeps her chat current by itself", dana_writes_and_diadi_keeps_up)
    await walk.step("Home shows how much Alice was in touch each day, from what was really kept", sees_each_day_on_home)
    await walk.step("Home opens on a feed, most pressing first, with each area a tap away", home_opens_on_the_feed)
    await walk.step("Diadi suggests what Alice could write to Dana, and she sends it herself", alice_gets_help_writing_to_dana)
    await walk.step("Alice's own words come back put right, and more are a press away", alice_has_her_own_words_put_right)
    await walk.step("Alice switches topics on, and says what to change", alice_picks_topics_and_says_what_to_change)
    await walk.step("What a message is about stays when the chat is read again", what_a_message_is_about_stays)
    await walk.step("No topics where someone may be at risk", no_topics_where_someone_may_be_at_risk)
    await walk.step("Gemma is tried with Dana, and Alice sees what she changed", tries_gemma_with_dana)
    await walk.step("Gemma is for Dana alone, until she is taken off the list", gemma_is_for_dana_alone)
    await walk.step("Around Christmas, Alice sees who she has wished well and writes to them", wishes_people_a_merry_christmas)
    await walk.step("Alice keeps things in mind about Dana, from the chat and her own notes and links", keeps_dana_in_mind)
    await walk.step("Dana calls Alice on WhatsApp, and it goes on their journey", dana_calls_on_whatsapp)
    await walk.step("Diadi proposes a goal with Dana, and Alice keeps it in her own words", keeps_a_proposed_goal)
    await walk.step("Typing a name finds Fran on WhatsApp and fills in the rest", adds_fran_by_typing)
    await walk.step("Alice ticks everyone else on her WhatsApp, less two, and adds them at once", adds_several_at_once)
    await walk.step("Someone may not be safe: that stays until Alice says nobody is at risk", clears_a_wrong_at_risk)
    await walk.step("Removing them deletes what was brought in", removes_imported_people)


async def desktop(pw, server: Server, report: Report) -> None:
    walk = Walk("desktop", report)
    browser = await pw.chromium.launch()
    size = {"viewport": {"width": 1280, "height": 800}, "ignore_https_errors": LOCAL_TLS}
    alice = await (await browser.new_context(**size)).new_page()
    bob = await (await browser.new_context(**size)).new_page()
    walk.watch("alice", alice)
    walk.watch("bob", bob)
    state: dict = {}
    bot = StandinBot()
    alice_email = f"alice-{RUN}@example.com"
    state["alice_email"] = alice_email
    bob_email = f"bob-{RUN}@example.com"

    async def alice_signs_in():
        await alice.goto(f"{WEB}/")
        await expect(alice.get_by_role("heading", name="Welcome to Diadi")).to_be_visible(timeout=WAIT)
        await alice.get_by_role("link", name="Sign in to keep this on any device").click()
        await expect(alice.get_by_role("heading", name="Sign in to Diadi")).to_be_visible(timeout=WAIT)
        await sign_in_from(alice, alice_email, "Alice")
        await alice.wait_for_url("**/hub", timeout=WAIT)
        await expect(alice.get_by_role("link", name="Alice")).to_be_visible(timeout=WAIT)

    try:
        await walk.step("Alice signs in with an emailed link", alice_signs_in, True)
        await first_run(alice, walk)
        shots = OUT / "people"
        for label, check in (
            ("People's circles share their rows at every size", people_page.shares_out_the_circles),
            ("A bunch says its name and number when asked", people_page.names_a_bunch),
            ("A bunch's name can be read whole at every size", people_page.names_stay_in_view),
            ("The cursor and the keyboard each name their bunch",
             lambda b, web, _: people_page.cursor_and_keyboard_together(b, web)),
            ("A long status leaves room for the name beside it", people_page.leaves_room_for_names),
            ("A tap picks a bunch and a hold only names it",
             lambda b, web, out: people_page.taps_and_holds(b, web, out, "chromium")),
            ("People stays quick on a slow phone", lambda b, web, _: people_page.stays_quick(b, web)),
        ):
            await walk.step(label, lambda check=check: check(browser, WEB, shots))
        await make_talk(alice, walk, state)
        await invite_and_start(alice, bob, walk, state, bot)
        await spoken_nudge(alice, bob, walk, state, bot)
        # Bob's open invite page would read Alice's coming note itself and clear
        # its new-note mark before he comes back to look; park it.
        await bob.goto("about:blank")
        await end_and_recap(alice, walk, state, bot)

        async def alice_wants_note_emails():
            await alice.get_by_role("button", name="Email me when Bob adds a note").click()
            await alice.get_by_label("Your email").fill(alice_email)
            await alice.get_by_role("button", name="Turn on").click()
            await expect(alice.get_by_text("We'll email you when Bob adds a note.")).to_be_visible(timeout=WAIT)

        if MODE == "production":
            await walk.step("Alice asks to be emailed when Bob adds a note", alice_wants_note_emails)
        await bob_after(bob, walk, state)
        await alice_sees_bobs_profile(alice, walk, state)

        async def alice_gets_note_email():
            link = mailed_link(alice_email, "A new note on what you agreed in Diadi")
            # Opening it here would mark the note read before the next step
            # checks the new-note mark; the link itself is what matters.
            assert link == f"{WEB}/talks/{state['talk_id']}", link

        if MODE == "production":
            await walk.step("Bob's note reaches Alice by email, linking to the talk", alice_gets_note_email)

        async def bob_keeps():
            await bob.get_by_role("heading", name="Keep this call").scroll_into_view_if_needed()
            await sign_in_from(bob, bob_email)
            await bob.wait_for_url(f"**/invite/{state['token']}", timeout=WAIT)
            await expect(bob.get_by_text(re.compile(r"Kept on your account"))).to_be_visible(timeout=WAIT)

        async def prep_moves_with_bob():
            # Bob wrote his note before he had an account; signing in here
            # moves it to his account, so he still has it (PR 14).
            seen = await prep_seen_by(bob, state)
            assert seen["note"] == state["bob_note"], f"Bob lost his private note on signing in: {seen}"
            assert "WhatsApp Chat.txt" in seen["files"], seen
            assert "my notes.md" not in seen["files"], f"Bob sees Alice's private file: {seen}"

        async def link_holder_sees_no_prep():
            # Someone Bob forwarded the invite link to opens it in their own
            # browser: they get the talk, but neither person's private
            # preparation (PR 14).
            context = await browser.new_context(**size)
            try:
                other = await context.new_page()
                await other.goto(f"{WEB}/invite/{state['token']}")
                await expect(other.get_by_text("Running late on this").first).to_be_visible(timeout=WAIT)
                seen = await prep_seen_by(other, state)
                assert seen["note"] == "", f"the invite link opened Bob's private note: {seen}"
                assert "my notes.md" not in seen["files"], f"the invite link opened Alice's private file: {seen}"
                assert "WhatsApp Chat.txt" in seen["files"], seen
            finally:
                await context.close()

        async def bob_lists():
            await bob.goto(f"{WEB}/hub")
            # Home is what's coming up: a greeting, the days he was in touch
            # (his call with Alice today), and what needs him.
            await expect(bob.get_by_role("heading", name="Home", exact=True)).to_be_visible(timeout=WAIT)
            await expect(bob.get_by_text(re.compile(r"^Good (morning|afternoon|evening)"))).to_be_visible()
            graph = await open_graph(bob)
            called = graph.locator('button[data-day]:not([data-level="0"])')
            await expect(called).to_have_count(1, timeout=WAIT)
            await expect(called).to_have_accessible_name(re.compile(": 1 call"))
            # People: each pair in words, and starting something to the side.
            await bob.get_by_role("link", name="People", exact=True).locator("visible=true").click()
            await expect(bob.get_by_role("heading", name="Your relationships.", exact=True)).to_be_visible(timeout=WAIT)
            people = bob.get_by_role("region", name="Your people")
            card = people.get_by_test_id("person-Alice")
            await expect(card.get_by_role("link", name="Write to Alice")).to_be_visible(timeout=WAIT)
            await expect(card.get_by_role("link", name="Plan a call with Alice")).to_have_count(0)
            assert "%" not in await people.inner_text()
            await expect(bob.get_by_role("link", name="Plan a call", exact=True)).to_have_attribute("href", "/talks/new")
            await expect(bob.get_by_role("link", name="Write a message")).to_have_attribute("href", "/write")
            # Every call is a link away from home.
            await bob.goto(f"{WEB}/hub")
            await bob.get_by_role("link", name=re.compile(r"^All your calls")).click()
            await bob.wait_for_url("**/talks", timeout=WAIT)
            item = bob.get_by_role("link", name=re.compile(r"Call with Alice"))
            await expect(item.first).to_be_visible(timeout=WAIT)
            await item.first.click()
            await bob.wait_for_url(f"**/invite/{state['token']}", timeout=WAIT)
            await bob.goto(f"{WEB}/partners")
            await expect(bob.get_by_test_id("person-Alice")).to_be_visible(timeout=WAIT)

        async def alice_marks():
            await alice.goto(f"{WEB}/partners")
            bob_row = alice.get_by_test_id("person-Bob")
            await expect(bob_row).to_contain_text(re.compile(r"\d+ new notes?"), timeout=WAIT)
            await alice.goto(f"{WEB}/talks/{state['talk_id']}")
            await expect(alice.get_by_text("Running late on this").first).to_be_visible(timeout=60_000)
            await alice.wait_for_timeout(1500)
            await alice.goto(f"{WEB}/partners")
            await expect(alice.get_by_test_id("person-Bob")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_test_id("person-Bob")).not_to_contain_text(
                re.compile(r"new note"), timeout=WAIT
            )

        async def health_page():
            await open_person(alice, "Bob")
            await expect(alice.get_by_role("heading", name="Bob", exact=True)).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_text("How you two are doing")).to_be_visible()
            await expect(alice.get_by_role("heading", name="Calls together")).to_be_visible()
            await unfold(alice, "Calls together")
            await expect(alice.get_by_text(re.compile("you both checked in"))).to_be_visible()

        async def redeploy():
            server.stop()
            server.start()
            await alice.goto(f"{WEB}/talks/{state['talk_id']}")
            await expect(alice.get_by_text("CALL SUMMARY")).to_be_visible(timeout=60_000)
            await expect(alice.get_by_text("Booked the venue")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_text("You've both checked in on this call.")).to_be_visible(timeout=WAIT)
            await alice.goto(f"{WEB}/hub")
            await expect(alice.get_by_role("link", name="Alice")).to_be_visible(timeout=WAIT)
            await bob.goto(f"{WEB}/invite/{state['token']}")
            await expect(bob.get_by_text("Running late on this").first).to_be_visible(timeout=WAIT)
            await expect(bob.get_by_text(re.compile(r"Kept on your account"))).to_be_visible(timeout=WAIT)

        async def email_change():
            await alice.goto(f"{WEB}/account")
            await expect(alice.get_by_text(f"Signed in as {alice_email}")).to_be_visible(timeout=WAIT)
            await alice.get_by_role("button", name="Change your email").click()
            new_email = f"alice-new-{RUN}@example.com"
            await alice.locator("#new-email").fill(new_email)
            await alice.get_by_role("button", name="Send link").click()
            if MODE == "production":
                await expect(alice.get_by_text(f"Check {new_email}")).to_be_visible(timeout=WAIT)
                dev = alice.get_by_role("link", name="Open the confirmation link (local development only)")
                assert await dev.count() == 0, "production showed the development confirmation link"
                await alice.goto(mailed_link(new_email, "Confirm your new Diadi email address"))
            else:
                await alice.get_by_role("link", name="Open the confirmation link (local development only)").click()
            await alice.wait_for_url("**/account?email=changed", timeout=WAIT)
            await expect(alice.get_by_text(f"Your email is now {new_email}")).to_be_visible(timeout=WAIT)
            await expect(alice.get_by_text(f"Signed in as {new_email}")).to_be_visible()
            if MODE == "production":
                # The old address is told, in case it wasn't her.
                assert mail_count(alice_email, "Your Diadi email address changed") == 1

        async def alice_deletes():
            await alice.get_by_role("button", name="Delete my account").click()
            await alice.get_by_role("button", name="Delete everything").click()
            await alice.wait_for_url("**/hub", timeout=WAIT)
            await expect(alice.get_by_role("heading", name="Welcome to Diadi")).to_be_visible(timeout=WAIT)
            await bob.goto(f"{WEB}/invite/{state['token']}")
            await expect(bob.get_by_role("heading", name="Invalid Invitation")).to_be_visible(timeout=WAIT)

        async def bob_deletes():
            await bob.goto(f"{WEB}/account")
            await expect(bob.get_by_text(f"Signed in as {bob_email}")).to_be_visible(timeout=WAIT)
            await bob.get_by_role("button", name="Delete my account").click()
            await bob.get_by_role("button", name="Delete everything").click()
            await bob.wait_for_url("**/hub", timeout=WAIT)
            await expect(bob.get_by_role("link", name="Sign in to keep this on any device")).to_be_visible(
                timeout=WAIT
            )

        await walk.step("Bob keeps the talk on an account from his invite page", bob_keeps)
        await walk.step("Bob's private note moves to his account with the talk", prep_moves_with_bob)
        await walk.step("Someone else with Bob's invite link sees neither person's private preparation", link_holder_sees_no_prep)
        await walk.step("Bob finds the talk in his own list and Alice under People", bob_lists)
        await walk.step("Alice sees Bob's new notes marked, and the mark clears once read", alice_marks)
        await walk.step("Alice's partner page shows how they are doing", health_page)
        await whatsapp(alice, bob, walk, state)
        await walk.step("After a redeploy the database comes back from its backup", redeploy)
        await talk_request(alice, bob, walk, state)
        await profile(alice, walk)
        await goals(alice, walk, state)
        await events(alice, walk, state)
        await walk.step("Alice changes her email from her account page", email_change)
        await walk.step("Alice deletes her account and Bob's link stops working", alice_deletes)
        await walk.step("Bob deletes his account", bob_deletes)
        await not_the_owner(browser, size, walk)
        await walk.step(
            "Where someone may not be safe, they come first on Home and People",
            lambda: safety_first.comes_first(browser, WEB, OUT / "safety", assert_readable),
        )
        await walk.step(
            "One that comes while Home is open goes on top at once",
            lambda: safety_first.comes_while_reading(browser, WEB, OUT / "safety"),
        )
    except Abort:
        pass
    finally:
        walk.print_findings()
        await bot.close()
        await browser.close()


async def phone(pw, report: Report) -> None:
    walk = Walk("phone", report)
    browser = await pw.webkit.launch()
    device = dict(pw.devices["iPhone 13"])
    device.pop("default_browser_type", None)
    device["ignore_https_errors"] = LOCAL_TLS
    alice = await (await browser.new_context(**device)).new_page()
    bob = await (await browser.new_context(**device)).new_page()
    walk.watch("alice", alice)
    walk.watch("bob", bob)
    # Alice again, signed in, for what needs an account. Opened only after
    # the rest of the phone pass, which stays without one and runs as before.
    member: Page = None  # type: ignore[assignment]
    state: dict = {}
    bot = StandinBot()

    async def signs_in():
        await member.goto(f"{WEB}/")
        await expect(member.get_by_role("heading", name="Welcome to Diadi")).to_be_visible(timeout=WAIT)
        await member.get_by_role("link", name="Sign in to keep this on any device").click()
        await expect(member.get_by_role("heading", name="Sign in to Diadi")).to_be_visible(timeout=WAIT)
        await sign_in_from(member, PHONE_ALICE, "Alice")
        await member.wait_for_url("**/hub", timeout=WAIT)
        await expect(member.get_by_role("link", name="Account")).to_be_visible(timeout=WAIT)

    async def account_then_delete():
        await member.goto(f"{WEB}/account")
        await expect(member.get_by_text(f"Signed in as {PHONE_ALICE}")).to_be_visible(timeout=WAIT)
        row = member.get_by_role("group", name="WhatsApp")
        await expect(row.get_by_text("Active")).to_be_visible(timeout=WAIT)
        await expect(
            member.get_by_text("to delete the recordings and transcripts of calls you started")
        ).to_be_visible(timeout=WAIT)
        await member.get_by_role("button", name="Delete my account").click()
        await expect(
            member.get_by_text("Recordings and transcripts of calls you started will be deleted")
        ).to_be_visible()
        await member.get_by_role("button", name="Delete everything").click()
        await member.wait_for_url("**/hub", timeout=WAIT)
        await expect(member.get_by_role("link", name="Sign in to keep this on any device")).to_be_visible(
            timeout=WAIT
        )

    async def nav():
        await alice.goto(f"{WEB}/hub")
        await expect(alice.get_by_role("heading", name="Welcome to Diadi")).to_be_visible(timeout=WAIT)
        await expect(alice.get_by_role("link", name="Home")).to_be_visible()
        await expect(alice.get_by_role("link", name="People", exact=True)).to_be_visible()
        await expect(alice.get_by_role("link", name="Account")).to_be_visible()
        await expect(alice.get_by_role("link", name="Goals")).to_be_visible()
        await expect(alice.get_by_role("link", name="Coming up")).to_have_count(0)
        # Where the round "New Talk" button was: one button for Write and Call.
        await alice.get_by_role("button", name="New message or call").click()
        start = alice.get_by_role("group", name="Start something")
        await expect(start.get_by_role("link", name="Call")).to_have_attribute("href", "/talks/new")
        await expect(start.get_by_role("link", name="Write")).to_have_attribute("href", "/write")
        await alice.keyboard.press("Escape")
        await expect(start).to_have_count(0)
        await expect(alice.get_by_role("link", name="New Talk")).to_have_count(0)
        await expect(alice.get_by_role("navigation", name="Main navigation")).to_be_hidden()

    async def delete_talk():
        await alice.get_by_role("button", name="Delete this call").click()
        await expect(alice.get_by_text("it also deletes the recording")).to_be_visible()
        await alice.get_by_role("button", name="Delete for good").click()
        await alice.wait_for_url("**/hub", timeout=WAIT)
        # The stand-in MeetingBaas refuses the first time, as it does while a
        # call is still being transcribed: Home and Settings say so.
        notice = alice.get_by_test_id("recording-deletions")
        await expect(notice).to_contain_text("haven’t been deleted yet", timeout=WAIT)
        await alice.goto(f"{WEB}/settings")
        await expect(notice).to_contain_text("haven’t been deleted yet", timeout=WAIT)
        await bob.goto(f"{WEB}/invite/{state['token']}")
        await expect(bob.get_by_role("heading", name="Invalid Invitation")).to_be_visible(timeout=WAIT)

    try:
        await walk.step("The phone layout shows the bottom navigation", nav, True)
        await walk.step(
            "On an iPhone a tap picks a bunch of people and a hold only names it",
            lambda: people_page.taps_and_holds(browser, WEB, OUT / "people", "iphone"),
        )
        # This one keeps the sound, so deleting the call is what asks
        # MeetingBaas to delete it.
        await make_talk(alice, walk, state, anonymous=True, sound=True)
        await invite_and_start(alice, bob, walk, state, bot)
        # Bob's open invite page would read Alice's coming note itself and clear
        # its new-note mark before he comes back to look; park it.
        await bob.goto("about:blank")
        await end_and_recap(alice, walk, state, bot)
        await bob_after(bob, walk, state)
        await alice_sees_bobs_profile(alice, walk, state)
        await talk_request(alice, bob, walk, state)
        await walk.narrow(alice, [
            "/hub", "/talks/new", "/partners", "/partners/new", "/account",
            f"/talks/{state.get('next_talk_id', '')}", f"/talks/{state.get('talk_id', '')}",
        ])
        await walk.narrow(bob, [f"/invite/{state.get('token', '')}"])
        await walk.step("Alice deletes the talk and Bob's link stops working", delete_talk)
        member_context = await browser.new_context(**device)
        try:
            member = await member_context.new_page()
            walk.watch("member", member)
            await walk.step("Alice signs in on her phone with an emailed link", signs_in)
            if member.url.endswith("/hub"):
                await first_run(member, walk)
                await walk.narrow(member, ["/hub", "/partners", "/partners/new", "/account"])
                await walk.step("Her account page works on the phone, and she deletes the account", account_then_delete)
        finally:
            walk.pages.pop("member", None)
            await member_context.close()
    except Abort:
        pass
    finally:
        walk.print_findings()
        await bot.close()
        await browser.close()


async def main() -> int:
    # Start from nothing: the backend restores this backup when it starts, and
    # a run's leftovers (stand-in WhatsApp groups reuse the same ids) would
    # catch the next run's messages.
    shutil.rmtree(OUT / "server", ignore_errors=True)
    (OUT / "server").mkdir(parents=True, exist_ok=True)
    report = Report()
    server = Server(OUT / "server" / "backup" / "diadi.db")
    (OUT / "server" / "backup").mkdir(parents=True, exist_ok=True)
    server.start()
    try:
        async with async_playwright() as pw:
            for walk in (desktop, phone):
                try:
                    if walk is desktop:
                        await desktop(pw, server, report)
                    else:
                        await phone(pw, report)
                except Exception as exc:
                    report.add(walk.__name__, "pass crashed", False, f"{type(exc).__name__}: {exc}")
                    traceback.print_exc()
    finally:
        server.stop()
        report.write()
    print((OUT / "report.md").read_text())
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
