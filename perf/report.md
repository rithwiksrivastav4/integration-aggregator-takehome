# Performance Test Report

Timestamp: 2026-12-26T09:41:12.010319+00:00

Provider: Dex OIDC

Environment: Minikube, Kubernetes and OpenBao.

Latency includes token request and polling until completion.
Percentiles include successful requests only.
Throughput measures successful completions per second.
The client runs outside the application container via port forwarding.

| Concurrency | Requests | Success | Failed | p50 (ms) | p95 (ms) | Requests/sec |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 40 | 40 | 0 | 62.89 | 78.69 | 21.82 |
| 5 | 40 | 40 | 0 | 31.30 | 155.87 | 85.50 |
| 10 | 40 | 40 | 0 | 99.78 | 269.50 | 65.14 |
