#!/usr/bin/env python3
"""Post-deployment smoke test.

`kubectl rollout status` reporting success only means Kubernetes finished
scheduling and marking pods ready - it says nothing about whether the
application actually works. This script is the check that closes that
gap, run by scripts/deploy.sh once the rollout completes. See
docs/adr/0004-post-deployment-smoke-testing.md.

Exit code 0 means the release is healthy. Any non-zero exit tells
deploy.sh to roll back.

Deliberately stdlib-only: this runs on whatever's driving the deploy
(a CI runner or someone's laptop) and shouldn't need a virtualenv set up
first.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


def _get(url: str, timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, method="GET")  # noqa: S310 - fixed http(s) URLs only
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except urllib.error.URLError as exc:
        raise ConnectionError(f"could not reach {url}: {exc.reason}") from exc


def check_ready(base_url: str, timeout: float, retries: int, delay: float) -> CheckResult:
    last: str | int = "never attempted"
    for attempt in range(1, retries + 1):
        try:
            status, _ = _get(f"{base_url}/health/ready", timeout)
        except ConnectionError as exc:
            last = str(exc)
            time.sleep(delay)
            continue
        last = status
        if status == 200:
            return CheckResult("GET /health/ready", True, f"200 OK (attempt {attempt}/{retries})")
        time.sleep(delay)
    return CheckResult("GET /health/ready", False, f"never returned 200, last result: {last}")


def check_version(base_url: str, timeout: float, expected_version: str | None) -> CheckResult:
    try:
        status, body = _get(f"{base_url}/api/version", timeout)
    except ConnectionError as exc:
        return CheckResult("GET /api/version", False, str(exc))
    if status != 200:
        return CheckResult("GET /api/version", False, f"status {status}")

    payload = json.loads(body)
    reported = payload.get("version")
    if expected_version is not None and reported != expected_version:
        return CheckResult(
            "GET /api/version",
            False,
            f"expected version {expected_version!r}, service reports {reported!r}",
        )
    return CheckResult("GET /api/version", True, f"version={reported} mode={payload.get('mode')}")


def check_representative_requests(
    base_url: str, timeout: float, request_count: int, max_error_rate: float
) -> CheckResult:
    """Send a batch of real traffic at the business endpoint.

    This is what catches the degraded-mode scenario: readiness has
    already passed by the time this runs, but a slice of requests here
    come back as 5xx, which is exactly the failure class readiness
    probes cannot see.
    """
    errors = 0
    for _ in range(request_count):
        try:
            status, _ = _get(f"{base_url}/api/roll", timeout)
        except ConnectionError:
            errors += 1
            continue
        if status >= 500:
            errors += 1

    error_rate = errors / request_count
    ok = error_rate <= max_error_rate
    detail = (
        f"{errors}/{request_count} requests failed "
        f"({error_rate:.0%} observed, {max_error_rate:.0%} threshold)"
    )
    return CheckResult("representative requests", ok, detail)


def run_checks(args: argparse.Namespace) -> list[CheckResult]:
    return [
        check_ready(args.base_url, args.timeout, args.ready_retries, args.ready_delay),
        check_version(args.base_url, args.timeout, args.expected_version),
        check_representative_requests(
            args.base_url, args.timeout, args.request_count, args.max_error_rate
        ),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("base_url", help="e.g. http://127.0.0.1:18080")
    parser.add_argument(
        "--expected-version", default=None, help="fail if /api/version reports anything else"
    )
    parser.add_argument("--timeout", type=float, default=3.0, help="per-request timeout in seconds")
    parser.add_argument("--ready-retries", type=int, default=10)
    parser.add_argument("--ready-delay", type=float, default=1.0)
    parser.add_argument("--request-count", type=int, default=12, help="requests sent to /api/roll")
    parser.add_argument(
        "--max-error-rate", type=float, default=0.2, help="0.2 = tolerate up to 20% failures"
    )
    args = parser.parse_args(argv)
    args.base_url = args.base_url.rstrip("/")

    results = run_checks(args)

    passed = True
    for result in results:
        print(f"[{'PASS' if result.ok else 'FAIL'}] {result.name}: {result.detail}")
        passed = passed and result.ok

    if not passed:
        print("smoke test FAILED", file=sys.stderr)
        return 1

    print("smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
