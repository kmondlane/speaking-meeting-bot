# Running Diadi

Diadi is two services: the Python backend in this repo's root (the Meeting
BaaS speaking bot plus Diadi's `/talks` API) and the Next.js web app in `web/`.
A talk's bot joins a real Google Meet, Zoom or Teams call through MeetingBaas,
so the backend has to be reachable from the internet (ngrok locally, Cloud Run
in production).

## What you need

- A MeetingBaas API key and an OpenAI key (plus whichever speech-to-text and
  voice keys `env.example` asks for).
- Python 3.11 with Poetry, Node 20 or newer, and ngrok for local runs.

## Run it locally

1. Backend settings: `cp env.example .env`, then set at least
   ```
   MEETING_BAAS_API_KEY=...
   OPENAI_API_KEY=...
   PORT=7014
   CORS_ALLOW_ORIGINS=http://localhost:3000
   ```
   The MeetingBaas key stays on the server; the web app never sees it.
2. Backend install (once), as in the main README:
   ```
   poetry install
   poetry run python -m grpc_tools.protoc --proto_path=./protobufs --python_out=./protobufs frames.proto
   ```
3. Start the backend with an ngrok tunnel, so MeetingBaas can reach it:
   ```
   ngrok http 7014
   poetry run python app/main.py --local-dev
   ```
4. Web app settings: create `web/.env.local` with
   ```
   NEXT_PUBLIC_API_URL=http://localhost:7014
   NEXT_PUBLIC_WS_URL=ws://localhost:7014
   ```
5. Start the web app:
   ```
   cd web
   npm ci
   npm run dev
   ```
6. Open http://localhost:3000, create a talk with a Meet link, and start it.
   In development the talk skips the partner's consent step, so one person
   can test it. Admit the bot when it asks to join the meeting.

## Deploy to Google Cloud Run

`scripts/deploy_gcp.sh` builds and deploys both services and wires them
together: the backend gets `BASE_URL`, `DIADI_ENV=production` (secure,
cross-site session cookie) and `CORS_ALLOW_ORIGINS` set to the web app's URL;
the web app is built with the backend's URL. API keys come from Secret
Manager. `.github/workflows/deploy-gcp.yml` does the same on every push to the
`gcp-deployment` branch.

### Sign-in (accounts)

People can sign in with an emailed one-time link so their talks follow them
to any device. In production that needs three settings on the backend:
`RESEND_API_KEY`, `DIADI_EMAIL_FROM` (an address on a domain verified in
Resend) and `DIADI_APP_URL` (the web app's address, which the link points
to). Without them the app still works without accounts, and the sign-in
form answers that sign-in isn't set up. Locally (`DIADI_ENV=development`)
the link is shown on screen instead of emailed.

## What a talk does

- **Start:** the bot joins the call and facilitates toward the talk's goal.
- **Balance:** speaking time per person comes from MeetingBaas's speaker
  labels and shows live in the web app.
- **Interventions:** nudges appear in the web app; voice ones (for example,
  inviting a quiet person in) are also spoken by the bot if the talk allows
  the facilitator to interrupt.
- **Pause / resume:** pausing silences the bot until you resume.
- **End:** the talk ends when you press End, when its time runs out, or when
  the bot leaves the call for any reason; then the summary is written.

## Tests

`poetry run pytest tests` runs everything offline, including whole talks with
MeetingBaas and the bot process faked (`tests/test_diadi_flow.py`). CI also
builds the web app from a clean checkout.
