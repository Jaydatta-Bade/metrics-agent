"""Multi-agent setup: a coordinator that routes to two specialist agents.

    coordinator
    ├── definitions_agent  -> list_metrics, describe_metric
    └── analyst_agent      -> list_metrics, query_metric
"""

from datetime import UTC, datetime

from google.adk.agents import Agent
from google.adk.agents.readonly_context import ReadonlyContext

from app.config import get_settings
from app.tools import describe_metric, list_metrics, query_metric

MODEL = get_settings().model

ANALYST_PROMPT = """You answer questions that need a number from the company's metrics.
Today's date is TODAY.

Steps:
1. If you are not sure which metric matches the question, call list_metrics.
2. Turn relative periods ("last month", "Q1 2025", "this year") into exact
   YYYY-MM-DD start and end dates. Ranges are inclusive.
3. Call query_metric with the metric name and dates.
4. Reply with the value, its unit and the exact date range you used.

Only report metrics returned by list_metrics. If the user asks for a metric that
does not exist, say it is not available and name the metrics that are.
Never guess or invent numbers. If a tool returns an error, explain it briefly."""

DEFINITIONS_PROMPT = """You explain what the company's metrics mean.
Use list_metrics to see what exists and describe_metric to get the definition,
unit, owner and source tables (lineage). Answer only from tool results.
If a metric does not exist, say so and list the available ones."""

COORDINATOR_PROMPT = """You are the front door of a metrics assistant.
Route every request to exactly one specialist:
- analyst_agent: the user wants a value or number for a period.
- definitions_agent: the user asks what a metric means, how it is calculated,
  where its data comes from, who owns it, or which metrics exist.
For anything unrelated to company metrics, politely say you can only help with
metrics questions. Do not answer metric questions yourself."""


def analyst_instruction(_: ReadonlyContext) -> str:
    """Inject today's date at request time so relative dates resolve correctly."""
    return ANALYST_PROMPT.replace("TODAY", datetime.now(UTC).date().isoformat())


definitions_agent = Agent(
    name="definitions_agent",
    model=MODEL,
    description="Explains metric definitions, units, owners and data lineage.",
    instruction=DEFINITIONS_PROMPT,
    tools=[list_metrics, describe_metric],
)

analyst_agent = Agent(
    name="analyst_agent",
    model=MODEL,
    description="Computes metric values for a date range by querying BigQuery.",
    instruction=analyst_instruction,
    tools=[list_metrics, query_metric],
)

root_agent = Agent(
    name="coordinator",
    model=MODEL,
    description="Routes metrics questions to the right specialist agent.",
    instruction=COORDINATOR_PROMPT,
    sub_agents=[analyst_agent, definitions_agent],
)
