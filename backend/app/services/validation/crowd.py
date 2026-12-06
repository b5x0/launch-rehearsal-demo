"""Give every simulation a crowd of individual people.

MiroFish makes one agent per entity it extracts from the seed text. A short pitch names only a few
groups ("students", "staff"), so the crowd would be 3-6 agents. This module asks the model, with one
fixed and neutral prompt, for a roster of N individual people who could plausibly come across the
product (interested or not), and appends it to the seed. It describes who they are, never what they
think of the product. The same prompt is used for backtest cases, the documented simulations and live
pitches, so every result is produced the same way.

``CrowdPipeline`` wraps any ``Pipeline``. ``pin()`` keeps one roster for several runs, so a pre-mortem
fix is tested on the same people as the original idea.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from .schema import SimulationArtifacts

ROSTER_SYSTEM = (
    "You write realistic, diverse rosters of ordinary people for market research. You describe people, "
    "not opinions. Never say whether a person likes, wants, would buy or would reject the product. "
    "Return strict JSON."
)

ROSTER_TEMPLATE = """PRODUCT DESCRIPTION:
{idea}

Write a roster of exactly {n} different individual people who could plausibly come across this product in
real life. Include a realistic mix: likely buyers, people who already use an alternative, people who are
indifferent, and people with little money or time. Vary age, gender, occupation, city or country, budget
and current habits. Use plausible full names that fit each person's country.

Return JSON: {{"people": [{{"name": "...", "age": 0, "occupation": "...", "location": "...",
"situation": "one sentence on their daily life and current habits relevant to this kind of product",
"budget": "one short phrase on what they can spend"}}]}}
Do not mention the product's chances, and do not write any opinion about the product.
"""


def roster_markdown(people: List[Dict[str, Any]]) -> str:
    lines = ["", "", "## People in this market", "",
             "The following individual people live and work in the market where this product would launch."]
    for p in people:
        lines.append(
            f"- {p.get('name')}, {p.get('age')}, {p.get('occupation')} in {p.get('location')}. "
            f"{p.get('situation', '').strip()} Budget: {p.get('budget', '').strip()}."
        )
    return "\n".join(lines) + "\n"


class CrowdRoster:
    def __init__(self, llm_client: Optional[Any] = None, size: int = 20):
        self._llm = llm_client
        self.size = size
        self.last_prompt: Optional[List[Dict[str, str]]] = None

    @property
    def llm(self):
        if self._llm is None:
            from ...utils.llm_client import LLMClient

            self._llm = LLMClient()
        return self._llm

    def build(self, idea_text: str) -> List[Dict[str, Any]]:
        messages = [
            {"role": "system", "content": ROSTER_SYSTEM},
            {"role": "user", "content": ROSTER_TEMPLATE.format(idea=idea_text[:3000], n=self.size)},
        ]
        self.last_prompt = messages
        data = self.llm.chat_json(messages=messages, temperature=0.4, max_tokens=6000, max_attempts=2)
        people = [p for p in (data.get("people") or []) if isinstance(p, dict) and p.get("name")]
        if len(people) < max(3, self.size // 2):
            raise ValueError(f"roster too small ({len(people)} people)")
        return people[: self.size]


class CrowdPipeline:
    """Pipeline wrapper that appends a roster of individuals to every seed."""

    def __init__(self, inner: Any, roster: CrowdRoster):
        self.inner = inner
        self.roster = roster
        self._pinned: Optional[List[Dict[str, Any]]] = None
        self.last_people: List[Dict[str, Any]] = []

    @contextmanager
    def pin(self, people: List[Dict[str, Any]]):
        prev, self._pinned = self._pinned, people
        try:
            yield
        finally:
            self._pinned = prev

    def simulate(self, title: str, idea_text: str, requirement: str) -> SimulationArtifacts:
        people = self._pinned if self._pinned is not None else self.roster.build(idea_text)
        self.last_people = people
        if hasattr(self.inner, "interview_context"):
            self.inner.interview_context = idea_text  # agents are interviewed about the pitch, not the roster
        art = self.inner.simulate(title, idea_text + roster_markdown(people), requirement)
        art.extra["roster"] = people
        art.extra["roster_hash"] = hashlib.sha256(json.dumps(people, sort_keys=True).encode()).hexdigest()[:12]
        return art
