import pytest

from app.semantic_layer import SemanticLayerError, load_metrics, parse_metrics


def test_metrics_file_loads():
    metrics = load_metrics()
    assert {"total_orders", "revenue", "avg_order_value", "return_rate"} <= metrics.keys()


def test_every_metric_has_lineage_and_owner():
    for metric in load_metrics().values():
        assert metric.lineage, f"{metric.name} has no lineage"
        assert metric.owner, f"{metric.name} has no owner"


def test_missing_field_is_rejected():
    raw = {"metrics": {"broken": {"description": "x", "unit": "u", "owner": "o",
                                  "lineage": ["t"]}}}
    with pytest.raises(SemanticLayerError, match="sql"):
        parse_metrics(raw)


def test_sql_without_date_params_is_rejected():
    raw = {"metrics": {"unsafe": {"description": "x", "unit": "u", "owner": "o",
                                  "lineage": ["t"], "sql": "SELECT 1 AS value"}}}
    with pytest.raises(SemanticLayerError, match="query parameters"):
        parse_metrics(raw)
