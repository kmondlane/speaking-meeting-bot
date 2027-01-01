# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Speaking Meeting Bot is an AI-powered meeting agent system that enables voice-interactive bots to join Google Meet, Microsoft Teams, and Zoom meetings. The system combines:
- **Pipecat** - AI framework for real-time voice conversations
- **MeetingBaas** - Meeting platform integration API
- **OpenAI** - Language models: one for the live call (`utils/llm_config.py`), one for all other reading and writing (`utils/text_model.py`, `docs/diadi-text-model.md`)
- **Cartesia** - Text-to-speech synthesis
- **Deepgram/Gladia** - Speech-to-text transcription
- **FastAPI** - REST API and WebSocket server

The project also includes a **Diadi** talk system for facilitated conversations with consent workflows, talk lifecycle management, and call summaries. "Talks" are the Diadi concept for facilitated conversations (previously called "sessions"). The word "session" is now reserved for user/browser sessions.

Browser sessions, signed in or not, are `diadi_session` httpOnly cookies backed by SQLite (`core/sessions.py`, `docs/diadi-sign-in.md`). Signed in, the cookie is a secret and the database keeps only its hash; without an account the cookie is the row's id, which talks are linked to via `owner_session_id`. Never put a cookie's value or a session's id in a log or an answer, and look a cookie up only with `sessions.find()`: it applies the limits.

The **web/** folder contains a Next.js frontend for the Diadi talk management UI.

## Quick Start for AI Agents

When asked to "start the codebase", "run the codebase", or similar, start ALL THREE services:

```bash
# 1. Cloudflare tunnel (exposes backend for MeetingBaas bot callbacks)
cloudflared tunnel --url http://localhost:7014

# 2. Update BASE_URL in .env with the tunnel URL from step 1
#    (can be done before or after starting the backend — the backend
#    re-reads .env on each request, so no restart needed)

# 3. Backend (FastAPI) - from project root
./.venv/Scripts/python.exe -m uvicorn app:app --reload --host 0.0.0.0 --port 7014

# 4. Frontend (Next.js) - from web/ folder
cd web && npm run dev
```

**URLs after startup:**
- Backend API: http://localhost:7014
- Backend Docs: http://localhost:7014/docs
- Frontend UI: http://localhost:3000 (or 3001/3002 if port is taken)
- Tunnel: https://<random>.trycloudflare.com → localhost:7014

**Why the tunnel matters:** MeetingBaas bots connect back to your server via WebSocket using `BASE_URL`. Without a live tunnel, bots join the meeting but can't stream audio — they sit silent. If the bot joins but doesn't speak, check that `BASE_URL` in `.env` points to a live tunnel. The backend re-reads `.env` on each request, so updating `BASE_URL` takes effect immediately without a restart.

## Common Commands

```bash
# Install dependencies
poetry install

# Compile Protocol Buffers (required after proto changes)
poetry run python -m grpc_tools.protoc --proto_path=./protobufs --python_out=./protobufs frames.proto

# Run the server (standard mode)
poetry run uvicorn app:app --reload --host 0.0.0.0 --port 7014

# Expose backend via Cloudflare tunnel (preferred for local dev)
cloudflared tunnel --url http://localhost:7014
# Then update BASE_URL in .env with the printed tunnel URL

# Run in local dev mode with ngrok auto-configuration (fallback)
poetry run python app/main.py --local-dev --port 7014

# Format code
ruff format .

# Lint code
ruff check .

# Run tests
pytest tests/ -v

# Run a single test file
pytest tests/test_talk_integration.py -v

# Quick local dev setup (Windows PowerShell)
.\scripts\dev_up.ps1    # Starts ngrok, updates BASE_URL, launches server

# Frontend (Next.js) - run from web/ folder
cd web
npm install            # Install frontend dependencies
npm run dev            # Start dev server (http://localhost:3000)
npm run build          # Build for production
npm run lint           # Run ESLint
npm run type-check     # TypeScript type checking (tsc --noEmit)
```

## Architecture

### Middleware Stack

Middleware uses `add_middleware()` in LIFO order — last added = outermost = runs first:
```
Request → CORSMiddleware → AnonymousSessionMiddleware → ApiKeyMiddleware → Route
```
- **CORSMiddleware** (outermost): Handles preflight OPTIONS, sets CORS headers. Requires explicit origins (not `"*"`) because `credentials: 'include'` sends cookies.
- **AnonymousSessionMiddleware** (`app/middleware.py`): Sets/reads `diadi_session` cookie, creates DB session for new visitors, and says `X-Diadi-Signed-Out` once when a sign-in has ended. Skips OPTIONS, WebSocket upgrades, and `/health` paths.
- **ApiKeyMiddleware** (`app/main.py`): Requires `x-meeting-baas-api-key` header for `/bots/*` and `/personas/*` routes. Skips `/talks/*` (cookie-auth) and OPTIONS.

All three must pass OPTIONS through untouched — otherwise CORS preflight fails.

### Backend

```
FastAPI Server (app/main.py:7014)
├── HTTP Routes (app/routes.py)
│   ├── POST /bots - Create bot and join meeting
│   ├── DELETE /bots/{bot_id} - Remove bot from meeting
│   ├── POST /personas/generate-image - Generate AI avatar
│   └── Talk Routes (Diadi)
│       ├── POST /talks - Create facilitated talk
│       ├── GET /talks - List talks (filtered by user session)
│       ├── POST /talks/{id}/consent - Record partner consent
│       ├── PUT /talks/{id}/recording - Change what's kept (before the start)
│       ├── PUT /talks/{id}/step-in - Change when Diadi may step in (before the start)
│       ├── GET /talks/{id}/transcript - The kept transcript, for both people
│       ├── POST /talks/{id}/start - Start talk
│       ├── POST /talks/{id}/pause - Pause (kill switch)
│       ├── POST /talks/{id}/resume - Resume talk
│       ├── POST /talks/{id}/end - End talk
│       └── GET /talks/{id}/summary - Get AI summary
├── WebSocket Routes (app/websockets.py)
│   ├── /ws/{client_id} - MeetingBaas audio streaming
│   ├── /pipecat/{client_id} - Pipecat service connection
│   └── /talks/{id}/events - Real-time talk events (SSE-style)
├── Middleware (app/middleware.py)
│   └── AnonymousSessionMiddleware - Cookie-based user sessions
├── Shared helpers (app/diadi_access.py)
│   └── me, role_for, limit, people, ... - who is asking and who they talk
│       with. Feature route modules import these at the top; don't import
│       underscore helpers from app/diadi_routes.py (kept only as aliases)
├── Keep in mind (app/notes_routes.py, core/partner_notes.py)
│   └── your own encrypted notes and links about a partner, never read by the
│       model; what the chat shows comes with the read (core/chat_analysis.py,
│       "getting_on", "keep_in_mind" and "dates").
│       core/keep_rules.py: no health facts, and only dates a message gives
├── Names you change (PUT /partners/{id}/name, app/diadi_access.py)
│   └── yours alone: partners.name, with the earlier name in name_before, and
│       no import writes over it. Never saved into a call (the invited person
│       reads that); put your name on the copy you return with
│       as_you_call_them / your_name_for
├── Coming up (app/coming_up_routes.py, core/coming_up.py)
│   └── one private list across everyone: dates, planned calls, drifting (against
│       the pair's own rhythm, never a fixed number of days), open threads and
│       new insights. The web page orders it, by the reader's own calendar
│       ("Waiting for you" is only replies and call requests; insights have their
│       own section). It is on Home (/hub), under the graph once there are days
│       to show and above it until then; /coming-up and /events redirect there.
│       A message of theirs asking something about today ("tonight at 8?") is
│       "For today", first on Home at once, without waiting your usual reply
│       time or being the last message, until you answer or the day ends in
│       your zone (coming_up._for_today, moments.today_ends)
├── Holidays (app/occasion_routes.py, core/occasions.py, core/greetings.py)
│   └── around Christmas and New Year, a banner on Home under the graph opens
│       /occasions/{id}: who you wished well, who wished you and waits, and a
│       message to each. A greeting in a kept chat ticks itself, by its words
│       and without the model; others are marked by hand (occasion_marks). To
│       add a holiday, add it to OCCASIONS. Never guess what someone
│       celebrates: the page's own greeting, and the reader changes it. Write
│       asks for one message from the kept chat (core/holiday_messages.py):
│       it names something real between the two or it isn't shown
├── Weekly note (app/weekly_note_routes.py, core/weekly_note.py)
│   └── opt-in per account in Settings, Mondays: counts by kind and a link to
│       Home, never a name, message or status; muted and at-risk people left
│       out. Sends only with DIADI_REMINDERS=on, never set on staging (a copy
│       of production's accounts). docs/diadi-deploy.md, "The weekly note"
├── Home's graph (app/activity_routes.py, core/activity.py, GET /activity)
│   └── messages and calls per day for the past 90 days, across everyone, in
│       the reader's time zone. Counts only what is kept; at-risk people are left
│       out. With days to show it sits above Coming up as a small strip that
│       opens to the full graph (ActivityGraph small); with none it comes after
│       the list and says how days get there. A leaf's colour is the average
│       status of the people you were in touch with that day, by core/health.py:as_of (the same rules, from what
│       had happened by then; no model call); its size is how much. Drawn by web/src/components/activity/ in the wreath's palette.
│       The leaves bend as the cursor or a finger goes through them (breeze.ts):
│       one rule for every leaf, whatever its status, and it stops by itself.
│       People's wreaths move the same way (partners/ring-breeze.ts, same numbers).
│       See both with made-up people: node e2e/sample_home.mjs [many|few|one|none]
├── "This doesn't look right" (app/notes_routes.py, core/chat_analysis.py)
│   └── a reason citing messages stops counting; the status word and other
│       reasons are only noted; a marked insight goes everywhere. Never where
│       someone may be at risk, and no mark may touch that handling: once a
│       read says so it stands, whatever later reads say, until the owner clears
│       it (chat_analysis.clear_at_risk, "Clear this: nobody is at risk")
├── Someone may not be safe (docs/diadi-health-model.md, "When someone may not be safe")
│   └── no status, nudge or suggested message, and first of all on Home and
│       People as "Needs a look". The card is only in GET /coming-up: never put it
│       in coming_up_items' list, which the weekly email and Write use. The messages
│       behind it (chat_analysis._raised) are for that person's own page alone: whole,
│       also about health, the one place core/keep_rules.py doesn't hold. Keep them
│       in raised_quotes, out of quotes, and never in a log
├── Statuses stay current (core/people_changes.py, GET /people/changes)
│   └── a cheap mark of what statuses rest on; web/src/hooks/use-people-changes.ts
│       polls it from the dashboard layout and refetches partners, glances,
│       analysis, journey, coming-up, activity and goals together when it
│       moves. Never reads a chat
├── Goals on a person's page (web/src/components/goals/proposals.tsx PartnerGoals)
│   └── always under the lead card, never folded, with "Add goal": kept goals
│       (private until brought into a call), goals in a planned call, Diadi's
│       suggestion, and the growth path folded under them (a step whose goal is
│       already shown is left out). e2e/run.py checks it; don't make it
│       conditional on having a goal
├── A person's page (web/src/app/(dashboard)/partners/[id]/page.tsx)
│   └── header, status and why, the one next thing, goals; everything else is
│       folded (web/src/components/ui/fold.tsx, native details) with a short line
│       from what is already loaded. #journey and #talks open their fold, and
│       unread notes or a failed sync open theirs: don't fold away what needs
│       attention
├── One bar for "enough" (core/health.py:enough_to_say, 12 messages on 3 days)
│   └── below it no status from the chat, and the read's insight, focus,
│       summary, next steps, goal, moments and relationship guess are held back
│       on the way out (core/chat_analysis.py:_held_back). The chat is still
│       read: only that notices someone at risk. message_times counts each
│       message once
├── Older summaries (TalkSummary.unheard, app/diadi_models.py)
│   └── written without hearing the call: labelled so, kept as they are, and
│       an item nobody has acted on counts nowhere (app/diadi_access.py:
│       unheard_follow_ups), and only one added by hand or marked done counts
│       as agreed (counts_as_agreed). Check it wherever a summary or a
│       follow-up is counted
├── Personal suggestions (core/personal.py)
│   └── suggested messages, drafts and goals must name something from the chat,
│       in the owner's own voice there; otherwise Diadi says there isn't enough.
│       Every draft goes out through personal.as_written(): emoji, dashes,
│       capitals and exclamation marks as they type them to that person.
│       core/slang.py tells "that set was sick" from illness in words to send;
│       measure a change to it on tests/data/slang.json, where nothing real may
│       slip by. What is kept in mind stays with core/keep_rules.py alone
├── What a message may say (core/claims.py, core/figures.py, core/mending.py)
│   └── nothing said to be done, no day, time, number, name or place that the
│       chat or the owner's request doesn't give, in seven languages. A gap
│       ("[day]") where one will do, else the model is asked once more with
│       the reason, else it is dropped. Every message to send goes through
│       mending.hold(); measure a change to the lists on
│       tests/data/true_messages*.json, good messages stopped included. Write
│       holds a message back until its gaps are filled (web/src/lib/gaps.ts)
├── The reader's own message (core/own_words.py)
│   └── Help me word it, on Write and on a holiday's page: a message they have
│       written comes back first with only its mistakes put right, worked out on
│       their text word by word, so a model can't drop or add a line. Others must
│       keep every feeling and nearly every point (left_out), and what they say
│       in it needs nothing in the chat to show it (mending.vouched). Notes about
│       what to say go the older way. The suggestions they started from go along
│       by id (Started): what it is about, never wording. Topics switched on
│       (web/src/components/write/topics.tsx) go the same way: every draft takes
│       up all of them, and one to mend or to ask to talk goes by itself. "Change
│       it" (message_drafts.change) edits the message the way they say: what they
│       say is for Diadi, never in the message and never kept
├── Said to the person (core/to_you.py)
│   └── the prompts call them "the reader", which never shows: every text about
│       someone goes through said(), new and kept, and a message to send that has
│       the word is dropped. "[WRITE] More options" in the log says how many the
│       model gave and why any were held back, without a word of theirs
├── A suggestion's moment (core/moments.py)
│   └── every suggested message, idea and draft is shown only while its moment
│       lasts ("tonight", "tomorrow", a weekday, the model's "until"), by the
│       reader's days (the web app sends X-Diadi-Time-Zone). One put away
│       starts a new read of a quiet chat. Its sources open onto the stretch of
│       conversation around it, both sides ("around"), hidden text kept out
├── The text model (utils/text_model.py, docs/diadi-text-model.md)
│   └── every model call outside a live call goes through ask(): one setting for
│       the model, its address and key. Never make a client elsewhere, never
│       fall back to another model, and read "safety" only with at_risk(): left out is a failure, not a no
│       At Amazon (utils/bedrock.py) nothing is sent until the project says it keeps nothing,
│       and a second model is asked core/safety_question.py: don't change a word untested.
│       Only what is about someone in DIADI_GEMMA_PEOPLE goes there: wrap whatever asks
│       about a person in text_model.about(partner_id), and put nothing from anyone
│       else's chat in it (tests/test_gemma_for_chosen_people.py)
├── What you change in a draft (core/draft_changes.py, components/write/changes.tsx)
│   └── only for someone in DIADI_GEMMA_PEOPLE: the message as Diadi wrote it beside
│       what left the box. Encrypted, the person's alone, never in a prompt
├── Call summary (app/services/summary_service.py)
│   └── Diadi keeps no words from a call, so there is no model call and no
│       agreements, action items or invented balance: it states who, the goal
│       and, only when both were heard, how long from the first words
│       (`fallback` true). Otherwise no length and no balance. Either person writes down what they
│       agreed (POST /talks/{id}/follow-ups). generate_summary with a
│       transcript still asks the model, for when there is a real source
├── Writing to someone (app/write_routes.py, core/message_drafts.py)
│   └── beside the message: status and reason, last messages, what's waiting,
│       Coming up, Keep in mind and open goals (GET .../write/context), and a
│       few things to say (POST .../write/ideas), each citing messages; none
│       when at risk or muted, and none saying more than the messages do
│       (core/mending.py). When it's been quiet or
│       tense, "Give them a ring" (a tel: link: an ordinary call, no invite,
│       recording or Diadi) sits beside Open in WhatsApp (health.ring); only
│       with their number, never at risk or muted
├── Signs behind a status (core/health.py:assess)
│   └── what's off first, then what's going well, under every status; good
│       signs decide nothing. "You disagreed, then sorted it out" (signal
│       "settled") rests on the read's tense moments and is never needed
├── WhatsApp pictures (core/profile_pictures.py)
│   └── the server fills in missing pictures after an import and with each live
│       sync sweep; never replaces one the owner chose
├── Files and reactions (core/chat_media.py, core/chat_reactions.py)
│   └── files counted by kind, never opened; message text leaves chat_store with
│       "[attachment]" for any of them, so the model never learns the kind.
│       Reactions: contact in core/health.py, never tone, never to the model
├── WhatsApp calls (core/whatsapp_calls.py)
│   └── when someone whose chat is kept calls the owner: on the Journey, for
│       the owner alone. No outgoing calls, answers or durations (WAHA limit)
├── Cards on the facilitator's video (core/stage.py, app/stage_routes.py)
│   └── on Meet and Teams the bot's camera is our page (/stage), which also
│       plays its voice; needs DIADI_VIDEO_CARDS=on, never Zoom. Both people see
│       it: fixed wording only, no names, figures about either person, goal or words from the call.
│       Requests by voice ("Diadi, take a break"): core/voice_commands.py matches
│       on the bot, stage.handle_command acts. A card's breath or break button on
│       either page pauses Diadi the same way (stage.take_break).
│       docs/diadi-video-cards.md
├── Services (app/services/)
│   ├── talk_service.py - Talk lifecycle management
│   └── summary_service.py - Call summary
└── Core Components (core/)
    ├── connection.py - ConnectionRegistry, MEETING_DETAILS, PIPECAT_PROCESSES
    ├── process.py - Pipecat subprocess management
    ├── router.py - Audio message routing
    ├── database.py - SQLite persistence (aiosqlite)
    ├── talk_store.py - Hybrid in-memory + SQLite talk storage
    ├── intervention_engine.py - AI intervention logic
    └── balance_tracker.py - Conversation balance tracking
```

### Frontend (web/)

Next.js 16 app with App Router, TypeScript (strict), Tailwind CSS, and shadcn/ui components.

```
web/src/
├── app/
│   ├── (dashboard)/           # Dashboard layout group
│   │   ├── hub/page.tsx       # Home: active talk, the activity graph, Coming up
│   │   ├── account/page.tsx   # Settings, the one page; /settings and /you redirect
│   │   ├── partners/page.tsx  # People: the wreaths and your people
│   │   ├── talks/new/         # Set up a call: one screen, then talks/[id]
│   │   └── talks/[id]/        # Talk detail & live room
│   │       ├── page.tsx       # Talk detail/recap page
│   │       └── live/page.tsx  # Live facilitation room
│   └── invite/[token]/        # Partner consent/invite page
├── components/
│   ├── live/                  # Talk balance, timer, AI status, goal snippet
│   ├── intervention/          # The intervention overlay in the live room
│   ├── talk/                  # Talk cards, call setup (setup/), call links
│   ├── hub/                   # Dashboard hub components
│   ├── recap/                 # Post-talk summary components
│   ├── error/                 # Error boundaries, WS disconnect fallbacks
│   └── ui/                    # shadcn/ui primitives (Button, Card, Dialog, etc.)
├── stores/                    # Zustand state management
│   ├── talk-store.ts          # Talk state (status, timer, balance, AI status)
│   └── intervention-store.ts  # Intervention queue and history
├── hooks/
│   └── use-talk-events.ts     # WebSocket hook for real-time talk events
├── lib/
│   └── api/                   # Backend API client functions (credentials: 'include')
└── types/
    ├── talk.ts                # Frontend talk types (camelCase)
    ├── events.ts              # WebSocket event types with type guards
    └── intervention.ts        # Intervention types
```

**Key frontend patterns:**
- **Setting up a call**: one screen (`components/talk/setup/call-setup.tsx`) asks for the person and the meeting link; everything else has a default and opens in place. Call prep is `/talks/{id}`. A call has no invite link until it exists: make it only with `lib/call-links.ts`, and show both links with `CallLinks`. On call prep, agreeing to the recording comes first, then the invite, with a message for WhatsApp the person sends: a first name and the link only, nothing from the chat.
- **snake_case ↔ camelCase**: Backend uses snake_case, frontend uses camelCase. Transformation happens in `live/page.tsx:transformTalk()` and API response types live in `lib/api/types.ts` (snake_case) vs `types/talk.ts` (camelCase).
- **State management**: Zustand stores for talk state and interventions, React Query for API data fetching.
- **Real-time events**: `use-talk-events` hook connects to `/talks/{id}/events` WebSocket, dispatches typed events to Zustand stores. The invited person's page follows with their invite token and shows the cards in the page (never over Pause or End); the server sends them only the call's state and the cards, without balance, tone or an intervention's names and numbers (`core/talk_store.py:invitee_view`).
- **One address**: `web/src/proxy.ts` sends pages opened on any other name to `DIADI_APP_URL`, never `/api`. Dashboard pages ask someone who isn't signed in to sign in, then come back (`components/account/sign-in-gate.tsx`), with a way on without an account.
- **Sessions**: Browser cookie (`diadi_session`) identifies users. `apiFetch()` sends `credentials: 'include'` so the cookie is sent with every API request.
- **Strict TypeScript**: `noUncheckedIndexedAccess`, `noUnusedLocals`, `noUnusedParameters` are all enabled.
- **Path alias**: `@/*` maps to `./src/*` for all imports.

### Audio Pipeline Flow
1. Client calls `POST /bots` with meeting URL and persona
2. Server resolves persona, generates WebSocket URL, calls MeetingBaas API
3. Pipecat subprocess spawned (`scripts/meetingbaas.py`)
4. MeetingBaas bot joins meeting, connects to `/ws/{client_id}`
5. Pipecat connects to `/pipecat/{client_id}`
6. Audio streams: Meeting → STT (Deepgram) → LLM (OpenAI) → TTS (Cartesia) → Meeting

### Key Data Stores

**In-Memory (runtime only):**
- `MEETING_DETAILS` - Bot metadata indexed by client_id
- `PIPECAT_PROCESSES` - Subprocess tracking for cleanup
- `TALK_STORE` - Active talk state (core/talk_store.py)
- `TALK_EVENTS` - WebSocket connections for real-time event broadcast per talk
- `TALK_TIMER_STATE` / `TALK_TIMER_TASKS` - Per-talk timer state and async tasks
- `TALK_INTERVENTION_ENGINES` / `TALK_BALANCE_TRACKERS` - Runtime engines per talk

**SQLite (persistent, via core/database.py):**
- `user_sessions` table - Browser sessions (hash of a signed-in cookie → session ID, account, device)
- `talks` table - Talk data (JSON blob), linked to owner session via `owner_session_id`
- `talk_summaries` table - Call summaries, encrypted with `DIADI_CHAT_KEY`
- `call_recordings` table - a call's encrypted transcript copy and when to delete it

Hybrid storage: `create_talk()` / `update_talk()` write to both in-memory and SQLite. `get_talk()` checks in-memory first, falls back to SQLite. `list_talks()` reads from SQLite filtered by owner.

### Diadi Talk Lifecycle
States: `draft` → `pending_consent` → `ready` → `in_progress` ↔ `paused` → `ending` → `ended` (or `archived` if declined)

1. Create talk with partner info, goal, and facilitator persona
2. System generates invite link with token
3. Partner accepts/declines via consent endpoint
4. Both parties consent → status changes to "ready". MeetingBaas records and transcribes every call, so both must also agree to that (`recording_agreed_at`) or `/start` is refused; never write that calls aren't recorded (`docs/diadi-recording.md`). What is kept and for how long is chosen at setup (`Talk.recording`, wording in `core/recording_choice.py`; each agreement is for that choice and wording version). Calls without it are older ones and must stay as they were: never copy or auto-delete theirs. Diadi copies the transcript, encrypted, and deletes at MeetingBaas and here on time (`core/kept_transcripts.py`), only for calls this deployment made. Deleting a call also deletes its copy and its recording there, retried until confirmed (`core/recording_deletion.py`); deleting an account does the same for calls that person started, never ones they were invited to (`kept_transcripts.recordings_of`). Only the deployment that made a bot (`core/diadi_env.py:deployment()`) asks for its recording to be deleted, because a copied database runs elsewhere on the same MeetingBaas key; `DIADI_DELETE_OLD_RECORDINGS=on`, for bots with no maker written down, is set in the production deploy files only
5. Talk starts → bot joins meeting, timer/balance tracker/intervention engine start
6. Pause/Resume available during talk (kill switch)
7. End talk → captures metrics → cleanup (bot leave, WS close, process kill) → stores a facts-only summary. When both agreed to it before the call, one written from the kept transcript replaces it (`core/call_summary.py`; never after a safety concern; each agreement and action needs a quote that was said). Don't change who is covered or add a sentence to what is sent without bumping `recording_choice.WORDING` (`docs/diadi-recording.md`)

### Intervention Engine Policy
The intervention engine (`core/intervention_engine.py`) follows a minimal intervention philosophy:
- The bot speaks only when called on ("Diadi", its display name, or "hey facilitator") or when this policy triggers a voice intervention. It never answers every turn (`respond_mode="mentioned"`, set in `TalkService.start_talk`)
- The kind of call (`FacilitatorConfig.kind`: `catch_up`, `decide`, `disagreement`, the default) presets the facilitator on the setup screen, and picks the opening and the guide it answers by when called on (`core/referee.py`). Hostile remarks and safety are handled the same in every kind. Table in `docs/diadi-facilitation.md`
- When it may step in, each person picks for themselves (`Participant.step_in`: insults, time, silence, balance, drift, lead), at setup and on the invite page, and it uses only what both picked (`core/step_in.py:agreed`). No answer is never a yes: until both answer it steps in for nothing but safety, and says so without claiming an agreement (calls set up with the question carry `Talk.asks_step_in`). The page starts with insults and time ticked: quiet otherwise, even in a disagreement, and it speaks into a long silence only if both chose that. Short prompts are at most 2 every 30 minutes. Safety always stays on. The greeting is a few short sentences: it is an AI, what both agreed, "Say my name", the recording notice, then one question; ground rules only after a hostile remark. Calls from before the choice (`step_in` unset for both) keep `FacilitatorConfig.activity`: `lead` speaks balance, time and drift prompts, `background` only hostile, tense or one-sided moments
- Diadi speaks at Cartesia's default speed (`DIADI_TTS_SPEED`, 1.0; plain `/bots` keep 1.2), waits for a real gap before a held line (1.5 s of nobody talking, and not while it is speaking; call-outs and its closing words take a 0.4 s one after 4 s; ordinary lines are dropped after 15 s), and stops when someone talks over any line it says (`FacilitationGate` in `scripts/diadi_pipeline.py`), except safety lines and the joined-later notice (`keep`), which even "Diadi" doesn't cut: the answer waits. A safety line (`urgent`) takes the first short gap, a speaking line stops for it, and only the recording notice may follow it; the joined-later notice waits its turn. A cut greeting is said again in full once, then only its recording notice. The greeting waits up to 30 s for both people to be in the meeting (`everyone_here`). The bot reports whether each line was heard (`line_outcome`): one that wasn't isn't counted (a call-out talked over twice at the same step is), and Diadi leaves only after its closing words, and after a safety line if one is due. An answer whose words come while someone is talking waits up to 10 s for a 0.4 s gap. A safety concern said just before a pause is still raised in it (`ConductProcessor`, `InterventionEngine.on_conduct`); what is said in the pause itself is not checked and never reaches the model (`FacilitationState.said_in_pause`, `CommandProcessor`). `tests/test_call_timings.py` checks these waits as they are, on a clock of its own, and `tests/test_call_simulation.py` plays 2,000 random calls
- A hostile remark (name-calling, insults, contempt, threats) is called out as soon as that person finishes, with no start-up wait, unless one of the two unticked insults. It goes up in steps for the call, the same for both people: call-out, ground rules, reframe, break, end the call. A mention of violence, abuse or self-harm stops the mediating (`core/referee.py`, `InterventionEngine.on_conduct`). Diadi never says a helpline aloud and none goes on the video: the numbers are on each person's own page only (`web/src/lib/safety.ts`), with the same fold on every recap. The bot asks the talk's model about each finished line (`scripts/diadi_conduct.py`) and sends the server only the kind and the speaker; lines it is asked to speak wait until nobody is mid-sentence. Frames, sources and how to test: `docs/diadi-facilitation.md`. Don't change the wording of the check without running `scripts/diadi_referee_eval.py`
- After more than 30 seconds with nobody talking (`PAUSE_BEFORE_SPEAKING`, the only place that sets it; `PAUSE_AFTER_HARD`, 60, after a flagged line or a long turn) it may say one short thing about what was just said. Only when both picked silence (or, on an older call, it leads); at least 2 minutes apart when it leads, 5 otherwise, and it stops when nobody answers. Never during a break it suggested, while paused or after a safety concern; off with Silence Detection. The server decides when (`InterventionEngine.pause_tick`), the bot decides what (`scripts/diadi_pause.py`, `core/pause_prompt.py`) and reports only the kind of line. Don't change its wording without running `scripts/diadi_pause_eval.py`
- A name is used in a call-out or a pause line only when the meeting's speaker and the learnt voice agree (`core/speaker_match.py`); unclear means no name, and with no voice labels nobody is named
- A Diadi bot waits 25 minutes of silence during a break or pause (`referee.BREAK_WAIT_SECS`, also MeetingBaas's silence timeout for Diadi calls); otherwise its pipeline still leaves after 5. Plain `/bots` is unchanged
- No more than 1 intervention every 2 minutes
- Visual-first delivery, voice only for severe cases. A balance nudge shown on screen at 3 minutes doesn't restart the 5-minute count to the spoken one
- Balance comes from the meeting's own speaker list (names, `record_meeting_speakers` in `core/talk_store.py`); Deepgram's speaker labels only until that list has placed both people
- Priority order: Escalation > Severe Balance > Time Warning > Silence > Mild Balance > Goal Drift

## Persona System

Personas are stored in `config/personas/{persona_name}/`:
```
persona_name/
├── README.md          # Main definition with metadata (image, voice_id, entry_message)
└── *.md              # Additional knowledge/behavior files
```

Persona loading is handled by `config/persona_utils.py` via `PersonaManager` class. The README.md contains YAML-like metadata section with `image`, `entry_message`, `cartesia_voice_id`, `gender`, `relevant_links`.

### Diadi Facilitator Personas
- `neutral_mediator` - Balanced facilitator, never takes sides
- `deep_empath` - Emotionally-focused facilitator
- `decision_catalyst` - Goal-oriented, decision-focused facilitator

Each has its own Cartesia voice, unless whoever sets up the call chooses another (`FacilitatorConfig.voice`, `config/cartesia_voices.py` `CHOICES`; clips in `web/public/voices`). How to add one: `docs/diadi-voices.md`.

## Code Style

**Python (Backend):**
- **Formatter**: Ruff (line length 88 per pyproject.toml)
- **Style Guide**: Google Python Style Guide
- **Type hints**: Required for public APIs
- **Docstrings**: Google-style format
- **Indentation**: 4 spaces (no tabs)
- **Imports**: Grouped (future, stdlib, third-party, local), sorted lexicographically

**TypeScript (Frontend):**
- **Framework**: Next.js 16 with App Router
- **Strict mode**: TypeScript strict with `noUncheckedIndexedAccess`
- **Styling**: Tailwind CSS with `cn()` utility (clsx + tailwind-merge)
- **Components**: shadcn/ui (Radix UI primitives)

## Environment Variables

Required:
- `MEETING_BAAS_API_KEY` - MeetingBaas API key
- `OPENAI_API_KEY` - OpenAI API key for LLM
- `CARTESIA_API_KEY` - Cartesia TTS API key
- `DEEPGRAM_API_KEY` or `GLADIA_API_KEY` - STT service

Optional:
- `BASE_URL` - WebSocket base URL for MeetingBaas bot callbacks (set to Cloudflare tunnel URL for local dev, production domain for deploy). **Bot will join but not speak if this is stale.**
- `DIADI_DB_PATH` - SQLite database path (default: `diadi.db`)
- `DIADI_DEPLOYMENT` - Names this copy of Diadi (default: Cloud Run's `K_SERVICE`, else the host name). Transcripts are copied and recordings deleted only by the copy that made them; see `docs/diadi-recording.md`.
- `DIADI_DELETE_OLD_RECORDINGS` - `on` also deletes recordings with no maker written down. Production only; never set it on a copy of production's data.
- `DIADI_ENV` - Environment mode (default: `development`). Controls cookie security and log format: `development` = colored text logs, `production` = JSON structured logs for Cloud Run.
- `DIADI_REMINDERS` - `on` lets people turn on the weekly note and sends it; also needs `DIADI_REMINDERS_TOKEN`, email and `DIADI_APP_URL`. Default off. Never on staging.
- `DIADI_TEXT_MODEL`, `DIADI_TEXT_MODEL_URL`, `DIADI_TEXT_MODEL_KEY`, `DIADI_TEXT_MODEL_EFFORT` - The model outside live calls (default: OpenAI's `gpt-4o`, shut off 14 January 2027); see `docs/diadi-text-model.md`.
- `DIADI_SAFETY_MODEL`, `DIADI_BEDROCK_PROJECT`, `DIADI_AWS_ROLE` - Gemma on Amazon Bedrock (off until set); see `docs/diadi-gemma.md`.
- `DIADI_GEMMA_PEOPLE` - Whose chats may go to Amazon: partner ids, or `everyone` (default: nobody). Each site has its own secret for it; production's is `DIADI_GEMMA_PEOPLE_PRODUCTION`. Never put a real id in the repository.
- `DIADI_VIDEO_CARDS` - `on` shows intervention cards on the facilitator's video and plays its voice through the same page (Meet and Teams, public https `BASE_URL`). Default off; on in staging.
- `LOG_LEVEL` - Logging level (default: `INFO`). Set to `DEBUG` for verbose output, `WARNING` to reduce noise.
- `ALLOWED_ORIGINS` - Comma-separated CORS origins (default: localhost:3000, localhost:7014, Cloud Run frontend)
- `REPLICATE_KEY` - AI image generation
- `UTFS_KEY` / `APP_ID` - UploadThing image hosting
- `NGROK_AUTHTOKEN` - Local development tunneling (fallback; prefer Cloudflare tunnel)

Frontend (in `web/.env.local`):
- `NEXT_PUBLIC_API_URL` - Backend API URL (defaults to http://localhost:7014)
- `NEXT_PUBLIC_WS_URL` - WebSocket URL for real-time talk events (defaults to ws://localhost:7014)
- `NEXT_PUBLIC_MEETING_BAAS_API_KEY` - API key for frontend requests

Note: `NEXT_PUBLIC_*` vars are baked in at build time for Docker/production builds. They must be passed as Docker build args (see `web/Dockerfile`).

## WebSocket URL Resolution Priority

1. User-provided URL in request
2. `BASE_URL` environment variable (set this to your Cloudflare tunnel URL for local dev, or your production domain)
3. ngrok URL detection in `--local-dev` mode (fallback)
4. Auto-detection from request headers (last resort)

**Local dev:** Use `cloudflared tunnel --url http://localhost:7014` (preferred) or ngrok. Update `BASE_URL` in `.env` with the tunnel URL. Cloudflare quick tunnels are free, no account required, and generate a new URL each run.

## API Authentication

- **Bot/Persona routes** (`/bots/*`, `/personas/*`): Require header `x-meeting-baas-api-key`
- **Talk routes** (`/talks/*`): Authenticated by anonymous `diadi_session` cookie (no API key required). The cookie is set automatically by `AnonymousSessionMiddleware`.
- **CORS**: Explicit origins required (not `"*"`) because `credentials: 'include'` is used. Configure via `ALLOWED_ORIGINS` env var.

## GCP Deployment (Cloud Run)

- **Project**: `diadi-486721`, region `us-central1`
- **Backend URL**: `https://meeting-bot-backend-800153001723.us-central1.run.app`
- **Frontend URL**: `https://meeting-bot-frontend-800153001723.us-central1.run.app`
- **Deploy script**: `scripts/deploy_gcp.sh` (supports `--backend-only` and `--frontend-only`)
- **Branches**: only `staging` (default) and `production` are long-lived. Branch off `staging`, open the PR into `staging`, and delete the branch once merged. Names must start with `feature/`, `fix/` or `chore/` (never `docs/`; CI rejects it)
- **CI/CD**: a push to `staging` deploys the staging site (`.github/workflows/deploy-staging.yml`, `docs/diadi-staging.md`); a push to `production` deploys the live site (`.github/workflows/deploy-gcp.yml`). Production changes only by a PR from `staging`, merged with a merge commit, and only when Kris says so

```bash
# Manual deploy
./scripts/deploy_gcp.sh                # Both services
./scripts/deploy_gcp.sh --backend-only  # Backend only
./scripts/deploy_gcp.sh --frontend-only # Frontend only

# View logs
gcloud run services logs read meeting-bot-backend --region us-central1
```

**Backend Cloud Run config**: 1 instance always-on, 2Gi RAM, 2 CPU, 3600s timeout, session affinity. Secrets from GCP Secret Manager: `MEETING_BAAS_API_KEY`, `OPENAI_API_KEY`, `CARTESIA_API_KEY`, `DEEPGRAM_API_KEY`. `BASE_URL` is auto-set to the Cloud Run service URL after deploy.

**Frontend Cloud Run config**: 0-3 instances, 512Mi RAM, standalone Next.js. `NEXT_PUBLIC_*` env vars are passed as Docker build args at build time.

### Docker Build Notes

**Backend** (`Dockerfile`): Python 3.11-slim, installs ffmpeg (required for audio), compiles protobufs during build, sets `PYTHONPATH="/app"`.

**Frontend** (`web/Dockerfile`): Multi-stage build (deps → builder → runner). Requires `output: "standalone"` in `next.config.mjs`. Uses `mkdir -p public` before build (missing `public/` dir breaks standalone). Runs as non-root user. `NEXT_PUBLIC_*` vars must be set as build args.

### Cloud Build Gotchas (Windows)

- `nul` file (Windows reserved device name) breaks Linux Docker/Kaniko builds — must be listed in `.gcloudignore`
- Cloud Build uses `.gcloudignore` (NOT `.dockerignore`) for upload filtering
- Cloud Run reserves `PORT` env var — don't set it manually via `--set-env-vars` (backend Dockerfile already sets it)
- Cloud Run service account needs `roles/secretmanager.secretAccessor` for Secret Manager access

## Troubleshooting

### Common Issues

**Poetry not found on Windows:**
Use the virtual environment directly:
```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 0.0.0.0 --port 7014
```

**ModuleNotFoundError: No module named 'config':**
Fixed in `core/process.py` by setting PYTHONPATH for the subprocess. Verify that `process.py` sets `env["PYTHONPATH"] = project_root` and the subprocess runs with `cwd=project_root`.

**ImportError: cannot import name 'TaskManager' from 'pipecat.utils.asyncio':**
Occurs with pipecat version 0.0.98 which doesn't have TaskManager. Fixed in `scripts/meetingbaas.py` by wrapping the import in try/except.

**Protobuf version mismatch (gencode vs runtime):**
Regenerate protobuf files:
```bash
.\.venv\Scripts\python.exe -m grpc_tools.protoc --proto_path=./protobufs --python_out=./protobufs frames.proto
```

**Bot joins meeting but doesn't speak:**
`BASE_URL` in `.env` points to a dead/stale tunnel. Logs will show `[AUDIO ROUTING] No client connection found for <id>`. Fix: start a new Cloudflare tunnel (`cloudflared tunnel --url http://localhost:7014`), update `BASE_URL` in `.env`. The backend re-reads `.env` on each request (`utils/ngrok.py:determine_websocket_url`), so no restart is needed — just update the file and start a new talk.

**Zombie processes holding ports (Windows):**
On Windows, Python and Node processes can survive after the parent is killed, holding ports 7014/3000-3002. Symptoms: server appears to start but serves old code, or "address already in use" errors.
```powershell
# Find what's on a port
netstat -ano | findstr ":7014"
# Kill by PID
taskkill /F /PID <pid>
```
Check before starting servers if another project might share ports (3000, 3001, 3002 are common).

**Old bots keep reconnecting after server restart:**
MEETING_DETAILS is in-memory and cleared on restart. Old MeetingBaas bots will fail with "No meeting details found". Remove them via the MeetingBaas dashboard or wait for them to timeout.

### Debugging Pipecat Subprocess

Pipecat subprocess logs appear with `[Pipecat STDOUT]` and `[Pipecat STDERR]` prefixes in the server output. If you don't see these:
1. Ensure `-u` flag is passed to Python for unbuffered output (in `core/process.py`)
2. Check that PYTHONPATH is set correctly
3. Run the script directly to see immediate errors:
   ```powershell
   $env:PYTHONPATH="C:\Users\kmond\meeting bot\speaking-meeting-bot"
   .\.venv\Scripts\python.exe scripts/meetingbaas.py --help
   ```

### Version Compatibility

**Required:** Python 3.11+ (specified in pyproject.toml)

Tested with:
- pipecat-ai 0.0.98 (note: some newer features require manual compatibility fixes)
- deepgram-sdk 4.7.0
- protobuf 5.x (runtime)
