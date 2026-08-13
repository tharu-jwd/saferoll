# 0001. Rolling deployment instead of blue/green

Status: accepted
Date: 2026-08-13

## Context

SafeRoll needs a deployment strategy that can demonstrate a bad release being
caught and reversed. The obvious candidates are a rolling update, blue/green, and
canary.

Blue/green is the easiest thing to reason about: stand up a complete second
environment, test it, then flip traffic. It also doubles the resource cost for
the duration of the deploy, needs somewhere to put the traffic switch, and hides
the behaviour this project exists to show. In blue/green nothing interesting
happens to the old version while the new one is being validated, because the two
never share traffic.

A rolling update is what Kubernetes does natively, with no extra controller and
no service mesh. It also produces the failure modes worth studying: a partially
completed rollout, two versions serving at once, and a pod that starts but never
becomes ready.

Canary would need traffic splitting by percentage, which in practice means an
ingress controller or a service mesh. Both are more moving parts than this
project is willing to carry.

## Decision

Use a Kubernetes rolling update with `maxUnavailable: 0` and `maxSurge: 1`.

`maxUnavailable: 0` means the rollout is never allowed to reduce serving
capacity. It may only add a pod and wait. `maxSurge: 1` limits it to one extra
pod at a time, so a deploy of 3 replicas moves in three discrete steps rather
than replacing everything at once.

`progressDeadlineSeconds: 120` bounds how long a stuck rollout can sit there.
Without it a rollout that never progresses waits forever and the deploy script
has to invent its own timeout.

## Consequences

The broken-readiness demo works because of `maxUnavailable: 0`. A new pod comes
up, never passes readiness, and the rollout stalls with all three original pods
still serving traffic. Nothing breaks for users. That is the point: readiness
failures are the safe kind of failure, and this configuration is what makes them
safe.

A deploy takes longer than blue/green would, because each replica waits for the
next one to be ready. For 3 replicas of a trivial service this is a few tens of
seconds.

Two versions serve traffic at the same time during every deploy. The application
has to tolerate that, which for this service is free (it holds no state and has
no database), but it is a real constraint that blue/green would avoid.

Rollback is `kubectl rollout undo`, which relies on the previous ReplicaSet still
existing. `revisionHistoryLimit: 5` keeps enough history for that.

The first deploy to a fresh cluster has no previous revision, so it cannot roll
back. See [0005](0005-rollback-strategy.md) for how that case is handled.
