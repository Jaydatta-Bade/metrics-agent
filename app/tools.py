"""Tools exposed to the agents.

ADK turns each function's signature and docstring into a tool schema, so the
docstrings here are written for the model as much as for humans. Tools return a
dict with a ``status`` key instead of raising, which lets the agent recover.
"""

import logging
from datetime import date
from functools import lru_cache

from google.cloud import bigquery

from app.config import get_settings
from app.semantic_layer import load_metrics

logger = logging.getLogger(__name__)

MAX_RANGE_DAYS = 3 * 366


@lru_cache
def get_bq_client() -> bigquery.Client:
    """Return a shared BigQuery client."""
    return bigquery.Client(project=get_settings().project_id or None)


def _error(message: str, **context) -> dict:
    logger.warning(message, extra={"event": "tool_error", **context})
    return {"status": "error", "error_message": message}


def list_metrics() -> dict:
    """List every metric that can be reported, with a one-line description.

    Returns:
        dict: ``status`` and ``metrics``, a mapping of metric name to description.
    """
    metrics = load_metrics()
    return {
        "status": "success",
        "metrics": {name: m.description for name, m in metrics.items()},
    }


def describe_metric(metric_name: str) -> dict:
    """Explain how a metric is defined, its unit, owner and source tables.

    Args:
        metric_name: Exact metric name as returned by ``list_metrics``.

    Returns:
        dict: ``status`` plus the metric's description, unit, owner and lineage.
    """
    metric = load_metrics().get(metric_name)
    if metric is None:
        return _error(f"Unknown metric '{metric_name}'. Call list_metrics for valid names.",
                      tool="describe_metric", metric=metric_name)
    return {
        "status": "success",
        "metric": metric.name,
        "description": metric.description,
        "unit": metric.unit,
        "owner": metric.owner,
        "lineage": list(metric.lineage),
    }


def query_metric(metric_name: str, start_date: str, end_date: str) -> dict:
    """Compute a metric's value for an inclusive date range.

    Args:
        metric_name: Exact metric name as returned by ``list_metrics``.
        start_date: First day of the range, in YYYY-MM-DD format.
        end_date: Last day of the range, in YYYY-MM-DD format.

    Returns:
        dict: ``status`` plus the metric name, value, unit and the date range used.
    """
    context = {"tool": "query_metric", "metric": metric_name}
    metric = load_metrics().get(metric_name)
    if metric is None:
        return _error(f"Unknown metric '{metric_name}'. Call list_metrics for valid names.",
                      **context)

    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    except ValueError:
        return _error("Dates must be in YYYY-MM-DD format.", **context)
    if start > end:
        return _error("start_date must be on or before end_date.", **context)
    if (end - start).days > MAX_RANGE_DAYS:
        return _error("Date range is too long; use at most three years.", **context)

    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("start_date", "DATE", start),
            bigquery.ScalarQueryParameter("end_date", "DATE", end),
        ],
        maximum_bytes_billed=get_settings().max_bytes_billed,
        labels={"app": "metrics-agent", "metric": metric_name},
    )
    try:
        job = get_bq_client().query(metric.sql, job_config=job_config)
        rows = list(job.result(timeout=60))
    except Exception as exc:  # surface any BigQuery failure to the agent
        logger.exception("BigQuery query failed", extra={"event": "tool_error", **context})
        return {"status": "error", "error_message": f"Query failed: {exc}"}

    value = rows[0]["value"] if rows else None
    logger.info("metric queried", extra={
        "event": "metric_query", **context,
        "bytes_processed": job.total_bytes_processed,
    })
    return {
        "status": "success",
        "metric": metric_name,
        "value": float(value) if value is not None else None,
        "unit": metric.unit,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }
