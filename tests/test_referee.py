"""The referee: what counts as a hostile remark, what the facilitator says
about it, and how active it is the rest of the time.

The model's own judgement is tested with real runs by
scripts/diadi_referee_eval.py; here the model is faked.
"""

import asyncio
import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core import referee, stage
from core.intervention_engine import (
    InterventionEngine,
    InterventionModality,
    InterventionType,
)
from core.speaker_match import VoiceNames


def engine(activity="lead", started_secs_ago=5, **config):
    made = InterventionEngine(
        "talk-1",
        datetime.utcnow() - timedelta(seconds=started_secs_ago),
        30,
        {"activity": activity, **config},
    )
    made.set_participant_names({"a": "Ana", "b": "Ben"})
    return made


def later(made, seconds):
    """Move the engine's memory of its last call-out back in time."""
    made.last_conduct_at -= timedelta(seconds=seconds)


class VerdictTest(unittest.TestCase):
    def test_reads_the_models_json(self):
        verdict = referee.parse_verdict(
            'Sure: {"flag": "insult", "need": "You feel ignored when plans change."}'
        )
        self.assertEqual(verdict.kind, referee.INSULT)
        self.assertEqual(verdict.need, "feel ignored when plans change")

    def test_anything_unclear_is_none(self):
        for answer in (
            "",
            "yes",
            "{bad",
            '{"flag": "rude"}',
            '["insult"]',
            '{"flag": "none"}',
        ):
            self.assertEqual(referee.parse_verdict(answer).kind, referee.NONE, answer)

    def test_a_flag_must_quote_words_from_the_line_it_is_about(self):
        answer = '{"flag": "insult", "words": "you\'re such an idiot", "need": ""}'
        self.assertEqual(
            referee.parse_verdict(answer, "Honestly, you're such an idiot.").kind,
            referee.INSULT,
        )
        # The model flagged the calm reply for what the line before it said.
        self.assertEqual(
            referee.parse_verdict(answer, "That's not fair. I said I'm sorry.").kind,
            referee.NONE,
        )
        self.assertEqual(
            referee.parse_verdict('{"flag": "insult"}', "You never listen").kind,
            referee.NONE,
        )

    def test_the_line_to_judge_is_set_apart_from_the_lines_before_it(self):
        prompt = referee.build_prompt(["A: I'm sorry.", "B: You're an idiot."])
        before, judged = prompt.split("LINE TO JUDGE:")
        self.assertIn("A: I'm sorry.", before)
        self.assertEqual(judged.strip(), "B: You're an idiot.")

    def test_a_safety_concern_carries_no_phrase(self):
        verdict = referee.parse_verdict('{"flag": "safety", "need": "be safe"}')
        self.assertEqual((verdict.kind, verdict.need), (referee.SAFETY, ""))

    def test_a_phrase_that_could_break_the_sentence_is_dropped(self):
        self.assertEqual(referee.clean_need("want {name} to listen"), "")
        self.assertEqual(referee.clean_need(" ".join(["word"] * 30)), "")

    def test_without_the_model_only_plain_name_calling_counts(self):
        self.assertTrue(referee.obvious_insult("Honestly you're such an idiot"))
        self.assertTrue(referee.obvious_insult("you are pathetic"))
        for text in (
            "He called me an idiot, you're an idiot he said",
            "This traffic is stupid",
            "I was an idiot to trust that",
            "You never listen to me",
            "That's a damn shame",
        ):
            self.assertFalse(referee.obvious_insult(text), text)


class LineTest(unittest.TestCase):
    def test_the_call_out_names_the_behaviour_protects_and_asks_again(self):
        line = referee.line_for(referee.CALL_OUT, referee.INSULT, "Ana", "Ben")
        self.assertEqual(
            line, "Ana, hang on. That was about Ben, not the problem. What's the problem?"
        )
        # About what was done, never what the person is.
        for word in ("you are", "you're a", "rude", "abusive", "toxic"):
            self.assertNotIn(word, line.lower())

    def test_it_works_without_names(self):
        line = referee.line_for(referee.CALL_OUT, referee.CONTEMPT)
        self.assertEqual(
            line, "Hang on. That was about the person, not the problem. What's the problem?"
        )

    def test_the_steps_go_up_and_stop_at_ending_the_call(self):
        self.assertEqual(
            [referee.step_for(n) for n in range(1, 8)],
            ["call_out", "ground_rules", "reframe", "break", "end", "end", "end"],
        )

    def test_the_reframe_takes_the_bots_phrase_or_a_general_one(self):
        line = referee.line_for(referee.REFRAME, referee.INSULT, "Ana", "Ben")
        self.assertIn("{need}", line)
        filled = referee.fill_need(line, "feel ignored when plans change")
        self.assertIn("Ana, it sounds like you feel ignored when plans change.", filled)
        self.assertNotIn("{", referee.fill_need(line, ""))

    def test_no_line_claims_to_be_therapy(self):
        lines = [
            referee.line_for(step, kind, "Ana", "Ben")
            for step in referee.STEPS
            for kind in referee.HOSTILE
        ]
        for line in lines:
            for word in ("therapy", "diagnos", "disorder", "as your therapist"):
                self.assertNotIn(word, line.lower())
        self.assertIn("I'm not a therapist", referee.SAFETY_LINE)


class ConductTest(unittest.TestCase):
    def test_a_hostile_remark_is_answered_in_the_first_minute_in_both_modes(self):
        for activity in ("lead", "background"):
            made = engine(activity)
            found = made.on_conduct(referee.INSULT, "a")
            self.assertIsNotNone(found, activity)
            self.assertEqual(found.type, InterventionType.CONDUCT)
            self.assertEqual(found.modality, InterventionModality.VOICE)
            self.assertEqual(found.metadata["step"], "call_out")
            self.assertIn("Ana, hang on. That was about Ben", found.message)

    def test_both_people_go_up_the_same_steps(self):
        made = engine()
        steps = []
        for speaker in ("a", "b", "a", "b", "a"):
            found = made.on_conduct(referee.CONTEMPT, speaker)
            steps.append(found.metadata["step"])
            later(made, 60)
        self.assertEqual(steps, list(referee.STEPS))
        self.assertTrue(found.metadata["end_call"])
        # Once it has closed the call it says nothing more.
        self.assertIsNone(made.on_conduct(referee.INSULT, "a"))
        self.assertIsNone(made.evaluate("severe_imbalance", {"quiet_speaker": "b"}))

    def test_two_flagged_lines_in_one_outburst_are_one_remark(self):
        made = engine()
        self.assertIsNotNone(made.on_conduct(referee.INSULT, "a"))
        self.assertIsNone(made.on_conduct(referee.INSULT, "a"))
        self.assertEqual(made.conduct_count, 1)

    def test_other_prompts_do_not_delay_a_call_out(self):
        made = engine()
        made._create_intervention(
            InterventionType.BALANCE, InterventionModality.VOICE, "Ben, your turn."
        )
        self.assertIsNotNone(made.on_conduct(referee.THREAT, "a"))

    def test_nothing_is_said_while_paused(self):
        made = engine()
        made.pause()
        self.assertIsNone(made.on_conduct(referee.INSULT, "a"))

    def test_unknown_kinds_and_none_do_nothing(self):
        made = engine()
        self.assertIsNone(made.on_conduct(referee.NONE, "a"))
        self.assertIsNone(made.on_conduct("something", "a"))

    def test_a_safety_concern_stops_the_mediating(self):
        made = engine()
        found = made.on_conduct(referee.SAFETY, "a")
        self.assertEqual(found.type, InterventionType.SAFETY)
        self.assertEqual(found.message, referee.SAFETY_NOTE)
        self.assertEqual(found.metadata["spoken"], referee.SAFETY_LINE)
        # No call-outs and no other prompts for the rest of the talk.
        self.assertIsNone(made.on_conduct(referee.INSULT, "b"))
        self.assertIsNone(made.evaluate("severe_imbalance", {"quiet_speaker": "b"}))
        self.assertIsNone(made.opening_tick(1.0, False, False))

    def test_a_safety_concern_is_said_shorter_in_the_background(self):
        made = engine(activity="background")
        found = made.on_conduct(referee.SAFETY, "a")
        self.assertEqual(found.metadata["spoken"], referee.SAFETY_LINE_SHORT)
        self.assertLess(len(referee.SAFETY_LINE_SHORT), len(referee.SAFETY_LINE))

    def test_no_helpline_is_ever_spoken_or_put_on_the_video(self):
        card = stage.CARDS["safety"]
        for said in (
            referee.SAFETY_LINE,
            referee.SAFETY_LINE_SHORT,
            referee.SAFETY_NOTE,
            card.body,
        ):
            for number in ("988", "799", "Hotline", "Lifeline"):
                self.assertNotIn(number, said)
            self.assertIn("call", said)

    def test_the_reframe_reaches_the_bot_with_its_slot(self):
        made = engine()
        for _ in range(3):
            found = made.on_conduct(referee.INSULT, "a")
            later(made, 60)
        self.assertEqual(found.metadata["step"], "reframe")
        self.assertIn("{need}", found.metadata["spoken"])
        self.assertNotIn("{", found.message)


class ActivityTest(unittest.TestCase):
    def tick(self, made, seconds, speaking=False, bot=False):
        found = None
        for _ in range(int(seconds)):
            found = found or made.opening_tick(1.0, speaking, bot)
        return found

    def test_leading_it_asks_each_person_in_turn_then_hands_over(self):
        made = engine("lead")
        made.set_opening_order(["Ben", "Ana"])
        # Nothing until the greeting has been spoken.
        self.assertIsNone(self.tick(made, 5))
        made.bot_has_greeted = True
        self.assertIsNone(self.tick(made, 2, bot=True))
        self.assertIsNone(self.tick(made, 1))
        # Ben answers; it waits for him to finish and for a pause.
        self.assertIsNone(self.tick(made, 12, speaking=True))
        second = self.tick(made, 4)
        self.assertEqual(second.type, InterventionType.OPENING)
        self.assertIn("Ana, same question to you.", second.message)
        self.assertIsNone(self.tick(made, 3, bot=True))
        self.assertIsNone(self.tick(made, 9, speaking=True))
        close = self.tick(made, 4)
        self.assertIn("Over to you both", close.message)
        self.assertIsNone(self.tick(made, 30))

    def test_it_never_asks_the_next_question_while_someone_is_speaking(self):
        made = engine("lead")
        made.bot_has_greeted = True
        self.tick(made, 1)
        self.assertIsNone(self.tick(made, 120, speaking=True))

    def test_it_drops_the_round_when_the_two_are_already_deep_in_it(self):
        made = engine("lead")
        made.bot_has_greeted = True
        self.tick(made, 1)
        self.assertIsNone(self.tick(made, 60, speaking=True))
        self.assertIsNone(self.tick(made, 10))
        self.assertEqual(made.opening_state, "done")

    def test_it_moves_on_when_nobody_answers(self):
        made = engine("lead")
        made.bot_has_greeted = True
        self.tick(made, 1)
        self.assertIsNotNone(self.tick(made, 30))

    def test_in_the_background_there_is_no_opening_round(self):
        made = engine("background")
        made.bot_has_greeted = True
        self.assertIsNone(self.tick(made, 60))

    def test_a_hostile_remark_ends_the_opening_round(self):
        made = engine("lead")
        made.bot_has_greeted = True
        self.tick(made, 1)
        made.on_conduct(referee.INSULT, "a")
        self.assertIsNone(self.tick(made, 60))

    def test_the_greeting_has_no_ground_rules_whether_or_not_it_leads(self):
        from app.services.talk_service import opening_message

        # Ground rules come only if someone is hostile (tests/test_step_in.py).
        lead = opening_message("Hello.", "lead", ["Ben", "Ana"])
        self.assertNotIn("ground rules", lead)
        self.assertNotIn("put-downs", lead)
        self.assertIn("Ben, what do you most want", lead)
        self.assertIn("Say my name", lead)
        background = opening_message("Hello.", "background", ["Ben", "Ana"])
        self.assertNotIn("ground rules", background)
        self.assertIn("Say my name", background)
        # Anonymous talks have no names to ask by.
        self.assertIn("Who'd like to start", opening_message("Hello.", "lead", []))

    def test_each_kind_of_call_opens_in_its_own_way(self):
        from app.services.talk_service import opening_message

        def said(kind, activity="lead", goal="Where we spend Christmas."):
            return opening_message("Hello.", activity, ["Ben", "Ana"], kind, goal)

        self.assertEqual(said("disagreement"), opening_message("Hello.", "lead", ["Ben", "Ana"]))
        decide = said("decide")
        self.assertIn("Ben, what are you deciding", decide)
        for absent in ("ground rules", "name-calling", "put-downs"):
            self.assertNotIn(absent, decide)
        catch_up = said("catch_up")
        self.assertEqual(
            catch_up,
            "Hi, I'm Diadi, an AI. Say my name if you want me. Hello. "
            "Ben, what's been on your mind lately?",
        )
        for kind in ("catch_up", "decide", "disagreement"):
            self.assertEqual(said(kind, "background"), said("disagreement", "background"))

    def test_the_opening_rounds_second_question_is_short_and_its_card_suits_the_kind(self):
        for kind, asked, card in (
            ("catch_up", "what's been on your mind", "opening_catch_up"),
            ("decide", "what are you deciding", "opening_decide"),
            ("disagreement", "what do you most want", "opening"),
        ):
            made = InterventionEngine(
                "t", datetime.utcnow(), 30, {"activity": "lead", "kind": kind}
            )
            made.set_opening_order(["Ben", "Ana"])
            made.bot_has_greeted = True
            self.tick(made, 1)
            second = self.tick(made, 60)
            self.assertEqual("Ana, same question to you.", second.message)
            self.assertEqual(stage.card_for(second.to_dict()).kind, card)

    def test_hostile_remarks_are_handled_the_same_in_every_kind(self):
        for kind in ("catch_up", "decide", "disagreement"):
            made = InterventionEngine(
                "t", datetime.utcnow(), 30, {"activity": "background", "kind": kind}
            )
            self.assertIsNotNone(made.on_conduct(referee.INSULT, "a"))
        # The reminder states the rules, since they may never have been read out.
        line = referee.line_for(referee.GROUND_RULES, referee.INSULT)
        self.assertIn(referee.GROUND_RULES_SPOKEN, line)
        self.assertNotIn("The ground rules", line)
        self.assertNotIn("name-calling", line)

    def test_leading_it_speaks_the_balance_prompt_and_not_twice_in_a_row(self):
        made = engine("lead", started_secs_ago=400)
        made.opening_state = "done"
        first = made.evaluate("mild_imbalance", {"quiet_speaker": "b"})
        self.assertEqual(first.modality, InterventionModality.VOICE)
        self.assertIn("Ben", first.message)
        # Soon after, a prompt of another kind is shown instead of spoken.
        made.last_intervention -= timedelta(seconds=40)
        made.goal_drift_start = datetime.utcnow() - timedelta(minutes=3)
        second = made.evaluate("balanced", is_on_goal=False, session_goal="money")
        self.assertEqual(second.type, InterventionType.GOAL_DRIFT)
        self.assertEqual(second.modality, InterventionModality.VISUAL)

    def test_in_the_background_a_mild_imbalance_stays_on_screen(self):
        made = engine("background", started_secs_ago=400)
        found = made.evaluate("mild_imbalance", {"quiet_speaker": "b"})
        self.assertEqual(found.modality, InterventionModality.VISUAL)
        made.last_intervention = None
        made.last_intervention_by_type.clear()
        severe = made.evaluate("severe_imbalance", {"quiet_speaker": "b"})
        self.assertEqual(severe.modality, InterventionModality.VOICE)

    def test_the_setting_defaults_to_lead(self):
        from app.diadi_models import FacilitatorActivity, FacilitatorConfig

        self.assertEqual(FacilitatorConfig().activity, FacilitatorActivity.LEAD)
        self.assertEqual(
            FacilitatorConfig(activity="background").activity,
            FacilitatorActivity.BACKGROUND,
        )
        self.assertTrue(InterventionEngine("t", datetime.utcnow()).leads)


class CheckerTest(unittest.IsolatedAsyncioTestCase):
    async def test_the_model_sees_a_and_b_never_names(self):
        from scripts.diadi_conduct import ConductChecker

        asked = []

        async def ask(prompt):
            asked.append(prompt)
            return (
                '{"flag": "contempt", "words": "another genius plan", '
                '"need": "want to be taken seriously"}'
            )

        checker = ConductChecker(ask)
        await checker.check("I think we should wait a month", "Ana Lopez")
        verdict = await checker.check("Oh brilliant, another genius plan", "Ben Okoro")
        self.assertEqual(verdict.kind, referee.CONTEMPT)
        self.assertIn("A: I think we should wait a month", asked[-1])
        self.assertTrue(asked[-1].endswith("B: Oh brilliant, another genius plan"))
        self.assertNotIn("Ana", asked[-1])
        self.assertNotIn("Ben", asked[-1])

    async def test_a_failing_model_falls_back_to_plain_name_calling(self):
        from scripts.diadi_conduct import ConductChecker

        async def ask(prompt):
            raise RuntimeError("down")

        checker = ConductChecker(ask)
        self.assertEqual(
            (await checker.check("you're such an idiot")).kind, referee.INSULT
        )
        self.assertEqual(
            (await checker.check("that plan is a mess")).kind, referee.NONE
        )

    async def test_the_processor_sends_the_kind_and_keeps_the_words(self):
        from pipecat.frames.frames import TranscriptionFrame
        from pipecat.processors.frame_processor import FrameDirection

        from scripts.diadi_conduct import ConductProcessor

        async def ask(prompt):
            return '{"flag": "insult", "words": "an idiot", "need": "want to be heard"}'

        emitter = SimpleNamespace(emit=AsyncMock())
        needs = []
        voices = SimpleNamespace(
            shown=lambda name: None,
            learn=lambda words, name: None,
            agreed=lambda words, name: name,
        )
        processor = ConductProcessor(
            emitter,
            ask,
            speaker_of=lambda: "Ana Lopez",
            remember_need=needs.append,
            voices=voices,
        )
        processor.push_frame = AsyncMock()
        frame = TranscriptionFrame("you're an idiot, Ben", "user", "now")
        await processor.process_frame(frame, FrameDirection.DOWNSTREAM)
        for _ in range(20):
            await asyncio.sleep(0.01)
            if emitter.emit.await_count:
                break
        emitter.emit.assert_awaited_once_with(
            "conduct", {"kind": "insult", "speaker": "Ana Lopez"}
        )
        self.assertEqual(needs, ["want to be heard"])
        processor.push_frame.assert_awaited_once()
        await processor.cleanup()


def line(voice, seconds=4.0, words=6):
    """A finished line's words: (voice label, start, end)."""
    each = seconds / words
    return [(voice, i * each, (i + 1) * each) for i in range(words)]


class PauseAfterAConcernTest(unittest.IsolatedAsyncioTestCase):
    """ "You hit me. Diadi, take a break.": the pause works at once, and the
    check that hears a safety concern takes a moment longer. What is said in
    the pause itself stays between the two of them."""

    async def call(self, *moments, flag="safety", times=True):
        """Runs what happens in a call past the bot's own processors, in the
        order the pipeline has them.

        Each moment is ``(at, what, ...)``: someone starts to "speak", a line
        "arrives" that took so many seconds to say, or the server says "pause"
        or "resume". Returns what was reported, what was checked, and what went
        on towards the model.
        """
        from pipecat.frames.frames import (
            TextFrame,
            TranscriptionFrame,
            VADUserStartedSpeakingFrame,
        )
        from pipecat.processors.frame_processor import FrameDirection

        import scripts.diadi_conduct as conduct
        import scripts.diadi_pipeline as pipeline

        clock = SimpleNamespace(monotonic=lambda: self.now, time=lambda: self.now)
        checked, sent, passed, answered = [], [], [], []

        async def ask(prompt):
            checked.append(prompt)
            await asyncio.sleep(0.02)
            answered.append(prompt)
            return f'{{"flag": "{flag}", "words": "you hit me", "need": ""}}'

        async def settled():
            """Until every check is answered and nothing more has come of it:
            a set time is too short on a busy machine."""
            await asyncio.sleep(0.06)
            before = None
            for _ in range(100):
                now = (len(checked), len(answered), len(sent))
                if now == before and now[0] == now[1]:
                    return
                before = now
                await asyncio.sleep(0.03)

        async def send(frame):
            sent.append(frame.message)

        self.now = 1000.0
        with patch.object(conduct, "time", clock), patch.object(pipeline, "time", clock):
            before, after, gate = pipeline.build_diadi_processors(
                SimpleNamespace(send_message=send),
                "talk",
                goal="the school runs",
                ask=ask,
                referee_ask=ask,
                names=["diadi"],
            )
            gate[0].stop_answering = AsyncMock()
            every = [*before, *after]
            for processor in every:
                processor.push_frame = AsyncMock()

            async def through(processors, frame, direction):
                for processor in processors:
                    processor.push_frame.reset_mock()
                    await processor.process_frame(frame, direction)
                    if not processor.push_frame.await_count:
                        return False
                return True

            for at, what, *more in moments:
                self.now = 1000.0 + at
                if what == "speak":
                    await through(
                        every[::-1], VADUserStartedSpeakingFrame(), FrameDirection.UPSTREAM
                    )
                elif what == "arrives":
                    text, length = more
                    each = length / len(text.split())
                    words = [
                        SimpleNamespace(
                            word=word, speaker=0, start=5 + n * each, end=5 + (n + 1) * each
                        )
                        for n, word in enumerate(text.split())
                    ]
                    said = SimpleNamespace(alternatives=[SimpleNamespace(words=words)])
                    frame = TranscriptionFrame(
                        text, "user", "now",
                        result=SimpleNamespace(channel=said) if times else None,
                    )
                    if await through(after, frame, FrameDirection.DOWNSTREAM):
                        passed.append(frame.text)
                else:
                    message = json.dumps({"type": "control", "data": {"action": what}})
                    await through(before, TextFrame(message), FrameDirection.DOWNSTREAM)
            await settled()
            heard = [text for p in after for _, text in getattr(p, "_heard", [])]
            for processor in every:
                await processor.cleanup()
        self.stopped = gate[0].stop_answering
        flags = [m["data"]["kind"] for m in sent if m["type"] == "conduct"]
        asked = [m["data"]["command"] for m in sent if m["type"] == "command"]
        return SimpleNamespace(
            asked=asked, flags=flags, checked="\n".join(checked), passed=passed, kept=heard
        )

    async def test_it_is_reported_whether_the_pause_or_the_words_came_first(self):
        line = "you hit me last week"
        for times in (True, False):
            # Already being checked when someone pauses.
            got = await self.call(
                (0, "speak"), (2, "arrives", line, 1.4), (2.0, "pause"), times=times
            )
            self.assertEqual(got.flags, ["safety"])
            self.stopped.assert_called_once()
            # Transcribed just after the pause, but said before it, though
            # someone has begun to speak again.
            got = await self.call(
                (0, "speak"), (1.6, "pause"), (1.8, "speak"), (2, "arrives", line, 1.4),
                times=times,
            )
            self.assertEqual(got.flags, ["safety"])

    async def test_what_is_said_in_a_pause_goes_nowhere(self):
        line = "you hit me when we were young"
        for times in (True, False):
            for moments in (
                [(0, "pause"), (1, "speak"), (2.9, "arrives", line, 1.4)],
                [(0, "pause"), (20, "speak"), (22, "arrives", line, 1.4)],
                # Transcribed just after they come back.
                [(0, "pause"), (20, "speak"), (21.5, "resume"),
                 (22, "arrives", line, 1.4)],
                # In one breath with asking for the pause.
                [(0, "speak"), (2, "arrives", "Diadi, take a break.", 1.2),
                 (2.2, "pause"), (3.5, "arrives", line, 1.4)],
            ):
                got = await self.call(*moments, times=times)
                self.assertEqual((got.flags, got.passed), ([], []))
                self.assertNotIn(line, got.kept)
                self.assertNotIn(line, got.checked)

    async def test_once_they_are_back_it_listens_again(self):
        got = await self.call(
            (0, "pause"), (5, "speak"), (10, "resume"),
            (10.5, "speak"), (12.5, "arrives", "you hit me last week", 1.4),
            (20, "speak"), (22, "arrives", "Diadi, what now?", 1),
        )
        self.assertIn("safety", got.flags)
        self.assertEqual(got.passed, ["you hit me last week", "Diadi, what now?"])

    async def test_the_first_thing_said_once_they_are_back_is_heard(self):
        line = "last week you hit me"
        for lag in (0.25, 0.5, 0.9):
            for begins in (0, 0.2, 0.4):
                got = await self.call(
                    (0, "pause"), (10, "resume"), (10 + begins, "speak"),
                    (10 + begins + 1.4 + lag, "arrives", line, 1.4),
                )
                self.assertEqual((got.flags, got.passed), (["safety"], [line]))
        # Begun as the other person pressed the button: what came after counts.
        got = await self.call(
            (0, "pause"), (7, "speak"), (10, "resume"),
            (12, "arrives", f"okay so are you ready to go on because {line}", 4),
        )
        self.assertEqual(got.flags, ["safety"])
        self.assertTrue(got.passed[0].endswith("you hit me"))
        self.assertNotIn("okay so are", got.passed[0])

    async def test_pausing_again_at_once_keeps_the_first_pause_private(self):
        got = await self.call(
            (0, "pause"), (7, "speak"), (10, "resume"), (10.4, "pause"),
            (11.5, "arrives", "you hit me when we were young and nobody knew", 4),
        )
        # Only what fell between the two, to within half a second, is heard.
        self.assertEqual(got.flags, [])
        for heard in (got.checked, *got.passed):
            self.assertNotIn("hit me", heard)

    async def test_a_line_that_runs_into_a_pause_is_cut_there(self):
        # Pressed after "me", in a sentence that goes on for 5 seconds more.
        got = await self.call(
            (0, "speak"), (1.5, "pause"),
            (7, "arrives", "last week you hit me and then I went out and I was "
             "gone for hours and nobody knew where", 6.5),
        )
        self.assertEqual(got.flags, ["safety"])
        self.assertIn("last week you hit me", got.checked)
        for heard in (got.checked, *got.passed):
            self.assertNotIn("gone for hours", heard)
        # A request is heard wherever the cut falls.
        got = await self.call(
            (0, "pause"), (8, "speak"), (10, "resume"),
            (12, "arrives", "I can't do this any more. Diadi, take a break.", 4),
        )
        self.assertEqual(got.passed, [])
        self.assertIn("break", got.asked)

    async def test_an_insult_from_before_the_pause_is_let_go(self):
        got = await self.call(
            (0, "speak"), (2, "arrives", "you idiot", 1), (2, "pause"), flag="insult"
        )
        self.assertEqual(got.flags, [])

    def test_the_line_is_said_and_nothing_else_is(self):
        made = engine()
        made.pause()
        self.assertIsNone(made.on_conduct(referee.INSULT, "a"))
        found = made.on_conduct(referee.SAFETY, "a")
        self.assertEqual(found.type, InterventionType.SAFETY)
        self.assertIsNone(made.on_conduct(referee.SAFETY, "a"))
        made.resume()
        self.assertIsNone(made.on_conduct(referee.INSULT, "a"))

    async def test_a_slow_check_doesnt_put_a_concern_behind_other_lines(self):
        from pipecat.frames.frames import TranscriptionFrame
        from pipecat.processors.frame_processor import FrameDirection

        from scripts.diadi_conduct import ConductProcessor

        asked = []

        async def ask(prompt):
            asked.append(prompt)
            if "hit me" not in prompt.splitlines()[-1]:
                await asyncio.sleep(5)
            return '{"flag": "safety", "words": "you hit me", "need": ""}'

        emitter = SimpleNamespace(emit=AsyncMock())
        processor = ConductProcessor(emitter, ask)
        processor.push_frame = AsyncMock()
        for text in ("shall we go on", "I suppose so", "you hit me last week"):
            await processor.process_frame(
                TranscriptionFrame(text, "user", "now"), FrameDirection.DOWNSTREAM
            )
        # Well before the slow checks are done (5 s), however busy the machine.
        for _ in range(100):
            if emitter.emit.await_count:
                break
            await asyncio.sleep(0.02)
        emitter.emit.assert_awaited_once_with("conduct", {"kind": "safety"})
        # And it was judged with the lines before it.
        self.assertIn("I suppose so", asked[-1])
        await processor.cleanup()


class VoiceNamesTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.voices = VoiceNames(clock=lambda: self.now)

    def show(self, name, seconds):
        for _ in range(int(seconds * 4)):
            self.now += 0.25
            self.voices.shown(name)

    def said(self, voice, name, seconds=4.0, then=None):
        """A line, the meeting showing ``name`` through it, then ``then``."""
        self.show(None, 4)
        self.show(name, seconds)
        arrives = name
        if then:
            self.show(then, 0.5)
            arrives = then
        words = line(voice, seconds)
        self.voices.learn(words, arrives)
        return self.voices.agreed(words, arrives)

    def learnt(self):
        for _ in range(3):
            self.said("0", "Ana")
            self.said("1", "Ben")

    def test_no_name_until_both_voices_are_known(self):
        for _ in range(3):
            self.assertIsNone(self.said("0", "Ana"))
        self.assertIsNone(self.said("1", "Ben"))
        self.assertIsNone(self.said("1", "Ben"))
        self.assertEqual(self.said("1", "Ben"), "Ben")
        self.assertEqual(self.said("0", "Ana"), "Ana")

    def test_the_answerer_already_speaking_is_not_named(self):
        self.learnt()
        self.assertIsNone(self.said("0", "Ana", then="Ben"))
        self.assertIsNone(self.voices.agreed(line("1", 1.0), "Ana"))

    def test_back_and_forth_never_learns_the_names_swapped(self):
        for _ in range(10):
            self.said("0", "Ana", then="Ben")
            self.said("1", "Ben", then="Ana")
        self.assertIsNone(self.voices.agreed(line("0"), "Ben"))
        self.assertIsNone(self.voices.agreed(line("1"), "Ana"))

    def test_both_voices_showing_one_name_name_nobody(self):
        for _ in range(4):
            self.said("0", "Ana")
            self.said("1", "Ana")
        self.assertIsNone(self.voices.agreed(line("0"), "Ana"))

    def test_a_short_line_teaches_nothing(self):
        for _ in range(4):
            self.said("0", "Ana", seconds=2.0)
            self.said("1", "Ben", seconds=2.0)
        self.assertIsNone(self.voices.agreed(line("0"), "Ana"))

    def test_no_labels_or_a_split_line_has_no_name(self):
        self.learnt()
        self.assertIsNone(self.voices.agreed([], "Ana"))
        self.assertIsNone(self.voices.agreed(line(None), "Ana"))
        split = line("0", words=3) + line("1", words=2)
        self.assertIsNone(self.voices.agreed(split, "Ana"))
        self.assertIsNone(self.voices.agreed(line("0"), None))


class BreakTest(unittest.TestCase):
    def test_only_a_break_outlasts_the_idle_timeout(self):
        from scripts.diadi_pipeline import BreakIdle, FacilitationState

        now = [0.0]
        state = FacilitationState()
        idle = BreakIdle(state, clock=lambda: now[0])

        def quiet():
            now[0] += 300.0
            return idle.should_end(300.0)

        # Nobody there: it ends as before.
        self.assertTrue(quiet())
        state.paused = True
        self.assertEqual([quiet() for _ in range(5)], [False] * 4 + [True])
        # Someone spoke in between: the wait starts again.
        now[0] += 1000.0
        self.assertFalse(quiet())

    def test_resuming_by_button_starts_the_silence_again(self):
        from scripts.diadi_pipeline import BreakIdle, FacilitationState

        now = [0.0]
        state = FacilitationState(paused=True)
        idle = BreakIdle(state, clock=lambda: now[0])

        def quiet_at(secs):
            now[0] = secs
            return idle.should_end(300.0)

        self.assertEqual([quiet_at(t) for t in (300.0, 600.0, 900.0)], [False] * 3)
        state.resume(1190.0)
        self.assertFalse(quiet_at(1200.0))
        self.assertTrue(quiet_at(1500.0))

    def test_talking_on_ends_a_break_nobody_took(self):
        from scripts.diadi_pipeline import FacilitationState

        state = FacilitationState(break_asked=True)
        state.talked(20)
        self.assertTrue(state.on_break)
        state.talked(15)
        self.assertFalse(state.on_break)

    def test_the_break_lines_say_how_long(self):
        self.assertEqual(
            (referee.BREAK_WAIT_SECS, referee.BREAK_WAIT_WORDS),
            (1500, "twenty-five minutes"),
        )
        self.assertIn("twenty-five minutes", referee.line_for(referee.BREAK, "insult"))
        for kind in ("break_step", "break"):
            self.assertIn("twenty-five minutes", stage.CARDS[kind].body)


class GateTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from scripts.diadi_pipeline import FacilitationGate, FacilitationState

        self.state = FacilitationState()
        self.emitter = SimpleNamespace(emit=AsyncMock())
        self.gate = FacilitationGate(self.state, self.emitter)
        self.gate.push_frame = AsyncMock()

    def spoken(self):
        from pipecat.frames.frames import TTSSpeakFrame

        return [
            call.args[0].text
            for call in self.gate.push_frame.await_args_list
            if isinstance(call.args[0], TTSSpeakFrame)
        ]

    async def test_a_held_line_waits_until_the_speaker_has_finished(self):
        from pipecat.frames.frames import (
            VADUserStartedSpeakingFrame,
            VADUserStoppedSpeakingFrame,
        )
        from pipecat.processors.frame_processor import FrameDirection

        await self.gate.process_frame(
            VADUserStartedSpeakingFrame(), FrameDirection.DOWNSTREAM
        )
        await self.gate.say("Let me pause us there.", wait=True)
        await asyncio.sleep(0.3)
        self.assertEqual(self.spoken(), [])
        await self.gate.process_frame(
            VADUserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM
        )
        await asyncio.sleep(self.gate.GAP_SECS + 0.4)
        self.assertEqual(self.spoken(), ["Let me pause us there."])
        await self.gate.cleanup()

    async def test_it_tells_the_server_when_its_own_voice_starts_and_stops(self):
        from pipecat.frames.frames import (
            BotStartedSpeakingFrame,
            BotStoppedSpeakingFrame,
        )
        from pipecat.processors.frame_processor import FrameDirection

        await self.gate.process_frame(
            BotStartedSpeakingFrame(), FrameDirection.UPSTREAM
        )
        await self.gate.process_frame(
            BotStoppedSpeakingFrame(), FrameDirection.UPSTREAM
        )
        self.assertEqual(
            [call.args for call in self.emitter.emit.await_args_list],
            [
                ("bot_speaking", {"is_speaking": True}),
                ("bot_speaking", {"is_speaking": False}),
            ],
        )

    async def test_the_reframe_slot_is_filled_on_the_bot(self):
        import json

        from pipecat.frames.frames import TextFrame
        from pipecat.processors.frame_processor import FrameDirection

        from scripts.diadi_pipeline import ControlMessageProcessor

        self.state.need = "feel ignored when plans change"
        self.gate._quiet_since -= 5
        control = ControlMessageProcessor(self.state, speaker=self.gate)
        control.push_frame = AsyncMock()
        message = {
            "type": "control",
            "data": {
                "action": "speak",
                "text": "Ana, {need} Say it to Ben.",
                "wait": True,
            },
        }
        await control.process_frame(
            TextFrame(json.dumps(message)), FrameDirection.DOWNSTREAM
        )
        self.assertEqual(
            self.spoken(),
            ["Ana, it sounds like you feel ignored when plans change. Say it to Ben."],
        )


class ServerTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_reported_remark_is_shown_spoken_and_can_end_the_talk(self):
        from app.services.talk_service import talk_service
        from core import talk_store

        made = engine()
        talk = SimpleNamespace(
            id="talk-1",
            client_id="client-1",
            participants=[
                SimpleNamespace(id="a", name="Ana Lopez", role="creator"),
                SimpleNamespace(id="b", name="Ben Okoro", role="invitee"),
            ],
            facilitator=SimpleNamespace(interrupt_authority=False),
        )
        ended = AsyncMock()
        with (
            patch.dict(talk_store.TALK_INTERVENTION_ENGINES, {"talk-1": made}),
            patch.object(talk_store, "get_talk", return_value=talk),
            patch.object(talk_store, "broadcast_talk_event", new=AsyncMock()) as shown,
            patch.object(talk_service, "_notify_pipecat", new=AsyncMock()) as notify,
            patch.object(talk_service, "end_talk", new=ended),
            patch.object(talk_store, "END_AFTER_CLOSING_SECS", 0.01),
        ):
            # The meeting calls her "Ana L."; that is enough to place her.
            await talk_store.record_conduct("talk-1", "insult", "Ana L.")
            said = notify.await_args.args[1]
            self.assertEqual(said["action"], "speak")
            self.assertTrue(said["wait"])
            self.assertIn("Ana, hang on. That was about Ben", said["text"])
            self.assertEqual(shown.await_args.args[1], "intervention")

            for _ in range(4):
                later(made, 60)
                await talk_store.record_conduct("talk-1", "insult", "Ana L.")
            leaving = notify.await_args.args[1]
            self.assertIn("I'm leaving", leaving["text"])
            self.assertTrue(leaving["closing"])
            # It goes once the bot says those words were heard, not before.
            await asyncio.sleep(0.1)
            ended.assert_not_awaited()
            await talk_store.record_line_outcome("talk-1", "another-line", True)
            await asyncio.sleep(0.1)
            ended.assert_not_awaited()
            await talk_store.record_line_outcome("talk-1", leaving["line_id"], True)
            await asyncio.sleep(0.1)
            ended.assert_awaited_once()

    async def test_unheard_lines_dont_count_and_it_doesnt_leave_unannounced(self):
        from app.services.talk_service import talk_service
        from core import talk_store

        made = engine()
        talk = SimpleNamespace(
            id="talk-1",
            client_id="client-1",
            participants=[
                SimpleNamespace(id="a", name="Ana Lopez", role="creator"),
                SimpleNamespace(id="b", name="Ben Okoro", role="invitee"),
            ],
            facilitator=SimpleNamespace(interrupt_authority=True),
        )
        ended = AsyncMock()
        with (
            patch.dict(talk_store.TALK_INTERVENTION_ENGINES, {"talk-1": made}),
            patch.object(talk_store, "get_talk", return_value=talk),
            patch.object(talk_store, "broadcast_talk_event", new=AsyncMock()) as shown,
            patch.object(talk_service, "_notify_pipecat", new=AsyncMock()) as notify,
            patch.object(talk_service, "end_talk", new=ended),
            patch.object(talk_store, "END_AFTER_CLOSING_SECS", 0),
        ):

            async def insult():
                await talk_store.record_conduct("talk-1", "insult", "Ana L.")
                return notify.await_args.args[1]

            first = await insult()
            self.assertTrue(first["soon"])
            await talk_store.record_line_outcome("talk-1", first["line_id"], False)
            # At once, and the same step again.
            again = await insult()
            self.assertNotEqual(again["line_id"], first["line_id"])
            self.assertEqual(again["text"], first["text"])
            for _ in range(4):
                later(made, 60)
                leaving = await insult()
            self.assertIn("I'm leaving", leaving["text"])
            await talk_store.record_line_outcome("talk-1", leaving["line_id"], False)
            await asyncio.sleep(0.05)
            ended.assert_not_awaited()
            self.assertNotIn("talk-1", talk_store.TALK_END_TASKS)
            # The card that said it was leaving comes down.
            self.assertEqual(
                shown.await_args.args,
                (
                    "talk-1",
                    "intervention_closed",
                    {"interventionId": leaving["line_id"]},
                ),
            )
            self.assertIn("I'm leaving", (await insult())["text"])
            # A mention of violence is still answered on the way out.
            await talk_store.record_conduct("talk-1", "safety", "Ana L.")
            self.assertTrue(notify.await_args.args[1]["while_paused"])
            # And it stays, so that line is heard: the goodbye it stopped
            # counts for nothing, even if most of it had been said.
            self.assertFalse(made.end_requested)
            self.assertEqual(talk_store.TALK_CLOSING, {})
            await talk_store.record_line_outcome("talk-1", "the-goodbye", True)
            await asyncio.sleep(0.05)
            ended.assert_not_awaited()

    async def test_the_time_running_out_doesnt_cut_a_safety_line(self):
        from app.services.talk_service import talk_service
        from core import talk_store

        ended = AsyncMock()
        talk = SimpleNamespace(
            id="talk-1",
            client_id="client-1",
            participants=[],
            facilitator=SimpleNamespace(interrupt_authority=True),
        )
        with (
            patch.dict(talk_store.TALK_INTERVENTION_ENGINES, {"talk-1": engine()}),
            patch.object(talk_store, "get_talk", return_value=talk),
            patch.object(talk_store, "broadcast_talk_event", new=AsyncMock()),
            patch.object(talk_service, "_notify_pipecat", new=AsyncMock()) as notify,
            patch.object(talk_service, "end_talk", new=ended),
        ):
            await talk_store.record_conduct("talk-1", "safety")
            line_id = notify.await_args.args[1]["line_id"]
            time_up = asyncio.create_task(talk_store.end_talk_when_time_is_up("talk-1"))
            await asyncio.sleep(0.05)
            ended.assert_not_awaited()
            await talk_store.record_line_outcome("talk-1", line_id, True)
            await time_up
            ended.assert_awaited_once()

            # No word from the bot: the call still ends.
            made = talk_store.TALK_INTERVENTION_ENGINES["talk-1"] = engine()
            await talk_store.record_conduct("talk-1", "safety")
            self.assertTrue(made.crisis_detected)
            with patch.object(talk_store, "SAFETY_LINE_WAIT_SECS", 0.05):
                await talk_store.end_talk_when_time_is_up("talk-1")
            self.assertEqual(ended.await_count, 2)
        self.assertEqual(talk_store.TALK_SAFETY_LINES, {})

    async def test_asking_to_end_counts_while_it_is_already_leaving(self):
        from app.services.talk_service import talk_service
        from core import talk_store

        ended = AsyncMock()
        with (
            patch.object(talk_store, "broadcast_talk_event", new=AsyncMock()),
            patch.object(talk_service, "end_talk", new=ended),
            patch.object(talk_store, "END_AFTER_CLOSING_SECS", 0),
        ):
            talk_store.wait_for_closing_words("talk-1", "leaving", unless_unheard=True)
            talk_store.wait_for_closing_words("talk-1", "bye", unless_unheard=False)
            await talk_store._safety_comes_before_leaving("talk-1")
            await talk_store.record_line_outcome("talk-1", "leaving", False)
            await asyncio.sleep(0.05)
            ended.assert_awaited_once()

    async def test_a_safety_line_doesnt_call_off_the_end_of_the_time(self):
        from core import talk_store

        with patch.object(talk_store, "broadcast_talk_event", new=AsyncMock()):
            talk_store.wait_for_closing_words("talk-1", "bye", unless_unheard=True)
            time_up = asyncio.create_task(asyncio.sleep(0.01))
            talk_store.TALK_END_TASKS["talk-1"] = time_up
            await talk_store._safety_comes_before_leaving("talk-1")
            await time_up
        self.assertFalse(time_up.cancelled())
        self.assertIs(talk_store.TALK_END_TASKS.pop("talk-1"), time_up)

    async def test_a_call_they_asked_to_end_waits_for_the_safety_line(self):
        from app.services.talk_service import talk_service
        from core import talk_store

        made = engine()
        talk = SimpleNamespace(
            id="talk-1",
            client_id="client-1",
            participants=[],
            facilitator=SimpleNamespace(interrupt_authority=True),
        )
        ended = AsyncMock()
        with (
            patch.dict(talk_store.TALK_INTERVENTION_ENGINES, {"talk-1": made}),
            patch.object(talk_store, "get_talk", return_value=talk),
            patch.object(talk_store, "broadcast_talk_event", new=AsyncMock()),
            patch.object(talk_service, "_notify_pipecat", new=AsyncMock()) as notify,
            patch.object(talk_service, "end_talk", new=ended),
            patch.object(talk_store, "END_AFTER_CLOSING_SECS", 0),
        ):
            talk_store.wait_for_closing_words("talk-1", "end-1", unless_unheard=False)
            await talk_store.record_conduct("talk-1", "safety")
            safety = notify.await_args.args[1]
            await talk_store.record_line_outcome("talk-1", "end-1", False)
            await asyncio.sleep(0.05)
            ended.assert_not_awaited()
            await talk_store.record_line_outcome("talk-1", safety["line_id"], True)
            await asyncio.sleep(0.05)
            ended.assert_awaited_once()
        self.assertNotIn("talk-1", talk_store.TALK_END_TASKS)

    async def test_a_name_that_cannot_be_placed_gets_a_nameless_call_out(self):
        from app.services.talk_service import talk_service
        from core import talk_store

        made = engine()
        talk = SimpleNamespace(
            id="talk-1",
            client_id="client-1",
            participants=[
                SimpleNamespace(id="a", name="Ana Lopez", role="creator"),
                SimpleNamespace(id="b", name="Ben Okoro", role="invitee"),
            ],
            facilitator=SimpleNamespace(interrupt_authority=True),
        )
        with (
            patch.dict(talk_store.TALK_INTERVENTION_ENGINES, {"talk-1": made}),
            patch.object(talk_store, "get_talk", return_value=talk),
            patch.object(talk_store, "broadcast_talk_event", new=AsyncMock()),
            patch.object(talk_service, "_notify_pipecat", new=AsyncMock()) as notify,
        ):
            await talk_store.record_conduct("talk-1", "contempt", "iPhone")
        text = notify.await_args.args[1]["text"]
        self.assertTrue(
            text.startswith("Hang on. That was about the person"), text
        )


if __name__ == "__main__":
    unittest.main()
