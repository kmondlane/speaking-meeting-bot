# Deploying Diadi for real people

This is the production guide: what the deploy sets up, every setting and what
breaks without it, and the checklist to run before sharing the link. Local
development is in [diadi-setup.md](diadi-setup.md).

## How production fits together

```
browser ──► web app (Cloud Run, Next.js)  ──/api/*──►  backend (Cloud Run, FastAPI)
               same site: cookie is first-party          one instance, talks in memory
                                                          + SQLite copied to a bucket
MeetingBaas bot ──────────────── audio websocket + webhook ──► backend
```

- The browser only talks to the web app. The web app forwards `/api/*`
  (WebSockets included) to the backend (`web/next.config.mjs`). This keeps the
  session cookie first-party, which iPhone Safari requires: it blocks cookies
  between two `run.app` addresses.
- The backend runs as exactly one instance (`--max-instances=1`), because live
  talks are held in memory. That one instance handles up to
  `DIADI_MAX_ACTIVE_TALKS` talks at once (10 by default).
- Talks and accounts live in SQLite on the container's disk, copied every
  minute to a Cloud Storage bucket and restored on start. Without the bucket,
  every deploy or restart starts empty.

`.github/workflows/deploy-gcp.yml` runs on every push to the `production`
branch. `scripts/deploy_gcp.sh` does the same from a terminal.

## Branches

There are two long-lived branches:

| Branch | Deploys to | Changes arrive by |
|---|---|---|
| `staging` (default) | the staging site ([diadi-staging.md](diadi-staging.md)) | pull requests from short-lived branches |
| `production` | the live site | a pull request from `staging`, and nothing else |

1. Branch off `staging`: `feature/…`, `fix/…` or `chore/…` (CI checks the
   name). Open the pull request into `staging`.
2. Merge it once CI passes, and delete the branch. Staging deploys.
3. To go live, open a pull request from `staging` into `production` and merge
   it with a merge commit. Don't squash or rebase it: the two branches would
   stop sharing history. Production deploys.

An urgent fix takes the same route.

## Settings

Set by the deploy (no action needed): `DIADI_ENV=production`,
`BOT_API_ENABLED=false`, `DIADI_COOKIE_SAMESITE=lax`,
`DIADI_TRUSTED_PROXY_HOPS=2`, `BASE_URL`, `CORS_ALLOW_ORIGINS`,
`DIADI_APP_URL` (the web app's address unless you set your own),
`DIADI_DELETE_OLD_RECORDINGS=on` (production only: calls with no record of who
made their recording are production's own, so deleting one, or
the account that started it, deletes its recording for good; never set it where
a copy of production's database runs; see
[diadi-recording.md](diadi-recording.md)).

Secrets in Secret Manager:

| Secret | Required | Without it |
|---|---|---|
| `MEETING_BAAS_API_KEY` | yes | The facilitator can't join meetings. |
| `OPENAI_API_KEY` | yes | No facilitation, nudges or summaries. |
| `DEEPGRAM_API_KEY` | yes | The facilitator can't hear. |
| `CARTESIA_API_KEY` | yes | The facilitator can't speak. |
| `RESEND_API_KEY` | for sign-in | Nobody can sign in, and note emails are off. The rest of Diadi works without accounts. |
| `WEBHOOK_SECRET` | recommended | A new one is made on every start, so MeetingBaas calls for bots launched before a restart are refused. |
| `WAHA_API_KEY` | for WhatsApp | WhatsApp sync can't call WAHA. See [diadi-whatsapp.md](diadi-whatsapp.md). |
| `DIADI_CHAT_KEY` | for bringing people in from WhatsApp, and for choosing what a call keeps | Nothing is brought in: the picker says this Diadi has no key to keep messages with. No choice of what is kept is offered, and calls are recorded as before. A Fernet key (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`). Messages kept with it can't be read without it, so back it up; a new key makes them unreadable. The deploy mounts it when the secret exists. Create it without the key touching your screen or disk: `python -c "from cryptography.fernet import Fernet; import sys; sys.stdout.write(Fernet.generate_key().decode())" \| gcloud secrets create DIADI_CHAT_KEY --data-file=- --project=diadi-486721`. Never add a new version once messages or transcripts are kept. |
| `DIADI_DEPLOYMENT` | no | Cloud Run's service name (`K_SERVICE`) says which deployment made a call's recording, and only that one deletes it by itself ([diadi-recording.md](diadi-recording.md)). Set it only if a service is renamed. |
| `DIADI_TEXT_MODEL_KEY` | only with `DIADI_TEXT_MODEL_URL`, when that server wants a key | That server is asked without one. OpenAI's key is never sent to it. |
| `DIADI_AWS_ROLE` | with `DIADI_BEDROCK_PROJECT` | The deploy fails, and the version before it keeps running. The AWS role Diadi signs in as; see [diadi-gemma.md](diadi-gemma.md). |
| `DIADI_GEMMA_PEOPLE_PRODUCTION` (staging: `DIADI_GEMMA_PEOPLE`) | no | Nobody's chats go to Amazon from that site, whatever else is set, and its deploy says so. Each site reads its own as `DIADI_GEMMA_PEOPLE`. The ids of the people whose may, or `everyone`; see [diadi-gemma.md](diadi-gemma.md#for-a-few-people-first). |
| `WAHA_WEBHOOK_HMAC_KEY` | for WhatsApp | Every WhatsApp event is refused, so messages written in WhatsApp never reach Diadi. |

Repository variables (GitHub, Settings, Secrets and variables, Actions,
Variables):

| Variable | Required | Without it |
|---|---|---|
| `DIADI_BACKUP_BUCKET` | yes, for real use | Talks, partners and accounts are lost on every deploy. |
| `DIADI_EMAIL_FROM` | for sign-in | Same as `RESEND_API_KEY`. An address on a domain verified in Resend, like `Diadi <hello@yourdomain.com>`. |
| `DIADI_APP_URL` | only with a custom domain | The `run.app` address is the one address: links point at it, and pages opened on another name go there ([diadi-sign-in.md](diadi-sign-in.md)). |
| `DIADI_MAX_ACTIVE_TALKS` | no | Cap of 10 talks at once. |
| `WAHA_URL` | no | WhatsApp sync is off (the card is hidden). WAHA has to run somewhere always on; see [diadi-whatsapp.md](diadi-whatsapp.md). |
| `DIADI_WHATSAPP_OWNERS` | with `WAHA_URL` | Nobody can link the phone from the account page. Comma-separated emails of the owner's own accounts. |
| `DIADI_VPC_NETWORK`, `DIADI_VPC_SUBNET` | no | `default`. The network and subnet of WAHA's VM; with `WAHA_URL` set the backend runs as gen2 with Direct VPC egress (private ranges only) to reach it. |
| `DIADI_CHAT_IMPORT` | no | Bringing people in from WhatsApp is on. Set to `off` to switch it off; the picker and import routes then answer 404. |
| `DIADI_LIVE_SYNC` | no | Chats brought in from WhatsApp stay current by themselves (webhook plus a sweep every `DIADI_LIVE_SYNC_MINUTES`, default 10). Set to `off` for "Sync again" only. See docs/diadi-whatsapp.md, "Live sync". |
| `DIADI_CHAT_ANALYSIS` | no | Diadi reads the chats people bring in and shows them (only them) an insight, next steps, a summary, a goal and the moments that mattered, each citing its messages. Set to `off` to switch only this off; `DIADI_CHAT_IMPORT=off` switches it off too. Needs a text model ([diadi-text-model.md](diadi-text-model.md)). The legal read on analysing the other person's messages is still open. |
| `DIADI_MESSAGE_DRAFTS` | no | Diadi's read also suggests messages to send next, shown only to the person who brought the chat in; Diadi never sends them. Set to `off` to switch suggested messages off and keep the rest of the read. See docs/DIADI_PRD.md, section 2.1. |
| `DIADI_TEXT_MODEL` | before 14 January 2027 | `gpt-4o`, which OpenAI shuts off that day. The model that reads chats, suggests messages, helps prepare and rehearse, and writes call summaries. See [diadi-text-model.md](diadi-text-model.md). |
| `DIADI_TEXT_MODEL_URL`, `DIADI_TEXT_MODEL_EFFORT` | no | OpenAI, and the model's own default. Where that model runs, and how hard it thinks first; same page. |
| `DIADI_SAFETY_MODEL`, `DIADI_BEDROCK_PROJECT` | with an address at Amazon | The deploy stops and says which is missing (`DIADI_TEXT_MODEL` too), and the version before it keeps running. See [diadi-gemma.md](diadi-gemma.md). |
| `DIADI_TEXT_MODEL_LIVE` | no | With `DIADI_TEXT_MODEL_URL` set, a production release ignores the text model's settings and stays on `gpt-4o`; staging uses them. `yes` lets production use them too. |
| `WHATSAPP_MAX_NEW_GROUPS_PER_DAY` | no | Cap of 20 new WhatsApp groups a day. |
| `WHATSAPP_MIN_SECONDS_BETWEEN_MESSAGES` | no | 3 seconds between messages to one group. |

## The weekly note

People signed in can turn on a Monday email in Settings. It says how many
dates are coming up in the next 7 days, how many people it has been quiet
with, and how many messages and requests for a call are waiting, with a link
to Home. No names, message words or statuses; muted people and anyone who may
be at risk are left out; a week with nothing sends nothing. Every note has a
stop link that works signed out, and one-click unsubscribe headers.

It is **off**, and Settings doesn't offer it, until all of these exist. No
deploy file sets them yet, so this is the owner's to do:

1. A sending domain verified in Resend, with `RESEND_API_KEY` and
   `DIADI_EMAIL_FROM` set as above. Without it mail only reaches the Resend
   account's own address.
2. A secret, `DIADI_REMINDERS_TOKEN`, readable by the backend's service
   account: a long random string, made without it touching your screen:
   `python -c "import secrets,sys; sys.stdout.write(secrets.token_urlsafe(32))" | gcloud secrets create DIADI_REMINDERS_TOKEN --data-file=- --project=diadi-486721`
3. On the **production** backend only, `DIADI_REMINDERS=on` and that secret.
   The deploy replaces the service's settings every time, so add both to
   `.github/workflows/deploy-gcp.yml` (and `scripts/deploy_gcp.sh`), not by
   hand in Cloud Run.
4. An hourly Cloud Scheduler job (enable the Cloud Scheduler API first) that
   posts to the backend with the token in the `x-reminders-token` header:

   ```bash
   gcloud scheduler jobs create http diadi-weekly-note \
     --project=diadi-486721 --location=us-central1 \
     --schedule="7 * * * *" --http-method=POST \
     --uri="https://<backend address>/weekly-note/send" \
     --headers="x-reminders-token=$(gcloud secrets versions access latest \
       --secret=DIADI_REMINDERS_TOKEN --project=diadi-486721)" \
     --attempt-deadline=10m
   ```

   The job keeps the header, so whoever can view Scheduler jobs in the project
   can read the token. All it can do is run the send.

**Never set `DIADI_REMINDERS=on` on staging, and never give staging a job.**
Staging holds a copy of production's accounts and sends through the same
Resend account: it would email real people.

The caller runs every hour; a note goes to someone on Monday between 08:00 and
20:00 in their own time zone, the later hours catching up after a missed or
failed run. A week is taken before sending and given back if sending fails.
The database copy can lag by a minute, so each send also carries an
idempotency key, which stops Resend sending it twice.

The stop link is the web app's `/api/weekly-note/stop`, so it needs the web
app to forward `/api`, as both deploys do.

On every start the backend logs one warning per missing setting
(`Production setting missing: ...`), so the Cloud Run logs show what's left.

## What protects real users

- Production is the default. Development behaviour (sign-in link on screen,
  starting a talk without the partner's consent) only happens with
  `DIADI_ENV=development`.
- The upstream `/bots`, `/personas` and `/docs` endpoints are off, so nobody
  can launch bots on this server's keys. `/health/detailed` needs the
  `x-admin-token` header when `DIADI_ADMIN_TOKEN` is set.
- A talk's bot starts only after the partner accepts. Per browser and per
  address there are hourly limits on new talks, started talks and sign-in
  emails, and a cap on talks running at once. Meeting links must be Google
  Meet, Zoom or Teams over https.
- The bot's own ids never reach the browser, and the internal bot socket needs
  a per-process token, so nobody else can listen to a talk's audio.
- A sign-in link opened in a different browser from the one that asked for it
  shows whose account it is and asks first, and never moves that browser's
  talks.
- A sign-in ends on the server after 30 days unused or 180 days in all, and
  people can sign out any device from Settings
  ([diadi-sign-in.md](diadi-sign-in.md)).
- Either person can pause or end the facilitator.
- WhatsApp numbers are kept only for people who opted in to a pair's
  WhatsApp chat, never logged or shown to the other person, and deleted on
  opt-out and with the talk. The linked WhatsApp number runs on an
  unofficial client and can be banned; see [diadi-whatsapp.md](diadi-whatsapp.md).
- MeetingBaas records and transcribes every call: the sound, or the picture
  too, as chosen when it is set up. A call can't start until both people agree
  to that, and Diadi says it in the meeting for anyone else. Diadi keeps an
  encrypted copy of the transcript for the chosen time, and asks MeetingBaas to
  delete what it holds (straight after copying for "Transcript only", else when
  the days are up or the call is deleted). See
  [diadi-recording.md](diadi-recording.md), with what isn't covered or
  confirmed. The AI providers receive the audio to do their work.
- Logs never hold what people say or a talk's goal. The bot logs spoken
  words only when an operator sets `SPEAKING_LOG_HEARD=1`, and never for a
  Diadi talk; entry messages are logged by length only.
- Invite and sign-in tokens are kept out of the access log; meeting links are
  logged by host only. Pages can't be framed and send no Referer.

## Known limits

- One backend instance. Past `DIADI_MAX_ACTIVE_TALKS` talks at once, people
  are asked to try again in a few minutes. Raise the cap only after watching
  memory and CPU in a busy hour.
- Limits are kept in memory, so a restart resets them. Someone who calls the
  backend address directly (not through the web app) can make the per-address
  limit count the wrong address, and a new browser each time gets past the
  per-browser ones. What is spent has limits that count neither: the cap on
  bots running at once, and per hour the model calls people ask for about one
  call or person (`DIADI_LIMIT_MODEL_CALLS_EACH`, 200) and in all
  (`DIADI_LIMIT_MODEL_CALLS_TOTAL`, 600), and the chats read
  (`DIADI_LIMIT_CHAT_READS_TOTAL`, 300; more wait their turn). For any limit,
  0 means none. Keep a spending limit on the provider accounts as well.
- Long talks: Cloud Run closes a request after 60 minutes, so a live screen
  open longer than that reconnects on its own.
- If the live screen can't reconnect within about 30 seconds (five tries), it
  shows a Reconnect button, and tries again by itself when the network comes
  back or the tab is shown again.

## What CI proves before a deploy

The "End-to-end (production containers)" job builds both images exactly as
the deploy does, runs them in production mode behind a local HTTPS proxy (as
Cloud Run's front end is), and walks two people through Diadi in Chromium
(desktop) and WebKit (iPhone 13): emailed sign-in, a whole talk with the bot,
pause and resume from both sides, the summary, follow-ups and note emails,
check-ins and the shared health status, a redeploy that restores from the
backup, an email change and deleting accounts and talks. It also checks the
web app's security headers and that the backend hides its bot API and docs.

Stand-ins in that job: MeetingBaas (creating and removing the meeting bot),
the bot process itself (speech-to-text, voice and the talking model; the test
plays the bot over the real websocket), and Resend (the
app sends real Resend requests to a local inbox). The backup folder is a
local mount, not a Cloud Storage bucket. Everything else is the real code.

## Pre-launch checklist

Run it top to bottom. Nothing here is automated: each step is yours, and
each one says how you know it's done.

Before the first deploy:

1. Rotate the two ngrok tokens (the one shared in chat and the one in
   `config/ngrok/config.yml` in this repo's history). The working tree holds
   no token, and `tests/test_no_secrets_in_tree.py` fails CI if one comes
   back. Removing the old token from git history is a separate choice.
2. In Secret Manager, check the four required secrets are there
   (`MEETING_BAAS_API_KEY`, `OPENAI_API_KEY`, `DEEPGRAM_API_KEY`,
   `CARTESIA_API_KEY`) and create `RESEND_API_KEY` and `WEBHOOK_SECRET`.
3. Add the `DIADI_BACKUP_BUCKET` and `DIADI_EMAIL_FROM` repository variables.
4. Give the deploy's service account access to the bucket (Storage Object
   Admin on that bucket) and to read secrets (Secret Manager Secret Accessor).
5. Set a budget alert in Google Cloud and spending limits in MeetingBaas,
   OpenAI, Deepgram and Cartesia.
6. Check how long MeetingBaas keeps recordings and transcripts on our plan, and
   each AI provider's data retention settings. People choose 7, 30 or 90 days
   or until they delete it, and are told MeetingBaas may delete sooner. Then
   make one real "Transcript only" call, with video cards on if they will be,
   and check that Diadi is heard, the transcript appears on the call's page and
   MeetingBaas shows the files deleted.

Deploy: merge a pull request from `staging` into `production`.
The workflow builds and deploys both services.

After deploying, on a phone and a laptop:

1. Cloud Run logs for the backend show no `Production setting missing` lines.
2. From any computer, run
   `python scripts/diadi_smoke.py https://<web> https://<backend>`. It checks
   that both services answer, the web app forwards `/api`, the security
   headers are set and the bot API and docs answer 404. It sends no email and
   starts no talk. CI runs the same script against the production containers.
3. On an iPhone in Safari: sign in with an emailed link, start a talk, and
   check the talk is still there after closing and reopening Safari.
4. Two real people, two devices: create a talk, the partner accepts from the
   invite, start it with a Google Meet link, admit the bot, talk for a few
   minutes, pause and resume from both sides, end it, and read the summary on
   both sides.
5. Redeploy (re-run the latest "Deploy production" run on GitHub), then check that talk is still
   listed. That proves the bucket backup.
6. Delete a test account from the account page and check its talks are gone.
7. Run the real-meeting rehearsal below. Share the link only after it passes.

## Rehearse with a real meeting before launch

CI never joins a real call: MeetingBaas, speech, voice and the model are
stand-ins there. So run one real talk end to end before sharing the link.
It uses your MeetingBaas, OpenAI, Deepgram and Cartesia keys and costs a few
minutes of each.

1. Two people, two devices, one Google Meet link you own.
2. On the deployed app (or locally per [diadi-setup.md](diadi-setup.md) with
   `DIADI_ENV=production`), person A signs in, creates a talk with the Meet
   link and sends the invite. Person B opens it and accepts.
3. A starts the talk. Within about a minute the facilitator asks to join the
   Meet: admit it.
4. Check, writing down what you see:
   - the facilitator introduces itself and says how to call on it;
   - it stays quiet while you talk to each other, and answers when one of you
     says "Diadi" (try it in both voices);
   - the live screen shows who is speaking and the speaking timers move;
   - with Silence Detection on, both stay quiet for about 15 seconds and a
     nudge appears on screen;
   - pause from A's screen silences it; resume from B's invite page brings
     it back;
   - End on A's screen makes the facilitator leave the Meet.
5. Read the summary, write down an agreement, add a follow-up note, and check
   in.
6. Delete the talk, then check the invite link says it's no longer valid.

If the facilitator never asks to join, the backend logs show the MeetingBaas
reply; the usual causes are a missing key or a `BASE_URL` MeetingBaas can't
reach.

Rolling back: in Cloud Run, open the service, Revisions, and send all traffic
to the previous revision. Do that for both services.
