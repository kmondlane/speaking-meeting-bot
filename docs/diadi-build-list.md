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
- **Health in words only**: Steady / Needs care / Strained / Too early to tell. Never
  a percentage or score.
- **No made-up data.** Use an empty state when real data doesn't exist yet. Don't
  label facts "AI".
- **Up to 10 people** brought in from WhatsApp, in all; nothing ticked by default.
- **Analysis of the other person's messages is visible only to the importer**, behind
  `DIADI_CHAT_IMPORT` (off switch). **The legal question is still open**: flag it in
  every PR that touches chat content, and keep it easy to switch off.
- **The WhatsApp QR code is on the account page's Integrations card.**
- **Replace untrue privacy lines** with what's true. The plan's wording: "Diadi keeps the
  messages of the people you bring in, encrypted on its server, and analyses them for
  you. Only you see the analysis. Remove someone and Diadi deletes their messages."
  Never "end-to-end", "on your device" or "only patterns".
- **Phone numbers are personal data**: never in logs, errors or URLs. Show "Number
  ending 1234" at most, and only to the WhatsApp owner.
- **Rehearsal and role-play are in** (Kris: "Build rehearsal too").

## Done
| Group | What | PR |
|---|---|---|
| 1 | Pick your people and import (`_17`, `_14`) | #20, merged |
| 2 | Per-person chat history, WhatsApp export guide | #21, merged |
| 3 | Manage sync (`_5`): words left out, forget a chat | #22, draft |
| 4 | Partner profile at "(2)", artifacts (`_11`), contact | #23, draft |

The chat store is `core/chat_store.py` (Fernet, `DIADI_CHAT_KEY`), and the export
parser is `core/whatsapp_export.py`. Routes are in `app/whatsapp_routes.py`.
`chat_store.messages_for(partner_id)` gives the decrypted messages, oldest first, with
the phone and export copies merged.

## Still to build, in order
5. **Analysis** (`partner_profile_david_25` growth path, `_27` dyad summary, proposed
   goal and history, `_21` health trend **in words**). An LLM reads
   `chat_store.messages_for` for the importer only.
   - Every point cites where it comes from.
   - It has an off switch, both `DIADI_CHAT_IMPORT` and an analysis switch of its own.
   - Flag the legal question.
   - Cache results; never show the other person.
   - Replace the profile's "Where things stand" facts card with the insight once it
     exists, keeping the facts as fallback.
6. **Goals hub** (`diadi_home_hub_3`, `_4`, `_6`, `_7`). No percentages: progress in
   words, or as real counts.
7. **Events** (`diadi_home_hub_5`) and **schedule** (`diadi_home_hub_8`). Build them from
   real talk times and talk requests; no calendar sync.
8. **Talk setup extras**: friction points and motivators (`session_setup_identity_11`,
   `_12`), opening lines (`_7`), drafting with a tone check (`_2`, `_4`).
9. **Your profile and settings** (`user_hq_profile_1`, `_2`, `diadi_home_hub_1`), from
   real counts.
10. **Live room** restyled after the designs, **without video**.
11. **Rehearsal and role-play** (`session_setup_identity_10`, `_15`, `_17`). Diadi plays the
    partner so you can practise. Base it on what you wrote and, if imported, the
    chat (importer only). Label it clearly as a rehearsal, not the real person.

## Skipped (they don't make sense for Diadi)
- Video tiles, in-app chat and picture-in-picture (`session_setup_identity_9`, `_16`, `_18`).
- Gmail and Calendar integrations (`partner_profile_david_1`, `_2`, `_7`, `_8`, `_16`, `_18`).
- Breakthrough (`partner_profile_david_22`).

## How the work is done
- Branch off fresh `origin/main` in a worktree under the session scratchpad, named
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
