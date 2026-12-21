#!/usr/bin/env bash
# One-time project setup. Safe to re-run: existing resources are skipped.
#
# Usage: PROJECT_ID=my-proj GITHUB_REPO=owner/repo ./infra/bootstrap.sh
set -euo pipefail

: "${PROJECT_ID:?set PROJECT_ID}"
: "${GITHUB_REPO:?set GITHUB_REPO as owner/repo}"
REGION="${REGION:-asia-south1}"
RUNTIME_SA="metrics-agent-runtime@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOYER_SA="github-deployer@${PROJECT_ID}.iam.gserviceaccount.com"

step() { printf '\n==> %s\n' "$*"; }
exists() { "$@" >/dev/null 2>&1; }

gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format 'value(projectNumber)')

step "Enabling APIs"
gcloud services enable \
  run.googleapis.com artifactregistry.googleapis.com aiplatform.googleapis.com \
  bigquery.googleapis.com iam.googleapis.com iamcredentials.googleapis.com \
  sts.googleapis.com containerscanning.googleapis.com \
  logging.googleapis.com monitoring.googleapis.com

step "Artifact Registry repo 'agents' (with automatic vulnerability scanning)"
exists gcloud artifacts repositories describe agents --location "$REGION" \
  || gcloud artifacts repositories create agents --repository-format docker \
       --location "$REGION" --description "Agent container images" \
       --labels app=metrics-agent
# Keep the 10 newest images, delete anything older than 30 days.
gcloud artifacts repositories set-cleanup-policies agents --location "$REGION" \
  --policy "$(dirname "$0")/cleanup-policy.json" --no-dry-run --quiet >/dev/null

step "Runtime service account (what the Cloud Run service runs as)"
exists gcloud iam service-accounts describe "$RUNTIME_SA" \
  || gcloud iam service-accounts create metrics-agent-runtime --display-name "Metrics agent runtime"
for role in roles/aiplatform.user roles/bigquery.jobUser; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --condition None --quiet \
    --member "serviceAccount:${RUNTIME_SA}" --role "$role" >/dev/null
done

step "Deployer service account (what GitHub Actions acts as)"
exists gcloud iam service-accounts describe "$DEPLOYER_SA" \
  || gcloud iam service-accounts create github-deployer --display-name "GitHub Actions deployer"
for role in roles/run.admin roles/artifactregistry.writer roles/run.invoker; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --condition None --quiet \
    --member "serviceAccount:${DEPLOYER_SA}" --role "$role" >/dev/null
done
# Deployer may attach the runtime SA to services, and nothing more.
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_SA" --quiet \
  --member "serviceAccount:${DEPLOYER_SA}" --role roles/iam.serviceAccountUser >/dev/null

step "Workload Identity Federation for GitHub (no JSON keys)"
exists gcloud iam workload-identity-pools describe github --location global \
  || gcloud iam workload-identity-pools create github --location global \
       --display-name "GitHub Actions"
exists gcloud iam workload-identity-pools providers describe github-oidc \
       --workload-identity-pool github --location global \
  || gcloud iam workload-identity-pools providers create-oidc github-oidc \
       --workload-identity-pool github --location global \
       --issuer-uri "https://token.actions.githubusercontent.com" \
       --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
       --attribute-condition "assertion.repository == '${GITHUB_REPO}'"
POOL="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER_SA" --quiet \
  --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/${POOL}/attribute.repository/${GITHUB_REPO}" >/dev/null

step "Done. Add these to GitHub -> Settings -> Secrets and variables -> Actions"
cat <<EOF
  Secret   WIF_PROVIDER   = ${POOL}/providers/github-oidc
  Secret   DEPLOYER_SA    = ${DEPLOYER_SA}
  Variable GCP_PROJECT_ID = ${PROJECT_ID}
  Variable GCP_REGION     = ${REGION}
  Variable MODEL_NAME     = gemini-3.8-flash
EOF
