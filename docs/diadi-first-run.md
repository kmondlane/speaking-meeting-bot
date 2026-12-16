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

## Things to keep in mind

1. **The other person's messages are analysed, privately.** Kris's view:
   mail tools analyse other people's messages all the time (Gmail sorts,
   summarises and suggests replies to mail from people who never signed
   up), and this is the same: the analysis serves the person who owns the
   inbox and is never shown to the other person. The in-app wording that
   says Diadi "doesn't use the messages to score or profile anyone" (the
   WhatsApp card on the talk, partner and invite pages) has to change to
   say what does happen. A privacy notice in the app covers the rest; a
   legal read is worth having before others use it.
2. **A personal number on WAHA.** Kris links his own number and will send
   very few messages and never bulk ones, which keeps it close to normal
   use. Reading history is quiet. The groups and synced messages Diadi
   sends go out from that number under Kris's name, so they should read as
   his. `docs/diadi-whatsapp.md` still advises a Diadi-only number for
   anyone running Diadi for other people.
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

## Where it goes: the Diadi screens

Two sets of designs exist. The newer Stitch export
(`stitch_diadi_home_hub.zip`, January 2026; the app has matched it since
PR 9) has only the home hub, session setup and facilitator calibration
screens: no partner, account or integrations screens. Those exist only in
the older set in `docs/Diadi screens` (December 2025, described in
`docs/DIADI_SCREENS_DOCUMENTATION.md`). Until newer partner and account
designs exist, the plan takes **what each screen shows** from the older
set and **how it looks** from the Stitch export: Noto Serif and Manrope,
sage green on cream, large rounded cards, the four-tab bottom bar.

What each older screen needs, against what the app has today:

| Screen (folder, file) | Shows | Today | To build |
| --- | --- | --- | --- |
| Management HQ (user profile, `192703`, `225714`) | Personal & billing, **Integrations** cards ("Active" / "Link"), AI assistants | `/account`: email, name, one line "WhatsApp: linked" | Integrations card for WhatsApp: Link (QR in the app, from WAHA's `/api/{session}/auth/qr`), Active, and "Bring in my people" |
| Partner Perspective, desktop (partner profiles, `225626`) | Photo, role ("Co-founder partner"), **Dyad health**, **Active goal** card, **AI next step recommendations** (two cards), **Journey history**, "Start talk with David" | `/partners/[id]`: name, health status and reasons, WhatsApp card, talks list | Photo (WhatsApp picture), relationship context, active goal, two recommendations from the chat analysis and talks, journey history that includes imported chat milestones, header "Start talk with {name}" |
| Partner profile, mobile (`232118`, `232021`) | Photo header, **AI dyad summary** quote, **Shared artifacts**, **AI recommendation: Propose goal** with "Adopt this goal", journey history | same page, stacked | AI dyad summary (from the analysis), shared artifacts (talk files and summaries), goal proposal that pre-fills a new talk |
| Partner actions (`1815105`) | Invite, edit context, remove partner | none | Menu on the partner page; "remove" deletes the imported messages and analysis |
| Goal evolution (`204653`) | AI suggested goal, adopt, or type one | none | Same component as the mobile goal proposal |
| Hub (hub, `013921`, `013934`) | "Talk." session card, artifact library, recent sessions | `/hub` matches the Stitch export (PR 9) | First-run welcome in place of the empty hub; partners' suggested talks on the hub |

**Dyad health.** The screens show a percentage ("92%").
`docs/diadi-relationship-health.md` chose a status (Steady, Needs care,
Strained) instead, on purpose. Matching the screens means either a number
again or the status drawn in the same bar. **Open: Kris to choose.**

The chat analysis feeds the AI dyad summary, the next step
recommendations and the goal proposal. It is shown only to the person who
imported the chat.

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

- Dyad health as a percentage, as the screens show, or the current status.
- Legal read on analysing the other person's messages, before others use it.
- Whether "Your view" may ever be shared with the partner, for example
  once they join and opt in. Off for now.
- The partner cap (10) and the 90-day window: guesses to try with Kris.
- Encryption key handling on Cloud Run (Secret Manager) versus locally.
