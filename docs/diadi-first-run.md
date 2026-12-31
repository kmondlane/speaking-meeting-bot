# First run: bring in your people from WhatsApp

Status: proposal; step 1 in progress. Decided with Kris on 2026-12-15.
Screen table updated to the December 2026 Stitch export the same day.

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
   inbox and is never shown to the other person. The WhatsApp card on the
   call, partner and invite pages now claims only that messages in the
   shared chat aren't used for your status. Whether the invited person is
   told about the analysis is still open; a privacy notice and a legal
   read are worth having before others use it.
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
   Groups are left out. Nothing is ticked by default. No cap on how many
   (changed 2026-12-18; it was 10).
4. **Bringing them in.** A progress line per person: messages read, how far
   back, then Diadi's read of the chat, which starts by itself the moment
   the chat is in (since 2026-12-18; it used to wait until the person
   opened that partner). The person can leave; it carries on.
5. **Partners, filled.** Each chosen person is a partner with:
   - **Your view** (private, only the importer sees it): how often you
     talk, who starts conversations, response times, topics that keep
     coming back, things that look unresolved, tone over time. Each point
     cites the messages it came from.
   - **Relationship health**: a two-person measure from talks and
     check-ins (`core/relationship_health.py`), "Too early to tell" until
     they've had talks. Chat analysis does not feed it, because it is
     shown to both people. It reads as a status word, not a percentage
     (see "Dyad health" below).
   - **Next step**: "Start a talk with {name}" with a goal drafted from
     the unresolved topics, which the person edits.
6. **The other person** finds out only through the person's own actions:
   an invite to a talk, or a WhatsApp chat they opt in to. Neither message
   mentions the imported analysis.

## Where it goes: the Diadi screens

Three sets of designs exist. The newest is the source of truth.

- **Stitch export, December 2026** (`stitch_diadi_home_hub (1).zip`, 70
  screens; checked 2026-12-15). Despite the folder names, most of the
  WhatsApp flow sits in the `partner_profile_david_*` folders: connect,
  pick chats, sync settings, import progress, add a partner by hand, the
  integrations hub, and the partner profile itself.
- **Partner profile, December 2026** (`stitch_diadi_home_hub (2).zip`,
  one screen). The newest partner profile; it replaces
  `partner_profile_david_20` as the target for that page.
- Stitch export, January 2026 (`stitch_diadi_home_hub.zip`): home hub,
  session setup, calibration. The app has matched it since PR 9; the
  December export repeats those screens.
- `docs/Diadi screens`, December 2025 (described in
  `docs/DIADI_SCREENS_DOCUMENTATION.md`). Used only where the newest set
  has nothing: the active goal, the AI dyad summary and the goal proposal.

Look throughout: Noto Serif and Manrope, sage green on cream, large rounded
cards, a green gradient "hero" card with a round white arrow button, and a
four-tab bottom bar (home, people, calendar, profile; the app has home,
partners, new talk, account).

### What each screen needs, against the app today

Folder names are in the December 2026 zip unless marked.

| Need | Screen | Shows | Today | To build |
| --- | --- | --- | --- | --- |
| Welcome for a new account | **None.** Closest: `partner_profile_david_10` (Integrations, first run) and `onboarding_link_partner_history` ("Step 3 of 5" of an onboarding whose other steps aren't in the zip) | `_10`: serif headline "Enhance Your Relationships with Connected Context", a line of explanation, a green hero card "Start Connecting Your Accounts" with an arrow | `/hub` with no talks shows a generic "Welcome to Diadi" empty state | A welcome built from `_10`'s layout, until Stitch has one: headline, what Diadi does with your people and what stays private, hero card "Bring in my people from WhatsApp", a quieter "Start a talk" and "Add someone by hand" |
| Integrations on the account page | `integration_settings`, `partner_profile_david_4` | "Add Integration" hero card, then "Connected Services": WhatsApp (Active, account, "Manage Sync"), Gmail (paused, "Reconnect"), Calendar (Syncing) | `/account`: one line, "WhatsApp: linked" | An Integrations section on `/account` with the WhatsApp row only: Link / Active, the linked number, "Manage" and "Bring in my people". Gmail and Calendar are out of scope |
| Settings list | `user_hq_profile_2` | Account, Personal Info, Security, Data & Privacy, **Manage Integrations**, Data Export, AI Preferences, Sign Out | `/account` is one page | Not now. The account page keeps its sections; Integrations is one of them |
| Connect WhatsApp | `partner_profile_david_6` | "Authorize WhatsApp", "Connect Phone Number", "Or manually upload a chat export", a "Secure access" note | none (linking happens in WAHA's dashboard) | This card, with "Connect Phone Number" opening the QR step |
| QR code | **None.** | – | – | A QR panel in the same card style: the code from WAHA's `/api/{session}/auth/qr`, refreshed while it waits, the three steps on the phone (Settings, Linked devices, Link a device), then a "linked" state like `partner_profile_david_12` / `_16` ("Successfully Linked", what was found, "Go to Integrations") |
| Pick your people | `partner_profile_david_3` ("Select Threads"), `_17` ("Select WhatsApp History") | Search, "Select All", "12 recent", one row per chat with tick, name, last message, time, and a Shared/Private switch; `_17` adds the connected number, manual import and message counts ("2,431 messages • Last active 12m ago"); "Confirm Import" | none | `_17`'s layout with our rules: one-to-one chats only (the designs include groups), **nothing ticked** (the designs tick most rows), **no "Select All"**, a count ("3 picked", no cap), message count and last active per row. No Shared/Private switch: everything imported is private to you, so each row says "Only you" |
| Import progress | `partner_profile_david_14` ("Syncing your history"), `_9` ("Grounded your history...") | A ring with a percentage, three steps with ticks, "Pause Analysis" | none | `_14`'s ring and steps, with real steps: reading messages per person (and how far back WhatsApp gave), counting, analysing. "Pause" only if the import can resume; otherwise "Keep going in the background" |
| Manage WhatsApp sync | `partner_profile_david_5` | Read/write permissions, filters for sensitive categories, keyword blacklist, sender exclusions, manual import, recent contacts with Shared/Private | none | Later, and smaller: who you've brought in, add or remove people, manual import (chat export), delete what was imported. Category filters and blacklists are not planned |
| Add someone by hand | `partner_profile_david_15`, `_13` | Step 1: "Who are we supporting?", photo upload, name. Step 2: "Relationship Context", free text and tags (Life Partner, Co-Parent, Family, Professional, Friend) | Partners exist only through talks | Both steps; step 3 would be `onboarding_link_partner_history` (link sources for this person), which can wait for the import |
| Partner profile | **`stitch_diadi_home_hub (2).zip`** (newest). Earlier versions: `partner_profile_david_20`, `_22`, `_23`, `_24`, `_26` | Photo in a health ring, **"85% Healthy"**, name, "Connected"; **AI Insight** card with a next step and "Start Session"; **Artifacts** with a "+" button, search, **All / Shared / Private** filters, **Documents / Media / Audio / Links** tabs, a lock and "Only You" on private items; **Contact**: latest WhatsApp, Email, Calendar, and **Diadi Sessions** as a contact entry with an insight line ("Weekly Reflection — David felt heard regarding finances") | `/partners/[id]`: name, health status and reasons, Remember toggle, WhatsApp card, talks list | Restyle to the newest screen: WhatsApp picture, the health status word in the ring (decided below), AI insight with "Start talk with {name}", artifacts from talk files and summaries with Shared / Private ("Only You" for private prep files and notes), Contact with the latest WhatsApp message and a Diadi Sessions entry whose line comes from the latest talk summary. Email and Calendar are out of scope |
| Shared files | `partner_profile_david_11` | Files per person, Shared / Private, "Visible to both" | Talk files, per talk | Later: a per-partner view of talk files |
| Health over time | `partner_profile_david_21` | "85% Healthy", a six-month line, monthly shifts as percentages ("+5%", "-2%") | none | Later; depends on the dyad health decision |
| AI next steps | `partner_profile_david_25` ("AI Growth Path") | A focus for the week, two recommendations with a benefit and "Start Exercise" | none | Two recommendations from the analysis and talks, each opening a talk |
| Journey / history | `partner_profile_david_27` | One timeline of WhatsApp, talks, email and calendar, newest first | Talks list | Timeline of talks plus imported-chat milestones (first message, busiest weeks, long gaps) |
| Active goal, AI dyad summary, goal proposal | **Not in the newest set.** December 2025: `225626` (active goal), `232118` / `232021` (dyad summary quote, "Propose goal", "Adopt this goal"), `204653` (goal evolution) | – | none | Take what they show from the December 2025 set, styled like `_20`'s AI insight card. Goals in the newest set live on a Goals hub (`diadi_home_hub_3`, `_4`, `_6`, `_7`), not on the partner |
| Hub | `diadi_home_hub_2` | "Talk.", greeting, start card, upcoming, artifacts | Matches (PR 9) | Unchanged, except the welcome replaces the empty hub |

### Dyad health: the newest designs still show a number

Yes. "85% Healthy" in the ring on every partner profile (`_20`, `_22`–`_24`,
`_26`, and the newest one in `stitch_diadi_home_hub (2).zip`), "85% Healthy" with monthly shifts like "+5%" and "-2%" on the
health trend (`_21`), "+12% Emotional Safety" on goals (`diadi_home_hub_6`),
and "Your conflict resolution score with David rose by 14%" and "8/10" on
the user profile (`user_hq_profile_1`). The one place without a number is
the conversations list (`session_setup_identity_5`), which tags people
"Repair Needed" or "Ready to Connect".
`docs/diadi-relationship-health.md` chose a status on purpose. **Decided
(Kris, 2026-12-15): the status word (Steady, Needs care, Strained, Too
early to tell) drawn in the design's ring**, not a percentage. The trend
screen (`_21`) and goal deltas follow the same rule when they're built.

### Design copy that doesn't match what Diadi does

These lines can't ship as drawn, because they would be untrue:

- "Your messages are never stored on our servers" (`_6`, `_4`): Diadi
  stores imported messages on its server, encrypted at rest.
- "End-to-end encrypted", "Encrypted locally on device" (`_6`, `_14`,
  `_5`, `_7`): it isn't; the server can read what it analyses.
- "Diadi uses read-only access" (`_6`): Diadi also sends messages from the
  linked number (the WhatsApp chat for a pair).
- "We only analyze patterns, not personal content"
  (`onboarding_link_partner_history`): the analysis reads message content.
- "Visible to AI only" (`_17`): the analysis is visible to you.

Replace with what happens: "Diadi keeps the messages of the people you
bring in, encrypted on its server, and analyses them for you. Only you see
the analysis. It also keeps when they call you on WhatsApp. Remove someone and
Diadi deletes all of it."

The chat analysis feeds the AI insight, the next steps, the dyad summary
and the goal proposal. It is shown only to the person who imported the chat.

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
  talks shows the welcome instead of the empty dashboard. Its main card is
  WhatsApp only for an account that may link it; for anyone else it is
  "Add someone". Adding someone by hand offers their chat export straight
  away, and an exported chat shows when it was added and how far it goes.

## Build order

Confirmed with Kris on 2026-12-15. The welcome and the QR step, which have
no design, are built in the same style as the screens named. Each step adds to the e2e walk in `e2e/run.py`.

1. **Partners without talks, and the welcome.** A `partners` table; hand-
   added partners in `/partners` and `/partners/{id}`; "Add someone"
   (`partner_profile_david_15`, `_13`); a talk can pick an existing
   partner; the welcome in place of the empty hub (built from `_10`).
2. **Link WhatsApp from the account page.** Integrations section
   (`integration_settings`), the connect card (`_6`), the QR panel (no
   design), the linked state (`_12`). Gateway calls for status and QR.
   *Built 2026-12-16.* The WAHA session is one number for the whole
   deployment, so whoever scans the code owns it: only accounts listed in
   `DIADI_WHATSAPP_OWNERS` (emails) can start linking or see the code.
   When that's unset, any signed-in account can outside production, and
   none can in production. Others see nothing of the link, only "Manage
   sync" while Diadi keeps chats for them. Once
   the owner clicks Done on the linked card, a linked number shows as one
   "Active" row like `integration_settings`, above "Delete your account". Left
   out for now: `_6`'s "Or manually upload a chat export" (the fallback
   for short history, step 3) and unlinking from Diadi (unlink from the
   phone's Linked devices).
3. **Pick your people and import.** Gateway `list_chats` and
   `chat_messages`, the picker (`_17` with our rules), the import with
   progress (`_14`), encrypted `chat_messages` storage. Stand-ins in
   `e2e/standin_server.py`. Built as `/partners/import` and
   `/partners/import/progress` (`core/chat_store.py`). Picture and message
   count per chat, and the 90-day window, wait for the gateway to give them
   cheaply; the list shows the 30 most recent one-to-one chats instead.
4. **Partner profile to `_20`.** Photo, health ring, Contact with the
   latest WhatsApp message, artifacts, sessions; counts-based "your view"
   (no model). Needs the dyad health decision.
5. **Analysis.** AI insight, two next steps (`_25`), dyad summary, a
   proposed goal you can adopt, journey history (`_27`); each point cites
   the messages it came from. "Start talk with {name}" with the goal filled
   in.
   *Built 2026-12-17* (`core/chat_analysis.py`): one model call per read,
   kept encrypted under a fingerprint of what it read, read again when the
   chat changes (at most every ten minutes). Points citing a message that
   isn't there, or giving a score, are dropped; so are points whose
   messages are later deleted. Counts (messages, who starts, usual reply
   time) are computed without the model. The journey shows the health
   status after each linked talk, in words. `DIADI_CHAT_ANALYSIS=off`
   switches the read off on its own.
   *Pre-filled, 2026-12-18:* the same read also guesses how the two are
   related (one cited sentence and at most one tag from the list on the
   add-a-person page) and fills it in where the person wrote nothing. The
   partner page says it was filled in from the chat, with "Looks right" and
   "Edit"; once saved it is theirs and Diadi never guesses again. A guess
   is never handed back to the model as the person's own description, and
   forgetting the chat removes a guess nobody checked. Setting up a call
   starts with that relationship and the proposed goal filled in, saying
   where each came from; the goal is the one thing here the other person
   will see, and the screen says so.
6. **Keep it current, and let people take it back.** Ongoing sync through
   the webhook; remove a partner, delete everything imported, retention,
   and the privacy wording on the WhatsApp card, invite page, account page
   and the screens above.

## Still open

- Legal read on analysing the other person's messages, before others use it.
- Whether "your view" may ever be shared with the partner, for example
  once they join and opt in. Off for now.
- The history window. The partner cap is gone (**Kris, 2026-12-18: "Don't
  limit the number of people that can be synced up with to 10"**): any
  number of people, read three chats at a time (`READS_AT_ONCE` in
  `core/chat_store.py`), from the 100 most recent one-to-one chats.
  **Default for the window, picked 2026-12-16; change freely:**
  messages from the last 90 days (as far back as WhatsApp gives a
  newly linked device, which is often less).
- Encryption key. **Default, picked 2026-12-16; change freely:** each
  imported message's text is encrypted with AES-256-GCM (Python's
  `cryptography`) under a key in `DIADI_MESSAGES_KEY` (32 random bytes,
  base64). Locally it lives in the backend's `.env`; on Cloud Run it's a
  Secret Manager secret given to the service as that variable, like the
  other API keys. Each row records which key it was written with, so a
  new key can take over while `DIADI_MESSAGES_KEY_OLD` still reads older
  rows. With no key set, the import refuses to start rather than store
  text in the clear. A lost key means imported messages can't be read
  and have to be imported again; nothing else is affected. The database
  backups hold only the encrypted text.

## Home is about people (2026-12-18)

Since 2026-12-21 this is the People page; Home shows what is coming up
(docs/DIADI_PRD.md, 5.2 and 7.1).

Kris: "Talks should be not centered as part of the experience as much as
relationship health." The hub's headline was "Talk." with a large "Start a
New Talk" card, and the people you added disappeared from it as soon as you
had one talk.

Home now leads with **Your people**, laid out after the Stitch
"Conversations" list (`session_setup_identity_5`): one card per person with
the pair's status in words, what is known (first tag, last talk, last kept
message), the insight line from Diadi's read of your chat with a lock and
"Only you see this.", and one next thing to do
(read new notes, talk about the read's first next step, plan a first talk,
or see how you two are doing). Pairs that are strained or need care come
first. While a chat is being read the card says so and fills in by itself.
Talks sit to the side: the live or ready talk, a quiet dashed "Start a new
talk" card, and the three most recent talks.

`GET /chats/glances` feeds the insight lines. It only decrypts reads Diadi
already kept; it never asks the model and never opens the messages. The
chat line is private to the importer and stays apart from the pair's
status, which still comes only from talks and check-ins.

## Chats stay current (2026-12-18)

Kris: "Live sync should be going all the time."

A chat that was brought in used to be as old as its last "Sync again". Now
Diadi keeps it current by itself: WAHA's webhook says when a kept chat has a
new message, and every ten minutes Diadi asks the phone what changed, in
case an event was missed (`core/live_sync.py`; docs/diadi-whatsapp.md,
"Live sync"). New messages from either person arrive within seconds to a few
minutes, and Diadi's read is made again at most once every ten minutes per
chat.

- The person's page and the history page say "Live". "Sync again" is still
  there for reading the whole chat again.
- Forgetting a chat stops it: a forgotten chat is not read again. Words left
  out are still left out.
- `DIADI_LIVE_SYNC=off` turns it off.
- This reads the other person's new messages as they arrive, not only at the
  moment of import. The open legal question (above) covers this too, with
  more weight: the reading is now continuous.

## Diadi suggests what to write (2026-12-18)

Kris: "Change the rule so you can do async private coaching. Then
everything that follows from that should be added in."

The PRD's "no private coaching to one party" is replaced (PRD, section
2.1): Diadi may help one person show up better, and may not help one
person win. What follows from that is built:

- **The read suggests messages.** Along with the insight, Diadi's read of a
  kept chat returns up to three messages to send next: a reply to
  something left open, thanks, follow-through, reaching out, mending a
  tense moment, or asking to talk. Each has a reason that says what was
  written and when, the messages it rests on, and a draft in the person's
  own voice.
- **The person's page leads with "Next with Dana"**: the first suggestion,
  with "Write it" and "Call instead".
- **Home's action is the message** when there is one ("Reply to Dana"),
  and people with something to answer come first.
- **The Write screen** (`/write`): pick someone; switch on one or more of
  the topics Diadi found, or say what you want to say, and get a draft; say
  what to change in it; check how a message might land; then copy it or open
  WhatsApp with it written. Works for people
  added by hand too, from the person's own words alone.
- **Diadi never sends.** WhatsApp opens at your chat with them, with the
  text written, and you press send. Their number is in that one link (Kris,
  2026-12-21), only for the person who brought the chat in. When Diadi
  doesn't know the number, WhatsApp opens with the text and you pick the chat.

The limits, in the prompt and again in code:

- Nothing is suggested from fewer than six messages, or when nothing is
  open.
- A "reply" needs a message from the other person that the reader hasn't
  written after.
- When the last exchange is an argument, only mending and asking to talk
  are suggested; when someone asks for a draft about a disagreement, the
  draft asks for a time to talk and the screen offers a call.
- When a chat or a request shows someone at risk, nothing is drafted and
  the screen says where to turn instead.
- Once the person has written (live sync sees it), the read's suggestions
  are put away until the next read. Diadi says only "you've written", not
  that a message worked.
- "Not this" asks why in one tap. "Not Diadi's business" stops suggestions
  for that person.

Switches: `DIADI_MESSAGE_DRAFTS=off` turns suggested messages off and keeps
the rest of the read; `DIADI_CHAT_ANALYSIS=off` and `DIADI_CHAT_IMPORT=off`
turn them off with everything else. Drafting from your own words and the
tone check still work without a chat.

The legal question is unchanged and heavier here: a draft uses the other
person's messages more directly than a summary does.

## Add a Partner finds people on WhatsApp (2026-12-18)

Kris: start by typing the name, fill in the rest, and pick from people who
haven't been synced yet. On `/partners/new`, for this Diadi's WhatsApp owner:

- Under the name is a list, "Not in Diadi yet": recent one-to-one chats,
  then saved contacts (`GET /whatsapp/contacts`). Typing searches it, and
  names people already in apart, with a link to their page.
- The list loads 10 at a time (Kris, 2026-12-21). Tick people one by one,
  everyone loaded so far, or everyone, loaded or not (while searching: every
  match), and untick anyone. Ticks stay while you search and load more.
- With one person ticked, their WhatsApp picture shows
  (`POST /whatsapp/picture`). No message is read until "Bring in ...".
- With several ticked, all are brought in at once and the progress page
  (`/partners/import/progress`) follows them. There's no step 2: Diadi's read
  fills in each bond on their page.
- With one, that starts the same import as the picker, and step 2 fills in the bond
  and a tag from Diadi's read of the chat. What the person types is never
  replaced. With too little to go on, the fields stay empty and say why.
- Leaving step 2 keeps the person: they're in once their chat is coming in.
- There is no cap on people (as above). Requests are limited to 120 an hour,
  since people are also added one at a time.
- WhatsApp may name one person by their number and by a private id. Diadi
  asks the gateway which belong together, so nobody is added twice.
- Clearing what Diadi filled in and pressing Done clears it for good.

A contact counts only when the phone has a name saved for them. The gateway
(GOWS) doesn't say who is a saved contact, so one whose saved name is exactly
the name they gave themselves is left out of contacts; they still show once
there's a recent chat.
