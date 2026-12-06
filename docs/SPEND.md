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
| 2026-12-06 | Reality-check smoke test, 4 cases (c01, c05, c09, c14; reused by the full run) | 0.557 | 0.80 |
| 2026-12-06 | Reality check, remaining 10 cases (14 cases in all: $1.60) | 1.04 | 1.84 |
| 2026-12-06 | Run A, our own idea, with pre-mortem (522 calls) | 0.585 | 2.43 |
| 2026-12-06 | Run C, left-handed gardening box, with pre-mortem (432 calls) | 0.496 | 2.92 |
| 2026-12-06 | Run B, who would pay (126 calls) | 0.142 | 3.06 |
| 2026-12-06 | Run C repeat, with pre-mortem (433 calls) | 0.486 | 3.55 |

**Total model spend: $3.55** of the $20 hard limit (the proxy's $15 cap never triggered; the only non-200 answers were 5 errors during the first model probes). Estimate shown and
approved before the batch: about $5.30. No GCP resources were created in `temp-side-1205-1845`. Hosting is GitHub
Pages (free). Zep Cloud is billed separately.

Per-tag totals can be recomputed from `backend/logs/llm_usage.jsonl` (git-ignored, local).
