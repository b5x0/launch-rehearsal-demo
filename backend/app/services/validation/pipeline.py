"""How the validation features drive a full MiroFish run.

``Pipeline`` is the seam: backtest and pre-mortem only call ``simulate``. The
real implementation (``HttpPipeline``) talks to a running MiroFish backend over
its own REST API, so nothing in the core engine had to change. Tests plug in a
fake.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Protocol

from .schema import SimulationArtifacts

# Asked once to every agent after the rounds, identical for every run except for the product description,
# which is restated because agents remember their persona and the posts they saw, not the seed document.
INTERVIEW_TEMPLATE = (
    "Here is a product that could launch soon, described exactly as its founders describe it:\n\n"
    "\"\"\"\n{pitch}\n\"\"\"\n\n"
    "If it launched today, would you personally sign up for it or buy it? Start your answer with Yes, No "
    "or Not sure, then explain in two to four sentences in your own words, including what it would cost "
    "you and what you use today instead."
)


def interview_prompt(pitch: str) -> str:
    return INTERVIEW_TEMPLATE.format(pitch=pitch.strip()[:2500])


class Pipeline(Protocol):
    def simulate(self, title: str, idea_text: str, requirement: str) -> SimulationArtifacts: ...


class PipelineError(RuntimeError):
    pass


class HttpPipeline:
    """Upload idea -> ontology -> graph -> prepare -> run -> report, via REST."""

    def __init__(
        self,
        base_url: str = "http://localhost:5001",
        max_rounds: int = 6,
        poll_seconds: float = 3.0,
        step_timeout: float = 1800.0,
        http: Optional[Any] = None,
        language: str = "en",
        interview: bool = True,
        interview_platform: str = "reddit",
    ):
        self.base = base_url.rstrip("/")
        self.max_rounds = max_rounds
        self.poll = poll_seconds
        self.timeout = step_timeout
        if http is None:
            import httpx

            # MiroFish picks the output language from Accept-Language (exact match, default "zh").
            http = httpx.Client(timeout=120.0, headers={"Accept-Language": language})
        self.http = http
        self.last_ids: Dict[str, Any] = {}
        self.interview = interview
        self.interview_platform = interview_platform
        # Set by CrowdPipeline to the pitch without the roster; defaults to the seed text.
        self.interview_context: Optional[str] = None

    # -- helpers ----------------------------------------------------------
    def _check(self, resp) -> Dict[str, Any]:
        resp.raise_for_status()
        body = resp.json()
        if not body.get("success", False):
            raise PipelineError(body.get("error", "unknown error"))
        return body.get("data") or {}

    def _wait(self, fn, done, failed=("failed",), what="task") -> Dict[str, Any]:
        start = time.monotonic()
        while True:
            data = fn()
            status = str(data.get("status") or data.get("runner_status") or "")
            if status in done:
                return data
            if status in failed:
                raise PipelineError(f"{what} failed: {data.get('error') or data.get('message')}")
            if time.monotonic() - start > self.timeout:
                raise PipelineError(f"{what} timed out")
            time.sleep(self.poll)

    # -- main -------------------------------------------------------------
    def simulate(self, title: str, idea_text: str, requirement: str) -> SimulationArtifacts:
        self.last_ids = {"stage": "ontology"}
        files = {"files": (f"{title}.md", idea_text.encode("utf-8"), "text/markdown")}
        form = {"simulation_requirement": requirement, "project_name": title}
        project_id = self._check(
            self.http.post(f"{self.base}/api/graph/ontology/generate", data=form, files=files)
        )["project_id"]

        self.last_ids.update(project_id=project_id, stage="graph_build")
        build = self._check(self.http.post(f"{self.base}/api/graph/build", json={"project_id": project_id}))
        task_id = build["task_id"]
        self._wait(
            lambda: self._check(self.http.get(f"{self.base}/api/graph/task/{task_id}")),
            done=("completed",), what="graph build",
        )
        proj = self._check(self.http.get(f"{self.base}/api/graph/project/{project_id}"))
        graph_id = proj.get("graph_id")

        sim = self._check(self.http.post(
            f"{self.base}/api/simulation/create", json={"project_id": project_id, "graph_id": graph_id}))
        sim_id = sim["simulation_id"]
        self.last_ids.update(graph_id=graph_id, simulation_id=sim_id, stage="prepare")

        prep = self._check(self.http.post(f"{self.base}/api/simulation/prepare", json={"simulation_id": sim_id}))
        if not prep.get("already_prepared"):
            self._wait(
                lambda: self._check(self.http.post(
                    f"{self.base}/api/simulation/prepare/status",
                    json={"task_id": prep["task_id"], "simulation_id": sim_id})),
                done=("completed", "ready"), what="simulation prepare",
            )

        self.last_ids["stage"] = "run"
        self._check(self.http.post(
            f"{self.base}/api/simulation/start",
            json={"simulation_id": sim_id, "platform": "parallel", "max_rounds": self.max_rounds}))
        # Upstream starts the OASIS process in "wait for commands" mode (kept alive for interviews), so the
        # runner only reports "completed" after the client sends close-env. Wait for both platforms to finish,
        # then close the environment, then wait for the terminal status.
        def run_state():
            d = self._check(self.http.get(f"{self.base}/api/simulation/{sim_id}/run-status"))
            st = str(d.get("runner_status") or "")
            platforms_done = d.get("twitter_completed") and d.get("reddit_completed")
            if st not in ("completed", "stopped", "failed") and platforms_done:
                d = dict(d, status="platforms_done")
            return d

        state = self._wait(run_state, done=("completed", "stopped", "platforms_done"),
                           failed=("failed",), what="simulation run")
        interviews: Dict[str, Dict[str, Any]] = {}
        if state.get("status") == "platforms_done":
            if self.interview:
                self.last_ids["stage"] = "interview"
                interviews = self._interview_all(sim_id, self.interview_context or idea_text)
            self._check(self.http.post(f"{self.base}/api/simulation/close-env",
                                       json={"simulation_id": sim_id, "timeout": 60}))
            self._wait(
                lambda: self._check(self.http.get(f"{self.base}/api/simulation/{sim_id}/run-status")),
                done=("completed", "stopped"), failed=("failed",), what="simulation shutdown",
            )

        actions: List[Dict[str, Any]] = []
        offset = 0
        while True:
            page = self._check(self.http.get(
                f"{self.base}/api/simulation/{sim_id}/actions", params={"limit": 500, "offset": offset}))
            got = page.get("actions", [])
            actions.extend(got)
            if len(got) < 500:
                break
            offset += 500

        agent_names: Dict[str, str] = {}
        try:
            prof = self._check(self.http.get(f"{self.base}/api/simulation/{sim_id}/profiles",
                                             params={"platform": self.interview_platform}))
            for p in prof.get("profiles") or []:
                if isinstance(p, dict) and p.get("user_id") is not None:
                    agent_names[str(p["user_id"])] = str(p.get("name") or "")
        except Exception as e:  # names are cosmetic; keep going
            self.last_ids["profiles_error"] = f"{type(e).__name__}: {e}"[:200]

        self.last_ids["stage"] = "report"
        rep = self._check(self.http.post(f"{self.base}/api/report/generate", json={"simulation_id": sim_id}))
        self._wait(
            lambda: self._check(self.http.post(
                f"{self.base}/api/report/generate/status",
                json={"task_id": rep.get("task_id"), "simulation_id": sim_id})),
            done=("completed",), what="report generation",
        )
        report = self._check(self.http.get(f"{self.base}/api/report/by-simulation/{sim_id}"))
        self.last_ids["stage"] = "done"
        return SimulationArtifacts(
            simulation_id=sim_id, actions=actions, report_markdown=report.get("markdown_content", ""),
            interviews=interviews, extra={"ids": dict(self.last_ids), "agent_names": agent_names})

    def _interview_all(self, sim_id: str, pitch: str) -> Dict[str, Dict[str, Any]]:
        """Ask every agent the interview question. Failures are logged in last_ids, never fatal."""
        try:
            resp = self.http.post(
                f"{self.base}/api/simulation/interview/all",
                json={"simulation_id": sim_id, "prompt": interview_prompt(pitch),
                      "platform": self.interview_platform, "timeout": 600},
                timeout=660.0,
            )
            data = self._check(resp)
        except Exception as e:  # keep the run; the extractor falls back to actions
            self.last_ids["interview_error"] = f"{type(e).__name__}: {e}"[:300]
            return {}
        results = ((data.get("result") or {}).get("results")) or {}
        out: Dict[str, Dict[str, Any]] = {}
        for _key, r in results.items():
            if not isinstance(r, dict) or r.get("agent_id") is None:
                continue
            out[str(r["agent_id"])] = {"agent_id": r["agent_id"], "response": str(r.get("response") or "")}
        self.last_ids["interviews"] = len(out)
        return out
