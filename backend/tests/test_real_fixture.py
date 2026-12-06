"""Tests on a small payload captured from a real run (no network, no LLM)."""

import json
from pathlib import Path

from app.services.validation.crowd_verdict import CrowdVerdictExtractor
from app.services.validation.per_agent import assert_quotes_verbatim
from app.services.validation.schema import SimulationArtifacts

FX = json.loads((Path(__file__).parent / "fixtures" / "real_run_p1c.json").read_text())


def _art():
    return SimulationArtifacts(simulation_id=FX["simulation_id"], actions=FX["actions"],
                               interviews=FX["interviews"], extra=FX["extra"])


class FailingLLM:
    """Forces the deterministic fallback path."""

    def chat_json(self, **kw):
        raise RuntimeError("no network in tests")


def test_real_payload_shapes():
    a = FX["actions"][0]
    assert isinstance(a["action_args"], dict) and isinstance(a["agent_id"], int)
    assert all("response" in v for v in FX["interviews"].values())


def test_fallback_on_real_payload_gives_verbatim_quotes_and_roster_crowd():
    ext = CrowdVerdictExtractor(llm_client=FailingLLM(), with_analyst=False)
    v = ext.extract("pitch", _art())
    crowd = v.details["per_agent"]
    roster = {p["name"] for p in FX["extra"]["roster"]}
    assert {p["name"] for p in crowd} <= roster and len(crowd) == len(FX["interviews"])
    assert all(p["method"] == "fallback" for p in crowd)
    assert_quotes_verbatim(crowd, _art(), v.details["objections"])
    assert 0.0 <= v.adoption_score <= 1.0 and v.adoption_score == v.details["counts"]["share_sign_up"]
