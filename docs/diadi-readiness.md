# Diadi: what "fully usable" means, and where it stands

Last checked: 2026-12-12, on branch `feature/diadi-on-upstream` (PR #3).

"Fully usable" here means a new person can deploy Diadi from this repo, start a
talk from the web app, have the bot join a real meeting and facilitate it, and
trust it to stop on time and recover from the common failures, without the
original author's machine or help.

| # | Bar | Status | How it was checked |
|---|-----|--------|--------------------|
| 1 | Backend builds and its tests pass from a clean checkout | Done | CI "Lint and test": ruff + full pytest suite |
| 2 | Frontend builds from a clean checkout | Done | `web/src/lib` was never committed, so it was rewritten from how the pages use it and from the backend's `/talks` models. CI "Web app build" runs `npm ci`, `next build` (with lint) and `tsc` |
| 3 | Deploy from the repo, not a laptop | Partly | `deploy-gcp.yml` runs on pushes to `gcp-deployment` only and has never run on GitHub; past deploys used `scripts/deploy_gcp.sh` by hand |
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
