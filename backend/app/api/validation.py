"""REST endpoints for the validation layer (backtest trust score + pre-mortem)."""

import os
import threading
import traceback
import uuid
from datetime import datetime

from flask import jsonify, request

from . import validation_bp
from ..config import Config
from ..utils.logger import get_logger
from ..services.validation import (
    BacktestRunner, HttpPipeline, JsonStore, PreMortem, VerdictExtractor,
    load_cases, report_from_profile, trust_summary,
)

logger = get_logger('mirofish.validation')

_ROOT = os.path.join(os.path.dirname(__file__), '../../uploads/validation')
_JOBS_LOCK = threading.Lock()
MAX_ROUNDS = int(os.environ.get('VALIDATION_MAX_ROUNDS', '6'))


def _store() -> JsonStore:
    return JsonStore(os.path.abspath(_ROOT))


def _fingerprint() -> dict:
    return {"model": Config.LLM_MODEL_NAME, "base_url": Config.LLM_BASE_URL, "max_rounds": MAX_ROUNDS}


def _pipeline() -> HttpPipeline:
    base = os.environ.get('VALIDATION_SELF_URL') or request.host_url
    return HttpPipeline(base_url=base, max_rounds=MAX_ROUNDS)


def _new_job(kind: str, store: JsonStore) -> str:
    job_id = f"{kind}_{uuid.uuid4().hex[:10]}"
    store.save(job_id, {"job_id": job_id, "status": "running", "message": "started",
                        "created_at": datetime.now().isoformat()})
    return job_id


def _update(store: JsonStore, job_id: str, **fields) -> None:
    with _JOBS_LOCK:
        cur = store.load(job_id) or {"job_id": job_id}
        cur.update(fields)
        store.save(job_id, cur)


@validation_bp.route('/cases', methods=['GET'])
def list_cases():
    cases = load_cases()
    return jsonify({"success": True, "data": [
        {"case_id": c.case_id, "name": c.name, "category": c.category} for c in cases]})


@validation_bp.route('/profile', methods=['GET'])
def get_profile():
    profile = _store().load('calibration_profile')
    if not profile:
        return jsonify({"success": False, "error": "No backtest has been run yet"}), 404
    return jsonify({"success": True, "data": profile})


@validation_bp.route('/trust', methods=['GET'])
def get_trust():
    try:
        raw = float(request.args.get('raw_score', ''))
    except ValueError:
        return jsonify({"success": False, "error": "raw_score (0..1) is required"}), 400
    if not 0.0 <= raw <= 1.0:
        return jsonify({"success": False, "error": "raw_score must be between 0 and 1"}), 400
    profile = _store().load('calibration_profile')
    return jsonify({"success": True, "data": trust_summary(profile, _fingerprint(), raw)})


@validation_bp.route('/backtest/run', methods=['POST'])
def run_backtest():
    data = request.get_json(silent=True) or {}
    ids = data.get('case_ids')
    use_cache = data.get('use_cache', True)
    if not isinstance(use_cache, bool) or (ids is not None and not isinstance(ids, list)):
        return jsonify({"success": False, "error": "use_cache must be boolean; case_ids a list"}), 400
    cases = load_cases()
    if ids:
        cases = [c for c in cases if c.case_id in set(ids)]
        if not cases:
            return jsonify({"success": False, "error": "no matching case_ids"}), 400
    store = _store()
    job_id = _new_job('backtest', store)
    pipeline = _pipeline()

    def work():
        try:
            runner = BacktestRunner(pipeline, VerdictExtractor(), store, fingerprint=_fingerprint())
            profile = runner.run(
                cases, use_cache=use_cache,
                progress=lambda i, n, r: _update(store, job_id, message=f"case {i}/{n}: {r.name}",
                                                 progress=int(100 * i / n)))
            _update(store, job_id, status='completed', progress=100, result=profile['report'])
        except Exception as exc:
            logger.error(traceback.format_exc())
            _update(store, job_id, status='failed', error=str(exc))

    threading.Thread(target=work, daemon=True).start()
    return jsonify({"success": True, "data": {"job_id": job_id, "n_cases": len(cases)}})


@validation_bp.route('/premortem', methods=['POST'])
def run_premortem():
    data = request.get_json(silent=True) or {}
    idea = (data.get('idea') or '').strip()
    if len(idea) < 40:
        return jsonify({"success": False, "error": "idea must be a pitch of at least 40 characters"}), 400
    iters = data.get('max_iterations', 2)
    if not isinstance(iters, int) or not 1 <= iters <= 4:
        return jsonify({"success": False, "error": "max_iterations must be an integer 1..4"}), 400
    store = _store()
    job_id = _new_job('premortem', store)
    pipeline = _pipeline()
    profile = store.load('calibration_profile')
    calibration = report_from_profile(profile) if profile else None
    stale = bool(profile) and profile.get('fingerprint') != _fingerprint()

    def work():
        try:
            from ..utils.llm_client import LLMClient
            llm = LLMClient()
            pm = PreMortem(llm, pipeline, VerdictExtractor(llm), calibration=None if stale else calibration,
                           max_iterations=iters)
            res = pm.run(idea, progress=lambda m: _update(store, job_id, message=m))
            _update(store, job_id, status='completed', result=res.to_dict(), calibration_stale=stale)
        except Exception as exc:
            logger.error(traceback.format_exc())
            _update(store, job_id, status='failed', error=str(exc))

    threading.Thread(target=work, daemon=True).start()
    return jsonify({"success": True, "data": {"job_id": job_id}})


@validation_bp.route('/job/<job_id>', methods=['GET'])
def get_job(job_id: str):
    try:
        job = _store().load(job_id)
    except ValueError:
        return jsonify({"success": False, "error": "invalid job id"}), 400
    if not job:
        return jsonify({"success": False, "error": "job not found"}), 404
    return jsonify({"success": True, "data": job})
