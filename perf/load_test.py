import asyncio
import math
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:18000"

HEADERS = {
    "x-api-key": (
        ROOT / ".local" / "caller-key"
    ).read_text().strip()
}

CONCURRENCY_LEVELS = [1, 5, 10]
TOTAL_REQUESTS = 40


async def retrieve_token(client, seen):
    started = time.perf_counter()

    response = await client.get("/dex/testuser")

    if response.status_code != 202:
        raise RuntimeError(
            f"Token request returned HTTP {response.status_code}"
        )

    request_id = response.json()["request_id"]

    if request_id in seen:
        raise RuntimeError("Duplicate request ID")

    seen.add(request_id)

    location = response.headers.get("location")

    if location != f"/requests/{request_id}":
        raise RuntimeError("Invalid request location")

    deadline = time.monotonic() + 30

    while time.monotonic() < deadline:
        response = await client.get(location)

        if response.status_code == 200:
            result = response.json()

            if (
                result.get("status") != "completed"
                or not result.get("access_token")
            ):
                raise RuntimeError("Token retrieval failed")

            return (time.perf_counter() - started) * 1000

        if response.status_code != 202:
            raise RuntimeError(
                f"Polling returned HTTP {response.status_code}"
            )

        await asyncio.sleep(0.05)

    raise RuntimeError("Polling timed out")


async def run_level(client, concurrency, seen):
    semaphore = asyncio.Semaphore(concurrency)
    timings = []
    failures = []

    async def run_one():
        async with semaphore:
            try:
                latency = await retrieve_token(client, seen)
                timings.append(latency)
            except RuntimeError as error:
                failures.append(str(error))
            except Exception as error:
                failures.append(type(error).__name__)

    start = time.perf_counter()

    await asyncio.gather(
        *(run_one() for _ in range(TOTAL_REQUESTS))
    )

    duration = time.perf_counter() - start

    timings.sort()

    p50 = statistics.median(timings) if timings else 0

    p95 = (
        timings[math.ceil(len(timings) * 0.95) - 1]
        if timings else 0
    )

    result = {
        "concurrency": concurrency,
        "requests": TOTAL_REQUESTS,
        "success": len(timings),
        "failed": len(failures),
        "p50": p50,
        "p95": p95,
        "throughput": len(timings) / duration,
    }

    print(
        f"Concurrency={concurrency} | "
        f"Success={result['success']} | "
        f"Failed={result['failed']} | "
        f"p50={p50:.2f}ms | "
        f"p95={p95:.2f}ms | "
        f"Throughput={result['throughput']:.2f} req/s"
    )

    for failure in sorted(set(failures)):
        print("Failure:", failure)

    return result


async def main():
    results = []
    seen = set()

    async with httpx.AsyncClient(
        base_url=BASE_URL,
        headers=HEADERS,
        timeout=10,
        trust_env=False
    ) as client:

        for concurrency in CONCURRENCY_LEVELS:
            result = await run_level(
                client,
                concurrency,
                seen
            )
            results.append(result)

    lines = [
        "# Performance Test Report",
        "",
        f"Timestamp: {datetime.now(timezone.utc).isoformat()}",
        "",
        "Provider: Dex OIDC",
        "",
        "Environment: Minikube, Kubernetes and OpenBao.",
        "",
        "Latency includes token request and polling until completion.",
        "Percentiles include successful requests only.",
        "Throughput measures successful completions per second.",
        "The client runs outside the application container via port forwarding.",
        "",
        "| Concurrency | Requests | Success | Failed | p50 (ms) | p95 (ms) | Requests/sec |",
        "|---:|---:|---:|---:|---:|---:|---:|"
    ]

    for r in results:
        lines.append(
            f"| {r['concurrency']} | {r['requests']} | "
            f"{r['success']} | {r['failed']} | "
            f"{r['p50']:.2f} | {r['p95']:.2f} | "
            f"{r['throughput']:.2f} |"
        )

    report = ROOT / "perf" / "report.md"
    report.write_text("\n".join(lines) + "\n")

    print("\nPerformance report generated: perf/report.md")

    if any(r["failed"] for r in results):
        raise SystemExit("PERFORMANCE TEST FAILED")

    print("PERFORMANCE TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())
