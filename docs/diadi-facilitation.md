# How Diadi facilitates and referees a call

What the facilitator says in a live call, when, and why. The code is in
`core/referee.py` (wording and the model's question), `core/intervention_engine.py`
(when), `scripts/diadi_conduct.py` (the bot's check of each line) and
`core/talk_store.py` (delivery).

Diadi is a facilitator. It is not a therapist, a mediator with a licence or a
crisis service, and no line it speaks says otherwise.

On Google Meet and Teams each card also shows on the facilitator's video, and
people answer it by voice: [diadi-video-cards.md](diadi-video-cards.md).

## The setting

Chosen for each call, on the Facilitator step of the new-call wizard
(`FacilitatorConfig.activity`):

| | Lead from the start (default) | Stay in the background |
|---|---|---|
| Greeting | Greets, says the call is recorded, sets the ground rules, asks the invited person what they want from the call | Greets, says the call is recorded, says how to call on it |
| Opening round | After the first answer and a pause, asks the other person, then hands over | None |
| One-sided talk | Spoken at 65/35 for 3 minutes | On screen at 65/35 for 3 minutes, spoken at 70/30 for 5 |
| 5 minutes left, drifting from the goal | Spoken | On screen |
| Hostile remark, safety concern, sustained tension | Spoken | Spoken |

In both, it never answers every turn: it speaks when called by name ("Diadi"),
or when one of the rules below says so.

## Rules that hold in both settings

- **A hostile remark gets a call-out as soon as that person finishes.** No
  start-up wait and no cooldown from other prompts.
- **It never cuts in mid-sentence.** A line is held on the bot until nobody
  has been speaking for a moment (`FacilitationGate.say(wait=True)`), and is
  dropped if no pause comes within 45 seconds.
- **Both people get the same steps.** The steps are counted for the call, not
  for a person, and the wording is the same whoever spoke.
- **It does not react to** jokes and teasing both people are in on, quoted or
  reported speech, swearing aimed at nobody, insults about people who are not
  in the call, or a heated but fair point.
- **It does not take over.** Call-outs are two or three sentences. A second
  flagged line inside 20 seconds is the same outburst. Prompts that are not
  urgent are spoken at most once every 90 seconds; otherwise they are shown.
- **Safety first.** A mention of violence, abuse, fear for one's safety or
  self-harm stops the mediating for the rest of the call.

## The interventions and the frame behind each

| Intervention | When | Spoken / shown | Frame |
|---|---|---|---|
| Ground rules at the start | Lead: in the greeting | Spoken | Mediator practice: behavioural ground rules are agreed early, such as talking one at a time and treating each other with respect [1] |
| Each person's aim, in turn | Lead: opening round | Spoken, shown | Mediation opens by asking each side for its view of the problem [2]; equal turns are part of impartiality [3] |
| Call-out (step 1) | First hostile remark | Spoken, shown | Gottman: contempt is mockery, sarcasm, ridicule and name-calling; criticism attacks the person where a complaint is about a specific issue [4]. So the line names what was done, not what the person is. Ground rule "no put-downs" [1] |
| Ground rules reminder (step 2) | Second hostile remark | Spoken, shown | Ground rules exist to be pointed back to [1]. "Starting with 'I'" is Gottman's antidote to criticism: complain without blame, with a gentle start-up and "I" statements [5] |
| Reframe (step 3) | Third | Spoken, shown | Reframing keeps the point and changes how it is put [2]. The form is Nonviolent Communication's feelings and needs [6]: "it sounds like you ..." then asking the person to say it in their own words |
| Break (step 4) | Fourth | Spoken, shown with Pause | Gottman: once someone is flooded, talking on doesn't work; take a break and self-soothe, and the break should last at least twenty minutes [5]. So the line also says it is fine to stop for today |
| Ending the call (step 5) | Fifth | Spoken, shown, then the call ends | Model Standards of Conduct for Mediators, VI.C: when participant conduct jeopardises the process, take appropriate steps including postponing, withdrawing from or terminating it [3] |
| Safety response | Violence, abuse, fear for safety or self-harm is mentioned | Spoken, shown with numbers to call | Model Standards VI.B: on learning of domestic abuse or violence, take appropriate steps including postponing, withdrawing from or terminating the mediation [3]. Resources: 988 Lifeline [8], National Domestic Violence Hotline [9] |
| Tension, offer of a pause | Tension stays high for 30 seconds | Spoken, shown | Gottman's four horsemen as cues, and self-soothing as the antidote to flooding [4][5] |
| Making room | One person has most of the talk time | Shown, then spoken | Impartiality and each person's free choice in the process [3] |
| Back to the goal | Off the agreed goal for 2 minutes | Lead: spoken. Background: shown | The agenda both people set is theirs to keep or change (self-determination) [3] |
| Time check | 5, 2 and 1 minutes left | 5: spoken when it leads. Others shown | Process ground rules [1] |
| A quiet moment | 15 seconds of silence, if switched on | Shown | None claimed; a plain prompt |

Emotionally focused work shapes the wording more than any single line: EFT
treats the pattern between two people as the problem, not either person [10].
That is why the ending line says it is "about how this call has gone, not
about who either of you is", and why no line labels a person.

### What this does not do

- The twenty-minute break is Gottman's guidance for couples; Diadi cannot hold
  anyone to it and a 30-minute call cannot contain it. It asks for a break and
  offers to stop.
- A repair attempt, "any statement or action ... that prevents negativity from
  escalating out of control" [7], is not yet recognised, so
  the facilitator can't yet protect one from its own prompts. The engine has a
  `repair_in_progress` blocker with nothing setting it.
- The safety line is the same for every kind of concern and gives US numbers.
  Speaking about abuse in front of the person accused can itself be a risk;
  family mediators screen for this in private before a session, which Diadi
  does not do.
- The model's reading of tone is fallible. See the test results below.

## How a remark is judged

Each finished line goes to the talk's own language model with up to five lines
before it, the speakers shown as A and B so no name is sent
(`core/referee.py` `PROMPT`). The model answers `insult`, `contempt`, `threat`,
`safety`, `tease` or `none`, and must quote the words that make it so; a flag
whose quoted words are not in the judged line is dropped. `tease` and `none`
do nothing.

The server receives only the kind and the speaker's name in the meeting. The
words stay on the bot for about 90 seconds and are never logged. The phrase
used in a reframe also stays on the bot, which drops it into the line the
server sends.

If the model can't be asked, only plain name-calling ("you're such an idiot")
is caught, by a narrow pattern that skips reported speech.

## Testing

Unit tests, no model: `pytest tests/test_referee.py`.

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

In a real call (staging, never production while testing):

1. Start a call with "Lead from the start". After the greeting it should set
   the ground rules and ask the invited person what they want from the call;
   after they answer and pause, it asks the other person, then hands over.
2. Say something friendly and teasing ("you'd burn the salad"), quote someone
   ("my sister called us both idiots"), and swear at the situation. It should
   stay quiet.
3. Call the other person a name. Within a second or two of finishing, it
   should say what was done, that the other person deserves respect, and ask
   you to try again.
4. Do it again, a minute apart each time: ground rules, a reframe, a break,
   then it ends the call about 20 seconds after saying so.
5. Start another call with "Stay in the background". No opening round; step 3
   still happens in the first minute.
6. Say "Diadi, we're ready" after a break: it welcomes you back. The other
   things to say are in [diadi-video-cards.md](diadi-video-cards.md).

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

The Gottman pages are the institute's own summaries of its research, not the
peer-reviewed papers. Nothing here quotes a number from them except the
twenty-minute break, which the institute gives as guidance.
