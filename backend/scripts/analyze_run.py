"""Classify every agent of a finished run and write the verdict files.

Usage (inside the container): uv run --no-sync python scripts/analyze_run.py runs/<name> [--pitch seed.md]
Reads <run>/artifacts.json and the pitch (default <run>/seed.md); writes <run>/per_agent.json,
<run>/verdict.json and <run>/prompts.jsonl (every classification prompt and raw response).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.validation.crowd_verdict import CrowdVerdictExtractor  # noqa: E402
from app.services.validation.schema import SimulationArtifacts  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent


def load_artifacts(run: Path) -> SimulationArtifacts:
    a = json.loads((run / "artifacts.json").read_text())
    return SimulationArtifacts(simulation_id=a["simulation_id"], actions=a.get("actions", []),
                               report_markdown=a.get("report_markdown", ""),
                               interviews=a.get("interviews", {}), extra=a.get("extra", {}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--pitch")
    a = ap.parse_args()
    run = Path(a.run)
    pitch = Path(a.pitch or run / "seed.md").read_text()
    tag = BACKEND / "logs" / "run_tag.txt"
    tag.write_text(run.name + "-analyze")
    try:
        ext = CrowdVerdictExtractor()
        verdict = ext.extract(pitch, load_artifacts(run))
    finally:
        tag.write_text("")
    d = verdict.to_dict()
    (run / "per_agent.json").write_text(json.dumps({
        "crowd": d["details"]["per_agent"], "excluded_agents": d["details"]["excluded_agents"],
        "counts": d["details"]["counts"]}, ensure_ascii=False, indent=1))
    (run / "verdict.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    with (run / "prompts.jsonl").open("w") as f:
        for row in ext.prompt_log:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({"counts": d["details"]["counts"], "objections": d["top_objections"],
                      "herd_index": d["herd_index"], "analyst_score": d["details"].get("analyst_score")},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
