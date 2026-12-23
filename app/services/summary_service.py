"""Summary generation service for Diadi facilitation talks.

Without a transcript of the call, the summary states only what is known and no
model is asked: it has nothing to say what was said or agreed. With one,
OpenAI GPT-4 writes the summary.
"""

import json
import os
from typing import Any, Dict, List, Optional

import openai
from loguru import logger

from app.diadi_models import TalkSummary, TalkBalanceMetrics


# OpenAI API key from environment
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")


class SummaryService:
    """Generates post-talk summaries."""

    def __init__(self):
        """Initialize the summary service with OpenAI client."""
        if not OPENAI_API_KEY:
            logger.warning("OPENAI_API_KEY not set - summary generation will fail")
            self.client = None
        else:
            self.client = openai.AsyncOpenAI(api_key=OPENAI_API_KEY)

    async def generate_summary(
        self,
        talk_id: str,
        goal: str,
        duration_minutes: Optional[int],
        participants: List[Dict[str, Any]],
        balance_metrics: Optional[Dict[str, Any]] = None,
        intervention_history: Optional[List[Dict[str, Any]]] = None,
        transcript: Optional[str] = None,
    ) -> Optional[TalkSummary]:
        """Generate a post-talk summary.

        Args:
            talk_id: The talk identifier.
            goal: The original talk goal.
            duration_minutes: How long the call ran, or None if unknown.
            participants: List of participant dicts with id, name, role.
            balance_metrics: Optional talk balance metrics dict.
            intervention_history: Optional list of interventions that occurred.
            transcript: The words of the call. Without it there is no model
                call, no agreements and no action items.

        Returns:
            TalkSummary object if successful, None otherwise.
        """
        plain = self._create_fallback_summary(
            talk_id,
            goal,
            duration_minutes,
            participants,
            balance_metrics,
            intervention_history,
        )
        if not transcript:
            return plain
        if not self.client:
            logger.error("OpenAI client not initialized - cannot generate summary")
            return plain

        try:
            # Build context for the summary generation
            context = self._build_summary_context(
                goal=goal,
                duration_minutes=duration_minutes,
                participants=participants,
                balance_metrics=balance_metrics,
                intervention_history=intervention_history,
                transcript=transcript,
            )

            # Generate summary using OpenAI
            response = await self.client.chat.completions.create(
                model="gpt-4o",
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": self._get_system_prompt(),
                    },
                    {
                        "role": "user",
                        "content": context,
                    },
                ],
                max_tokens=2000,
                temperature=0.7,
            )

            content = response.choices[0].message.content
            if not content:
                logger.warning("OpenAI returned empty content for summary generation")
                return plain

            # Parse the response
            summary_data = json.loads(content)

            # Build balance metrics
            balance = self._build_balance_metrics(balance_metrics)

            # Build TalkSummary
            summary = TalkSummary(
                talk_id=talk_id,
                duration_minutes=duration_minutes,
                consensus_summary=summary_data.get("consensus_summary")
                or plain.consensus_summary,
                action_items=summary_data.get("action_items", []),
                balance=balance,
                intervention_count=len(intervention_history)
                if intervention_history
                else 0,
                key_agreements=summary_data.get("key_agreements", []),
            )

            logger.info(f"Generated summary for talk {talk_id}")
            return summary

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse summary JSON: {e}")
            return plain
        except openai.AuthenticationError as e:
            logger.error(f"OpenAI authentication error: {e}")
            return plain
        except openai.RateLimitError as e:
            logger.error(f"OpenAI rate limit exceeded: {e}")
            return plain
        except Exception as e:
            logger.error(f"Error generating summary: {e}")
            return plain

    def _get_system_prompt(self) -> str:
        """Get the system prompt for summary generation."""
        return """You are an AI facilitator summary generator for Diadi, a dyadic conversation platform.

Your task is to analyze conversation data and generate a helpful, constructive summary.

Generate a JSON response with the following structure:
{
    "consensus_summary": "A 2-3 sentence summary of what was discussed and any consensus reached. Focus on progress made and positive outcomes.",
    "action_items": ["List of specific action items that emerged from the conversation", "Each item should be actionable and assigned to one or both participants"],
    "key_agreements": [
        {"title": "Brief title of agreement", "description": "More detailed description of what was agreed upon"}
    ]
}

Guidelines:
- Be constructive and focus on progress made
- Highlight areas of agreement rather than conflict
- Keep action items specific and actionable
- If there was no clear consensus, acknowledge progress toward understanding
- Keep the tone warm and encouraging
- Do not make up details not present in the input
- If information is limited, provide a graceful summary acknowledging the conversation occurred"""

    def _build_summary_context(
        self,
        goal: str,
        duration_minutes: Optional[int],
        participants: List[Dict[str, Any]],
        balance_metrics: Optional[Dict[str, Any]],
        intervention_history: Optional[List[Dict[str, Any]]],
        transcript: Optional[str],
    ) -> str:
        """Build the context string for summary generation."""
        participant_names = [p.get("name", "Participant") for p in participants]

        context_parts = [f"Talk Goal: {goal}"]
        if duration_minutes is not None:
            context_parts.append(f"Duration: {duration_minutes} minutes")
        context_parts.append(f"Participants: {', '.join(participant_names)}")

        # Add balance information if available
        balance = self._build_balance_metrics(balance_metrics)
        if balance:
            p_a, p_b = balance.participant_a, balance.participant_b
            context_parts.append(
                f"Talk Balance: {p_a.get('name', 'Participant A')} spoke {p_a.get('percentage')}%, "
                f"{p_b.get('name', 'Participant B')} spoke {p_b.get('percentage')}% ({balance.status})"
            )

        # Add intervention summary if available
        if intervention_history:
            intervention_types = {}
            for intervention in intervention_history:
                int_type = intervention.get("type", "unknown")
                intervention_types[int_type] = intervention_types.get(int_type, 0) + 1

            intervention_summary = ", ".join(
                f"{count} {int_type}" for int_type, count in intervention_types.items()
            )
            context_parts.append(f"AI Interventions: {intervention_summary}")

        # Add transcript if available (truncated for context limit)
        if transcript:
            max_transcript_chars = 8000  # Keep within context limits
            if len(transcript) > max_transcript_chars:
                transcript = transcript[:max_transcript_chars] + "\n...[truncated]"
            context_parts.append(f"\nConversation Transcript:\n{transcript}")

        return "\n".join(context_parts)

    def _build_balance_metrics(
        self, balance_metrics: Optional[Dict[str, Any]]
    ) -> Optional[TalkBalanceMetrics]:
        """Who spoke how much, or None when nothing measured it."""
        if not balance_metrics:
            return None
        a = balance_metrics.get("participant_a")
        b = balance_metrics.get("participant_b")
        status = balance_metrics.get("status")
        if not (a and b and status):
            return None
        return TalkBalanceMetrics(participant_a=a, participant_b=b, status=status)

    def _create_fallback_summary(
        self,
        talk_id: str,
        goal: str,
        duration_minutes: Optional[int],
        participants: List[Dict[str, Any]],
        balance_metrics: Optional[Dict[str, Any]],
        intervention_history: Optional[List[Dict[str, Any]]],
    ) -> TalkSummary:
        """The summary that states only known facts: nothing about how the call
        went and no agreements, which only its words could tell."""
        names = [p["name"].strip() for p in participants if (p.get("name") or "").strip()]
        who = " and ".join(names)
        if duration_minutes is None:
            # Nothing shows the call took place, only that it was set up.
            text = f"A call set up for {who}." if who else "A call."
        else:
            text = f"A call between {who}" if who else "A call"
            if duration_minutes < 1:
                text += " that lasted less than a minute."
            else:
                unit = "minute" if duration_minutes == 1 else "minutes"
                text += f" that lasted {duration_minutes} {unit}."
        goal = goal.strip()
        if goal:
            end = "" if goal.endswith((".", "!", "?")) else "."
            text += f" The goal set for it: {goal}{end}"

        return TalkSummary(
            talk_id=talk_id,
            duration_minutes=duration_minutes,
            consensus_summary=text,
            balance=self._build_balance_metrics(balance_metrics),
            intervention_count=len(intervention_history or []),
            fallback=True,
        )


# Global service instance
summary_service = SummaryService()
