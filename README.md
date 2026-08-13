# SafeRoll

A deployment safety system for a deliberately boring web service. It builds an
immutable image, rolls it out to Kubernetes, and then asks the deployed service
whether it actually works. If the answer is no, it rolls back and proves the old
version is healthy again before calling the rollback done.

The interesting part is not the application. It is what happens when a deploy
goes wrong.

```
git push  →  CI  →  immutable image  →  rollout  →  post-deploy validation  →  keep it, or roll back
```

## The problem this explores

`kubectl rollout status` returning success is not the same as a working release.

It means pods started and passed their readiness probes. It says nothing about
whether the application returns correct answers, whether it got slower, or whether
it is even the build you meant to ship. Kubernetes cannot know any of that, because
nobody told it what "working" means beyond a probe returning 200.

SafeRoll is built around three releases that make the gap concrete:

| Mode | Probes | Rollout | What catches it |
|---|---|---|---|
| `healthy` | pass | completes | nothing to catch |
| `broken-readiness` | readiness fails forever | stalls, old pods keep serving | Kubernetes, by design |
| `degraded` | both pass | completes successfully | only the smoke test |

The third row is the one worth talking about. Every health check passes, the
rollout succeeds, and a third of requests return 500.

## Visual demo

The deployment dashboard, showing which version is actually live and the history
of how it got there. "Rolled back" is styled as a warning rather than an error,
because a verified rollback means the safety net worked.

<p align="center">
  <br>
  <img src="docs/screenshots/deployment-dashboard.png" alt="SafeRoll deployment dashboard listing recent deployments with status, version, commit and duration" width="820">
  <br>
  <br>
</p>

A real failed deploy, recorded as it happened. The rollout completed, the smoke
test caught a 33% error rate, and the rollback restored and re-verified the
previous version.

<p align="center">
  <br>
  <img src="docs/screenshots/deployment-timeline-rollback.png" alt="Deployment timeline showing rollout completed, smoke checks failed, rollback initiated, previous version restored" width="820">
  <br>
  <br>
</p>

Grafana across two of those failures. The orange band in the top panel is the
degraded version taking over and then being rolled back. The dashed line on the
error panel is the smoke test's own 20% threshold.

<p align="center">
  <br>
  <img src="docs/screenshots/grafana-dashboard.png" alt="Grafana dashboard showing pods by version, request rate, 5xx error rate and latency percentiles across two rollbacks" width="820">
  <br>
  <br>
</p>

## Architecture

<p align="center">
  <br>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/architecture-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/architecture-light.png">
    <img src="docs/diagrams/architecture-light.png" alt="Architecture: git push through CI to GHCR, deploy.sh applying overlays to Kubernetes, SQLite history feeding the dashboard, Prometheus feeding Grafana" width="620">
  </picture>
  <br>
  <br>
</p>

`scripts/deploy.sh` is the centre of it. CI calls it and so does the local demo,
with the same arguments and the same behaviour, so the thing being demonstrated on
a laptop is the thing that runs in the pipeline.

The dashboard and Grafana are separate on purpose. The dashboard answers "what
happened during this deploy" from the recorded history. Grafana answers "how is the
service behaving right now" from live metrics. Conflating them would mean reporting
the past while implying the present.

## Deployment lifecycle

<p align="center">
  <br>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/ci-pipeline-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/ci-pipeline-light.png">
    <img src="docs/diagrams/ci-pipeline-light.png" alt="CI pipeline: five parallel quality gates, then build, scan, deploy and rollout validation" width="700">
  </picture>
  <br>
  <br>
</p>

A real run, all nine stages green:

<p align="center">
  <br>
  <img src="docs/screenshots/github-actions-pipeline.png" alt="GitHub Actions run showing all nine CI stages passing: lint, formatting, types, unit tests, integration tests, docker build, vulnerability scan and deploy to an ephemeral kind cluster" width="820">
  <br>
  <br>
</p>

Nine stages. The five gates run in parallel and all of them block the build.
Images are tagged `sha-<commit>` and never `latest`, and the pipeline deploys what
it just built to a throwaway kind cluster so the image is proven before anyone
trusts it. There is no registry password anywhere: the workflow authenticates to
GHCR with its own short-lived `GITHUB_TOKEN`, and each job grants itself only the
permissions it needs.

Inside the cluster, a rollout looks like this:

<p align="center">
  <br>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/rolling-deployment-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/rolling-deployment-light.png">
    <img src="docs/diagrams/rolling-deployment-light.png" alt="Sequence diagram of a rolling update: surge one pod, wait for readiness, add to endpoints, retire an old pod, repeat, then smoke test" width="680">
  </picture>
  <br>
  <br>
</p>

`maxUnavailable: 0` with `maxSurge: 1` means a rollout may only add capacity, never
remove it first. Every value in the Deployment was chosen rather than copied:

| Setting | Value | Why |
|---|---|---|
| `maxUnavailable` | 0 | A rollout can never reduce serving capacity. This is what makes a readiness failure harmless. |
| `maxSurge` | 1 | One pod at a time, so a bad version reaches at most a third of capacity before it stalls. |
| `progressDeadlineSeconds` | 120 | Turns a stalled rollout into a failed one instead of one that waits forever. |
| `terminationGracePeriodSeconds` | 30 | Long enough for in-flight requests to finish after SIGTERM. |
| `preStop` | `sleep 5` | Gives endpoint removal a head start on SIGTERM, so a shutting-down pod stops receiving new requests first. |
| `revisionHistoryLimit` | 5 | Keeps enough ReplicaSet history for `rollout undo` to have somewhere to go. |
| `replicas` | 3 | Enough that a partial rollout is visible as a fraction. |

## Health checks

<p align="center">
  <br>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/readiness-liveness-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/readiness-liveness-light.png">
    <img src="docs/diagrams/readiness-liveness-light.png" alt="Readiness controls traffic and liveness controls restarts, traced through the healthy, broken-readiness and degraded modes" width="820">
  </picture>
  <br>
  <br>
</p>

Readiness controls traffic. Fail it and the pod leaves the Service endpoints, but
nothing kills it. Liveness controls restarts. Fail it and the container is killed.

They are configured differently because the cost of a wrong answer differs.
Readiness reacts in about 15 seconds, because pulling a pod out of rotation is
cheap and reverses itself. Liveness waits about 30 seconds and checks only that the
process responds, because a restart throws away in-flight work and fixes nothing
that was not broken inside the process.

The failure mode that argument protects against: a liveness probe that checks a
shared dependency will fail on every pod at once when that dependency blips, and
the kubelet will then restart the entire deployment for a problem that was never in
the pods.

## Rollback strategy

<p align="center">
  <br>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/rollback-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/rollback-light.png">
    <img src="docs/diagrams/rollback-light.png" alt="Sequence diagram of a rollback: rollout completes, smoke test fails, rollback initiated, previous version restored and re-verified" width="680">
  </picture>
  <br>
  <br>
</p>

`kubectl rollout undo` returns 0 as soon as the API server accepts the change, at
which point nothing has been restored yet. So a rollback here is only recorded as
successful after the previous version has come back and passed the same smoke test
that rejected the new one. "Rolled back" means verified, not attempted.

Exit codes distinguish the outcomes, because a caller needs to tell them apart:

| Code | Meaning |
|---|---|
| 0 | Deployed and verified healthy. |
| 1 | Failed validation. Previous version restored and verified. |
| 2 | Failed validation, and the rollback itself did not work. A human is needed. |
| 3 | Failed validation, and there was no previous version to roll back to. |

Code 3 covers the first deploy to a fresh cluster. There is no revision to return
to, and calling that a broken rollback would be wrong: the mechanism is fine, and
what needs saying is that the cluster is running a version that failed its checks
with nothing behind it.

## Observability

`demo-service` exposes four signals: request count, request latency, 5xx count, and
a gauge whose labels carry the deployed version and mode. Four is enough to see a
bad release without the dashboard needing an explanation.

The version gauge is the one that matters during a deploy. Each pod reports its
own, so summing by version shows old and new pods side by side, and a rollback
shows up as the new version's band shrinking back to zero.

Prometheus scrapes every 5 seconds, which is far more often than a real cluster
would. A SafeRoll demo is over in about ninety seconds, and at a normal interval a
rollout and its rollback would be four points on a graph.

Prometheus and Grafana are applied separately from any deploy and left running
across all three scenarios. If they went up and down with the application, they
would be missing for exactly the minute worth watching.

## Local setup

Needs Docker, `kind`, `kubectl`, `kustomize` and [`uv`](https://docs.astral.sh/uv/).
No cloud account and no paid anything.

```sh
make kind-up            # create the local cluster
make kind-load          # build the image and load it into the cluster
make observability-up   # Prometheus on :30090, Grafana on :30030
make check              # lint, format, types and tests for both Python projects
```

Then in separate terminals:

```sh
make dashboard          # deployment dashboard on http://127.0.0.1:8081
make load               # steady traffic, so the Grafana panels have something to show
```

`make help` lists everything. `make kind-down` deletes the cluster.

## Demo walkthrough

Each scenario is repeatable and leaves the cluster in a state the next one can run
from. Run them with a terminal attached and they pause between steps for narration;
piped or in CI they run straight through.

```sh
make demo-a   # successful deployment
make demo-b   # readiness failure: the rollout stalls and nothing breaks
make demo-c   # validation failure: the rollout succeeds and the release is bad
```

Scenario A deploys the healthy version and validates it. This exists to establish
what success looks like.

Scenario B deploys the broken-readiness version. The pod starts, stays alive, and
never joins the Service. Because `maxUnavailable` is 0, no old pod is retired, so
all three keep serving and no user-facing request fails. The rollout stalls until
`progressDeadlineSeconds`, then rolls back. This takes about two minutes, most of
it waiting for that deadline.

Captured from a real stalled rollout, this is the whole idea in one screen:

```
$ kubectl get pods -n saferoll
NAME                            READY   STATUS    MODE
demo-service-779fbdc568-c9hcr   true    Running   healthy
demo-service-779fbdc568-drs7k   true    Running   healthy
demo-service-779fbdc568-ltk2z   true    Running   healthy
demo-service-77b8d5649c-xwhsd   false   Pending   broken-readiness

$ kubectl get endpoints demo-service -n saferoll   # addresses receiving traffic
3
```

Four pods exist and three are in the Service. The fourth is running and will never
be added, because readiness is what decides. Nothing is broken for anyone using the
service, and the deploy still fails.

Scenario C deploys the degraded version. Both probes pass, the rollout completes,
and Kubernetes reports success. The smoke test then sends 12 real requests, sees
about a third fail against a 20% threshold, and triggers the rollback. Watch the
Grafana error panel during this one.

## Engineering decisions

Short ADRs, written to be read:

- [0001 Rolling deployment instead of blue/green](docs/adr/0001-rolling-deployment-over-blue-green.md)
- [0002 Readiness and liveness mean different things](docs/adr/0002-readiness-liveness-semantics.md)
- [0003 Immutable image tags from the commit SHA](docs/adr/0003-immutable-image-tagging.md)
- [0004 Validate the release after Kubernetes says it is done](docs/adr/0004-post-deployment-smoke-testing.md)
- [0005 A rollback is not finished until the old version is verified](docs/adr/0005-rollback-strategy.md)

[docs/reliability-decisions.md](docs/reliability-decisions.md) is the shorter tour
of the same ground, including what Kubernetes does and does not guarantee, and why
application metrics catch failures that probes cannot.

Diagram sources are the `.mmd` files in [docs/diagrams](docs/diagrams). Both the
dark and light PNGs are generated from one source per diagram by
`docs/diagrams/render.sh`, so the two variants cannot drift apart.

A few security choices worth naming, since each exists for a reason rather than for
decoration. The container runs as a non-root user with a read-only root filesystem
and all capabilities dropped. Prometheus holds read access to pods and nothing
else, because its scrape config only discovers pods. Grafana has no admin account
and no stored credential at all: anonymous access is read-only and the login form is
disabled, so there is nothing to commit, rotate, or leak. The dashboard opens its
SQLite history read-only at the driver level, so a mistake in a template cannot
corrupt the record it reports on.

## Deliberate limitations

This is scoped as a demonstration, and these are the edges it stops at.

There is no automatic rollback on a metric threshold. Doing it properly needs a
controller comparing against a baseline over a window, which is the point where
this project becomes a worse version of Argo Rollouts. The smoke test's error-rate
check covers the same failure at deploy time, and Grafana makes it visible.

Rollback only reaches the previous revision, because it uses `kubectl rollout undo`.
Going back two versions is a manual `--to-revision`.

Nothing rolls back data. The service has no database and no migrations, so this
never comes up. A service with either would need a plan for schema changes that
outlive a rollback, which is a harder problem than anything here.

The smoke test measures the service as a whole rather than per pod, so during a
rollout with two versions serving it cannot attribute a failure to one of them.
The version assertion covers the usual case.

Twelve smoke-test requests reliably catch a deterministic one-in-three failure and
would not reliably catch a one-in-fifty failure. Rare failures need metrics over
time, not a batch of requests at deploy time.

Prometheus and Grafana store data in `emptyDir` volumes with short retention. This
is demo telemetry and reproducing it means running the demo again.

The local demo changes `MODE` rather than the image tag, so all three overlays
deploy the same `demo-service:dev` image. That is why the Grafana version panel
groups by version and mode together: grouping on version alone would show one flat
band locally. In CI, where every build gets its own commit-SHA tag, the version
half of that label carries the change.

Single-node `kind` cluster, so the PodDisruptionBudget is never exercised by a real
node drain and there is nothing to say about multi-zone behaviour.
