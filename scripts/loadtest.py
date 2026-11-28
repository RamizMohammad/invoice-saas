"""
Load test for a running stack, through the /v1 API, the way an integration uses it.

    # stack with the canned engine, so no Gemini spend:
    EXTRACTION__ENGINE_ORDER='["loadtest"]' docker compose up --build
    python scripts/loadtest.py --base-url http://localhost:8000 --docs 200 --concurrency 50

What it does
  1  POSTs `docs` distinct PDFs to /v1/extractions, `concurrency` at a time
  2  polls each extraction until completed or failed
  3  prints latency percentiles, throughput and error counts; exits 1 on any error

Pass --api-key when the stack has API__KEY set. Never point it at production.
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

    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    async with httpx2.AsyncClient(base_url=args.base_url, timeout=60, limits=limits, headers=headers) as client:
        semaphore = asyncio.Semaphore(args.concurrency)

        async def one(n: int) -> None:
            async with semaphore:
                started = time.perf_counter()
                response = await client.post(
                    "/v1/extractions",
                    headers={"Idempotency-Key": f"{run}-{n}"},
                    files={"file": (f"{n}.pdf", make_pdf(f"Invoice {run}-{n}"), "application/pdf")},
                )
                upload_ms.append((time.perf_counter() - started) * 1000)
            if response.status_code not in (200, 202):
                error(f"create_{response.status_code}")
                return
            extraction_id = response.json()["id"]
            deadline = started + args.timeout
            while time.perf_counter() < deadline:
                await asyncio.sleep(args.poll_interval)
                async with semaphore:
                    polled = await client.get(f"/v1/extractions/{extraction_id}")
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
        await asyncio.gather(*(one(n) for n in range(args.docs)))
        wall = time.perf_counter() - wall

    total = args.docs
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
    return 1 if errors else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--api-key", default=None, help="the stack's API__KEY, if set")
    parser.add_argument("--docs", type=int, default=50)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--timeout", type=float, default=300, help="seconds per extraction")
    sys.exit(asyncio.run(main(parser.parse_args())))
