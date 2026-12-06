# Progress

Running log of what is done. Newest at the bottom of each phase.

## Phase 0: set up
- Cloned `666ghj/MiroFish` at `7657031ac01184afe2cb220f5ee3545573b5e843`, branch `demo`; applied `validation-layer.patch` cleanly.
- Host is an Intel Mac (x86_64). `torch` 2.9.1 (pulled in by camel-oasis) has no macOS x86_64 wheel, so the backend
  runs in Docker (`Dockerfile.demo`, backend only, python:3.11-slim, uv 0.9.26, `uv sync --frozen`).
- LLM: Vertex AI (project `temp-side-1205-1845`, location `global`). Vertex's OpenAI-compatible endpoint rejects the
  API key as `Authorization: Bearer` (`API_KEY_SERVICE_BLOCKED`) but accepts it as `x-goog-api-key`.
  Added `backend/scripts/vertex_proxy.py` (new file, not an upstream edit): rewrites that header, logs usage per call
  to `backend/logs/llm_usage.jsonl`, refuses calls past `SPEND_HARD_CAP_USD`.
- **Blocked:** billing is not enabled on `temp-side-1205-1845` (`BILLING_DISABLED`). The owner must link billing.
- Docker image builds (`lr-demo:dev`). It is 24 GB because the locked `torch` is the CUDA build; a CPU-only torch is
  needed before deploying.
- Tests in the container: 23/24 pass. `test_bundled_dataset_is_clean` fails because `historical_cases.json` (the 14
  cases) is **missing from the patch**: upstream `.gitignore` has a `data/` rule, so the file was never in the diff.
  Added a `.gitignore` exception so it cannot be dropped again. Waiting for the original file from the owner.

## Key switch and model (5 Dec, evening)
- Vertex key replaced by the `tmp` key in project `callout6` (Vertex calls only; see CLAUDE.md). Header swap re-tested: works.
- Model probe through the proxy (strict JSON classification prompt, max_tokens 300):
  - `gemini-3.8-flash`: exists; default thinking used 288 tokens and truncated the JSON; `reasoning_effort=none` still
    thinks; `minimal` is rejected (400); `low` gives clean JSON with no thinking tokens.
  - `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`: valid JSON, no thinking. `gemini-3.8-flash-lite`,
    `gemini-2.5-flash-lite` are not available to this project (404).
  - Tool calling (OASIS agents act through tools) works on `gemini-3.1-flash-lite`.
  - **Chosen: `google/gemini-3.1-flash-lite`** ($0.25 in / $1.50 out per 1M tokens, global; official pricing page
    read 2026-12-05). 3.8 Flash is $0.75 / $3.75 until 31 Dec 2026, then $1.50 / $7.50.
- Hosting changed to a static Vercel export (owner's decision). No GCP hosting.

## Phase 1: pipeline against the live backend
- Fixes to `HttpPipeline` found by real runs:
  1. Send `Accept-Language: en` (MiroFish defaults to Chinese and needs the exact value `en`).
  2. Upstream starts OASIS in "wait for commands" mode, so `run-status` never reaches `completed` until the client
     calls `POST /api/simulation/close-env`. The pipeline now waits for both platforms, interviews the agents, closes
     the environment, then waits for the terminal status.
  3. Records the stage and ids it reached (`last_ids`) for failure diagnosis.
- Run `p1-tiny` (umbrella idea, 2 rounds): OK end to end in 338 s, 33 calls, 100,687 tokens, $0.040. Found:
  - Only **5 agents** (one per entity group named in the seed).
  - Only round-0 "initial posts" (written by the config generator for the agents). Rounds 1-2 had **no actions**: the
    simulated clock starts at 00:00 and the generated config gives hours 0-5 an activity multiplier of 0.05.
  - The config generator labels agents with a `stance`, but the runner script never passes it to agents (checked).
- Changes:
  - **Upstream edit** `backend/scripts/run_parallel_simulation.py`: `SIM_START_HOUR` env var shifts the simulated
    clock (default 0 = upstream behaviour). Demo uses 12.
  - New `validation/crowd.py`: a fixed neutral prompt writes a roster of N individual people (demographics, habits,
    budget; never opinions) appended to every seed, so MiroFish builds one agent per person. Pinned for pre-mortem
    re-runs so a fix is tested on the same people.
  - `HttpPipeline` asks every agent one neutral interview question (`INTERVIEW_PROMPT`) after the rounds, on the
    reddit platform only.

### Pre-registered scoring (decided 2026-12-05, before any backtest run)
- Run `p1b-crowd` (umbrella idea, roster of 20, 3 rounds from 12:00, interviews): OK, 437 s, 94 calls, 236k tokens,
  $0.099. 28 agents (the 20 roster people + 8 entities from the seed: the founding team, the university office, even
  "umbrella service"). 47 agent actions in rounds 1-3.
- Found: interview answers showed agents did **not know the product** (they remember their persona and the posts they
  saw, not the seed). Fix: the interview question now restates the pitch verbatim (`interview_prompt()` in
  `pipeline.py`), same wording for every run.
- **Headline score, used everywhere:** share of roster agents whose interview stance is `would_sign_up`
  (`crowd_verdict.py`). It is what the dots show, what the backtest grades (AUC vs outcome), what calibration maps,
  and what the pre-mortem compares against the noise margin. Non-roster agents (founders, institutions, objects) are
  listed but excluded. The older analyst read-out is kept as `details.analyst_score` for the record only.
  Reason: the dots and the decision must be the same number; chosen before seeing any backtest result.
- Run `p1c-interview` (same idea, pitch restated in the interview): OK, 217 s, 85 calls, 236k tokens, $0.098.
  Answers now address the actual product. Verdict (`analyze_run.py`): 20 roster agents, 8 would sign up, 7 would
  not, 5 undecided (share 0.40); 3 objections, all verbatim (checked by `assert_quotes_verbatim`); herd index not
  measurable (fewer than 10 engagement actions); analyst score 0.20 (record only).
- Pipeline also fetches agent profiles so agents who never posted still have names.
- Real-run fixture `backend/tests/fixtures/real_run_p1c.json` + `test_real_fixture.py`.
- OASIS downloads `Twitter/twhin-bert-base` (~1.1 GB) from Hugging Face on the first run; cached in
  `backend/.hf-cache` (mounted by `scripts/dev_up.sh`).

## Overnight batch (6 Dec, 01:29–03:15 UTC)

- `backend/scripts/overnight.sh`, sequential, spend check after each step (stop at $12). All steps finished first
  time, 0 failed model calls.
- Reality check: 14/14 cases, grade C, AUC 0.745 [0.51, 0.956]. Run A: 35% → fix adopted (+0.14) → 61%. Run C: 10% →
  fix adopted (+0.30) → 50%, one fix rejected (+0.06). Run B: 45%, segment analysis by hand. Run C repeat: 20% → fix
  adopted (+0.16) → 45%.
- Exported with `export_run.py` (verbatim check before writing). Added afterwards: "every fix tried" list on the page,
  segment table for B (`segments.json`), long-pitch folding, wrapped SVG titles, re-exports keep hand-edited READMEs
  (draft goes to `README.draft.md`) and the run order on the page.
- Docs: `docs/simulations/INDEX.md` (comparison + variation check), a `LOG.md` per run, `docs/NUMBERS_WE_CAN_SAY.md`,
  presentation assets in `docs/assets/` (slide 5 SVGs, slide 6 texts, 20 s video, QR code).
