# Recording and transcripts of Diadi calls

Kris decided on 2026-12-22: calls stay recorded and transcribed, and everyone
is told, and agrees, before a call.

## What is kept, and where

| What | Where | How long |
|---|---|---|
| Video, sound, transcript (and the transcriber's raw output) | MeetingBaas | Until MeetingBaas deletes them; see below |
| The call's details and AI summary | Diadi's server | Until the call is deleted in Diadi |
| The sound, while the call runs | Deepgram (speech to text). OpenAI gets text and Cartesia the words Diadi says | Not confirmed: check each account's settings |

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

Deleting a call or an account in Diadi doesn't delete anything at MeetingBaas.
MeetingBaas has a call for that (`DELETE /v2/bots/{bot_id}/delete-data`, with
`delete_transcription=true` for the transcriber's copy); Diadi doesn't use it.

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
