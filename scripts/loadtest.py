"""
Load test for a running stack, through the public API, the way a customer integration uses it.

    # stack with the canned engine, so no Gemini spend:
    EXTRACTION__ENGINE_ORDER='["loadtest"]' docker compose up --build
    python scripts/loadtest.py --base-url http://localhost:8000 --tenants 10 --docs 20 --concurrency 50

What it does
  1  signs up N tenants and creates an API key for each
  2  POSTs `docs` distinct PDFs per tenant to /api/public/v1/extractions, `concurrency` at a time
  3  polls each extraction until completed or failed
  4  isolation check: every tenant asks for another tenant's extraction ids and must get 404
  5  prints latency percentiles, throughput and error counts; exits 1 on any error or isolation leak

Never point it at production: it creates tenants. Rate limits apply, so raise
RATE_LIMIT__REQUESTS_PER_MINUTE (and the free plan's monthly_requests) on the stack under test.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
import uuid

import httpx2
import pymupdf


def make_pdf(text: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1)))]


async def main(args: argparse.Namespace) -> int:
    run = uuid.uuid4().hex[:8]
    limits = httpx2.Limits(max_connections=args.concurrency, max_keepalive_connections=args.concurrency)
    errors: dict[str, int] = {}
    upload_ms: list[float] = []
    done_s: list[float] = []

    def error(kind: str) -> None:
        errors[kind] = errors.get(kind, 0) + 1

    async with httpx2.AsyncClient(base_url=args.base_url, timeout=60, limits=limits) as client:
        keys: list[str] = []
        for n in range(args.tenants):
            signup = await client.post(
                "/api/auth/signup",
                json={
                    "email": f"load-{run}-{n}@example.com",
                    "password": "load-test-password-1",
                    "name": "Load Test",
                    "organization_name": f"Load {run} {n}",
                },
            )
            signup.raise_for_status()
            token = signup.json()["access_token"]
            key = await client.post(
                "/api/api-keys", json={"name": "load"}, headers={"Authorization": f"Bearer {token}"}
            )
            key.raise_for_status()
            keys.append(key.json()["key"])
        print(f"{len(keys)} tenants ready")

        semaphore = asyncio.Semaphore(args.concurrency)
        owned: list[list[str]] = [[] for _ in keys]

        async def one(tenant: int, n: int) -> None:
            headers = {"X-API-Key": keys[tenant]}
            async with semaphore:
                started = time.perf_counter()
                response = await client.post(
                    "/api/public/v1/extractions",
                    headers={**headers, "Idempotency-Key": f"{run}-{tenant}-{n}"},
                    files={"file": (f"{n}.pdf", make_pdf(f"Invoice {run}-{tenant}-{n}"), "application/pdf")},
                )
                upload_ms.append((time.perf_counter() - started) * 1000)
            if response.status_code not in (200, 202):
                error(f"create_{response.status_code}")
                return
            extraction_id = response.json()["id"]
            owned[tenant].append(extraction_id)
            deadline = started + args.timeout
            while time.perf_counter() < deadline:
                await asyncio.sleep(args.poll_interval)
                async with semaphore:
                    polled = await client.get(f"/api/public/v1/extractions/{extraction_id}", headers=headers)
                if polled.status_code != 200:
                    error(f"poll_{polled.status_code}")
                    return
                status = polled.json()["status"]
                if status in ("completed", "failed"):
                    done_s.append(time.perf_counter() - started)
                    if status == "failed":
                        error(f"extraction_failed:{polled.json()['error']['code']}")
                    return
            error("timeout")

        wall = time.perf_counter()
        await asyncio.gather(*(one(t, n) for t in range(len(keys)) for n in range(args.docs)))
        wall = time.perf_counter() - wall

        leaks = 0
        for tenant, key in enumerate(keys):
            for foreign in owned[(tenant + 1) % len(keys)][:5]:
                response = await client.get(f"/api/public/v1/extractions/{foreign}", headers={"X-API-Key": key})
                leaks += response.status_code != 404

    total = args.tenants * args.docs
    print(f"\n{total} extractions in {wall:.1f}s  ({total / wall:.1f}/s)")
    print(
        f"create latency ms  p50={percentile(upload_ms, 50):.0f}  p95={percentile(upload_ms, 95):.0f}  "
        f"p99={percentile(upload_ms, 99):.0f}  max={max(upload_ms, default=0):.0f}"
    )
    if done_s:
        print(
            f"end-to-end s       p50={percentile(done_s, 50):.1f}  p95={percentile(done_s, 95):.1f}  "
            f"mean={statistics.mean(done_s):.1f}"
        )
    print(f"errors             {errors or 'none'}")
    print(f"isolation leaks    {leaks}")
    return 1 if errors or leaks else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--tenants", type=int, default=5)
    parser.add_argument("--docs", type=int, default=10, help="documents per tenant")
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--timeout", type=float, default=300, help="seconds per extraction")
    sys.exit(asyncio.run(main(parser.parse_args())))
