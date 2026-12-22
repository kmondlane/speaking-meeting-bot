"""Draws every card on the facilitator's video, for looking at.

Renders the real page (app/stage/page.html) with each card from core/stage.py,
at full size and at the small sizes a call shows it at, and puts the small ones
on one sheet. Nothing joins a call and no key is used.

    python scripts/render_stage_cards.py OUT_DIR [--picture FILE_OR_URL]
"""

import argparse
import base64
import mimetypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.sync_api import sync_playwright  # noqa: E402

from app.stage_routes import page_html  # noqa: E402
from core.stage import all_cards  # noqa: E402

SMALL = {"320x180": 320, "240x135": 240}

# Nothing may touch the card's edge or be cut off by the frame.
_FITS = """() => {
  const box = document.getElementById("card").getBoundingClientRect();
  const inside = [...document.querySelectorAll("#card h1, #card p, #card li")]
    .filter((e) => e.offsetParent && e.textContent)
    .every((e) => e.scrollWidth <= e.clientWidth + 1);
  return inside && box.top >= 20 && box.bottom <= 700;
}"""


def _picture(source: str) -> str:
    if not source or source.startswith("https://"):
        return source
    kind = mimetypes.guess_type(source)[0] or "image/png"
    return f"data:{kind};base64," + base64.b64encode(Path(source).read_bytes()).decode()


def render(out: Path, picture: str = "") -> list:
    """Write the images and return the cards that don't fit the frame."""
    full = out / "full"
    full.mkdir(parents=True, exist_ok=True)
    cards = [None, *all_cards()]
    too_big, shots = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.set_content(page_html("render"))
        page.evaluate("document.fonts.ready")
        page.evaluate("(url) => showPicture(url)", _picture(picture))
        page.wait_for_timeout(1500)
        for card in cards:
            name = card.kind if card else "idle"
            page.evaluate("(card) => showCard(card)", card.shown() if card else None)
            page.wait_for_timeout(500)
            if card and not page.evaluate(_FITS):
                too_big.append(name)
            path = full / f"{name}.png"
            page.screenshot(path=str(path))
            shots.append((name, path))
        for label, width in SMALL.items():
            tiles = "".join(
                f'<figure><img width="{width}" src="data:image/png;base64,'
                f'{base64.b64encode(path.read_bytes()).decode()}">'
                f"<figcaption>{name}</figcaption></figure>"
                for name, path in shots
            )
            sheet = browser.new_page(viewport={"width": (width + 16) * 4 + 16, "height": 200})
            sheet.set_content(
                "<style>body{margin:16px;display:grid;gap:16px;background:#fff;"
                f"grid-template-columns:repeat(4,{width}px)}}figure{{margin:0}}"
                "img{display:block}figcaption{font:12px sans-serif;margin-top:4px}</style>"
                + tiles
            )
            sheet.screenshot(path=str(out / f"tiles-{label}.png"), full_page=True)
            sheet.close()
        browser.close()
    return too_big


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--picture", default="", help="the facilitator's picture")
    args = parser.parse_args()
    unfit = render(args.out, args.picture)
    print(f"{len(all_cards())} cards drawn in {args.out}")
    if unfit:
        sys.exit(f"Doesn't fit the frame: {', '.join(unfit)}")
