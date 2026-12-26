.RECIPEPREFIX := >
PROFILE ?= integration-aggregator

.PHONY: up down test smoke perf status lint

up:
>PROFILE="$(PROFILE)" bash scripts/up.sh

down:
>@test "$(PROFILE)" = "integration-aggregator" || (echo "Refusing to delete a non-project cluster"; exit 1)
>minikube delete -p "$(PROFILE)"

test:
>bash scripts/setup-python.sh
>.venv/bin/python -m pytest -v

smoke:
>bash scripts/smoke.sh

perf:
>PATH="$(CURDIR)/.venv/bin:$$PATH" bash perf/run.sh

status:
>kubectl get pods,svc -n integration
>helm list -n integration

lint:
>helm lint charts/integration-aggregator
