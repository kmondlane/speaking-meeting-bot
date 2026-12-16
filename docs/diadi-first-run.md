# First run: bring in your people from WhatsApp

Status: proposal, not built. Decided with Kris on 2026-12-15.

A new account today opens on empty screens. Partners, relationship health
and the WhatsApp chat card all hang off talks, so until a first talk exists
none of them shows up, and the app looks like it does nothing. This page
plans a first run that fills Diadi from the person's own WhatsApp: they pick
the people who matter, Diadi brings in those conversations, and the app
opens already knowing something useful about each of them.

## Decisions

- **Import from WhatsApp, both sides of the conversation, analysed.** Not
  only the person's own messages. (Option 4 of the options weighed on
  2026-12-15; the others were a guided empty state only, invite-only
  partners, and own-side-only analysis.)
- **The person chooses who.** Diadi suggests their most active one-to-one
  chats; nothing is imported for anyone they don't tick.
- **Through the WhatsApp number linked to WAHA.** On Kris's machine that
  is Kris's personal number (see "Risks").

## Risks to settle before building

These follow from the decisions; none of them blocks writing the code, but
each needs an answer before real people use it.

1. **The other person never agreed.** Today Diadi tells a partner it
   "doesn't use the messages to score or profile anyone", and every data
   flow waits for both people. Importing and analysing a chat with someone
   who hasn't joined Diadi breaks that. The design below keeps the analysis
   private to the person who imported it and never shows it to, or about,
   the other person, but the in-app promises have to change to match, and
   in the EU/UK processing someone else's messages needs a lawful basis
   (GDPR Art. 6) and a way for them to object. **Open: legal read before
   launch outside Kris's own use.**
2. **A personal number on WAHA.** WAHA is an unofficial WhatsApp client.
   WhatsApp can ban a number driven this way, and the account goes with it.
   Reading history is quieter than sending, but group creation and messages
   to synced groups would also come from that number, under the person's
   own name. `docs/diadi-whatsapp.md` says to use a number that is only
   Diadi's; that advice stands for anyone but Kris testing.
3. **History is partial.** A newly linked device gets only part of each
   chat's history from WhatsApp (the first check on Kris's link returned
   42 messages for one chat). The import must say how far back it reached
   and offer a chat export (WhatsApp > chat > Export chat, without media)
   to go further. Diadi already accepts exports as talk files
   (`app/diadi_prep_routes.py`).

## What the person sees

1. **Welcome** (first sign-in, or `/hub` with no partners): one screen
   saying what Diadi does with their people and what it keeps private.
   Two choices: "Bring in my people from WhatsApp" or "Start a talk".
2. **Link WhatsApp** if the server's number isn't linked to this person
   yet: the QR step, in the app rather than WAHA's dashboard.
3. **Pick your people.** Diadi lists the most active one-to-one chats from
   the last 90 days: name, picture, how many messages, last message date.
   Groups are left out. Nothing is ticked by default. A cap of 10 to start.
4. **Bringing them in.** A progress line per person: messages read, how far
   back. The person can leave; it carries on.
5. **Partners, filled.** Each chosen person is a partner with:
   - **Your view** (private, only the importer sees it): how often you
     talk, who starts conversations, response times, topics that keep
     coming back, things that look unresolved, tone over time. Each point
     cites the messages it came from.
   - **Relationship health**: stays as it is, a two-person status from
     talks and check-ins (`core/relationship_health.py`), "Too early to
     tell" until they've had talks. Chat analysis does not feed it, because
     it is shown to both people.
   - **Next step**: "Start a talk with {name}" with a goal drafted from
     the unresolved topics, which the person edits.
6. **The other person** finds out only through the person's own actions:
   an invite to a talk, or a WhatsApp chat they opt in to. Neither message
   mentions the imported analysis.

## How it works

- **Partners exist without talks.** Today a partner is derived from talks
  (`_people` and `_partner_id_of` in `app/diadi_routes.py`). Add a
  `partners` table: id, owner account, name, WhatsApp chat id and phone,
  source (`whatsapp_import` or `talk`), created_at. A talk with an
  imported partner links to that row via the existing `partner_id`, so
  the two views join up.
- **Import.** New gateway methods on `WhatsAppGateway`
  (`core/whatsapp_gateway.py`): `list_chats(limit)` over WAHA's
  `GET /api/{session}/chats?sortBy=conversationTimestamp` and
  `chat_messages(chat_id, limit)` over
  `GET /api/{session}/chats/{id}/messages?downloadMedia=false`. Both work
  on the GOWS engine (checked 2026-12-15). Text only; media is noted as
  "[photo]" and not downloaded.
- **Storage.** Imported messages go in a `chat_messages` table keyed by
  partner, encrypted at rest with a server key, and are kept only as long
  as the partner is. Removing a partner deletes their messages and the
  analysis. A "Delete everything you imported" control on the account page.
- **Analysis.** Numbers that need no model (counts, who starts, response
  times, gaps) are computed in code. Topics, unresolved threads and tone
  use the existing OpenAI client in batches, with the prompt forbidding
  diagnoses or labels about the other person ("avoidant", "toxic") and
  asking for observations tied to message ids. Re-run on new messages
  once a day, or when the person opens the partner.
- **Ongoing sync.** WAHA already posts `message` events to
  `/whatsapp/webhook`. Extend the handler so a message in a chat that
  belongs to an imported partner is stored too. Messages from anyone not
  imported are dropped without being stored.
- **The welcome check.** `/hub` asks `/partners`; an empty list and no
  talks shows the welcome instead of the empty dashboard.

## Build order

1. Partners table, partners without talks in `/partners` and
   `/partners/{id}`, and the welcome screen. Useful on its own: people can
   add partners by hand.
2. Gateway `list_chats` and `chat_messages`, the "pick your people" screen,
   and the import with progress. Stand-ins for both calls in
   `e2e/standin_server.py`.
3. Counts-based "Your view" (no model).
4. Model-based topics, unresolved threads, tone, with message citations.
5. Ongoing sync through the webhook, and "Start a talk" with a drafted
   goal.
6. Delete controls, retention, and the updated privacy wording on the
   WhatsApp card, invite page and account page.

Each step adds to the e2e walk in `e2e/run.py`.

## Still open

- Legal read on analysing the other person's messages (Risk 1).
- Whether "Your view" may ever be shared with the partner, for example
  once they join and opt in. Off for now.
- The partner cap (10) and the 90-day window: guesses to try with Kris.
- Encryption key handling on Cloud Run (Secret Manager) versus locally.
