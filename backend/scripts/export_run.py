#!/usr/bin/env python3
"""Export a finished simulation run folder into a documentation folder and a demo-page JSON file.

No network or LLM calls. Standard library plus the project's own validation modules (loaded by file path,
so Flask and the other heavy dependencies are never imported). Run with the host's plain python3:

  python3 backend/scripts/export_run.py --run backend/runs/<name> --doc docs/simulations/<NN-slug> \
      --slug <slug> --title "<card title>" --one-line "<one line>" --crowd "<who the crowd was>" \
      [--profile backend/runs/backtest/trust_profile.json] [--no-demo]

The card screenshot (result-card.png) uses the Node Playwright install under demo/tests; if it is not usable
the script still writes result-card.html and prints a warning.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import types
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parents[2]
VALIDATION = REPO / "backend" / "app" / "services" / "validation"

INK, YELLOW, GREY, RING, BG = "#17202B", "#F4C20D", "#6B7785", "#46535F", "#F6F8F9"
STANCES = ("would_sign_up", "would_not", "undecided")
STANCE_ORDER = ("would_sign_up", "undecided", "would_not")
STANCE_WORDS = {"would_sign_up": "would sign up", "would_not": "would not", "undecided": "undecided"}

GRADE_MEANING = {
    "A": "It told past winners from losers well. Treat the result as a useful signal, not proof.",
    "B": "It told past winners from losers fairly well. Treat it as a signal, not proof.",
    "C": "It was weak at telling past winners from losers. Treat the result as a rough hint.",
    "D": "It could not reliably tell past winners from losers. This is not a forecast.",
    "F": "It was graded on too few past startups to judge.",
    "unrated": "It has not been graded yet.",
}
LLM_ENDPOINT = ("Vertex AI OpenAI-compatible endpoint (aiplatform.googleapis.com, location global) "
                "via a local header proxy")
DATA_FLOW_NOTE = ("When a run is made, the pitch and a crowd roster written from it are sent to Google Vertex AI "
                  "(the AI model) and to Zep Cloud (a memory database the simulation builds from the text). "
                  "Opening a saved run on this page sends nothing.")


class ExportError(Exception):
    pass


# ---------------------------------------------------------------- loading project modules without Flask

def load_validation_modules():
    """Load schema.py and per_agent.py by file path under a stub package (skips app/__init__.py)."""
    for name in ("app", "app.services", "app.services.validation"):
        if name not in sys.modules:
            m = types.ModuleType(name)
            m.__path__ = []  # type: ignore[attr-defined]
            sys.modules[name] = m
    sys.modules["app.services.validation"].__path__ = [str(VALIDATION)]  # type: ignore[attr-defined]
    out = {}
    for mod in ("schema", "per_agent"):
        full = f"app.services.validation.{mod}"
        spec = importlib.util.spec_from_file_location(full, VALIDATION / f"{mod}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[full] = module
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        out[mod] = module
    return out["schema"], out["per_agent"]


def jload(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def to_artifacts(schema, d: Dict[str, Any]):
    return schema.SimulationArtifacts(
        simulation_id=d.get("simulation_id", ""), actions=d.get("actions") or [],
        report_markdown=d.get("report_markdown") or "", interviews=d.get("interviews") or {},
        extra=d.get("extra") or {})


# ---------------------------------------------------------------- data helpers

def counts_of(verdict: Dict[str, Any]) -> Dict[str, Any]:
    det = verdict.get("details") or {}
    c = dict(det.get("counts") or {})
    pa = det.get("per_agent") or []
    for k in STANCES:
        c.setdefault(k, sum(1 for p in pa if p.get("stance") == k))
    c.setdefault("total", len(pa))
    if "share_sign_up" not in c:
        c["share_sign_up"] = (c["would_sign_up"] / c["total"]) if c["total"] else 0.0
    return c


def pct(x: float) -> str:
    return f"{round(x * 100)}%"


def grade_key(raw: Optional[str]) -> str:
    g = (raw or "unrated").strip()
    if g.lower() == "unrated":
        return "unrated"
    if g.upper().startswith("F"):
        return "F"
    return g[0].upper() if g[0].upper() in "ABCD" else "unrated"


def shorten(text: str, n: int = 180) -> Tuple[str, bool]:
    import re as _re
    text = " ".join(_re.sub(r"(?m)^\s*#+\s*", "", text).split())  # drop markdown heading marks
    if len(text) <= n:
        return text, False
    cut = text[:n].rsplit(" ", 1)[0].rstrip(",;:.- ")
    return cut + "…", True


def ranked_failure_modes(pm: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not pm or not pm.get("iterations"):
        return []
    fms = list(pm["iterations"][0].get("failure_modes") or [])

    def score(f):
        try:
            return float(f.get("severity") or 0) * float(f.get("likelihood") or 0)
        except (TypeError, ValueError):
            return 0.0
    fms.sort(key=score, reverse=True)
    return [{"rank": i + 1, "title": f.get("title", ""), "why": f.get("why", ""),
             "cheapest_test": f.get("cheapest_test", "")} for i, f in enumerate(fms[:3])]


def evaluated(c: Dict[str, Any]) -> bool:
    return not c.get("error") and c.get("verdict") and c.get("probability") is not None


def fix_candidate(pm: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[int]]:
    """Best evaluated candidate of iteration 1 (max delta) and its index in the run-wide evaluated order."""
    if not pm or not pm.get("iterations"):
        return None, None
    seq = 0
    best, best_seq = None, None
    for it_i, it in enumerate(pm["iterations"]):
        for c in it.get("candidates") or []:
            if evaluated(c):
                if it_i == 0 and (best is None or (c.get("delta") or 0) > (best.get("delta") or 0)):
                    best, best_seq = c, seq
                seq += 1
    return best, best_seq


def name_keyed(per_agent: List[Dict[str, Any]]) -> Dict[Tuple[str, int], Dict[str, Any]]:
    seen: Dict[str, int] = {}
    out = {}
    for p in per_agent:
        n = str(p.get("name") or f"agent {p.get('agent_id')}")
        k = seen.get(n, 0)
        seen[n] = k + 1
        out[(n, k)] = p
    return out


def before_after(base_pa, cand_pa):
    """Match agents across runs by name; return [(name, id, before_stance, after_stance)] in name order."""
    b, a = name_keyed(base_pa), name_keyed(cand_pa)
    rows = []
    for key in sorted(b, key=lambda k: (k[0].lower(), k[1])):
        if key in a:
            rows.append((key[0], b[key].get("agent_id"), b[key]["stance"], a[key]["stance"]))
    dropped = len(b) - len(rows)
    return rows, dropped


# ---------------------------------------------------------------- SVG / HTML dots

def dot_elements(stances: List[str], cols: int, r: int, gap: int, x0: int, y0: int) -> str:
    out = []
    step = 2 * r + gap
    for i, s in enumerate(stances):
        cx, cy = x0 + r + (i % cols) * step, y0 + r + (i // cols) * step
        if s == "would_sign_up":
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{YELLOW}" stroke="{INK}" stroke-width="2"/>')
        elif s == "undecided":
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{r - 1.5}" fill="none" stroke="{RING}" stroke-width="3"/>')
        else:
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{GREY}"/>')
    return "".join(out)


def crowd_svg(title: str, stances: List[str], share: float, counts: Dict[str, int], ordered: bool = True) -> str:
    if ordered:
        stances = sorted(stances, key=lambda s: STANCE_ORDER.index(s))
    cols, r, gap = 10, 14, 10
    step = 2 * r + gap
    pad = 36
    width = pad * 2 + cols * step - gap
    rows = max(1, -(-len(stances) // cols))
    # Wrap the title to the width (about 11 px per character at 22 px bold), at most 3 lines.
    max_chars = (width - 2 * pad) // 11
    lines, cur = [], ""
    for w in title.split():
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    lines = lines[:3]
    shift = (len(lines) - 1) * 28
    gy = 150 + shift
    legend_y = gy + rows * step - gap + 44
    height = legend_y + 3 * 34 + 20
    font = "'DM Sans', 'Helvetica Neue', Arial, sans-serif"
    title_el = "".join(f'<tspan x="{pad}" dy="{0 if i == 0 else 28}">{html.escape(l)}</tspan>' for i, l in enumerate(lines))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
             f'role="img" aria-label="{html.escape(title)}: {pct(share)} would sign up">',
             f'<rect width="{width}" height="{height}" fill="{BG}"/>',
             f'<text x="{pad}" y="52" font-family="{font}" font-size="22" font-weight="700" fill="{INK}">{title_el}</text>',
             f'<text x="{pad}" y="{118 + shift}" font-family="{font}" font-size="60" font-weight="800" fill="{INK}">'
             f'{pct(share)}</text>',
             f'<text x="{pad + 150}" y="{116 + shift}" font-family="{font}" font-size="18" fill="{INK}">would sign up</text>',
             dot_elements(stances, cols, r, gap, pad, gy)]
    for i, s in enumerate(STANCE_ORDER):
        y = legend_y + i * 34
        parts.append(dot_elements([s], 1, 9, 0, pad, y - 12))
        parts.append(f'<text x="{pad + 32}" y="{y + 6}" font-family="{font}" font-size="18" fill="{INK}">'
                     f'{counts.get(s, 0)} {STANCE_WORDS[s]}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------- card

CARD_CSS = """
*{box-sizing:border-box;margin:0}
body{width:1920px;height:1080px;background:#E4E9EC;color:#17202B;font-family:'DM Sans','Helvetica Neue',Arial,sans-serif;position:relative;overflow:hidden}
h1,h2,.big{font-family:'Bricolage Grotesque','DM Sans','Helvetica Neue',Arial,sans-serif;font-weight:800}
.band{background:#1F2A36;color:#fff;height:140px;padding:0 72px;display:flex;align-items:center;justify-content:space-between}
.band h1{font-size:64px;line-height:1.05}
.band .tag{font-size:26px;color:#C9D2D9}
.main{display:flex;gap:56px;padding:44px 72px 0;height:820px}
.col{flex:1;min-width:0}
.label{font-size:20px;letter-spacing:.08em;text-transform:uppercase;color:#46535F;font-weight:700;margin-bottom:10px}
.pitch{font-size:27px;line-height:1.35;margin-bottom:6px}
.short{font-size:19px;color:#46535F;margin-bottom:26px}
.share{font-size:60px;margin:18px 0 6px}
.sub{font-size:24px;color:#46535F;margin-bottom:12px}
.panel{background:#fff;border-radius:16px;padding:22px 28px;margin-bottom:22px}
blockquote{font-size:27px;line-height:1.35;font-style:italic}
.who{font-size:21px;color:#46535F;margin-top:8px}
.chip{display:inline-block;white-space:nowrap;background:#1F2A36;color:#fff;border-radius:999px;padding:4px 22px;font-size:30px;font-weight:800;margin-right:16px;font-family:'Bricolage Grotesque','DM Sans',Arial,sans-serif}
.row{display:flex;align-items:center}
.meaning{font-size:24px;line-height:1.3}
.fm{font-size:26px;font-weight:700;margin-bottom:6px}
.test{font-size:23px;line-height:1.3}
.badge{display:inline-block;border-radius:8px;padding:2px 14px;font-weight:700;font-size:24px;color:#fff;background:#1F2A36;margin-right:10px}
.badge.no{background:#6B7785}
.fix{font-size:24px;line-height:1.3}
.foot{position:absolute;left:72px;right:72px;bottom:28px;font-size:24px;color:#1F2A36;font-weight:700;display:flex;justify-content:space-between}
"""


def card_html(d: Dict[str, Any]) -> str:
    e = html.escape
    pitch, was_short = shorten(d["pitch"])
    c = d["counts"]
    dots = f'<svg width="{10 * 46 - 10}" height="{max(1, -(-len(d["stances"]) // 10)) * 46 - 10}" xmlns="http://www.w3.org/2000/svg">' \
           f'{dot_elements(sorted(d["stances"], key=STANCE_ORDER.index), 10, 18, 10, 0, 0)}</svg>'
    sw = {"would_sign_up": f'<svg width="20" height="20"><circle cx="10" cy="10" r="8" fill="{YELLOW}" stroke="{INK}" stroke-width="2"/></svg>',
          "would_not": f'<svg width="20" height="20"><circle cx="10" cy="10" r="8" fill="{GREY}"/></svg>',
          "undecided": f'<svg width="20" height="20"><circle cx="10" cy="10" r="7" fill="none" stroke="{RING}" stroke-width="2.5"/></svg>'}
    legend = " &nbsp;&nbsp; ".join(f'<span style="white-space:nowrap">{sw.get(s, "")} {c.get(s, 0)} {STANCE_WORDS[s]}</span>'
                                   for s in STANCE_ORDER)
    obj = d.get("objection")
    obj_html = (f'<div class="panel"><div class="label">Top objection</div><blockquote>“{e(obj["quote"])}”{"" if obj["quote"].rstrip().endswith((".", "!", "?", "…")) else "…"}</blockquote>'
                f'<div class="who">— {e(obj["agent"])}</div></div>') if obj else ""
    fm = d.get("failure_mode")
    fm_html = (f'<div class="panel"><div class="label">Top failure mode</div><div class="fm">{e(fm["title"])}</div>'
               f'<div class="test"><b>Cheapest test:</b> {e(fm["cheapest_test"])}</div></div>') if fm else ""
    fx = d.get("fix")
    if fx:
        fix_html = (f'<div class="panel"><div class="label">Fix tried</div><div class="fix">'
                    f'<span class="badge{"" if fx["adopted"] else " no"}">{"Adopted" if fx["adopted"] else "Rejected"}</span>'
                    f'{e(fx.get("description", ""))[:140]}<br><b>{round(100*fx["before"]["share_sign_up"])}% → '
                    f'{round(100*fx["after"]["share_sign_up"])}% would sign up</b> · gain {fx["gain"]:+.2f} vs noise margin '
                    f'{fx["noise_margin"]:.2f}</div></div>')
    else:
        fix_html = ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(d['title'])}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@800&family=DM+Sans:wght@400;700&display=swap" rel="stylesheet">
<style>{CARD_CSS}</style></head><body>
<div class="band"><h1>{e(d['title'])}</h1><div class="tag">Launch rehearsal</div></div>
<div class="main">
<div class="col">
<div class="label">The pitch{' (shortened)' if was_short else ''}</div>
<div class="pitch">{e(pitch)}</div>
<div class="short">{'Shortened to about 180 characters; the full pitch is in seed.md.' if was_short else '&nbsp;'}</div>
{dots}
<div class="big share">{pct(d['share'])} would sign up ({c['would_sign_up']} of {c['total']})</div>
<div class="sub">{legend}</div>
</div>
<div class="col">
{obj_html}
<div class="panel"><div class="label">Can we trust it?</div><div class="row"><span class="chip">Grade {e(d['grade'])}</span>
<span class="meaning">{e(d['meaning'])}</span></div></div>
{fm_html}{fix_html}
</div></div>
<div class="foot"><span>A simulation is not real customers.</span><span>AI personas written by the model from the pitch</span></div>
</body></html>"""


def screenshot(html_path: Path, png_path: Path) -> bool:
    tests = REPO / "demo" / "tests"
    js = (
        "const {chromium}=require('@playwright/test');"
        "(async()=>{const b=await chromium.launch();"
        "const p=await b.newPage({viewport:{width:1920,height:1080}});"
        "await p.goto(process.env.CARD_URL,{waitUntil:'load',timeout:20000}).catch(()=>{});"
        "await p.evaluate(()=>document.fonts&&document.fonts.ready).catch(()=>{});"
        "await p.waitForTimeout(500);"
        "await p.screenshot({path:process.env.CARD_PNG});await b.close();})().catch(e=>{console.error(e.message);process.exit(1)})"
    )
    env = dict(os.environ, CARD_URL=html_path.resolve().as_uri(), CARD_PNG=str(png_path.resolve()))
    try:
        r = subprocess.run(["node", "-e", js], cwd=tests, env=env, capture_output=True, text=True, timeout=120)
        if r.returncode == 0 and png_path.exists():
            return True
        print("warning: playwright screenshot via node failed:", (r.stderr or r.stdout).strip()[:300], file=sys.stderr)
    except (OSError, subprocess.TimeoutExpired) as ex:
        print("warning: node playwright not usable:", ex, file=sys.stderr)
    try:
        r = subprocess.run(["npx", "playwright", "screenshot", "--viewport-size=1920,1080", html_path.resolve().as_uri(),
                            str(png_path.resolve())], cwd=tests, capture_output=True, text=True, timeout=120)
        return r.returncode == 0 and png_path.exists()
    except (OSError, subprocess.TimeoutExpired):
        return False


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--one-line", required=True)
    ap.add_argument("--crowd", required=True)
    ap.add_argument("--profile", default=None)
    ap.add_argument("--no-demo", action="store_true")
    a = ap.parse_args()

    run, doc = Path(a.run), Path(a.doc)
    run = run if run.is_absolute() else REPO / run
    doc = doc if doc.is_absolute() else REPO / doc
    for f in ("artifacts.json", "verdict.json", "trust.json", "timing.json"):
        if not (run / f).exists():
            raise ExportError(f"missing {run / f}")

    schema, per_agent_mod = load_validation_modules()
    art_d, verdict, trust, timing = (jload(run / f) for f in ("artifacts.json", "verdict.json", "trust.json", "timing.json"))
    pm = jload(run / "premortem.json") if (run / "premortem.json").exists() else None
    det = verdict.get("details") or {}
    crowd_pa = det.get("per_agent") or []
    objections = det.get("objections") or []
    art = to_artifacts(schema, art_d)

    # ---- verbatim checks (before writing anything)
    try:
        per_agent_mod.assert_quotes_verbatim(crowd_pa, art, objections)
    except AssertionError as ex:
        raise ExportError(f"verbatim check failed on the baseline run: {ex}")

    best, best_seq = fix_candidate(pm)
    cand_pa: List[Dict[str, Any]] = []
    if best:
        cand_pa = (best["verdict"].get("details") or {}).get("per_agent") or []
        runs = (pm or {}).get("fix_runs") or []
        fix_art_path = None
        if best_seq is not None and best_seq < len(runs):
            fix_art_path = run / "fixes" / runs[best_seq]["title"] / "artifacts.json"
        if fix_art_path and fix_art_path.exists():
            try:
                per_agent_mod.assert_quotes_verbatim(
                    cand_pa, to_artifacts(schema, jload(fix_art_path)),
                    (best["verdict"].get("details") or {}).get("objections") or [])
            except AssertionError as ex:
                raise ExportError(f"verbatim check failed on the fix run {fix_art_path}: {ex}")
        else:
            print(f"warning: fix run artifacts not found for the best candidate ({fix_art_path}); "
                  "its quotes are not shown anywhere, only its stances are used", file=sys.stderr)

    # ---- derived values
    counts = counts_of(verdict)
    share = float(counts["share_sign_up"])
    stances = [p["stance"] for p in crowd_pa]
    if len(crowd_pa) != counts["total"]:
        print(f"warning: {len(crowd_pa)} classified agents but total is {counts['total']} "
              f"({len(det.get('excluded_agents') or [])} excluded)", file=sys.stderr)
    settings = timing.get("settings") or {}
    names: Dict[str, str] = {}
    extra = art_d.get("extra") or {}
    for k, v in (extra.get("agent_names") or {}).items():
        names[str(k)] = v
    for p in crowd_pa:
        if p.get("name"):
            names[str(p.get("agent_id"))] = p["name"]

    seed_path = doc / "seed.md"
    if seed_path.exists():
        pitch = seed_path.read_text(encoding="utf-8").strip()
    elif (run / "seed.md").exists():
        pitch = (run / "seed.md").read_text(encoding="utf-8").strip()
    elif pm and pm.get("original_idea"):
        pitch = pm["original_idea"].strip()
    else:
        raise ExportError("no pitch found: no seed.md in --doc or --run and no premortem.original_idea")

    gk = grade_key(trust.get("grade"))
    meaning = GRADE_MEANING[gk]
    # Recomputed from the actions with the same rule herd_index() uses (>= 10 targeted engagements, >= 3 targets).
    _eng = ("LIKE_POST", "REPOST", "QUOTE_POST", "CREATE_COMMENT", "LIKE_COMMENT", "DISLIKE_POST", "DISLIKE_COMMENT")
    _t: Dict[Any, int] = {}
    for _a in art_d.get("actions", []):
        if _a.get("action_type") in _eng:
            _args = _a.get("action_args") or {}
            _k = next((_args[k] for k in ("post_id", "comment_id", "post_uuid") if _args.get(k) is not None), None)
            if _k is not None:
                _t[_k] = _t.get(_k, 0) + 1
    herd_ok = sum(_t.values()) >= 10 and len(_t) >= 3
    herd = trust.get("herd_index", verdict.get("herd_index"))
    herd_val = round(float(herd), 3) if (herd_ok and herd is not None) else None
    auc_ci = trust.get("auc_ci90")
    modes = ranked_failure_modes(pm)

    fix = None
    ba_rows: List[Tuple[str, Any, str, str]] = []
    if best:
        ba_rows, dropped = before_after(crowd_pa, cand_pa)
        if dropped:
            print(f"warning: {dropped} baseline agents had no same-name agent in the fix run", file=sys.stderr)
        bc, ac = counts_of(verdict), counts_of(best["verdict"])
        gain, margin = float(best.get("delta") or 0), float(pm.get("margin_used") or 0)
        adopted = bool(pm["iterations"][0].get("chosen")) and pm["iterations"][0]["chosen"] == best.get("label")
        scale = "on the calibrated scale" if "calibrated odds" in (pm.get("summary") or "") else "in the share that would sign up"
        shares = (f"Would sign up: {round(100*float(bc['share_sign_up']))}% before "
                  f"({bc.get('would_sign_up')} of {bc.get('total')}), {round(100*float(ac['share_sign_up']))}% after "
                  f"({ac.get('would_sign_up')} of {ac.get('total')}). ")
        if adopted:
            reason = shares + f"The decision uses the gain {scale}: {gain:+.2f}, above the noise margin {margin:.2f}, so the fix was adopted."
        elif gain < margin:
            reason = shares + f"The decision uses the gain {scale}: {gain:+.2f}, below the noise margin {margin:.2f}, so the fix was rejected."
        else:
            reason = shares + (f"The gain {scale} ({gain:+.2f}) reaches the noise margin {margin:.2f}, but the "
                               "pre-mortem did not choose this fix, so it was rejected.")
        if dropped:
            reason += f" {dropped} people from the original crowd were not rebuilt in the fix run, so the dots compare the {len(ba_rows)} people present in both."
        fix = {
            "description": best.get("what_changed") or best.get("label", ""),
            "before": {"agents": [{"id": i, "name": n, "stance": b} for n, i, b, _ in ba_rows],
                       "share_sign_up": round(float(bc["share_sign_up"]), 4)},
            "after": {"agents": [{"id": i, "name": n, "stance": af} for n, i, _, af in ba_rows],
                      "share_sign_up": round(float(ac["share_sign_up"]), 4)},
            "gain": round(gain, 4), "noise_margin": round(margin, 4), "adopted": adopted, "reason": reason,
        }
    tried = []
    for it in (pm or {}).get("iterations") or []:
        for c in it.get("candidates") or []:
            cc = counts_of(c["verdict"]) if c.get("verdict") else None
            tried.append({
                "round": it.get("index"), "label": c.get("label"), "what_changed": c.get("what_changed"),
                "would_sign_up": cc.get("would_sign_up") if cc else None, "total": cc.get("total") if cc else None,
                "share_sign_up": round(float(cc["share_sign_up"]), 4) if cc else None,
                "gain": round(float(c["delta"]), 4) if c.get("delta") is not None else None,
                "adopted": it.get("chosen") == c.get("label"), "error": c.get("error"),
            })

    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True,
                                timeout=20).stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        commit = None
    usage = timing.get("usage") or {}

    # ---- write documentation folder
    doc.mkdir(parents=True, exist_ok=True)
    with (doc / "actions.jsonl").open("w", encoding="utf-8") as f:
        for act in art_d.get("actions") or []:
            f.write(json.dumps(act, ensure_ascii=False) + "\n")
    (doc / "report.md").write_text(art_d.get("report_markdown") or "", encoding="utf-8")
    pa_out = {"crowd": crowd_pa, "excluded_agents": det.get("excluded_agents") or [], "counts": counts}
    (doc / "per_agent.json").write_text(json.dumps(pa_out, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.copyfile(run / "verdict.json", doc / "verdict.json")
    prof_src = Path(a.profile) if a.profile else run / "trust.json"
    if a.profile and not prof_src.is_absolute() and not prof_src.exists():
        prof_src = REPO / prof_src
    if not prof_src.exists():
        raise ExportError(f"profile not found: {prof_src}")
    shutil.copyfile(prof_src, doc / "trust_profile.json")
    if a.profile:
        shutil.copyfile(run / "trust.json", doc / "trust.json")
    if pm is not None:
        shutil.copyfile(run / "premortem.json", doc / "premortem.json")
    inter = {}
    for k, v in (art_d.get("interviews") or {}).items():
        v = dict(v) if isinstance(v, dict) else {"response": v}
        v.setdefault("agent_name", names.get(str(v.get("agent_id", k))))
        if v.get("agent_name") is None:
            v["agent_name"] = names.get(str(v.get("agent_id", k)))
        inter[k] = v
    (doc / "interviews.json").write_text(json.dumps(inter, ensure_ascii=False, indent=1), encoding="utf-8")
    if (run / "prompts.jsonl").exists():
        shutil.copyfile(run / "prompts.jsonl", doc / "prompts.jsonl")
    if not seed_path.exists() and (run / "seed.md").exists():
        shutil.copyfile(run / "seed.md", seed_path)

    fix_ids = [r.get("simulation_id") for r in ((pm or {}).get("fix_runs") or [])]
    run_json = {
        "model": settings.get("model"),
        "llm_endpoint": LLM_ENDPOINT,
        "settings_fingerprint": timing.get("fingerprint"),
        "settings_fingerprint_id": timing.get("fingerprint_id"),
        "agents": counts["total"], "rounds": settings.get("max_rounds"),
        "repeat_label": timing.get("repeat_label"),
        "started_utc": timing.get("started_utc"), "finished_utc": timing.get("finished_utc"),
        "wall_seconds": timing.get("wall_seconds"), "step_seconds": timing.get("steps"),
        "usage": {k: usage.get(k) for k in ("calls", "prompt_tokens", "completion_tokens", "total_tokens")},
        "estimated_cost_usd": usage.get("cost_usd"),
        "git_commit": commit,
        "simulation_ids": {"baseline": art_d.get("simulation_id"), "fix_runs": fix_ids},
        "exported_utc": now,
    }
    (doc / "run.json").write_text(json.dumps(run_json, ensure_ascii=False, indent=1), encoding="utf-8")

    (doc / "crowd.svg").write_text(crowd_svg("Would they sign up?", stances, share, counts), encoding="utf-8")
    if best and ba_rows:
        bs = [b for _, _, b, _ in ba_rows]
        af = [x for _, _, _, x in ba_rows]
        (doc / "crowd-before.svg").write_text(
            crowd_svg("Before the fix", bs, float(counts_of(verdict)["share_sign_up"]),
                      {s: bs.count(s) for s in STANCES}, ordered=False), encoding="utf-8")
        (doc / "crowd-after.svg").write_text(
            crowd_svg(f"After the fix: {best.get('label')}", af, float(counts_of(best["verdict"])["share_sign_up"]),
                      {s: af.count(s) for s in STANCES}, ordered=False), encoding="utf-8")

    # ---- result card
    top_obj = objections[0] if objections else None
    card = {"title": a.title, "pitch": pitch, "stances": stances, "counts": counts, "share": share,
            "objection": top_obj, "grade": gk, "meaning": meaning,
            "failure_mode": modes[0] if modes else None, "fix": fix}
    (doc / "result-card.html").write_text(card_html(card), encoding="utf-8")
    if not screenshot(doc / "result-card.html", doc / "result-card.png"):
        print("warning: result-card.png was not produced (result-card.html is written)", file=sys.stderr)

    # ---- README draft
    # A README already in the folder has been edited by hand: never overwrite it; write the fresh draft next to it.
    readme_path = doc / ("README.draft.md" if (doc / "README.md").exists() else "README.md")
    readme_path.write_text(readme(a, pitch, counts, share, crowd_pa, objections, trust, gk, meaning, herd_val,
                                          modes, fix, best, pm, run_json, det), encoding="utf-8")

    # ---- demo JSON
    if not a.no_demo:
        demo_dir = REPO / "demo" / "runs"
        demo_dir.mkdir(parents=True, exist_ok=True)
        try:
            src_folder = str(doc.resolve().relative_to(REPO))
        except ValueError:
            src_folder = str(doc)
        demo = {
            "slug": a.slug, "title": a.title, "pitch": pitch, "crowd_description": a.crowd,
            "settings": {"model": settings.get("model"), "agents": counts["total"],
                         "rounds": settings.get("max_rounds"), "seed": str(timing.get("repeat_label") or "1")},
            "crowd": {"agents": [{"id": p.get("agent_id"), "name": p.get("name"), "stance": p["stance"],
                                  "quote": p.get("quote")} for p in crowd_pa],
                      "counts": {k: counts[k] for k in STANCES}, "share_sign_up": round(share, 4)},
            "objections": [{"quote": o["quote"], "agent": o["agent"]} for o in objections[:3]],
            "trust": {"grade": gk, "meaning": meaning, "n_cases": trust.get("n_cases") or 0,
                      "auc": trust.get("auc"),
                      "auc_ci": list(auc_ci) if isinstance(auc_ci, (list, tuple)) and len(auc_ci) == 2 else None,
                      "herd_index": herd_val, "stale": bool(trust.get("stale")),
                      "stale_reason": (trust.get("message") if trust.get("stale") else None)},
            "premortem": {"failure_modes": modes, "fix": fix, "tried": tried},
            "data_flow_note": DATA_FLOW_NOTE, "generated_at": now, "source_folder": src_folder,
        }
        seg_path = doc / "segments.json"  # optional hand analysis, written by a person, shown as is
        if seg_path.exists():
            demo["segments"] = jload(seg_path)
        (demo_dir / f"{a.slug}.json").write_text(json.dumps(demo, ensure_ascii=False, indent=2), encoding="utf-8")
        idx_path = demo_dir / "index.json"
        idx = jload(idx_path) if idx_path.exists() else {"runs": []}
        runs_l = [r for r in idx.get("runs", []) if not str(r.get("slug", "")).startswith("_fixture")]
        if not a.slug.startswith("_fixture"):
            entry = {"slug": a.slug, "title": a.title, "one_line": a.one_line}
            pos = next((i for i, r in enumerate(runs_l) if r.get("slug") == a.slug), None)
            if pos is None:
                runs_l.append(entry)
            else:
                runs_l[pos] = entry  # a re-export keeps the run's place on the page
        idx["runs"] = runs_l
        idx_path.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {demo_dir / (a.slug + '.json')}"
              + ("" if not a.slug.startswith("_fixture") else " (fixture slug: not listed in index.json)"))
    print(f"wrote documentation folder {doc}")
    return 0


def readme(a, pitch, counts, share, crowd_pa, objections, trust, gk, meaning, herd_val, modes, fix, best, pm, run_json, det):
    L: List[str] = ["<!-- draft generated by export_run.py; reviewed by hand -->", "", f"# {a.title}", "", a.one_line, ""]
    L += ["## What was tested", "", "The pitch below was given to the simulation as written (also in `seed.md`).", "",
          "> " + pitch.replace("\n", "\n> "), ""]
    L += ["## Who the crowd was", "", f"{a.crowd} The crowd is {counts['total']} AI personas written by the model from the "
          f"pitch, simulated for {run_json['rounds']} rounds.", ""]
    L += ["## What they said", ""]
    picks, seen = [], set()
    for want in ("would_sign_up", "would_not", "undecided"):
        for p in crowd_pa:
            if p.get("stance") == want and p.get("quote") and p.get("agent_id") not in seen:
                picks.append(p); seen.add(p.get("agent_id")); break
    for p in picks[:3]:
        L.append(f"> “{p['quote']}”\n> — {p.get('name')} ({STANCE_WORDS[p['stance']]})\n")
    L += [f"**{pct(share)} would sign up** ({counts['would_sign_up']} of {counts['total']}): "
          f"{counts['would_sign_up']} would sign up, {counts['would_not']} would not, {counts['undecided']} undecided.", ""]
    if objections:
        L += ["Top objection:", "", f"> “{objections[0]['quote']}”\n> — {objections[0]['agent']}", ""]
    L += ["## Can we trust it?", "", f"**Grade {gk}.** {meaning}", ""]
    n = trust.get("n_cases")
    if n is not None:
        L.append(f"The reality check ran the same setup on {n} past startups with known outcomes.")
    if trust.get("auc") is not None:
        ci = trust.get("auc_ci90")
        cis = f" (90% interval {ci[0]:.2f} to {ci[1]:.2f})" if isinstance(ci, (list, tuple)) and len(ci) == 2 else ""
        L.append(f"AUC {trust['auc']:.2f}{cis}; 0.50 is a coin flip and 1.00 is perfect.")
    if trust.get("stale"):
        L.append("Warning: the reality check was run with different settings, so it may not apply to this run.")
    if trust.get("message"):
        L.append(f"Reality-check message: {trust['message']}")
    if herd_val is not None:
        L.append(f"Herding index {herd_val:.2f} (higher means the crowd copied each other more).")
    else:
        L.append("Herding index: not enough interaction to measure.")
    L.append("")
    if modes:
        L += ["## Top risks and the cheapest test for each", ""]
        for m in modes:
            L += [f"{m['rank']}. **{m['title']}**. {m['why'].rstrip(' .')}. Cheapest test: {m['cheapest_test']}"]
        L.append("")
    if fix and best:
        L += ["## The fix we tried", "", f"{fix['description']}", "",
              f"Before: {pct(fix['before']['share_sign_up'])} would sign up. After: {pct(fix['after']['share_sign_up'])}. "
              f"Gain {fix['gain']:+.2f} against a noise margin of {fix['noise_margin']:.2f}. "
              f"Decision: **{'adopted' if fix['adopted'] else 'rejected'}**. {fix['reason']}",
              "", "See `crowd-before.svg` and `crowd-after.svg` (same people, matched by name).", ""]
    L += ["## Limits", "", "- A simulation is not real customers.",
          "- The crowd is AI personas written by the model from the pitch, not a sample of real people.",
          f"- The reality check used {n if n is not None else 'an unknown number of'} past startups; a small n means "
          "wide uncertainty."]
    if trust.get("contamination_note"):
        L.append(f"- {trust['contamination_note']}")
    L += ["", "## Files", "",
          "`seed.md`, `actions.jsonl`, `report.md`, `per_agent.json`, `verdict.json`, `trust_profile.json`, `premortem.json`, "
          "`interviews.json`, `prompts.jsonl`, `run.json`, `crowd*.svg`, `result-card.png`.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ExportError as ex:
        print(f"export_run: ERROR: {ex}", file=sys.stderr)
        sys.exit(2)
