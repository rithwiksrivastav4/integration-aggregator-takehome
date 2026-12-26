# Integration Aggregator — Runbook

## Prerequisites

- Linux or Ubuntu WSL2
- Docker
- Minikube
- kubectl
- Helm 3
- Python 3.12 with venv
- GNU Make
- curl, jq and OpenSSL

## Quick Start

    make up
    make test
    make smoke
    make perf
    make status

Run make up again to verify idempotency.

## API Documentation

    kubectl port-forward -n integration \
      svc/integration-aggregator 8000:8000

Swagger UI: http://localhost:8000/docs

## Testing

Unit tests are located in tests/.
The end-to-end smoke test is located in scripts/.
Performance results are available in perf/report.md
and the GitHub Actions performance-report artifact.

## Cleanup

    make down

This deletes the dedicated integration-aggregator
Minikube profile.

## Existing Minikube Cluster

For an existing local Minikube cluster:

    make up PROFILE=minikube

The default cluster is protected from make down.
