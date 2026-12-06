"""Full chain for one documented simulation: crowd -> verdict -> trust -> pre-mortem with fix re-runs.

Usage (inside the container):
  uv run --no-sync python scripts/run_full.py --seed runs/sim-a/seed.md --out runs/sim-a \
      [--title sim-a] [--premortem --iterations 2 --candidates 2] [--profile runs/backtest/trust_profile.json]

Writes into --out: artifacts.json (baseline), verdict.json, per_agent.json, trust.json, premortem.json,
fix runs under fixes/<title>/artifacts.json, prompts.jsonl, timing.json (with tagged token usage and cost).
The crowd roster is pinned for the fix re-runs, so a fix is tested on the same people.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.validation.backtest import report_from_profile, trust_summary  # noqa: E402
from app.services.validation.common import STANDARD_REQUIREMENT  # noqa: E402
from app.services.validation.crowd import CrowdPipeline, CrowdRoster  # noqa: E402
from app.services.validation.crowd_verdict import CrowdVerdictExtractor  # noqa: E402
from app.services.validation.demo_settings import demo_settings, fingerprint, fingerprint_id  # noqa: E402
from app.services.validation.pipeline import HttpPipeline  # noqa: E402
from app.services.validation.premortem import PreMortem  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_one import usage_for  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
TAG = BACKEND / "logs" / "run_tag.txt"


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def art_dict(art):
    return {"simulation_id": art.simulation_id, "actions": art.actions, "report_markdown": art.report_markdown,
            "interviews": art.interviews, "extra": art.extra}


class SavingPipeline:
    def __init__(self, inner, out: Path):
        self.inner, self.out, self.runs = inner, out, []

    def simulate(self, title, idea_text, requirement):
        t0 = time.time()
        art = self.inner.simulate(title, idea_text, requirement)
        art.extra["wall_seconds"] = round(time.time() - t0, 1)
        dump(self.out / "fixes" / title / "artifacts.json", art_dict(art))
        (self.out / "fixes" / title / "pitch.md").write_text(idea_text)
        self.runs.append({"title": title, "simulation_id": art.simulation_id, "wall_seconds": art.extra["wall_seconds"]})
        return art


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default=None)
    ap.add_argument("--premortem", action="store_true")
    ap.add_argument("--iterations", type=int, default=2)
    ap.add_argument("--candidates", type=int, default=2)
    ap.add_argument("--profile", default="runs/backtest/trust_profile.json")
    ap.add_argument("--repeat-label", default="1", help="label recorded for repeat runs (LLM sampling is not seedable)")
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pitch = Path(a.seed).read_text().strip()
    title = a.title or out.name
    s, fp = demo_settings(), fingerprint()
    TAG.write_text(out.name)
    t0 = time.time()
    timing = {"title": title, "settings": s, "fingerprint": fp, "fingerprint_id": fingerprint_id(fp),
              "repeat_label": a.repeat_label, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "steps": {}}
    status, err = "ok", None
    try:
        inner = HttpPipeline(max_rounds=s["max_rounds"], poll_seconds=5)
        crowd = CrowdPipeline(inner, CrowdRoster(size=s["crowd_size"]))
        ext = CrowdVerdictExtractor()

        t = time.time()
        art = crowd.simulate(title, pitch, STANDARD_REQUIREMENT)
        timing["steps"]["baseline_simulation_s"] = round(time.time() - t, 1)
        timing["ids"] = dict(inner.last_ids)
        dump(out / "artifacts.json", art_dict(art))

        t = time.time()
        verdict = ext.extract(pitch, art)
        timing["steps"]["verdict_s"] = round(time.time() - t, 1)
        vd = verdict.to_dict()
        dump(out / "verdict.json", vd)
        dump(out / "per_agent.json", {"crowd": vd["details"]["per_agent"], "excluded_agents": vd["details"]["excluded_agents"],
                                      "counts": vd["details"]["counts"]})

        profile = json.loads(Path(a.profile).read_text()) if Path(a.profile).exists() else None
        trust = trust_summary(profile, fp, verdict.adoption_score)
        trust["herd_index"] = verdict.herd_index
        trust["herd_measurable"] = vd["details"].get("herd_measurable")
        if profile:
            trust["backtest_herd_index_mean"] = profile.get("herd_index_mean")
            trust["profile_generated_at"] = profile.get("generated_at")
        dump(out / "trust.json", trust)

        if a.premortem:
            from app.utils.llm_client import LLMClient

            calib = report_from_profile(profile) if profile else None
            saver = SavingPipeline(crowd, out)
            pm = PreMortem(LLMClient(), saver, ext, calibration=calib,
                           max_iterations=a.iterations, candidates_per_iteration=a.candidates)
            t = time.time()
            with crowd.pin(art.extra["roster"]):
                result = pm.run(pitch, baseline=verdict, progress=lambda m: print(m, flush=True))
            timing["steps"]["premortem_s"] = round(time.time() - t, 1)
            pmd = result.to_dict()
            pmd["fix_runs"] = saver.runs
            pmd["roster_pinned"] = True
            dump(out / "premortem.json", pmd)

        with (out / "prompts.jsonl").open("w") as f:
            for row in ext.prompt_log:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    except Exception as e:
        status, err = "failed", f"{type(e).__name__}: {e}"
        traceback.print_exc()
    finally:
        TAG.write_text("")
    timing.update({"status": status, "error": err, "wall_seconds": round(time.time() - t0, 1),
                   "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "usage": usage_for(out.name)})
    dump(out / "timing.json", timing)
    print(json.dumps({k: timing[k] for k in ("status", "error", "wall_seconds", "usage")}, indent=1))


if __name__ == "__main__":
    main()
