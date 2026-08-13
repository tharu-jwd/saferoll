# Reliability decisions

The [ADRs](adr/) record decisions and the reasoning behind them. This document is
the shorter version of the same ground: the things worth being able to explain out
loud, and the three demo modes they are built around.

## The three modes

`MODE` selects the behaviour of `demo-service`. All three are deliberate, and none
of them are random, so a demo produces the same result every time.

`healthy` behaves normally. Both probes pass and requests succeed.

`broken-readiness` starts fine and never passes readiness. `/health/ready` returns
503 forever while `/health/live` keeps returning 200. This separates two ideas that
are easy to conflate: the process being alive, and the process being able to serve.

`degraded` passes both probes and still serves badly. Every third request to
`/api/roll` returns 500 and every request has 800ms of latency added. Health checks
see nothing wrong, because nothing they check is wrong.

The failure is counted rather than randomised (every Nth request, not a coin flip)
so the observed error rate is stable at about 33% and the smoke test's 20%
threshold trips reliably instead of sometimes.

## Readiness and liveness

They control different mechanisms. Readiness controls traffic: fail it and the pod
leaves the Service endpoints, but nothing kills it. Liveness controls restarts:
fail it and the kubelet kills the container.

Readiness controls traffic because removing a pod from rotation is cheap and
reversible. A pod that cannot serve right now should not be sent requests, and if
it recovers it rejoins on the next successful probe. No state is lost either way.

Liveness should be conservative because restarting is expensive and irreversible.
It throws away in-flight requests and any warm state. Worse, if a liveness probe
checks a shared dependency, an outage in that dependency fails the probe on every
pod at once and the kubelet restarts the entire deployment for a problem that was
never in the pods. A dependency blip becomes a self-inflicted crash loop. So
liveness here checks only that the process responds, and nothing else.

Details and probe timings are in
[ADR 0002](adr/0002-readiness-liveness-semantics.md).

## Rolling deployment behaviour

`maxUnavailable: 0` means a rollout may only add capacity, never remove it first.
`maxSurge: 1` means one extra pod at a time. Together they make a deploy a sequence
of small steps: start a pod, wait for it to be ready, add it to the Service, retire
one old pod, repeat.

The consequence is that a readiness failure cannot take the service down. New pods
never become ready, so old pods are never retired, and the rollout stalls with full
capacity still serving. See
[ADR 0001](adr/0001-rolling-deployment-over-blue-green.md).

`progressDeadlineSeconds: 120` is what turns a stalled rollout into a failed one,
rather than one that waits indefinitely.

## Graceful shutdown

When a pod is deleted, two things happen at once: the kubelet sends SIGTERM, and
the endpoints controller removes the pod from the Service. They race, and if
SIGTERM wins the pod can still be receiving new requests while it is shutting down.
Those requests fail for no good reason.

The `preStop` hook sleeps 5 seconds before SIGTERM is sent, which gives endpoint
propagation a head start. `terminationGracePeriodSeconds: 30` then leaves time for
requests already in flight to finish before the container is killed.

Neither number is magic. The preStop sleep needs to exceed how long endpoint
removal takes to propagate to every node. The grace period needs to exceed the
slowest normal request.

## Immutable image tags

A tag is a pointer. `latest` can point somewhere different tomorrow, which breaks
three things: Kubernetes cannot detect that the pod template changed, so applying
it is a no-op; rollback becomes meaningless, because the previous template also
said `latest` and may now resolve to the broken image; and a running pod cannot be
traced back to a commit.

Every image here is tagged with its commit SHA, and the same string is baked in and
reported by `/api/version` so the smoke test can assert the cluster is running the
build that was intended. See
[ADR 0003](adr/0003-immutable-image-tagging.md).

## Why passing CI does not mean the deploy worked

CI tests the code. It runs against a checkout, with test configuration, on a
runner. What it cannot test is the artifact that actually got deployed, running with
the configuration it was actually given, reachable through the Service that real
traffic uses.

Things that pass CI and still break in the cluster: a missing or wrong environment
variable, a manifest that points at the wrong tag, an image whose layer cache went
stale, a readiness probe pointed at a path that does not exist, a resource limit
low enough to get the container OOM-killed under real load.

None of those are code defects, so no amount of testing the code finds them. They
are only visible by asking the deployed thing whether it works.

## What Kubernetes does and does not guarantee

It guarantees that it will try to reach the state you declared: run this many
replicas of this image, restart containers that fail liveness, keep pods that fail
readiness out of the Service, and stop a rollout that stops making progress.

It does not guarantee that the state you declared is any good. `rollout status`
reporting success means pods started and passed their probes. It says nothing about
whether the application returns correct answers, whether it is fast, or whether it
is even the build you meant to ship. Kubernetes has no opinion on any of that,
because you never told it what "working" means beyond a probe returning 200.

Closing that gap is what the smoke test is for.
See [ADR 0004](adr/0004-post-deployment-smoke-testing.md).

## Smoke tests and rollback

The smoke test runs after the rollout completes and asks the deployed service three
questions: are you ready, are you the version I deployed, and does a batch of real
requests mostly succeed. A non-zero exit means the deployment failed regardless of
what Kubernetes thinks.

A failure triggers a rollback, and the rollback is not reported as successful until
the restored version has passed the same smoke test. "Rolled back" here means
verified healthy, not that `kubectl rollout undo` returned 0. The reasoning, and
the exit codes that distinguish a verified rollback from a broken one, are in
[ADR 0005](adr/0005-rollback-strategy.md).

## Why application metrics catch what probes miss

A probe answers one narrow question at one instant, about one pod, on a path
somebody chose in advance. It is a boolean.

Degraded mode is the counterexample this project is built around. Both probes pass,
because the health endpoints work perfectly. A third of business requests fail.
There is no probe you could add that would notice, short of making the probe itself
send real business traffic and measure the outcome, at which point it is not a
probe any more.

Metrics answer a different shape of question: what proportion of requests failed
over the last minute, and how does that compare to before the deploy. That is a
rate over time across all pods, which is not something a probe can express.

`demo-service` exposes four signals for this: request count, request latency, 5xx
count, and a gauge whose labels carry the deployed version and mode. Four is enough
to see a bad release and not so many that the dashboard needs explaining.

The version gauge is the useful one during a deploy. Each pod reports its own, so
summing by version shows old and new pods side by side, and a rollback shows up as
the new version's share shrinking back to zero.

SafeRoll stops at showing this. It does not roll back automatically on a metric
threshold, which would need a controller comparing against a baseline over a
window, and is the point where a project like this turns into a worse version of
Argo Rollouts. The smoke test's error-rate check covers the same failure at deploy
time, and the Grafana panels make the problem visible for the demo.
