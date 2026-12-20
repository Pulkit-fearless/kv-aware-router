import json

import httpx
from starlette.testclient import TestClient

from kvrouter.policies import make_policy
from kvrouter.prefix_index import block_hashes
from kvrouter.router import create_app

PROMPT = "system prompt " * 40
REPLY = "a generated reply " * 10


def fake_llama(status: int = 200, extra_lines: tuple[str, ...] = ()):
    """A stand-in llama-server: streams two SSE chunks, or returns one JSON object when stream is false."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if status != 200:
            return httpx.Response(status, json={"error": "boom"})
        final = {"content": REPLY, "stop": True, "id_slot": 0, "timings": {"cache_n": 0, "prompt_n": 10}}
        if not body.get("stream"):
            return httpx.Response(200, json=final)
        chunks = [f"data: {json.dumps({'content': '', 'stop': False})}", *extra_lines, f"data: {json.dumps(final)}"]
        return httpx.Response(200, text="\n\n".join(chunks) + "\n\n", headers={"content-type": "text/event-stream"})

    return httpx.MockTransport(handler)


def make(transport, backends=("http://r0/",)):
    app = create_app(list(backends), make_policy("cache_aware"), capacity_blocks=1000, transport=transport)
    return app, TestClient(app)


def _stats(client):
    return client.get("/stats").json()["replicas"][0]


def test_streaming_passthrough_indexes_prompt_and_reply():
    _, c = make(fake_llama(extra_lines=("data: [DONE]",)))  # a non-JSON data line must not crash the stream
    r = c.post("/completion", json={"prompt": PROMPT, "stream": True})
    assert r.status_code == 200 and '"stop": true' in r.text and "[DONE]" in r.text
    s = _stats(c)
    assert s["in_flight"] == 0
    assert s["index_blocks"] == len(block_hashes(PROMPT + REPLY))


def test_non_streaming_request_returns_plain_json():
    _, c = make(fake_llama())
    r = c.post("/completion", json={"prompt": PROMPT})
    assert r.status_code == 200 and r.json()["content"] == REPLY
    assert _stats(c)["index_blocks"] == len(block_hashes(PROMPT + REPLY))


def test_upstream_error_keeps_its_status_and_does_not_index_the_reply():
    _, c = make(fake_llama(status=503))
    r = c.post("/completion", json={"prompt": PROMPT, "stream": True})
    assert r.status_code == 503
    s = _stats(c)
    assert s["in_flight"] == 0
    assert s["index_blocks"] == len(block_hashes(PROMPT))  # optimistic prompt entry only, no reply


def test_unreachable_replica_is_a_502():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    _, c = make(httpx.MockTransport(refuse))
    assert c.post("/completion", json={"prompt": PROMPT, "stream": True}).status_code == 502
    assert _stats(c)["in_flight"] == 0


def test_bad_requests_are_400_and_trailing_slash_is_normalised():
    _, c = make(fake_llama())
    assert c.post("/completion", json={"n_predict": 4}).status_code == 400
    assert c.post("/completion", content=b"not json").status_code == 400
    assert _stats(c)["url"] == "http://r0"
