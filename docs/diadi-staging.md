# Diadi staging

Where merged work runs before it goes live. `staging` is the default branch:
pull requests merge into it, and `production` is updated from it (see
[diadi-deploy.md](diadi-deploy.md#branches)).

- Web: https://diadi-staging-frontend-800153001723.us-central1.run.app
- Backend: https://diadi-staging-backend-800153001723.us-central1.run.app

Every push to `staging` runs `.github/workflows/deploy-staging.yml`, which
deploys both services and tests the branch beside them.

## Update it

Merge a pull request into `staging`. Never merge a pull request's branch in by
hand, and never force-push.

## What differs from production

- The database is a copy, in `gs://diadi-486721-staging-db`. Changes made in
  staging stay there, and production's later changes don't arrive.
- WhatsApp is off: no WAHA address, keys or network. (Profile pictures missing
  from the copy were fetched once by hand on 2026-12-21; a fresh copy needs it
  again until PR #80 is live in production.) Chats already brought in
  can be read, but no new messages, calls or imports arrive.
- The facilitator's cards show on its video (`DIADI_VIDEO_CARDS=on`), which
  production doesn't have yet. See [diadi-video-cards.md](diadi-video-cards.md).
- The weekly note is off and must stay off: the copy holds production's
  accounts, so it would email real people ([diadi-deploy.md](diadi-deploy.md#the-weekly-note)).
- Both services scale to zero, so the first visit after a quiet spell is slow.
- Staging never copies or deletes by itself anything for a call production
  made.
- Deleting a call copied from production deletes it here only: staging never
  asks MeetingBaas to delete a recording it didn't make
  ([diadi-recording.md](diadi-recording.md#deleting-a-call-deletes-its-recording)).
  It does for calls started on staging. Never set
  `DIADI_DELETE_OLD_RECORDINGS` here.
- Two talks at most at once. Talks, AI reads and sign-in emails are real and
  use the same MeetingBaas, OpenAI, Deepgram, Cartesia and Resend accounts.

## Take a fresh copy of production's data

Delete the backend first: while it runs it would write its own copy back.

```bash
P="--project=diadi-486721"
gcloud run services delete diadi-staging-backend --region=us-central1 $P
gcloud storage cp gs://diadi-486721-db-backup/diadi.db gs://diadi-486721-staging-db/staging.db $P
# then re-run the latest "Deploy staging" run on GitHub (Actions tab)
```

## Tear it down

This removes the staging site, not the branch. The next push to `staging` tries
to deploy it again, so turn off the "Deploy staging" workflow first.

```bash
P="--project=diadi-486721"
gcloud run services delete diadi-staging-frontend --region=us-central1 $P
gcloud run services delete diadi-staging-backend --region=us-central1 $P
gcloud storage rm --recursive gs://diadi-486721-staging-db $P
R=us-central1-docker.pkg.dev/diadi-486721/meeting-bot
gcloud artifacts docker images delete $R/diadi-staging-backend --delete-tags $P
gcloud artifacts docker images delete $R/diadi-staging-frontend --delete-tags $P
gcloud artifacts docker images delete $R/diadi-staging-frontend/cache --delete-tags $P
```
