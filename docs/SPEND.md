# GCP spend log

Hard maximum $20 on GCP; stop at about $15. Source of truth for LLM calls: `backend/logs/llm_usage.jsonl`
(written by the proxy, estimated from reported token usage and the price table in `vertex_proxy.py`).

| When (UTC) | What | Est. cost (USD) | Cumulative |
|---|---|---|---|
| 2026-12-05 | Auth probes (all rejected before billing) | 0.00 | 0.00 |
| 2026-12-05 | Model probes on the new key (gemini-3.8-flash, 3.5/3.1 flash-lite, tool calls) | 0.011 | 0.011 |
| 2026-12-05 | Phase 1 run p1-tiny (5 agents, 2 rounds) | 0.040 | 0.051 |
| 2026-12-05 | Run p1b-crowd (28 agents, 3 rounds, interviews) | 0.0987 | |
| 2026-12-05 | Run p1c-interview + verdict analysis | 0.1029 | 0.245 |
