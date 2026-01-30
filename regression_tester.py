#!/usr/bin/env python3
"""
api-regression-tester

A small CLI to:
- Fetch an endpoint
- Save a baseline JSON response (optional)
- Compare current response vs baseline
- Output a diff-style report to /reports

Notes:
- Designed for JSON APIs (v1)
- Baselines/reports are ignored by git by default (safer)
"""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests


@dataclass
class FetchResult:
    url: str
    status_code: int
    latency_ms: int
    json_body: Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def fetch_json(url: str, timeout_seconds: float) -> FetchResult:
    start = time.perf_counter()
    resp = requests.get(url, timeout=timeout_seconds)
    latency_ms = int((time.perf_counter() - start) * 1000)

    try:
        body = resp.json()
    except ValueError:
        raise ValueError("Response was not valid JSON")

    return FetchResult(url=url, status_code=resp.status_code, latency_ms=latency_ms, json_body=body)


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, payload: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)


def diff_json(a: Any, b: Any, path: str = "") -> List[Dict[str, Any]]:
    """
    Returns a list of differences between JSON-like structures.
    Each diff item:
      - type: added | removed | changed | type_changed
      - path: json path
      - old/new values (when relevant)
    """
    diffs: List[Dict[str, Any]] = []

    # Type changes
    if type(a) != type(b):
        diffs.append({"type": "type_changed", "path": path or "$", "old_type": type(a).__name__, "new_type": type(b).__name__})
        return diffs

    # Dict compare
    if isinstance(a, dict):
        a_keys = set(a.keys())
        b_keys = set(b.keys())

        for k in sorted(a_keys - b_keys):
            diffs.append({"type": "removed", "path": f"{path}.{k}" if path else f"$.{k}", "old": a[k]})

        for k in sorted(b_keys - a_keys):
            diffs.append({"type": "added", "path": f"{path}.{k}" if path else f"$.{k}", "new": b[k]})

        for k in sorted(a_keys & b_keys):
            diffs.extend(diff_json(a[k], b[k], f"{path}.{k}" if path else f"$.{k}"))

        return diffs

    # List compare (simple, index-based)
    if isinstance(a, list):
        min_len = min(len(a), len(b))
        for i in range(min_len):
            diffs.extend(diff_json(a[i], b[i], f"{path}[{i}]"))
        if len(a) > len(b):
            for i in range(len(b), len(a)):
                diffs.append({"type": "removed", "path": f"{path}[{i}]", "old": a[i]})
        elif len(b) > len(a):
            for i in range(len(a), len(b)):
                diffs.append({"type": "added", "path": f"{path}[{i}]", "new": b[i]})
        return diffs

    # Primitive compare
    if a != b:
        diffs.append({"type": "changed", "path": path or "$", "old": a, "new": b})

    return diffs


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="API Regression Tester (JSON)")
    p.add_argument("--url", required=True, help="Target URL (must return JSON)")
    p.add_argument("--timeout", type=float, default=6.0, help="Request timeout seconds (default: 6)")
    p.add_argument("--name", default="baseline", help="Baseline name (default: baseline)")
    p.add_argument("--record", action="store_true", help="Record baseline instead of comparing")
    p.add_argument("--baselinedir", default="baselines", help="Baseline directory (default: baselines)")
    p.add_argument("--outdir", default="reports", help="Report output directory (default: reports)")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    ensure_dir(args.baselinedir)
    ensure_dir(args.outdir)

    baseline_path = os.path.join(args.baselinedir, f"{args.name}.json")

    # Fetch current response
    try:
        current = fetch_json(args.url, args.timeout)
    except Exception as e:
        print(f"Fetch failed: {e}")
        return 2

    # Record mode
    if args.record:
        payload = {
            "meta": {
                "url": args.url,
                "recorded_at_utc": utc_now_iso(),
                "status_code": current.status_code,
                "latency_ms": current.latency_ms,
            },
            "body": current.json_body,
        }
        save_json(baseline_path, payload)
        print(f"Recorded baseline: {baseline_path}")
        return 0

    # Compare mode
    if not os.path.exists(baseline_path):
        print(f"Baseline not found: {baseline_path}")
        print("Run with --record to create it first.")
        return 3

    baseline = load_json(baseline_path)
    base_status = baseline.get("meta", {}).get("status_code")
    base_body = baseline.get("body")

    status_changed = (base_status != current.status_code)
    diffs = diff_json(base_body, current.json_body, path="$")

    report = {
        "meta": {
            "url": args.url,
            "baseline_file": baseline_path,
            "baseline_status_code": base_status,
            "current_status_code": current.status_code,
            "current_latency_ms": current.latency_ms,
            "generated_at_utc": utc_now_iso(),
        },
        "status_changed": status_changed,
        "diff_count": len(diffs),
        "diffs": diffs[:200],  # cap to keep reports sane
        "notes": "If diff_count is large, consider focusing on specific keys or adding ignore rules.",
    }

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    report_path = os.path.join(args.outdir, f"regression_report_{args.name}_{stamp}.json")
    save_json(report_path, report)

    # Console output
    print("API Regression Summary")
    print("----------------------")
    print(f"URL: {args.url}")
    print(f"Baseline: {baseline_path}")
    print(f"Status changed: {status_changed} (baseline {base_status} -> current {current.status_code})")
    print(f"Diffs: {len(diffs)}")
    print(f"Wrote report: {report_path}")

    # Exit non-zero if regressions found
    return 0 if (not status_changed and len(diffs) == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())

