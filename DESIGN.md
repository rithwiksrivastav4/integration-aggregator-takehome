# Integration Aggregator — Design

## Architecture

The Integration Aggregator is a Python FastAPI service
that provides a common API for managing OAuth integrations.

Components:

- FastAPI: provider registration, consent orchestration,
  callback handling and asynchronous token retrieval.
- OpenBao: secure storage of OAuth client credentials
  and provider tokens.
- OAuthApp plugin: authorization URL generation, code
  exchange, token retrieval and refresh.
- Dex: local OIDC identity provider for automated testing.
- Kubernetes: application deployment and service discovery.
- Helm: parameterized, repeatable application deployment.

## Request Flow

1. An operator registers an OAuth provider.
2. A caller initiates a user connection.
3. The service returns an authorization URL and state.
4. The user authenticates with the provider.
5. The callback validates state and delegates the
   authorization-code exchange to OpenBao.
6. Token requests return HTTP 202 and a request ID.
7. Background workers retrieve credentials from OpenBao.
8. Polling the request endpoint returns the access token
   when the operation completes.

## Storage and Security

OpenBao owns provider secrets and OAuth credentials.
The aggregator keeps only provider metadata, connection
state, queued jobs and temporary request results in memory.

Separate API keys authorize operator and caller operations.
The application uses a restricted OpenBao policy and runs
as a non-root container. Local credentials are excluded
from Git, and runtime credentials enter Kubernetes through
Secrets. Sensitive responses use Cache-Control: no-store.

## Deployment and Testing

The Makefile provisions Minikube, OpenBao, the OAuthApp
plugin, Dex and the aggregator. Repeat deployments reuse
existing resources.

GitHub and Dex OIDC were tested successfully. Dex is the
second provider and enables unattended CI authentication.

GitHub Actions runs unit tests, a fresh deployment,
idempotency verification, OAuth smoke and performance tests,
then publishes the application image and Helm chart to GHCR.

## Production Improvements

The current implementation is intended for the take-home
assignment and uses a single replica with in-memory state.
Production deployment would require durable distributed
state, highly available OpenBao storage, TLS, Kubernetes
workload authentication, stronger caller identity and
authorization, credential rotation, monitoring, rate limits
and improved failure recovery.
