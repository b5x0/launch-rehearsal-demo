# Validation layer: Backtested Reality Check + Pre-mortem Fix Loop

Adds two features on top of MiroFish without modifying the core engine.

## 1. Backtested Reality Check
Replays 14 past launches (7 winners, 7 failures, in `backend/app/services/validation/data/historical_cases.json`)
through the same pipeline as your idea, then measures how well the swarm separated winners from losers.
Outputs AUC with a bootstrap CI, leave-one-out Brier skill vs. a base-rate guess, a Platt map from raw
score to calibrated probability, and a grade A-D/F with a plain-language verdict. Results are cached per
model/settings fingerprint; a profile from a different model is flagged stale.

    python backend/scripts/run_backtest.py --cases dropbox,juicero,slack,quibi   # start small
    GET /api/validation/trust?raw_score=0.7                                       # score -> calibrated odds + grade

## 2. Pre-mortem + fix loop
Four adversarial lenses write the failure post-mortem, rank failure modes, and give the cheapest real-world
test for each. Candidate fixes must materially change the idea (cosmetic rewrites are rejected), are
re-simulated, and are adopted only if they beat a noise margin (larger when the engine is uncalibrated).

    POST /api/validation/premortem {"idea": "...", "max_iterations": 2}
    GET  /api/validation/job/<job_id>

## Caveats
* LLMs may recognise famous launches, so backtest accuracy can be inflated. Cases are sent under opaque titles; add obscure/private cases.
* 14 cases is a small sample. The grade says so; extend the dataset before relying on it.
* Each backtest case is a full simulation (LLM + Zep cost). Use VALIDATION_MAX_ROUNDS to keep runs short.
* Tested with fakes (24 new tests). A live end-to-end run needs your LLM_API_KEY and ZEP_API_KEY.
