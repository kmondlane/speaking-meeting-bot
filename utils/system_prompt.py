"""Assemble the system prompt a bot runs on."""

from __future__ import annotations

from collections.abc import Mapping

from config.prompts import DEFAULT_SYSTEM_PROMPT, MENTIONED_MODE_PROMPT, VOICE_STYLE_PROMPT

# In the voice guidance, and wrong for Diadi: it opens by saying it's an AI.
_NOT_AN_AI = ", and do not say you are an AI"


def build_system_prompt(
    persona: Mapping[str, object],
    persona_name: str,
    mcp_context: str = "",
    authority_context: str = "",
) -> str:
    """Persona prompt, extra knowledge, how to speak, MCP notes, then authority.

    The voice guidance is appended for every bot: it is what lets the pipeline
    speak the first sentence while the rest is still being generated. The
    authority block comes last so that what a representative may say wins over
    anything the persona or the voice guidance said before it.

    A Diadi call (``diadi_talk_id``) never gets DEFAULT_SYSTEM_PROMPT with its
    files ("speak fast", "do not be too polite", weather tools), and may say
    it is an AI.
    """
    diadi = bool(persona.get("diadi_talk_id"))
    parts = [str(persona["prompt"])]
    additional = str(persona.get("additional_content") or "")
    if additional:
        if not diadi:
            parts.append(f"You are {persona_name}\n\n{DEFAULT_SYSTEM_PROMPT.strip()}")
        parts.append(
            "You have the following additional context. Use it to inform your "
            f"responses:\n\n{additional}"
        )
    parts.append(VOICE_STYLE_PROMPT.replace(_NOT_AN_AI, "") if diadi else VOICE_STYLE_PROMPT)
    if str(persona.get("respond_mode") or "").lower() == "mentioned":
        parts.append(MENTIONED_MODE_PROMPT)
    # How to help in this kind of Diadi call (core/referee.py KIND_GUIDES).
    parts.append(str(persona.get("diadi_guide") or ""))
    if mcp_context:
        parts.append(mcp_context)
    if authority_context:
        parts.append(authority_context)
    return "\n\n".join(part.strip() for part in parts if part and part.strip())
