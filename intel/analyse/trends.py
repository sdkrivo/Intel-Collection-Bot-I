"""Entity frequency tracking and anomaly detection. Implemented in Phase 6."""
from __future__ import annotations


def compute_entity_frequency(days: int = 7) -> dict:
    raise NotImplementedError("Implemented in Phase 6.")


def detect_anomalies(current_freq: dict, threshold_std: float = 2.0) -> list[dict]:
    raise NotImplementedError("Implemented in Phase 6.")


def trend_summary(anomalies: list[dict]) -> str:
    raise NotImplementedError("Implemented in Phase 6.")
