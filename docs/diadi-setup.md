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
   DIADI_ENV=development
   ```
   `DIADI_ENV=development` matters: the server assumes production otherwise
   (secure cookies, no on-screen sign-in link, no consent shortcut).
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
   (Production instead builds with `NEXT_PUBLIC_API_URL=/api` and
   `DIADI_BACKEND_URL`, so the web app forwards API calls; CI does the same.)
5. Start the web app:
   ```
   cd web
   npm ci
   npm run dev
   ```
6. Open http://localhost:3000, create a talk with a Meet link, and start it.
   In development the talk skips the partner's consent step, so one person
   can test it. Admit the bot when it asks to join the meeting.

## WhatsApp (optional)

Diadi can keep a pair's messages between talks in a WhatsApp group of the
two of them, once both opt in. It needs WAHA, a self-hosted WhatsApp gateway,
in Docker next to the backend: `docker compose -f docker-compose.waha.yml up
-d`, then scan the QR code in WAHA's dashboard with the phone for Diadi's own
number. Exact steps, settings and the risk to that number:
[diadi-whatsapp.md](diadi-whatsapp.md). Without `WAHA_URL` the feature is
off and nothing else changes.

## Deploy to Google Cloud Run

See [diadi-deploy.md](diadi-deploy.md): what the deploy sets up, every
setting and what breaks without it, and the pre-launch checklist. In short,
`.github/workflows/deploy-gcp.yml` deploys both services on every push to the
`gcp-deployment` branch, and `scripts/deploy_gcp.sh` does the same by hand.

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
