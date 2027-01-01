"""Diadi live-talk websockets, kept apart from upstream's app/websockets.py.

Two pieces:
- /talks/{talk_id}/events: the Diadi frontend's live feed (balance, interventions,
  timing, AI status).
- handle_pipecat_message(): called by upstream's /pipecat/{client_id} handler for
  each message. A Diadi bot sends its events as JSON in protobuf text frames (see
  scripts/diadi_pipeline.py); this records or broadcasts them and returns True.
  Anything else returns False and upstream handles it as before.
"""

import hmac
import json
from datetime import datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.diadi_access import role_of
from app.diadi_models import TalkStatus
from core import pause_prompt, sessions, stage
from core.talk_store import (
    TALK_EVENTS,
    broadcast_talk_event,
    get_talk_async,
    get_talk_by_client_id,
    invitee_view,
    record_bot_speaking,
    record_conduct,
    record_line_outcome,
    record_meeting_speakers,
    record_speaker_activity,
    record_speaker_durations,
    record_speech_activity,
    record_tension,
    record_on_goal,
    record_pause_prompt,
    register_event_connection,
    unregister_event_connection,
)
from meetingbaas_pipecat.utils.logger import logger
from protobufs import frames_pb2

diadi_websocket_router = APIRouter(include_in_schema=False)


def handle_speaker_state(text: str, client_id: str, bot_name: str | None) -> None:
    """Talk balance from the meeting's speaker list, which MeetingBaas sends as
    [{"name", "id", "timestamp", "isSpeaking"}]. Does nothing for other bots."""
    talk = get_talk_by_client_id(client_id)
    if talk is None:
        return
    try:
        people = json.loads(text)
    except ValueError:
        return
    if not isinstance(people, list):
        return
    bot = (bot_name or "").strip().lower()
    speaking: dict[str, bool] = {}
    for person in people:
        name = str(person.get("name") or "").strip() if isinstance(person, dict) else ""
        if name and name.lower() != bot:
            speaking[name] = speaking.get(name, False) or bool(person.get("isSpeaking"))
    record_meeting_speakers(talk.id, speaking)


async def handle_pipecat_message(message: dict, client_id: str) -> bool:
    """Handle a Diadi event from a Pipecat child; False means not ours."""
    # Only bots started for a talk send Diadi events; skip the parse otherwise.
    if get_talk_by_client_id(client_id) is None:
        return False
    if message.get("bytes") is not None:
        try:
            frame = frames_pb2.Frame()
            frame.ParseFromString(message["bytes"])
        except Exception:
            return False
        if not frame.HasField("text"):
            return False
        return await _handle_pipecat_event_payload(frame.text.text, client_id)
    if message.get("text") is not None:
        return await _handle_pipecat_event_payload(message["text"], client_id)
    return False


async def _handle_pipecat_event_payload(payload_text: str, client_id: str) -> bool:
    """Parse and broadcast a Pipecat event payload if it matches event shape."""
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError:
        return False

    event_type = payload.get("type")
    event_data = payload.get("data")
    if not event_type or not isinstance(event_data, dict):
        return False

    talk_id = payload.get("session_id")
    if not talk_id:
        talk = get_talk_by_client_id(client_id)
        talk_id = talk.id if talk else None

    if not talk_id:
        return False

    if event_type == "speech_activity":
        is_speaking = event_data.get("is_speaking")
        if isinstance(is_speaking, bool):
            record_speech_activity(talk_id, is_speaking)
        return True

    if event_type == "speaker_durations":
        durations = (
            event_data.get("durations_ms")
            or event_data.get("durationsMs")
            or {}
        )
        if isinstance(durations, dict):
            record_speaker_durations(talk_id, durations)
        return True

    if event_type == "tension":
        # Only a number comes from the bot; it stays on the server and feeds
        # the cool-down offer in the talk timer.
        level = event_data.get("level")
        if isinstance(level, (int, float)) and not isinstance(level, bool):
            record_tension(talk_id, level)
        return True

    if event_type == "goal":
        # Only true or false comes from the bot: whether the last couple of
        # minutes were about the talk's goal. It feeds the goal-drift nudge.
        on_goal = event_data.get("on_goal")
        if isinstance(on_goal, bool):
            record_on_goal(talk_id, on_goal)
        return True

    if event_type == "conduct":
        # The kind of remark and who said it, never the words: a hostile
        # remark is called out now, a safety concern stops the mediating.
        kind = event_data.get("kind")
        speaker = event_data.get("speaker")
        if isinstance(kind, str):
            await record_conduct(
                talk_id, kind, speaker if isinstance(speaker, str) else None
            )
        return True

    if event_type == "command":
        # Something said to the facilitator in place of a button: which
        # request and who made it, never the words (core/stage.py).
        command = event_data.get("command")
        speaker = event_data.get("speaker")
        if isinstance(command, str):
            await stage.handle_command(
                talk_id, command, speaker if isinstance(speaker, str) else None
            )
        return True

    if event_type == "pause_prompt":
        # Whether the bot spoke into a long pause and the kind of line it used,
        # never the words.
        move, source = event_data.get("move"), event_data.get("source")
        await record_pause_prompt(
            talk_id,
            event_data.get("spoken") is True,
            move if move in pause_prompt.MOVES else "unknown",
            source if source in ("model", "rule", "fallback") else "unknown",
        )
        return True

    if event_type == "line_outcome":
        # Whether a line the server asked for was heard, or at least begun: its
        # id, no words.
        line_id, heard = event_data.get("id"), event_data.get("heard")
        if isinstance(line_id, str) and isinstance(heard, bool):
            await record_line_outcome(
                talk_id, line_id, heard, event_data.get("begun") is True
            )
        return True

    if event_type == "bot_speaking":
        is_speaking = event_data.get("is_speaking")
        if isinstance(is_speaking, bool):
            record_bot_speaking(talk_id, is_speaking)
        return True

    if event_type == "speaker_activity":
        speaker_label = event_data.get("speaker_id") or event_data.get("speaker_label")
        is_speaking = event_data.get("is_speaking")
        if speaker_label is not None and isinstance(is_speaking, bool):
            record_speaker_activity(talk_id, str(speaker_label), is_speaking)
        return True

    await broadcast_talk_event(talk_id, event_type, event_data)
    return True


async def _follower(websocket: WebSocket, talk) -> tuple[str | None, str | None]:
    """Who is following: the "creator" (this browser, or their account on any
    device), the "invitee" (invite link, or the account they keep the talk on),
    or None for anyone else. With it, the browser session that lets them in;
    None when it is the invite link."""
    from app.middleware import COOKIE_NAME

    invite_token = websocket.query_params.get("invite_token")
    if invite_token and talk.invite_token and hmac.compare_digest(
        invite_token.encode(), talk.invite_token.encode()
    ):
        return "invitee", None
    try:
        session = (await sessions.find(websocket.cookies.get(COOKIE_NAME))).session
    except Exception:
        return None, None
    if not session:
        return None, None
    role = role_of(talk, session["id"], session["account_id"])
    return role, session["id"] if role else None


def _origin_allowed(origin) -> bool:
    """Browsers send Origin on a websocket; it must be the web app's own (the
    CORS list or DIADI_APP_URL). With neither set, any origin is let through."""
    import os

    from core.diadi_env import app_url
    from utils.runtime import parse_cors_origins

    if not origin:
        return True
    allowed = set(
        parse_cors_origins(os.getenv("CORS_ALLOW_ORIGINS") or os.getenv("ALLOWED_ORIGINS"))
    )
    configured = app_url()
    if configured:
        allowed.discard("*")
        allowed.add(configured)
    if "*" in allowed:
        return True
    return origin.rstrip("/") in {o.rstrip("/") for o in allowed}


@diadi_websocket_router.websocket("/talks/{talk_id}/events")
async def talk_events_websocket(websocket: WebSocket, talk_id: str):
    """WebSocket endpoint for real-time talk events.

    This endpoint is used by the Diadi frontend to receive real-time updates
    about talk state, talk balance, interventions, and timing.

    Events sent from server:
        - session_state: Current talk status
        - balance_update: Talk time balance between participants
        - intervention: AI intervention notification
        - time_remaining: Time warning updates
        - participant_status: Participant join/leave events
        - ai_status: AI facilitator status (listening, preparing, etc.)
        - error: Error notifications

    Messages accepted from client:
        - ping: Heartbeat (responds with pong)
        - update_settings: Update facilitator settings mid-talk
        - intervention_ack: Acknowledge intervention was seen/dismissed
    """
    await websocket.accept()

    # A page on another site can't follow a talk with this browser's cookie.
    if not _origin_allowed(websocket.headers.get("origin")):
        logger.warning(f"Talk events WebSocket: origin not allowed for talk {talk_id}")
        await websocket.close(code=4003, reason="Origin not allowed")
        return

    # Validate talk exists (a talk from before a restart is in the database)
    talk = await get_talk_async(talk_id)
    if not talk:
        logger.warning(f"Talk events WebSocket: Talk {talk_id} not found")
        await websocket.close(code=4004, reason="Call not found")
        return

    # Only the talk's creator or its partner may follow a talk. Talks made
    # without a session have no owner to check.
    role, session_id = await _follower(websocket, talk)
    if talk.owner_session_id is not None and role is None:
        await websocket.close(code=4003, reason="Not part of this call")
        return

    # Reject connections for ended talks with normal closure code
    # so the frontend doesn't attempt to reconnect
    if talk.status == TalkStatus.ENDED:
        logger.info(f"Talk events WebSocket: Talk {talk_id} has ended, closing connection")
        await websocket.close(code=1000, reason="Call ended")
        return

    # Register this connection for talk events
    invitee = role == "invitee"
    register_event_connection(talk_id, websocket, invitee=invitee)
    # Signing this device out closes the page's connection too.
    sessions.follow(session_id, websocket)
    logger.info(
        f"Talk events WebSocket connected for talk {talk_id}. "
        f"Total connections: {len(TALK_EVENTS.get(talk_id, []))}"
    )

    try:
        # Send initial talk state
        facilitator_paused = talk.status == TalkStatus.PAUSED
        if facilitator_paused:
            ai_status = "paused"
        elif talk.status == TalkStatus.IN_PROGRESS:
            ai_status = "listening"
        else:
            ai_status = "idle"

        state = {
            "status": talk.status.value,
            "goal": talk.goal,
            "durationMinutes": talk.duration_minutes,
            "participants": [
                {
                    "id": p.id,
                    "name": p.name,
                    "role": p.role,
                    "consented": p.consented,
                }
                for p in talk.participants
            ],
            "facilitatorConfig": {
                "persona": talk.facilitator.persona.value,
                "interruptAuthority": talk.facilitator.interrupt_authority,
                "directInquiry": talk.facilitator.direct_inquiry,
                "silenceDetection": talk.facilitator.silence_detection,
                "anonymousMode": talk.facilitator.anonymous_mode,
                "sentimentAnalysis": talk.facilitator.sentiment_analysis,
                "tensionAlerts": talk.facilitator.tension_alerts,
                "dialogueEquity": talk.facilitator.dialogue_equity,
            },
            "facilitatorPaused": facilitator_paused,
            "aiStatus": ai_status,
        }
        await websocket.send_json(
            {
                "type": "session_state",
                "data": invitee_view("session_state", state) if invitee else state,
                "timestamp": datetime.utcnow().isoformat(),
            }
        )

        # Listen for client messages
        while True:
            try:
                data = await websocket.receive_text()
                message = json.loads(data)
                message_type = message.get("type")

                if message_type == "ping":
                    # Heartbeat response
                    await websocket.send_json(
                        {
                            "type": "pong",
                            "timestamp": datetime.utcnow().isoformat(),
                        }
                    )

                elif message_type == "update_settings":
                    # Update facilitator settings mid-talk
                    settings = message.get("data") or message.get("settings", {})
                    logger.info(
                        f"Talk {talk_id}: Received settings update: {settings}"
                    )
                    # TODO: Forward settings to Pipecat process
                    # await update_pipecat_settings(talk.client_id, settings)

                    # Acknowledge the update
                    await websocket.send_json(
                        {
                            "type": "settings_updated",
                            "data": settings,
                            "timestamp": datetime.utcnow().isoformat(),
                        }
                    )

                elif message_type == "intervention_ack":
                    # Log that intervention was acknowledged
                    intervention_id = (
                        message.get("data", {}).get("intervention_id")
                        or message.get("intervention_id")
                    )
                    logger.info(
                        f"Talk {talk_id}: Intervention {intervention_id} acknowledged"
                    )
                    # The same card comes off the facilitator's video.
                    await stage.acknowledge(talk_id, str(intervention_id or ""))

                else:
                    logger.debug(
                        f"Talk {talk_id}: Unknown message type: {message_type}"
                    )

            except json.JSONDecodeError as e:
                logger.warning(f"Talk {talk_id}: Invalid JSON received: {e}")
                await websocket.send_json(
                    {
                        "type": "error",
                        "data": {"message": "Invalid JSON format"},
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                )

    except WebSocketDisconnect:
        logger.info(f"Talk events WebSocket disconnected for talk {talk_id}")
    except Exception as e:
        logger.error(f"Talk events WebSocket error for talk {talk_id}: {e}")
    finally:
        # Unregister connection
        unregister_event_connection(talk_id, websocket)
        sessions.unfollow(session_id, websocket)
        remaining = len(TALK_EVENTS.get(talk_id, []))
        logger.info(
            f"Talk events WebSocket cleaned up for talk {talk_id}. "
            f"Remaining connections: {remaining}"
        )
