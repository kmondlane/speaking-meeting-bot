"""The real bot child starts from a fresh install and reaches its websocket.

Found in local testing on the old main branch: an unlocked Pipecat range
resolved to a newer release on a fresh install and the bot process crashed at
start-up, so no bot ever spoke. Every other test stands in for this child, so
nothing caught it. This test spawns scripts/meetingbaas.py exactly as the API
does (core.process.start_pipecat_process), with the versions in poetry.lock,
and checks that it imports, builds its pipeline, connects to the API's
websocket and exits cleanly when that socket closes.

The provider keys are placeholders: this proves the code runs, not that a
provider accepts a key. A live call with real keys is still needed for that.
"""

import asyncio
import os
import re
import uuid
from unittest.mock import patch

import pytest

# A crash of the kind a version mismatch causes; a placeholder key being
# turned down by a provider is expected here and is not one of these.
CODE_ERRORS = re.compile(
    r"\b(ImportError|ModuleNotFoundError|AttributeError|TypeError|NameError|SyntaxError)\b"
)
CONNECT_TIMEOUT_SECS = 180  # a cold import of pipecat, torch and the SDKs on a CI runner
EXIT_TIMEOUT_SECS = 30


@pytest.mark.asyncio
async def test_bot_child_starts_connects_and_exits_cleanly(tmp_path, monkeypatch):
    import websockets

    from config.persona_utils import persona_manager
    from core import process as process_module

    monkeypatch.setenv("SPEAKING_BOT_STATE_DIR", str(tmp_path))
    for name in ("OPENAI_API_KEY", "DEEPGRAM_API_KEY", "CARTESIA_API_KEY"):
        monkeypatch.setenv(name, "placeholder-not-a-real-key")

    output: list[str] = []

    def collect(pipe, prefix):
        for line in iter(pipe.readline, ""):
            output.append(f"{prefix} {line.rstrip()}")

    connected = asyncio.Event()
    close_now = asyncio.Event()

    async def api_side(websocket):
        connected.set()
        await close_now.wait()
        await websocket.close()

    persona = persona_manager.get_persona("neutral_mediator")
    assert persona, "the neutral_mediator persona is missing"
    client_id = str(uuid.uuid4())

    async with websockets.serve(api_side, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        with patch.object(process_module, "stream_output", collect):
            child = process_module.start_pipecat_process(
                client_id=client_id,
                websocket_url=f"ws://127.0.0.1:{port}/pipecat/{client_id}?token=smoke",
                meeting_url="https://meet.google.com/abc-defg-hij",
                persona_data=dict(persona),
                streaming_audio_frequency="16khz",
                enable_tools=False,
            )
        try:
            deadline = asyncio.get_running_loop().time() + CONNECT_TIMEOUT_SECS
            while not connected.is_set():
                assert child.poll() is None, (
                    f"the bot child exited with code {child.returncode} before connecting:\n"
                    + "\n".join(output[-60:])
                )
                assert asyncio.get_running_loop().time() < deadline, (
                    "the bot child did not connect in time:\n" + "\n".join(output[-60:])
                )
                await asyncio.sleep(0.2)

            # Give the pipeline a few seconds to start its processors.
            await asyncio.sleep(5)
            assert child.poll() is None, (
                f"the bot child died after connecting (code {child.returncode}):\n"
                + "\n".join(output[-60:])
            )

            close_now.set()
            deadline = asyncio.get_running_loop().time() + EXIT_TIMEOUT_SECS
            while child.poll() is None and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(0.2)
            assert child.poll() is not None, (
                "the bot child kept running after its socket closed:\n" + "\n".join(output[-60:])
            )
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(5)

    await asyncio.sleep(0.5)  # let the output threads drain
    crashes = [line for line in output if CODE_ERRORS.search(line)]
    assert not crashes, "the bot child hit a code error:\n" + "\n".join(crashes[:20])


def test_bot_child_import_warmup_exits_cleanly():
    import subprocess
    import sys

    from core.process import child_env

    script = os.path.join(os.path.dirname(__file__), "..", "scripts", "meetingbaas.py")
    # From outside the repo, as a local install might run it, with the env the
    # API gives every child.
    result = subprocess.run(
        [sys.executable, script, "--warmup"],
        capture_output=True,
        text=True,
        timeout=300,
        cwd="/",
        env=child_env(),
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
