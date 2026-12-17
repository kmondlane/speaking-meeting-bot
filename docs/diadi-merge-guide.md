# Merging the open Diadi PRs

Written 2026-12-17 for the draft PRs #22 to #32 and the polish PRs opened the
same day. Every one of them is green on CI. Merging is Kris's call; this
guide is the order and the conflicts to expect, so each merge is a
few minutes' work.

## Order

Stacks must go in order. Within that, merge the ones that conflict with
nothing first.

| Step | PR | What | Conflicts with what's already merged |
|---|---|---|---|
| 1 | #31 | Chat exports across a clock change (DST fix) | none |
| 2 | #32 | Contrast fixes on /account and chat history | none |
| 3 | #29 | Live room, restyled | none |
| 4 | #22 | Manage WhatsApp sync | none |
| 5 | #23 | Partner profile | `app/middleware.py`, `web/src/lib/api/types.ts` (with #22) |
| 6 | #24 | Analysis (built on #23) | `core/database.py`, `e2e/run.py` (with #22) |
| 7 | #27 | Get ready for a talk (built on #24) | none once #24 is in |
| 8 | #30 | Rehearsal (built on #27) | none once #27 is in |
| 9 | #25 | Goals hub | `app/diadi_models.py`, `app/main.py`, `app/middleware.py`, `types.ts` |
| 10 | #26 | Events and scheduling (built on #25) | none once #25 is in |
| 11 | #28 | Profile and settings | `app/diadi_models.py`, `app/main.py`, `e2e/run.py`, `talks/new/page.tsx`, `web/src/lib/api/index.ts`, `types.ts` |

Found with `git merge-tree` against every other open PR; #29, #31 and #32
conflict with none of the others.

The polish PRs (`feature/diadi-access-helpers`,
`feature/diadi-session-touch`, `feature/diadi-merge-guide`) conflict with
none of #22 to #32 and can go in at any point.

## Resolving them

Every conflict is two features adding lines at the same spot. Keep both
sides, in either order, unless a note below says otherwise.

- **`app/middleware.py`, `is_diadi_path`**: each feature adds its paths
  (`/whatsapp/manage`, `/artifacts`, `/goals`, `/me/`). Keep every line.
  A path left out here is answered as the bot API instead and asks for an
  API key, so the page shows an error.
- **`app/main.py`**: one import and one `app.include_router(...)` per
  feature (`analysis_router`, `goals_router`, `profile_router`, then
  `coach_router` with #27). Keep them all.
- **`app/diadi_models.py`**: new models appended at the end. Keep both.
- **`core/database.py`**: #22 adds `chat_filters`, #24 adds
  `chat_analyses`, both in `init_db`'s `CREATE TABLE` script. Keep both.
  Forgetting a chat (#22) still removes its analysis once #24 is in:
  `chat_store.purge` calls `chat_analysis.forget`, and a read drops any
  point that cites a message that's gone.
- **`web/src/lib/api/types.ts`** and **`web/src/lib/api/index.ts`**: new
  types and exports appended. Keep both.
- **`web/src/app/(dashboard)/talks/new/page.tsx`** (#28 against #24): only
  the imports clash. Keep `GOAL_DRAFT_KEY` from #24 and
  `DEFAULT_FACILITATOR_CONFIG`, `getPreferences` and `useQuery` from #28.
- **`e2e/run.py`**: each feature adds its own steps. Keep both, each
  feature's steps together, and run the walk once after the merge: steps
  share Alice's and Bob's state, so order can matter.

After each merge: `ruff check .`, `pytest tests`, and in `web/`
`npm run type-check && npm run lint`; then let CI run e2e.

## Once the stack is in

Every feature has added a line to `is_diadi_path`, an
`include_router` to `app/main.py` and types to one shared `types.ts`; that's
where all of the conflicts above come from. Once the open PRs are merged
(not before, or every one of them conflicts):

- Let each Diadi router declare its own paths, and build `is_diadi_path`
  and the `include_router` calls from that list.
- Split `web/src/lib/api/types.ts` by feature, as `lib/api/*.ts` already is.
- Move the remaining `from app.diadi_routes import _me, ...` imports to
  `app/diadi_access.py` (see `feature/diadi-access-helpers`).
