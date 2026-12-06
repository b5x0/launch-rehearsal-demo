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
    ):
        self.base = base_url.rstrip("/")
        self.max_rounds = max_rounds
        self.poll = poll_seconds
        self.timeout = step_timeout
        if http is None:
            import httpx

            http = httpx.Client(timeout=120.0)
        self.http = http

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
        files = {"files": (f"{title}.md", idea_text.encode("utf-8"), "text/markdown")}
        form = {"simulation_requirement": requirement, "project_name": title}
        project_id = self._check(
            self.http.post(f"{self.base}/api/graph/ontology/generate", data=form, files=files)
        )["project_id"]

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

        prep = self._check(self.http.post(f"{self.base}/api/simulation/prepare", json={"simulation_id": sim_id}))
        if not prep.get("already_prepared"):
            self._wait(
                lambda: self._check(self.http.post(
                    f"{self.base}/api/simulation/prepare/status",
                    json={"task_id": prep["task_id"], "simulation_id": sim_id})),
                done=("completed", "ready"), what="simulation prepare",
            )

        self._check(self.http.post(
            f"{self.base}/api/simulation/start",
            json={"simulation_id": sim_id, "platform": "parallel", "max_rounds": self.max_rounds}))
        self._wait(
            lambda: self._check(self.http.get(f"{self.base}/api/simulation/{sim_id}/run-status")),
            done=("completed", "stopped"), failed=("failed",), what="simulation run",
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

        rep = self._check(self.http.post(f"{self.base}/api/report/generate", json={"simulation_id": sim_id}))
        self._wait(
            lambda: self._check(self.http.post(
                f"{self.base}/api/report/generate/status",
                json={"task_id": rep.get("task_id"), "simulation_id": sim_id})),
            done=("completed",), what="report generation",
        )
        report = self._check(self.http.get(f"{self.base}/api/report/by-simulation/{sim_id}"))
        return SimulationArtifacts(
            simulation_id=sim_id, actions=actions, report_markdown=report.get("markdown_content", ""))
