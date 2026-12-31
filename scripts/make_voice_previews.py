"""Record the short clips people play when choosing a facilitator's voice.

Writes one MP3 per voice to web/public/voices, which the web app plays; no
speech is made when someone taps play. Uses the model and speed a call uses.
Run it again after changing a voice, the line or the model:

    CARTESIA_API_KEY=... python scripts/make_voice_previews.py [name ...]
"""

import asyncio
import os
import sys
from pathlib import Path

import aiohttp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.cartesia_voices import CARTESIA_VERSION, CHOICES, USUAL  # noqa: E402

OUT = ROOT / "web" / "public" / "voices"
LINE = (
    "Hello, I'm Diadi. I'm here to help keep this call fair for both of you. "
    "To start us off, what do you most want from it?"
)
# What a Diadi call speaks with (scripts/meetingbaas.py DIADI_TTS_SPEED).
# The clips in web/public/voices were made at 1.2, before calls slowed down;
# run this again to make them match.
MODEL = "sonic-3.6"
SPEED = 1.0


def clips() -> dict[str, str]:
    """Clip name to voice ID: the choices, and any persona's voice not in them."""
    own = {name: vid for name, vid in USUAL.items() if vid not in CHOICES.values()}
    return {**CHOICES, **own}


async def record(session: aiohttp.ClientSession, name: str, voice_id: str) -> None:
    body = {
        "model_id": MODEL,
        "transcript": LINE,
        "voice": {"mode": "id", "id": voice_id},
        "language": "en",
        "output_format": {"container": "mp3", "sample_rate": 44100, "bit_rate": 64000},
        "generation_config": {"speed": SPEED},
    }
    async with session.post("https://api.cartesia.ai/tts/bytes", json=body) as response:
        data = await response.read()
        if response.status != 200:
            raise RuntimeError(f"{name}: Cartesia answered {response.status}")
    (OUT / f"{name}.mp3").write_bytes(data)
    print(f"{name}.mp3: {len(data) / 1024:.0f} KB, {len(data) / 8000:.1f} s")


async def main(only: list[str]) -> None:
    key = os.environ["CARTESIA_API_KEY"]
    OUT.mkdir(parents=True, exist_ok=True)
    headers = {"X-API-Key": key, "Cartesia-Version": CARTESIA_VERSION}
    async with aiohttp.ClientSession(headers=headers) as session:
        for name, voice_id in clips().items():
            if not only or name in only:
                await record(session, name, voice_id)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
