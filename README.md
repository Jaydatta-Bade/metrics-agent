# metrics-agent

A small multi-agent assistant that answers business-metrics questions, deployed on
Google Cloud the way production AI systems are run: containers, CI/CD with
staging and an eval gate, monitoring, vulnerability scanning and a runbook.

```
                 ┌──────────────────────────── Cloud Run (asia-south1) ───────────────────────────┐
 POST /ask ───▶  │ FastAPI ─▶ ADK Runner ─▶ coordinator ─┬─▶ analyst_agent ──▶ query_metric ──────┼─▶ BigQuery
                 │                                       └─▶ definitions_agent ▶ describe_metric  │   (public data)
                 │                              all agents ─▶ Gemini on Agent Platform (formerly Vertex AI)                │
                 └─────────────── JSON logs ─▶ Cloud Logging ─▶ log metrics + alerts ─────────────┘

 GitHub push ─▶ tests ─▶ docker build ─▶ Trivy scan ─▶ Artifact Registry ─▶ staging ─▶ evals ─▶ approval ─▶ prod
```

**Semantic layer.** Agents never write SQL. Every metric is defined once in
`semantic_layer/metrics.yaml` (description, unit, owner, lineage, parameterised
SQL). Adding a metric means editing config, not code.

## Layout

| Path | What it is |
|---|---|
| `app/agent.py` | Coordinator + two specialist agents (Google ADK) |
| `app/tools.py` | Tools the agents call; BigQuery with bound parameters and a bytes cap |
| `app/main.py` | FastAPI service: `/ask`, `/healthz`, structured logs |
| `semantic_layer/metrics.yaml` | Metric definitions and lineage |
| `evals/` | Eval question set + runner used as a release gate |
| `tests/` | Unit tests, no cloud calls |
| `.github/workflows/` | `ci.yml` for PRs, `deploy.yml` for staging → prod |
| `infra/` | `bootstrap.sh` (APIs, IAM, registry, WIF), `monitoring.sh` (alerts) |
| `docs/RUNBOOK.md` | Triage, rollback, onboarding a metric, patching |

## Quick start

```bash
cp .env.example .env               # set GOOGLE_CLOUD_PROJECT
gcloud auth application-default login
make install test run
curl -s localhost:8080/ask -H 'content-type: application/json' \
  -d '{"question":"What was revenue in March 2025?"}' | jq
```

Full walkthrough: [GUIDE.md](GUIDE.md).

## Known limitations

- Sessions are in memory, so multi-turn context is lost across instances. Use
  `VertexAiSessionService` or `DatabaseSessionService` for real conversations.
- Infra is gcloud scripts, not Terraform yet.
