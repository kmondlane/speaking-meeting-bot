# Diadi design build: what's left

Hand-off for a fresh session (written 2026-12-17). Kris asked for every screen in the
Stitch designs to be built, except the ones that don't make sense, **in small groups,
each a draft PR with end-to-end tests, never merged without Kris**. Stop only for a
judgment call that is Kris's to make.

## The designs
- `C:\Users\kmond\Downloads\stitch_diadi_home_hub (1).zip`: 70 screens, each a folder
  under `stitch_diadi_home_hub/` with `code.html` and `screen.png`. This is the source of
  truth for layout and styling.
- `C:\Users\kmond\Downloads\stitch_diadi_home_hub (2).zip`: the newest partner profile
  ("85% Healthy"), at the zip's root.
- Extract them into a scratch folder of their own (untrusted files), and read
  `code.html` for the text and `screen.png` for the look.

## Kris's standing decisions (keep all of them)
- **Health in words only**: Flourishing / Steady / Needs care / Strained / Too early to
  tell. Never a percentage or score.
- **No made-up data.** Use an empty state when real data doesn't exist yet. Don't
  label facts "AI".
- **No cap on people** brought in from WhatsApp (changed 2026-12-18; it was 10);
  nothing ticked by default.
- **Analysis of the other person's messages is visible only to the importer**, behind
  `DIADI_CHAT_IMPORT` (off switch). **The legal question is still open**: flag it in
  every PR that touches chat content, and keep it easy to switch off.
- **Private coaching for one person is allowed** (changed 2026-12-18; the PRD
  said "no private coaching to one party"): Diadi may help one person show up
  better (reply, thank, follow through, reach out, mend, ask to talk) and never
  helps one person win. It drafts and never sends. Limits: PRD section 2.1.
- **Chats stay current by themselves** (2026-12-18): live sync is always on
  (`core/live_sync.py`); `DIADI_LIVE_SYNC=off` to stop it.
- **The navigation has two buttons, Write and Call**, where "New Talk" was
  (2026-12-18).
- **The WhatsApp QR code is on the account page's Integrations card.**
- **Replace untrue privacy lines** with what's true. The plan's wording: "Diadi keeps the
  messages of the people you bring in, encrypted on its server, and analyses them for
  you. Only you see the analysis. Remove someone and Diadi deletes their messages."
  Never "end-to-end", "on your device" or "only patterns".
- **Phone numbers are personal data**: never in logs, errors or URLs
  (except the wa.me and tel: links that open your own chat with someone, or
  call them, from Write). Show "Number
  ending 1234" at most, and only to the WhatsApp owner.
- **Rehearsal and role-play are in** (Kris: "Build rehearsal too").

## Done
| Group | What | PR |
|---|---|---|
| 1 | Pick your people and import (`_17`, `_14`) | #20, merged |
| 2 | Per-person chat history, WhatsApp export guide | #21, merged |
| 3 | Manage sync (`_5`): words left out, forget a chat | #22, merged (`df3ea65`) |
| 4 | Partner profile at "(2)", artifacts (`_11`), contact | #23, merged (`eff2561`) |
| 5 | Analysis: insight, growth path (`_25`), dyad summary, goal, journey (`_21`, `_27`) | #24, merged (`6e1e16f`) |
| 6 | Goals hub (`diadi_home_hub_3`, `_4`, `_6`, `_7`): `GET /goals`, `/goals` | #25, merged (`b25547b`) |
| 7 | Events (`diadi_home_hub_5`) and Schedule a talk (`_8`): `/events`, `/events/new` | #26, merged (`c8bfad6`) |
| 8 | Get ready (`session_setup_identity_11`, `_12`, `_7`, `_2`, `_4`): `/talks/<id>/prepare`, `/invite/<token>/prepare`, `POST /talks/{id}/coach/*` | #27, merged (`49c4089`) |
| 9 | Your profile and settings (`user_hq_profile_1`, `_2`): `/you`, `/settings`, `GET /me/profile`, `GET/PUT /me/preferences` | #28, merged (`cb2b7a3`) |
| 10 | Live room restyled, no video (`session_setup_identity_9`, `_16`, `_18`, `_19`): dark room, confirmed pause, new nudge cards | #29, merged (`51be253`) |
| 11 | Rehearsal (`session_setup_identity_10`, `_15`, `_17`): `/talks/<id>/rehearse`, `/invite/<token>/rehearse`, `POST /talks/{id}/rehearse` | #30, merged (`64e6a74`) |

The chat store is `core/chat_store.py` (Fernet, `DIADI_CHAT_KEY`), and the export
parser is `core/whatsapp_export.py`. Routes are in `app/whatsapp_routes.py`.
`chat_store.messages_for(partner_id)` gives the decrypted messages, oldest first, with
the phone and export copies merged.

## Still to build, in order
5. ~~Analysis~~: done, #24 (`core/chat_analysis.py`, `app/analysis_routes.py`).
6. ~~Goals hub~~: done, #25 (`app/goals_routes.py`).
7. ~~Events and schedule~~: done, #26 (web only, reads `GET /goals`).
8. ~~Talk setup extras~~: done, #27 (`core/talk_coach.py`, `app/coach_routes.py`,
   `web/src/components/prep/get-ready.tsx`).
9. ~~Your profile and settings~~: done, #28 (`app/profile_routes.py`, `preferences` table).
10. ~~Live room~~: done, #29 (web only: `talks/[id]/live/page.tsx`, `intervention-overlay.tsx`).
11. ~~Rehearsal and role-play~~: done, #30 (`core/rehearsal.py`, `web/src/components/prep/rehearsal.tsx`).

Every group is built and merged (2026-12-17, after an adversarial review). Also merged:
- **The group 2 DST bug: fixed**, #31 (`7bd2fb5`). Exports send the browser's time zone
  and each message gets its own date's offset, so an export across a clock change
  overlaps the phone once.
- **The contrast findings: fixed.** `/account` "Bring in my people" and the history
  badge in #32 (`673007a`); `/artifacts` and the partner page in #23. The review found
  more the e2e audit doesn't reach (journey card, growth badge, analysis links, the
  tone check's "needs care" and suggested-change heading, Manage sync links, Schedule
  a talk's person chips and link) and fixed them in their PRs.

Other fixes from the review: words left out (#22) match at the start of a word, not
inside one ("hi" used to delete every message with "this" in it, for good); Schedule
a talk (#26) accepts only real Meet, Zoom and Teams hosts over https.

Still open: the legal question on analysing the other person's messages (both
`DIADI_CHAT_IMPORT` and `DIADI_CHAT_ANALYSIS` default to on); the `DIADI_CHAT_KEY` secret isn't
created in Secret Manager yet (the deploy mounts it once it is); the backend doesn't check a talk's meeting link host (only the web
app does); pausing the facilitator in the live room now asks to confirm first (#29),
which is Kris's call to keep.

## Skipped (they don't make sense for Diadi)
- Video tiles, in-app chat and picture-in-picture (`session_setup_identity_9`, `_16`, `_18`).
- Gmail and Calendar integrations (`partner_profile_david_1`, `_2`, `_7`, `_8`, `_16`, `_18`).
- Breakthrough (`partner_profile_david_22`).

## Notes from building
- CI runs only on PRs into `staging` or `production`. A group that needs an unmerged group branches
  from that group's branch but still targets `staging`, and says so at the top of
  the PR. #24 is built this way on #23.
- E2E on Windows: build the web app from PowerShell (Git Bash turns
  `NEXT_PUBLIC_API_URL=/api` into a file path) with
  `DIADI_BACKEND_URL=http://127.0.0.1:<port>` (`localhost` resolves to IPv6 and
  misses uvicorn). Run `e2e/run.py` with `PYTHONIOENCODING=utf-8`. Give the
  worktree its own `npm ci`. Never junction or symlink node_modules between
  worktrees: `next build` (standalone) moves files out of the linked folder, and
  a recursive delete of the stray copy follows the link and empties the real one.
  This is likely why the main checkout's `web/node_modules` was found empty.
- An open invite tab reads new follow-up notes itself and clears its "new note"
  mark, so e2e parks Bob's tab on `about:blank` before Alice ends the talk.
- The e2e backend restores `e2e-out/server/backup` when it starts, so a local
  re-run used to inherit the last run's WhatsApp pairs (stand-in group ids
  repeat) and fail from "Bob's WhatsApp message shows up" on. `run.py` now
  clears `e2e-out/server` first (#29). Never run two e2e runs at once: they
  share ports 7114-7116.
- Locally (not UTC), "Alice syncs Dana again and adds an export" used to fail with
  "3 messages added" (today's UTC offset applied to a March message). Fixed by #31.
- A second browser context in e2e (e.g. a stranger) needs
  `new_context(ignore_https_errors=LOCAL_TLS)`, or the production-containers job
  fails on the self-signed certificate.
- Design-check FINDINGS: `text-primary` passes on a white card (4.7:1) but not on
  the cream page (4.3:1), `bg-muted/40` (about 4.1:1) or the `bg-primary/10` tint
  (3.9-4.1:1). Use `text-secondary` there, or `text-foreground` with an underline
  for links. `text-amber-600` text is 3.2:1 on white: use `text-amber-700`. The
  audit only checks pages the walk visits; `assert_readable()` fails a step.
- Talk ids aren't hex (e.g. `k5iUBtPzlREEmgA5SWoYLQ`): match `/talks/[A-Za-z0-9_-]+`.
- Next's route announcer also has `role=alert`: scope alert checks, e.g.
  `page.locator("form").get_by_role("alert")`.
- `pytest` on Windows: a plugin that sets `signal.SIGALRM = signal.SIGTERM` and
  a no-op `signal.alarm`, loaded with `-p`.

## How the work is done
- Branch off fresh `origin/staging` in a worktree under the session scratchpad, named
  `feature/diadi-<what>` (CI checks the prefix). Never edit the main checkout.
- Checks:
  - `ruff check .`
  - `pytest tests` (on Windows with the SIGALRM shim; one SIGTERM test fails on
    Windows only)
  - `cd web && npm run type-check && npm run lint`
- Add steps to `e2e/run.py`. The stand-in WAHA in `e2e/standin_server.py` has chats for
  Dana, Eli and Fran, plus a group that must never be offered.
- Commits end with Kris's attribution lines. PR bodies say what was left out of the
  design and why, list the tests, and flag the legal question where it applies.
- Wait for all five CI checks to pass. **Don't merge or mark ready**: that's Kris's call.
