"""People at every size: the circles share their rows, and the statuses are bunches.

Everyone here is made up and nothing is kept: the page is given a set answer in
place of the account's own people, in a browser of its own.
"""

import base64
import os
import re
from pathlib import Path

from playwright.async_api import Browser, Page, expect

KINDS = ["Life Partner", "Co-Parent", "Family", "Friend", "Professional", None]
#: Which of them to show when there are so many circles: the longest names always.
SHOWN = {
    1: ["Professional"],
    2: ["Family", None],
    3: ["Co-Parent", "Professional", None],
    4: ["Family", "Friend", "Professional", None],
    5: ["Co-Parent", "Family", "Friend", "Professional", None],
    6: KINDS,
}
NAMES = ["Juniper", "Marlow", "Tamsin", "Orrin", "Wren", "Isolde", "Caspian", "Linnea", "Bram", "Odette"]
WORDS = {
    "flourishing": "Flourishing",
    "steady": "Steady",
    "needs_care": "Needs care",
    "strained": "Strained",
    "too_early": "Too early to tell",
    "not_shown": "Needs a look",
}
EVERY = {"flourishing": 4, "steady": 28, "needs_care": 30, "strained": 1, "too_early": 36}
#: How many circles each row holds, below a tablet, on one, and on a laptop.
ROWS = {
    1: ([1], [1]),
    2: ([2], [2]),
    3: ([3], [3]),
    4: ([2, 2], [4]),
    5: ([3, 2], [3, 2]),
    6: ([3, 3], [3, 3]),
}
#: On the narrowest phones a third circle would run its words into the next.
NARROW = {(5, 320): [2, 2, 1], (6, 320): [2, 2, 2], (6, 360): [2, 2, 2]}
SIZES = [
    (320, 640), (360, 780), (390, 844), (430, 932), (600, 900), (767, 1024),
    (768, 1024), (900, 800), (1023, 768), (1024, 768), (1280, 800), (1536, 900),
]


def made_up(circles: int, counts: dict[str, int]) -> dict:
    """People spread over so many circles, this many of each status."""
    kinds = SHOWN[circles]
    statuses = [status for status, count in counts.items() for _ in range(count)]
    people = []
    for i, status in enumerate(statuses):
        kind = kinds[(i * 5 + i // 6) % len(kinds)] if i >= len(kinds) else kinds[i]
        again = i // len(NAMES)
        people.append({
            "id": f"made-up-{i}",
            "name": NAMES[i % len(NAMES)] + (f" {again + 1}" if again else ""),
            "relationship_context": "",
            "talk_count": 0,
            "health": {
                "status": status, "label": WORDS[status], "trend": "not_enough_data", "reasons": [],
                "talks_considered": 0, "signals": {}, "private": True,
            },
            "you_remember": False,
            "remembered_talks": 0,
            "unread_follow_ups": 0,
            "tags": [kind] if kind else [],
            "source": "talk",
            "has_photo": False,
            "relationship_suggested": False,
        })
    return {"partners": people, "total": len(people)}


async def _shown(page: Page, web: str, answer: dict):
    async def fulfill(route):
        await route.fulfill(json=answer)

    async def someone(route):
        await route.fulfill(json={
            "signed_in": True, "name": "Alma", "email": "alma@example.com", "sign_in_available": True,
        })

    await page.unroute("**/api/partners")
    await page.route("**/api/partners", fulfill)
    # Signed in, as anyone with people is, so the page isn't left for /sign-in.
    await page.unroute("**/api/auth/me")
    await page.route("**/api/auth/me", someone)
    await page.goto(f"{web}/partners")
    health = page.get_by_test_id("people-health")
    await expect(health).to_be_visible(timeout=20_000)
    await page.evaluate("document.fonts.ready")
    return health


async def _picture(page: Page, out: Path, label: str) -> None:
    await page.wait_for_timeout(350)
    out.mkdir(parents=True, exist_ok=True)
    jpg = await page.screenshot(path=str(out / f"{label}.jpg"), type="jpeg", quality=70)
    if os.environ.get("E2E_LOG_SHOTS"):
        print(f"=====SHOT {label}.jpg", flush=True)
        print(base64.b64encode(jpg).decode(), flush=True)
        print("=====END", flush=True)


#: Rows of circles as drawn, and whatever is out of place in them.
LOOK_OVER = """() => {
  const seen = (e) => e.getClientRects().length > 0;
  const box = (e) => e.getBoundingClientRect();
  const card = box(document.querySelector('[data-testid=people-health]'));
  const list = document.querySelector('ul[aria-label=Circles]');
  const circles = [...list.querySelectorAll('button')].filter(seen);
  const rows = [];
  const wrong = [];
  let last = null;
  for (const c of circles) {
    const b = box(c);
    if (last && Math.abs(last.top - b.top) < 2) {
      rows[rows.length - 1]++;
      if (b.left < last.right - 1) wrong.push('overlap: ' + c.ariaLabel);
    } else {
      rows.push(1);
      if (last && b.top < last.bottom - 1) wrong.push('rows overlap: ' + c.ariaLabel);
    }
    last = b;
    const ring = box(c.querySelector('[data-ring]'));
    if (b.left < card.left - 1 || b.right > card.right + 1) wrong.push('outside: ' + c.ariaLabel);
    for (const mix of c.querySelectorAll('span.block.whitespace-nowrap')) {
      if (box(mix).left < b.left - 1 || box(mix).right > b.right + 1) wrong.push(`"${mix.textContent}" runs out of its circle`);
    }
    for (const word of c.querySelectorAll('[data-ring] + span > span > span')) {
      // The leaves stand on the ring: a name may reach it, not run past it.
      if (box(word).width > ring.width * 0.74) {
        wrong.push(`${word.textContent} ${Math.round(box(word).width)}px in a ring of ${Math.round(ring.width * 0.72)}px`);
      }
    }
  }
  const group = [...document.querySelectorAll('[aria-label="Filter by status"]')].find(seen);
  const statuses = [...group.querySelectorAll('button')].map(box);
  for (const b of statuses) {
    if (b.width < 44 || b.height < 44) wrong.push(`status ${Math.round(b.width)} by ${Math.round(b.height)}`);
    if (b.left < card.left || b.right > card.right) wrong.push('status outside');
  }
  if (new Set(statuses.map((b) => Math.round(b.top))).size > 1) wrong.push('statuses in more than one row');
  if (document.documentElement.scrollWidth > innerWidth) wrong.push('scrolls sideways');
  return { rows, wrong, ring: Math.round(box(circles[0].querySelector('[data-ring]')).width) };
}"""


async def shares_out_the_circles(browser: Browser, web: str, out: Path) -> None:
    """One to six circles, at every size: no row left with one alone."""
    context = await browser.new_context(device_scale_factor=2, ignore_https_errors=True)
    page = await context.new_page()
    wrong = []
    try:
        for circles, (phone, tablet) in ROWS.items():
            await page.set_viewport_size({"width": 390, "height": 844})
            await _shown(page, web, made_up(circles, EVERY))
            for width, height in SIZES:
                await page.set_viewport_size({"width": width, "height": height})
                await page.wait_for_timeout(60)
                rows = [circles] if width >= 1024 else tablet if width >= 768 else phone
                rows = NARROW.get((circles, width), rows)
                found = await page.evaluate(LOOK_OVER)
                print(f"  {circles} circles at {width}px: rows {found['rows']}, {found['ring']}px each")
                wrong += [f"{circles} at {width}: {what}" for what in found["wrong"]]
                if found["rows"] != rows:
                    wrong.append(f"{circles} at {width}: rows of {found['rows']}, not {rows}")
                if (circles, width) in {
                    (4, 320), (4, 390), (4, 768), (4, 900), (4, 1024), (4, 1280),
                    (1, 390), (2, 390), (3, 390), (3, 320), (5, 320), (5, 360), (5, 390), (6, 360), (6, 390), (5, 768), (6, 1280),
                }:
                    await _picture(page, out, f"people-{circles}-circles-{width}")
        assert not wrong, "\n".join(wrong)
    finally:
        await context.close()


async def names_a_bunch(browser: Browser, web: str, out: Path) -> None:
    """On a laptop a bunch says its name and number under the cursor or by keyboard."""
    context = await browser.new_context(
        viewport={"width": 1280, "height": 800}, device_scale_factor=2, ignore_https_errors=True
    )
    page = await context.new_page()
    try:
        health = await _shown(page, web, made_up(4, EVERY))
        statuses = health.get_by_role("group", name="Filter by status")
        bunches = statuses.get_by_role("button")
        await expect(bunches).to_have_count(5)
        for i, (status, count) in enumerate(EVERY.items()):
            await expect(bunches.nth(i)).to_have_accessible_name(f"{WORDS[status]}, {count}")
        assert await statuses.inner_text() == "", "a label shows before anyone asks"
        before = await health.bounding_box()
        care = bunches.nth(2)
        await care.hover()
        await expect(statuses).to_have_text("Needs care, 30")
        assert await health.bounding_box() == before, "the page moved for a name"
        await _picture(page, out, "people-hover-1280")
        # The one picked keeps its name, and gives way to the one you ask about.
        await care.click()
        await expect(care).to_have_attribute("aria-pressed", "true")
        await expect(page.get_by_role("region", name="Needs care", exact=True)).to_be_visible()
        await page.mouse.move(5, 5)
        await expect(statuses).to_have_text("Needs care, 30")
        await _picture(page, out, "people-picked-1280")
        await bunches.nth(4).hover()
        await expect(statuses).to_have_text("Too early to tell, 36")
        await care.click()
        await page.mouse.move(5, 5)
        await expect(statuses).to_have_text("")
        # And by keyboard, in the same order.
        await bunches.nth(0).focus()
        for status, count in list(EVERY.items())[1:]:
            await page.keyboard.press("Tab")
            await expect(statuses).to_have_text(f"{WORDS[status]}, {count}")
        await page.keyboard.press("Space")
        await expect(bunches.nth(4)).to_have_attribute("aria-pressed", "true")
        # A chat Diadi can't check says so in words, and is in no bunch.
        unsure = made_up(2, {"steady": 3, "too_early": 2})
        unsure["partners"][-1]["health"]["label"] = "Can't check yet"
        unsure["partners"][0]["health"].update(status="not_shown", label="Needs a look")
        health = await _shown(page, web, unsure)
        names = [
            await b.get_attribute("aria-label")
            for b in await health.get_by_role("group", name="Filter by status").get_by_role("button").all()
        ]
        assert names == ["Steady, 2", "Too early to tell, 1"], names
        circles = (await health.get_by_role("list", name="Circles").inner_text()).lower()
        assert "needs a look" in circles and "can't check yet" in circles, circles
    finally:
        await context.close()


#: What one circle may hold: the fewer the bunches, the nearer the card's edge.
MIXES = [
    {"flourishing": 3, "steady": 29, "needs_care": 31, "too_early": 35, "not_shown": 1},
    EVERY,
    {"steady": 9, "needs_care": 12, "too_early": 104},
    {"flourishing": 1, "needs_care": 2, "strained": 3},
    {"needs_care": 1, "too_early": 1},
    {"too_early": 6},
]


async def names_stay_in_view(browser: Browser, web: str, out: Path) -> None:
    """Each bunch's name can be read whole, whichever statuses there are."""
    context = await browser.new_context(device_scale_factor=2, ignore_https_errors=True)
    page = await context.new_page()
    wrong = []
    try:
        for mix in MIXES:
            await page.set_viewport_size({"width": 390, "height": 844})
            health = await _shown(page, web, made_up(1 if len(mix) < 4 else 4, mix))
            offered = [status for status in mix if status != "not_shown"]
            statuses = health.get_by_role("group", name="Filter by status")
            await expect(statuses.get_by_role("button")).to_have_count(len(offered))
            for width in (320, 360, 390, 430, 768, 1024, 1280):
                await page.set_viewport_size({"width": width, "height": 900})
                await page.wait_for_timeout(60)
                for i, status in enumerate(offered):
                    bunch = statuses.get_by_role("button").nth(i)
                    await bunch.hover()
                    said = f"{WORDS[status]}, {mix[status]}"
                    await expect(statuses).to_have_text(said)
                    card = await health.bounding_box()
                    name = await bunch.locator("> span").bounding_box()
                    past = max(
                        card["x"] - name["x"],
                        name["x"] + name["width"] - card["x"] - card["width"],
                        name["y"] + name["height"] - card["y"] - card["height"],
                    )
                    if past > -4:
                        wrong.append(f'{len(offered)} bunches at {width}: "{said}" is {past:.0f}px past the edge')
                if width in (360, 1280) and len(offered) in (3, 4):
                    await _picture(page, out, f"people-names-{'-'.join(offered)}-{width}")
        assert not wrong, "\n".join(wrong)
    finally:
        await context.close()


async def cursor_and_keyboard_together(browser: Browser, web: str) -> None:
    """The cursor passing by doesn't take the name from the bunch the keyboard is on."""
    context = await browser.new_context(
        viewport={"width": 1280, "height": 800}, ignore_https_errors=True
    )
    page = await context.new_page()
    try:
        health = await _shown(page, web, made_up(4, EVERY))
        statuses = health.get_by_role("group", name="Filter by status")
        bunches = statuses.get_by_role("button")
        # From one picked with the mouse to another, and off again: the one
        # under the cursor keeps its name throughout.
        await bunches.nth(2).click()
        await bunches.nth(4).click()
        await expect(bunches.nth(4)).to_have_attribute("aria-pressed", "true")
        await bunches.nth(4).click()
        await expect(bunches.nth(4)).to_have_attribute("aria-pressed", "false")
        await expect(statuses).to_have_text("Too early to tell, 36")
        await page.mouse.move(5, 5)
        await expect(statuses).to_have_text("")
        await page.keyboard.press("Shift+Tab")
        await expect(statuses).to_have_text("Strained, 1")
        await bunches.nth(1).hover()
        await expect(statuses).to_have_text("Steady, 28")
        await page.mouse.move(5, 5)
        await expect(statuses).to_have_text("Strained, 1")
    finally:
        await context.close()


async def leaves_room_for_names(browser: Browser, web: str, out: Path) -> None:
    """In the list, a long status goes under someone's name instead of over it."""
    context = await browser.new_context(device_scale_factor=2, ignore_https_errors=True)
    page = await context.new_page()
    wrong = []
    try:
        answer = made_up(2, {status: 2 for status in EVERY})
        for i, person in enumerate(answer["partners"]):
            if person["health"]["status"] != "too_early":
                person["health"]["trend"] = ("stable", "improving", "declining")[i % 3]
        await page.set_viewport_size({"width": 390, "height": 844})
        await _shown(page, web, answer)
        for width in (320, 360, 390, 430, 768, 1024, 1280):
            await page.set_viewport_size({"width": width, "height": 844})
            await page.wait_for_timeout(60)
            found = await page.evaluate(
                """() => {
                  const wrong = [];
                  if (document.documentElement.scrollWidth > innerWidth) wrong.push('scrolls sideways');
                  for (const card of document.querySelectorAll('[data-testid^=person-]')) {
                    const link = card.querySelector('a');
                    const name = link.querySelector('.truncate');
                    const badge = link.lastElementChild.getBoundingClientRect();
                    if (name.scrollWidth > name.clientWidth) {
                      wrong.push(`${name.textContent} has ${name.clientWidth}px of ${name.scrollWidth}px`);
                    }
                    if (badge.right > link.getBoundingClientRect().right + 1) {
                      wrong.push(`${link.lastElementChild.textContent} runs out of the card`);
                    }
                  }
                  return wrong;
                }"""
            )
            wrong += [f"{width}: {what}" for what in found]
            if width in (360, 1280):
                await page.get_by_test_id("person-Juniper").scroll_into_view_if_needed()
                await page.locator('[data-testid^="person-"]').first.evaluate(
                    "(e) => e.scrollIntoView({ block: 'start' })"
                )
                await _picture(page, out, f"people-list-{width}")
        assert not wrong, "\n".join(wrong)
    finally:
        await context.close()


async def taps_and_holds(browser: Browser, web: str, out: Path, label: str) -> None:
    """On a phone a tap picks and names a bunch, and a hold only names it."""
    context = await browser.new_context(
        viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True,
        ignore_https_errors=True,
    )
    page = await context.new_page()
    try:
        health = await _shown(page, web, made_up(4, EVERY))
        statuses = health.get_by_role("group", name="Filter by status")
        steady = statuses.get_by_role("button", name=re.compile("^Steady"))
        await steady.tap()
        await expect(steady).to_have_attribute("aria-pressed", "true")
        await expect(statuses).to_have_text("Steady, 28")
        await expect(page.get_by_role("region", name="Steady", exact=True)).to_be_visible()
        await steady.scroll_into_view_if_needed()
        await _picture(page, out, f"people-tapped-{label}")
        await steady.tap()
        await expect(steady).to_have_attribute("aria-pressed", "false")
        await expect(statuses).to_have_text("")
        # Held: its name shows, and letting go doesn't pick it.
        early = statuses.get_by_role("button", name=re.compile("^Too early"))
        touch = {"pointerType": "touch", "bubbles": True, "isPrimary": True, "pointerId": 7}
        await early.dispatch_event("pointerdown", touch)
        await expect(statuses).to_have_text("Too early to tell, 36")
        await _picture(page, out, f"people-held-{label}")
        await early.dispatch_event("pointerup", touch)
        await early.dispatch_event("click", {"bubbles": True, "detail": 1})
        await expect(statuses).to_have_text("")
        await expect(early).to_have_attribute("aria-pressed", "false")
        # A circle opens in place of the others, and the way back is there.
        family = health.get_by_role("button", name=re.compile("^Family:"))
        await family.tap()
        await expect(health.get_by_role("list", name="Circles")).to_be_hidden()
        await _picture(page, out, f"people-open-{label}")
        await health.get_by_role("button", name="All circles").tap()
        await expect(family).to_be_visible()
        await expect(family).to_be_focused()
    finally:
        await context.close()


async def stays_quick(browser: Browser, web: str) -> None:
    """Six hundred people on a phone six times slower than this one (Chromium only).

    What the bunches add to a tap is the time with them less the time with
    their drawings left out.
    """
    context = await browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, ignore_https_errors=True
    )
    page = await context.new_page()
    try:
        slow = await context.new_cdp_session(page)
        for people in (99, 600):
            counts = {s: round(c * people / 99) for s, c in EVERY.items()}
            await _shown(page, web, made_up(4, counts))
            await page.add_style_tag(content=".no-bunches [aria-label='Filter by status'] svg * { display: none }")
            await slow.send("Emulation.setCPUThrottlingRate", {"rate": 6})
            took = await page.evaluate(
                """async () => {
                  const group = [...document.querySelectorAll('[aria-label="Filter by status"]')]
                    .find((e) => e.getClientRects().length > 0);
                  const painted = () => new Promise((r) => requestAnimationFrame(() => setTimeout(r)));
                  const middle = (all) => Math.round(all.sort((a, b) => a - b)[Math.floor(all.length / 2)]);
                  const times = { with: [], without: [] };
                  for (let i = 0; i < 6; i++) {
                    const bare = i % 2 === 1;
                    document.documentElement.classList.toggle('no-bunches', bare);
                    await painted();
                    for (let tap = 0; tap < 2; tap++) {
                      const from = performance.now();
                      group.children[1].click();
                      await painted();
                      times[bare ? 'without' : 'with'].push(performance.now() - from);
                    }
                  }
                  return { with: middle(times.with), without: middle(times.without),
                           paths: group.querySelectorAll('path').length };
                }"""
            )
            await slow.send("Emulation.setCPUThrottlingRate", {"rate": 1})
            print(f"  {people} people, six times slower: {took} ms a tap")
            assert took["with"] - took["without"] < 250, took
    finally:
        await context.close()
