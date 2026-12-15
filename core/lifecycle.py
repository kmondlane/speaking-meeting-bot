"""Tear a bot down completely: its sockets, its Pipecat child and its state.

Used when a caller removes the bot, when MeetingBaas reports the call over or
the bot failed, and when a bot never makes it into the call. Before this, only
DELETE /bots did all of it: a meeting that simply ended left the child running
with its speech sessions open, prompting the LLM into an empty room until the
next deploy.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from typing import Dict, Set

from core.connection import BOT_CREDENTIALS, MEETING_DETAILS, PIPECAT_PROCESSES, registry
from core.process import terminate_process_gracefully
from core.router import router as message_router
from meetingbaas_pipecat.utils.logger import logger
from utils.ngrok import LOCAL_DEV_MODE, log_ngrok_status, release_ngrok_url

# The child ends its own pipeline when its socket closes and saves the final
# transcript on the way out; give it that long before SIGTERM.
EXIT_GRACE_SECS = 5.0

# How often the watcher looks at a bot's child process.
WATCH_POLL_SECS = 1.0

# Bots being torn down on purpose. A child that exits while its bot is in here
# was told to go; the watcher leaves it alone.
STOPPING_BOTS: Set[str] = set()

# Watcher tasks, kept so they are not garbage-collected mid-run.
WATCH_TASKS: Dict[str, "asyncio.Task[None]"] = {}


class ShutdownReason:
    """Why a bot was torn down, in the words that appear in the log line."""

    REMOVED_BY_CALLER = "removed by caller"
    CALL_ENDED = "call ended"
    BOT_FAILED = "bot failed"
    NEVER_ADMITTED = "never admitted"

    @staticmethod
    def with_detail(reason: str, detail: str | None) -> str:
        """``call ended (bot.completed)``: the reason plus what reported it."""
        return f"{reason} ({detail})" if detail else reason


async def shutdown_bot(
    client_id: str, *, reason: str, exit_grace_secs: float = EXIT_GRACE_SECS
) -> dict:
    """Close both sockets, let the child exit, kill it if it will not, forget the bot.

    The Pipecat socket goes first because closing it is the signal the child
    acts on. Returns what happened, for logs and tests.
    """
    outcome = {"client_id": client_id, "reason": reason, "process": "none", "sockets_closed": 0}

    STOPPING_BOTS.add(client_id)
    try:
        await _shutdown(client_id, outcome, exit_grace_secs)
    finally:
        STOPPING_BOTS.discard(client_id)

    logger.info(
        f"Bot {client_id} shut down ({reason}): process {outcome['process']}, "
        f"{outcome['sockets_closed']} socket(s) closed"
    )
    return outcome


async def _shutdown(client_id: str, outcome: dict, exit_grace_secs: float) -> None:
    message_router.mark_closing(client_id)
    for is_pipecat in (True, False):
        connections = registry.pipecat_connections if is_pipecat else registry.active_connections
        if client_id not in connections:
            continue
        try:
            await registry.disconnect(client_id, is_pipecat=is_pipecat)
            outcome["sockets_closed"] += 1
        except Exception as e:  # a socket that is already gone is fine
            logger.debug(f"Closing socket for {client_id} (pipecat={is_pipecat}): {e}")

    process = PIPECAT_PROCESSES.pop(client_id, None)
    if process is not None:
        if await _wait_for_exit(process, exit_grace_secs):
            outcome["process"] = "exited"
        elif await asyncio.to_thread(terminate_process_gracefully, process, 3.0):
            outcome["process"] = "terminated"
        else:
            outcome["process"] = "killed"

    message_router.drop_pending_audio(client_id)
    MEETING_DETAILS.pop(client_id, None)
    BOT_CREDENTIALS.pop(client_id, None)
    if LOCAL_DEV_MODE:
        release_ngrok_url(client_id)
        log_ngrok_status()


async def _wait_for_exit(process: subprocess.Popen, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while process.poll() is None and time.monotonic() < deadline:
        await asyncio.sleep(0.1)
    return process.poll() is not None


def track_bot_process(client_id: str, process: subprocess.Popen) -> None:
    """Remember a bot's Pipecat child and watch it for an unexpected exit."""
    PIPECAT_PROCESSES[client_id] = process
    if not isinstance(process, subprocess.Popen):
        return  # a stand-in (tests, the browser test's server): no child to watch
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return  # no event loop (a sync caller); nothing can watch it
    WATCH_TASKS[client_id] = loop.create_task(watch_bot_process(client_id, process))


async def watch_bot_process(
    client_id: str, process: subprocess.Popen, poll_secs: float | None = None
) -> None:
    """Wait for the child to exit; if nobody asked it to, end the bot.

    Before this, a child that crashed mid-call (a provider error, an import
    failure, the OOM killer) left the meeting bot sitting silent in the call,
    still billed, and its Diadi talk showing as in progress.
    """
    try:
        while (returncode := process.poll()) is None:
            await asyncio.sleep(poll_secs or WATCH_POLL_SECS)
        if not isinstance(returncode, int):
            return  # not a real child (a stand-in in tests): nothing to watch
        if _exit_was_expected(client_id, process):
            return
        await handle_unexpected_exit(client_id, returncode)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.error(f"Watching the process of bot {client_id} failed: {e}")
    finally:
        if WATCH_TASKS.get(client_id) is asyncio.current_task():
            WATCH_TASKS.pop(client_id, None)


def _exit_was_expected(client_id: str, process: subprocess.Popen) -> bool:
    # Shutdown pops the process (or a replacement took its place), and a
    # caller ending the bot marks it stopping first.
    if PIPECAT_PROCESSES.get(client_id) is not process:
        return True
    if client_id in STOPPING_BOTS:
        return True
    return False


async def handle_unexpected_exit(client_id: str, returncode) -> None:
    """Take the bot out of the meeting and end its talk: no facilitator is left."""
    from scripts.meetingbaas_api import leave_meeting_bot

    detail = f"facilitator process exited with code {returncode}"
    details = MEETING_DETAILS.get(client_id) or ()
    persona = details[5] if len(details) > 5 and isinstance(details[5], dict) else {}
    meetingbaas_bot_id = details[2] if len(details) > 2 else None
    talk_id = persona.get("diadi_talk_id")
    logger.error(f"Bot {client_id}: {detail}; taking the bot out of the meeting")

    # Only the server's own key is kept; a caller's key is not stored, so a
    # bot made with one is left for MeetingBaas to end with the meeting.
    api_key = os.getenv("MEETING_BAAS_API_KEY", "")
    if meetingbaas_bot_id and api_key:
        left = await asyncio.to_thread(leave_meeting_bot, str(meetingbaas_bot_id), api_key)
        if not left:
            logger.warning(f"Bot {meetingbaas_bot_id} could not be removed from the meeting")
    elif meetingbaas_bot_id:
        logger.warning(
            f"Bot {meetingbaas_bot_id} left in the meeting: no server MeetingBaas key to remove it"
        )

    await shutdown_bot(
        client_id, reason=ShutdownReason.with_detail(ShutdownReason.BOT_FAILED, detail)
    )

    if talk_id:
        from core.talk_store import schedule_talk_end_after_call_ended

        schedule_talk_end_after_call_ended(str(talk_id), detail)
