import math
import random

import pytest

from app.services.validation import calibration as cal
from app.services.validation.backtest import BacktestRunner, load_cases, trust_summary, report_from_profile
from app.services.validation.extractor import VerdictExtractor, herd_index
from app.services.validation.pipeline import HttpPipeline
from app.services.validation.premortem import (
    PreMortem, is_material_change, parse_failure_modes,
)
from app.services.validation.schema import HistoricalCase, SimulationArtifacts, Verdict
from app.services.validation.store import JsonStore


# ---------- calibration ----------

def _pairs(n_each, win_lo, win_hi, lose_lo, lose_hi, seed=1):
    r = random.Random(seed)
    return ([(r.uniform(win_lo, win_hi), 1) for _ in range(n_each)]
            + [(r.uniform(lose_lo, lose_hi), 0) for _ in range(n_each)])


def test_auc_perfect_and_inverted():
    assert cal.auc([0.9, 0.8, 0.2, 0.1], [1, 1, 0, 0]) == 1.0
    assert cal.auc([0.1, 0.2, 0.8, 0.9], [1, 1, 0, 0]) == 0.0
    assert cal.auc([0.5, 0.5], [1, 0]) == 0.5
    assert cal.auc([0.5, 0.6], [1, 1]) is None


def test_informative_signal_gets_good_grade():
    rep = cal.analyse(_pairs(10, 0.6, 0.95, 0.05, 0.4))
    assert rep.auc == 1.0
    assert rep.grade in ("A", "B")
    assert rep.brier_skill > 0.1
    assert rep.usable


def test_uninformative_signal_is_not_trusted():
    # scores unrelated to outcome
    r = random.Random(3)
    pairs = [(r.uniform(0.05, 0.95), r.randint(0, 1)) for _ in range(30)]
    rep = cal.analyse(pairs)
    assert rep.grade in ("C", "D")
    # and must not claim skill over the base-rate baseline
    assert rep.brier_skill < 0.1


def test_too_few_cases_is_grade_f():
    rep = cal.analyse([(0.9, 1), (0.1, 0), (0.8, 1)])
    assert rep.grade == "F" and not rep.usable


def test_platt_shrinks_to_base_rate_without_signal():
    pairs = [(0.5, 1), (0.5, 0)] * 6
    m = cal.PlattMap.fit(pairs)
    assert abs(m(0.9) - 0.5) < 0.1 and abs(m(0.1) - 0.5) < 0.1


def test_calibrated_probability_is_monotone_when_signal_positive():
    rep = cal.analyse(_pairs(10, 0.6, 0.95, 0.05, 0.4))
    assert cal.calibrated_probability(rep, 0.9) > cal.calibrated_probability(rep, 0.2)


def test_loo_probs_never_use_own_label():
    pairs = _pairs(6, 0.6, 0.9, 0.1, 0.4)
    loo = cal.loo_calibrated_probs(pairs)
    assert len(loo) == len(pairs) and all(0 < p < 1 for p in loo)


# ---------- extractor ----------

def test_herd_index_detects_concentration():
    spread = [{"action_type": "LIKE_POST", "action_args": {"post_id": i % 20}} for i in range(60)]
    herd = [{"action_type": "LIKE_POST", "action_args": {"post_id": 0 if i < 55 else i}} for i in range(60)]
    assert herd_index(herd) > 0.8
    assert herd_index(spread) < 0.3
    assert herd_index([]) == 0.0


class FakeLLM:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def chat_json(self, messages, **kw):
        self.calls.append(messages)
        r = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(r, Exception):
            raise r
        return r


def test_extractor_clamps_and_parses():
    llm = FakeLLM({"adoption_score": 1.7, "purchase_intent": "x", "top_objections": ["price"] * 9,
                   "top_motivations": ["a"], "rationale": "r"})
    art = SimulationArtifacts("s1", actions=[
        {"action_type": "CREATE_POST", "agent_name": "A", "action_args": {"content": "too pricey"}}],
        report_markdown="rep")
    v = VerdictExtractor(llm).extract("idea", art)
    assert v.adoption_score == 1.0 and v.purchase_intent == 0.0
    assert len(v.top_objections) == 5
    assert "too pricey" in llm.calls[0][1]["content"]


# ---------- backtest ----------

class FakePipeline:
    def __init__(self, fail_ids=()):
        self.fail_ids, self.calls = set(fail_ids), []

    def simulate(self, title, idea_text, requirement):
        self.calls.append(title)
        if any(f in title for f in self.fail_ids):
            raise RuntimeError("boom")
        return SimulationArtifacts(simulation_id=f"sim-{title}", actions=[], report_markdown=idea_text)


class ScoreByText:
    """Pretend extractor: success pitches contain 'WIN' -> high score."""

    def extract(self, idea, art):
        return Verdict(adoption_score=0.8 if "WIN" in idea else 0.2, top_objections=["price"])


def _cases(n=12):
    return [HistoricalCase(f"c{i}", f"Case {i}", "WIN pitch" if i % 2 == 0 else "LOSE pitch", int(i % 2 == 0))
            for i in range(n)]


def test_bundled_dataset_is_clean():
    cases = load_cases()
    assert len(cases) >= 10
    assert 0.3 < sum(c.outcome for c in cases) / len(cases) < 0.7  # balanced
    leak = ("failed", "shut down", "bankrupt", "collapsed", "discontinued", "billion")
    for c in cases:
        assert not any(w in c.seed_text.lower() for w in leak), c.case_id
        assert c.name.split(" (")[0].lower() not in c.seed_text.lower(), f"name leaks in {c.case_id}"


def test_backtest_runs_uses_opaque_titles_and_grades(tmp_path):
    pipe = FakePipeline()
    runner = BacktestRunner(pipe, ScoreByText(), JsonStore(str(tmp_path)), fingerprint={"model": "m"})
    profile = runner.run(_cases())
    assert profile["report"]["grade"] in ("A", "B")
    assert all(t.startswith("backtest-c") for t in pipe.calls)
    assert not any("Case" in t for t in pipe.calls)


def test_backtest_survives_failed_case_and_caches(tmp_path):
    store = JsonStore(str(tmp_path))
    pipe = FakePipeline(fail_ids=["c3"])
    runner = BacktestRunner(pipe, ScoreByText(), store, fingerprint={"model": "m"})
    profile = runner.run(_cases())
    assert profile["failed_cases"] == ["c3"]
    assert profile["report"]["n_cases"] == 11
    first = len(pipe.calls)
    runner.run(_cases())  # second run: only the failed case is retried
    assert len(pipe.calls) - first == 1


def test_cache_invalidated_by_fingerprint_change(tmp_path):
    store = JsonStore(str(tmp_path))
    p1 = FakePipeline()
    BacktestRunner(p1, ScoreByText(), store, {"model": "a"}).run(_cases(4))
    p2 = FakePipeline()
    BacktestRunner(p2, ScoreByText(), store, {"model": "b"}).run(_cases(4))
    assert len(p2.calls) == 4


def test_trust_summary_flags_stale_and_missing(tmp_path):
    runner = BacktestRunner(FakePipeline(), ScoreByText(), JsonStore(str(tmp_path)), {"model": "m"})
    profile = runner.run(_cases())
    ok = trust_summary(profile, {"model": "m"}, 0.8)
    assert ok["calibrated_probability"] is not None and not ok["stale"]
    stale = trust_summary(profile, {"model": "other"}, 0.8)
    assert stale["stale"] and stale["calibrated_probability"] is None
    assert trust_summary(None, {}, 0.5)["grade"] == "unrated"


def test_uninformative_backtest_says_do_not_trust(tmp_path):
    class Noise:
        def __init__(self): self.r = random.Random(5)
        def extract(self, idea, art): return Verdict(adoption_score=self.r.uniform(0.1, 0.9))

    runner = BacktestRunner(FakePipeline(), Noise(), JsonStore(str(tmp_path)), {"model": "m"})
    prof = runner.run(_cases(20))
    assert report_from_profile(prof).grade in ("C", "D")
    t = trust_summary(prof, {"model": "m"}, 0.9)
    assert t["grade"] in ("C", "D")


# ---------- pre-mortem ----------

MODES = {"failure_modes": [
    {"title": "Nobody switches", "lens": "do_nothing", "why": "w", "evidence": "none", "severity": 5,
     "likelihood": 4, "cheapest_test": "landing page"},
    {"title": "Too pricey", "lens": "economics", "why": "w", "evidence": "x", "severity": 3,
     "likelihood": 3, "cheapest_test": "price test"},
    {"title": "bad", "severity": "high"},
    {"lens": "incumbent"},
]}

ORIG = "A subscription box for left-handed gardeners with monthly tools and seeds delivered. " * 3


def _fixes(*items):
    return {"candidates": [
        {"label": l, "change_type": "pricing", "what_changed": "c", "addresses": ["Too pricey"], "revised_idea": t}
        for l, t in items]}


class IdeaScorer:
    """Score depends on keywords in the idea text."""

    def __init__(self, table): self.table = table

    def extract(self, idea, art):
        for k, v in self.table.items():
            if k in idea:
                return Verdict(adoption_score=v, top_objections=["price"])
        return Verdict(adoption_score=0.3, top_objections=["price"])


def test_parse_and_rank_failure_modes():
    modes = parse_failure_modes(MODES)
    assert [m.title for m in modes][0] == "Nobody switches"
    assert len(modes) == 3  # malformed entry with no title dropped, 'bad' kept with default scores
    assert modes[-1].severity == 3  # non-numeric -> default


def test_material_change_rejects_cosmetic_edits():
    assert not is_material_change(ORIG, ORIG + " Our solution fixes the price problem.")
    assert not is_material_change(ORIG, "")
    assert is_material_change(ORIG, "A free app that matches left-handed gardeners with local tool swaps and workshops.")


def _pm(llm, scorer, calibration=None, **kw):
    return PreMortem(llm, FakePipeline(), scorer, calibration=calibration, **kw)


GOOD_CAL = cal.analyse(_pairs(10, 0.6, 0.95, 0.05, 0.4))


def test_premortem_adopts_real_improvement():
    new = "A free marketplace app where left-handed gardeners swap and rent specialised tools locally. ZZZ"
    llm = FakeLLM(MODES, _fixes(("swap", new)), MODES, _fixes(("again", "A different thing entirely about boats. QQQ")))
    pm = _pm(llm, IdeaScorer({"ZZZ": 0.9, "QQQ": 0.3}), GOOD_CAL, max_iterations=2)
    res = pm.run(ORIG)
    assert res.final_idea == new
    assert res.final_probability - res.baseline_probability > pm.margin
    assert res.iterations[0].outcome == "improved"
    assert res.iterations[-1].outcome in ("inconclusive", "worse")
    assert len(res.kill_tests) >= 2


def test_premortem_reports_inconclusive_instead_of_flattering():
    new = "A totally different pitch about community tool libraries for gardeners with membership. YYY"
    llm = FakeLLM(MODES, _fixes(("meh", new)))
    pm = _pm(llm, IdeaScorer({"YYY": 0.31}), GOOD_CAL, max_iterations=2)
    res = pm.run(ORIG)
    assert res.final_idea == ORIG
    assert res.iterations[0].outcome == "inconclusive"
    assert "No tested change" in res.summary


def test_premortem_drops_cosmetic_fixes_without_simulating():
    llm = FakeLLM(MODES, _fixes(("cosmetic", ORIG + " Price is no longer a concern.")))
    pipe = FakePipeline()
    pm = PreMortem(llm, pipe, IdeaScorer({}), calibration=GOOD_CAL, max_iterations=1)
    res = pm.run(ORIG)
    assert res.iterations[0].candidates == []
    assert len(pipe.calls) == 1  # baseline only


def test_uncalibrated_engine_needs_bigger_win_and_says_so():
    pm = _pm(FakeLLM(MODES, _fixes()), IdeaScorer({}), calibration=None)
    assert pm.margin >= 0.12
    res = pm.run(ORIG)
    assert "directional" in res.summary


def test_candidate_error_does_not_crash_loop():
    new = "A free marketplace app where left-handed gardeners swap and rent specialised tools locally. ZZZ"
    llm = FakeLLM(MODES, _fixes(("swap", new)))

    class Flaky(FakePipeline):
        def simulate(self, title, idea_text, requirement):
            if "premortem-r" in title:
                raise RuntimeError("down")
            return super().simulate(title, idea_text, requirement)

    pm = PreMortem(llm, Flaky(), IdeaScorer({}), calibration=GOOD_CAL, max_iterations=1)
    res = pm.run(ORIG)
    assert res.iterations[0].candidates[0].error
    assert res.final_idea == ORIG


# ---------- store / pipeline ----------

def test_store_rejects_path_traversal(tmp_path):
    s = JsonStore(str(tmp_path))
    with pytest.raises(ValueError):
        s.save("../evil", {})
    s.save("ok-1", {"a": 1})
    assert s.load("ok-1") == {"a": 1} and s.load("missing") is None


class _Resp:
    def __init__(self, data): self._d = data
    def raise_for_status(self): pass
    def json(self): return {"success": True, "data": self._d}


class FakeHttp:
    def __init__(self):
        self.log = []

    def post(self, url, **kw):
        self.log.append(("POST", url))
        if url.endswith("/ontology/generate"): return _Resp({"project_id": "p1"})
        if url.endswith("/graph/build"): return _Resp({"task_id": "t1"})
        if url.endswith("/simulation/create"): return _Resp({"simulation_id": "s1"})
        if url.endswith("/simulation/prepare"): return _Resp({"already_prepared": True})
        if url.endswith("/simulation/start"): return _Resp({})
        if url.endswith("/report/generate"): return _Resp({"task_id": "r1"})
        if url.endswith("/report/generate/status"): return _Resp({"status": "completed"})
        raise AssertionError(url)

    def get(self, url, params=None, **kw):
        self.log.append(("GET", url))
        if "/graph/task/" in url: return _Resp({"status": "completed"})
        if "/graph/project/" in url: return _Resp({"graph_id": "g1"})
        if url.endswith("/run-status"): return _Resp({"runner_status": "completed"})
        if url.endswith("/actions"): return _Resp({"actions": [{"action_type": "CREATE_POST"}]})
        if "/report/by-simulation/" in url: return _Resp({"markdown_content": "# R"})
        raise AssertionError(url)


def test_http_pipeline_walks_full_flow():
    http = FakeHttp()
    art = HttpPipeline("http://x", poll_seconds=0, http=http).simulate("t", "idea", "req")
    assert art.simulation_id == "s1" and art.report_markdown == "# R" and len(art.actions) == 1
    order = [u.split("/api/")[1] for _, u in http.log]
    assert order.index("graph/ontology/generate") < order.index("graph/build") < order.index("simulation/start")
    assert order.index("simulation/start") < order.index("report/generate")
