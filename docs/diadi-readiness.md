# Diadi: what "fully usable" means, and where it stands

Last checked: 2026-12-12, on branch `feature/diadi-on-upstream` (PR #3).

"Fully usable" here means a new person can deploy Diadi from this repo, start a
talk from the web app, have the bot join a real meeting and facilitate it, and
trust it to stop on time and recover from the common failures, without the
original author's machine or help.

| # | Bar | Status | How it was checked |
|---|-----|--------|--------------------|
| 1 | Backend builds and its tests pass from a clean checkout | Done | CI "Lint and test": ruff + full pytest suite |
| 2 | Frontend builds from a clean checkout | Done | `web/src/lib` was never committed, so it was rewritten from how the pages use it and from the backend's `/talks` models. CI "Web app build" runs `npm ci`, ESLint, `next build` and `tsc` |
| 3 | Deploy from the repo, not a laptop | Partly | `deploy-gcp.yml` runs on pushes to `production` only; `scripts/deploy_gcp.sh` does the same by hand |
| 3a | Talks survive a redeploy | Ready, needs a bucket | The container disk is wiped on every deploy. `core/db_backup.py` restores the database from a copy on start and keeps copying it while running; `deploy-gcp.yml` mounts a Cloud Storage bucket for it once the `DIADI_BACKUP_BUCKET` repository variable is set (`tests/test_db_backup.py`) |
| 4 | No secret in the browser | Done | The MeetingBaas key is no longer baked into the frontend bundle; the server's own key is used even if an old frontend sends a header (`test_bot_uses_the_servers_key_whatever_the_browser_sends`) |
| 5 | Sign-in session works between the two Cloud Run hosts | Done in code, unverified live | Production now sets `DIADI_ENV=production` (Secure, `SameSite=None` cookie) and `CORS_ALLOW_ORIGINS` to the frontend URL with credentials. Safari blocks third-party cookies, so a shared custom domain is the robust fix |
| 6 | Create, start, pause, resume, end a talk | Done offline | `test_talk_runs_end_to_end_with_the_bot_faked`: real routes, websockets, storage and wire format; only MeetingBaas and the child process are faked |
| 7 | Pause actually silences the bot | Done | Bot-side gate tests, plus a running pipecat pipeline that drops words sent while paused (`test_pause_silences_the_bot_in_a_running_pipeline`) |
| 8 | Talk balance from real diarization | Done offline | Speaker durations from the bot reach the balance tracker in the flow test |
| 9 | Talk ends and the bot leaves when time is up | Done | `test_talk_ends_and_bot_leaves_when_time_runs_out`, `test_timer_ends_the_talk_when_time_runs_out` |
| 10 | A failed bot launch can be retried | Done | `test_failed_bot_launch_leaves_the_talk_ready_to_retry` |
| 11 | Bot joins a real meeting and holds a conversation | **Not tested** | Needs MeetingBaas and OpenAI keys and someone to admit the bot |
| 12 | Interventions are spoken in the meeting | Done | Voice interventions are sent to the bot, which speaks them unless paused (`test_bot_speaks_interventions_and_pause_silences_it`, `SpeakInterventionTest`) |
| 13 | Talk ends if the bot is removed or the call ends | Done | MeetingBaas's end-of-call webhook ends the talk without a second removal (`test_talk_ends_when_meetingbaas_says_the_bot_is_out`) |
| 14 | Setup docs a new user can follow | Done, untried | `docs/diadi-setup.md` and `web/README.md`; nobody new has followed them yet |
| 15 | Only a talk's two people can see or run it | Done | Talk pages, summaries, controls and the live event stream need the creator's session or the partner's invite token (`test_only_the_two_people_can_see_or_run_a_talk`); the creator's session id and check-in answers never leave the server |
| 16 | Partners are people, not typed names | Done | Talks carry a partner id; the new-talk screen offers past partners and "Someone new" (`test_partners_are_people_not_just_names`). The creator's own name now shows on the invite |
| 17 | People hear about new follow-up notes | Done in the app; email needs a provider | Unread counts and badges (`test_both_people_follow_up_on_what_they_agreed`). Opt-in email needs a Resend account, key and sending domain |
| 18 | The cool-down offer can fire | Done offline | Bot-side tension scoring (`tests/test_tension.py`, `test_tension_sends_only_a_level_never_the_words`); untested on real speech |
| 19 | People can delete what Diadi kept | Done | The creator deletes a talk with its summary, follow-ups, notes, check-ins and email address (`test_the_creator_can_delete_a_talk_and_everything_kept_with_it`) . Deleting an account removes everything the person started and their side of talks they were invited to (`test_deleting_an_account_removes_what_is_yours`) |
| 20 | People stay themselves across devices | Done in the app; email needs a provider in production | Accounts with emailed one-time sign-in links, no passwords (`app/diadi_auth.py`). Signing in keeps the browser's talks; the invited partner can keep a talk on their account and find it in their own talk list and under Partners on any device; losing a device is fixed by asking for a new link; sign out, rename, change email (confirmed from the new address, with a note to the old one) and delete on the Account page (`test_signing_in_keeps_your_talks_on_any_device`, `test_the_partner_keeps_their_talks_with_an_account`, `test_changing_your_account_email`, `test_sign_in_links_are_limited_and_need_an_email_provider_in_production`). In production sign-in needs the same Resend key and sending domain as row 17, plus `DIADI_APP_URL` |

## Left for a product decision

- **Accounts are optional.** Sign-in is asked for first, with a way on
  without it. A first talk still works with no sign-in: the
  creator is their browser until they sign in, and the partner is their
  invite link until they keep the talk on an account.
- **Tension from tone of voice.** Today's scoring reads words only.
