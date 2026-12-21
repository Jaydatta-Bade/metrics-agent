# Build it today: an AI agent in production on GCP

About 6–7 hours, in 9 phases. Each phase says what to do, how to check it worked,
and the concept behind it. The **JD** line ties it back to the job description,
so you can talk about it in the interview.

Conventions used below:

```bash
export PROJECT_ID=<your-project-id>
export REGION=asia-south1
export GITHUB_REPO=<your-github-user>/metrics-agent
```

---

## Phase 0: Setup (20 min)

1. Create a GCP project with billing. **Set a budget alert first** (Billing →
   Budgets & alerts, e.g. ₹1,000 with alerts at 50/90/100%). Today's work should
   cost far less than that: Cloud Run scales to zero, BigQuery gives 1 TiB/month of
   queries free, and every query is capped at 2 GB.
2. Easiest: use **Cloud Shell** (terminal icon, top right of the console). It
   already has `gcloud`, Docker, Python, `git` and `jq`, and is logged in, so you
   can skip step 3. Upload the zip from its ⋮ menu, then `unzip metrics-agent.zip`.
   To test the app there, use **Web Preview → port 8080**.
   Or install locally: `gcloud` CLI, Python 3.12, Docker Desktop, `git`, `jq`.
3. Log in twice. These are two different credentials:
   ```bash
   gcloud auth login                         # for gcloud commands you type
   gcloud auth application-default login     # for code you run locally (ADC)
   gcloud auth application-default set-quota-project $PROJECT_ID
   gcloud config set project $PROJECT_ID
   ```
4. Create an empty GitHub repo `metrics-agent`, then push this code to it.

**Concept:** *Application Default Credentials (ADC)* is how Google client libraries
find credentials. Locally that's your user login. On Cloud Run it's the service's
service account. The code is the same in both places.

---

## Phase 1: Bootstrap the project (20 min)

```bash
chmod +x infra/*.sh
./infra/bootstrap.sh
```

Read the script while it runs. It:

| Step | Why |
|---|---|
| Enables APIs | Every GCP service is off by default |
| Creates Artifact Registry repo `agents` | Private Docker registry; scans images for CVEs automatically |
| Creates `metrics-agent-runtime` SA with `aiplatform.user` + `bigquery.jobUser` | **Least privilege:** the app can call Gemini and run queries, nothing else |
| Creates `github-deployer` SA | CI gets its own identity, separate from the app's |
| Creates Workload Identity Federation pool + provider | GitHub proves who it is with a short-lived OIDC token. **No JSON key to leak** |

**Check:** `gcloud iam service-accounts list` shows both accounts.

**JD:** "understanding of core cloud computing concepts", "follow established security protocols".

---

## Phase 2: Run it locally (45 min)

```bash
cp .env.example .env        # put your project ID in it
make install
make test                   # 16 tests, no cloud calls
make run
```

In another terminal:

```bash
ask() { curl -s localhost:8080/ask -H 'content-type: application/json' \
          -d "{\"question\":\"$1\"}" | jq; }
ask "Which metrics can you report on?"
ask "What was total revenue in March 2025?"
ask "Where does return rate come from?"
ask "What's the weather in Pune?"
```

Look at `agents` and `tools` in each response. Watch the coordinator hand off to
a specialist (`transfer_to_agent`), then the specialist call its tool.

Optional: `.venv/bin/adk web` from the repo root opens ADK's dev UI. Pick `app` and
inspect every event, tool call and model response visually.

Now read the code in this order: `semantic_layer/metrics.yaml` → `app/tools.py` →
`app/agent.py` → `app/main.py`.

**Concepts:**
- **Multi-agent routing:** the coordinator only has `sub_agents`, no tools. ADK
  gives it a `transfer_to_agent` function and it picks a specialist from their `description`.
- **Tools return errors, they don't raise.** The model reads
  `{"status": "error", ...}` and can recover, e.g. by calling `list_metrics` first.
- **Why a semantic layer:** the model picks a metric name and dates, and SQL is
  fixed and parameterised. No SQL injection, consistent numbers, clear lineage.

**JD:** "semantic layer content, metric definitions and lineage", "agent tools, connectors".

---

## Phase 3: Container + manual deploy to Cloud Run (60 min)

Do it by hand once so you know what CI automates.

```bash
gcloud auth configure-docker $REGION-docker.pkg.dev
make deploy-staging        # build (linux/amd64) → push → gcloud run deploy
```

> Apple Silicon Mac: the Makefile builds with `--platform linux/amd64`. Without it
> Cloud Run fails with `exec format error`.

Call the private service. `--no-allow-unauthenticated` means you need an identity token:

```bash
URL=$(gcloud run services describe metrics-agent-staging --region $REGION --format 'value(status.url)')
curl -s $URL/healthz -H "Authorization: Bearer $(gcloud auth print-identity-token)"
curl -s $URL/ask -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H 'content-type: application/json' -d '{"question":"How many orders in 2024?"}' | jq
```

Then explore the console: Cloud Run → service → **Revisions**, **Logs**, **Metrics**.
Each deploy creates an immutable revision, and that's what makes rollback instant.

In Logging, run `jsonPayload.event="ask"`. Your structured fields (`tools`,
`latency_ms`) are queryable because the app logs JSON to stdout.

**JD:** "Working knowledge of Docker", "hands-on experience with a cloud platform".

---

## Phase 4: Evals (30 min)

```bash
make evals
```

This sends every question in `evals/questions.yaml` to staging and checks
**behaviour**: right agent, right tool, forbidden tools not called, key words in
the answer. It doesn't check exact text, because LLM output varies.

Exercises:
1. Add a case for `avg_order_value` for a specific month.
2. Run twice and compare. Is any case flaky? Flaky evals are a real production
   problem. Fix them by checking structure, not wording.
3. Save a run as a baseline: `cp evals/report.json evals/baseline.json`, then
   `python evals/run_evals.py --url $URL --baseline evals/baseline.json` marks regressions.

**JD:** "Maintain evaluation question sets, run regression tests, and report changes in answer quality", "running evaluation tests before production".

---

## Phase 5: CI/CD with GitHub Actions (75 min)

1. Add the secrets and variables that `bootstrap.sh` printed to GitHub (Settings →
   Secrets and variables → Actions).
2. Settings → Environments → create `production` → **Required reviewers: you**.
   That's the manual approval gate.
3. Push to `main` and watch Actions:

```
test ─▶ build (docker build → Trivy scan → push) ─▶ staging (deploy → evals) ─▶ ⏸ approve ─▶ production (deploy → smoke test)
```

4. Open the staging job summary to see the eval table.
5. Approve, and prod deploys. Check that `metrics-agent` exists in Cloud Run.

Then practise the team workflow:

```bash
git checkout -b feat/better-prompt
# change something small in app/agent.py
git push -u origin feat/better-prompt   # open a PR → ci.yml runs lint + tests
```

Merge it and watch it flow to staging.

**Concepts:** the image is tagged with the commit SHA and built **once**. The
same image goes to staging and prod, so what you tested is what you ship.
`concurrency` stops two deploys from racing.

**JD:** "Run releases through CI/CD pipelines... testing in lower environments", "Git branching, pull requests".

---

## Phase 6: Monitoring and an incident drill (45 min)

```bash
ALERT_EMAIL=you@example.com ./infra/monitoring.sh
```

This creates a log-based metric `agent_tool_errors` and two alert policies (5xx
responses, p95 latency > 30s) that email you and link to the runbook.

**Drill: break prod on purpose.**

```bash
gcloud run services update metrics-agent --region $REGION --update-env-vars MODEL_NAME=gemini-nope
# send a few /ask requests to prod → HTTP 502
```

Now follow `docs/RUNBOOK.md` as if you were on call:
1. Alert email arrives (within ~5 min).
2. Logs: `jsonPayload.event="agent_error"` shows the model-not-found exception and `request_id`.
3. Roll back: `gcloud run revisions list ...` then `update-traffic --to-revisions <good>=100`.
4. Confirm `/ask` works again.

Bonus drill: set `MODEL_NAME=gemini-nope` as the **GitHub variable** and push.
Staging evals fail and prod is never touched. That's the release gate doing its job.

**JD:** "Monitor AI agents in production; triage incorrect answers, tool errors, latency issues... following runbooks".

---

## Phase 7: Vulnerability management (30 min)

1. Artifact Registry → `agents` → your image → **Vulnerabilities**. That's the
   automatic scan. Or from the CLI:
   ```bash
   gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROJECT_ID/agents --show-occurrences
   ```
2. Locally: `pip-audit -r requirements.txt` shows CVEs in Python packages.
3. Remediate one: bump a flagged package (or the base image), rebuild, and confirm the
   finding is gone.
4. Note the `schedule:` trigger in `deploy.yml`. It rebuilds monthly so OS patches
   land even when no code changed. That's the idea behind "monthly golden images".

**JD:** "Remediate vulnerabilities by rebuilding container images, updating dependencies, producing monthly golden images", "container security scanning".

---

## Phase 8: Onboard a new metric, end to end (30 min)

This is the most common day-to-day task in a role like this one.

1. Add `units_sold` to `semantic_layer/metrics.yaml` (count of non-cancelled,
   non-returned rows in `order_items`; owner, lineage, `@start_date`/`@end_date`).
2. `make test`. The semantic-layer tests validate it.
3. Add two eval cases: "how many units were sold in Q1 2025?" and "what does units sold mean?".
4. Write a two-line note in a `CHANGELOG.md` (release notes).
5. Branch → PR → merge → staging evals → approve → prod.
6. Ask prod the new question.

No Python changed. That's the point of config-driven agents.

**JD:** "Onboard new data sources, reference data, and use cases to existing agents, including configuration, metadata, prompts, and tests", "release notes".

---

## Phase 9: Clean up (10 min)

```bash
gcloud run services delete metrics-agent metrics-agent-staging --region $REGION
gcloud artifacts docker images list $REGION-docker.pkg.dev/$PROJECT_ID/agents   # delete old ones
```

Or delete the whole project if it was only for this.

---

## Stretch goals (another day)

- **Terraform:** rewrite `infra/bootstrap.sh` as Terraform with state in a GCS
  bucket. It's on the JD's "set you apart" list.
- **GKE Autopilot:** deploy the same image with a Deployment + Service +
  Workload Identity, then do a node/cluster upgrade. Maps to "support GKE upgrades".
- **Canary releases:** `gcloud run deploy --no-traffic --tag canary`, then shift 10% → 100%.
- **Persistent sessions:** swap `InMemorySessionService` for `VertexAiSessionService`.
- **Tracing:** enable Cloud Trace to see per-agent and per-tool spans.
- **Associate Cloud Engineer:** today covers a good part of its IAM, Cloud Run and
  Artifact Registry topics.

## What to say in the interview

> "I built a multi-agent assistant with Google ADK on Cloud Run: a coordinator
> routing to an analyst agent over BigQuery and a definitions agent over a YAML
> semantic layer. It ships through GitHub Actions with Workload Identity
> Federation. Each commit builds one image, which is Trivy-scanned, deployed to
> staging, gated on an eval suite, then promoted to prod after approval. Logs are
> structured JSON with log-based metrics and alerts. I wrote a runbook and
> practised an incident: a bad model config, found through logs and rolled back by
> shifting traffic to the previous revision. Adding a metric is a config change plus
> eval cases, with no code change."
