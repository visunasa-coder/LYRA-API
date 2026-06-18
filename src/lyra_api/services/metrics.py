from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class MetricBucket:
    count: int = 0
    failures: int = 0
    total_ms: float = 0.0
    last_ms: float = 0.0
    last_status: str = "ok"
    samples: list[float] = field(default_factory=list)


class MetricsCollector:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, MetricBucket] = defaultdict(MetricBucket)
        self._started_at = time.monotonic()

    def observe(self, name: str, latency_ms: float, *, ok: bool = True) -> None:
        with self._lock:
            bucket = self._buckets[name]
            bucket.count += 1
            bucket.total_ms += max(0.0, float(latency_ms))
            bucket.last_ms = max(0.0, float(latency_ms))
            bucket.last_status = "ok" if ok else "error"
            if not ok:
                bucket.failures += 1
            bucket.samples.append(max(0.0, float(latency_ms)))
            if len(bucket.samples) > 200:
                bucket.samples.pop(0)

    def increment(self, name: str, *, ok: bool = True) -> None:
        self.observe(name, 0.0, ok=ok)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            metrics = {
                name: {
                    "count": bucket.count,
                    "failures": bucket.failures,
                    "average_ms": round(
                        bucket.total_ms / bucket.count, 2
                    )
                    if bucket.count
                    else 0.0,
                    "last_ms": round(bucket.last_ms, 2),
                    "last_status": bucket.last_status,
                }
                for name, bucket in self._buckets.items()
            }
        return {
            "uptime_seconds": round(time.monotonic() - self._started_at, 2),
            "metrics": metrics,
        }

    def render_prometheus(self) -> str:
        snapshot = self.snapshot()
        lines = [
            "# HELP lyra_uptime_seconds Application uptime in seconds.",
            "# TYPE lyra_uptime_seconds gauge",
            f"lyra_uptime_seconds {snapshot['uptime_seconds']}",
        ]
        for name, data in snapshot["metrics"].items():
            label = name.replace(".", "_")
            lines.extend(
                [
                    f"# HELP lyra_{label}_total Total observations for {name}.",
                    f"# TYPE lyra_{label}_total counter",
                    f"lyra_{label}_total {data['count']}",
                    f"lyra_{label}_failures_total Total failures for {name}.",
                    f"# TYPE lyra_{label}_failures_total counter",
                    f"lyra_{label}_failures_total {data['failures']}",
                    f"lyra_{label}_latency_ms {data['average_ms']}",
                ]
            )
        return "\n".join(lines) + "\n"
