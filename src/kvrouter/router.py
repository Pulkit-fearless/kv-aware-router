"""KV-cache-aware HTTP router in front of N llama-server replicas.

POST /completion  -> pick a replica with the configured policy, stream its SSE response back.
GET  /stats       -> per-replica load, routed counts and router-side prefix index size.
GET  /events      -> SSE stream of routing decisions and completions (feeds the dashboard).
GET  /dashboard   -> live view of the fleet.

Optional behaviours:
- KV migration (policy cache_aware_migrate + --slot-dir): on a spill, the warm replica's slot is
  saved and restored into an idle slot on the target, instead of recomputing the prefix there.
- Tenant isolation (--isolate-tenants): a per-tenant salt is prepended to every prompt, so tenants
  never share KV cache. This closes the prompt-cache timing side channel (see sidechannel.py).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from .policies import POLICIES, Policy, Replica, make_policy
from .prefix_index import PrefixIndex, block_hashes
from .workload import tenant_salt

DASHBOARD = Path(__file__).with_name("dashboard.html")


def _json_or_none(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


def create_app(backends: list[str], policy: Policy, capacity_blocks: int, slot_dir: Path | None = None,
               isolate_tenants: bool = False, transport: httpx.AsyncBaseTransport | None = None) -> Starlette:
    """`transport` replaces the network for the replicas (tests use httpx.MockTransport)."""
    replicas = [Replica(name=f"r{i}", url=url.rstrip("/"), index=PrefixIndex(capacity_blocks))
                for i, url in enumerate(backends)]
    # Which conversation each llama.cpp slot holds: slot id -> last block hash of its cached chain.
    slot_tail: dict[str, dict[int, bytes]] = {r.name: {} for r in replicas}
    client = httpx.AsyncClient(timeout=None, transport=transport)
    subscribers: set[asyncio.Queue] = set()
    counters = {"requests": 0, "migrations": 0, "migration_ms": 0.0, "migration_failed": 0}

    def publish(event: dict) -> None:
        event["loads"] = [r.in_flight for r in replicas]
        event["index"] = [len(r.index) for r in replicas]
        for q in list(subscribers):
            if q.qsize() < 1000:
                q.put_nowait(event)

    async def migrate(src: Replica, dst: Replica, hashes: list[bytes]) -> int | None:
        """Copy src's cached prefix into an idle slot on dst. Returns that slot, or None to recompute."""
        pos = {h: i for i, h in enumerate(hashes)}
        candidates = [(pos[tail], slot) for slot, tail in slot_tail[src.name].items() if tail in pos]
        if not candidates or slot_dir is None:
            return None
        src_slot = max(candidates)[1]
        idle = [s["id"] for s in (await client.get(f"{dst.url}/slots")).json() if not s["is_processing"]]
        if not idle:
            return None
        fname = f"migrate-{uuid.uuid4().hex}.bin"
        try:
            saved = await client.post(f"{src.url}/slots/{src_slot}?action=save", json={"filename": fname})
            if saved.status_code != 200:  # e.g. the source slot is busy with another request
                return None
            restored = await client.post(f"{dst.url}/slots/{idle[0]}?action=restore", json={"filename": fname})
            if restored.status_code != 200:
                return None
        finally:
            (slot_dir / fname).unlink(missing_ok=True)
        slot_tail[dst.name][idle[0]] = slot_tail[src.name][src_slot]
        return idle[0]

    async def completion(request: Request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "request body must be JSON"}, status_code=400)
        if not isinstance(body, dict) or not isinstance(body.get("prompt"), str):
            return JSONResponse({"error": "'prompt' (string) is required"}, status_code=400)
        tenant = str(body.pop("tenant", "default"))
        if isolate_tenants:
            body["prompt"] = tenant_salt(tenant) + body["prompt"]
        prompt = body["prompt"]
        hashes = block_hashes(prompt)
        spills_before = getattr(policy, "spills", 0)
        replica = policy.choose(replicas, hashes)
        src = policy.migrate_from
        matched = replica.index.match_blocks(hashes)
        replica.in_flight += 1
        replica.routed += 1
        counters["requests"] += 1
        rid = counters["requests"]
        t0 = time.perf_counter()

        migrated = False
        if src is not None:
            slot = await migrate(src, replica, hashes)
            if slot is None:
                counters["migration_failed"] += 1
            else:
                body["id_slot"] = slot
                migrated = True
                counters["migrations"] += 1
                counters["migration_ms"] += (time.perf_counter() - t0) * 1000
        # Optimistic: assume the replica caches this prompt. Recording it now (not after the
        # response) lets requests that arrive mid-prefill with the same prefix follow it. If the
        # request then fails, these entries are left for LRU to age out: deleting them could orphan
        # descendants inserted meanwhile and break the prefix-closed invariant match_blocks relies on.
        replica.index.insert(hashes)
        spilled = getattr(policy, "spills", 0) > spills_before
        publish({"type": "route", "id": rid, "replica": replica.name, "tenant": tenant, "matched": matched,
                 "blocks": len(hashes), "spilled": spilled, "migrated": migrated})
        headers = {"x-replica": replica.name, "x-migrated": str(int(migrated)), "x-spilled": str(int(spilled))}

        def finish(ok: bool, generated: str = "", ttft: float | None = None, timings: dict | None = None,
                   slot_id: int | None = None) -> None:
            replica.in_flight -= 1
            if ok:
                # The replica's KV cache now also holds the generated tokens, which the next
                # turn of the conversation will send back as part of its prompt.
                full = block_hashes(prompt + generated)
                replica.index.insert(full)
                if slot_id is not None and full:
                    slot_tail[replica.name][slot_id] = full[-1]
            publish({"type": "done", "id": rid, "replica": replica.name, "tenant": tenant, "ok": ok, "ttft": ttft,
                     "cache_n": (timings or {}).get("cache_n"), "prompt_n": (timings or {}).get("prompt_n")})

        # Wait for the upstream status before answering, so errors reach the client as errors.
        try:
            resp = await client.send(client.build_request("POST", f"{replica.url}/completion", json=body), stream=True)
        except httpx.HTTPError as e:
            finish(False)
            return JSONResponse({"error": f"replica {replica.name} unreachable: {e!r}"}, status_code=502, headers=headers)
        if resp.status_code != 200 or not body.get("stream"):
            try:
                content = await resp.aread()
            finally:
                await resp.aclose()
            ok = resp.status_code == 200
            data = _json_or_none(content) if ok else None
            finish(ok and data is not None, (data or {}).get("content") or "", None, (data or {}).get("timings"),
                   (data or {}).get("id_slot"))
            return Response(content, status_code=resp.status_code, headers=headers,
                            media_type=resp.headers.get("content-type", "application/json"))

        async def stream():
            generated: list[str] = []
            first = timings = slot_id = None
            completed = False
            try:
                async for line in resp.aiter_lines():
                    if line.startswith("data:"):
                        first = first or time.perf_counter()
                        d = _json_or_none(line[5:])
                        if isinstance(d, dict):  # skips e.g. "data: [DONE]"
                            slot_id = d.get("id_slot", slot_id)
                            generated.append(d.get("content") or "")
                            timings = d.get("timings", timings)
                            completed = completed or bool(d.get("stop"))
                    yield line + "\n"
            finally:
                await resp.aclose()
                finish(completed, "".join(generated), (first - t0) if first else None, timings, slot_id)

        return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)

    async def stats(_: Request):
        return JSONResponse(
            {
                "policy": policy.name,
                "spills": getattr(policy, "spills", 0),
                **counters,
                "replicas": [
                    {"name": r.name, "url": r.url, "in_flight": r.in_flight, "routed": r.routed, "index_blocks": len(r.index),
                     "capacity_blocks": r.index.capacity_blocks}
                    for r in replicas
                ],
            }
        )

    async def events(request: Request):
        q: asyncio.Queue = asyncio.Queue()
        subscribers.add(q)

        async def gen():
            try:
                yield f"data: {json.dumps({'type': 'hello', 'policy': policy.name, 'replicas': [r.name for r in replicas], 'capacity': capacity_blocks})}\n\n"
                while not await request.is_disconnected():
                    try:
                        yield f"data: {json.dumps(await asyncio.wait_for(q.get(), 1.0))}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                subscribers.discard(q)

        return StreamingResponse(gen(), media_type="text/event-stream")

    async def dashboard(_: Request):
        return FileResponse(DASHBOARD)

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
            Route("/events", events),
            Route("/dashboard", dashboard),
            Route("/health", health),
        ],
        lifespan=lifespan,
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--backends", required=True, help="comma-separated replica base URLs")
    p.add_argument("--policy", choices=POLICIES, default="cache_aware")
    p.add_argument("--overload-threshold", type=int, default=4)
    p.add_argument("--capacity-blocks", type=int, default=4096, help="router's guess of each replica's cache size")
    p.add_argument("--slot-dir", type=Path, default=None, help="the replicas' --slot-save-path (enables KV migration)")
    p.add_argument("--isolate-tenants", action="store_true", help="salt prompts per tenant: no cross-tenant KV sharing")
    p.add_argument("--port", type=int, default=8100)
    a = p.parse_args()
    app = create_app(a.backends.split(","), make_policy(a.policy, a.overload_threshold), a.capacity_blocks,
                     a.slot_dir, a.isolate_tenants)
    # Dashboard tabs hold /events open forever; don't let them block shutdown.
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning", timeout_graceful_shutdown=2)


if __name__ == "__main__":
    main()
