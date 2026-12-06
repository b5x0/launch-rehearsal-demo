"""Backtested Reality Check.

Replays past launches whose outcomes are known through the SAME pipeline used
for new ideas, scores how well the swarm predicted reality, and stores a
calibration profile. Every later report can then say how far to trust it.

Known limit, stated up front: large language models may recognise famous
launches from the pitch text. Cases are therefore sent under opaque titles,
and the report carries a contamination warning. Add obscure or private cases
(your own past launches are ideal) to make the check stricter.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from typing import Callable, Dict, List, Optional

from . import calibration as cal
from .common import STANDARD_REQUIREMENT
from .extractor import VerdictExtractor
from .pipeline import Pipeline
from .schema import CaseResult, HistoricalCase, Verdict
from .store import JsonStore

DATA_FILE = os.path.join(os.path.dirname(__file__), "data", "historical_cases.json")

CONTAMINATION_NOTE = (
    "Models may recognise well-known launches, which can inflate backtest accuracy. "
    "Cases were sent under opaque titles; add private or obscure cases for a stricter test."
)


def load_cases(path: str = DATA_FILE) -> List[HistoricalCase]:
    with open(path, "r", encoding="utf-8") as f:
        return [HistoricalCase.from_dict(d) for d in json.load(f)]


class BacktestRunner:
    def __init__(
        self,
        pipeline: Pipeline,
        extractor: VerdictExtractor,
        store: JsonStore,
        fingerprint: Optional[Dict[str, object]] = None,
    ):
        self.pipeline = pipeline
        self.extractor = extractor
        self.store = store
        # Calibration only transfers between runs with the same model/config.
        self.fingerprint = fingerprint or {}

    def _case_key(self, case: HistoricalCase) -> str:
        return f"case_{case.case_id}"

    def run_case(self, case: HistoricalCase, use_cache: bool = True) -> CaseResult:
        key = self._case_key(case)
        if use_cache:
            cached = self.store.load(key)
            if cached and cached.get("fingerprint") == self.fingerprint and not cached.get("error"):
                return CaseResult.from_dict(cached["result"])
        try:
            art = self.pipeline.simulate(
                title=f"backtest-{case.case_id}", idea_text=case.seed_text, requirement=STANDARD_REQUIREMENT)
            verdict: Verdict = self.extractor.extract(case.seed_text, art)
            result = CaseResult(
                case_id=case.case_id, name=case.name, outcome=case.outcome,
                raw_score=verdict.adoption_score, herd_index=verdict.herd_index,
                simulation_id=art.simulation_id)
            self.store.save(key, {"fingerprint": self.fingerprint, "result": result.to_dict(), "verdict": verdict.to_dict()})
            return result
        except Exception as exc:  # one bad case must not sink the whole backtest
            return CaseResult(case_id=case.case_id, name=case.name, outcome=case.outcome,
                              raw_score=float("nan"), error=f"{type(exc).__name__}: {exc}")

    def run(
        self,
        cases: Optional[List[HistoricalCase]] = None,
        use_cache: bool = True,
        progress: Optional[Callable[[int, int, CaseResult], None]] = None,
    ) -> Dict[str, object]:
        cases = cases if cases is not None else load_cases()
        results: List[CaseResult] = []
        for i, case in enumerate(cases, 1):
            r = self.run_case(case, use_cache=use_cache)
            results.append(r)
            if progress:
                progress(i, len(cases), r)
        profile = self.build_profile(results)
        self.store.save("calibration_profile", profile)
        return profile

    def build_profile(self, results: List[CaseResult]) -> Dict[str, object]:
        ok = [r for r in results if not r.error and r.raw_score == r.raw_score]
        pairs = [(r.raw_score, r.outcome) for r in ok]
        report = cal.analyse(pairs)
        return {
            "fingerprint": self.fingerprint,
            "report": report.to_dict(),
            "cases": [r.to_dict() for r in results],
            "failed_cases": [r.case_id for r in results if r.error],
            "contamination_note": CONTAMINATION_NOTE,
        }


def report_from_profile(profile: Dict[str, object]) -> cal.CalibrationReport:
    d = dict(profile["report"])  # type: ignore[arg-type]
    ci = d.get("auc_ci90")
    d["auc_ci90"] = tuple(ci) if ci else None
    return cal.CalibrationReport(**d)


def trust_summary(profile: Optional[Dict[str, object]], current_fingerprint: Dict[str, object], raw_score: float) -> Dict[str, object]:
    """What to print next to a live simulation's score."""
    if not profile:
        return {
            "calibrated_probability": None,
            "grade": "unrated",
            "message": "No backtest has been run for this setup, so the score is uncalibrated. Run the backtest first.",
        }
    rep = report_from_profile(profile)
    stale = profile.get("fingerprint") != current_fingerprint
    prob = cal.calibrated_probability(rep, raw_score)
    msg = rep.verdict_text
    if stale:
        msg = "Backtest was run with a different model or settings, so it may not apply. " + msg
    return {
        "raw_score": round(raw_score, 3),
        "calibrated_probability": round(prob, 3) if rep.usable and not stale else None,
        "indicative_probability": round(prob, 3),
        "grade": rep.grade,
        "auc": rep.auc,
        "auc_ci90": rep.auc_ci90,
        "n_cases": rep.n_cases,
        "base_rate": rep.base_rate,
        "stale": stale,
        "message": msg,
        "contamination_note": profile.get("contamination_note", CONTAMINATION_NOTE),
    }
