"""Run the Backtested Reality Check from the command line.

    python scripts/run_backtest.py --url http://localhost:5001 [--cases dropbox,juicero] [--fresh]

Needs a running MiroFish backend (python run.py) with LLM_API_KEY and ZEP_API_KEY set.
Each case runs a full simulation, so start with --cases on 3-4 ids and a low VALIDATION_MAX_ROUNDS.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import Config  # noqa: E402
from app.services.validation import BacktestRunner, HttpPipeline, JsonStore, VerdictExtractor, load_cases  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:5001")
    ap.add_argument("--cases", default="", help="comma-separated case ids (default: all)")
    ap.add_argument("--rounds", type=int, default=int(os.environ.get("VALIDATION_MAX_ROUNDS", "6")))
    ap.add_argument("--fresh", action="store_true", help="ignore cached case results")
    args = ap.parse_args()

    cases = load_cases()
    if args.cases:
        want = set(args.cases.split(","))
        cases = [c for c in cases if c.case_id in want]
    store = JsonStore(os.path.join(os.path.dirname(__file__), "../uploads/validation"))
    fp = {"model": Config.LLM_MODEL_NAME, "base_url": Config.LLM_BASE_URL, "max_rounds": args.rounds}
    runner = BacktestRunner(HttpPipeline(args.url, max_rounds=args.rounds), VerdictExtractor(), store, fp)
    profile = runner.run(cases, use_cache=not args.fresh,
                         progress=lambda i, n, r: print(f"[{i}/{n}] {r.name}: raw={r.raw_score} {r.error or ''}"))
    rep = profile["report"]
    print(f"\nGrade {rep['grade']} | AUC {rep['auc']} (90% CI {rep['auc_ci90']}) | n={rep['n_cases']}")
    print(rep["verdict_text"])
    print(profile["contamination_note"])


if __name__ == "__main__":
    main()
