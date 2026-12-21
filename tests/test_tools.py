from unittest.mock import MagicMock, patch

from app import tools


def _fake_client(value):
    job = MagicMock()
    job.result.return_value = [{"value": value}]
    job.total_bytes_processed = 1024
    client = MagicMock()
    client.query.return_value = job
    return client


def test_list_metrics_returns_descriptions():
    result = tools.list_metrics()
    assert result["status"] == "success"
    assert "revenue" in result["metrics"]


def test_describe_unknown_metric():
    result = tools.describe_metric("churn")
    assert result["status"] == "error"
    assert "list_metrics" in result["error_message"]


def test_describe_metric_includes_lineage():
    result = tools.describe_metric("revenue")
    assert result["lineage"] == ["bigquery-public-data.thelook_ecommerce.order_items"]


def test_query_metric_binds_dates_as_parameters():
    client = _fake_client(1234.5)
    with patch.object(tools, "get_bq_client", return_value=client):
        result = tools.query_metric("revenue", "2025-01-01", "2025-01-31")

    assert result == {
        "status": "success", "metric": "revenue", "value": 1234.5, "unit": "USD",
        "start_date": "2025-01-01", "end_date": "2025-01-31",
    }
    sql, = client.query.call_args.args
    job_config = client.query.call_args.kwargs["job_config"]
    assert "2025-01-01" not in sql  # dates never end up in the SQL text
    assert {p.name for p in job_config.query_parameters} == {"start_date", "end_date"}
    assert job_config.maximum_bytes_billed > 0


def test_query_metric_rejects_bad_dates():
    assert tools.query_metric("revenue", "01/01/2025", "2025-01-31")["status"] == "error"
    assert tools.query_metric("revenue", "2025-02-01", "2025-01-01")["status"] == "error"
    assert tools.query_metric("revenue", "2010-01-01", "2025-01-01")["status"] == "error"


def test_query_metric_handles_bigquery_failure():
    client = MagicMock()
    client.query.side_effect = RuntimeError("quota exceeded")
    with patch.object(tools, "get_bq_client", return_value=client):
        result = tools.query_metric("total_orders", "2025-01-01", "2025-01-31")
    assert result["status"] == "error"
    assert "quota exceeded" in result["error_message"]
