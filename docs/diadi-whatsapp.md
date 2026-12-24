# WhatsApp sync

Diadi can keep a pair's messages between talks in WhatsApp, where people
already write to each other. Each person opts in with their own number;
once both have, Diadi makes a WhatsApp group of the two of them and keeps it
in step with Diadi's follow-ups.

It is off unless `WAHA_URL` is set. Without it nothing changes: the
WhatsApp card is hidden and no WhatsApp call is ever made.

## How it works

- **Consent first.** A "WhatsApp chat" card sits on the talk page, the
  partner page and (once they've accepted) the invite page. Each person types
  their own number with the country code and ticks "Add me to a WhatsApp chat
  with {name} for messages between talks". Diadi never adds or messages
  anyone who hasn't done this themselves.
- **Then each number is confirmed.** The card shows a message with a one-hour
  code, and a button that opens WhatsApp with it written. Sending it to
  Diadi's number shows the number is theirs; until then Diadi doesn't add or
  message it. If it comes from another number than the one typed, that number
  is used, and the one typed isn't kept. The linked phone's own number needs no
  message on its owner's calls. The code shows whose phone it is, not who is
  holding it: whoever has the invite link counts as the invited person.
- **The creator goes first.** The code goes to the linked number, so asking for
  one shows that number. The invited person can join only once the creator has.
- **Changing a number** means Stop syncing, then joining again: Diadi says so in
  the old chat, leaves it, and makes a new one. A number is never swapped in a
  chat that goes on.
- **Owner's calls only.** Everything goes out from the linked phone, so the
  card shows only on calls made by an account in `DIADI_WHATSAPP_OWNERS`.
  Unset, no call has it in production, and every call does in development.
- **Then automatic.** When both numbers are confirmed, Diadi makes the group
  "Diadi: {A} & {B}" with exactly their two numbers (Diadi's own linked number
  is the third member) and posts a welcome that says what syncs. If
  WhatsApp won't add someone (usually their privacy setting for groups),
  Diadi sends that person the group's invite link in a direct message, and
  the card tells them so.
- **One group per pair.** Later talks between the same two people (same
  creator, same partner) use the same group.
- **Diadi to WhatsApp:** notes on follow-ups (with who wrote them), a
  follow-up marked done, a request for the next talk ("{name} would like to
  talk about ..." with a link to answer), and "your summary is ready" with
  each person's link.
- **WhatsApp to Diadi:** text either person writes in the group becomes a
  note in a "WhatsApp chat" thread in the follow-ups of the pair's latest
  talk, which both see and can answer from Diadi. Diadi's own messages,
  anyone else's, media and other chats are ignored, and a message is cut at
  500 characters, like any note.
- **Opting out.** "Stop syncing" deletes that person's number, says so in
  the group and Diadi leaves it. The group stays the pair's own. Deleting a
  talk (or the creator's account, which deletes their talks) does the same
  for both numbers; the partner deleting their account deletes their own.

## Privacy

- A number is kept only for someone who opted in, as digits, and only for
  that pair. It's never logged, never shown to the other person, and the
  person who gave it sees only its last 3 digits.
- Numbers are deleted on opt-out and when any of the pair's talks is
  deleted.
- Messages are for the pair. Diadi never uses them for the health status or
  any scoring, and never sends them to an AI model.
- The webhook (`POST /whatsapp/webhook`) accepts only requests signed with
  `WAHA_WEBHOOK_HMAC_KEY` (WAHA's HMAC-SHA512, header `X-Webhook-Hmac`). With
  no key set it refuses everything.

## Risk: WhatsApp's terms and bans

WAHA is an unofficial client: it drives a normal WhatsApp account the way
WhatsApp Web does. [WhatsApp's Terms of
Service](https://www.whatsapp.com/legal/terms-of-service) forbid "bulk
messaging, auto-messaging, auto-dialing" and accessing the service "through
automated or other means" not authorised by WhatsApp. **The linked number
can be banned at any time, and that number's account goes with it.** Use a
number that is only Diadi's, never anyone's personal one.

Diadi keeps the number's behaviour close to a person's (see WAHA's
[How to avoid blocking](https://waha.devlike.pro/docs/overview/how-to-avoid-blocking/)):

- Groups only ever have the two people who asked, and only after both asked.
- A daily cap on new groups: `WHATSAPP_MAX_NEW_GROUPS_PER_DAY`
  (default 20, over a rolling 24 hours), and five of them for one pair. A group
  WhatsApp was too slow to confirm counts too. Past it, the card says the chat starts soon, and
  Diadi tries again the next time either person opens the page.
- A minimum gap between messages to one group:
  `WHATSAPP_MIN_SECONDS_BETWEEN_MESSAGES` (default 3), and 30 an hour from each person at most.
  This and the five per pair are kept in memory, so they start over with the server.
- Names and notes people typed can't add a line that reads as someone else's, and
  the invited person goes by the name the creator gave them.
- No broadcasts and no messages to anyone who hasn't opted in. The only
  direct message is the invite link to someone who asked to join.

**The compliant alternative** is Meta's WhatsApp Cloud API [Groups
API](https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/).
It needs a WhatsApp Business account with Official Business Account status,
groups have at most 8 participants, and people join only through an invite
link (a business can't add them). Diadi's gateway interface
(`core/whatsapp_gateway.py`) is small enough to add a Cloud API gateway
beside WAHA: "add both people" would become "send each their invite link".

## Run it on your machine

You need Docker (Docker Desktop on Windows or macOS) and a phone with
WhatsApp for the number Diadi will use.

1. In the backend's `.env` (the one from [diadi-setup.md](diadi-setup.md)),
   add these, each a long random value of your own (for example from
   `openssl rand -hex 32`):
   ```
   WAHA_URL=http://localhost:3100
   WAHA_API_KEY=...
   WAHA_WEBHOOK_HMAC_KEY=...
   WAHA_DASHBOARD_PASSWORD=...
   ```
2. Start WAHA from the repo root:
   ```
   docker compose -f docker-compose.waha.yml up -d
   ```
   It listens on http://localhost:3100 (this machine only), uses the GOWS
   engine, and sends message events to the backend on port 7014, signed
   with `WAHA_WEBHOOK_HMAC_KEY`.
3. Link Diadi's number: open http://localhost:3100/dashboard, sign in as
   `admin` with `WAHA_DASHBOARD_PASSWORD`, connect with `WAHA_API_KEY`, open
   the `default` session and scan its QR code from the phone (WhatsApp >
   Settings > Linked devices > Link a device). The session shows `WORKING`
   when it's linked.
4. Start (or restart) the backend so it reads the new settings. Your account
   page now shows WhatsApp as Active.
5. Make a talk, open it, and join the WhatsApp chat with your own number;
   accept as the partner from the invite link in another browser and join
   with a second number, sending each card's message from that phone. The
   group appears on both phones.

To stop: `docker compose -f docker-compose.waha.yml down` (the linked
session is kept in the `waha-sessions` volume; add `-v` to unlink and forget
it).

## In production

WAHA must run somewhere always on, with its `/app/.sessions` folder on disk
that survives restarts (a small VM is the simplest), and reachable by the
backend over HTTPS. Set on the backend: `WAHA_URL` (WAHA's address),
`WAHA_API_KEY` and `WAHA_WEBHOOK_HMAC_KEY` (as secrets), and optionally
`WAHA_SESSION`, `WHATSAPP_MAX_NEW_GROUPS_PER_DAY` and
`WHATSAPP_MIN_SECONDS_BETWEEN_MESSAGES`. On WAHA, set `WHATSAPP_HOOK_URL` to
`https://<backend address>/whatsapp/webhook`,
`WHATSAPP_HOOK_EVENTS=message.any,message.reaction,call.received` (so Diadi hears about messages the owner
writes as well as ones coming in; with plain `message`, the owner's own
messages reach kept chats at the next sweep, see "Live sync" below; without
`call.received`, no calls are kept, see "Calls"; without `message.reaction`, no
new reactions are, see "Reactions") and `WHATSAPP_HOOK_HMAC_KEY` to the same value as `WAHA_WEBHOOK_HMAC_KEY`.
Keep WAHA's dashboard and API off the open internet, or behind its API key
and dashboard password at the very least.

Diadi's production (diadi-486721) runs WAHA on an e2-micro VM `waha` in
us-central1-a with no public address, at `10.128.0.50:3000`. It reaches
WhatsApp through Cloud NAT (`diadi-router`/`diadi-nat`); the backend reaches it
through Direct VPC egress. Its startup script reads `WAHA_API_KEY` and
`WAHA_WEBHOOK_HMAC_KEY` from Secret Manager (service account `waha-vm`) and
keeps the session in `/var/lib/waha/sessions` on the boot disk. Dashboard and
Swagger are off: the owner links the phone from Diadi's account page.

The script pins WAHA to 2026.11.1, by tag and digest, so a reboot starts the
same version instead of whatever is newest:

```
devlikeapro/waha:latest-2026.11.1@sha256:10269d02a020472ca6ed6d58a3a7c3a67cae6a551bb45ebdfe3492077121feaf
```

To upgrade, take the new `latest-<version>` tag and its digest from
[Docker Hub](https://hub.docker.com/r/devlikeapro/waha/tags), change both in
`WAHA_IMAGE` in the VM's `startup-script` metadata, run
`sudo google_metadata_script_runner startup` on the VM, and check that the
session goes back to `WORKING`. The phone stays linked, because the session is
on the boot disk. Update the version here too.

## Settings

| Variable | Where | Default | What it does |
|---|---|---|---|
| `WAHA_URL` | backend | unset (off) | WAHA's address. Unset turns the feature off. |
| `WAHA_API_KEY` | backend and WAHA | none | Sent as `X-Api-Key` on every call to WAHA. |
| `WAHA_WEBHOOK_HMAC_KEY` | backend (WAHA calls it `WHATSAPP_HOOK_HMAC_KEY`) | none | Checks WAHA's signature on each event. Unset: every event is refused. |
| `WAHA_SESSION` | backend | `default` | The WAHA session holding Diadi's number. |
| `WHATSAPP_MAX_NEW_GROUPS_PER_DAY` | backend | 20 | New groups per rolling 24 hours. |
| `WHATSAPP_MIN_SECONDS_BETWEEN_MESSAGES` | backend | 3 | Gap between messages to one group. |
| `DIADI_LIMIT_WHATSAPP` | backend | 10 | Opt-ins per browser per hour. |
| `DIADI_LIVE_SYNC` | backend | on | Chats brought in from the linked phone stay current by themselves. `off` goes back to "Sync again" only. |
| `DIADI_LIVE_SYNC_MINUTES` | backend | 10 | How often Diadi asks the phone which kept chats have something new. |

## Live sync

Chats the owner brought in (docs/diadi-first-run.md) stay current all the
time (`core/live_sync.py`):

- **The webhook.** Each message event for a one-to-one chat Diadi keeps makes
  Diadi read that chat's latest messages from WAHA a few seconds later. The
  event only says which chat changed; its text is not used, so every message
  is kept once, the same way as at import.
- **A sweep**, every `DIADI_LIVE_SYNC_MINUTES`. Diadi asks WAHA for the chat
  list and reads the kept chats whose last message is newer than what it
  holds. This covers a restart, a lost event, and a WAHA set to
  `WHATSAPP_HOOK_EVENTS=message`, which stays silent when the owner writes.
- Only chats that are kept are read. A chat the owner told Diadi to forget
  stays forgotten, words left out stay out, and a chat nobody picked is never
  opened.
- After new messages are kept, Diadi's read of the chat is made again, at
  most once every ten minutes per chat. That is one model call each time, so
  an active chat costs up to six reads an hour while it is active.

Production's WAHA VM has been set to `WHATSAPP_HOOK_EVENTS=message.any` since
2026-12-18. It doesn't send `call.received` or `message.reaction` yet, so no calls
and no new reactions are kept there.

## Photos, voice notes and other files

Diadi counts the files in a kept chat by kind (photo, video, voice note,
sticker, document, other), for each person and each day, and never opens one
(`core/chat_media.py`): chats are read with `downloadMedia=false`. GOWS doesn't
name the kind, so Diadi takes it from which field of WhatsApp's raw message
(`_data.Message`) the file is in; nothing else in there is looked at or kept. A
chat export without media names the kind on an iPhone; an Android one says only
"<Media omitted>", which counts as "other".

A file is a message like any other, so it already counts in the health status
and in the size of a day on Home's graph; a day also says how many there were.
The AI is told only that a message was an "[attachment]", never the kind. A
caption is text, as before.

## Reactions

Who reacted to which message, with which emoji and when, for both people
(`core/chat_reactions.py`). One per person and message, as on WhatsApp: a
changed one replaces the last, and one taken back is no longer shown or
counted. The emoji is encrypted like a message, nothing about reactions goes to
the AI, and forgetting the chat or removing the person removes them.

- **As they happen**: only from the webhook event `message.reaction`. WAHA leaves
  reactions out of its list of a chat's messages and doesn't send them as
  `message.any`, so one missed while the event isn't sent is lost.
- **From before**: when a phone is linked, WhatsApp sends its history, and GOWS
  2026.11.1 keeps each message's raw record (`_data.SourceWebMsg.reactions`).
  Diadi reads the reactions the message had at that moment from there. This is
  from WAHA's source; it isn't in its documentation.
- Between linking the phone and turning the event on, there is a gap.

In the health status a reaction is contact: it can end a silence, and it answers
the message it is on. It is never warmth, tension or writing. On Home's graph a
day says how many there were; a day with nothing else gets the smallest leaf.

A chat brought in before this is read in full once more by the sweep, three chats
at a time, to count its files and find its old reactions. No AI call is made.

## Calls

When someone whose chat Diadi keeps calls the linked phone on WhatsApp, the
time of the call, and whether it was video, goes on their Journey for the
owner alone (`core/whatsapp_calls.py`). Group calls and calls from anyone else
are ignored. `DIADI_LIVE_SYNC=off` turns this off too, and forgetting the chat
or removing the person removes the calls.

What WAHA 2026.11.1 with GOWS can and can't tell Diadi, from its source:

- A call coming in: yes, `call.received`, once per call.
- A call the owner makes: no event.
- Earlier calls: no, there is no call history in its API.
- Whether it was answered, and for how long: not reliably. `call.accepted`
  exists, but WAHA drops the notice that a call was answered or declined on
  another device, which is the usual case here. `call.rejected` covers both a
  declined call and one that ended. Diadi uses neither.

[devlikeapro/waha#2366](https://github.com/devlikeapro/waha/issues/2366) asks
for a calls API. Calls the owner makes can be added if it comes.

## Where it lives

- `core/whatsapp_gateway.py`: the `WhatsAppGateway` interface,
  `WahaGateway` (WAHA's HTTP API) and `FakeWhatsAppGateway` (tests), number
  handling and the webhook signature check.
- `app/services/whatsapp_service.py`: opt-in and out, making the group, and
  the sync both ways. `app/whatsapp_routes.py`: the routes.
- `web/src/components/partners/whatsapp-chat.tsx`: the card; the thread is in
  `follow-ups.tsx`.
- Tests: `tests/test_whatsapp.py`, and the browser run in `e2e/run.py` against
  a stand-in WAHA in `e2e/standin_server.py`.

WAHA's API pages this follows: [groups](https://waha.devlike.pro/docs/how-to/groups/),
[sending](https://waha.devlike.pro/docs/how-to/send-messages/),
[sessions](https://waha.devlike.pro/docs/how-to/sessions/),
[contacts and LIDs](https://waha.devlike.pro/docs/how-to/contacts/),
[events and HMAC](https://waha.devlike.pro/docs/how-to/events/),
[configuration](https://waha.devlike.pro/docs/how-to/config/).
