# Runbook: metrics-agent

| | |
|---|---|
| Services | `metrics-agent` (prod), `metrics-agent-staging` on Cloud Run, region `asia-south1` |
| Image repo | `asia-south1-docker.pkg.dev/$PROJECT_ID/agents/metrics-agent` |
| Runs as | `metrics-agent-runtime@` service account |
| Dependencies | Gemini Enterprise Agent Platform (formerly Vertex AI), Gemini models, BigQuery public dataset `thelook_ecommerce` |
| Alerts | `metrics-agent: 5xx responses`, `metrics-agent: p95 latency above 30s` |

Set these first:

```bash
export PROJECT_ID=... REGION=asia-south1 SVC=metrics-agent
```

## Where to look

Logs Explorer queries (paste into Cloud Console → Logging):

```text
# Every answered question, with agents, tools and latency
resource.type="cloud_run_revision" resource.labels.service_name="metrics-agent"
jsonPayload.event="ask"

# Agent crashes (these become HTTP 502)
resource.type="cloud_run_revision" jsonPayload.event="agent_error"

# Tool failures (bad dates, unknown metric, BigQuery errors)
resource.type="cloud_run_revision" jsonPayload.event="tool_error"
```

From the terminal:

```bash
gcloud logging read 'resource.labels.service_name="metrics-agent" severity>=WARNING' \
  --limit 20 --format json --freshness 1h
gcloud run revisions list --service $SVC --region $REGION
```

## Triage

### Errors (5xx)
1. Find `agent_error` entries and read `exception`.
2. Common causes:
   - `404 ... model not found` or `PERMISSION_DENIED` on Agent Platform: wrong `MODEL_NAME` or the runtime SA lost `roles/aiplatform.user`.
   - `429 RESOURCE_EXHAUSTED`: Agent Platform quota. Check quotas in the console; lower `--max-instances` if traffic spiked.
3. If a deploy caused it, **roll back** (below), then fix forward through a PR.

### Wrong answers
1. Get the `request_id` or the question from the user. Find its `ask` log line.
2. Check `agents` and `tools`:
   - Wrong agent: routing problem, so look at `COORDINATOR_PROMPT` in `app/agent.py`.
   - Right tool, wrong number: check the dates the analyst used and the metric's SQL in `semantic_layer/metrics.yaml`.
   - No tool called: the model answered from memory. Tighten the agent prompt.
3. Add the question to `evals/questions.yaml` so it can't regress again.

### Slow answers
1. Compare `latency_ms` in `ask` logs with the BigQuery job time (`metric_query` log lines and BigQuery job history; jobs are labelled `app=metrics-agent`).
2. Cold starts: first request after idle is slower. Set `--min-instances 1` if this matters (costs money).
3. Many tool calls in one answer usually means a vague prompt.

### Tool errors spike (`agent_tool_errors` metric)
Usually the model passing bad dates or a metric name that doesn't exist. Check `jsonPayload.metric` on the entries. One-offs are fine; a trend means a prompt or semantic-layer change is needed.

### Failed pipeline
- `test` failed: run `make test` locally.
- `build` failed on Trivy: a fixable CRITICAL CVE. Rebuild picks up patched base layers; if it's in a Python package, bump it in `requirements.txt`.
- `staging` failed on evals: download the `eval-report` artifact, see which cases failed and why. Don't lower the threshold to get green.
- Auth errors (`unauthorized_client`, `Permission ... denied`): check the WIF provider's attribute condition matches the repo name, and the GitHub secrets.

## Rollback

```bash
gcloud run revisions list --service $SVC --region $REGION        # find the last good one
gcloud run services update-traffic $SVC --region $REGION --to-revisions <REVISION>=100
```

The next deploy from `main` moves traffic to the newest revision again.

## Routine tasks

### Onboard a new metric
1. Add it to `semantic_layer/metrics.yaml` (description, unit, owner, lineage, SQL with `@start_date`/`@end_date`).
2. Run `make test`.
3. Add at least one eval case to `evals/questions.yaml`.
4. Open a PR. CI runs tests; merging deploys to staging, runs evals, then waits for prod approval.

### Patch vulnerabilities
- Container: Artifact Registry → `agents` repo → image → Vulnerabilities tab. Or:
  `gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROJECT_ID/agents --show-occurrences`
- Rebuild: run the `deploy` workflow manually (it also runs monthly).
- Python packages: `pip-audit -r requirements.txt`, bump versions, PR.

### Change the model
Update the `MODEL_NAME` GitHub variable and re-run `deploy`. Evals on staging tell you whether answer quality held.
