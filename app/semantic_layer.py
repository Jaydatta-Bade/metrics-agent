"""Load and validate metric definitions from the semantic layer YAML."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "semantic_layer" / "metrics.yaml"
REQUIRED_FIELDS = ("description", "unit", "owner", "lineage", "sql")
REQUIRED_PARAMS = ("@start_date", "@end_date")


@dataclass(frozen=True)
class Metric:
    """A single metric definition."""

    name: str
    description: str
    unit: str
    owner: str
    lineage: tuple[str, ...]
    sql: str


class SemanticLayerError(ValueError):
    """Raised when the metrics file is malformed."""


def parse_metrics(raw: dict) -> dict[str, Metric]:
    """Validate a parsed YAML document and turn it into ``Metric`` objects."""
    entries = (raw or {}).get("metrics")
    if not isinstance(entries, dict) or not entries:
        raise SemanticLayerError("metrics.yaml must contain a non-empty 'metrics' mapping")

    metrics = {}
    for name, spec in entries.items():
        missing = [field for field in REQUIRED_FIELDS if not spec.get(field)]
        if missing:
            raise SemanticLayerError(f"metric '{name}' is missing: {', '.join(missing)}")
        absent_params = [p for p in REQUIRED_PARAMS if p not in spec["sql"]]
        if absent_params:
            raise SemanticLayerError(
                f"metric '{name}' SQL must use query parameters {', '.join(absent_params)}"
            )
        metrics[name] = Metric(
            name=name,
            description=" ".join(spec["description"].split()),
            unit=spec["unit"],
            owner=spec["owner"],
            lineage=tuple(spec["lineage"]),
            sql=spec["sql"],
        )
    return metrics


@lru_cache
def load_metrics(path: Path = DEFAULT_PATH) -> dict[str, Metric]:
    """Read the semantic layer from disk (cached)."""
    with open(path, encoding="utf-8") as fh:
        return parse_metrics(yaml.safe_load(fh))
