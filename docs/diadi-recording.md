# Recording and transcripts of Diadi calls

Kris decided on 2026-12-22: calls stay recorded and transcribed, and everyone
is told, and agrees, before a call.

## What is recorded is chosen when the call is set up

Kris decided on 2026-12-23. The setup screen has one row, "What's kept":
**Transcript only** (default), **Sound and transcript**, or **Picture, sound and
transcript**, for **7**, **30** (default) or **90 days**, or **until I delete
it**. It is stored on the call (`Talk.recording`), and the creator can change it
on call prep until the call starts.

A call with no `recording` was set up before there was a choice. It behaves and
reads as before, and nothing below about copying or automatic deletion touches
it.

| Choice | MeetingBaas is told | Bot's name in the meeting |
|---|---|---|
| Transcript only | `audio_only` (a transcript needs the sound) | Diadi (transcribing) |
| Sound and transcript | `audio_only` | Diadi (recording) |
| Picture, sound and transcript | `speaker_view` | Diadi (recording) |

The public `/bots` API sends `speaker_view`, as before. "Diadi" still calls on
the facilitator under either name.

## What is kept, and where

| What | Where | How long |
|---|---|---|
| Transcript only: the sound and MeetingBaas's transcript | MeetingBaas | Until Diadi's copy is stored and reads back, then asked to be deleted (about 5 minutes later). Limits below |
| Sound or picture chosen: the recording and transcript | MeetingBaas | Until the chosen days are up, or the call or the creator's account is deleted in Diadi. MeetingBaas may delete sooner; see below |
| Diadi's copy of the transcript (speaker names and words), encrypted with `DIADI_CHAT_KEY` | Diadi's database, so also its backup copy | Until the chosen days are up, or the call or the creator's account is deleted |
| Calls set up before the choice: video, sound, transcript | MeetingBaas | Until the call, or on production the creator's account, is deleted in Diadi, or MeetingBaas deletes them |
| The call's details, summary and follow-ups; what each agreed to. The summary is encrypted with `DIADI_CHAT_KEY` | Diadi's database | Until the call is deleted in Diadi. The transcript's deletion date doesn't delete them |
| The sound, while the call runs | Deepgram (speech to text). OpenAI gets text and Cartesia the words Diadi says | Not confirmed: check each account's settings. Diadi opts every call out of Deepgram's Model Improvement Program (`mip_opt_out` in `scripts/meetingbaas.py`) |

Days are counted from when Diadi was sent to the call.

Both people read the transcript on the call's page afterwards
(`GET /talks/{id}/transcript`, the same check as the summary), with the date it
will be deleted. The people who run Diadi can open it. There is no player for
the sound or picture: they can only be had from MeetingBaas.

## The summary from the transcript (`core/call_summary.py`)

Kris approved on 2026-12-23 sending the transcript to OpenAI after a call, for
the summary both people see, as long as both are told first.

- **Only when both agreed before the call was recorded** to wording that says so
  and names the company in use: 2 for OpenAI, 3 for Amazon
  (`recording_choice.covers_summary`, [diadi-gemma.md](diadi-gemma.md)). That is noted on the call's
  row when Diadi is sent; agreeing later doesn't count, and the stored version
  of each agreement is checked again before sending. Everyone who had agreed to
  wording 1 for a call not yet started is asked again.
- **Never when a third person spoke**: they never agreed to it, so facts only.
- **Never after a safety concern** the referee heard: facts only, without saying
  why. The model is also asked, and if it says someone may not be safe, its
  answer is thrown away. A concern heard just before a pause is still noted.
  Lines first spoken during a pause are never checked by the referee, so for
  those only the model's own answer stands between them and a summary.
- **Not sent** when fewer than 40 words were said by the two of them, or when
  the transcript hasn't arrived within an hour. Diadi's own lines are left out.
- **"Don't use our names"**: the two people's names, as the call and the meeting
  have them, become Person A and Person B before sending, with or without
  accents. A name that is also an everyday word (Will, May) is taken out only
  where it has a capital, so one transcribed in lower case stays. A nickname
  neither has is not caught, nor anyone else's name.
- **Only what was said is listed**: each agreement and action comes with a quote,
  and one whose quote isn't in the transcript is dropped (case and spacing
  aside; three words at least). The quotes aren't kept. The summary's own two or
  three sentences aren't checked this way, so both are told AI wrote it and it
  can be wrong.
- Either person can remove an agreement or action it listed
  (`DELETE /talks/{id}/follow-ups/{item}`): it goes from the list and the recap
  for both. Its notes and done mark go too, and the page asks first. A list
  emptied this way, or by the quote check, is not counted as a call that ended
  without an agreement, and agreements either person wrote down are counted.
  The summary's sentences can't be edited.
- Older summaries written without hearing the call (`TalkSummary.unheard`)
  don't appear on the invite page. The recap labels them "Written without
  hearing the call", and their agreements and action items aren't counted.
- Claimed before the model is asked, tried 3 times, then left as facts. Until
  then the recap says it is being written. The WhatsApp "summary is ready"
  message goes once, after that is settled.
- A transcript longer than 48,000 characters loses its middle.

Stored summaries are encrypted; ones from before are read as they are and aren't
rewritten. Agreements copied to the follow-ups are kept with the call's other
details, which are not encrypted. A server running older code can't read an
encrypted summary.

### Copying and deleting (`core/kept_transcripts.py`)

A row in `call_recordings` is written when the bot is sent. A loop looks at it
again, ever less often (the webhook for the end of the call wakes it, but isn't
needed), and survives restarts.

- The signed address comes from `GET /v2/bots/{bot_id}`. It is fetched over
  https only, without redirects, up to 20 MB, with a timeout, and never logged.
- **Transcript only, nothing to copy** (nobody spoke, or transcription
  failed): MeetingBaas is asked to delete after **24 hours**.
- **Transcript only, copying keeps failing** (MeetingBaas out of reach, a file
  Diadi can't read, a lost key): asked after **7 days**, without a copy,
  because people were promised the sound isn't kept.
- Both limits also need **5 tries** made once the call is a day old: a server
  that slept through the time hasn't tried, and MeetingBaas may hold the only
  copy. "Nothing to copy" needs that answer 5 times, 10 minutes apart.
- Deletion goes through `core/recording_deletion.py`, which asks until
  MeetingBaas confirms.
- **Without `DIADI_CHAT_KEY`** no choice is offered: the row is hidden on the
  setup screen and calls are recorded as before. Nothing is ever stored in
  plain text.
- On Cloud Run the loop only runs while the backend has CPU. If the service
  isn't set to keep CPU allocated, these steps may wait for the next request.
  Not checked.

### Staging never deletes production's recordings

Staging shares production's MeetingBaas account and `DIADI_CHAT_KEY`, and its
database is a copy of production's. Each row says which deployment made it
(`made_by`: `DIADI_DEPLOYMENT`, else Cloud Run's `K_SERVICE`, which differs
between the two services). Only that deployment copies the transcript or asks
MeetingBaas to delete anything on its own. Another one only drops its own copy
when the days are up. Renaming a Cloud Run service would orphan its rows: set
`DIADI_DEPLOYMENT` to the old name first.

The same goes for deleting a call or an account by hand (see
[above](#deleting-a-call-deletes-its-recording)).

### Not confirmed until a real call

- Whether `audio_only` works with the camera page (`output_media`,
  `DIADI_VIDEO_CARDS`), which is also how Diadi's voice gets into the meeting
  there. `openapi-v2.json` doesn't describe `output_media` at all. If it
  silently drops the page, Diadi would be mute: try a "Transcript only" call
  with cards on before relying on it. The spec states no conflict between
  `audio_only` and audio streaming.
- The shape of the transcript file. The spec describes
  `{"result": {"utterances": [{"speaker", "text"}]}}`; the signed file hasn't
  been seen. The reader looks a level up or down too, and treats anything else
  as a failed copy.
- That `delete-data` accepts an `audio_only` bot and that the transcriber's
  copy goes with it.

Checked on 2026-12-22 by reading the bots in our MeetingBaas account: a call
finished that day had video, sound, a transcript and a raw transcript. A bot
about a year old had its files deleted.

**How long MeetingBaas keeps files isn't confirmed for our account.** Its
[API docs](https://docs.meetingbaas.com/llms/all) and
[pricing](https://www.meetingbaas.com/en/pricing) say it depends on the plan:
3 days (pay as you go), 7 (Pro), 14 (Scale) or 30 (Enterprise), with longer
periods on request. Its [privacy policy](https://www.meetingbaas.com/en/legal/privacy-policy)
says 90 days at most by default. Which applies to us shows in the MeetingBaas
dashboard. So a chosen 30 or 90 days, or "until I delete it", may be longer
than MeetingBaas keeps the recording, and the app says it may delete sooner.

## Deleting a call deletes its recording

When the person who set up a call deletes it in Diadi, Diadi asks MeetingBaas
to delete the video, sound and transcript for good, with the transcription
service's copy (`DELETE /v2/bots/{bot_id}/delete-data?delete_from_provider=true`,
`core/recording_deletion.py`). The partner can't delete the call.

- **Only the deployment that made a recording asks for it to be deleted.** A
  copy of the database can run elsewhere with the same MeetingBaas key, as
  staging does. When a call starts, Diadi writes down which deployment made its
  bot (`DIADI_DEPLOYMENT`, else Cloud Run's service name, else the host name).
  Elsewhere, deleting the call still deletes it in Diadi, nothing is asked or
  kept waiting, and the person is told. A recording with no maker written down
  (a call from before this, or a failed write) is asked for only with
  `DIADI_DELETE_OLD_RECORDINGS=on`, which only the production deploy sets.
  Renaming a deployment leaves its earlier recordings unasked; set
  `DIADI_DEPLOYMENT` to the old name to keep them.
- MeetingBaas refuses while the call is still being transcribed (409), and can
  be out of reach. The call is deleted in Diadi anyway. Diadi keeps the bot's
  id, who asked (session and account id), when and which deployment may ask,
  and nothing about the call,
  and asks again: after 2 minutes, then less often, up to every 6 hours, until
  MeetingBaas confirms. Then the row goes.
- Until then Home and Settings tell the person who deleted it that the
  recording hasn't been deleted yet.
- If MeetingBaas says it has no such bot (404), Diadi doesn't call that
  deleted: the server's key may be for another account. It says it can't
  confirm it, and keeps asking.
- Deleting a call also drops Diadi's copy of its transcript.
- The retries need the row, which is in Diadi's database. If the server is lost
  before its next backup copy, a recording still waiting then is not asked for
  again.

## Deleting an account deletes its calls' recordings

Deleting an account asks the same for every call that person **started**, never
for one they were only invited to. The request only writes the bot ids down,
with no account or session, before the calls are deleted; the loop above then
asks MeetingBaas, starting about 2 minutes later, until it confirms. Nobody is
left to tell, so a recording MeetingBaas keeps refusing or can't find is asked
for with nothing on screen.

It can't be undone, and staging holds a copy of production's database with the
same MeetingBaas key, so (`kept_transcripts.recordings_of`):

| The call | Asked for |
|---|---|
| Has its maker written down | Only by the deployment that made it |
| Has no maker written down (an older call) | Only with `DIADI_DELETE_OLD_RECORDINGS=on`, which production's deploy sets. Off by default; never set it on staging or on any copy of the database |

The Account page says this before the person confirms, with how many of their
calls it won't ask for (`GET /auth/me/recordings`), and that MeetingBaas keeps
those until it deletes them on its own schedule.

`transcription_enabled` defaults to true in `app/models.py`, and MeetingBaas
records video (`speaker_view`) unless told otherwise.

## How people are told and agree

- **What they read** states the choice: what is kept, for how long, where, and
  who processes it (`core/recording_choice.py`; change what a sentence means
  and bump `WORDING`).
- **The person who sets up the call** ticks a box and presses Agree on the
  call's page.
- **The partner** ticks a box on the invite to accept. One who accepted before
  Diadi asked is asked on their invite page.
- **Each agreement is for one choice and wording**
  (`Participant.recording_agreed_to`, e.g. `transcript:30:1`). Changing either
  asks both again.
- **The server** refuses to start a call until both have agreed
  (`TalkService.start_talk`), so nothing is recorded before that. The time each
  agreed is kept with the call (`Participant.recording_agreed_at`).
- **Copying the meeting link** adds a line saying Diadi will be there and what
  is recorded, and the hint says to let Diadi in only when everyone there
  knows.
- **The bot's name** in the meeting says whether it records or transcribes.
- **Someone who comes straight from the meeting link** hears it in Diadi's
  greeting, which matches the choice, and MeetingBaas posts it in the meeting
  chat: the greeting, the notice and how to call on Diadi, without the ground
  rules and the first question, to stay within the 500 characters its spec
  allows. When a new name shows up in the meeting later, Diadi says the notice
  again and posts it again (`core/recording_notice.py`). A call set up before
  there was a choice posts all that is said, as before.

## What this doesn't cover

- Someone who comes straight from the meeting link is told, but isn't asked to
  agree first. Recording starts when Diadi joins, a few seconds before its
  greeting. Staying isn't recorded as agreement.
- A late joiner is noticed from the list MeetingBaas sends. It hasn't been
  tried in a real call whether that list has people who haven't spoken yet; if
  not, they are told once they speak.
- Two people with the same name in the meeting look like one.
- While Diadi is paused the late notice is only posted in the chat, and a
  meeting can have its chat turned off.
- Pausing Diadi doesn't pause the recording.
