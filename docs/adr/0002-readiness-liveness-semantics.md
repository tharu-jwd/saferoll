# 0002. Readiness and liveness mean different things

Status: accepted
Date: 2026-08-13

## Context

Readiness and liveness probes are easy to configure identically, and doing so is
a common mistake. They control different mechanisms and a probe pointed at the
wrong one causes real damage.

Readiness controls traffic. When it fails, the pod is removed from the Service
endpoints and stops receiving requests. Nothing kills it.

Liveness controls restarts. When it fails past `failureThreshold`, the kubelet
kills the container and the pod restarts.

The failure mode worth avoiding: a liveness probe that checks something outside
the process, such as a database connection. If that dependency goes down, every
pod fails liveness at once, the kubelet restarts all of them, and the restarts
achieve nothing because the problem was never in the pods. A dependency outage
becomes a crash loop across the whole deployment.

## Decision

`/health/live` reports whether the process is running and can serve a request. It
returns 200 unconditionally and never consults application state. Even in
degraded mode, where a third of business requests fail, liveness still passes:
restarting the pod would not fix a deliberately degraded release, so restarting
it is the wrong response.

`/health/ready` reports whether this pod should receive traffic. It consults
application state, and in broken-readiness mode it returns 503 forever.

Neither endpoint calls into the degraded-behaviour controller. A probe that
degrades along with the thing it is checking cannot tell you anything.

Timings, chosen rather than copied:

Readiness runs every 5s with a 2s timeout and `failureThreshold: 3`, so a pod
leaves the load balancer roughly 15s after it stops being able to serve. Traffic
decisions should be quick, and the cost of a wrong one is low: the pod comes back
when it passes again.

Liveness runs every 10s with `initialDelaySeconds: 5` and `failureThreshold: 3`,
so a container is killed after roughly 30s of being unresponsive. Restart
decisions should be slow, because the cost of a wrong one is a restart that
throws away in-flight requests and fixes nothing.

## Consequences

Broken-readiness mode is survivable. The pod starts, stays running, never joins
the Service, and the rollout stalls without any user-visible failure. Liveness
keeps passing throughout, so Kubernetes does not thrash trying to restart a
process that is working exactly as instructed.

Degraded mode gets past both probes, which is the honest outcome: neither probe
is designed to catch elevated error rates. Something else has to.
See [0004](0004-post-deployment-smoke-testing.md).

The service has no startup probe. It starts in well under a second, so the 2s
`initialDelaySeconds` on readiness covers it. An application with a slow start
would want one, so that a long boot is not mistaken for a liveness failure.
