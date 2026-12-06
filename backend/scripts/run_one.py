"""Run one MiroFish simulation through HttpPipeline and save everything to a folder.

Usage (inside the backend container, backend on localhost:5001):
  uv run --no-sync python scripts/run_one.py --seed seed.md --out runs/p1 --title "tiny" --rounds 2

Writes: artifacts.json (simulation_id, actions, report), timing.json, and tags proxy usage rows with the
run name (logs/run_tag.txt) so the cost of this run can be summed from logs/llm_usage.jsonl.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.validation.common import STANDARD_REQUIREMENT  # noqa: E402
from app.services.validation.crowd import CrowdPipeline, CrowdRoster  # noqa: E402
from app.services.validation.pipeline import HttpPipeline  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
TAG = BACKEND / "logs" / "run_tag.txt"
USAGE = BACKEND / "logs" / "llm_usage.jsonl"


def usage_for(tag: str) -> dict:
    out = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cost_usd": 0.0, "errors": 0}
    if not USAGE.exists():
        return out
    for line in USAGE.read_text().splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("tag") != tag:
            continue
        out["calls"] += 1
        out["errors"] += int(r.get("status") != 200)
        for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
            out[k] += int(r.get(k) or 0)
        out["cost_usd"] += float(r.get("cost_usd") or 0)
    out["cost_usd"] = round(out["cost_usd"], 5)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="run")
    ap.add_argument("--rounds", type=int, default=int(os.environ.get("DEMO_MAX_ROUNDS", "3")))
    ap.add_argument("--requirement", default=STANDARD_REQUIREMENT)
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tag = out.name
    TAG.parent.mkdir(parents=True, exist_ok=True)
    TAG.write_text(tag)
    seed = Path(a.seed).read_text()
    inner = HttpPipeline(max_rounds=a.rounds, poll_seconds=5)
    roster = CrowdRoster(size=int(os.environ.get("DEMO_CROWD_SIZE", "20")))
    pipe = CrowdPipeline(inner, roster)
    t0 = time.time()
    status, err = "ok", None
    try:
        art = pipe.simulate(a.title, seed, a.requirement)
        (out / "artifacts.json").write_text(json.dumps({
            "simulation_id": art.simulation_id,
            "actions": art.actions,
            "report_markdown": art.report_markdown,
            "interviews": art.interviews,
            "extra": art.extra,
        }, ensure_ascii=False, indent=1))
    except Exception as e:  # keep the failure for the log
        status, err = "failed", f"{type(e).__name__}: {e}"
        traceback.print_exc()
    finally:
        TAG.write_text("")
    timing = {
        "status": status, "error": err, "title": a.title, "rounds": a.rounds,
        "started": t0, "wall_seconds": round(time.time() - t0, 1),
        "ids": inner.last_ids, "crowd_size_requested": roster.size,
        "sim_start_hour": os.environ.get("SIM_START_HOUR"), "usage": usage_for(tag),
        "model": os.environ.get("LLM_MODEL_NAME"),
    }
    (out / "timing.json").write_text(json.dumps(timing, indent=1))
    print(json.dumps(timing, indent=1))


if __name__ == "__main__":
    main()
