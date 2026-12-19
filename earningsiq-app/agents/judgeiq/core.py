"""JudgeIQ: rubric-based mock judging panel.

Runware models read the pitch and return per-criterion scores, quotes, questions and advice as JSON.
Python then (1) verifies every evidence quote verbatim against the transcript, (2) caps unsupported high
scores, (3) computes weighted scores, (4) compares revisions. All output is simulated feedback, not
official judging. Generated media (voices/portraits) is separate from evidence of working functionality.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from integrations.runware_client import RunwareClient, RunwareError
from shared import config
from shared.schemas import parse_json_request, quote_in, with_json

DISCLAIMER = ("Simulated practice feedback from AI personas, not official judging results or a prediction of them. "
              "Generated voices/portraits are not evidence that your product works.")

DEFAULT_RUBRIC = {
    "name": "Generic hackathon rubric",
    "criteria": [
        {"id": "technical", "name": "Technical implementation", "weight": 30,
         "description": "Working, non-trivial implementation; real integrations; sound architecture."},
        {"id": "innovation", "name": "Innovation", "weight": 25,
         "description": "Novel idea or novel use of the sponsor technology."},
        {"id": "usefulness", "name": "Usefulness", "weight": 25,
         "description": "Clear user, real problem, evidence of demand or adoption."},
        {"id": "presentation", "name": "Presentation quality", "weight": 20,
         "description": "Clear story, live demo, concise and well-paced."},
    ],
}

PERSONAS = [
    {"id": "tech", "name": "Dr. Ada Okafor", "role": "Staff engineer judge", "voice_env": "JUDGE_VOICE_TECH",
     "focus": "technical depth, whether the demo really works, architecture, shortcuts hidden behind slides",
     "portrait": "professional portrait of a confident staff software engineer, warm studio lighting"},
    {"id": "product", "name": "Marcus Lee", "role": "Investor / product judge", "voice_env": "JUDGE_VOICE_PRODUCT",
     "focus": "who the customer is, market need, evidence of demand, business viability",
     "portrait": "professional portrait of a seasoned startup investor, neutral office background"},
    {"id": "story", "name": "Priya Raman", "role": "Design and communication judge",
     "voice_env": "JUDGE_VOICE_STORY",
     "focus": "story clarity, pacing, demo flow, what a non-expert audience would understand",
     "portrait": "professional portrait of a thoughtful design lead, bright modern studio"},
]

COVERAGE_PATTERNS = {  # heuristic only; never used for scoring
    "problem stated": r"\b(problem|pain|struggle|challenge|waste|today people)\b",
    "demo shown": r"\b(demo|watch|let me show|as you can see|live)\b",
    "architecture mentioned": r"\b(architecture|built with|stack|agent|api|model|database)\b",
    "users/market mentioned": r"\b(user|customer|market|audience|teams?)\b",
    "numbers or results": r"\b\d+(?:\.\d+)?\s*(?:%|x|ms|seconds?|minutes?|users?|credits?)",
    "closing ask": r"\b(try it|thank you|next steps?|we're asking|join us|available now)\b",
}


def coverage(transcript: str) -> dict:
    words = len(transcript.split())
    return {"words": words, "estimated_minutes_at_150wpm": round(words / 150, 1),
            "heuristic_topics_detected": {k: bool(re.search(p, transcript, re.I)) for k, p in COVERAGE_PATTERNS.items()},
            "note": "Keyword heuristics only; not used in scoring."}


def normalize_rubric(r: dict | None) -> dict:
    r = r or DEFAULT_RUBRIC
    crit = []
    for i, c in enumerate(r.get("criteria", [])):
        w = float(c.get("weight", 0))
        if w <= 0:
            continue
        crit.append({"id": str(c.get("id") or f"c{i+1}"), "name": c.get("name") or c.get("id") or f"Criterion {i+1}",
                     "weight": w, "description": c.get("description", "")})
    if not crit:
        raise ValueError("rubric needs at least one criterion with a positive weight")
    return {"name": r.get("name", "Custom rubric"), "criteria": crit}


def weighted(scores: dict[str, float | None], rubric: dict) -> float | None:
    """Weighted average on a 0-100 scale over criteria that have a score."""
    num = den = 0.0
    for c in rubric["criteria"]:
        s = scores.get(c["id"])
        if s is not None:
            num += s * c["weight"]
            den += c["weight"]
    return round(num / den * 10, 1) if den else None


def validate_persona(raw: dict, transcript: str, rubric: dict) -> dict:
    """Clamp scores, verify quotes verbatim, cap high scores that lack verified evidence."""
    out_scores, details, removed = {}, {}, 0
    rs = raw.get("scores", {}) if isinstance(raw.get("scores"), dict) else {}
    for c in rubric["criteria"]:
        item = rs.get(c["id"])
        if not isinstance(item, dict):
            out_scores[c["id"]] = None
            details[c["id"]] = {"score": None, "evidence": [], "rationale": "Judge did not score this criterion."}
            continue
        try:
            s = max(0.0, min(10.0, float(item.get("score"))))
        except (TypeError, ValueError):
            s = None
        ev_raw = [str(q) for q in (item.get("evidence") or []) if q]
        ev = [q for q in ev_raw if quote_in(q, transcript)]
        removed += len(ev_raw) - len(ev)
        capped = False
        if s is not None and s > 7 and not ev:
            s, capped = 7.0, True
        out_scores[c["id"]] = s
        details[c["id"]] = {"score": s, "evidence": ev, "rationale": str(item.get("rationale", ""))[:500],
                            "capped_for_missing_evidence": capped}
    return {"scores": out_scores, "details": details, "weighted_score": weighted(out_scores, rubric),
            "unverified_quotes_removed": removed,
            "unsupported_claims": [str(x) for x in raw.get("unsupported_claims", [])][:6],
            "missing_demonstrations": [str(x) for x in raw.get("missing_demonstrations", [])][:6],
            "follow_up_questions": [str(x) for x in raw.get("follow_up_questions", [])][:4],
            "improvements": [str(x) for x in raw.get("improvements", [])][:5],
            "spoken_feedback": str(raw.get("spoken_feedback", ""))[:1500]}


def judge_one(client: RunwareClient, persona: dict, transcript: str, rubric: dict, context: str) -> dict:
    system = (f"You are {persona['name']}, a {persona['role']} on a hackathon judging panel. Your focus: "
              f"{persona['focus']}. Judge ONLY what is in the transcript; do not credit claims that were not "
              "demonstrated. Be specific and constructively tough. Score each criterion 0-10. For each criterion give "
              "1-2 evidence quotes copied VERBATIM from the transcript (empty list if none) and a rationale. Return "
              '{"scores":{"<criterion id>":{"score":number,"evidence":[str],"rationale":str}},'
              '"unsupported_claims":[str],"missing_demonstrations":[str],"follow_up_questions":[str],'
              '"improvements":[str],"spoken_feedback":str} where spoken_feedback is 3-5 sentences, first person, '
              "in your voice.")
    user = json.dumps({"rubric": rubric["criteria"], "context": context, "transcript": transcript[:14000]})
    return validate_persona(client.chat_json(system, user), transcript, rubric)


# ---------- revision history (per sender + title) ----------
def _hist_path() -> Path:
    return config.CACHE_DIR / "judgeiq_history.json"


def _load_hist() -> dict:
    try:
        return json.loads(_hist_path().read_text())
    except (OSError, ValueError):
        return {}


def _save_hist(h: dict):
    try:
        _hist_path().parent.mkdir(parents=True, exist_ok=True)
        _hist_path().write_text(json.dumps(h))
    except OSError:
        pass


def compare(prev: dict | None, cur: dict) -> dict | None:
    if not prev:
        return None
    d = {"overall": None if prev.get("panel_score") is None or cur["panel_score"] is None
         else round(cur["panel_score"] - prev["panel_score"], 1), "criteria": {}}
    for cid, s in cur["criterion_averages"].items():
        p = prev.get("criterion_averages", {}).get(cid)
        d["criteria"][cid] = None if s is None or p is None else round(s - p, 1)
    return d


def evaluate(req: dict, sender: str = "anon", client: RunwareClient | None = None) -> dict:
    transcript = (req.get("transcript") or "").strip()
    if len(transcript.split()) < 40:
        raise ValueError("Please provide a transcript of at least ~40 words (paste the narration or captions).")
    rubric = normalize_rubric(req.get("rubric"))
    client = client or RunwareClient("judgeiq")
    result = {"title": req.get("title", "Untitled pitch"), "rubric": rubric, "coverage": coverage(transcript),
              "disclaimer": DISCLAIMER}
    if req.get("audio_url") or req.get("video_url"):
        result["media_note"] = ("Audio/video understanding via Runware is not verified in this build (no documented "
                                "speech-to-text API model). Judged the supplied transcript only.")
    if not client.available():
        result["status"] = "scoring_unavailable"
        result["note"] = "RUNWARE_API_KEY not set. Only heuristic coverage was computed; no scores are fabricated."
        return result
    panel = []
    for p in PERSONAS:
        try:
            r = judge_one(client, p, transcript, rubric, str(req.get("context", "")))
        except RunwareError as e:
            panel.append({"persona": p["name"], "role": p["role"], "error": str(e)})
            continue
        panel.append({"persona": p["name"], "role": p["role"], "persona_id": p["id"], **r})
    ok = [x for x in panel if "scores" in x]
    if not ok:
        result.update(status="error", panel=panel, note="All judges failed; see errors.")
        return result
    avgs = {}
    for c in rubric["criteria"]:
        vals = [x["scores"][c["id"]] for x in ok if x["scores"].get(c["id"]) is not None]
        avgs[c["id"]] = round(sum(vals) / len(vals), 2) if vals else None
    ws = [x["weighted_score"] for x in ok if x["weighted_score"] is not None]
    result.update(status="ok", panel=panel, criterion_averages=avgs,
                  panel_score=round(sum(ws) / len(ws), 1) if ws else None, scale="0-100, weighted by rubric")
    # revision comparison
    hist, key = _load_hist(), f"{sender}|{result['title']}"
    prev = req.get("previous") if isinstance(req.get("previous"), dict) else hist.get(key)
    result["comparison_to_previous"] = compare(prev, result)
    hist[key] = {"panel_score": result["panel_score"], "criterion_averages": avgs}
    _save_hist(hist)
    # optional media (opt-in to control spend)
    if req.get("spoken"):
        for x in ok:
            persona = next(p for p in PERSONAS if p["id"] == x["persona_id"])
            try:
                x["spoken_audio_url"] = client.tts(x["spoken_feedback"], voice=os.getenv(persona["voice_env"]))
            except RunwareError as e:
                x["spoken_audio_error"] = str(e)
    if req.get("portraits"):
        for x in ok:
            persona = next(p for p in PERSONAS if p["id"] == x["persona_id"])
            try:
                x["portrait_url"] = client.image(persona["portrait"])
            except RunwareError as e:
                x["portrait_error"] = str(e)
    return result


def render(r: dict) -> str:
    L = [f"# JudgeIQ mock panel: {r['title']}", f"_{r['disclaimer']}_", ""]
    cov = r["coverage"]
    L.append(f"Pitch length: {cov['words']} words (~{cov['estimated_minutes_at_150wpm']} min). "
             "Topics detected (heuristic): " + ", ".join(k for k, v in cov["heuristic_topics_detected"].items() if v))
    if r.get("media_note"):
        L.append(f"Note: {r['media_note']}")
    if r["status"] != "ok":
        L += ["", r.get("note", "Scoring unavailable.")]
        return "\n".join(L)
    crit = {c["id"]: c for c in r["rubric"]["criteria"]}
    L += ["", f"## Panel score: {r['panel_score']}/100 ({r['rubric']['name']})"]
    cmp = r.get("comparison_to_previous")
    if cmp:
        L.append(f"Change vs previous version: {cmp['overall']:+} overall" if cmp["overall"] is not None else "")
    for cid, avg in r["criterion_averages"].items():
        d = f" ({cmp['criteria'][cid]:+})" if cmp and cmp["criteria"].get(cid) is not None else ""
        L.append(f"- {crit[cid]['name']} (weight {crit[cid]['weight']:g}): {avg}/10{d}")
    for x in r["panel"]:
        L += ["", f"## {x['persona']}, {x['role']}"]
        if "error" in x:
            L.append(f"Failed: {x['error']}")
            continue
        L.append(f"Weighted score: {x['weighted_score']}/100")
        for cid, d in x["details"].items():
            ev = f" Evidence: \"{d['evidence'][0]}\"" if d["evidence"] else " No verified evidence quote."
            cap = " [capped at 7: no verified evidence]" if d.get("capped_for_missing_evidence") else ""
            L.append(f"- {crit[cid]['name']}: {d['score']}/10{cap}.{ev}")
        for title, key in (("Unsupported claims", "unsupported_claims"), ("Missing demonstrations", "missing_demonstrations"),
                           ("Questions you should expect", "follow_up_questions"), ("Improve", "improvements")):
            if x[key]:
                L.append(f"**{title}:** " + " | ".join(x[key]))
        for k, lab in (("spoken_audio_url", "Spoken feedback"), ("portrait_url", "Portrait (generated)")):
            if x.get(k):
                L.append(f"{lab}: {x[k]}")
    return "\n".join(L)


def handle(text: str, sender: str = "anon") -> str:
    req = parse_json_request(text) or {"transcript": text}
    try:
        res = evaluate(req, sender)
    except ValueError as e:
        return (f"{e}\n\nSend your pitch transcript, or JSON: {{\"transcript\":\"...\",\"title\":\"v1\","
                "\"rubric\":{\"criteria\":[{\"id\":\"tech\",\"name\":\"Technical\",\"weight\":40}]},"
                "\"spoken\":true,\"portraits\":false}. Re-send a revised transcript with the same title to compare scores.")
    return with_json(render(res), res)
