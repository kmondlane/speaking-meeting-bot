"""Home and People where someone may not be safe: they come first, in calm words.

Everyone here is made up and nothing is kept: the pages are given set answers in
place of the account's own people, in a browser of their own. What the person's
own page shows is walked in run.py, with a chat that was really kept.
"""

import base64
import datetime
import os
import re
from pathlib import Path

from playwright.async_api import Browser, Page, expect

WAIT = 20_000
SIZES = [(320, 640), (390, 844), (768, 1024), (1280, 800)]
#: Name, kind of relationship and status. The order here is the server's own.
EVERYONE = [
    ("Tamsin", "Friend", "steady"),
    ("Marlow", "Family", "needs_care"),
    ("Odette", "Professional", "too_early"),
    ("Orrin", "Professional", "strained"),
    ("Wren", "Family", "steady"),
    ("Juniper", "Life Partner", "steady"),
    ("Isolde", "Friend", "steady"),
    ("Bram", "Friend", "flourishing"),
]
WORDS = {
    "flourishing": "Flourishing",
    "steady": "Steady",
    "needs_care": "Needs care",
    "strained": "Strained",
    "too_early": "Too early to tell",
    "not_shown": "Needs a look",
}
#: Nothing a glance at Home or People should give away, or point at someone with.
GIVES_AWAY = re.compile(r"\b(safe|unsafe|safety|danger|risk|abus\w*|harm|threat\w*|hurt)\b", re.I)


def _people(look: list[str]) -> dict:
    """Everyone, with these ones needing a look. Odette's chat can't be checked."""
    people = []
    for i, (name, kind, status) in enumerate(EVERYONE):
        status = "not_shown" if name in look else status
        label = "Can't check yet" if name == "Odette" and status == "too_early" else WORDS[status]
        people.append({
            "id": f"made-up-{name.lower()}", "name": name, "relationship_context": "", "talk_count": 0,
            "health": {
                "status": status, "label": label, "trend": "not_enough_data", "reasons": [],
                "talks_considered": 0, "private": True,
            },
            "you_remember": False, "remembered_talks": 0,
            # Notes to read bring someone up, though never over who needs a look.
            "unread_follow_ups": 1 if name == "Isolde" else 0,
            "tags": [kind], "source": "manual", "has_photo": False, "relationship_suggested": False,
        })
    return {"partners": people, "total": len(people)}


def _feed(look: list[str]) -> list[dict]:
    """What Home lists, in the order the server gives it (core/feed.py)."""
    from app.diadi_models import ComingUpItem
    from core import feed

    now = datetime.datetime.now(datetime.timezone.utc)

    def item(name: str, type: str, **fields) -> ComingUpItem:
        fields.setdefault("id", f"{type}:{name}")
        return ComingUpItem(type=type, partner_id=f"made-up-{name.lower()}", partner_name=name, **fields)

    def ago(**kwargs) -> str:
        return (now - datetime.timedelta(**kwargs)).isoformat()

    items = [
        item("Orrin", "unsettled", at=ago(days=2), status="strained", status_label="Strained",
             reason="A tense exchange on 2 Dec wasn't settled in the chat."),
        item("Tamsin", "open_thread", kind="message", title="Are we still on for Saturday?",
             at=ago(hours=20), asks=True, usual_days=1),
        item("Juniper", "open_thread", kind="message", title="Board games tonight at 8, can you make it?",
             at=ago(minutes=20), today=True, asks=True,
             ends_at=(now + datetime.timedelta(hours=12)).isoformat()),
        *(item(name, "safety", id="safety", status_label="Needs a look") for name in look),
    ]
    return [found.model_dump() for found in feed.in_order(items)]


async def _picture(page: Page, out: Path, label: str) -> None:
    await page.wait_for_timeout(350)
    out.mkdir(parents=True, exist_ok=True)
    jpg = await page.screenshot(path=str(out / f"{label}.jpg"), type="jpeg", quality=75)
    if os.environ.get("E2E_LOG_SHOTS"):
        print(f"=====SHOT {label}.jpg", flush=True)
        print(base64.b64encode(jpg).decode(), flush=True)
        print("=====END", flush=True)


async def _signed_in(page: Page) -> None:
    """As anyone with people is, so the page isn't left for the sign-in page."""

    async def someone(route):
        await route.fulfill(json={
            "signed_in": True, "name": "Alma", "email": "alma@example.com", "sign_in_available": True,
        })

    await page.route("**/api/auth/me", someone)


async def comes_first(browser: Browser, web: str, out: Path, readable) -> None:
    """With one, several and nobody: the order, the words, the keyboard and the size."""
    context = await browser.new_context(device_scale_factor=2, ignore_https_errors=True)
    page = await context.new_page()
    look: list[str] = []
    stamp = {"now": 1}

    async def partners(route):
        await route.fulfill(json=_people(look))

    async def coming_up(route):
        await route.fulfill(json={"items": _feed(look)})

    async def changes(route):
        await route.fulfill(json={"stamp": f"made-up-{stamp['now']}"})

    async def glances(route):
        await route.fulfill(json={"people": []})

    await _signed_in(page)
    await page.route("**/api/partners", partners)
    await page.route("**/api/coming-up", coming_up)
    await page.route("**/api/people/changes", changes)
    await page.route("**/api/chats/glances", glances)
    cards = page.locator("main article")
    rows = page.locator("[data-testid^=person-]")

    async def fits(where: str) -> None:
        wide = await page.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert wide <= 0, f"{where}: {wide}px too wide"

    async def names(found) -> list[str]:
        return await found.evaluate_all(
            "all => all.map((el) => el.getAttribute('data-testid').startsWith('person-')"
            " ? el.getAttribute('data-testid').slice(7) : el.getAttribute('aria-label').split(', ').pop())"
        )

    try:
        for label, found in (("one", ["Wren"]), ("several", ["Wren", "Bram", "Odette"]), ("none", [])):
            look[:] = found
            await page.set_viewport_size({"width": 390, "height": 844})

            # Home: before today's message, and it only leads to their page.
            await page.goto(f"{web}/hub")
            await expect(cards).to_have_count(3 + len(found), timeout=WAIT)
            assert await names(cards) == [*sorted(found), "Juniper", "Tamsin", "Orrin"]
            await expect(page.get_by_test_id("coming-up-safety")).to_have_count(len(found))
            for i in range(len(found)):
                card = cards.nth(i)
                name = sorted(found)[i]
                assert await card.get_by_role("link").evaluate_all(
                    "all => all.map((a) => [a.getAttribute('aria-label'), a.getAttribute('href')])"
                ) == [
                    [f"Open {name}'s page", f"/partners/made-up-{name.lower()}"],
                    [f"See why {name} needs a look", f"/partners/made-up-{name.lower()}"],
                ]
                await expect(card.get_by_role("button")).to_have_count(0)
                said = await card.inner_text()
                assert "Needs a look" in said and not GIVES_AWAY.search(said), said
            if found:
                await expect(
                    page.get_by_role("status").filter(
                        has_text="1 person needs a look" if len(found) == 1 else "3 people need a look"
                    )
                ).to_have_count(1)
                for part in (cards.first.get_by_test_id("coming-up-when"), cards.first.get_by_role("heading"),
                             cards.first.get_by_text("See why")):
                    await readable(part)
                # Tab goes on from the row to this card, before any other.
                await page.get_by_role("navigation", name="Feed and areas").get_by_role("link").last.focus()
                await page.keyboard.press("Tab")
                await expect(cards.first.get_by_role("link").first).to_be_focused()
                await page.keyboard.press("Tab")
                await expect(cards.first.get_by_role("link").last).to_be_focused()
            for width, height in SIZES:
                await page.set_viewport_size({"width": width, "height": height})
                await fits(f"Home, {label}, {width}")
                if found:
                    box = await cards.first.get_by_text("See why").bounding_box()
                    assert box and box["height"] >= 44 and box["x"] + box["width"] <= width, box
                if width in (390, 1280):
                    await _picture(page, out, f"home-{label}-{width}")

            # In one part of Home they are first too, and not counted as its own.
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.goto(f"{web}/hub?area=today")
            await expect(cards).to_have_count(1 + len(found), timeout=WAIT)
            assert await names(cards) == [*sorted(found), "Juniper"]
            await expect(
                page.get_by_role("navigation", name="Feed and areas").get_by_role("link", name=re.compile("^Today"))
            ).to_have_text(re.compile(r"^Today\s+1\s*$"))

            # People: before Strained, and before who has notes to read.
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.goto(f"{web}/partners")
            await expect(rows).to_have_count(len(EVERYONE), timeout=WAIT)
            server_order = [name for name, _, _ in EVERYONE if name in found]
            rest = [n for n in ("Orrin", "Marlow", "Isolde", "Tamsin", "Odette", "Wren", "Juniper", "Bram")
                    if n not in found]
            assert await names(rows) == [*server_order, *rest], await names(rows)
            health = page.get_by_test_id("people-health")
            title = await health.get_by_role("heading").first.inner_text()
            first = {"one": "Wren needs a look.", "several": "3 people need a look.", "none": "Orrin is strained."}
            assert title.replace("\n", " ").startswith(first[label]), title
            whole = await page.locator("main").inner_text()
            assert "No status" not in whole and not GIVES_AWAY.search(whole), GIVES_AWAY.search(whole)
            for i in range(len(found)):
                row = rows.nth(i)
                await expect(row).to_contain_text("Needs a look")
                assert await row.get_by_role("link").count() == 2, "more than their page is offered"
                await expect(row.get_by_role("button")).to_have_count(0)
                await expect(row.get_by_role("link").last).to_have_accessible_name(
                    f"See why {server_order[i]} needs a look"
                )
            if found:
                badge = rows.first.get_by_text("Needs a look", exact=True)
                await readable(badge)
                # Its own colour, and never the red of an alarm.
                red, green, blue = await badge.evaluate(
                    "el => getComputedStyle(el).backgroundColor.match(/[\\d.]+/g).slice(0, 3).map(Number)"
                )
                assert green >= red, (red, green, blue)
            # A chat Diadi can't check is another matter, and keeps its place.
            if "Odette" not in found:
                await expect(page.get_by_test_id("person-Odette")).to_contain_text("Can't check yet")
                circles = health.get_by_role("list", name="Circles")
                await expect(circles.get_by_role("button", name=re.compile("^Professional"))).to_have_accessible_name(
                    "Professional: 1 strained, 1 can't check yet"
                )
            for width, height in SIZES:
                await page.set_viewport_size({"width": width, "height": height})
                await fits(f"People, {label}, {width}")
                if width in (390, 1280):
                    await page.evaluate("window.scrollTo(0, 0)")
                    await _picture(page, out, f"people-{label}-{width}")
            if label == "several":
                await page.set_viewport_size({"width": 390, "height": 844})
                await rows.first.scroll_into_view_if_needed()
                await _picture(page, out, "people-several-list-390")
    finally:
        await context.close()


async def comes_while_reading(browser: Browser, web: str, out: Path) -> None:
    """Home open when a chat raises it: this card doesn't wait to be asked for,
    other new ones still do, and clearing it takes it away."""
    context = await browser.new_context(
        viewport={"width": 390, "height": 844}, device_scale_factor=2, ignore_https_errors=True
    )
    page = await context.new_page()
    look: list[str] = []
    stamp = {"now": 1}

    async def partners(route):
        await route.fulfill(json=_people(look))

    async def coming_up(route):
        await route.fulfill(json={"items": _feed(look)})

    async def changes(route):
        await route.fulfill(json={"stamp": f"made-up-{stamp['now']}"})

    await _signed_in(page)
    await page.route("**/api/partners", partners)
    await page.route("**/api/coming-up", coming_up)
    await page.route("**/api/people/changes", changes)
    cards = page.locator("main article")
    mine = page.get_by_test_id("coming-up-safety")
    try:
        await page.goto(f"{web}/hub")
        await expect(cards).to_have_count(3, timeout=WAIT)
        look[:] = ["Wren"]
        stamp["now"] = 2
        await expect(mine).to_have_count(1, timeout=WAIT * 3)
        await expect(cards.first).to_have_attribute("aria-label", re.compile("Wren$"))
        await expect(cards).to_have_count(4)
        await expect(page.get_by_role("status").filter(has_text="1 person needs a look")).to_have_count(1)
        await expect(page.get_by_role("link", name=re.compile("1 new"))).to_have_count(0)
        look[:] = []
        stamp["now"] = 3
        await expect(mine).to_have_count(0, timeout=WAIT * 3)
        await expect(cards).to_have_count(3)
    finally:
        await context.close()
