"""
Thin OpenAI-format -> Vertex AI proxy, with usage logging and a hard spend cap.

Why it exists: MiroFish (and camel-ai inside OASIS) call an OpenAI-format API with
"Authorization: Bearer <key>". Vertex AI's OpenAI-compatible endpoint rejects an API
key sent that way, but accepts it as "x-goog-api-key". This proxy rewrites that one
header, forwards the request body unchanged, records token usage for every response,
and refuses new requests once the cumulative estimated spend reaches SPEND_HARD_CAP_USD.

It binds to 127.0.0.1 only. It never logs request bodies or the key.

Env:
  VERTEX_API_KEY        (required) Vertex AI API key
  VERTEX_PROJECT        GCP project id
  VERTEX_LOCATION       default "global"
  SPEND_HARD_CAP_USD    default 15
  PROXY_PORT            default 8787
  USAGE_LOG             default <backend>/logs/llm_usage.jsonl
  RUN_TAG_FILE          default <backend>/logs/run_tag.txt (its content tags each usage row)
  PRICE_IN_PER_M / PRICE_OUT_PER_M   override the price table (USD per 1M tokens)
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
try:  # load backend/../.env without overriding real env vars
    from dotenv import load_dotenv

    load_dotenv(BACKEND.parent / ".env", override=False)
except Exception:  # pragma: no cover
    pass

# USD per 1M tokens (input, output). Output includes thinking tokens, which Vertex bills as output.
# Source: https://cloud.google.com/model-garden/pricing (global endpoint, standard tier), read 2026-12-05.
# Gemini 3.8 Flash is at an introductory price until 2026-12-31 ($1.50 / $7.50 after).
PRICES = {
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.8-flash": (0.75, 3.75),
}
DEFAULT_PRICE = (1.50, 9.00)  # deliberately pessimistic for unknown models


def price_for(model: str) -> tuple[float, float]:
    if os.environ.get("PRICE_IN_PER_M") and os.environ.get("PRICE_OUT_PER_M"):
        return float(os.environ["PRICE_IN_PER_M"]), float(os.environ["PRICE_OUT_PER_M"])
    bare = model.split("/", 1)[-1]
    for name in sorted(PRICES, key=len, reverse=True):
        if bare.startswith(name):
            return PRICES[name]
    return DEFAULT_PRICE


def estimate_cost(model: str, usage: dict) -> float:
    pin, pout = price_for(model)
    prompt = int(usage.get("prompt_tokens") or 0)
    total = int(usage.get("total_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    # Vertex may report thinking tokens outside completion_tokens; bill everything that is not prompt as output.
    out = max(completion, total - prompt)
    return prompt / 1e6 * pin + out / 1e6 * pout


class Ledger:
    def __init__(self, path: Path, cap: float):
        self.path = path
        self.cap = cap
        self.lock = threading.Lock()
        self.spent = 0.0
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            for line in path.read_text().splitlines():
                try:
                    self.spent += float(json.loads(line).get("cost_usd", 0))
                except Exception:
                    continue

    def over_cap(self) -> bool:
        with self.lock:
            return self.spent >= self.cap

    def record(self, row: dict) -> None:
        with self.lock:
            self.spent += row.get("cost_usd", 0.0)
            row["cumulative_usd"] = round(self.spent, 6)
            with self.path.open("a") as f:
                f.write(json.dumps(row) + "\n")


KEY = os.environ.get("VERTEX_API_KEY", "").strip()
PROJECT = os.environ.get("VERTEX_PROJECT", "temp-side-1205-1845")
LOCATION = os.environ.get("VERTEX_LOCATION", "global")
HOST = "aiplatform.googleapis.com" if LOCATION == "global" else f"{LOCATION}-aiplatform.googleapis.com"
UPSTREAM = f"https://{HOST}/v1/projects/{PROJECT}/locations/{LOCATION}/endpoints/openapi"
LEDGER = Ledger(
    Path(os.environ.get("USAGE_LOG", BACKEND / "logs" / "llm_usage.jsonl")),
    float(os.environ.get("SPEND_HARD_CAP_USD", "15")),
)
TAG_FILE = Path(os.environ.get("RUN_TAG_FILE", BACKEND / "logs" / "run_tag.txt"))
CLIENT = httpx.Client(timeout=httpx.Timeout(300.0, connect=20.0))


def current_tag() -> str:
    try:
        return TAG_FILE.read_text().strip()[:80]
    except Exception:
        return ""


def scrub(text: str) -> str:
    return text.replace(KEY, "[redacted]") if KEY else text


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet; no bodies, no headers
        sys.stderr.write("proxy %s\n" % (fmt % args))

    def _send_json(self, status: int, obj: dict) -> None:
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            model = os.environ.get("LLM_MODEL_NAME", "google/gemini-2.5-flash-lite")
            return self._send_json(200, {"object": "list", "data": [{"id": model, "object": "model"}]})
        if self.path == "/health":
            return self._send_json(200, {"ok": True, "spent_usd": round(LEDGER.spent, 4), "cap_usd": LEDGER.cap})
        self._send_json(404, {"error": {"message": "not found"}})

    def do_POST(self):
        if not self.path.startswith("/v1/"):
            return self._send_json(404, {"error": {"message": "not found"}})
        if LEDGER.over_cap():
            return self._send_json(429, {"error": {
                "message": f"Spend cap reached (${LEDGER.spent:.2f} of ${LEDGER.cap:.2f}). No more model calls.",
                "type": "spend_cap", "code": "spend_cap"}})
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return self._send_json(400, {"error": {"message": "invalid JSON body"}})
        model = str(body.get("model") or os.environ.get("LLM_MODEL_NAME", ""))
        if model and "/" not in model:
            body["model"] = model = "google/" + model
        stream = bool(body.get("stream"))
        if stream:
            body.setdefault("stream_options", {})["include_usage"] = True
        url = UPSTREAM + self.path[len("/v1"):]
        headers = {"x-goog-api-key": KEY, "Content-Type": "application/json"}
        t0 = time.time()
        try:
            if stream:
                return self._forward_stream(url, headers, body, model, t0)
            resp = CLIENT.post(url, headers=headers, json=body)
        except httpx.HTTPError as e:
            return self._send_json(502, {"error": {"message": scrub(f"upstream error: {type(e).__name__}")}})
        text = resp.text
        usage = {}
        if resp.status_code == 200:
            try:
                usage = json.loads(text).get("usage") or {}
            except json.JSONDecodeError:
                pass
        self._record(model, usage, resp.status_code, t0)
        data = scrub(text).encode()
        self.send_response(resp.status_code)
        self.send_header("Content-Type", resp.headers.get("content-type", "application/json"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _forward_stream(self, url, headers, body, model, t0):
        usage = {}
        with CLIENT.stream("POST", url, headers=headers, json=body) as resp:
            self.send_response(resp.status_code)
            self.send_header("Content-Type", resp.headers.get("content-type", "text/event-stream"))
            self.send_header("Connection", "close")
            self.end_headers()
            for line in resp.iter_lines():
                if line.startswith("data: ") and '"usage"' in line:
                    try:
                        usage = json.loads(line[6:]).get("usage") or usage
                    except json.JSONDecodeError:
                        pass
                self.wfile.write((scrub(line) + "\n").encode())
                self.wfile.flush()
            status = resp.status_code
        self.close_connection = True
        self._record(model, usage, status, t0)

    def _record(self, model, usage, status, t0):
        cost = estimate_cost(model, usage) if usage else 0.0
        LEDGER.record({
            "ts": round(time.time(), 3),
            "tag": current_tag(),
            "model": model,
            "status": status,
            "latency_s": round(time.time() - t0, 3),
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
            "total_tokens": int(usage.get("total_tokens") or 0),
            "cost_usd": round(cost, 7),
        })


def main():
    if not KEY:
        sys.exit("VERTEX_API_KEY is not set")
    port = int(os.environ.get("PROXY_PORT", "8787"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"vertex proxy on 127.0.0.1:{port} -> {HOST} project={PROJECT} "
          f"spent=${LEDGER.spent:.4f} cap=${LEDGER.cap:.2f}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
