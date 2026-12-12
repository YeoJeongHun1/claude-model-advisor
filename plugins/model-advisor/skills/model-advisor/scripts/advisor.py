#!/usr/bin/env python3
"""model-advisor: recommend (and optionally apply) Claude Code model + effort settings.

Subcommands
  scan        read the current Claude Code setup (read-only, secret-safe)
  recommend   recommendation + evidence for a plan / work types / preference
  orchestrate subagent line-up: model + effort per role, cross-vendor reference, Codex/Antigravity guidance (read-only)
  plan        build a change plan (diff) and save it to a file; prints a plan id
  apply       apply a saved plan after backup (requires --confirm <plan id>)
  backups     list backups
  rollback    restore a backup (latest by default)
  usage       local-only usage summary from Claude Code transcripts (needs --i-consent)
  check-data  validate the bundled data file and its age

Standard library only. Python 3.8+.
"""
import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DATA = HERE.parent / "data" / "data.json"

# Settings keys we read and print. Everything else in a settings file is left alone and never printed.
READ_KEYS = ["model", "effortLevel", "maxEffortLevel", "availableModels", "ultracode", "fallbackModel", "alwaysThinkingEnabled"]
# Environment variables whose *values* are model/effort names and safe to show.
ENV_ALLOW = ["ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_MODEL", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_SUBAGENT_MODEL",
             "CLAUDE_CODE_SUBAGENT_MODEL_FORCE", "CLAUDE_CODE_SUBAGENT_EFFORT", "ANTHROPIC_DEFAULT_OPUS_MODEL",
             "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_DEFAULT_FABLE_MODEL"]
# Credential variables: we only report whether they are set, never the value.
ENV_PRESENCE = ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"]
SAFE_VALUE = re.compile(r"^[A-Za-z0-9._:\-\[\]/]{1,80}$")
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
SAVEABLE_EFFORTS = ["low", "medium", "high", "xhigh"]  # `max` can't be saved in settings files
ALIAS = {"claude-fable-5-2": "fable", "claude-opus-5-5": "opus", "claude-sonnet-5-5": "sonnet", "claude-haiku-5-5": "haiku"}
SHORT = {"claude-fable-5-2": "Fable 5.2", "claude-opus-5-5": "Opus 5.5", "claude-sonnet-5-5": "Sonnet 5.5", "claude-haiku-5-5": "Haiku 5.5"}
COST_KEYS = {"cost_usd_per_task": "/task", "cost_usd_per_solved": "/solved task", "cost_usd_per_run": "/run",
             "cost_usd_per_attempt": "/attempt", "cost_usd_per_trial": "/trial", "cost_usd_per_passed": "/passed attempt"}
PLANS = ["free", "pro", "max", "ultra", "team_standard", "team_premium", "enterprise", "api"]
FABLE_CREDIT_PLANS = {"pro", "team_standard"}
AGENT_ROLES = [  # (work type, regex on name+description) — first match wins; exact role-agent names are matched before this
    ("review", r"review|audit|secur|verif|qa\b|lint|리뷰|검증|보안|점검|감사"),
    ("bugfix", r"\bfix|debug|bug|incident|버그|디버그|장애"),
    ("computer", r"computer[ -]?use|computer[ -]?operator|desktop|\bgui\b|컴퓨터 ?유즈|데스크톱|화면 ?조작"),
    ("browser", r"browser|playwright|selenium|puppeteer|\be2e\b|web ?test|브라우저|웹 ?테스트"),
    ("video_code", r"video[ -]?(maker|making|production|render|edit)|animation|motion ?graphic|remotion|영상 ?(제작|만들|편집)|애니메이션|모션"),
    ("vision", r"vision|image|screenshot|chart|visual|이미지|스크린샷|차트|시각"),
    ("longrun", r"refactor|migrat|architect|design|설계|이관|리팩터|마이그레이션"),
    ("knowledge", r"\bdoc|write|writer|summar|report|research|문서|요약|보고|작성|조사|리서치"),
    ("science", r"\bmath|science|scientif|statistic|data ?analy|analyst|수학|과학|통계|데이터 ?분석"),
    ("feature", r"implement|feature|구현|기능 ?개발"),
    ("bulk", r"explor|search|lookup|locate|grep|find|scan|index|탐색|검색|찾"),
    ("quick", r"quick|fast|simple|빠른|단순"),
]
SUBAGENT_WORKS = {"bulk", "computer", "browser"}  # roles that live in subagents; they don't set the main session model
VENDOR_NAME = {"anthropic": "Claude", "openai": "GPT", "google": "Gemini"}
TOOLS = ["claude", "codex", "antigravity", "all"]

T = {
    "ko": {
        "scan_title": "현재 Claude Code 설정", "files": "설정 파일", "missing": "없음", "keys": "읽은 값",
        "env": "환경변수(모델·effort 관련만)", "cred": "인증 변수", "set_hidden": "설정됨(값은 읽지 않음)", "unset": "없음",
        "agents": "서브에이전트", "inherit": "상속(미지정)", "warn": "주의", "version": "Claude Code 버전",
        "other_env": "그 밖의 env 항목 {n}개는 시크릿일 수 있어 출력하지 않음",
        "rec_title": "추천", "main": "기본 세팅(주 작업 기준)", "per_work": "작업별 권장", "why": "근거",
        "alt": "대안", "plan_note": "플랜 참고", "data_age": "데이터 기준일 {d} ({n}일 전)",
        "stale": "데이터가 {n}일 지났습니다. README 의 '데이터 갱신' 절차로 수치를 확인하세요.",
        "diff": "바뀔 내용", "nochange": "바꿀 것이 없습니다(이미 추천 세팅).", "plan_saved": "계획 저장: {p}\n계획 ID: {i}\n적용하려면 사용자 동의 후: apply --plan-file {p} --confirm {i}",
        "applied": "적용 완료. 백업: {b}\n되돌리기: rollback --backup {bid}", "rolled": "되돌리기 완료: {b}",
        "subagent_sug": "서브에이전트 제안", "keep": "유지(역할을 판단할 근거 없음)",
        "max_tip": "max 는 설정에 저장할 수 없어 xhigh 로 저장합니다. 필요할 때 세션에서 /effort max.",
        "fable_credit": "이 플랜에선 Fable 이 사용 크레딧(API 단가)으로 과금되어 대안으로 바꿨습니다. 원하면 /model fable.",
        "grade": "근거 강도", "orch_title": "서브에이전트 배치(역할별 모델·effort)",
        "cross": "회사 간 같은 조건 비교(참고 · 다른 도구에 맡길지 판단용)", "cross_none": "같은 조건으로 세 회사를 잰 공개 시험 없음",
        "budget": "AA 지수 · 과제당 ${} 이하 최고", "missing": "측정 없음",
        "existing": "지금 있는 서브에이전트와 맞추기", "use_agent": "적용하려면: plan ... --agent {n}=suggested",
        "no_agent": "이 역할의 서브에이전트가 없음 — 만들려면: plan ... --create-agent {r}",
        "codex_title": "Codex 안내(이 스킬은 Codex 파일을 만들거나 고치지 않음)",
        "agy_title": "Antigravity 안내(이 스킬은 Antigravity 파일을 만들거나 고치지 않음)",
        "tool_hint": "Codex · Antigravity 에서 같은 역할을 어떻게 설정하는지는 --tool all", "new_file": "새 파일",
        "exists": "이미 있는 파일입니다: {p} — 새로 만들지 않고 --agent {n}=suggested 로 model·effort 만 바꾸세요.",
        "main_session": "메인 세션",
    },
    "en": {
        "scan_title": "Current Claude Code setup", "files": "Settings files", "missing": "missing", "keys": "values read",
        "env": "Environment (model/effort only)", "cred": "Credential variables", "set_hidden": "set (value not read)", "unset": "not set",
        "agents": "Subagents", "inherit": "inherit (unset)", "warn": "Warnings", "version": "Claude Code version",
        "other_env": "{n} other env entries not shown (may be secrets)",
        "rec_title": "Recommendation", "main": "Default setup (primary work)", "per_work": "Per work type", "why": "why",
        "alt": "alternative", "plan_note": "Plan notes", "data_age": "Data as of {d} ({n} days ago)",
        "stale": "Data is {n} days old. Follow 'Updating the data' in the README.",
        "diff": "Changes", "nochange": "Nothing to change (already on the recommended setup).", "plan_saved": "Plan saved: {p}\nPlan ID: {i}\nAfter the user agrees: apply --plan-file {p} --confirm {i}",
        "applied": "Applied. Backup: {b}\nUndo: rollback --backup {bid}", "rolled": "Rolled back: {b}",
        "subagent_sug": "Subagent suggestions", "keep": "keep (no clear role)",
        "max_tip": "max can't be saved in settings; saving xhigh. Use /effort max per session.",
        "fable_credit": "On this plan Fable bills usage credits at API rates, so the alternative was used. Use /model fable if you want it.",
        "grade": "evidence", "orch_title": "Subagent line-up (model and effort per role)",
        "cross": "Same-condition cross-vendor comparison (reference, for deciding whether another vendor's tool should take the job)",
        "cross_none": "no public test measures all three vendors under the same conditions", "budget": "best AA index at <= ${} per task",
        "missing": "not measured", "existing": "Existing subagents", "use_agent": "to apply: plan ... --agent {n}=suggested",
        "no_agent": "no subagent for this role yet - to create one: plan ... --create-agent {r}",
        "codex_title": "Codex guidance (this skill never creates or edits Codex files)",
        "agy_title": "Antigravity guidance (this skill never creates or edits Antigravity files)",
        "tool_hint": "Use --tool all to see how to set the same roles in Codex and Antigravity", "new_file": "new file",
        "exists": "File already exists: {p} - instead of creating it, change model/effort with --agent {n}=suggested.",
        "main_session": "main session",
    },
}


# ------------------------------------------------------------------ helpers
def config_dir(args):
    if getattr(args, "config_dir", None):
        return Path(args.config_dir).expanduser()
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


def load_data(args):
    p = Path(args.data) if getattr(args, "data", None) else DEFAULT_DATA
    return json.loads(p.read_text(encoding="utf-8"))


def data_age(data):
    d = _dt.date.fromisoformat(data["as_of"])
    return d, (_dt.date.today() - d).days


def read_json(path):
    try:
        txt = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, None
    try:
        return json.loads(txt) if txt.strip() else {}, txt
    except json.JSONDecodeError as e:
        raise SystemExit("ERROR: {} is not valid JSON ({}). Nothing was changed.".format(path, e))


def sha(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def safe_val(v):
    return v if isinstance(v, str) and SAFE_VALUE.match(v) else "(hidden)"


def detect_indent(txt):
    if not txt:
        return 2
    m = re.search(r"\n( +)\S", txt)
    return len(m.group(1)) if m else 2


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = None
    if path.exists():
        mode = path.stat().st_mode & 0o777
    fd, tmp = tempfile.mkstemp(prefix=".model-advisor-", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    if mode is not None:
        os.chmod(tmp, mode)
    os.replace(tmp, path)


def parse_frontmatter(text):
    if not text.startswith("---"):
        return None, None, None
    lines = text.split("\n")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return None, None, None
    fm = {}
    for line in lines[1:end]:
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return fm, lines, end


def set_frontmatter(text, updates):
    fm, lines, end = parse_frontmatter(text)
    if fm is None:
        raise ValueError("no frontmatter")
    for key, val in updates.items():
        done = False
        for i in range(1, end):
            if re.match(r"^%s\s*:" % re.escape(key), lines[i]):
                lines[i] = "{}: {}".format(key, val)
                done = True
                break
        if not done:
            lines.insert(end, "{}: {}".format(key, val))
            end += 1
    return "\n".join(lines)


def find_agents(cfg, project):
    out = []
    dirs = [("user", cfg / "agents")]
    if project:
        p = Path(project).resolve()
        seen = set()
        for d in [p] + list(p.parents):
            a = d / ".claude" / "agents"
            if a.is_dir() and a.resolve() not in seen and a.resolve() != (cfg / "agents").resolve():
                seen.add(a.resolve())
                dirs.append(("project", a))
            if d == Path.home() or (d / ".git").exists():
                break
    for scope, d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.md")):
            try:
                fm, _, _ = parse_frontmatter(f.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            if fm is None:
                continue
            out.append({"scope": scope, "file": str(f), "name": fm.get("name") or f.stem,
                        "description": (fm.get("description") or "")[:140], "model": fm.get("model"), "effort": fm.get("effort")})
    return out


def claude_version():
    exe = shutil.which("claude")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=8).stdout
        m = re.search(r"(\d+\.\d+\.\d+)", out)
        return m.group(1) if m else None
    except Exception:
        return None


def vtuple(v):
    return tuple(int(x) for x in v.split("."))


def managed_paths():
    return [Path("/Library/Application Support/ClaudeCode/managed-settings.json"), Path("/etc/claude-code/managed-settings.json"),
            Path("C:/Program Files/ClaudeCode/managed-settings.json")]


# ------------------------------------------------------------------ scan
def do_scan(args, quiet=False):
    cfg = config_dir(args)
    project = Path(args.project).resolve() if args.project else Path.cwd()
    files = [("user", cfg / "settings.json"), ("project", project / ".claude" / "settings.json"),
             ("local", project / ".claude" / "settings.local.json")]
    res = {"config_dir": str(cfg), "files": [], "env": {}, "credentials": {}, "agents": [], "warnings": [], "other_env_count": 0}
    other_env = set()
    user_real = os.path.realpath(str(files[0][1]))
    for scope, path in files:
        if scope != "user" and os.path.realpath(str(path)) == user_real:
            continue  # project dir is the config dir's parent (e.g. running from $HOME)
        obj, _ = read_json(path)
        entry = {"scope": scope, "path": str(path), "exists": obj is not None, "values": {}}
        if obj is not None:
            for k in READ_KEYS:
                if k in obj:
                    entry["values"][k] = obj[k] if k != "availableModels" else [safe_val(x) for x in obj[k]] if isinstance(obj[k], list) else "(hidden)"
            ms = obj.get("modelSettings")
            if isinstance(ms, dict):
                entry["values"]["modelSettings"] = {safe_val(m): {kk: vv for kk, vv in (v or {}).items() if kk in ("effortLevel", "maxEffortLevel")}
                                                    for m, v in ms.items() if isinstance(v, dict)}
            env = obj.get("env")
            if isinstance(env, dict):
                for k, v in env.items():
                    if k in ENV_ALLOW:
                        res["env"]["{} ({})".format(k, scope)] = safe_val(v)
                    elif k in ENV_PRESENCE:
                        res["credentials"]["{} ({})".format(k, scope)] = True
                    else:
                        other_env.add(k)
        res["files"].append(entry)
    for k in ENV_ALLOW:
        if k in os.environ:
            res["env"]["{} (shell)".format(k)] = safe_val(os.environ[k])
    for k in ENV_PRESENCE:
        if os.environ.get(k):
            res["credentials"]["{} (shell)".format(k)] = True
    res["other_env_count"] = len(other_env)
    res["managed_settings"] = [str(p) for p in managed_paths() if p.exists()]
    res["agents"] = find_agents(cfg, project)
    res["claude_version"] = None if getattr(args, "no_version", False) else claude_version()
    # warnings
    W = res["warnings"]
    user = res["files"][0]["values"] if res["files"] and res["files"][0]["scope"] == "user" else {}
    if "effortLevel" in user:
        W.append("user settings has top-level effortLevel; Claude Code ignores it for Opus 5.5 / Sonnet 5.5 / Haiku 5.5 / Fable 5.2 - use modelSettings")
    for f in res["files"][1:]:
        if "model" in f["values"] or "effortLevel" in f["values"] or "modelSettings" in f["values"]:
            W.append("{} settings set model/effort and override user settings in this project".format(f["scope"]))
    if any(k.startswith("ANTHROPIC_MODEL") for k in res["env"]):
        W.append("ANTHROPIC_MODEL is set; it overrides the `model` key in every settings file")
    if any(k.startswith("CLAUDE_CODE_EFFORT_LEVEL") for k in res["env"]):
        W.append("CLAUDE_CODE_EFFORT_LEVEL is set; it overrides every saved effort level")
    if res["credentials"]:
        W.append("an API credential variable is set; Claude Code may bill the API instead of your subscription")
    if res["managed_settings"]:
        W.append("managed (organization) settings exist and take precedence")
    if any("maxEffortLevel" in f["values"] for f in res["files"]):
        W.append("maxEffortLevel caps effort")
    if not quiet:
        print_scan(res, args.lang) if args.format == "text" else print(json.dumps(res, ensure_ascii=False, indent=2))
    return res


def print_scan(res, lang):
    t = T[lang]
    print("# " + t["scan_title"])
    print("config: " + res["config_dir"])
    if res.get("claude_version"):
        print("{}: {}".format(t["version"], res["claude_version"]))
    print("\n## " + t["files"])
    for f in res["files"]:
        print("- {} `{}`: {}".format(f["scope"], f["path"], json.dumps(f["values"], ensure_ascii=False) if f["exists"] else t["missing"]))
    print("\n## " + t["env"])
    for k, v in res["env"].items():
        print("- {} = {}".format(k, v))
    if not res["env"]:
        print("- " + t["unset"])
    if res["other_env_count"]:
        print("- " + t["other_env"].format(n=res["other_env_count"]))
    print("\n## " + t["cred"])
    for k in res["credentials"]:
        print("- {}: {}".format(k, t["set_hidden"]))
    if not res["credentials"]:
        print("- " + t["unset"])
    print("\n## " + t["agents"] + " ({})".format(len(res["agents"])))
    for a in res["agents"]:
        print("- [{}] {} · model={} · effort={}".format(a["scope"], a["name"], a["model"] or t["inherit"], a["effort"] or "-"))
    if res["warnings"]:
        print("\n## " + t["warn"])
        for w in res["warnings"]:
            print("- " + w)


# ------------------------------------------------------------------ recommend
def cell(data, work, pref):
    for r in data["recommendations"]["matrix"]:
        if r["work"] == work and r["preference"] == pref:
            return r
    raise SystemExit("unknown work type or preference: {} / {}".format(work, pref))


def adjust(rec, plan, lang):
    """Return (model, effort, notes, swapped). Fable on plans where it bills usage credits -> alternative."""
    model, effort, notes = rec["model"], rec["effort"], []
    if model == "claude-fable-5-2" and plan in FABLE_CREDIT_PLANS:
        alt = rec.get("alternative") or {"model": "claude-opus-5-5", "effort": "xhigh"}
        model, effort = alt["model"], alt["effort"]
        notes.append(T[lang]["fable_credit"])
        return model, effort, notes, True
    return model, effort, notes, False


def evidence_lines(data, ids, lang="ko"):
    M = {m["id"]: m for m in data["measurements"]}
    C = {c["id"]: c for c in data["conditions"]}
    S = {s["id"]: s for s in data["sources"]}
    B = {b["id"]: b for b in data["benchmarks"]}
    out = []
    for i in ids:
        m = M.get(i)
        if not m:
            continue
        c = C.get(m["condition"], {})
        src = S.get(m.get("from_source") or (m.get("evidence") or [{}])[0].get("source") or c.get("source"), {})
        bench = c.get("chart_title") or B.get(c.get("benchmark"), {}).get("name") or c.get("id")
        if m.get("score") is None:
            val = (m.get("text_en") if lang == "en" else None) or m.get("text_ko") or m.get("status") or ""
        else:
            unit = {"%": "%", "elo": " Elo", "index": " (index)", "F1": " F1", "points": ""}.get(m["unit"], "")
            cost = next(((k, m[k]) for k in COST_KEYS if m.get(k) is not None), None)
            val = "{} {}: {}{}{}".format(SHORT.get(m.get("model"), m.get("model")), m.get("effort"), m["score"], unit,
                                         " · ${}{}".format(cost[1], COST_KEYS[cost[0]]) if cost else "")
        out.append({"id": i, "text": "{} — {}".format(bench, val), "condition": c.get("id"), "reported_by": c.get("reported_by"),
                    "url": src.get("url"), "checked_on": src.get("checked_on")})
    return out


def build_reco(args, data):
    lang = args.lang
    plan = args.plan
    works = [w.strip() for w in args.work.split(",") if w.strip()]
    valid = {w["id"] for w in data["recommendations"]["work_types"]}
    for w in works:
        if w not in valid:
            raise SystemExit("unknown work type '{}'. choose from: {}".format(w, ", ".join(sorted(valid))))
    if args.pref not in ("cost", "balanced", "accuracy"):
        raise SystemExit("--pref must be cost | balanced | accuracy")
    if plan not in PLANS:
        raise SystemExit("--plan must be one of: " + ", ".join(PLANS))
    reco = {"plan": plan, "preference": args.pref, "works": works, "items": [], "plan_notes": [], "blocked": None}
    if plan == "free":
        reco["blocked"] = next(r for r in data["recommendations"]["plan_rules"] if "free" in r["plans"])[lang if lang in ("ko", "en") else "ko"]
    for w in works:
        c = cell(data, w, args.pref)
        model, effort, notes, swapped = adjust(c, plan, lang)
        ev = (c.get("alt_evidence") or []) + c["evidence"] if swapped else c["evidence"] + (c.get("alt_evidence") or [])
        reco["items"].append({"work": w, "model": model, "effort": effort, "original": {"model": c["model"], "effort": c["effort"]},
                              "alternative": c.get("alternative"), "why": c["why_ko"] if lang == "ko" else c.get("why_en", c["why_ko"]),
                              "strength": c.get("strength"), "notes": notes, "evidence": evidence_lines(data, ev, lang)})
    for r in data["recommendations"]["plan_rules"]:
        if plan in r["plans"]:
            reco["plan_notes"].append(r.get(lang) or r["ko"])
    # bulk / computer / browser are subagent profiles: they never set the main session model
    main = next((it for it in reco["items"] if it["work"] not in SUBAGENT_WORKS), None)
    if main:
        reco["main"] = {"model": main["model"], "effort": main["effort"], "from": main["work"]}
    elif reco["items"]:
        reco["main"] = {"model": "claude-opus-5-5", "effort": "medium", "from": "default"}
    return reco


def print_reco(reco, data, lang):
    t = T[lang]
    d, n = data_age(data)
    print("# {} · plan={} · pref={}".format(t["rec_title"], reco["plan"], reco["preference"]))
    print(t["data_age"].format(d=d, n=n))
    if n > data.get("stale_after_days", 60):
        print("!! " + t["stale"].format(n=n))
    if reco.get("blocked"):
        print("!! " + reco["blocked"])
    m = reco.get("main")
    if m:
        print("\n## {}: {} · {}".format(t["main"], SHORT[m["model"]], m["effort"]))
    print("\n## " + t["per_work"])
    W = {w["id"]: w for w in data["recommendations"]["work_types"]}
    for it in reco["items"]:
        print("- {}: **{} · {}**{}".format(W[it["work"]]["ko" if lang == "ko" else "en"], SHORT[it["model"]], it["effort"],
                                           " ({}: {} · {})".format(t["alt"], SHORT[it["alternative"]["model"]], it["alternative"]["effort"]) if it.get("alternative") and it["alternative"]["model"] != it["model"] else ""))
        print("  {}: {}{}".format(t["why"], it["why"], "  [{}: {}]".format(t["grade"], it["strength"]) if it.get("strength") else ""))
        for note in it["notes"]:
            print("  ! " + note)
        for e in it["evidence"]:
            print("  · {} [{} · {}]".format(e["text"], e["reported_by"], e["url"]))
    if reco["plan_notes"]:
        print("\n## " + t["plan_note"])
        for p in reco["plan_notes"]:
            print("- " + p)


def do_recommend(args):
    data = load_data(args)
    reco = build_reco(args, data)
    if args.format == "json":
        print(json.dumps(reco, ensure_ascii=False, indent=2))
    else:
        print_reco(reco, data, args.lang)
    return reco


# ------------------------------------------------------------------ orchestrate (read-only)
def roles_table(data):
    return (data.get("orchestration") or {}).get("roles") or []


def find_role(data, key):
    key = key.strip().lower().replace("-", "_")
    for r in roles_table(data):
        if key in (r["role"], r["agent_name"].replace("-", "_")):
            return r
    return None


def cross_for(data, work):
    for c in (data.get("cross_vendor") or {}).get("work_types", []):
        if c["work"] == work:
            return c
    return None


def status_label(s, lang):
    return {"가능": "comparable", "부분": "partial", "불가": "not comparable"}.get(s, s) if lang == "en" else s


def cross_lines(data, work, lang):
    """Short, already-sourced lines: who leads under the same conditions (or why nothing is comparable)."""
    t = T[lang]
    c = cross_for(data, work)
    if not c:
        return []
    names = data["cross_vendor"]["model_names"]
    srcs = {s["id"]: s for s in data["sources"]}
    def nm(v, m):
        n = names.get(m, m)
        return n if n.lower().startswith(VENDOR_NAME[v].lower()) else "{} {}".format(VENDOR_NAME[v], n)

    def val(score, unit):
        if unit == "USD":
            return "${:,.0f}".format(score)
        return "{}{}".format(score, {"Elo": " Elo", "index": ""}.get(unit, "%" if unit.startswith("%") else ""))

    out = []
    for b in c["blocks"]:
        if b["kind"] == "not_comparable" or not b.get("top"):
            continue
        best = " · ".join("{}{} {}".format(nm(v, r["model"]), "" if r["effort"] in ("n/a", "default") else " " + r["effort"], val(r["score"], b["unit"]))
                          for v, r in sorted(b["best_by_vendor"].items(), key=lambda kv: -kv[1]["score"]))
        tag = "proxy" if b["kind"] == "proxy" else status_label(b["comparable"], lang)
        line = "{} [{} · {}]: {}".format(b["name"], b["operator"], tag, best)
        if b.get("missing"):
            line += " ({}: {})".format(t["missing"], ", ".join(b["missing"][:4]) + (" …" if len(b["missing"]) > 4 else ""))
        out.append({"text": line, "url": srcs.get(b["source"], {}).get("url")})
    for bt in c.get("budget_tops") or []:
        out.append({"text": "{}: {} {} {} (${}/task)".format(t["budget"].format(bt["cap_usd_per_task"]), nm(bt["vendor"], bt["model"]),
                                                          bt["effort"], bt["score"], bt["cost_usd_per_task"]),
                    "url": srcs.get("aa_index", {}).get("url")})
    if not out:
        out.append({"text": t["cross_none"] + (" — " + c["gaps_ko"][0] if c.get("gaps_ko") and lang == "ko" else ""), "url": None})
    return out


def build_orchestration(args, data):
    lang, plan = args.lang, args.plan
    if not roles_table(data):
        raise SystemExit("this data file has no orchestration roles")
    only = [x.strip() for x in (args.roles or "").split(",") if x.strip()]
    for x in only:
        if not find_role(data, x):
            raise SystemExit("unknown role '{}'. choose from: {}".format(x, ", ".join(r["role"] for r in roles_table(data))))
    wanted = {find_role(data, x)["role"] for x in only}
    cfg = config_dir(args)
    project = Path(args.project).resolve() if args.project else Path.cwd()
    agents = find_agents(cfg, project)
    sugg = agent_suggestions(agents, data, plan, args.pref, lang)
    out = {"plan": plan, "preference": args.pref, "tool": args.tool, "as_of": data["as_of"], "roles": [], "blocked": None,
           "main_session": None, "other_tools": None}
    if plan == "free":
        out["blocked"] = next(r for r in data["recommendations"]["plan_rules"] if "free" in r["plans"])[lang]
    for r in roles_table(data):
        if wanted and r["role"] not in wanted:
            continue
        c = cell(data, r["work"], args.pref)
        model, effort, notes, swapped = adjust(c, plan, lang)
        ev = (c.get("alt_evidence") or []) + c["evidence"] if swapped else c["evidence"]
        matched = [s["agent"]["name"] for s in sugg if s.get("role") == r["work"]]
        out["roles"].append({
            "role": r["role"], "label": r[lang] if lang in r else r["ko"], "work": r["work"], "agent_name": r["agent_name"],
            "model": model, "alias": ALIAS[model], "effort": effort, "strength": c.get("strength"),
            "why": c["why_ko"] if lang == "ko" else c.get("why_en", c["why_ko"]), "notes": notes,
            "evidence": evidence_lines(data, ev[:3], lang), "existing_agents": matched,
            "cross_vendor": cross_lines(data, r["work"], lang), "cross_status": (cross_for(data, r["work"]) or {}).get("status"),
            "codex": r.get("codex"), "antigravity": r.get("antigravity"),
            "agent_description": r["agent_description"], "agent_body": r["agent_body"]})
    out["existing"] = [{"name": s["agent"]["name"], "scope": s["agent"]["scope"], "now": {"model": s["agent"]["model"], "effort": s["agent"]["effort"]},
                        "role_work": s.get("role"), "suggested": {"model": ALIAS[s["model"]], "effort": s["effort"]} if s.get("role") else None}
                       for s in sugg]
    reco_main = cell(data, "feature", args.pref)
    m, e, _, _ = adjust(reco_main, plan, lang)
    out["main_session"] = {"model": ALIAS[m], "effort": e, "from": "feature"}
    if args.tool in ("codex", "antigravity", "all"):
        ot = data.get("other_tools") or {}
        out["other_tools"] = {k: ot[k] for k in ("codex", "antigravity") if k in ot and args.tool in (k, "all")}
    return out


def print_orchestration(o, data, lang):
    t = T[lang]
    srcs = {s["id"]: s for s in data["sources"]}
    d, n = data_age(data)
    print("# {} · plan={} · pref={}".format(t["orch_title"], o["plan"], o["preference"]))
    print(t["data_age"].format(d=d, n=n))
    if n > data.get("stale_after_days", 60):
        print("!! " + t["stale"].format(n=n))
    if o.get("blocked"):
        print("!! " + o["blocked"])
    note = data["orchestration"].get("note_" + lang) or data["orchestration"]["note_ko"]
    print(note)
    print("{}: {} · {}".format(t["main_session"], o["main_session"]["model"], o["main_session"]["effort"]))
    for r in o["roles"]:
        print("\n## {} ({}) -> {} · {}  [{}: {}]".format(r["label"], r["role"], r["alias"], r["effort"], t["grade"], r["strength"] or "-"))
        print("  {}: {}".format(t["why"], r["why"]))
        for note in r["notes"]:
            print("  ! " + note)
        for e in r["evidence"]:
            print("  · {} [{} · {}]".format(e["text"], e["reported_by"], e["url"]))
        if r["existing_agents"]:
            for name in r["existing_agents"]:
                print("  > {}: {}".format(name, t["use_agent"].format(n=name)))
        else:
            print("  > " + t["no_agent"].format(r=r["role"]))
        print("  {} ({}):".format(t["cross"], status_label(r["cross_status"], lang) or "-"))
        for c in r["cross_vendor"]:
            print("    - {}{}".format(c["text"], " <{}>".format(c["url"]) if c.get("url") else ""))
    if o["existing"]:
        print("\n# " + t["existing"])
        for s in o["existing"]:
            sug = "{} · {}".format(s["suggested"]["model"], s["suggested"]["effort"]) if s["suggested"] else t["keep"]
            print("- [{}] {} (now {}/{}) -> {} [{}]".format(s["scope"], s["name"], s["now"]["model"] or "inherit", s["now"]["effort"] or "-",
                                                         sug, s["role_work"] or "-"))
    ot = o.get("other_tools")
    if not ot:
        print("\n" + t["tool_hint"])
        return
    if "codex" in ot:
        cx = ot["codex"]
        print("\n# " + t["codex_title"])
        print("files: {} · {}".format(cx["files"], srcs.get(cx["source"], {}).get("url")))
        print(cx["keys_ko"])
        for nline in cx.get("notes_ko", []):
            print("! " + nline)
        print("{}: model = \"{}\" · model_reasoning_effort = \"{}\" (~/.codex/config.toml)".format(t["main_session"], cx["main"]["model"], cx["main"]["effort"]))
        for r in o["roles"]:
            c = r.get("codex")
            if not c:
                continue
            print("\n# .codex/agents/{}.toml  [{}: {}]".format(r["agent_name"], t["grade"], c["grade"]))
            print('name = "{}"'.format(r["agent_name"].replace("-", "_")))
            print('description = "{}"'.format(r["agent_description"].replace('"', "'")))
            print('model = "{}"'.format(c["model"]))
            print('model_reasoning_effort = "{}"'.format(c["effort"]))
            print('developer_instructions = """{}"""'.format(r["agent_body"]))
    if "antigravity" in ot:
        ag = ot["antigravity"]
        print("\n# " + t["agy_title"])
        print("files: {} · {}".format(ag["files"], srcs.get(ag["source"], {}).get("url")))
        print(ag["keys_ko"])
        for nline in ag.get("notes_ko", []):
            print("! " + nline)
        print("{}: {}".format(t["main_session"], ag["main"]["model"]))
        for r in o["roles"]:
            a = r.get("antigravity") or {}
            print("- {} ({}): {}  [{}: {}]".format(r["label"], r["role"], a.get("setting_ko"), t["grade"], a.get("grade")))


def do_orchestrate(args):
    data = load_data(args)
    o = build_orchestration(args, data)
    if args.format == "json":
        print(json.dumps(o, ensure_ascii=False, indent=2))
    else:
        print_orchestration(o, data, args.lang)
    return o


def render_agent(role, model, effort, as_of):
    desc = role["agent_description"].replace("\\", "\\\\").replace('"', '\\"')
    return ("---\nname: {}\ndescription: \"{}\"\nmodel: {}\neffort: {}\n"
            "# model/effort suggested by model-advisor from benchmark data as of {}; edit freely\n---\n\n{}\n").format(
        role["agent_name"], desc, model, effort, as_of, role["agent_body"])


# ------------------------------------------------------------------ plan / apply / rollback
def agent_suggestions(agents, data, plan, pref, lang):
    out = []
    for a in agents:
        text = "{} {}".format(a["name"], a["description"]).lower()
        own = find_role(data, a["name"]) if roles_table(data) else None
        role = own["work"] if own else next((w for w, rx in AGENT_ROLES if re.search(rx, text)), None)
        if role and not any(c["work"] == role for c in data["recommendations"]["matrix"]):
            role = None
        if not role:
            out.append({"agent": a, "role": None})
            continue
        c = cell(data, role, pref)
        model, effort, notes, _ = adjust(c, plan, lang)
        out.append({"agent": a, "role": role, "model": model, "effort": effort, "notes": notes})
    return out


def do_plan(args):
    data = load_data(args)
    lang = args.lang
    t = T[lang]
    reco = build_reco(args, data)
    if reco.get("blocked"):
        raise SystemExit(reco["blocked"])
    cfg = config_dir(args)
    user_path = cfg / "settings.json"
    obj, _ = read_json(user_path)
    obj = obj or {}
    changes = []
    tips = []
    main = reco["main"]
    want_model = ALIAS[main["model"]]
    if obj.get("model") != want_model and not args.keep_model:
        changes.append({"file": str(user_path), "kind": "json", "key": "model", "before": obj.get("model"), "after": want_model})
    per_model = {}
    for it in ([{"model": main["model"], "effort": main["effort"]}] + ([] if args.only_main else reco["items"])):
        if it["model"] not in per_model:
            per_model[it["model"]] = it["effort"]
    ms = obj.get("modelSettings") if isinstance(obj.get("modelSettings"), dict) else {}
    for mid, eff in per_model.items():
        if eff not in SAVEABLE_EFFORTS:
            tips.append(t["max_tip"])
            eff = "xhigh"
        before = (ms.get(mid) or {}).get("effortLevel") if isinstance(ms.get(mid), dict) else None
        if before != eff:
            changes.append({"file": str(user_path), "kind": "json", "key": "modelSettings.{}.effortLevel".format(mid), "before": before, "after": eff})
    # subagents: only those the user named with --agent NAME=model:effort or NAME=suggested
    project = Path(args.project).resolve() if args.project else Path.cwd()
    agents = find_agents(cfg, project)
    sugg = agent_suggestions(agents, data, args.plan, args.pref, lang)
    for spec in args.agent or []:
        name, _, val = spec.partition("=")
        match = [s for s in sugg if s["agent"]["name"] == name]
        if not match:
            raise SystemExit("agent not found: " + name)
        s = match[0]
        if val in ("", "suggested"):
            if not s.get("role"):
                raise SystemExit("no suggestion for agent {}; pass NAME=model:effort".format(name))
            model, effort = ALIAS[s["model"]], s["effort"]
        else:
            model, _, effort = val.partition(":")
        if effort and effort not in EFFORTS:
            raise SystemExit("bad effort for {}: {}".format(name, effort))
        a = s["agent"]
        for key, new in (("model", model), ("effort", effort)):
            if new and a.get(key) != new:
                changes.append({"file": a["file"], "kind": "frontmatter", "key": key, "before": a.get(key), "after": new})
    # new role subagents: only the roles the user named with --create-agent ROLE[=model:effort]
    agent_dir = (cfg / "agents") if args.agent_scope == "user" else (project / ".claude" / "agents")
    for spec in args.create_agent or []:
        rid, _, val = spec.partition("=")
        role = find_role(data, rid) if roles_table(data) else None
        if not role:
            raise SystemExit("unknown role '{}'. choose from: {}".format(rid, ", ".join(r["role"] for r in roles_table(data))))
        if val:
            model, _, effort = val.partition(":")
        else:
            c = cell(data, role["work"], args.pref)
            m, effort, notes, _ = adjust(c, args.plan, lang)
            model = ALIAS[m]
            tips.extend(notes)
        if model not in set(ALIAS.values()) | set(ALIAS) | {"inherit"}:
            raise SystemExit("bad model for {}: {}".format(rid, model))
        if effort not in EFFORTS:
            raise SystemExit("bad effort for {}: {}".format(rid, effort))
        path = agent_dir / (role["agent_name"] + ".md")
        if path.exists() or any(a["name"] == role["agent_name"] for a in agents):
            raise SystemExit(t["exists"].format(p=path if path.exists() else role["agent_name"], n=role["agent_name"]))
        changes.append({"file": str(path), "kind": "create", "key": "(" + t["new_file"] + ")", "before": None,
                        "after": "model: {} · effort: {}".format(model, effort), "content": render_agent(role, model, effort, data["as_of"])})
    plan = {"version": 1, "created": _dt.datetime.now().isoformat(timespec="seconds"), "config_dir": str(cfg),
            "inputs": {"plan": args.plan, "work": reco["works"], "pref": args.pref}, "changes": changes, "tips": sorted(set(tips)),
            "base_hashes": {f: sha(Path(f)) for f in sorted({c["file"] for c in changes})}}
    canon = json.dumps({"changes": changes, "base": plan["base_hashes"]}, sort_keys=True, ensure_ascii=False)
    plan["plan_id"] = hashlib.sha256(canon.encode()).hexdigest()[:10]
    print("# " + t["diff"])
    if not changes:
        print(t["nochange"])
    for c in changes:
        print("- {} :: {}: {} -> {}".format(c["file"], c["key"], json.dumps(c["before"]), json.dumps(c["after"], ensure_ascii=False)))
        if c["kind"] == "create":
            for line in c["content"].rstrip("\n").split("\n"):
                print("    + " + line)
    for tip in plan["tips"]:
        print("! " + tip)
    print("\n# " + t["subagent_sug"])
    for s in sugg:
        a = s["agent"]
        if s.get("role"):
            print("- {} (now {}/{}) -> {} · {}  [{}]  use: --agent {}=suggested".format(a["name"], a["model"] or "inherit", a["effort"] or "-",
                                                                                   SHORT[s["model"]], s["effort"], s["role"], a["name"]))
        else:
            print("- {} (now {}/{}) -> {}".format(a["name"], a["model"] or "inherit", a["effort"] or "-", t["keep"]))
    scan = do_scan(argparse.Namespace(config_dir=args.config_dir, project=args.project, lang=lang, format="json", no_version=True), quiet=True)
    if scan["warnings"]:
        print("\n# " + t["warn"])
        for w in scan["warnings"]:
            print("- " + w)
    if changes:
        out = Path(args.out) if args.out else Path(tempfile.gettempdir()) / "model-advisor-plan-{}.json".format(plan["plan_id"])
        out.write_text(json.dumps(plan, ensure_ascii=False, indent=2))
        print("\n" + t["plan_saved"].format(p=out, i=plan["plan_id"]))
    return plan


def backup_root(cfg):
    return cfg / "model-advisor" / "backups"


def make_backup(cfg, files, label):
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    bdir = backup_root(cfg) / "{}-{}".format(stamp, label)
    n = 1
    while bdir.exists():
        n += 1
        bdir = backup_root(cfg) / "{}-{}-{}".format(stamp, label, n)
    (bdir / "files").mkdir(parents=True)
    try:
        os.chmod(bdir.parent, 0o700)
        os.chmod(bdir, 0o700)
    except OSError:
        pass
    manifest = {"created": _dt.datetime.now().isoformat(timespec="seconds"), "label": label, "entries": []}
    for i, f in enumerate(sorted(set(files))):
        p = Path(f)
        e = {"path": str(p), "existed": p.exists(), "sha_before": sha(p), "backup_file": None, "sha_after": None}
        if p.exists():
            dst = bdir / "files" / "{}.bak".format(i)
            shutil.copy2(p, dst)
            os.chmod(dst, 0o600)
            e["backup_file"] = str(dst)
        manifest["entries"].append(e)
    return bdir, manifest


def write_manifest(bdir, manifest):
    (bdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    os.chmod(bdir / "manifest.json", 0o600)


def set_path(obj, dotted, value):
    parts = dotted.split(".")
    if parts[0] == "modelSettings":
        mid = ".".join(parts[1:-1])
        ms = obj.setdefault("modelSettings", {})
        ent = ms.setdefault(mid, {})
        ent[parts[-1]] = value
    else:
        obj[dotted] = value


def do_apply(args):
    t = T[args.lang]
    plan = json.loads(Path(args.plan_file).read_text(encoding="utf-8"))
    if args.confirm != plan.get("plan_id"):
        raise SystemExit("ERROR: --confirm must equal the plan id shown to the user ({}). Nothing was changed.".format(plan.get("plan_id")))
    cfg = config_dir(args)
    if str(cfg) != plan["config_dir"]:
        raise SystemExit("ERROR: plan was made for {} but config dir is {}. Nothing was changed.".format(plan["config_dir"], cfg))
    for f, h in plan["base_hashes"].items():
        if sha(Path(f)) != h:
            raise SystemExit("ERROR: {} changed since the plan was made. Run `plan` again. Nothing was changed.".format(f))
    files = sorted({c["file"] for c in plan["changes"]})
    bdir, manifest = make_backup(cfg, files, "apply-" + plan["plan_id"])
    write_manifest(bdir, manifest)  # write early so a crash still leaves a usable backup
    try:
        by_file = {}
        for c in plan["changes"]:
            by_file.setdefault(c["file"], []).append(c)
        for f, chs in by_file.items():
            p = Path(f)
            if chs[0]["kind"] == "json":
                obj, txt = read_json(p)
                obj = obj if obj is not None else {}
                for c in chs:
                    set_path(obj, c["key"], c["after"])
                atomic_write(p, json.dumps(obj, ensure_ascii=False, indent=detect_indent(txt)) + "\n")
            elif chs[0]["kind"] == "create":
                if p.exists():
                    raise SystemExit("ERROR: {} appeared after the plan was made. Nothing was changed.".format(p))
                atomic_write(p, chs[0]["content"])
            else:
                text = p.read_text(encoding="utf-8")
                atomic_write(p, set_frontmatter(text, {c["key"]: c["after"] for c in chs}))
    except Exception:
        restore(manifest, force=True)
        raise
    for e in manifest["entries"]:
        e["sha_after"] = sha(Path(e["path"]))
    manifest["plan"] = plan
    write_manifest(bdir, manifest)
    print(t["applied"].format(b=bdir, bid=bdir.name))
    return bdir


def restore(manifest, force=False):
    conflicts = [e["path"] for e in manifest["entries"] if e.get("sha_after") and sha(Path(e["path"])) != e["sha_after"]]
    if conflicts and not force:
        raise SystemExit("ERROR: changed after apply: {}. Re-run with --force to restore anyway (a safety backup is made first).".format(", ".join(conflicts)))
    for e in manifest["entries"]:
        p = Path(e["path"])
        if e["existed"]:
            atomic_write(p, Path(e["backup_file"]).read_text(encoding="utf-8"))
            if sha(p) != e["sha_before"]:
                raise SystemExit("ERROR: restore verification failed for " + str(p))
        elif p.exists():
            p.unlink()


def list_backups(cfg):
    root = backup_root(cfg)
    if not root.is_dir():
        return []
    return sorted([d for d in root.iterdir() if (d / "manifest.json").exists()], key=lambda d: d.name)


def do_backups(args):
    for d in list_backups(config_dir(args)):
        m = json.loads((d / "manifest.json").read_text())
        print("{}  {}  files={}".format(d.name, m.get("label"), len(m["entries"])))


def do_rollback(args):
    t = T[args.lang]
    cfg = config_dir(args)
    bks = [d for d in list_backups(cfg) if not d.name.split("-", 2)[-1].startswith("pre-rollback")]
    if not bks:
        raise SystemExit("no backups found")
    target = bks[-1] if not args.backup else backup_root(cfg) / args.backup
    if not (target / "manifest.json").exists():
        raise SystemExit("backup not found: " + str(target))
    manifest = json.loads((target / "manifest.json").read_text())
    safety, sm = make_backup(cfg, [e["path"] for e in manifest["entries"]], "pre-rollback")
    for e in sm["entries"]:
        e["sha_after"] = e["sha_before"]
    write_manifest(safety, sm)
    restore(manifest, force=args.force)
    print(t["rolled"].format(b=target))


# ------------------------------------------------------------------ usage (local only, explicit consent)
def do_usage(args):
    if not args.i_consent:
        raise SystemExit("usage reads your local Claude Code transcripts to count models/effort/tokens. "
                         "Nothing leaves this machine and no message text is printed. Re-run with --i-consent after the user agrees.")
    cfg = config_dir(args)
    root = cfg / "projects"
    since = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=args.days)
    agg, seen, files = {}, set(), 0
    for f in root.rglob("*.jsonl") if root.is_dir() else []:
        files += 1
        try:
            fh = f.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"assistant"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "assistant" or not isinstance(d.get("message"), dict):
                    continue
                ts = d.get("timestamp")
                try:
                    when = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None
                except ValueError:
                    when = None
                if when and when < since:
                    continue
                msg = d["message"]
                rid = d.get("requestId") or msg.get("id")
                if rid in seen:
                    continue
                seen.add(rid)
                model = msg.get("model") or "?"
                if model.startswith("<"):
                    continue
                key = (model, d.get("effort") or "-", "subagent" if d.get("isSidechain") else "main")
                u = msg.get("usage") or {}
                a = agg.setdefault(key, {"requests": 0, "output_tokens": 0, "input_tokens": 0, "cache_read": 0})
                a["requests"] += 1
                a["output_tokens"] += int(u.get("output_tokens") or 0)
                a["input_tokens"] += int(u.get("input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
                a["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
    total_out = sum(v["output_tokens"] for v in agg.values()) or 1
    rows = sorted(agg.items(), key=lambda kv: -kv[1]["output_tokens"])
    if args.format == "json":
        print(json.dumps({"days": args.days, "files_scanned": files,
                          "rows": [{"model": k[0], "effort": k[1], "role": k[2], **v, "output_share": round(v["output_tokens"] / total_out, 3)} for k, v in rows]},
                         indent=2))
        return
    print("# usage (last {} days, local only, {} transcript files)".format(args.days, files))
    print("| model | effort | role | requests | output tokens | share |")
    print("|---|---|---|---:|---:|---:|")
    for (m, e, r), v in rows:
        print("| {} | {} | {} | {} | {} | {:.1%} |".format(m, e, r, v["requests"], v["output_tokens"], v["output_tokens"] / total_out))


def do_check_data(args):
    data = load_data(args)
    d, n = data_age(data)
    ids = {m["id"] for m in data["measurements"]}
    bad = [e for r in data["recommendations"]["matrix"] for e in r["evidence"] + r.get("alt_evidence", []) if e not in ids]
    works = {w["id"] for w in data["recommendations"]["work_types"]}
    cells = {(c["work"], c["preference"]) for c in data["recommendations"]["matrix"]}
    holes = ["{}/{}".format(w, p) for w in sorted(works) for p in ("cost", "balanced", "accuracy") if (w, p) not in cells]
    srcs = {s["id"] for s in data["sources"]}
    roles = roles_table(data)
    bad_roles = [r["role"] for r in roles if r["work"] not in works]
    bad_src = sorted({c["source"] for c in data["conditions"] if c.get("source") and c["source"] not in srcs}
                     | {b["source"] for cv in (data.get("cross_vendor") or {}).get("work_types", []) for b in cv["blocks"] if b["source"] not in srcs})
    print("as_of={} age_days={} stale_after={} measurements={} matrix_cells={} missing_evidence={} matrix_holes={} roles={} bad_roles={} missing_sources={}".format(
        d, n, data.get("stale_after_days"), len(ids), len(data["recommendations"]["matrix"]), len(bad), len(holes), len(roles),
        len(bad_roles), len(bad_src)))
    for x in bad + holes + bad_roles + bad_src:
        print("  ! " + x)
    if bad or holes or bad_roles or bad_src or n > data.get("stale_after_days", 60):
        sys.exit(2)


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(prog="advisor.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-dir", help="Claude Code config dir (default: $CLAUDE_CONFIG_DIR or ~/.claude)")
    ap.add_argument("--data", help="path to data.json (default: bundled)")
    ap.add_argument("--lang", choices=["ko", "en"], default=os.environ.get("MODEL_ADVISOR_LANG", "ko"))
    sp = ap.add_subparsers(dest="cmd", required=True)

    s = sp.add_parser("scan"); s.add_argument("--project"); s.add_argument("--format", choices=["text", "json"], default="text"); s.add_argument("--no-version", action="store_true")
    for name in ("recommend", "plan"):
        r = sp.add_parser(name)
        r.add_argument("--plan", required=True, choices=PLANS)
        r.add_argument("--work", required=True, help="comma list, first = primary: quick,feature,bugfix,longrun,review,knowledge,bulk,"
                                                     "computer,browser,video_code,vision,science")
        r.add_argument("--pref", required=True, choices=["cost", "balanced", "accuracy"])
        r.add_argument("--format", choices=["text", "json"], default="text")
        r.add_argument("--project")
        if name == "plan":
            r.add_argument("--agent", action="append", help="NAME=suggested or NAME=model:effort (repeatable)")
            r.add_argument("--create-agent", action="append", help="ROLE or ROLE=model:effort - create a new role subagent file (repeatable)")
            r.add_argument("--agent-scope", choices=["user", "project"], default="user", help="where --create-agent writes (default: user)")
            r.add_argument("--only-main", action="store_true", help="only set the main model and its effort")
            r.add_argument("--keep-model", action="store_true", help="do not change the `model` key")
            r.add_argument("--out", help="where to save the plan JSON")
    o = sp.add_parser("orchestrate")
    o.add_argument("--plan", required=True, choices=PLANS)
    o.add_argument("--pref", choices=["cost", "balanced", "accuracy"], default="balanced")
    o.add_argument("--roles", help="comma list of roles (default: all)")
    o.add_argument("--tool", choices=TOOLS, default="claude", help="also print Codex / Antigravity guidance (never written)")
    o.add_argument("--format", choices=["text", "json"], default="text")
    o.add_argument("--project")
    a = sp.add_parser("apply"); a.add_argument("--plan-file", required=True); a.add_argument("--confirm", required=True)
    sp.add_parser("backups")
    rb = sp.add_parser("rollback"); rb.add_argument("--backup"); rb.add_argument("--force", action="store_true")
    u = sp.add_parser("usage"); u.add_argument("--i-consent", action="store_true"); u.add_argument("--days", type=int, default=30); u.add_argument("--format", choices=["text", "json"], default="text")
    sp.add_parser("check-data")
    args = ap.parse_args(argv)
    {"scan": do_scan, "recommend": do_recommend, "orchestrate": do_orchestrate, "plan": do_plan, "apply": do_apply, "backups": do_backups,
     "rollback": do_rollback, "usage": do_usage, "check-data": do_check_data}[args.cmd](args)


if __name__ == "__main__":
    main()
