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
