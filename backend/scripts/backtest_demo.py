"""Run the reality check (backtest) with the demo settings and write the trust profile.

Usage (inside the container):
  uv run --no-sync python scripts/backtest_demo.py [--cases c01,c02] [--out runs/backtest] [--fresh]

Each case is simulated under its opaque title ("backtest-<case_id>"), with the same crowd roster step,
interview and pre-registered score as every other run. Results are cached per case and fingerprint, so a
4-case smoke test is reused by the full run. Writes <out>/trust_profile.json and one folder per case with
artifacts and verdict.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.validation.backtest import BacktestRunner, load_cases  # noqa: E402
from app.services.validation.crowd import CrowdPipeline, CrowdRoster  # noqa: E402
from app.services.validation.crowd_verdict import CrowdVerdictExtractor  # noqa: E402
from app.services.validation.demo_settings import demo_settings, fingerprint, fingerprint_id  # noqa: E402
from app.services.validation.pipeline import HttpPipeline  # noqa: E402
from app.services.validation.store import JsonStore  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
TAG = BACKEND / "logs" / "run_tag.txt"


class SavingPipeline:
    """Saves every case's raw artifacts next to the cache for the docs."""

    def __init__(self, inner, out: Path):
        self.inner, self.out = inner, out

    def simulate(self, title, idea_text, requirement):
        TAG.write_text(title)
        t0 = time.time()
        art = self.inner.simulate(title, idea_text, requirement)
        d = self.out / title
        d.mkdir(parents=True, exist_ok=True)
        art.extra["wall_seconds"] = round(time.time() - t0, 1)
        (d / "artifacts.json").write_text(json.dumps({
            "simulation_id": art.simulation_id, "actions": art.actions, "report_markdown": art.report_markdown,
            "interviews": art.interviews, "extra": art.extra}, ensure_ascii=False, indent=1))
        return art


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="")
    ap.add_argument("--out", default="runs/backtest")
    ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    cases = load_cases()
    if a.cases:
        want = set(a.cases.split(","))
        cases = [c for c in cases if c.case_id in want]
    s = demo_settings()
    fp = fingerprint()
    inner = HttpPipeline(max_rounds=s["max_rounds"], poll_seconds=5)
    pipe = SavingPipeline(CrowdPipeline(inner, CrowdRoster(size=s["crowd_size"])), out)
    ext = CrowdVerdictExtractor()
    store = JsonStore(str(out / "cache"))
    runner = BacktestRunner(pipe, ext, store, fp)
    t0 = time.time()
    try:
        profile = runner.run(cases, use_cache=not a.fresh, progress=lambda i, n, r: print(
            f"[{i}/{n}] {r.case_id}: score={r.raw_score} outcome={r.outcome} {r.error or ''}", flush=True))
    finally:
        TAG.write_text("")
    herds = [c["herd_index"] for c in profile["cases"] if not c.get("error")]
    profile["fingerprint_id"] = fingerprint_id(fp)
    profile["herd_index_mean"] = round(statistics.mean(herds), 3) if herds else None
    profile["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    profile["wall_seconds_this_invocation"] = round(time.time() - t0, 1)
    profile["case_ids"] = [c.case_id for c in cases]
    with (out / "prompts.jsonl").open("a") as f:
        for row in ext.prompt_log:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    name = "trust_profile.json" if not a.cases else f"trust_profile_{'-'.join(sorted(want))}.json"
    (out / name).write_text(json.dumps(profile, ensure_ascii=False, indent=1))
    rep = profile["report"]
    print(f"\nGrade {rep['grade']} | AUC {rep['auc']} (90% CI {rep['auc_ci90']}) | n={rep['n_cases']} "
          f"| herd mean {profile['herd_index_mean']} | failed {profile['failed_cases']}")
    print(rep["verdict_text"])


if __name__ == "__main__":
    main()
