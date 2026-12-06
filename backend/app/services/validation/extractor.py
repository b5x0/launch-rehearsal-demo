"""Turn raw simulation output into a structured, comparable Verdict.

Two signals:
  * an LLM read-out of the report + sampled posts (adoption score, objections)
  * a deterministic ``herd_index`` computed from engagement concentration, so
    the report can warn when a "consensus" is mostly agents copying each other
    (a known weakness of LLM-driven social simulation).
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Dict, List, Optional

from .schema import SimulationArtifacts, Verdict

ENGAGEMENT_ACTIONS = {
    "LIKE_POST", "REPOST", "QUOTE_POST", "CREATE_COMMENT", "LIKE_COMMENT",
    "DISLIKE_POST", "DISLIKE_COMMENT",
}

SYSTEM_PROMPT = (
    "You are a sceptical market analyst reading the output of a simulated customer "
    "panel reacting to a product idea. Judge ONLY from the evidence given. Simulated "
    "crowds over-agree and over-polarise, so discount enthusiasm that is repetitive "
    "or lacks concrete reasons. Real adoption needs a specific user, a painful problem, "
    "willingness to pay and a reason to switch. Return strict JSON."
)

USER_TEMPLATE = """IDEA UNDER TEST:
{idea}

SIMULATION REPORT (may be truncated):
{report}

SAMPLE OF AGENT POSTS AND COMMENTS:
{posts}

Return JSON with exactly these keys:
- adoption_score: number 0..1, your estimate of the chance this idea finds a real, paying market
- purchase_intent: number 0..1, share of simulated people who showed concrete willingness to pay or switch
- top_objections: array of up to 5 short strings, the most damaging objections, most serious first
- top_motivations: array of up to 3 short strings, the strongest reasons people wanted it
- rationale: 2-3 sentences explaining the score
"""


def herd_index(actions: List[Dict[str, Any]]) -> float:
    """Share of engagement landing on the top 10% most-engaged targets.

    0.1 means engagement is spread evenly; close to 1.0 means a few items soak up
    almost everything. Returns 0.0 if there is too little data to tell.
    """
    targets: Counter = Counter()
    for a in actions:
        if a.get("action_type") not in ENGAGEMENT_ACTIONS:
            continue
        args = a.get("action_args") or {}
        t = next((args[k] for k in ("post_id", "comment_id", "post_uuid") if args.get(k) is not None), None)
        if t is None:
            continue
        targets[t] += 1
    total = sum(targets.values())
    if total < 10 or len(targets) < 3:
        return 0.0
    counts = sorted(targets.values(), reverse=True)
    top_k = max(1, int(round(len(counts) * 0.1)))
    return round(sum(counts[:top_k]) / total, 3)


def sample_posts(actions: List[Dict[str, Any]], limit: int = 40, max_chars: int = 280) -> str:
    lines: List[str] = []
    for a in actions:
        if a.get("action_type") not in ("CREATE_POST", "CREATE_COMMENT", "QUOTE_POST"):
            continue
        args = a.get("action_args") or {}
        text = args.get("content") or args.get("text") or ""
        if not text:
            continue
        lines.append(f"- [{a.get('agent_name', 'agent')}] {str(text)[:max_chars]}")
        if len(lines) >= limit:
            break
    return "\n".join(lines) if lines else "(no posts captured)"


def _clamp01(x: Any, default: float = 0.5) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return min(1.0, max(0.0, v))


class VerdictExtractor:
    def __init__(self, llm_client: Optional[Any] = None):
        self._llm = llm_client

    @property
    def llm(self):
        if self._llm is None:
            from ...utils.llm_client import LLMClient

            self._llm = LLMClient()
        return self._llm

    def extract(self, idea_text: str, artifacts: SimulationArtifacts) -> Verdict:
        prompt = USER_TEMPLATE.format(
            idea=idea_text[:3000],
            report=(artifacts.report_markdown or "(no report)")[:6000],
            posts=sample_posts(artifacts.actions),
        )
        data = self.llm.chat_json(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_attempts=2,
        )
        return Verdict(
            adoption_score=_clamp01(data.get("adoption_score")),
            purchase_intent=_clamp01(data.get("purchase_intent"), 0.0),
            top_objections=[str(x) for x in (data.get("top_objections") or [])][:5],
            top_motivations=[str(x) for x in (data.get("top_motivations") or [])][:3],
            herd_index=herd_index(artifacts.actions),
            n_actions=len(artifacts.actions),
            rationale=str(data.get("rationale", ""))[:600],
        )
