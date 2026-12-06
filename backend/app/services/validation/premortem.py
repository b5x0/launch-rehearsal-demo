"""Pre-mortem and fix loop.

1. Simulate the idea (or reuse an existing verdict).
2. Four adversarial lenses imagine it is a year later and the idea has failed,
   and write the post-mortem: ranked failure modes, each with the cheapest real-world test.
3. Propose candidate fixes that change the product, price, segment or positioning.
   A fix may not simply assert the objection away.
4. Re-simulate each candidate and compare on the calibrated scale. A fix only
   counts as an improvement if it beats the noise margin; otherwise the loop
   reports "inconclusive" instead of flattering the user.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field, asdict
from typing import Any, Callable, Dict, List, Optional

from . import calibration as cal
from .common import STANDARD_REQUIREMENT
from .extractor import VerdictExtractor
from .pipeline import Pipeline
from .schema import Verdict

LENSES = {
    "skeptical_customer": "A target customer who has a workable alternative today and no reason to switch.",
    "incumbent": "The strongest existing competitor, who can copy or undercut the idea.",
    "do_nothing": "The status quo: why most people will simply keep doing what they do now.",
    "economics": "A finance-minded investor looking at acquisition cost, margins, and willingness to pay.",
}

CHANGE_TYPES = ("segment", "pricing", "scope_cut", "positioning", "distribution", "product")

PM_SYSTEM = (
    "You run pre-mortems for startup ideas. Be concrete and unsentimental. Never invent "
    "statistics. Return strict JSON."
)

PM_PROMPT = """IDEA:
{idea}

OBJECTIONS RAISED BY THE SIMULATED PANEL:
{objections}

Imagine it is twelve months later and this idea has failed. Write the post-mortem from each lens:
{lenses}

Return JSON: {{"failure_modes": [{{"title": str, "lens": one of {lens_keys}, "why": str,
"evidence": str (quote or paraphrase from the objections, or "none"), "severity": 1-5,
"likelihood": 1-5, "cheapest_test": str (a real-world test that could be run in a week)}}]}}
Give 5 to 8 distinct failure modes."""

FIX_SYSTEM = (
    "You are a product strategist. You propose pivots that remove the cause of a failure mode. "
    "A fix must change the product, price, target segment, scope, positioning or distribution. "
    "Writing that the problem is solved does not count. Return strict JSON."
)

FIX_PROMPT = """CURRENT IDEA:
{idea}

TOP FAILURE MODES (most serious first):
{modes}

Propose {n} DIFFERENT revised versions of the idea, each attacking the top failure modes in a different way.
Return JSON: {{"candidates": [{{"label": str, "change_type": one of {types},
"what_changed": str (one sentence), "addresses": [failure mode titles],
"revised_idea": str (the COMPLETE revised pitch, same length and style as the current idea)}}]}}"""


@dataclass
class FailureMode:
    title: str
    lens: str
    why: str
    evidence: str
    severity: int
    likelihood: int
    cheapest_test: str

    @property
    def risk(self) -> int:
        return self.severity * self.likelihood


@dataclass
class CandidateResult:
    label: str
    change_type: str
    what_changed: str
    addresses: List[str]
    revised_idea: str
    verdict: Optional[Verdict] = None
    probability: Optional[float] = None
    delta: Optional[float] = None
    error: Optional[str] = None


@dataclass
class Iteration:
    index: int
    start_probability: float
    failure_modes: List[FailureMode]
    candidates: List[CandidateResult]
    chosen: Optional[str]  # label of the adopted candidate, or None
    outcome: str  # improved / inconclusive / worse


@dataclass
class PreMortemResult:
    original_idea: str
    final_idea: str
    baseline_probability: float
    final_probability: float
    grade: str
    margin_used: float
    iterations: List[Iteration] = field(default_factory=list)
    kill_tests: List[Dict[str, str]] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _int15(x: Any, default: int = 3) -> int:
    try:
        return min(5, max(1, int(x)))
    except (TypeError, ValueError):
        return default


def parse_failure_modes(data: Dict[str, Any]) -> List[FailureMode]:
    out: List[FailureMode] = []
    for fm in data.get("failure_modes") or []:
        if not isinstance(fm, dict) or not fm.get("title"):
            continue
        out.append(FailureMode(
            title=str(fm["title"])[:160], lens=str(fm.get("lens", "")), why=str(fm.get("why", ""))[:500],
            evidence=str(fm.get("evidence", "none"))[:300], severity=_int15(fm.get("severity")),
            likelihood=_int15(fm.get("likelihood")), cheapest_test=str(fm.get("cheapest_test", ""))[:300]))
    out.sort(key=lambda m: m.risk, reverse=True)
    return out


def is_material_change(old: str, new: str, max_similarity: float = 0.9) -> bool:
    """Reject 'fixes' that are the old pitch with a sentence tacked on."""
    if not new or not new.strip():
        return False
    return difflib.SequenceMatcher(None, old, new).ratio() < max_similarity


class PreMortem:
    def __init__(
        self,
        llm: Any,
        pipeline: Pipeline,
        extractor: VerdictExtractor,
        calibration: Optional[cal.CalibrationReport] = None,
        max_iterations: int = 2,
        candidates_per_iteration: int = 2,
        margin: float = 0.08,
    ):
        self.llm, self.pipeline, self.extractor = llm, pipeline, extractor
        self.calibration = calibration
        self.max_iterations = max_iterations
        self.n_candidates = candidates_per_iteration
        # An uncalibrated engine is noisier, so demand a bigger win before calling it one.
        self.margin = margin if (calibration and calibration.usable) else max(margin, 0.12)

    # -- scoring ----------------------------------------------------------
    def _prob(self, verdict: Verdict) -> float:
        # Demo edit: only map through calibration when it is usable. An unusable (weak or tiny) calibration
        # flattens every difference, so fixes would be compared on a meaningless scale; compare the raw
        # headline score (share that would sign up) instead, with the stricter uncalibrated margin.
        if self.calibration is not None and self.calibration.usable:
            return cal.calibrated_probability(self.calibration, verdict.adoption_score)
        return verdict.adoption_score

    # -- steps ------------------------------------------------------------
    def find_failure_modes(self, idea: str, verdict: Verdict) -> List[FailureMode]:
        lenses = "\n".join(f"- {k}: {v}" for k, v in LENSES.items())
        data = self.llm.chat_json(
            messages=[
                {"role": "system", "content": PM_SYSTEM},
                {"role": "user", "content": PM_PROMPT.format(
                    idea=idea[:3000],
                    objections="\n".join(f"- {o}" for o in verdict.top_objections) or "(none captured)",
                    lenses=lenses, lens_keys=list(LENSES))},
            ],
            temperature=0.5, max_attempts=2)
        return parse_failure_modes(data)

    def propose_fixes(self, idea: str, modes: List[FailureMode]) -> List[CandidateResult]:
        top = modes[:4]
        data = self.llm.chat_json(
            messages=[
                {"role": "system", "content": FIX_SYSTEM},
                {"role": "user", "content": FIX_PROMPT.format(
                    idea=idea[:3000],
                    modes="\n".join(f"{i+1}. {m.title}: {m.why}" for i, m in enumerate(top)),
                    n=self.n_candidates, types=list(CHANGE_TYPES))},
            ],
            temperature=0.8, max_attempts=2)
        cands: List[CandidateResult] = []
        for c in data.get("candidates") or []:
            if not isinstance(c, dict):
                continue
            revised = str(c.get("revised_idea", "")).strip()
            if not is_material_change(idea, revised):
                continue  # drop cosmetic "fixes"
            cands.append(CandidateResult(
                label=str(c.get("label", f"option {len(cands)+1}"))[:80],
                change_type=str(c.get("change_type", "product")),
                what_changed=str(c.get("what_changed", ""))[:300],
                addresses=[str(a) for a in (c.get("addresses") or [])][:4],
                revised_idea=revised))
        return cands[: self.n_candidates]

    def _evaluate(self, cand: CandidateResult, title: str, requirement: str, baseline_p: float) -> None:
        try:
            art = self.pipeline.simulate(title=title, idea_text=cand.revised_idea, requirement=requirement)
            cand.verdict = self.extractor.extract(cand.revised_idea, art)
            cand.probability = self._prob(cand.verdict)
            cand.delta = cand.probability - baseline_p
        except Exception as exc:
            cand.error = f"{type(exc).__name__}: {exc}"

    # -- driver -----------------------------------------------------------
    def run(
        self,
        idea: str,
        requirement: str = STANDARD_REQUIREMENT,
        baseline: Optional[Verdict] = None,
        progress: Optional[Callable[[str], None]] = None,
    ) -> PreMortemResult:
        say = progress or (lambda _m: None)
        if baseline is None:
            say("Simulating the original idea")
            art = self.pipeline.simulate(title="premortem-baseline", idea_text=idea, requirement=requirement)
            baseline = self.extractor.extract(idea, art)
        current_idea, current_verdict = idea, baseline
        p0 = self._prob(baseline)
        current_p = p0
        result = PreMortemResult(
            original_idea=idea, final_idea=idea, baseline_probability=p0, final_probability=p0,
            grade=self.calibration.grade if self.calibration else "unrated", margin_used=self.margin)
        first_modes: List[FailureMode] = []

        for i in range(1, self.max_iterations + 1):
            say(f"Pre-mortem round {i}: finding failure modes")
            modes = self.find_failure_modes(current_idea, current_verdict)
            if i == 1:
                first_modes = modes
            if not modes:
                break
            say(f"Round {i}: proposing and testing fixes")
            cands = self.propose_fixes(current_idea, modes)
            for k, c in enumerate(cands):
                self._evaluate(c, f"premortem-r{i}-c{k+1}", requirement, current_p)
            scored = [c for c in cands if c.delta is not None]
            best = max(scored, key=lambda c: c.delta, default=None)
            if best is not None and best.delta > self.margin:
                outcome, chosen = "improved", best.label
            elif best is not None and best.delta < -self.margin:
                outcome, chosen = "worse", None
            else:
                outcome, chosen = "inconclusive", None
            result.iterations.append(Iteration(i, current_p, modes, cands, chosen, outcome))
            if outcome != "improved":
                break
            current_idea, current_verdict, current_p = best.revised_idea, best.verdict, best.probability  # type: ignore[assignment]

        result.final_idea, result.final_probability = current_idea, current_p
        result.kill_tests = [
            {"failure_mode": m.title, "test": m.cheapest_test, "risk": str(m.risk)} for m in first_modes[:5]
        ]
        result.summary = self._summary(result)
        return result

    def _summary(self, r: PreMortemResult) -> str:
        gain = r.final_probability - r.baseline_probability
        scale = "calibrated odds" if self.calibration and self.calibration.usable else "uncalibrated score"
        if r.final_idea == r.original_idea:
            head = (f"No tested change beat the noise margin of {self.margin:.2f}. The original idea stands at "
                    f"{r.baseline_probability:.2f} ({scale}); the failure modes below are risks to test with real people.")
        else:
            head = (f"The revised idea moved from {r.baseline_probability:.2f} to {r.final_probability:.2f} "
                    f"({gain:+.2f}, {scale}), beyond the {self.margin:.2f} noise margin.")
        if not (self.calibration and self.calibration.usable):
            head += (" The engine's backtest grade is "
                     f"{r.grade}, so read these numbers as directional only.")
        return head
