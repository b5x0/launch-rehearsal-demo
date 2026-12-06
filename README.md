# Launch rehearsal (demo)

Rehearse your launch before you build. A founder's pitch becomes a crowd of AI customers who each say whether they
would sign up; the engine is graded on 14 past startups with known outcomes before its answer is shown; and a
pre-mortem names the likeliest reasons customers stay away, each with the cheapest real-world test, and re-tests one
fix against a noise margin.

- **Live page (static, saved runs):** https://b5x0.github.io/launch-rehearsal-demo/
- **The documented simulations (A, B, C, the repeat of C and the reality check):** [`docs/simulations/INDEX.md`](docs/simulations/INDEX.md)
- **Presentation assets** (slide 5 SVGs, slide 6 texts, 20 s video, QR code): [`docs/assets/`](docs/assets/)
- **Numbers we can say:** [`docs/NUMBERS_WE_CAN_SAY.md`](docs/NUMBERS_WE_CAN_SAY.md) · progress log:
  [`docs/PROGRESS.md`](docs/PROGRESS.md) · spend log: [`docs/SPEND.md`](docs/SPEND.md)

Built on [MiroFish](https://github.com/666ghj/MiroFish) (commit `7657031`), AGPL-3.0. This repository is the
modified source, offered as the AGPL requires. MiroFish's own README: [`README-MIROFISH.md`](README-MIROFISH.md).

## What is in here

| Part | Where |
|---|---|
| Static demo page (one page, plain HTML/JS, mobile first) | `demo/` (`index.html`, `app.js`, `styles.css`, saved runs in `demo/runs/`) |
| Validation layer: crowd roster, interviews, per-agent stances with verbatim quotes, trust grade, pre-mortem | `backend/app/services/validation/` |
| Run scripts | `backend/scripts/run_full.py`, `backtest_demo.py`, `export_run.py`, `overnight.sh` |
| OpenAI-format → Vertex AI proxy with usage log and hard spend cap | `backend/scripts/vertex_proxy.py` |
| Rebuilt 14 historical cases + sources | `backend/app/services/validation/data/` |

## Where your text goes (data flow)

When a simulation is **run**, the pitch and a roster of AI personas written from it are sent to **Google Vertex AI**
(the model, `gemini-3.1-flash-lite`) and to **Zep Cloud** (a memory graph MiroFish builds from the text). Agent posts
and interviews stay in the backend (MiroFish's option to write them back to Zep is off). **Opening a saved run on the
page sends nothing anywhere**: it is a static JSON file. The deployed page has no live "try it" path.

## Run it locally

Requirements: Docker (the locked `torch` has no macOS Intel wheel, so the backend runs in a Linux container), a
Vertex AI API key, a Zep Cloud API key.

```bash
cp .env.example .env          # fill VERTEX_API_KEY, VERTEX_PROJECT, ZEP_API_KEY and the LLM_* lines for the proxy
docker build -f Dockerfile.demo -t lr-demo:dev .
./scripts/dev_up.sh           # Flask on 127.0.0.1:5001 + the Vertex proxy inside the container
```

The first simulation downloads `Twitter/twhin-bert-base` (~1.1 GB) from Hugging Face; it is cached in
`backend/.hf-cache`.

Run one documented simulation (about 7 minutes and $0.14 per crowd run; a pre-mortem adds up to 4 fix re-runs):

```bash
docker exec lr-backend sh -c "cd /app/backend && uv run --no-sync python scripts/run_full.py --seed runs/my-idea/seed.md --out runs/my-idea --premortem"
```

Run the reality check (14 cases, cached per case and settings fingerprint):

```bash
docker exec lr-backend sh -c "cd /app/backend && uv run --no-sync python scripts/backtest_demo.py"
```

Preview the page: `cd demo && python3 -m http.server 4173`, then open http://127.0.0.1:4173/.
Page tests: `cd demo/tests && npm install && npx playwright install chromium && npx playwright test`.
Backend tests: `docker exec lr-backend sh -c "cd /app/backend && uv run --no-sync python -m pytest tests/test_validation.py tests/test_per_agent.py tests/test_real_fixture.py -q"`.

## Add a saved run to the page

```bash
python3 backend/scripts/export_run.py --run backend/runs/my-idea --doc docs/simulations/05-my-idea \
  --slug my-idea --title "My idea" --one-line "One line for the card" --crowd "Who the crowd was" \
  --profile backend/runs/backtest/trust_profile.json
```

It checks that every quote is a verbatim substring of the simulation output (and refuses to write otherwise), writes
the documentation folder, `demo/runs/my-idea.json` and the index entry. Commit and push: the GitHub Pages workflow
deploys `demo/`.

## Deploy

- **GitHub Pages (current):** `.github/workflows/pages.yml` publishes `demo/` (without tests or fixtures) on every push
  to `main` that touches `demo/`. Free.
- **Vercel (alternative):** import the repository in Vercel; `vercel.json` copies `demo/` to `public/`. No build
  step, no environment variables, free tier.

## Environment variables

| Variable | Meaning |
|---|---|
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL_NAME` | MiroFish's OpenAI-format settings. With the proxy: `unused-by-proxy`, `http://127.0.0.1:8787/v1`, `google/gemini-3.1-flash-lite` |
| `VERTEX_API_KEY`, `VERTEX_PROJECT`, `VERTEX_LOCATION` | Used only by the proxy. The key is sent as `x-goog-api-key` (Vertex rejects it as `Bearer`) |
| `SPEND_HARD_CAP_USD` | The proxy refuses every call once the logged spend reaches it |
| `ZEP_API_KEY` | Zep Cloud (memory graph) |
| `SIM_START_HOUR` | Shifts the simulated clock (upstream starts at 00:00, when every agent is asleep). Demo: 12 |
| `DEMO_MAX_ROUNDS`, `DEMO_CROWD_SIZE` | Rounds per run and roster size. Demo: 3 and 20 |

## Upstream files changed

See [`docs/UPSTREAM_CHANGES.md`](docs/UPSTREAM_CHANGES.md).

## Teardown (temporary project, 2 days)

The demo page is static and costs nothing. When the project ends:

1. Delete the `tmp` Vertex API key and the `tmp-vertex@callout6` service account (in the owner's console; billing
   for model calls went to that project).
2. Delete GCP project `temp-side-1205-1845` with `gcloud projects delete temp-side-1205-1845` (recoverable for
   30 days). Nothing was created or deployed in it by this work; its own first API key was already deleted.
3. Local: `docker rm -f -v lr-backend && docker rmi lr-demo:dev`; delete `.env`.
4. Optionally unpublish GitHub Pages (repo Settings → Pages) or archive the repository. The AGPL source offer
   matters only while a modified version is served.
