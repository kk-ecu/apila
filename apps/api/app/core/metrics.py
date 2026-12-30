"""Zero-dependency, thread-safe Prometheus 0.0.4 metrics registry for APILA.

Tracks HTTP, workflow, agent, LLM token/cost, policy/security blocks, cache hit/miss,
SSE active subscribers, worker queue depth, and SQLAlchemy DB pool saturation.
"""
from __future__ import annotations

from collections import defaultdict
import threading
from typing import Iterable


_DURATION_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)


def _escape(val: str) -> str:
    return val.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _fmt_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    inner = ",".join(f'{k}="{_escape(v)}"' for k, v in labels)
    return "{" + inner + "}"


class MetricsRegistry:
    """In-process Prometheus exporter avoiding any hard external package dependency."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._counters: dict[str, dict[tuple[tuple[str, str], ...], float]] = defaultdict(dict)
        self._gauges: dict[str, dict[tuple[tuple[str, str], ...], float]] = defaultdict(dict)
        self._hist_buckets: dict[str, dict[tuple[tuple[str, str], ...], list[int]]] = defaultdict(dict)
        self._hist_sum: dict[str, dict[tuple[tuple[str, str], ...], float]] = defaultdict(dict)
        self._hist_count: dict[str, dict[tuple[tuple[str, str], ...], int]] = defaultdict(dict)
        self._help: dict[str, tuple[str, str]] = {}

    def _register(self, name: str, mtype: str, help_text: str) -> None:
        if name not in self._help:
            self._help[name] = (mtype, help_text)

    def inc(self, name: str, value: float = 1.0, *, help_text: str = "", **labels: str) -> None:
        key = tuple(sorted((k, str(v)) for k, v in labels.items()))
        with self._lock:
            self._register(name, "counter", help_text or name)
            self._counters[name][key] = self._counters[name].get(key, 0.0) + float(value)

    def set_gauge(self, name: str, value: float, *, help_text: str = "", **labels: str) -> None:
        key = tuple(sorted((k, str(v)) for k, v in labels.items()))
        with self._lock:
            self._register(name, "gauge", help_text or name)
            self._gauges[name][key] = float(value)

    def add_gauge(self, name: str, delta: float, *, help_text: str = "", **labels: str) -> None:
        key = tuple(sorted((k, str(v)) for k, v in labels.items()))
        with self._lock:
            self._register(name, "gauge", help_text or name)
            self._gauges[name][key] = self._gauges[name].get(key, 0.0) + float(delta)

    def observe(
        self,
        name: str,
        value: float,
        *,
        buckets: Iterable[float] = _DURATION_BUCKETS,
        help_text: str = "",
        **labels: str,
    ) -> None:
        b_tuple = tuple(buckets)
        key = tuple(sorted((k, str(v)) for k, v in labels.items()))
        with self._lock:
            self._register(name, "histogram", help_text or name)
            counts = self._hist_buckets[name].get(key)
            if counts is None or len(counts) != len(b_tuple):
                counts = [0] * len(b_tuple)
                self._hist_buckets[name][key] = counts
            for i, le in enumerate(b_tuple):
                if value <= le:
                    counts[i] += 1
            self._hist_sum[name][key] = self._hist_sum[name].get(key, 0.0) + float(value)
            self._hist_count[name][key] = self._hist_count[name].get(key, 0) + 1

    def render_prometheus(self) -> str:
        lines: list[str] = []
        with self._lock:
            all_names = sorted(self._help.keys())
            for name in all_names:
                mtype, help_text = self._help[name]
                lines.append(f"# HELP {name} {help_text}")
                lines.append(f"# TYPE {name} {mtype}")
                if mtype == "counter":
                    for k, v in sorted(self._counters.get(name, {}).items()):
                        lines.append(f"{name}{_fmt_labels(k)} {v}")
                elif mtype == "gauge":
                    for k, v in sorted(self._gauges.get(name, {}).items()):
                        lines.append(f"{name}{_fmt_labels(k)} {v}")
                elif mtype == "histogram":
                    for k, counts in sorted(self._hist_buckets.get(name, {}).items()):
                        for le, cnt in zip(_DURATION_BUCKETS, counts):
                            b_labels = tuple(sorted((*k, ("le", str(le)))))
                            lines.append(f"{name}_bucket{_fmt_labels(b_labels)} {cnt}")
                        inf_labels = tuple(sorted((*k, ("le", "+Inf"))))
                        lines.append(f"{name}_bucket{_fmt_labels(inf_labels)} {self._hist_count[name][k]}")
                        lines.append(f"{name}_sum{_fmt_labels(k)} {self._hist_sum[name][k]}")
                        lines.append(f"{name}_count{_fmt_labels(k)} {self._hist_count[name][k]}")
        return "\n".join(lines) + ("\n" if lines else "")

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._hist_buckets.clear()
            self._hist_sum.clear()
            self._hist_count.clear()
            self._help.clear()


metrics = MetricsRegistry()
