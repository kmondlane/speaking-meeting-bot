# Recording and transcripts of Diadi calls

Kris decided on 2026-12-22: calls stay recorded and transcribed, and everyone
is told, and agrees, before a call.

## What is kept, and where

| What | Where | How long |
|---|---|---|
| Video, sound, transcript (and the transcriber's raw output) | MeetingBaas | Until the call is deleted in Diadi, or MeetingBaas deletes them; see below |
| The call's details and AI summary | Diadi's server | Until the call is deleted in Diadi |
| The sound, while the call runs | Deepgram (speech to text). OpenAI gets text and Cartesia the words Diadi says | Not confirmed: check each account's settings. Diadi opts every call out of Deepgram's Model Improvement Program (`mip_opt_out` in `scripts/meetingbaas.py`) |

Checked on 2026-12-22 by reading the bots in our MeetingBaas account: a call
finished that day had video, sound, a transcript and a raw transcript. A bot
about a year old had its files deleted.

**How long MeetingBaas keeps them isn't confirmed for our account.** Its
[API docs](https://docs.meetingbaas.com/llms/all) and
[pricing](https://www.meetingbaas.com/en/pricing) say it depends on the plan:
3 days (pay as you go), 7 (Pro), 14 (Scale) or 30 (Enterprise), with longer
periods on request. Its [privacy policy](https://www.meetingbaas.com/en/legal/privacy-policy)
says 90 days at most by default. Which applies to us shows in the MeetingBaas
dashboard, so the app gives no number.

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
- **Deleting an account doesn't delete its calls' recordings**, and the Account
  page says so. Deleting each call first does.
- The retries need the row, which is in Diadi's database. If the server is lost
  before its next backup copy, a recording still waiting then is not asked for
  again.

`transcription_enabled` defaults to true in `app/models.py`, and MeetingBaas
records video (`speaker_view`) unless told otherwise.

## How people are told and agree

- **The person who sets up the call** ticks a box and presses Agree on the
  call's page.
- **The partner** ticks a box on the invite to accept. One who accepted before
  Diadi asked is asked on their invite page.
- **The server** refuses to start a call until both have agreed
  (`TalkService.start_talk`), so nothing is recorded before that. The time each
  agreed is kept with the call (`Participant.recording_agreed_at`).
- **Someone who comes straight from the meeting link** hears it in Diadi's
  greeting, and MeetingBaas posts the greeting in the meeting chat. When a new
  name shows up in the meeting later, Diadi says it again and posts it again
  (`core/recording_notice.py`).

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
