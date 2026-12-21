"""Run the evaluation question set against a deployed agent.

Usage:
    python evals/run_evals.py --url https://metrics-agent-staging-xyz.a.run.app

Authentication: set EVAL_ID_TOKEN to an identity token for a private Cloud Run
service, e.g. ``export EVAL_ID_TOKEN=$(gcloud auth print-identity-token)``.
"""

import argparse
import json
import os
import statistics
import sys
from pathlib import Path

import httpx
import yaml

HERE = Path(__file__).resolve().parent


def check_case(case: dict, response: dict) -> list[str]:
    """Return a list of failure reasons (empty means the case passed)."""
    failures = []
    answer = response.get("answer", "").lower()
    tools = set(response.get("tools", []))

    agent = case.get("expect_agent")
    if agent and agent not in response.get("agents", []):
        failures.append(f"agent {agent} not used (got {response.get('agents')})")
    for tool in case.get("expect_tools", []):
        if tool not in tools:
            failures.append(f"tool {tool} not called")
    for tool in case.get("forbid_tools", []):
        if tool in tools:
            failures.append(f"forbidden tool {tool} called")
    for text in case.get("must_contain", []):
        if str(text).lower() not in answer:
            failures.append(f"answer missing '{text}'")
    any_of = case.get("must_contain_any")
    if any_of and not any(str(t).lower() in answer for t in any_of):
        failures.append("answer matched none of must_contain_any")
    return failures


def run(url: str, cases: list[dict], token: str | None) -> list[dict]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    results = []
    with httpx.Client(base_url=url, headers=headers, timeout=120) as client:
        for case in cases:
            try:
                resp = client.post("/ask", json={"question": case["question"]})
                resp.raise_for_status()
                body = resp.json()
                failures = check_case(case, body)
            except httpx.HTTPError as exc:
                body, failures = {}, [f"request failed: {exc}"]
            results.append({
                "id": case["id"],
                "passed": not failures,
                "failures": failures,
                "latency_ms": body.get("latency_ms"),
                "answer": body.get("answer", ""),
            })
            mark = "PASS" if not failures else "FAIL"
            print(f"[{mark}] {case['id']}: {'; '.join(failures) or 'ok'}")
    return results


def summarise(results: list[dict], baseline: dict | None) -> str:
    passed = sum(r["passed"] for r in results)
    latencies = sorted(r["latency_ms"] for r in results if r["latency_ms"])
    lines = [
        "## Eval results",
        f"Pass rate: **{passed}/{len(results)}**",
    ]
    if latencies:
        p95 = latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))]
        lines.append(f"Latency p50 / p95: {statistics.median(latencies):.0f} ms / {p95} ms")

    lines += ["", "| case | result | notes |", "|---|---|---|"]
    for r in results:
        note = "; ".join(r["failures"])
        if baseline and baseline.get(r["id"]) and not r["passed"]:
            note = f"REGRESSION: {note}"
        lines.append(f"| {r['id']} | {'✅' if r['passed'] else '❌'} | {note} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True, help="Base URL of the deployed service")
    parser.add_argument("--cases", default=HERE / "questions.yaml", type=Path)
    parser.add_argument("--threshold", default=0.8, type=float, help="Minimum pass rate")
    parser.add_argument("--baseline", type=Path, help="Previous report.json to diff against")
    parser.add_argument("--report", default=HERE / "report.json", type=Path)
    args = parser.parse_args()

    cases = yaml.safe_load(args.cases.read_text())["cases"]
    results = run(args.url.rstrip("/"), cases, os.getenv("EVAL_ID_TOKEN"))

    baseline = None
    if args.baseline and args.baseline.exists():
        baseline = {r["id"]: r["passed"] for r in json.loads(args.baseline.read_text())}

    args.report.write_text(json.dumps(results, indent=2))
    summary = summarise(results, baseline)
    print("\n" + summary)
    if step_summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(summary + "\n")

    pass_rate = sum(r["passed"] for r in results) / len(results)
    if pass_rate < args.threshold:
        print(f"Pass rate {pass_rate:.0%} is below threshold {args.threshold:.0%}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
