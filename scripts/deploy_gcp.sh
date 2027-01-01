#!/usr/bin/env bash
set -euo pipefail

#
# Deploy Speaking Meeting Bot to GCP Cloud Run
#
# Prerequisites:
#   1. gcloud CLI installed and authenticated: gcloud auth login
#   2. GCP project with billing enabled
#   3. Enable required APIs:
#        gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com cloudbuild.googleapis.com
#   4. Create Artifact Registry repository (once):
#        gcloud artifacts repositories create meeting-bot --repository-format=docker --location=us-central1
#   5. Create secrets in Secret Manager (once):
#        echo -n "your-key" | gcloud secrets create MEETING_BAAS_API_KEY --data-file=-
#        echo -n "your-key" | gcloud secrets create OPENAI_API_KEY --data-file=-
#        echo -n "your-key" | gcloud secrets create CARTESIA_API_KEY --data-file=-
#        echo -n "your-key" | gcloud secrets create DEEPGRAM_API_KEY --data-file=-
#      Optional, used when present: RESEND_API_KEY (sign-in emails),
#      WEBHOOK_SECRET (any long random string) and DIADI_CHAT_KEY (a Fernet
#      key for chats brought in from WhatsApp; see docs/diadi-deploy.md),
#      WAHA_API_KEY and WAHA_WEBHOOK_HMAC_KEY (WhatsApp).
#   6. Optional environment: DIADI_BACKUP_BUCKET, DIADI_EMAIL_FROM,
#      DIADI_APP_URL, DIADI_MAX_ACTIVE_TALKS, and for WhatsApp WAHA_URL,
#      DIADI_WHATSAPP_OWNERS, DIADI_VPC_NETWORK, DIADI_VPC_SUBNET.
#      See docs/diadi-deploy.md and docs/diadi-whatsapp.md.
#
# Usage:
#   ./scripts/deploy_gcp.sh                          # Deploy both services
#   ./scripts/deploy_gcp.sh --backend-only            # Deploy backend only
#   ./scripts/deploy_gcp.sh --frontend-only           # Deploy frontend only
#

# ─── Configuration ───────────────────────────────────────────────────────────
PROJECT_ID="${GCP_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${GCP_REGION:-us-central1}"
REPO="meeting-bot"
BACKEND_SERVICE="meeting-bot-backend"
FRONTEND_SERVICE="meeting-bot-frontend"
REGISTRY="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}"

# ─── Parse arguments ────────────────────────────────────────────────────────
DEPLOY_BACKEND=true
DEPLOY_FRONTEND=true

for arg in "$@"; do
  case $arg in
    --backend-only)  DEPLOY_FRONTEND=false ;;
    --frontend-only) DEPLOY_BACKEND=false ;;
    *) echo "Unknown argument: $arg"; exit 1 ;;
  esac
done

echo "=== GCP Cloud Run Deployment ==="
echo "Project:  ${PROJECT_ID}"
echo "Region:   ${REGION}"
echo "Registry: ${REGISTRY}"
echo ""

# ─── Deploy Backend ─────────────────────────────────────────────────────────
if [ "$DEPLOY_BACKEND" = true ]; then
  echo ">>> Building backend image..."
  gcloud builds submit \
    --tag "${REGISTRY}/${BACKEND_SERVICE}" \
    --timeout=1200 \
    .

  echo ">>> Deploying backend to Cloud Run..."
  # Same production settings as .github/workflows/deploy-gcp.yml; see
  # docs/diadi-deploy.md for each one.
  ENV_VARS="PORT=7014,DIADI_ENV=production,BOT_API_ENABLED=false,DIADI_COOKIE_SAMESITE=lax,DIADI_TRUSTED_PROXY_HOPS=2"
  ENV_VARS="${ENV_VARS},DIADI_MAX_ACTIVE_TALKS=${DIADI_MAX_ACTIVE_TALKS:-10}"
  # Production only (docs/diadi-recording.md).
  ENV_VARS="${ENV_VARS},DIADI_DELETE_OLD_RECORDINGS=on"
  BACKUP_FLAGS=()
  if [ -n "${DIADI_BACKUP_BUCKET:-}" ] || [ -n "${WAHA_URL:-}" ]; then
    BACKUP_FLAGS+=(--execution-environment=gen2)
  fi
  if [ -n "${DIADI_BACKUP_BUCKET:-}" ]; then
    BACKUP_FLAGS+=(
      --add-volume="name=diadi-data,type=cloud-storage,bucket=${DIADI_BACKUP_BUCKET}"
      --add-volume-mount="volume=diadi-data,mount-path=/mnt/diadi"
    )
    ENV_VARS="${ENV_VARS},DIADI_DB_BACKUP_PATH=/mnt/diadi/diadi.db"
  else
    echo "WARNING: DIADI_BACKUP_BUCKET not set; talks are lost on every deploy."
  fi
  if [ -n "${DIADI_EMAIL_FROM:-}" ]; then
    ENV_VARS="${ENV_VARS},DIADI_EMAIL_FROM=${DIADI_EMAIL_FROM}"
  fi
  # WhatsApp: WAHA's VM has no public address; reach it through the VPC.
  if [ -n "${WAHA_URL:-}" ]; then
    ENV_VARS="${ENV_VARS},WAHA_URL=${WAHA_URL}"
    BACKUP_FLAGS+=(
      --network="${DIADI_VPC_NETWORK:-default}"
      --subnet="${DIADI_VPC_SUBNET:-default}"
      --vpc-egress=private-ranges-only
    )
  fi
  # The text model (docs/diadi-text-model.md). Only what is set here, so a
  # run by hand never clears what the workflow set.
  if [ -n "${DIADI_TEXT_MODEL_URL:-}" ] && [ "${DIADI_TEXT_MODEL_LIVE:-}" != "yes" ]; then
    echo "ERROR: DIADI_TEXT_MODEL_URL needs DIADI_TEXT_MODEL_LIVE=yes; see docs/diadi-gemma.md"
    exit 1
  fi
  # As in deploy-gcp.yml: at Amazon each of these is needed.
  if [[ "${DIADI_TEXT_MODEL_URL:-}" =~ ^https?://[^/]*(\.aws|\.amazonaws\.com)(:|/|$) ]]; then
    for NAME in DIADI_TEXT_MODEL DIADI_SAFETY_MODEL DIADI_BEDROCK_PROJECT; do
      if [ -z "${!NAME:-}" ]; then
        echo "ERROR: ${NAME} isn't set, and DIADI_TEXT_MODEL_URL is Amazon's; see docs/diadi-gemma.md"
        exit 1
      fi
    done
  fi
  for NAME in DIADI_TEXT_MODEL DIADI_TEXT_MODEL_URL DIADI_TEXT_MODEL_EFFORT \
    DIADI_SAFETY_MODEL DIADI_BEDROCK_PROJECT; do
    if [ -n "${!NAME:-}" ]; then
      ENV_VARS="${ENV_VARS},${NAME}=${!NAME}"
    fi
  done
  # Owners is a comma-separated list, so switch gcloud's separator to |.
  ENV_VARS="^|^${ENV_VARS//,/|}"
  if [ -n "${DIADI_WHATSAPP_OWNERS:-}" ]; then
    ENV_VARS="${ENV_VARS}|DIADI_WHATSAPP_OWNERS=${DIADI_WHATSAPP_OWNERS}"
  fi
  SECRETS="MEETING_BAAS_API_KEY=MEETING_BAAS_API_KEY:latest,OPENAI_API_KEY=OPENAI_API_KEY:latest,CARTESIA_API_KEY=CARTESIA_API_KEY:latest,DEEPGRAM_API_KEY=DEEPGRAM_API_KEY:latest"
  for NAME in RESEND_API_KEY WEBHOOK_SECRET DIADI_CHAT_KEY WAHA_API_KEY WAHA_WEBHOOK_HMAC_KEY; do
    if gcloud secrets describe "${NAME}" >/dev/null 2>&1; then
      SECRETS="${SECRETS},${NAME}=${NAME}:latest"
    else
      echo "WARNING: secret ${NAME} not found; see docs/diadi-deploy.md"
    fi
  done
  # Whenever they exist: the service may already have the address this key or
  # role is for, and without an address neither is used.
  for NAME in DIADI_TEXT_MODEL_KEY DIADI_AWS_ROLE; do
    if gcloud secrets describe "${NAME}" >/dev/null 2>&1; then
      SECRETS="${SECRETS},${NAME}=${NAME}:latest"
    fi
  done
  # Whose chats may go to Amazon: the live site's own list, never staging's.
  # These secrets replace all there were, so left out it would become nobody.
  if gcloud secrets describe DIADI_GEMMA_PEOPLE_PRODUCTION >/dev/null 2>&1; then
    SECRETS="${SECRETS},DIADI_GEMMA_PEOPLE=DIADI_GEMMA_PEOPLE_PRODUCTION:latest"
  else
    echo "WARNING: secret DIADI_GEMMA_PEOPLE_PRODUCTION not found; nobody's chats go to Amazon"
  fi

  gcloud run deploy "${BACKEND_SERVICE}" "${BACKUP_FLAGS[@]}" \
    --image "${REGISTRY}/${BACKEND_SERVICE}" \
    --region "${REGION}" \
    --platform managed \
    --allow-unauthenticated \
    --min-instances=1 \
    --max-instances=1 \
    --memory=2Gi \
    --cpu=2 \
    --timeout=3600 \
    --concurrency=100 \
    --session-affinity \
    --set-secrets="${SECRETS}" \
    --update-env-vars="${ENV_VARS}"

  BACKEND_URL=$(gcloud run services describe "${BACKEND_SERVICE}" \
    --region "${REGION}" \
    --format="value(status.url)")

  echo ""
  echo "Backend deployed: ${BACKEND_URL}"

  # Update BASE_URL so the backend knows its own public URL
  gcloud run services update "${BACKEND_SERVICE}" \
    --region "${REGION}" \
    --update-env-vars="BASE_URL=${BACKEND_URL},DIADI_ENV=production"

  echo "Backend BASE_URL set to: ${BACKEND_URL}"
  echo ""
fi

# ─── Deploy Frontend ────────────────────────────────────────────────────────
if [ "$DEPLOY_FRONTEND" = true ]; then
  # Resolve backend URL if not already set
  if [ -z "${BACKEND_URL:-}" ]; then
    BACKEND_URL=$(gcloud run services describe "${BACKEND_SERVICE}" \
      --region "${REGION}" \
      --format="value(status.url)")
  fi

  # The browser calls /api on the web app, which forwards to the backend
  # (web/next.config.mjs), so the session cookie is first-party on iPhones.
  echo ">>> Building frontend image (forwarding /api to ${BACKEND_URL})..."
  gcloud builds submit \
    --config=web/cloudbuild.yaml \
    --timeout=1200 \
    --substitutions="_IMAGE=${REGISTRY}/${FRONTEND_SERVICE},_NEXT_PUBLIC_API_URL=/api,_NEXT_PUBLIC_WS_URL=,_DIADI_BACKEND_URL=${BACKEND_URL}" \
    web/

  echo ">>> Deploying frontend to Cloud Run..."
  gcloud run deploy "${FRONTEND_SERVICE}" \
    --image "${REGISTRY}/${FRONTEND_SERVICE}" \
    --region "${REGION}" \
    --platform managed \
    --allow-unauthenticated \
    --min-instances=0 \
    --max-instances=3 \
    --memory=512Mi \
    --cpu=1 \
    --timeout=3600

  FRONTEND_URL=$(gcloud run services describe "${FRONTEND_SERVICE}" \
    --region "${REGION}" \
    --format="value(status.url)")

  # Links in invites and emails point at the web app (or DIADI_APP_URL, a
  # custom domain); its origin is the one the events socket accepts.
  gcloud run services update "${BACKEND_SERVICE}" \
    --region "${REGION}" \
    --update-env-vars="CORS_ALLOW_ORIGINS=${FRONTEND_URL},DIADI_APP_URL=${DIADI_APP_URL:-$FRONTEND_URL}"

  # One address: the web app sends its other names there (docs/diadi-sign-in.md).
  gcloud run services update "${FRONTEND_SERVICE}" \
    --region "${REGION}" --project="${PROJECT_ID}" \
    --update-env-vars="DIADI_APP_URL=${DIADI_APP_URL:-$FRONTEND_URL}"

  echo ""
  echo "Frontend deployed: ${FRONTEND_URL}"
fi

# ─── Summary ─────────────────────────────────────────────────────────────────
echo ""
echo "=== Deployment Complete ==="
if [ "$DEPLOY_BACKEND" = true ]; then
  echo "Backend:  ${BACKEND_URL}"
  echo "  Health: ${BACKEND_URL}/health"
  echo "  Docs:   ${BACKEND_URL}/docs"
fi
if [ "$DEPLOY_FRONTEND" = true ]; then
  echo "Frontend: ${FRONTEND_URL}"
fi
echo ""
echo "To view logs:"
echo "  gcloud run services logs read ${BACKEND_SERVICE} --region ${REGION}"
echo "  gcloud run services logs read ${FRONTEND_SERVICE} --region ${REGION}"
