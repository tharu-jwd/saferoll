.DEFAULT_GOAL := help

CLUSTER_NAME := saferoll
NAMESPACE    := saferoll
# The tag and the APP_VERSION baked into the image have to agree, because
# smoke_test.py asserts that /api/version reports the same string as the tag
# being deployed - that assertion is what proves the cluster is running the
# image you think it is, rather than a cached older one. CI does the same with
# the commit SHA; locally the string is just "dev".
IMAGE_TAG    := dev
IMAGE        := demo-service:$(IMAGE_TAG)

.PHONY: help
help: ## show available targets
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

# --- quality gates -----------------------------------------------------
# Same checks CI runs, over both Python projects. scripts/ has no pyproject
# of its own (deliberately dependency-free stdlib scripts) so it borrows
# demo-service's toolchain.

.PHONY: test lint fmt typecheck check
test: ## run all tests
	cd demo-service && uv run pytest
	cd dashboard && uv run pytest

lint: ## ruff check everything
	cd demo-service && uv run ruff check . ../scripts
	cd dashboard && uv run ruff check .

fmt: ## ruff format --check everything
	cd demo-service && uv run ruff format --check . ../scripts
	cd dashboard && uv run ruff format --check .

typecheck: ## mypy everything
	cd demo-service && uv run mypy src ../scripts
	cd dashboard && uv run mypy src

check: lint fmt typecheck test ## run every quality gate

.PHONY: build
build: ## build the demo-service image, tagged for local kind use
	docker build --build-arg APP_VERSION=$(IMAGE_TAG) -t $(IMAGE) demo-service

# --- local kind cluster --------------------------------------------------

.PHONY: kind-up kind-down kind-load
kind-up: ## create the local kind cluster
	scripts/kind-cluster.sh up

kind-down: ## delete the local kind cluster
	scripts/kind-cluster.sh down

kind-load: build ## load the locally built image into kind
	kind load docker-image $(IMAGE) --name $(CLUSTER_NAME)

# --- deploy / demo scenarios ----------------------------------------------

.PHONY: deploy-healthy deploy-broken deploy-degraded
deploy-healthy: ## deploy the healthy overlay and validate
	scripts/deploy.sh healthy $(IMAGE)

deploy-broken: ## deploy the broken-readiness overlay and validate
	scripts/deploy.sh broken-readiness $(IMAGE)

deploy-degraded: ## deploy the degraded overlay and validate
	scripts/deploy.sh degraded $(IMAGE)

# --- observability --------------------------------------------------------
# Applied separately from any deploy, and left running across all three demo
# scenarios - the stack has to be up *before* the deploy you want to watch.

.PHONY: observability-up observability-down load
observability-up: ## deploy prometheus + grafana
	kubectl apply -k k8s/observability
	kubectl -n saferoll-monitoring rollout status deployment/prometheus --timeout=120s
	kubectl -n saferoll-monitoring rollout status deployment/grafana --timeout=120s
	@echo
	@echo "  prometheus  http://127.0.0.1:30090"
	@echo "  grafana     http://127.0.0.1:30030  (anonymous, read-only)"

observability-down: ## remove prometheus + grafana
	kubectl delete -k k8s/observability --ignore-not-found=true

load: ## generate steady traffic so the Grafana panels have data (Ctrl-C to stop)
	scripts/load.sh

# --- dashboard ------------------------------------------------------------

# DEMO_SERVICE_URL points at the NodePort that k8s/kind-config.yaml maps to
# the host, so live health works with the cluster up and degrades to "not
# probed" rather than a misleading red when it isn't.
.PHONY: dashboard
dashboard: ## serve the deployment dashboard on :8081
	cd dashboard && \
	  DASHBOARD_DB_PATH=$(CURDIR)/dashboard/data/deployments.db \
	  DEMO_SERVICE_URL=http://127.0.0.1:30080 \
	  uv run uvicorn saferoll_dashboard.app:app --port 8081

.PHONY: demo-a demo-b demo-c
demo-a: ## Scenario A - successful deployment
	scripts/demo/scenario-a-success.sh

demo-b: ## Scenario B - readiness failure
	scripts/demo/scenario-b-readiness-failure.sh

demo-c: ## Scenario C - post-deploy smoke failure + rollback
	scripts/demo/scenario-c-smoke-failure-rollback.sh
