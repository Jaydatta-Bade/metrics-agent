#!/usr/bin/env bash
# Log-based metric + alert policies for the production service.
#
# Usage: PROJECT_ID=my-proj ALERT_EMAIL=you@example.com ./infra/monitoring.sh
set -euo pipefail

: "${PROJECT_ID:?set PROJECT_ID}"
: "${ALERT_EMAIL:?set ALERT_EMAIL}"
HERE="$(cd "$(dirname "$0")" && pwd)"
gcloud config set project "$PROJECT_ID" >/dev/null

echo "==> Log-based metric: tool errors raised inside the agents"
gcloud logging metrics describe agent_tool_errors >/dev/null 2>&1 \
  || gcloud logging metrics create agent_tool_errors \
       --description "Agent tool calls that returned an error" \
       --log-filter 'resource.type="cloud_run_revision"
resource.labels.service_name="metrics-agent"
jsonPayload.event="tool_error"'

echo "==> Email notification channel"
CHANNEL=$(gcloud beta monitoring channels list \
  --filter "labels.email_address=\"${ALERT_EMAIL}\"" --format 'value(name)' | head -n1)
if [[ -z "$CHANNEL" ]]; then
  CHANNEL=$(gcloud beta monitoring channels create --type email \
    --display-name "Metrics agent on-call" \
    --channel-labels "email_address=${ALERT_EMAIL}" --format 'value(name)')
fi

echo "==> Alert policies"
for policy in "$HERE"/alerts/*.json; do
  name=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["displayName"])' "$policy")
  if gcloud alpha monitoring policies list --filter "displayName=\"${name}\"" \
       --format 'value(name)' | grep -q .; then
    echo "   exists: $name"
  else
    gcloud alpha monitoring policies create --policy-from-file "$policy" \
      --notification-channels "$CHANNEL" >/dev/null
    echo "   created: $name"
  fi
done
