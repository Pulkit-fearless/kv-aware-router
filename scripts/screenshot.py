"""Screenshot a live page (e.g. the router dashboard) with headless Chrome via the DevTools protocol.

Usage: uv run --with websockets python scripts/screenshot.py URL OUT.png [SECONDS_TO_WAIT]
(--screenshot alone never fires on the dashboard: its open SSE stream keeps the page "loading".)
"""

import asyncio
import base64
import json
import subprocess
import sys
import tempfile
import time
import urllib.request

import websockets

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


async def capture(ws_url: str) -> bytes:
    async with websockets.connect(ws_url, max_size=50_000_000) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Page.captureScreenshot", "params": {"format": "png"}}))
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("id") == 1:
                return base64.b64decode(msg["result"]["data"])


def main() -> None:
    url, out = sys.argv[1], sys.argv[2]
    wait = float(sys.argv[3]) if len(sys.argv) > 3 else 30
    chrome = subprocess.Popen(
        [CHROME, "--headless=new", "--remote-debugging-port=9333", "--remote-allow-origins=*", "--hide-scrollbars",
         f"--user-data-dir={tempfile.mkdtemp()}", "--window-size=1280,800", url],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9333/json"))
                break
            except OSError:
                time.sleep(0.2)
        page = next(t for t in tabs if t["type"] == "page")
        time.sleep(wait)
        with open(out, "wb") as f:
            f.write(asyncio.run(capture(page["webSocketDebuggerUrl"])))
        print(f"wrote {out}")
    finally:
        chrome.terminate()


if __name__ == "__main__":
    main()
