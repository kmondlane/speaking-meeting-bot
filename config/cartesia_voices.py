"""Which Cartesia voice a bot speaks with.

Cartesia retires voices. A bot given a retired voice, or text that isn't a
voice ID, joins the meeting and says nothing, so the voice is checked before
the bot is sent.
"""

import os
import re

import aiohttp
from loguru import logger

CARTESIA_VOICES_URL = "https://api.cartesia.ai/voices"
CARTESIA_VERSION = "2025-04-16"

# Tried in order when a persona's own voice is missing or retired.
FALLBACK_VOICE_IDS = (
    "9626c31c-bec5-4cca-baa8-f8ba9e84c8bc",  # Jacqueline - Reassuring Agent
    "b24f41fd-00a3-4cd8-992a-a0c9f13f3ef1",  # Clive - Measured Expert
)

_VOICE_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)


def voice_id_or_none(value: object) -> str | None:
    """The voice ID, or None for a blank or a placeholder such as "TBD (...)"."""
    text = str(value or "").strip()
    return text if _VOICE_ID.fullmatch(text) else None


async def voice_exists(voice_id: str, api_key: str) -> bool | None:
    """Whether Cartesia has this voice; None when it couldn't be checked."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{CARTESIA_VOICES_URL}/{voice_id}",
                headers={"X-API-Key": api_key, "Cartesia-Version": CARTESIA_VERSION},
                timeout=aiohttp.ClientTimeout(total=3),
            ) as response:
                if response.status == 200:
                    return True
                if response.status == 404:
                    return False
                logger.warning(f"Cartesia voice check answered {response.status}")
    except (aiohttp.ClientError, TimeoutError) as exc:
        logger.warning(f"Cartesia voice check failed: {type(exc).__name__}")
    return None


async def working_voice_id(voice_id: object, api_key: str | None) -> str | None:
    """The persona's voice if Cartesia still has it, else one that works.

    Only a definite "not found" rules a voice out: when Cartesia can't be
    asked, the first choice stands. Without a key nothing is checked.
    """
    wanted = voice_id_or_none(voice_id)
    if not api_key:
        return wanted
    server_default = voice_id_or_none(os.getenv("CARTESIA_VOICE_ID"))
    for candidate in dict.fromkeys((wanted, server_default, *FALLBACK_VOICE_IDS)):
        if candidate is None:
            continue
        if await voice_exists(candidate, api_key) is not False:
            if candidate != wanted:
                logger.warning(f"Voice {wanted} can't be used; using {candidate}")
            return candidate
        logger.error(f"Cartesia no longer has voice {candidate}")
    return wanted
