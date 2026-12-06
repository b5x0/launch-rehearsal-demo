import pytest

from app.services.validation.per_agent import (
    PerAgentClassifier, agent_evidence, assert_quotes_verbatim, first_sentence, pick_objections, summarize,
)
from app.services.validation.schema import SimulationArtifacts


class FakeLLM:
    def __init__(self, responses=None, exc=None):
        self.responses = list(responses or [])
        self.exc = exc
        self.calls = []

    def chat_json(self, messages, temperature=0.3, max_tokens=4096, max_attempts=1):
        self.calls.append(messages)
        if self.exc:
            raise self.exc
        return self.responses.pop(0)


def act(aid, name, text, rnd=2, typ="CREATE_POST", key="content"):
    return {"agent_id": aid, "agent_name": name, "action_type": typ, "round_num": rnd,
            "success": True, "action_args": {key: text}}


def arts(actions=(), interviews=None):
    return SimulationArtifacts(simulation_id="s", actions=list(actions),
                               interviews={str(k): {"agent_id": k, "response": v}
                                           for k, v in (interviews or {}).items()})


def base():
    return arts(
        [act(3, "Amira", "Seed post by config.", rnd=0), act(3, "Amira", "I like it. Maybe later."),
         act(4, "Bo", "Looks neat", typ="CREATE_COMMENT", key="text"),
         {"agent_id": 5, "agent_name": "Cy", "action_type": "LIKE_POST", "round_num": 1, "action_args": {}}],
        {3: "No. I already carry my own umbrella. It is fine.", 6: "Yes! Sounds great."},
    )


def test_evidence_interview_first_and_round0_excluded():
    ev = agent_evidence(base())
    assert [t["source"] for t in ev[3]["texts"]] == ["interview", "action"]
    assert ev[3]["texts"][1]["text"] == "I like it. Maybe later."
    assert ev[6]["name"] == "Agent 6" and ev[5]["texts"] == []
    assert len(agent_evidence(base(), include_initial=True)[3]["texts"]) == 3
    assert agent_evidence(base(), names={6: "Zed"})[6]["name"] == "Zed"


def test_llm_path_accepted():
    llm = FakeLLM([{"agents": [
        {"agent_id": 3, "stance": "would_not", "quote": "I already carry my own umbrella."},
        {"agent_id": 4, "stance": "undecided", "quote": "Looks neat"},
        {"agent_id": 6, "stance": "would_sign_up", "quote": "Sounds great."}]}])
    c = PerAgentClassifier(llm)
    res = c.classify("idea", base())
    by = {r["agent_id"]: r for r in res}
    assert [r["agent_id"] for r in res] == [3, 4, 5, 6]
    assert by[3]["method"] == "llm" and by[3]["quote_source"] == "interview"
    assert by[4]["quote_source"] == "action"
    assert by[5]["method"] == "no_evidence" and by[5]["quote"] is None
    assert len(c.prompt_log) == 1 and "response" in c.prompt_log[0]
    assert "Seed post by config." not in str(llm.calls)
    assert_quotes_verbatim(res, base())


def test_hallucinated_quote_and_invalid_stance_fall_back():
    llm = FakeLLM([{"agents": [
        {"agent_id": 3, "stance": "would_not", "quote": "I never carry an umbrella."},
        {"agent_id": 4, "stance": "maybe", "quote": "Looks neat"}]}])
    res = {r["agent_id"]: r for r in PerAgentClassifier(llm).classify("idea", base())}
    assert res[3]["method"] == "fallback" and res[3]["stance"] == "would_not"
    assert res[3]["quote"] == first_sentence("No. I already carry my own umbrella. It is fine.")
    assert res[4]["method"] == "fallback" and res[6]["method"] == "fallback"  # missing from response
    assert_quotes_verbatim(list(res.values()), base())


def test_llm_exception_all_fallback_and_logged():
    c = PerAgentClassifier(FakeLLM(exc=RuntimeError("boom")), batch_size=2)
    res = c.classify("idea", base())
    assert {r["method"] for r in res} == {"fallback", "no_evidence"}
    assert len(c.prompt_log) == 2 and "boom" in c.prompt_log[0]["error"]
    assert_quotes_verbatim(res, base())


@pytest.mark.parametrize("resp,stance", [
    ("Yes, absolutely.", "would_sign_up"), ("**No.** Too costly. I use X.", "would_not"),
    ("  **Not sure** really.", "undecided"), ("Maybe.", "undecided"), ("Unsure, honestly.", "undecided"),
    ("Nothing to say", "undecided"), ("November is far.", "undecided"),
])
def test_fallback_parsing(resp, stance):
    a = arts([act(1, "A", "x")], {1: resp})
    r = PerAgentClassifier(FakeLLM(exc=ValueError())).classify("i", a)[0]
    assert r["stance"] == stance
    assert_quotes_verbatim([r], a)


def test_fallback_quote_is_sentence_and_capped():
    r = first_sentence("**No.** Too costly for me! Other stuff.")
    assert r == "**No.** Too costly for me!"
    long = "word " * 100
    q = first_sentence(long)
    assert len(q) <= 220 and long.startswith(q) and not q.endswith(" ")


def test_fallback_uses_action_when_no_interview():
    a = arts([act(1, "A", "Cool idea. More text.")])
    r = PerAgentClassifier(FakeLLM(exc=ValueError())).classify("i", a)[0]
    assert (r["stance"], r["quote"], r["quote_source"]) == ("undecided", "Cool idea.", "action")


def _pa(n):
    return [{"agent_id": i, "name": f"N{i}", "stance": "would_not", "quote": "q" * (i + 1)} for i in range(n)]


def test_pick_objections():
    pa = _pa(6)
    assert [o["agent_id"] for o in pick_objections("i", pa, FakeLLM([{"indices": [1, 1, 9, "x", 4]}]), k=3)] == [1, 4]
    log = []
    out = pick_objections("i", pa, FakeLLM(exc=RuntimeError("x")), k=3, prompt_log=log)
    assert [o["agent_id"] for o in out] == [5, 4, 3] and "error" in log[0]
    assert [o["agent_id"] for o in pick_objections("i", pa, FakeLLM([{"indices": []}]), k=2)] == [5, 4]
    few = pick_objections("i", _pa(2), FakeLLM(), k=3)  # no call needed
    assert len(few) == 2 and out[0]["quote"] == "q" * 6


def test_assert_catches_fake_quote():
    a = base()
    bad = [{"agent_id": 3, "name": "Amira", "quote": "I love it"}]
    with pytest.raises(AssertionError, match="agent 3"):
        assert_quotes_verbatim(bad, a)
    with pytest.raises(AssertionError):
        assert_quotes_verbatim([], a, [{"agent_id": 4, "agent": "Bo", "quote": "Looks neat" + "!"}])
    assert_quotes_verbatim([{"agent_id": 4, "name": "Bo", "quote": None}], a)
    # Round-0 initial posts are written by the config generator, not the agent: rejected by default.
    with pytest.raises(AssertionError):
        assert_quotes_verbatim([{"agent_id": 3, "name": "Amira", "quote": "Seed post by config."}], a)
    assert_quotes_verbatim([{"agent_id": 3, "name": "Amira", "quote": "Seed post by config."}], a,
                           include_initial=True)


FIXTURES = [
    arts([act(1, "A", "Hello there. Bye.")], {1: "  **Yes** — I'd pay $5/mo! Really."}),
    arts([act(i, f"P{i}", f"Post number {i}? Sure!", typ="QUOTE_POST", key="quote_content") for i in range(1, 15)],
         {i: ("No way. " + "long " * 80) for i in range(1, 15, 2)}),
    arts([act(2, "B", "é “quoted” text… no end")], {2: "Not sure\nbut maybe"}),
    arts([], {7: "..."}),
]


@pytest.mark.parametrize("a", FIXTURES)
def test_every_quote_is_verbatim(a):
    for llm in (FakeLLM(exc=RuntimeError()), FakeLLM([{"agents": []}] * 3)):
        c = PerAgentClassifier(llm, batch_size=4)
        res = c.classify("idea", a)
        obj = pick_objections("idea", res, FakeLLM([{"indices": [0, 1, 2]}]), k=3)
        assert_quotes_verbatim(res, a, obj)
        s = summarize(res)
        assert s["total"] == len(res) and 0 <= s["share_sign_up"] <= 1


def test_summarize():
    s = summarize([{"stance": "would_sign_up"}, {"stance": "would_not"}, {"stance": "undecided"}, {"stance": "would_not"}])
    assert (s["would_not"], s["total"], s["share_sign_up"]) == (2, 4, 0.25)
    assert summarize([])["share_sign_up"] == 0
