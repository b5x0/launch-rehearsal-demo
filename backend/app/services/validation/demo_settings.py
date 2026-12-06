"""The fixed demo settings and their fingerprint.

Every backtest case, documented simulation and live run uses these settings. The fingerprint keys the
backtest cache and is compared with a live run's settings to raise the staleness warning.
"""

from __future__ import annotations

import hashlib
import os
from typing import Any, Dict

from .crowd import ROSTER_SYSTEM, ROSTER_TEMPLATE
from .pipeline import INTERVIEW_TEMPLATE


def _h(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def demo_settings() -> Dict[str, Any]:
    return {
        "model": os.environ.get("LLM_MODEL_NAME", ""),
        "max_rounds": int(os.environ.get("DEMO_MAX_ROUNDS", "3")),
        "crowd_size": int(os.environ.get("DEMO_CROWD_SIZE", "20")),
        "sim_start_hour": int(os.environ.get("SIM_START_HOUR", "0")),
        "interview_platform": "reddit",
    }


def fingerprint() -> Dict[str, Any]:
    fp = demo_settings()
    fp.update({
        "score": "share_of_roster_would_sign_up/v1",
        "roster_prompt": _h(ROSTER_SYSTEM + ROSTER_TEMPLATE),
        "interview_prompt": _h(INTERVIEW_TEMPLATE),
    })
    return fp


def fingerprint_id(fp: Dict[str, Any]) -> str:
    return _h(repr(sorted(fp.items())))
