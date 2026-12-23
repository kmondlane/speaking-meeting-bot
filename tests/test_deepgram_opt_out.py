"""Call audio is never left in Deepgram's Model Improvement Program."""

import ast
from pathlib import Path

from pipecat.services.deepgram.stt import DeepgramSTTService

BOT = Path(__file__).resolve().parent.parent / "scripts" / "meetingbaas.py"


def test_every_deepgram_service_the_bot_starts_opts_out():
    calls = [
        node
        for node in ast.walk(ast.parse(BOT.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id.startswith("Deepgram")
    ]
    assert len(calls) == 2
    for call in calls:
        opted = [ast.literal_eval(k.value) for k in call.keywords if k.arg == "mip_opt_out"]
        assert opted == [True], call.func.id


def test_the_opt_out_is_sent_when_connecting():
    service = DeepgramSTTService(api_key="test", mip_opt_out=True)
    assert service._build_connect_kwargs()["mip_opt_out"] == "true"
