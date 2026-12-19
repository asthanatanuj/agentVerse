"""SubmitReady: structured pass/fail/unknown submission audit.

Objective checks (counts, formats, repo access, durations) are deterministic Python. Runware only interprets
unstructured evidence (rules text, demo transcript) and every AI finding must cite a verbatim quote or is
reported as unknown. The audit never asserts eligibility: it lists what was and was not verified.
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from integrations import github_client as gh
from integrations.runware_client import RunwareClient, RunwareError
from shared.schemas import FAIL, PASS, UNKNOWN, CheckResult, parse_json_request, quote_in, with_json

RULES_PATH = Path(__file__).parent / "rules" / "winterhack.json"


def load_rules(path: Path = RULES_PATH) -> dict:
    return json.loads(Path(path).read_text())


def probe_duration(target: str) -> float | None:
    """Duration in seconds from media metadata via ffprobe (local path or URL). None if unavailable."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                              "default=nw=1:nk=1", target], capture_output=True, text=True, timeout=60)
        return float(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


# ---------- individual checks ----------
def check_deadline(rules: dict, now: datetime | None = None) -> CheckResult:
    dl = rules.get("deadline")
    if not dl:
        return CheckResult("deadline", "Submission deadline", UNKNOWN, "No deadline configured.")
    now = now or datetime.now(timezone.utc)
    left = datetime.fromisoformat(dl) - now
    mins = int(left.total_seconds() // 60)
    if mins < 0:
        return CheckResult("deadline", "Submission deadline", FAIL, f"Deadline {dl} passed {-mins} min ago.",
                           "Contact organizers immediately about late submissions.")
    return CheckResult("deadline", "Submission deadline", PASS, f"{mins} min remain until {dl}.",
                       "Submit with buffer; do not wait for the last minutes.")


def check_repo(req: dict, rules: dict, get=gh.default_get) -> list[CheckResult]:
    url = req.get("repo_url")
    if not url:
        return [CheckResult("repo_url", "GitHub repository supplied", FAIL, "No repo_url provided.",
                            "Provide the repository URL.")]
    pr = gh.parse_repo(url)
    if not pr:
        return [CheckResult("repo_url", "GitHub repository supplied", FAIL, f"Not a GitHub repo URL: {url}")]
    st, meta = gh.repo_meta(*pr, get=get)
    if st is None:
        return [CheckResult("repo_access", "Repository accessible", UNKNOWN, "Network error contacting GitHub.",
                            "Retry; open the URL in a private window to confirm.")]
    if st == 404:
        return [CheckResult("repo_access", "Repository accessible", FAIL,
                            f"GitHub returned 404 for {pr[0]}/{pr[1]}: missing, misspelled or private.",
                            "Make the repo public or grant the organizers access.")]
    if st != 200 or not isinstance(meta, dict):
        return [CheckResult("repo_access", "Repository accessible", UNKNOWN, f"GitHub returned HTTP {st}.",
                            "Retry later (possible rate limit); set GITHUB_TOKEN.")]
    res = []
    private = bool(meta.get("private"))
    if rules.get("require_public_repo", True):
        res.append(CheckResult("repo_public", "Repository is public", FAIL if private else PASS,
                               f"private={private}", "Make the repository public." if private else ""))
    branch = req.get("branch") or meta.get("default_branch", "main")
    tree = gh.repo_tree(pr[0], pr[1], branch, get=get)
    if tree is None:
        res.append(CheckResult("repo_tree", "Repository contents readable", UNKNOWN,
                               f"Could not read file tree for branch {branch}.", "Confirm the branch exists."))
        return res
    res.append(CheckResult("repo_readme", "README present", PASS if any(
        re.fullmatch(r"readme(\.\w+)?", p, re.I) for p in tree) else FAIL,
        f"{len(tree)} files on branch {branch}.", "Add a README with setup and agent addresses."))
    if rules.get("forbid_committed_secret_files", True):
        pats = [re.compile(p, re.I) for p in rules.get("secret_file_patterns", [])]
        hits = [p for p in tree if any(r.search(p.split("/")[-1]) for r in pats)]
        res.append(CheckResult("repo_secrets", "No secret-like files committed (filenames only)",
                               FAIL if hits else PASS,
                               f"Matched: {hits[:5]}" if hits else "No matching filenames. File contents were not scanned.",
                               "Remove from history and rotate any exposed keys/seeds." if hits else
                               "Also grep the code for keys and agent seeds."))
    return res


def check_agents(req: dict, rules: dict, get=gh.default_get) -> list[CheckResult]:
    addrs = [a.strip() for a in req.get("agent_addresses", []) if a and a.strip()]
    mn = rules.get("min_agents", 1)
    res = [CheckResult("agent_count", f"At least {mn} distinct agent addresses",
                       PASS if len(set(addrs)) >= mn else FAIL,
                       f"{len(set(addrs))} distinct address(es) supplied.", "Add the missing agent addresses.")]
    for a in dict.fromkeys(addrs):
        if not gh.ADDR_RE.fullmatch(a):
            res.append(CheckResult(f"agent_format:{a[:14]}", "Agent address format", FAIL,
                                   f"'{a}' does not look like an agent1... address.", "Copy it from Agentverse."))
            continue
        st, _ = gh.agentverse_agent(a, get=get)
        if st == 200:
            res.append(CheckResult(f"agent_registered:{a[:14]}", "Agent registered (Almanac lookup)", PASS,
                                   f"{a} found."))
        elif st == 404:
            res.append(CheckResult(f"agent_registered:{a[:14]}", "Agent registered (Almanac lookup)", FAIL,
                                   f"{a} not found in Almanac.", "Start the agent with a mailbox and wait for registration."))
        else:
            res.append(CheckResult(f"agent_registered:{a[:14]}", "Agent registered (Almanac lookup)", UNKNOWN,
                                   f"Lookup returned {st}; this endpoint is unverified.",
                                   "Confirm Active status manually in Agentverse and via ASI:One search."))
    return res


def check_integrations(req: dict, rules: dict) -> list[CheckResult]:
    items = req.get("purchased_integrations", [])
    need = rules.get("min_purchased_integrations", 0)
    cands = rules.get("purchased_integrations_candidates", [need])
    n = len(items)
    if n >= need:
        status, ev = PASS, f"{n} purchased integration(s) listed (required {need})."
    elif n >= min(cands):
        status = UNKNOWN
        ev = f"{n} listed: meets {min(cands)} but not {need}. {rules.get('purchased_note', '')}"
    else:
        status, ev = FAIL, f"{n} listed; need at least {min(cands)}."
    res = [CheckResult("integration_count", "Purchased third-party integrations", status, ev,
                       "Confirm the required number with organizers." if status == UNKNOWN else
                       ("Purchase and integrate more." if status == FAIL else ""))]
    team = {m.strip().lower() for m in req.get("team_members", [])}
    missing = [i for i in items if not i.get("creator") or not i.get("name")]
    res.append(CheckResult("integration_attribution", "Each integration names agent and creator",
                           FAIL if missing else (PASS if items else UNKNOWN),
                           f"{len(missing)} missing name/creator." if missing else f"{n} attributed.",
                           "Add agent name and creator for each." if missing else ""))
    creators = [i["creator"].strip().lower() for i in items if i.get("creator")]
    if rules.get("require_distinct_creators", True) and creators:
        res.append(CheckResult("integration_distinct", "Integrations come from distinct creators",
                               PASS if len(set(creators)) == len(creators) else FAIL,
                               f"{len(set(creators))} distinct of {len(creators)}.",
                               "Replace duplicates with integrations from other participants."))
    own = [c for c in creators if c in team]
    if team and creators:
        res.append(CheckResult("integration_not_own", "No integration created by your own team",
                               FAIL if own else PASS, f"Own-team creators: {own}" if own else "None found.",
                               "Buy from another team." if own else ""))
    elif creators:
        res.append(CheckResult("integration_not_own", "No integration created by your own team", UNKNOWN,
                               "team_members not supplied.", "Provide team_members to run this check."))
    unproven = [i["name"] for i in items if not i.get("evidence_url") and not i.get("agent_address")]
    res.append(CheckResult("integration_evidence", "Evidence of purchase/real integration",
                           UNKNOWN if items else UNKNOWN,
                           f"No agent_address or evidence_url for: {unproven}" if unproven else
                           "Evidence references supplied; contents not verified by this audit.",
                           "Attach receipts/screenshots and show the real call in the demo."))
    return res


def check_video(req: dict, rules: dict, probe=probe_duration) -> CheckResult:
    target = req.get("demo_video_path") or req.get("demo_video_url")
    if not target:
        return CheckResult("video_duration", "Demo video duration", FAIL, "No demo video supplied.",
                           "Provide demo_video_url or demo_video_path.")
    secs = probe(target)
    mx, mn = rules.get("max_video_seconds"), rules.get("min_video_seconds")
    if secs is None:
        return CheckResult("video_duration", "Demo video duration", UNKNOWN,
                           "Could not read media metadata (ffprobe missing or URL not directly readable).",
                           "Check the duration manually.")
    ev = f"Duration {secs:.1f}s from media metadata."
    if mx is None and mn is None:
        return CheckResult("video_duration", "Demo video duration", UNKNOWN,
                           ev + " No length limit is configured, so compliance is unverifiable.",
                           "Confirm the video length requirement with organizers.")
    ok = (mx is None or secs <= mx) and (mn is None or secs >= mn)
    return CheckResult("video_duration", "Demo video duration", PASS if ok else FAIL, ev + f" Limits: min={mn}, max={mx}.",
                       "" if ok else "Re-edit to meet the limit.")


def check_video_content(req: dict, rules: dict, client: RunwareClient | None) -> list[CheckResult]:
    required = rules.get("required_video_content", [])
    tr = req.get("demo_transcript") or ""
    if not required:
        return []
    if not tr:
        return [CheckResult("video_content", "Demo video content", UNKNOWN,
                            "No transcript/narration supplied. Direct video analysis through Runware is unverified, "
                            "so supply demo_transcript (or a caption file).",
                            "Paste the narration/transcript to check required content.", kind="ai-interpreted")]
    if not client or not client.available():
        return [CheckResult("video_content", "Demo video content", UNKNOWN,
                            "RUNWARE_API_KEY not set; cannot interpret transcript.", kind="ai-interpreted")]
    out = []
    try:
        res = client.chat_json(
            "For each required item decide if the transcript explicitly shows it. For 'shown' items copy one verbatim "
            'quote from the transcript. Return {"items":[{"requirement":str,"shown":bool,"quote":str}]}.',
            json.dumps({"requirements": required, "transcript": tr[:12000]}))
    except RunwareError as e:
        return [CheckResult("video_content", "Demo video content", UNKNOWN, f"Runware error: {e}",
                            kind="ai-interpreted")]
    by = {i.get("requirement"): i for i in res.get("items", []) if isinstance(i, dict)}
    for r in required:
        i = by.get(r, {})
        if i.get("shown") and quote_in(str(i.get("quote", "")), tr):
            out.append(CheckResult(f"video:{r[:30]}", r, PASS, f'Transcript: "{i["quote"]}"',
                                   "Transcript evidence only; confirm visually.", kind="ai-interpreted"))
        else:
            out.append(CheckResult(f"video:{r[:30]}", r, UNKNOWN,
                                   "Not found with a verifiable quote in the transcript.",
                                   "Show this explicitly in the video.", kind="ai-interpreted"))
    return out


def extract_requirements(text: str, client: RunwareClient | None) -> dict:
    """Candidate requirements from official rules text. Always unconfirmed; every item needs a verbatim quote."""
    if not text:
        return {"status": "none", "items": []}
    if not client or not client.available():
        return {"status": "unavailable", "note": "RUNWARE_API_KEY not set", "items": []}
    try:
        res = client.chat_json(
            "Extract explicit submission requirements from the competition text. Do not infer. Return "
            '{"requirements":[{"requirement":str,"quote":str,"type":"count|format|deadline|content|other"}]} '
            "with quote copied verbatim.", text[:15000])
    except RunwareError as e:
        return {"status": "error", "note": str(e), "items": []}
    items = [r for r in res.get("requirements", []) if isinstance(r, dict) and quote_in(str(r.get("quote", "")), text)]
    return {"status": "ok", "items": items,
            "note": "AI-extracted candidates. Not official and not auto-checked; add confirmed ones to the rules file."}


# ---------- orchestration ----------
def audit(req: dict, rules: dict | None = None, client: RunwareClient | None = None, get=gh.default_get,
          probe=probe_duration, now: datetime | None = None) -> dict:
    rules = rules or load_rules()
    if isinstance(req.get("rules"), dict):
        rules = {**rules, **req["rules"]}
    client = client or RunwareClient("submitready")
    checks: list[CheckResult] = [check_deadline(rules, now)]
    checks += check_repo(req, rules, get)
    checks += check_agents(req, rules, get)
    checks += check_integrations(req, rules)
    checks.append(check_video(req, rules, probe))
    checks += check_video_content(req, rules, client)
    ext = extract_requirements(req.get("competition_text", ""), client)
    n = {s: sum(c.status == s for c in checks) for s in (PASS, FAIL, UNKNOWN)}
    verdict = ("BLOCKERS FOUND" if n[FAIL] else "NO FAILURES FOUND, BUT UNVERIFIED ITEMS REMAIN" if n[UNKNOWN]
               else "ALL CONFIGURED CHECKS PASSED")
    return {"rules": {"name": rules.get("name"), "official": rules.get("official", False),
                      "note": rules.get("source_note")},
            "verdict": verdict, "counts": n, "checks": [c.to_dict() for c in checks],
            "extracted_requirements": ext,
            "disclaimer": "This audit checks configured rules and supplied evidence only. It cannot confirm "
                          "eligibility; organizers decide. Confirm track limits, prize stacking and the number of "
                          "required purchased integrations with them."}


ICON = {PASS: "PASS", FAIL: "FAIL", UNKNOWN: "UNKNOWN"}


def render(rep: dict) -> str:
    L = [f"# SubmitReady audit: {rep['verdict']}",
         f"Pass {rep['counts']['pass']} | Fail {rep['counts']['fail']} | Unknown {rep['counts']['unknown']}",
         f"Rules: {rep['rules']['name']} (official: {rep['rules']['official']})", ""]
    for status in (FAIL, UNKNOWN, PASS):
        rows = [c for c in rep["checks"] if c["status"] == status]
        if rows:
            L.append(f"## {ICON[status]} ({len(rows)})")
            for c in rows:
                tag = " [AI-interpreted]" if c["kind"] == "ai-interpreted" else ""
                L.append(f"- **{c['title']}**{tag}: {c['evidence']}" + (f" -> Next: {c['next_step']}" if c["next_step"] and status != PASS else ""))
            L.append("")
    ex = rep["extracted_requirements"]
    if ex["items"]:
        L.append("## Candidate requirements found in the supplied text (unconfirmed, not auto-checked)")
        L += [f"- {i['requirement']} (\"{i['quote']}\")" for i in ex["items"]]
        L.append("")
    L.append(f"_{rep['disclaimer']}_")
    return "\n".join(L)


def parse_text_request(text: str) -> dict:
    req: dict = {"agent_addresses": list(dict.fromkeys(gh.ADDR_RE.findall(text)))}
    m = gh.GH_RE.search(text + " ")
    if m:
        req["repo_url"] = f"https://github.com/{m.group(1)}/{m.group(2)}"
    v = re.search(r"https?://\S+\.(?:mp4|mov|webm|mkv)\S*", text, re.I)
    if v:
        req["demo_video_url"] = v.group(0)
    return req


def handle(text: str) -> str:
    req = parse_json_request(text)
    if req is None:
        req = parse_text_request(text)
        if not req.get("repo_url") and not req["agent_addresses"]:
            return ("Send a GitHub URL, agent addresses and a demo video URL, or JSON: "
                    '{"repo_url":"...","agent_addresses":["agent1..."],"purchased_integrations":'
                    '[{"name":"X","creator":"Y","agent_address":"agent1..."}],"team_members":["you"],'
                    '"demo_video_url":"...","demo_transcript":"...","competition_text":"..."}')
    rep = audit(req)
    return with_json(render(rep), rep)
