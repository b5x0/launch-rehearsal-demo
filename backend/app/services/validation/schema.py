"""Data types shared by the validation package (backtest + pre-mortem)."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


@dataclass
class HistoricalCase:
    """A past launch with a known outcome.

    ``seed_text`` must describe the idea as it looked BEFORE launch. It must
    not leak the outcome (no "failed", "shut down", "billion users"), otherwise
    the backtest measures hindsight and not prediction.
    """

    case_id: str
    name: str
    seed_text: str
    outcome: int  # 1 = succeeded in its market, 0 = failed to find a market
    outcome_note: str = ""
    category: str = ""

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "HistoricalCase":
        return cls(
            case_id=d["case_id"],
            name=d["name"],
            seed_text=d["seed_text"],
            outcome=int(d["outcome"]),
            outcome_note=d.get("outcome_note", ""),
            category=d.get("category", ""),
        )


@dataclass
class SimulationArtifacts:
    """What the pipeline hands back after one simulation run."""

    simulation_id: str
    actions: List[Dict[str, Any]] = field(default_factory=list)
    report_markdown: str = ""
    # agent_id (str) -> {"agent_id", "agent_name", "response"}: answers to one neutral interview question
    interviews: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    extra: Dict[str, Any] = field(default_factory=dict)  # roster, timings, ids


@dataclass
class Verdict:
    """Structured read-out of one simulation."""

    adoption_score: float  # raw 0..1, model/simulation opinion of adoption odds
    purchase_intent: float = 0.0  # 0..1 share of agents showing willingness to pay
    top_objections: List[str] = field(default_factory=list)
    top_motivations: List[str] = field(default_factory=list)
    herd_index: float = 0.0  # 0..1, engagement concentration (higher = more herding)
    n_actions: int = 0
    rationale: str = ""
    # crowd details for display: per_agent stances, verbatim objections, counts, analyst score
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Verdict":
        return cls(
            adoption_score=float(d["adoption_score"]),
            purchase_intent=float(d.get("purchase_intent", 0.0)),
            top_objections=list(d.get("top_objections", [])),
            top_motivations=list(d.get("top_motivations", [])),
            herd_index=float(d.get("herd_index", 0.0)),
            n_actions=int(d.get("n_actions", 0)),
            details=dict(d.get("details") or {}),
            rationale=d.get("rationale", ""),
        )


@dataclass
class CaseResult:
    case_id: str
    name: str
    outcome: int
    raw_score: float
    herd_index: float = 0.0
    simulation_id: str = ""
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CaseResult":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})
