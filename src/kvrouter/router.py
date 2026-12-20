"""KV-cache-aware HTTP router in front of N llama-server replicas.

POST /completion  -> pick a replica with the configured policy, stream its SSE response back.
GET  /stats       -> per-replica load, routed counts and router-side prefix index size.
"""

from __future__ import annotations

import argparse
import json
from contextlib import asynccontextmanager

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

from .policies import POLICIES, Policy, Replica, make_policy
from .prefix_index import PrefixIndex, block_hashes


def create_app(backends: list[str], policy: Policy, capacity_blocks: int) -> Starlette:
    replicas = [Replica(name=f"r{i}", url=url, index=PrefixIndex(capacity_blocks)) for i, url in enumerate(backends)]
    client = httpx.AsyncClient(timeout=None)

    async def completion(request: Request):
        body = await request.json()
        prompt = body["prompt"]
        hashes = block_hashes(prompt)
        replica = policy.choose(replicas, hashes)
        replica.in_flight += 1
        replica.routed += 1
        # Optimistic: assume the replica caches this prompt. Recording it now (not after the
        # response) lets requests that arrive mid-prefill with the same prefix follow it.
        replica.index.insert(hashes)

        async def stream():
            generated: list[str] = []
            try:
                async with client.stream("POST", f"{replica.url}/completion", json=body) as resp:
                    async for line in resp.aiter_lines():
                        if line.startswith("data:"):
                            generated.append(json.loads(line[5:]).get("content", ""))
                        yield line + "\n"
            finally:
                replica.in_flight -= 1
                # The replica's KV cache now also holds the generated tokens, which the next
                # turn of the conversation will send back as part of its prompt.
                replica.index.insert(block_hashes(prompt + "".join(generated)))

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"x-replica": replica.name})

    async def stats(_: Request):
        return JSONResponse(
            {
                "policy": policy.name,
                "spills": getattr(policy, "spills", 0),
                "replicas": [
                    {"name": r.name, "url": r.url, "in_flight": r.in_flight, "routed": r.routed, "index_blocks": len(r.index)}
                    for r in replicas
                ],
            }
        )

    @asynccontextmanager
    async def lifespan(_app):
        yield
        await client.aclose()

    async def health(_: Request):
        return JSONResponse({"status": "ok"})

    return Starlette(
        routes=[
            Route("/completion", completion, methods=["POST"]),
            Route("/stats", stats),
            Route("/health", health),
        ],
        lifespan=lifespan,
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backends", required=True, help="comma-separated replica base URLs")
    p.add_argument("--policy", choices=POLICIES, default="cache_aware")
    p.add_argument("--overload-threshold", type=int, default=4)
    p.add_argument("--capacity-blocks", type=int, default=4096, help="router's guess of each replica's cache size")
    p.add_argument("--port", type=int, default=8100)
    a = p.parse_args()
    app = create_app(a.backends.split(","), make_policy(a.policy, a.overload_threshold), a.capacity_blocks)
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
