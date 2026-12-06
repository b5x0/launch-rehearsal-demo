"""Per-agent stance classification with verbatim-quote guarantees.

Every quote that leaves this module is an exact substring of something the agent
actually said (its interview answer or one of its own actions). LLM output is
only trusted for the stance; a quote it returns is accepted only if it can be
found verbatim in that agent's evidence, otherwise the deterministic fallback
is used for that agent.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .schema import SimulationArtifacts

TEXT_ACTIONS = ("CREATE_POST", "CREATE_COMMENT", "QUOTE_POST")
TEXT_KEYS = ("content", "text", "quote_content")
STANCES = ("would_sign_up", "would_not", "undecided")
MAX_QUOTE = 220

SYSTEM_PROMPT = (
    "You classify what individual people said about a product idea. Classify ONLY from each "
    "person's own words, never from what others say or from your own opinion. Use would_sign_up "
    "only for clear personal intent to sign up or buy; would_not for a clear personal refusal; "
    "undecided otherwise. For each person also give a quote copied character-for-character from "
    "that person's texts: one or two sentences, at most 220 characters, no edits, no ellipses. "
    'Return strict JSON: {"agents": [{"agent_id": 3, "stance": "would_sign_up|would_not|undecided", '
    '"quote": "..."}]}'
)

_LEAD = " \t\r\n*_#>\"'`-"


def _action_text(a: Dict[str, Any]) -> Optional[str]:
    args = a.get("action_args") or {}
    for k in TEXT_KEYS:
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return None


def _aid(x: Any) -> Optional[int]:
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def agent_evidence(artifacts: SimulationArtifacts, include_initial: bool = False,
                   names: Optional[Dict[int, str]] = None) -> Dict[int, dict]:
    """Per-agent evidence, interview text first. Includes agents with no text."""
    ev: Dict[int, dict] = {}
    found: Dict[int, str] = {}

    def entry(aid: int) -> dict:
        return ev.setdefault(aid, {"agent_id": aid, "name": "", "texts": []})

    for a in artifacts.actions or []:
        aid = _aid(a.get("agent_id"))
        if aid is None:
            continue
        entry(aid)
        if a.get("agent_name") and aid not in found:
            found[aid] = str(a["agent_name"])
    for key, r in (artifacts.interviews or {}).items():
        if not isinstance(r, dict):
            continue
        aid = _aid(r.get("agent_id", key))
        if aid is None:
            continue
        e = entry(aid)
        resp = r.get("response")
        if isinstance(resp, str) and resp.strip():
            e["texts"].append({"source": "interview", "text": resp.strip(),
                               "action_type": None, "round_num": None})
        if r.get("agent_name") and aid not in found:
            found[aid] = str(r["agent_name"])
    for a in artifacts.actions or []:
        aid = _aid(a.get("agent_id"))
        if aid is None or a.get("action_type") not in TEXT_ACTIONS or a.get("success") is False:
            continue
        rnd = a.get("round_num")
        if rnd == 0 and not include_initial:
            continue
        t = _action_text(a)
        if t:
            ev[aid]["texts"].append({"source": "action", "text": t.strip(),
                                     "action_type": a.get("action_type"), "round_num": rnd})
    for aid, e in ev.items():
        e["name"] = (names or {}).get(aid) or found.get(aid) or f"Agent {aid}"
    return ev


def _cap(text: str, limit: int = MAX_QUOTE) -> str:
    if len(text) <= limit:
        return text
    if text[limit].isspace():
        return text[:limit].rstrip()
    cut = text[:limit]
    i = max(cut.rfind(" "), cut.rfind("\n"), cut.rfind("\t"))
    return (cut[:i] if i > 0 else cut).rstrip()


_VERDICT_ONLY = re.compile(r"^[\s*_#>\"'`]*(yes|no|not sure|maybe|unsure)[\s*_.!?,:;\"'`-]*$", re.I)


def first_sentence(text: str) -> str:
    """First sentence (cut at . ! ?), at most 220 chars; always a substring of ``text``.

    If the first sentence is only a verdict word ("**No.**") the next sentence is included.
    """
    text = text.strip()
    ends = [m.end() for m in re.finditer(r"[.!?]+[*_\"')\]]*(?=\s|$)", text)]
    end = ends[0] if ends else len(text)
    if _VERDICT_ONLY.match(text[:end]) and len(ends) > 1:
        end = ends[1]
    elif _VERDICT_ONLY.match(text[:end]) and end < len(text):
        end = len(text)
    return _cap(text[:end].strip())


def fallback_stance(interview_text: Optional[str]) -> str:
    if not interview_text:
        return "undecided"
    s = interview_text.lstrip(_LEAD).lower()
    if re.match(r"(not sure|maybe|unsure)\b", s):
        return "undecided"
    if re.match(r"yes\b", s):
        return "would_sign_up"
    if re.match(r"no\b", s):
        return "would_not"
    return "undecided"


def _fallback(e: dict) -> dict:
    texts = e["texts"]
    first = texts[0]
    interview = first["text"] if first["source"] == "interview" else None
    return {"agent_id": e["agent_id"], "name": e["name"], "stance": fallback_stance(interview),
            "quote": first_sentence(first["text"]), "quote_source": first["source"],
            "method": "fallback"}


class _LLMMixin:
    _llm: Any = None

    @property
    def llm(self):
        if self._llm is None:
            from ...utils.llm_client import LLMClient

            self._llm = LLMClient()
        return self._llm


class PerAgentClassifier(_LLMMixin):
    def __init__(self, llm_client: Optional[Any] = None, batch_size: int = 10):
        self._llm = llm_client
        self.batch_size = max(1, batch_size)
        self.prompt_log: List[dict] = []

    def classify(self, idea_text: str, artifacts: SimulationArtifacts,
                 names: Optional[Dict[int, str]] = None) -> List[dict]:
        ev = agent_evidence(artifacts, names=names)
        out: Dict[int, dict] = {}
        with_ev = []
        for aid, e in sorted(ev.items()):
            if e["texts"]:
                with_ev.append(e)
            else:
                out[aid] = {"agent_id": aid, "name": e["name"], "stance": "undecided",
                            "quote": None, "quote_source": None, "method": "no_evidence"}
        for i in range(0, len(with_ev), self.batch_size):
            batch = with_ev[i:i + self.batch_size]
            returned = self._call(idea_text, batch)
            for e in batch:
                out[e["agent_id"]] = self._accept(e, returned.get(e["agent_id"])) or _fallback(e)
        return [out[k] for k in sorted(out)]

    def _call(self, idea_text: str, batch: List[dict]) -> Dict[int, dict]:
        blocks = []
        for e in batch:
            lines = [f"### agent_id {e['agent_id']} ({e['name']})"]
            for j, t in enumerate(e["texts"], 1):
                label = ("INTERVIEW ANSWER" if t["source"] == "interview"
                         else f"{t['action_type']} (round {t['round_num']})")
                lines.append(f"[text {j}: {label}]\n{t['text']}")
            blocks.append("\n".join(lines))
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"PRODUCT IDEA:\n{idea_text[:3000]}\n\nPEOPLE:\n\n"
                                                + "\n\n".join(blocks)}]
        log: Dict[str, Any] = {"messages": messages}
        self.prompt_log.append(log)
        try:
            data = self.llm.chat_json(messages=messages, temperature=0, max_attempts=2)
            log["response"] = data
            res = {}
            for r in (data or {}).get("agents") or []:
                aid = _aid(r.get("agent_id")) if isinstance(r, dict) else None
                if aid is not None:
                    res[aid] = r
            return res
        except Exception as ex:  # any failure -> fallback for the whole batch
            log["error"] = f"{type(ex).__name__}: {ex}"[:300]
            return {}

    @staticmethod
    def _accept(e: dict, r: Optional[dict]) -> Optional[dict]:
        if not r or r.get("stance") not in STANCES:
            return None
        q = r.get("quote")
        if not isinstance(q, str) or not q or len(q) > MAX_QUOTE:
            return None
        for t in e["texts"]:  # interview first
            if q in t["text"]:
                return {"agent_id": e["agent_id"], "name": e["name"], "stance": r["stance"],
                        "quote": q, "quote_source": t["source"], "method": "llm"}
        return None


def pick_objections(idea_text: str, per_agent: List[dict], llm_client: Optional[Any],
                    k: int = 3, prompt_log: Optional[List[dict]] = None) -> List[dict]:
    cands = [p for p in per_agent if p.get("stance") == "would_not" and p.get("quote")]
    chosen: Optional[List[int]] = None
    if len(cands) > k and llm_client is not None:
        listing = "\n".join(f"{i}: {c['quote']}" for i, c in enumerate(cands))
        messages = [
            {"role": "system", "content": "You select customer objections to a product idea. Pick "
             f"the {k} most informative objections that are DISTINCT from each other (different "
             'underlying reasons). Return strict JSON: {"indices": [0, 4, 7]}'},
            {"role": "user", "content": f"PRODUCT IDEA:\n{idea_text[:3000]}\n\nCANDIDATES:\n{listing}"},
        ]
        log: Dict[str, Any] = {"messages": messages}
        if prompt_log is not None:
            prompt_log.append(log)
        try:
            data = llm_client.chat_json(messages=messages, temperature=0, max_attempts=2)
            log["response"] = data
            valid: List[int] = []
            for i in (data or {}).get("indices") or []:
                if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(cands) and i not in valid:
                    valid.append(i)
            chosen = valid[:k] or None
        except Exception as ex:
            log["error"] = f"{type(ex).__name__}: {ex}"[:300]
    if chosen is None:
        order = sorted(range(len(cands)), key=lambda i: -len(cands[i]["quote"]))  # stable
        chosen = order[:k]
    return [{"quote": cands[i]["quote"], "agent": cands[i]["name"], "agent_id": cands[i]["agent_id"]}
            for i in chosen]


def assert_quotes_verbatim(per_agent: List[dict], artifacts: SimulationArtifacts,
                           objections: Optional[List[dict]] = None, include_initial: bool = False) -> None:
    """Raise AssertionError if any quote is not an exact substring of that agent's raw words.

    Round-0 "initial posts" are written by MiroFish's config generator, not by the agent, so they do not
    count as the agent's words unless include_initial is True.
    """
    raw: Dict[int, List[str]] = {}
    for key, r in (artifacts.interviews or {}).items():
        if isinstance(r, dict) and isinstance(r.get("response"), str):
            aid = _aid(r.get("agent_id", key))
            if aid is not None:
                raw.setdefault(aid, []).append(r["response"])
    for a in artifacts.actions or []:
        aid = _aid(a.get("agent_id"))
        if aid is None:
            continue
        if not include_initial and _round(a) == 0:
            continue
        args = a.get("action_args") or {}
        raw.setdefault(aid, []).extend(args[k] for k in TEXT_KEYS if isinstance(args.get(k), str))

    def check(aid: Any, name: Any, quote: Any) -> None:
        if quote is None:
            return
        if not isinstance(quote, str) or not any(quote in t for t in raw.get(_aid(aid), [])):
            raise AssertionError(f"Quote for agent {aid} ({name}) is not verbatim: {str(quote)[:80]!r}")

    for p in per_agent:
        check(p.get("agent_id"), p.get("name"), p.get("quote"))
    for o in objections or []:
        check(o.get("agent_id"), o.get("agent"), o.get("quote"))


def _round(a: Dict[str, Any]) -> Optional[int]:
    try:
        return int(a.get("round_num"))
    except (TypeError, ValueError):
        return None


def summarize(per_agent: List[dict]) -> dict:
    counts = {s: 0 for s in STANCES}
    for p in per_agent:
        if p.get("stance") in counts:
            counts[p["stance"]] += 1
    total = len(per_agent)
    return {**counts, "total": total,
            "share_sign_up": counts["would_sign_up"] / total if total else 0.0}
