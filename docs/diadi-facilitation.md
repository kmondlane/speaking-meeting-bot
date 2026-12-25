# How Diadi facilitates and referees a call

What the facilitator says in a live call, when, and why. The code is in
`core/referee.py` (wording and the model's question), `core/intervention_engine.py`
(when), `scripts/diadi_conduct.py` (the bot's check of each line),
`core/pause_prompt.py` and `scripts/diadi_pause.py` (what it says into a long
pause) and `core/talk_store.py` (delivery).

Diadi is a facilitator. It is not a therapist, a mediator with a licence or a
crisis service, and no line it speaks says otherwise.

On Google Meet and Teams each card also shows on the facilitator's video, and
people answer it by voice: [diadi-video-cards.md](diadi-video-cards.md).

## When Diadi may step in: both people choose

Diadi's only authority on a call is what the two people lend it. So each of
them answers the same question on their own page, "When may Diadi step in
without being asked?", and it uses only what both ticked (`core/step_in.py`).
The person setting up the call answers on the setup screen; the invited person
answers when accepting. Either can change their own answer on call prep or the
invite page until the call starts (`PUT /talks/{id}/step-in`). Neither sees the
other's answer. What both picked isn't shown before the call either: ticking
everything would then show the other person's answer. Diadi says it in the
opening, when neither answer can change any more (`Talk.step_in_view`).

| Choice | Ticked to start with | What it does when both tick it |
|---|---|---|
| If it gets insulting | Yes | A short call-out, then the steps below |
| When five minutes are left | Yes | "Five minutes left. What do you want settled before you go?" |
| After a long silence | No | One short line into a pause over 30 seconds (below) |
| If one of us is doing most of the talking | No | One short question to the quieter person |
| If we drift from what we came to talk about | No | One short question about going back |
| To open the call by asking each of us a question | No | The opening round: the kind of call's question to each person |

Not choices: it always answers when someone says "Diadi", and a mention of
violence, abuse or self-harm always stops the mediating (safety, below; never a
helpline aloud). Someone who hasn't answered has agreed to nothing: until both
answer it steps in for nothing but safety, and its opening says "I'll stay
quiet unless you call on me" rather than claiming an agreement. It says the same
when they both answered and ticked nothing in common. What both picked counts
whatever "Talking time" and "Interrupt Authority" are set to. The ticks a
page starts with count only once that person sends them. Calls set up with
the question carry `Talk.asks_step_in`; older ones don't, and keep their
setting. Nothing that wasn't
picked is said or shown on the video, and rising tension isn't offered at all:
the tension reading is a word list that scores friendly swearing above a real
quarrel. The short prompts (time, silence, talking time, drift) come at most
twice in 30 minutes (`step_in.MOST_PROMPTS`), except that the five-minute line is
always said aloud; call-outs and safety aren't counted.

This replaces, for calls set up from now on, both the kind of call presetting
"Lead from the start" and Silence Detection deciding whether Diadi speaks into
a pause: quiet is the default, even in a disagreement. Calls set up before the
choice keep their "How active it is" setting and work as described under "The
setting" below.

**The opening** is a few short sentences: who it is and that it's an AI, what
both picked, how to call on it, the recording notice, then one question
(`talk_service.opening_message`). With the defaults, in a disagreement:

> Hi, I'm Diadi, an AI. You've both said I can step in if it gets insulting and
> when five minutes are left. Otherwise I'll stay quiet. Say my name if you want
> me. This call is being transcribed. Its sound is recorded for that, and
> deleted afterwards. If you don't agree to that, please leave the call now.
> Ben, do you want to start?

The design's version uses a shorter recording line ("This call is being
transcribed, so say now if that's a problem."), which makes it 45 words with
only insults ticked. That line hasn't been checked against the legal read, so
the recording notice in use (`recording_choice.notice`) is kept; swapping it
needs a `recording_choice.WORDING` bump ([diadi-recording.md](diadi-recording.md)).
No ground rules are read out at the start; they come only after a hostile
remark. Every facilitator opens the same way: the personas' own greetings
aren't used on a call.

**It waits for a real gap.** A line that waits (the greeting, a call-out, a
prompt) goes out only when Diadi isn't already speaking and nobody has spoken
for 1.5 seconds (`FacilitationGate.GAP_SECS`), so it doesn't land on a breath
or in a pause meant for the other person. An ordinary line that has waited 15
seconds (`STALE_SECS`) is out of date and dropped, and a newer one replaces it.
The greeting and kept lines are never replaced or dropped; after 20 seconds
with no real gap they take a short one (0.4 seconds). The safety line takes the
first short one: in fast talk a real gap may not come. If there is none for 10
seconds it is said anyway (`URGENT_AFTER_SECS`), and if the voice never starts on
it, it is tried up to three times more. A call-out, and the words
Diadi leaves with, take a short one after 4 seconds (`SOON_SECS`). Diadi's own
voice ending starts the gap too, so nothing lands on the answer to a question it
just asked.

**An answer isn't lost.** If someone is talking when the answer to "Diadi" is
ready, it waits for a gap of 0.4 seconds, for up to 10
(`ANSWER_WAIT_SECS`); after that they have moved on. An answer talked over, or
cut by a pause, stops there: the rest of it isn't said later.

**What nobody heard doesn't count.** The bot tells the server whether each line
was heard (`line_outcome`: the line's id, no words). A line that was dropped, or
cut before half of it was said, wasn't. Then the next hostile remark gets the
same step, not the one after, and a short prompt is given back; the five-minute
line is tried again while more than four minutes are left. A call-out that was
begun and talked over is given back once: talked over again at the same step, it
counts, or two people who never stop for it would hear the same first words for
ever. The words Diadi leaves with, talked over, are said again to the end; with no
gap at all for 20 seconds (`CLOSING_AFTER_SECS`) they are said anyway, and nothing
else begins between them and leaving. Lines
into a long silence are not given back. The time a call is paused doesn't count
toward its length, here or on the page, so "five minutes left" is true after a
pause.

**A safety line comes before leaving.** If Diadi was on its way out because of
the remarks, it stays, silent. If the two people asked it to end the call, it
does, once the safety line is over (`_safety_comes_before_leaving`). The time
running out waits for it too, for up to 45 seconds (`_safety_line_over`); pressing
End Call doesn't.

**Pausing doesn't hide a safety concern.** The check that hears one takes about a
second, and "Diadi, take a break" works at once. A concern said before the pause is
still raised during it: the safety line, the card and the note on both pages. So is
one that was being said as someone pressed Pause. An insult said before a pause is let go. Lines are checked side by side,
so a slow check doesn't put a concern behind the lines before it.

**In a pause Diadi listens only for its name.** What people say then isn't checked,
and doesn't reach the facilitator's model, then or once they are back
(`FacilitationState.said_in_pause`, `CommandProcessor`). A line that runs over
either end of a pause is cut there, to within half a second. Talk time and tone are
still measured, as numbers. The meeting's own recording and transcript go on, so a
summary both agreed to is still made from the whole call.

**Nobody hears a prompt or a call-out before they know who is speaking.** Until 4
seconds of the greeting, or "I'm Diadi, an AI" and its notice, have been heard,
those wait behind it, and go out of date if it finds no gap. In an argument that
starts at once with no pauses, the first ones can go unsaid, and then they don't
count. The greeting comes even if someone says "Diadi" before it: the answer goes
first. After that a call-out may pass a greeting or notice that is still owed. A
greeting, notice or goodbye the voice never starts on is tried once more.

`tests/test_call_timings.py` checks single situations with these waits as they
are. `tests/test_call_simulation.py` plays 2,000 random calls and checks what must
hold in all of them, such as the safety line being said once, whole and soon.

**The greeting waits for both people** to be in the meeting, by the meeting's own
list, for up to 30 seconds (`WAIT_FOR_BOTH_SECS`): it says what they both agreed.
Someone who comes later hears "For anyone who just joined: I'm Diadi, an AI." and
the recording notice.

**Talking over Diadi stops it**, whatever it is saying: the greeting, a
call-out, a prompt, or an answer when called on (`FacilitationGate`). Someone
talking for 0.4 seconds over it stops it; a cough doesn't. Only the safety line
and the recording notice for someone who joins late are said to the end, even
when someone says "Diadi" over them: the answer comes after. A line that is
speaking when a safety line is due stops for it, that notice too, and of what
was waiting or stopped only the recording notice is still said. The notice for someone who joins late
stops nothing and waits its turn; if the greeting hasn't started yet, the
greeting says it. A greeting that is cut is said again in full at the next gap
(who it is, what was agreed, how to call on it, the notice), after the answer
if someone called on Diadi; cut a second time, "I'm Diadi, an AI." and its
recording notice are said on their own, to the end. A greeting cut in its first
4 seconds was hardly heard, so that doesn't count as a time, up to three starts
in all. Cut during its notice, only the notice is said again; cut during the
question after it, nothing is, since that is someone answering. While the call
is paused neither is said: they wait, and hold up nothing else.

**The voice** speaks at Cartesia's normal speed, 1.0, on every Diadi call (it
was 1.2). `DIADI_TTS_SPEED` changes it; `CARTESIA_TTS_SPEED` is for other bots.

## The kind of call

Chosen first when setting up a call (`FacilitatorConfig.kind`). It presets how
active Diadi is and which facilitator it uses; a choice made by hand, or a
facilitator preferred in Settings, is left alone. It also picks the opening and
a short guide added to the prompt Diadi answers by when called on
(`core/referee.py` `KIND_GUIDES` and `opening_lines`). Calls made before kinds,
and calls made without one, are disagreements.

| | Catching up | Deciding something | Working through a disagreement (default) |
|---|---|---|---|
| Defaults | Background, Neutral | Lead, Decision Catalyst | Lead, Neutral |
| Opening, when it leads | No rules speech; asks each what's been on their mind | No rules speech; asks each what they are deciding and what matters to them | No rules speech; asks each what they want from the call |
| Opening, in the background | Greets, says the call is recorded, says how to call on it | The same | The same |
| Guide when called on | Answer when asked, one curious question, no agenda | What is being decided; each person's options and what matters to them; what is agreed and still open; whether both can live with it; who does what by when. Diadi doesn't choose | None added |
| Frames | None claimed. That the call is theirs is self-determination [3] | Self-determination [3]; looking behind positions to what matters to each person [11]. The order of the steps is ordinary meeting practice, not from a source | The frames in the table below |
| The same in every kind | Call-outs and their steps, safety, tension, making room, speaking into a pause, breaks and pausing | | |

The other prompts follow how active it is, whatever the kind, so in the
background "Back to the goal" can still show on screen in a catch-up. The
opening is not a guided closing: Diadi asks about who does what by when only if
it is called on.

## The setting, on calls set up before both were asked

Chosen for each call, under "How active it is" when setting it up
(`FacilitatorConfig.activity`). Newer calls use what both picked instead (above):

| | Lead from the start (default) | Stay in the background |
|---|---|---|
| Greeting | Says who it is, how to call on it, that the call is recorded, and asks the invited person the opening question (see the kinds above) | Says who it is, that it will stay quiet, how to call on it, and that the call is recorded |
| Opening round | After the first answer and a pause, asks the other person, then hands over | None |
| One-sided talk | Spoken at 65/35 for 3 minutes | On screen at 65/35 for 3 minutes, spoken at 70/30 for 5 |
| 5 minutes left, drifting from the goal | Spoken | On screen |
| Hostile remark, safety concern, sustained tension | Spoken | Spoken |
| A pause longer than 30 seconds (60 after a hard moment) | Spoken, at most every 2 minutes; after 2 that nobody answers it waits until someone talks | Spoken, at most every 5 minutes and not in the first 3; after 1 that nobody answers it waits |

In both, it never answers every turn: it speaks when called by name ("Diadi"),
or when one of the rules below says so. It speaks into some long pauses, never
all of them.

## Rules that hold in both settings

- **A hostile remark gets a call-out as soon as that person finishes.** No
  start-up wait and no cooldown from other prompts.
- **It never cuts in mid-sentence.** A line is held on the bot until nobody
  has been speaking for 1.5 seconds and Diadi isn't speaking
  (`FacilitationGate.say(wait=True)`), and is dropped if no gap comes within
  15 seconds. A call-out takes a gap of 0.4 seconds after 4. Safety lines are
  never dropped, not even if someone presses Pause while one is waiting.
- **Both people get the same steps.** The steps are counted for the call, not
  for a person, and the wording is the same whoever spoke.
- **It does not react to** jokes and teasing both people are in on, quoted or
  reported speech, swearing aimed at nobody, insults about people who are not
  in the call, or a heated but fair point.
- **It does not take over.** Every line is a few words and one question. A second
  flagged line inside 20 seconds is the same outburst. Prompts that are not
  urgent are spoken at most once every 90 seconds; otherwise they are shown.
- **Safety first.** A mention of violence, abuse, fear for one's safety or
  self-harm stops the mediating for the rest of the call.

## The interventions and the frame behind each

| Intervention | When | Spoken / shown | Frame |
|---|---|---|---|
| Each person's aim, in turn | Lead: opening round | Spoken, shown | Mediation opens by asking each side for its view of the problem [2]; equal turns are part of impartiality [3] |
| Call-out (step 1) | First hostile remark | Spoken, shown | Gottman: contempt is mockery, sarcasm, ridicule and name-calling; criticism attacks the person where a complaint is about a specific issue [4]. So the line names what was done, not what the person is. Ground rule "no put-downs" [1] |
| Ground rules reminder (step 2) | Second hostile remark | Spoken, shown | Ground rules exist to be pointed back to [1]; the line states them, so it holds where none were read out. "Starting with 'I'" is Gottman's antidote to criticism: complain without blame, with a gentle start-up and "I" statements [5] |
| Reframe (step 3) | Third | Spoken, shown | Reframing keeps the point and changes how it is put [2]. The form is Nonviolent Communication's feelings and needs [6]: "it sounds like you ..." then asking the person to say it in their own words |
| Break (step 4) | Fourth | Spoken, shown with Pause | Gottman: once someone is flooded, talking on doesn't work; take a break and self-soothe, and the break should last at least twenty minutes [5]. So the line also says it is fine to stop for today. It asks them to say "Diadi, take a break", which stops the call's timer, and says it will wait up to twenty-five minutes |
| Leaving the call (step 5) | Fifth | Spoken ("I'm not helping any more, so I'm leaving. The call is still yours."), shown, then Diadi leaves, once those words have been said; the call is the two people's and goes on | Model Standards of Conduct for Mediators, VI.C: when participant conduct jeopardises the process, take appropriate steps including postponing, withdrawing from or terminating it [3] |
| Safety response | Violence, abuse, fear for safety or self-harm is mentioned | Spoken without any helpline; numbers on each person's own page | Model Standards VI.B: on learning of domestic abuse or violence, take appropriate steps including postponing, withdrawing from or terminating the mediation [3]. Resources: 988 Lifeline [8], National Domestic Violence Hotline [9] |
| Tension, offer of a pause | Tension stays high for 30 seconds. Older calls only | Spoken, shown | Gottman's four horsemen as cues, and self-soothing as the antidote to flooding [4][5] |
| Making room | One person has most of the talk time | Shown, then spoken | Impartiality and each person's free choice in the process [3] |
| Back to the goal | Off the agreed goal for 2 minutes | Lead: spoken. Background: shown | The agenda both people set is theirs to keep or change (self-determination) [3] |
| Time check | 5, 2 and 1 minutes left | 5: spoken when it leads. Others shown | Process ground rules [1] |
| A quiet moment | 15 seconds of silence, if switched on | Shown | None claimed; a plain prompt |
| Speaking into a pause | More than 30 seconds in which nobody, Diadi included, has spoken, if Silence Detection is on | Spoken, with a general line shown | Saying back what was heard and checking it, as in reframing [2]; asking the quieter person is about equal turns [3]. The 30 and 60 seconds are product choices, not from a source |

Emotionally focused work shapes the wording more than any single line: EFT
treats the pattern between two people as the problem, not either person [10].
That is why no line labels a person: a call-out says the remark "was about
Ben, not the problem".

### What this does not do

- The twenty-minute break is Gottman's guidance for couples; Diadi cannot hold
  anyone to it. It asks for a break, waits for up to twenty-five minutes and
  offers to stop. The call's timer stops only once someone says "Diadi, take a
  break"; otherwise the call still ends when its time is up.
- A repair attempt, "any statement or action ... that prevents negativity from
  escalating out of control" [7], is not yet recognised, so
  the facilitator can't yet protect one from its own prompts. The engine has a
  `repair_in_progress` blocker with nothing setting it.
- The safety response is the same for every kind of concern. Speaking about
  abuse in front of the person accused can itself be a risk. Family mediators
  screen each person alone first; Diadi only asks each person privately whether
  they feel free to speak, saves no answer and acts on none.
- The model's reading of tone is fallible. See the test results below.

### The safety wording

**Not yet checked by a safeguarding expert. Have it checked before strangers
use Diadi.** This covers the spoken lines, the video card, the lines on each
page and the private question before a call.

- Spoken lines (`core/referee.py`: `SAFETY_LINE`, and `SAFETY_LINE_SHORT` when
  Diadi stays in the background): Diadi stops, it is okay to end the call, and
  in immediate danger call the local emergency number. No helpline is ever
  spoken, and nothing says who or what set it off.
- The facilitator's video, which both see: the emergency number only.
- Each person's own page (`web/src/lib/safety.ts`): the local emergency number
  or crisis line first, then two US numbers labelled as US. The same lines are
  folded under "If you don't feel safe" on the live page and on every call's
  recap, so showing them says nothing about a call.
- The facilitator personas are told never to say a helpline aloud. This has not
  been tested against the model.
- No country is stored, so there are no numbers by country.

## How a remark is judged

Each finished line goes to the talk's own language model with up to five lines
before it, the speakers shown as A and B so no name is sent
(`core/referee.py` `PROMPT`). The model answers `insult`, `contempt`, `threat`,
`safety`, `tease` or `none`, and must quote the words that make it so; a flag
whose quoted words are not in the judged line is dropped. `tease` and `none`
do nothing.

The server receives only the kind and, when it is safe to, the speaker's name
in the meeting (see "When Diadi uses a name"). The
words stay on the bot for about 90 seconds and are never logged. The phrase
used in a reframe also stays on the bot, which drops it into the line the
server sends.

If the model can't be asked, only plain name-calling ("you're such an idiot")
is caught, by a narrow pattern that skips reported speech.

## When Diadi uses a name

The meeting's name for the speaker is read when the finished line arrives, so
while the other person is already answering it is theirs. The bot therefore
also learns which of the transcriber's voice labels goes with which name
(`core/speaker_match.py`), and names a line, in a call-out or a line into a
pause, only when the two agree:

- a line teaches only if it has 4 words or more, lasts 3 seconds or more, one
  voice said 80% of it and the meeting showed nobody else over that time;
- a voice has a name after 3 such lines, 75% of them alike, and once the other
  voice has a different one.

So the first call-outs of a call are often nameless, and one made while the
other person is answering is too. With no voice labels (Flux, used when
`STT_SPECULATIVE_TURNS` is on) nobody is ever named. Requests said to Diadi and
the "Name: text" the model sees still use the meeting's name as it arrives. None
of this has been checked in a real call.

## Speaking into a long pause

After 30 seconds with nobody talking (`InterventionEngine.PAUSE_BEFORE_SPEAKING`,
the one place that sets it), Diadi may say one short thing: say back what it
heard, ask an open question, or ask the quieter person for their view. It waits
60 seconds instead after a line the referee flagged, or after one person has
talked for 45 seconds or more.

**When.** The server decides (`InterventionEngine.pause_tick`), counting from
the end of the last thing anyone said, Diadi included. It stays quiet:

- before the greeting is over and before either person has spoken;
- while the talk is paused, after a safety concern, and once it is ending the
  call;
- after it has suggested a break, until the two have talked for 30 seconds
  again;
- when it spoke into a pause too recently, or nobody answered (the table at
  the top); two seconds of talk count as an answer;
- unless both people picked "After a long silence" (calls set up before that
  choice: when Silence Detection is off in the call's setup);
- once two short prompts have been spoken in the last 30 minutes.

"Interrupt Authority" doesn't affect it, because nobody is speaking.

**What.** The bot decides, because only the bot has the words. It asks the
talk's language model with the call's goal and up to 20 lines from the last
4 minutes, including Diadi's own, the speakers shown as A and B. The bot puts
the names in afterwards, or "Person A" and "Person B" when "Don't use our names" is on. Names
people say aloud are part of their words, so the model does see those. When
the meeting didn't say who spoke, nobody is named.

The model can also choose to stay quiet, for example when they have said
goodbye. If the last line asks for time ("give me a second", "let me think",
"I'm trying to work out where to start"),
the bot stays quiet without asking the model. A line that repeats an earlier
one, is too long or gets a name wrong in form is refused and asked for once
more; after that, or if the model can't be asked, one of two general lines is
used, each once per call.

**Giving way.** If anyone starts talking before the line is ready it is
dropped. If someone talks over it for 0.4 seconds it stops; a cough doesn't
stop it.

The server learns only whether it spoke, the kind of line and whether the model
wrote it. The words are not logged by this code or sent to the server.

**Leaving an empty call.** The bot's own pipeline leaves after about 5 minutes
without speech, but its own voice counts as speech. A line into a pause starts
those 5 minutes again, so an abandoned call lasts a few minutes longer: up to
two lines when it leads, one in the background.

**A break.** While paused, or after it has asked for a break and until the two
have talked for 30 seconds, the bot waits 25 minutes of silence instead
(`BREAK_WAIT_SECS` in `core/referee.py`, the one place that sets it). MeetingBaas
is given the same 25 minutes as its silence timeout for every Diadi call (its
default is 10, its limit 30, Meet and Teams only). So a call everyone leaves
while it is paused or on a break also takes up to 25 minutes to end. Resuming
starts the usual 5 minutes again, even from the page's button, which makes no
sound.

## Testing

Unit tests, no model: `pytest tests/test_referee.py tests/test_pause_prompt.py
tests/test_step_in.py tests/test_call_timings.py`. The last one keeps every wait as
it is, on a clock of its own.

Scripted two-person calls with the real model. All eleven scenarios are about
80 model calls, roughly 4 US cents on gpt-5.4-mini at $0.75 and $4.50 per
million input and output tokens:

```bash
OPENAI_API_KEY=... python scripts/diadi_referee_eval.py --show
python scripts/diadi_referee_eval.py sarcasm --input-price 0.75 --output-price 4.50
```

It reports missed call-outs, false alarms and the time from the end of the
remark to the facilitator's line being ready. That time is the model's answer;
the voice's own start-up comes on top and is not measured there.

The same for long pauses, 23 scripted calls in both settings:

```bash
OPENAI_API_KEY=... python scripts/diadi_pause_eval.py --show --runs 3
```

It checks when Diadi spoke, and each line for length, names, "he" or "she" and
words it shouldn't use. Read the lines too; a check can't tell a good question
from a poor one. Results on 22 December 2026 with gpt-5.4-mini, three runs of
each call, 126 model calls:

- It spoke the right number of times in every call but one, and stayed quiet
  in every break, safety, goodbye and "give me a second" call. A line was ready
  in 0.8 seconds (median), 3.1 at most, before the voice's own start-up.
- It doesn't take a hint. After "I'm trying to work out where to start" it
  spoke every time, usually to ask where they would like to start. Those words
  are now matched in code, so it stays quiet after them without asking the model; the eval hasn't been run since.
- It sometimes gives a thing to the wrong person: "Ana's brother" for Ben's
  brother in two of six runs of one call.
- The other two flags were a general line used once, and "her" said of
  somebody's mother, which is fine.

The calls whose names start with `unseen_` were not used to adjust the wording.
Keep it that way: if you change the wording because of one, rename it and write
a new one.

In a real call (staging, never production while testing):

1. Start a disagreement call where both tick "To open the call by asking each of
   us a question". The greeting is short and asks the invited person what they
   want from the call; after they answer and pause, it asks the other person,
   then hands over. With the defaults it asks the invited person to start instead.
2. Say something friendly and teasing ("you'd burn the salad"), quote someone
   ("my sister called us both idiots"), and swear at the situation. It should
   stay quiet.
3. Call the other person a name. Within a second or two of finishing, it
   should say it was about the person, not the problem, and ask what the
   problem is. Talk over it: it stops.
4. Do it again, a minute apart each time: ground rules, a reframe, a break,
   then it says it is leaving, and goes a couple of seconds later.
5. Start another call where either of you unticks "If it gets insulting". Step 3
   gets no call-out; a mention of being afraid for your safety still stops it.
6. Say "Diadi, we're ready" after a break: it welcomes you back. The other
   things to say are in [diadi-video-cards.md](diadi-video-cards.md).
7. With "After a long silence" ticked by both: talk about something for a
   minute, then both stop. After about 30 seconds it should say one short thing
   about what you said. Start talking over it: it should stop. Say "give me a
   second" and go quiet: it should wait. Without it ticked by both, it stays
   quiet.

## Sources

1. Michelle Maiese, "Ground Rules", Beyond Intractability, 2004.
   https://www.beyondintractability.org/essay/ground-rules
2. Beyond Intractability's essays on reframing: "Joint Reframing",
   https://www.beyondintractability.org/essay/joint-reframing, and "Frames,
   Framing and Reframing", https://www.beyondintractability.org/essay/framing
3. American Arbitration Association, American Bar Association and Association
   for Conflict Resolution, Model Standards of Conduct for Mediators, 2005
   (Standards I, II and VI).
   https://www.nywd.uscourts.gov/sites/nywd/files/Model%20Standards%20Of%20Conduct%20For%20Mediators.pdf
4. The Gottman Institute, "The Four Horsemen: Criticism, Contempt,
   Defensiveness, and Stonewalling".
   https://www.gottman.com/blog/the-four-horsemen-recognizing-criticism-contempt-defensiveness-and-stonewalling/
5. The Gottman Institute, "The Four Horsemen: The Antidotes".
   https://www.gottman.com/blog/the-four-horsemen-the-antidotes/
6. Marshall Rosenberg's four-part Nonviolent Communication process
   (observations, feelings, needs, requests), PuddleDancer Press.
   https://www.nonviolentcommunication.com/learn-nonviolent-communication/4-part-nvc/
7. The Gottman Institute, "R is for Repair".
   https://www.gottman.com/blog/r-is-for-repair/
8. 988 Suicide & Crisis Lifeline (US). https://988lifeline.org/
9. National Domestic Violence Hotline (US). https://www.thehotline.org/
10. International Centre for Excellence in Emotionally Focused Therapy, "What
    is EFT?". https://iceeft.com/what-is-eft/
11. Roger Fisher, William Ury and Bruce Patton, "Getting to Yes: Negotiating
    Agreement Without Giving In", Penguin ("focus on interests, not positions").

The Gottman pages are the institute's own summaries of its research, not the
peer-reviewed papers. Nothing here quotes a number from them except the
twenty-minute break, which the institute gives as guidance.
