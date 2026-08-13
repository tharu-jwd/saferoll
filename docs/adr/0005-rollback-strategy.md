# 0005. A rollback is not finished until the old version is verified

Status: accepted
Date: 2026-08-13

## Context

The naive rollback is one line:

```sh
kubectl rollout undo deployment/demo-service
```

It returns 0 as soon as the API server accepts the change. At that moment nothing
has been restored: the previous ReplicaSet is scaling up, pods are starting, and
none of them have passed a probe yet. A script that exits here has reported
success for work that has not happened.

Worse, it has reported success without checking the thing that matters. The reason
for rolling back is that a version failed validation. Restoring the previous
version and not validating it repeats the original mistake, one version earlier.
The previous version was healthy when it was deployed, which is not the same as
being healthy now.

## Decision

`roll_back()` in `scripts/deploy.sh` does four things, and only the last one
records success.

It records the cause as its own event before touching the cluster, so the
dashboard timeline shows why the rollback happened as a distinct step rather than
as a string buried in a reason field.

It runs `kubectl rollout undo`.

It waits until three counts agree: ready replicas, updated replicas, and live pod
count all equal the desired replica count. Checking `readyReplicas` alone is not
enough, because with `maxUnavailable: 0` the old pods stay ready throughout.
`updatedReplicas` confirms the count is on the reverted template. The live pod
count rules out a terminating pod that is still Running and can still receive a
port-forwarded request.

This is also why it polls the Deployment directly instead of calling
`kubectl rollout status`. Once a rollout has tripped `progressDeadlineSeconds`,
the Progressing condition stays False for a while even after undo has genuinely
restored every pod, so `rollout status` reports the old failure rather than the
current state.

It re-runs the smoke test against the restored version. Only if that passes is the
deployment recorded as `rolled_back`.

Exit codes distinguish the outcomes, because a caller needs to tell them apart:

- `0` deployed and verified healthy
- `1` failed validation, previous version restored and verified
- `2` failed validation, and the rollback itself did not work
- `3` failed validation, and there was no previous version to roll back to

Code 3 exists because a first deploy to a fresh cluster has no revision to return
to. `rollout undo` fails in that case, and reporting it as a broken rollback would
be wrong twice over: the rollback mechanism is fine, and what needs saying is that
the cluster is now running a version that failed its checks with nothing to fall
back to.

## Consequences

`rolled_back` in the deployment history means verified, so the dashboard's
"rolled back" badge can be trusted. That is why it is styled as a warning rather
than an error: a verified rollback means the safety net worked.

Exit code 2 means a human is needed, and the script says so instead of exiting 0
and leaving someone to discover it later.

A rollback takes longer than `rollout undo` alone, roughly the rollout time plus a
smoke test. Spending that time is the difference between believing the old version
is back and knowing it.

Rollback depends on `kubectl rollout undo`, so it can only reach the previous pod
template. Rolling back two versions, or to an arbitrary older image, is not
something this handles. `revisionHistoryLimit: 5` keeps the history for a manual
`--to-revision` if someone needs it.

Nothing here rolls back data. The demo service has no database and no migrations.
A service with either would need a strategy for schema changes that outlive a
rollback, which is a genuinely harder problem and out of scope.
