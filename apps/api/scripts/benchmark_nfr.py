"""Runnable zero-dependency concurrent NFR load benchmark against a live APILA API.

Measures real RPS, p50/p95/p99 latency, error rate, Prometheus /metrics output,
and cryptographic audit hash-chain verification without requiring k6.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import time
import urllib.request


def _pct(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    k = min(len(sorted_vals) - 1, max(0, int(math.ceil(p * len(sorted_vals))) - 1))
    return round(sorted_vals[k] * 1000.0, 2)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--requests", type=int, default=120)
    parser.add_argument("--concurrency", type=int, default=12)
    args = parser.parse_args()

    # Mint dev token once
    tok_req = urllib.request.Request(
        f"{args.base_url}/api/v1/auth/dev-token",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(tok_req, timeout=10) as r:
        token = json.loads(r.read().decode())["access_token"]

    paths = [
        "/health",
        "/api/v1/dashboard/overview",
        "/api/v1/agents",
        "/api/v1/models/providers",
        "/api/v1/evidence/search?product_code=PAY-CORE&q=idempotency",
        "/api/v1/audit/verify",
    ]

    latencies: list[float] = []
    errors = 0

    def _hit(i: int) -> tuple[float, int]:
        url = f"{args.base_url}{paths[i % len(paths)]}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp.read()
                return time.perf_counter() - t0, resp.status
        except Exception:
            return time.perf_counter() - t0, 0

    t_start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        for elapsed, status in ex.map(_hit, range(args.requests)):
            latencies.append(elapsed)
            if status != 200:
                errors += 1
    total_s = time.perf_counter() - t_start
    latencies.sort()

    # Check /metrics & audit chain
    with urllib.request.urlopen(f"{args.base_url}/metrics", timeout=10) as mr:
        metrics_lines = mr.read().decode().splitlines()
    with urllib.request.urlopen(
        urllib.request.Request(
            f"{args.base_url}/api/v1/audit/verify",
            headers={"Authorization": f"Bearer {token}"},
        ),
        timeout=10,
    ) as ar:
        audit_verify = json.loads(ar.read().decode())

    print(
        json.dumps(
            {
                "base_url": args.base_url,
                "total_requests": args.requests,
                "concurrency": args.concurrency,
                "errors": errors,
                "error_rate_pct": round((errors / args.requests) * 100.0, 2),
                "rps": round(args.requests / total_s, 1),
                "p50_ms": _pct(latencies, 0.50),
                "p95_ms": _pct(latencies, 0.95),
                "p99_ms": _pct(latencies, 0.99),
                "metrics_lines_exported": len(metrics_lines),
                "audit_chain": audit_verify,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
