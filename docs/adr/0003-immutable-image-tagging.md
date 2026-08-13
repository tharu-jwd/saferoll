# 0003. Immutable image tags from the commit SHA

Status: accepted
Date: 2026-08-13

## Context

A container tag is a pointer, not a fingerprint. `myapp:latest` can mean a
different image today than it did yesterday, and nothing about the tag records
that it changed.

Three specific problems follow from deploying a mutable tag:

Kubernetes cannot tell that anything changed. If the pod template still says
`myapp:latest`, applying it again is a no-op, so a "deploy" quietly does nothing.
Working around that with `imagePullPolicy: Always` plus a pod restart replaces
determinism with a race.

Rollback stops meaning anything. `kubectl rollout undo` restores the previous pod
template, but if that template also said `latest`, it now pulls whatever `latest`
currently points at, which may be the broken image you were rolling back from.

Nothing can be traced. Given a running pod there is no way back to the commit
that produced it.

## Decision

Every image is tagged `sha-<first 12 of the commit SHA>` and pushed to GHCR.
`latest` is never built, pushed, or deployed.

The same string is baked into the image at build time as `APP_VERSION`, and
`GET /api/version` reports it. The smoke test asserts that the version the
service reports matches the tag being deployed.

That assertion is the part worth keeping. It closes the gap between "Kubernetes
says it applied the manifest" and "the running process is actually the build I
intended", which catches a stale cached layer, a wrong tag in an overlay, and a
pod that never restarted.

Locally the tag is `dev`, and the Makefile passes `--build-arg APP_VERSION=dev`
so the same assertion holds. Skipping that is not harmless: the Dockerfile
defaults `APP_VERSION` to `unknown`, so an image built without the argument
reports a version that can never match its own tag, and every local deploy fails
its smoke test.

## Consequences

Deploys are traceable. A running pod's version string is a commit.

Rollback is exact. The previous pod template names an immutable tag, so undoing a
rollout can only produce the image that was running before.

Every commit that reaches CI produces an image, so the registry accumulates them.
For a demo repository this costs nothing. A real project would add a retention
policy.

There is no human-readable "current" tag to pull. That is the intended trade:
convenience for anyone typing `docker pull` by hand, in exchange for a tag that
cannot lie about what it contains.
