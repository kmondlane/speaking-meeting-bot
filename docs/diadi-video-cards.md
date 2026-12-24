# Cards on the facilitator's video, and what to say to them

When an intervention fires, its card shows on the facilitator's own video, where
both people are looking. Nobody can press a button on a video, so each card
shows words to say. The rest of the time the tile is the facilitator's picture.

The code: `core/stage.py` (which card, and what a request does),
`core/voice_commands.py` (what counts as a request), `scripts/diadi_commands.py`
(the bot listening for one), `app/stage_routes.py` and `app/stage/page.html`
(the tile). When and why each intervention fires is in
[diadi-facilitation.md](diadi-facilitation.md).

![Every card at 320x180](images/facilitator-cards/tiles-320x180.png)

[The same at 240x135](images/facilitator-cards/tiles-240x135.png). To draw them
again, full size included:

```bash
python scripts/render_stage_cards.py OUT_DIR --picture FACILITATOR_PICTURE
```

## How the video works

MeetingBaas can use a web page as a bot's camera ("output media" [1]). We host
the page (`/stage`), so a card appears as soon as the server sends it.

| | Google Meet | Microsoft Teams | Zoom |
|---|---|---|---|
| Cards on the video | Yes | Yes | No: MeetingBaas refuses a page there [1] |
| Requests by voice | Yes | Yes | Yes, answered by voice and on the live page |

- **The page is also the facilitator's voice.** MeetingBaas doesn't accept a
  page together with a picture or an audio stream in [1], so the voice goes to
  the page and is played there. What the bot hears is unchanged.
- **It is off unless `DIADI_VIDEO_CARDS=on`.** Staging has it on, production
  doesn't. Nobody has heard the voice through the page in a real call yet; do
  that on staging before turning it on in production.
- It needs `BASE_URL` to be a public https address. If MeetingBaas refuses the
  page, the bot joins with the still picture instead.
- The page's address holds a token made for one call. It stops working when the
  call ends.
- **Cost.** MeetingBaas's pricing page lists no charge for a page as the
  camera [2]. Leaving out the audio stream in may save its 0.10 token an hour;
  check the first invoice.
- **Delay.** Cards took about 60 ms from server to screen in a local test. The
  voice is held for 120 ms on the page to cover uneven arrival, on top of the
  network and MeetingBaas's own encoding, which only a real call can measure.

## What may be on the tile

Both people see it. Cards are built only from the fixed wording in
`core/stage.py` and whole minutes left. Names, percentages, tension, the goal
and anything said are never put on one, even when the intervention carries
them. `tests/test_stage.py` checks this.

## What people can say

Every request needs the name: "Diadi", what speech-to-text makes of it
("Dyadi"), the name the call shows, or "facilitator". The whole sentence has to
be the name and the request, with polite words allowed ("Diadi, can we take a
break please?", "Got it, Diadi"). "She said Diadi, take a break", "Diadi, we're
not ready" and "I need a break" do nothing. Anything else said to Diadi is
answered by it as before.

| Say | Also | When | What happens | Who |
|---|---|---|---|---|
| Diadi, take a break | let's take a breath, we need a short break, pause | Any time | The facilitator and the timer pause | Either |
| Diadi, stop facilitating | be quiet, stop, leave us to it | Any time | The same pause, shown as "Facilitator paused" | Either |
| Diadi, end the call | finish the meeting, hang up | Any time, breaks too | It asks first | Either |
| Diadi, yes, end it | yes, end the call, go ahead | After that question, for 30 seconds | The call ends after a goodbye | Either |
| Diadi, keep going | no, never mind, don't end it | After that question | The call carries on | Either |
| Diadi, I'm ready | we're ready, we're back, resume | On a break or paused; the "Time for a break" card | The facilitator comes back once both have said it | **Both** |
| Diadi, got it | okay, understood, thank you | Opening, making room, time check, call-out, ground rules, reframe, break and safety cards | The card closes | Either |
| Diadi, skip | not now, no thanks, never mind | The same cards, and back to the goal, quiet moment, who'll go first | The card closes | Either |
| Diadi, we're okay | we're fine, no thanks | Rising tension | The card closes | Either |
| Diadi, refocus | back to the goal, get us back on track | Back to the goal | It asks where to pick the goal up | Either |
| Diadi, continue | carry on, we're just thinking | A quiet moment | The card closes | Either |
| Diadi, I'll start | let me go first | Who'll go first (not shown in calls today) | The card closes | Either |

Each is confirmed aloud and on the card.

- Coming back takes both because the facilitator only returns with both
  people's agreement (PRD 7.6), as on the live page. If it can't tell who
  spoke, it says so. Two people sharing one device show as one person in the
  meeting, so they need the live page to come back.
- Someone in the meeting who isn't one of the two is ignored.
- During a pause the bot still listens for its name, only to come back or end
  the call. It doesn't referee then.
- The bot sends the server the request and who made it, never the words.

The buttons on the live page work as before. Closing a card there takes it off
the video, and answering by voice closes it there. "Let's take a breath" and
"Let's take a break", on the live page or the invited person's page, pause Diadi
and put up the break card, as asking aloud does. Coming back takes both people.

## Trying it in a real call (staging)

1. Start a Google Meet call. The tile shows the facilitator's picture and you
   hear the greeting. Note how long it takes to answer when called by name.
2. Say "Diadi, take a break", then each say "Diadi, I'm ready".
3. Say "I told her Diadi should take a break". Nothing should happen.
4. Say "Diadi, end the call", then "Diadi, keep going".
5. Repeat on Teams. On Zoom, check the still picture and the voice answers.

## Sources

1. MeetingBaas, "Output media".
   https://docs.meetingbaas.com/api-v2/meeting-agents/output-media (read
   2026-12-22)
2. MeetingBaas pricing. https://www.meetingbaas.com/en/pricing (read 2026-12-22)
