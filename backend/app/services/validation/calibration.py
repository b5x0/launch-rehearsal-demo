"""Pure-python calibration maths. No numpy needed.

Turns a list of (raw simulation score, real outcome) pairs into:
  * ranking skill (AUC) and calibration quality (Brier, Brier skill score)
  * a Platt-scaling map raw score -> calibrated probability
  * leave-one-out estimates, so the quality numbers are not self-flattering
  * bootstrap confidence intervals, because n is small
  * a plain-language trust grade

The point of this module is honesty: with a dozen cases the answer is often
"this engine cannot tell good ideas from bad yet", and it says so.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Sequence, Tuple

Pair = Tuple[float, int]  # (raw_score in 0..1, outcome 0/1)


def _clip(p: float, eps: float = 1e-6) -> float:
    return min(1 - eps, max(eps, p))


def brier(probs: Sequence[float], outcomes: Sequence[int]) -> float:
    if not probs:
        return float("nan")
    return sum((p - y) ** 2 for p, y in zip(probs, outcomes)) / len(probs)


def auc(scores: Sequence[float], outcomes: Sequence[int]) -> Optional[float]:
    """Probability that a random success outscores a random failure (ties = 0.5)."""
    pos = [s for s, y in zip(scores, outcomes) if y == 1]
    neg = [s for s, y in zip(scores, outcomes) if y == 0]
    if not pos or not neg:
        return None
    wins = 0.0
    for p in pos:
        for n in neg:
            if p > n:
                wins += 1.0
            elif p == n:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def _logit(p: float) -> float:
    p = _clip(p)
    return math.log(p / (1 - p))


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


@dataclass
class PlattMap:
    """p = sigmoid(a * logit(raw) + b), fitted with L2 shrinkage toward a=0.

    Shrinking ``a`` toward 0 means that with little or uninformative data the
    map collapses to the base rate instead of exaggerating noise.
    """

    a: float = 0.0
    b: float = 0.0

    def __call__(self, raw: float) -> float:
        return _sigmoid(self.a * _logit(raw) + self.b)

    @classmethod
    def fit(cls, pairs: Sequence[Pair], l2: float = 0.5, iters: int = 2000, lr: float = 0.1) -> "PlattMap":
        if not pairs:
            return cls()
        xs = [_logit(s) for s, _ in pairs]
        ys = [y for _, y in pairs]
        n = len(pairs)
        base = sum(ys) / n
        a, b = 0.0, _logit(base)
        for _ in range(iters):
            ga = gb = 0.0
            for x, y in zip(xs, ys):
                err = _sigmoid(a * x + b) - y
                ga += err * x
                gb += err
            ga = ga / n + l2 * a / n
            gb = gb / n
            a -= lr * ga * n ** 0.5
            b -= lr * gb * n ** 0.5
        return cls(a=a, b=b)


def loo_calibrated_probs(pairs: Sequence[Pair], l2: float = 0.5) -> List[float]:
    """Leave-one-out calibrated probability for every case."""
    out: List[float] = []
    for i, (s, _) in enumerate(pairs):
        rest = [p for j, p in enumerate(pairs) if j != i]
        out.append(PlattMap.fit(rest, l2=l2)(s))
    return out


def reliability_bins(probs: Sequence[float], outcomes: Sequence[int], n_bins: int = 5) -> List[Dict]:
    bins: List[Dict] = []
    for k in range(n_bins):
        lo, hi = k / n_bins, (k + 1) / n_bins
        idx = [i for i, p in enumerate(probs) if (lo <= p < hi) or (k == n_bins - 1 and p == 1.0)]
        if not idx:
            continue
        bins.append(
            {
                "range": [round(lo, 2), round(hi, 2)],
                "n": len(idx),
                "mean_predicted": round(sum(probs[i] for i in idx) / len(idx), 3),
                "observed_rate": round(sum(outcomes[i] for i in idx) / len(idx), 3),
            }
        )
    return bins


def bootstrap_ci(
    pairs: Sequence[Pair],
    stat,
    n_boot: int = 500,
    seed: int = 7,
    alpha: float = 0.1,
) -> Optional[Tuple[float, float]]:
    rng = random.Random(seed)
    vals: List[float] = []
    n = len(pairs)
    for _ in range(n_boot):
        sample = [pairs[rng.randrange(n)] for _ in range(n)]
        v = stat(sample)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            vals.append(v)
    if len(vals) < 20:
        return None
    vals.sort()
    lo = vals[int(alpha / 2 * len(vals))]
    hi = vals[min(len(vals) - 1, int((1 - alpha / 2) * len(vals)))]
    return lo, hi


@dataclass
class CalibrationReport:
    n_cases: int
    base_rate: float
    auc: Optional[float]
    auc_ci90: Optional[Tuple[float, float]]
    brier_raw: float
    brier_loo_calibrated: float
    brier_baseline: float  # always predicting the base rate
    brier_skill: float  # >0 beats the base-rate baseline; <=0 adds nothing
    platt_a: float
    platt_b: float
    grade: str  # A / B / C / D / F-insufficient
    verdict_text: str
    reliability: List[Dict]

    def to_dict(self) -> Dict:
        d = asdict(self)
        return d

    @property
    def usable(self) -> bool:
        return self.grade in ("A", "B", "C")


def grade_from(n: int, auc_v: Optional[float], ci: Optional[Tuple[float, float]], skill: float) -> Tuple[str, str]:
    if n < 8 or auc_v is None:
        return "F", (
            f"Only {n} usable backtest cases. Too few to say how accurate this engine is, "
            "so treat every simulation as a brainstorming aid, not a forecast."
        )
    lower = ci[0] if ci else 0.5
    if auc_v >= 0.8 and lower > 0.6 and skill > 0.1:
        return "A", "The engine separates past winners from losers reliably. Its scores are meaningful, with the stated margin of error."
    if auc_v >= 0.7 and lower > 0.5 and skill > 0:
        return "B", "The engine ranks past launches better than chance and beats a base-rate guess. Use its scores as one input among several."
    if auc_v >= 0.6 and skill > -0.05:
        return "C", "Weak signal. The engine is only slightly better than a coin flip on past launches. Trust the objections it surfaces more than its score."
    return "D", (
        "On past launches this engine did NOT distinguish winners from losers. "
        "Its score is not predictive; only use it to surface objections and questions to test with real people."
    )


def analyse(pairs: Sequence[Pair], l2: float = 0.5, seed: int = 7) -> CalibrationReport:
    pairs = list(pairs)
    n = len(pairs)
    if n == 0:
        return CalibrationReport(0, 0.0, None, None, float("nan"), float("nan"), float("nan"), 0.0, 0.0, 0.0, "F",
                                 "No backtest data.", [])
    scores = [s for s, _ in pairs]
    outs = [y for _, y in pairs]
    base = sum(outs) / n
    a_v = auc(scores, outs)
    ci = bootstrap_ci(pairs, lambda sm: auc([s for s, _ in sm], [y for _, y in sm]), seed=seed)
    loo = loo_calibrated_probs(pairs, l2=l2)
    b_raw = brier(scores, outs)
    b_loo = brier(loo, outs)
    b_base = brier([base] * n, outs)
    skill = 1 - b_loo / b_base if b_base > 0 else 0.0
    plat = PlattMap.fit(pairs, l2=l2)
    g, text = grade_from(n, a_v, ci, skill)
    return CalibrationReport(
        n_cases=n,
        base_rate=round(base, 3),
        auc=None if a_v is None else round(a_v, 3),
        auc_ci90=None if ci is None else (round(ci[0], 3), round(ci[1], 3)),
        brier_raw=round(b_raw, 4),
        brier_loo_calibrated=round(b_loo, 4),
        brier_baseline=round(b_base, 4),
        brier_skill=round(skill, 4),
        platt_a=round(plat.a, 4),
        platt_b=round(plat.b, 4),
        grade=g,
        verdict_text=text,
        reliability=reliability_bins(loo, outs),
    )


def calibrated_probability(report: CalibrationReport, raw: float) -> float:
    return PlattMap(report.platt_a, report.platt_b)(raw)
