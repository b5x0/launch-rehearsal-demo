# GCP spend log

Hard maximum $20 on GCP; stop at about $15. Source of truth for LLM calls: `backend/logs/llm_usage.jsonl`
(written by the proxy, estimated from reported token usage and the price table in `vertex_proxy.py`).

| When (UTC) | What | Est. cost (USD) | Cumulative |
|---|---|---|---|
| 2026-12-05 | Auth probes (all rejected before billing) | 0.00 | 0.00 |
