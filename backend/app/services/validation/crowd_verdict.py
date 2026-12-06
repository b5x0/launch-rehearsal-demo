"""The verdict used everywhere in the demo: the share of the simulated crowd that would sign up.

Decided before any backtest run (see docs/PROGRESS.md, "Pre-registered scoring"): one headline score,
``adoption_score = share of crowd agents whose stance is would_sign_up``. It is what the dot grid shows,
what the backtest grades (AUC), what calibration maps, and what the pre-mortem compares against the noise
margin. The older analyst read-out (an LLM reading the report) is kept as ``details.analyst_score``, for the
record only.

The crowd is the roster people (``artifacts.extra["roster"]``). Other agents MiroFish creates from the seed
(the founding team, institutions, the product itself) are listed but excluded from the share.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .extractor import VerdictExtractor, herd_index
from .per_agent import PerAgentClassifier, assert_quotes_verbatim, pick_objections, summarize
from .schema import SimulationArtifacts, Verdict


def _engagements(actions: List[Dict[str, Any]]) -> int:
    from .extractor import ENGAGEMENT_ACTIONS

    return sum(1 for a in actions if a.get("action_type") in ENGAGEMENT_ACTIONS)


def herd_is_measurable(actions: List[Dict[str, Any]]) -> bool:
    """Same data condition herd_index() uses: >= 10 targeted engagements on >= 3 distinct targets."""
    from collections import Counter

    from .extractor import ENGAGEMENT_ACTIONS

    targets: Counter = Counter()
    for a in actions:
        if a.get("action_type") not in ENGAGEMENT_ACTIONS:
            continue
        args = a.get("action_args") or {}
        t = next((args[k] for k in ("post_id", "comment_id", "post_uuid") if args.get(k) is not None), None)
        if t is not None:
            targets[t] += 1
    return sum(targets.values()) >= 10 and len(targets) >= 3


def _norm(name: Any) -> str:
    return " ".join(str(name or "").lower().split())


class CrowdVerdictExtractor:
    def __init__(self, llm_client: Optional[Any] = None, with_analyst: bool = True):
        self._llm = llm_client
        self.classifier = PerAgentClassifier(llm_client=llm_client)
        self.analyst = VerdictExtractor(llm_client=llm_client) if with_analyst else None
        self.prompt_log: List[dict] = []

    @property
    def llm(self):
        if self._llm is None:
            from ...utils.llm_client import LLMClient

            self._llm = LLMClient()
            self.classifier._llm = self._llm
            if self.analyst is not None:
                self.analyst._llm = self._llm
        return self._llm

    def extract(self, idea_text: str, artifacts: SimulationArtifacts) -> Verdict:
        llm = self.llm
        names = {int(k): v for k, v in (artifacts.extra.get("agent_names") or {}).items() if v}
        all_agents = self.classifier.classify(idea_text, artifacts, names=names or None)
        self.prompt_log.extend(self.classifier.prompt_log)
        self.classifier.prompt_log = []

        roster = {_norm(p.get("name")) for p in (artifacts.extra.get("roster") or [])}
        if roster:
            crowd = [a for a in all_agents if _norm(a.get("name")) in roster]
            excluded = [a for a in all_agents if _norm(a.get("name")) not in roster]
        else:
            crowd, excluded = all_agents, []

        objections = pick_objections(idea_text, crowd, llm, k=3, prompt_log=self.prompt_log)
        assert_quotes_verbatim(crowd, artifacts, objections)
        counts = summarize(crowd)
        share = float(counts.get("share_sign_up", 0.0))

        analyst: Dict[str, Any] = {}
        if self.analyst is not None:
            try:
                v = self.analyst.extract(idea_text, artifacts)
                analyst = {"analyst_score": v.adoption_score, "analyst_purchase_intent": v.purchase_intent,
                           "analyst_objections": v.top_objections, "analyst_motivations": v.top_motivations,
                           "analyst_rationale": v.rationale}
            except Exception as e:  # secondary signal only
                analyst = {"analyst_error": f"{type(e).__name__}: {e}"[:300]}

        return Verdict(
            adoption_score=share,
            purchase_intent=share,
            top_objections=[o["quote"] for o in objections],
            top_motivations=list(analyst.get("analyst_motivations") or []),
            herd_index=herd_index(artifacts.actions),
            n_actions=len(artifacts.actions),
            rationale=str(analyst.get("analyst_rationale") or ""),
            details={
                "score_definition": "share of roster agents whose interview stance is would_sign_up",
                # herd_index() returns 0.0 when there are under 10 engagement actions: that means "not measurable"
                "herd_measurable": herd_is_measurable(artifacts.actions),
                "engagement_actions": _engagements(artifacts.actions),
                "counts": counts,
                "per_agent": crowd,
                "excluded_agents": excluded,
                "objections": objections,
                **analyst,
            },
        )
