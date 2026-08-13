# 0004. Validate the release after Kubernetes says it is done

Status: accepted
Date: 2026-08-13

## Context

`kubectl rollout status` returning success means every pod in the new ReplicaSet
started and passed its readiness probe. That is a statement about scheduling and
probes. It is not a statement about whether the application works.

A release can pass every probe and still be broken. It can return 500 on the
endpoint users care about while `/health/ready` returns 200, because the probe
never touches that code path. It can be dramatically slower than the version it
replaced. It can be the wrong build entirely, if a tag or a cache went wrong.

CI passing does not close this gap either. CI tests the code in isolation. It
cannot test the thing that was actually deployed, running with the config it was
actually given, reachable through the Service that real traffic uses.

## Decision

After the rollout completes, `scripts/deploy.sh` runs `scripts/smoke_test.py`
against the Service and treats a non-zero exit as a failed deployment.

Three checks:

`GET /health/ready` must return 200, retried up to 10 times a second apart. This
overlaps with what Kubernetes already checked, and it is kept because it
distinguishes "the rollout finished but the Service is not routing" from a
genuine application fault.

`GET /api/version` must report the version being deployed, as
[0003](0003-immutable-image-tagging.md) describes.

A batch of 12 requests goes to `/api/roll`, the one endpoint carrying real
behaviour, and no more than 20% may fail. This is the check that catches degraded
mode, where readiness has already passed.

The test runs through a port-forward to the Service rather than to a specific
pod, so it exercises the path real traffic takes, including the endpoint routing
that readiness controls.

It is stdlib-only Python. It runs on a CI runner and on a laptop, and needing a
virtualenv first would be one more thing to go wrong at the moment something is
already going wrong.

## Consequences

A deploy that Kubernetes considers finished can still be rejected, which is the
entire point.

The 20% threshold is a judgement, not a measurement. Degraded mode fails every
third request, so it lands around 33% and trips the check with margin. A real
service would set this from its error budget.

Twelve requests is a small sample. It reliably catches a deterministic one-in-three
failure and would not reliably catch a one-in-fifty failure. Catching rare
failures needs metrics over time rather than a batch of requests at deploy time,
which is what the Grafana panels are for.

The smoke test measures the service as a whole, not per pod. During a rollout with
two versions serving, a failure does not identify which version caused it. The
version assertion covers the common case, since a completed rollout means only the
new version should be answering.
