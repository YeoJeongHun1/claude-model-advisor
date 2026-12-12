#!/usr/bin/env python3
"""End-to-end tests for advisor.py. Every test runs against a throw-away HOME, never your real ~/.claude.

Run:  python3 tests/test_advisor.py
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "plugins" / "model-advisor" / "skills" / "model-advisor" / "scripts" / "advisor.py"
FAKE_SECRET = "FAKE_SECRET_VALUE_DO_NOT_PRINT"  # deliberately not shaped like a real token

SETTINGS = {
    "model": "sonnet",
    "effortLevel": "high",
    "permissions": {"allow": ["Bash(ls)"]},
    "env": {"ANTHROPIC_API_KEY": FAKE_SECRET, "MY_PRIVATE_THING": FAKE_SECRET, "CLAUDE_CODE_SUBAGENT_MODEL": "haiku"},
    "modelSettings": {"claude-sonnet-5-5": {"effortLevel": "low"}},
}
AGENTS = {
    "explorer.md": "---\nname: explorer\ndescription: Search the codebase and locate files\ntools: Read, Grep\n---\n\nYou find files.\n",
    "reviewer.md": "---\nname: reviewer\ndescription: Review diffs for bugs and security issues\nmodel: sonnet\n---\n\nReview carefully.\n",
}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else None


class AdvisorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.cfg = self.home / ".claude"
        (self.cfg / "agents").mkdir(parents=True)
        self.settings = self.cfg / "settings.json"
        self.settings.write_text(json.dumps(SETTINGS, indent=2) + "\n")
        for n, t in AGENTS.items():
            (self.cfg / "agents" / n).write_text(t)
        self.work = Path(self.tmp.name) / "proj"
        self.work.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_", "ANTHROPIC_"))}
        self.env["HOME"] = str(self.home)
        self.env["USERPROFILE"] = str(self.home)
        self.env["TMPDIR"] = str(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(SCRIPT)] + list(args), cwd=str(self.work), env=self.env,
                           capture_output=True, text=True, timeout=60)
        if ok and p.returncode != 0:
            self.fail("command failed: {}\n{}\n{}".format(args, p.stdout, p.stderr))
        return p

    def plan(self, *extra):
        p = self.run_cli("plan", "--plan", "max", "--work", "feature,quick", "--pref", "balanced", "--project", str(self.work), *extra)
        pid = re.search(r"(?:계획 ID|Plan ID): (\w+)", p.stdout).group(1)
        path = re.search(r"(?:계획 저장|Plan saved): (\S+)", p.stdout).group(1)
        return p.stdout, pid, path

    # -------------------------------------------------------------- read-only
    def test_scan_never_prints_secrets(self):
        for fmt in ("text", "json"):
            out = self.run_cli("scan", "--format", fmt, "--no-version", "--project", str(self.work)).stdout
            self.assertNotIn(FAKE_SECRET, out)
            self.assertNotIn("MY_PRIVATE_THING", out)
        res = json.loads(self.run_cli("scan", "--format", "json", "--no-version", "--project", str(self.work)).stdout)
        self.assertTrue(any(k.startswith("ANTHROPIC_API_KEY") for k in res["credentials"]))
        self.assertEqual(res["other_env_count"], 1)
        self.assertEqual(len(res["agents"]), 2)
        self.assertTrue(any("effortLevel" in w for w in res["warnings"]))

    def test_recommend_matrix_and_plan_rules(self):
        r = json.loads(self.run_cli("recommend", "--plan", "max", "--work", "feature", "--pref", "balanced", "--format", "json").stdout)
        self.assertEqual((r["main"]["model"], r["main"]["effort"]), ("claude-opus-5-5", "medium"))
        self.assertTrue(r["items"][0]["evidence"][0]["url"].startswith("https://"))
        r = json.loads(self.run_cli("recommend", "--plan", "max", "--work", "longrun", "--pref", "accuracy", "--format", "json").stdout)
        self.assertEqual(r["main"]["model"], "claude-fable-5-2")
        r = json.loads(self.run_cli("recommend", "--plan", "pro", "--work", "longrun", "--pref", "accuracy", "--format", "json").stdout)
        self.assertEqual((r["main"]["model"], r["main"]["effort"]), ("claude-opus-5-5", "xhigh"))  # Fable bills credits on Pro
        r = json.loads(self.run_cli("recommend", "--plan", "free", "--work", "feature", "--pref", "cost", "--format", "json").stdout)
        self.assertTrue(r["blocked"])
        self.run_cli("plan", "--plan", "free", "--work", "feature", "--pref", "cost", ok=False)

    def test_plan_does_not_write(self):
        before = sha(self.settings)
        self.plan()
        self.assertEqual(sha(self.settings), before)

    # -------------------------------------------------------------- apply / rollback
    def test_apply_needs_matching_confirm(self):
        _, pid, path = self.plan()
        before = sha(self.settings)
        p = self.run_cli("apply", "--plan-file", path, "--confirm", "wrongid000", ok=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(sha(self.settings), before)

    def test_apply_then_rollback_restores_bytes(self):
        original = sha(self.settings)
        orig_obj = json.loads(self.settings.read_text())
        _, pid, path = self.plan()
        out = self.run_cli("apply", "--plan-file", path, "--confirm", pid).stdout
        new = json.loads(self.settings.read_text())
        self.assertEqual(new["model"], "opus")
        self.assertEqual(new["modelSettings"]["claude-opus-5-5"]["effortLevel"], "medium")
        self.assertEqual(new["modelSettings"]["claude-sonnet-5-5"]["effortLevel"], "medium")
        for k in ("env", "permissions", "effortLevel"):
            self.assertEqual(new[k], orig_obj[k])  # untouched keys survive
        self.assertNotIn(FAKE_SECRET, out)
        bdirs = list((self.cfg / "model-advisor" / "backups").iterdir())
        self.assertEqual(len(bdirs), 1)
        bak = next((bdirs[0] / "files").iterdir())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(bak.stat().st_mode), 0o600)
        self.run_cli("rollback")
        self.assertEqual(sha(self.settings), original)

    def test_apply_refuses_if_file_changed_after_plan(self):
        _, pid, path = self.plan()
        self.settings.write_text(self.settings.read_text().replace('"sonnet"', '"haiku"'))
        changed = sha(self.settings)
        self.run_cli("apply", "--plan-file", path, "--confirm", pid, ok=False)
        self.assertEqual(sha(self.settings), changed)

    def test_rollback_conflict_needs_force(self):
        original = sha(self.settings)
        _, pid, path = self.plan()
        self.run_cli("apply", "--plan-file", path, "--confirm", pid)
        self.settings.write_text(self.settings.read_text().replace('"opus"', '"haiku"'))  # user edits afterwards
        p = self.run_cli("rollback", ok=False)
        self.assertNotEqual(p.returncode, 0)
        self.run_cli("rollback", "--force")
        self.assertEqual(sha(self.settings), original)
        names = [d.name for d in (self.cfg / "model-advisor" / "backups").iterdir()]
        self.assertTrue(any("pre-rollback" in n for n in names))  # the user's later edit was kept aside

    def test_agent_frontmatter_apply_and_rollback(self):
        agent = self.cfg / "agents" / "explorer.md"
        original = sha(agent)
        out, pid, path = self.plan("--agent", "explorer=suggested", "--only-main")
        self.assertIn("explorer", out)
        self.run_cli("apply", "--plan-file", path, "--confirm", pid)
        text = agent.read_text()
        self.assertIn("model: haiku", text)
        self.assertIn("effort: medium", text)
        self.assertIn("tools: Read, Grep", text)
        self.assertTrue(text.endswith("You find files.\n"))
        self.assertEqual(sha(self.cfg / "agents" / "reviewer.md"), sha(self.cfg / "agents" / "reviewer.md"))
        self.run_cli("rollback")
        self.assertEqual(sha(agent), original)

    def test_fresh_home_creates_then_removes_settings(self):
        self.settings.unlink()
        _, pid, path = self.plan()
        self.run_cli("apply", "--plan-file", path, "--confirm", pid)
        self.assertTrue(self.settings.exists())
        self.run_cli("rollback")
        self.assertFalse(self.settings.exists())

    def test_invalid_json_is_left_alone(self):
        self.settings.write_text("{ not json")
        before = sha(self.settings)
        self.run_cli("plan", "--plan", "max", "--work", "feature", "--pref", "balanced", ok=False)
        self.assertEqual(sha(self.settings), before)

    # -------------------------------------------------------------- usage (consent, local)
    def test_usage_requires_consent_and_hides_content(self):
        proj = self.cfg / "projects" / "-tmp-x"
        proj.mkdir(parents=True)
        lines = []
        for i, (model, eff) in enumerate([("claude-opus-5-5", "medium"), ("claude-opus-5-5", "medium"), ("claude-haiku-5-5", "low")]):
            lines.append(json.dumps({"type": "assistant", "requestId": "r%d" % i, "effort": eff, "isSidechain": model.endswith("haiku-5-5"),
                                     "timestamp": "2099-01-01T00:00:00Z",
                                     "message": {"id": "m%d" % i, "model": model, "content": [{"type": "text", "text": "PRIVATE_TEXT"}],
                                                 "usage": {"input_tokens": 10, "output_tokens": 100 * (i + 1), "cache_read_input_tokens": 5}}}))
        lines.append(lines[0])  # duplicate streamed entry must not double count
        (proj / "s.jsonl").write_text("\n".join(lines) + "\n")
        p = self.run_cli("usage", ok=False)
        self.assertNotEqual(p.returncode, 0)
        out = self.run_cli("usage", "--i-consent", "--format", "json").stdout
        self.assertNotIn("PRIVATE_TEXT", out)
        rows = json.loads(out)["rows"]
        opus = [r for r in rows if r["model"] == "claude-opus-5-5"][0]
        self.assertEqual((opus["requests"], opus["output_tokens"]), (2, 300))
        self.assertTrue(any(r["role"] == "subagent" for r in rows))

    def test_check_data(self):
        p = self.run_cli("check-data", ok=False)
        for key in ("missing_evidence=0", "matrix_holes=0", "bad_roles=0", "missing_sources=0"):
            self.assertIn(key, p.stdout)

    def test_data_has_no_local_paths(self):
        text = (SCRIPT.parent.parent / "data" / "data.json").read_text(encoding="utf-8")
        for bad in ("/Users/", "/home/", "C:\\\\Users", "~/.cache", '"local":'):
            self.assertNotIn(bad, text)

    # -------------------------------------------------------------- orchestration (subagent line-up)
    def orch(self, *extra):
        return json.loads(self.run_cli("orchestrate", "--format", "json", "--project", str(self.work), *extra).stdout)

    def test_new_work_types_recommend(self):
        r = json.loads(self.run_cli("recommend", "--plan", "max", "--work", "computer,video_code,science", "--pref", "accuracy",
                                    "--format", "json").stdout)
        got = {it["work"]: (it["model"], it["effort"]) for it in r["items"]}
        self.assertEqual(got["computer"], ("claude-sonnet-5-5", "xhigh"))
        self.assertEqual(got["video_code"], ("claude-opus-5-5", "max"))
        self.assertEqual(got["science"], ("claude-fable-5-2", "max"))
        self.assertEqual(r["main"]["from"], "video_code")  # computer use is a subagent profile, never the main session
        for it in r["items"]:
            self.assertIn(it["strength"], ("상", "중", "하"))
            self.assertTrue(it["evidence"] and all(e["url"].startswith("https://") for e in it["evidence"]))

    def test_orchestrate_roles_grades_and_cross_vendor(self):
        o = self.orch("--plan", "max", "--pref", "balanced")
        roles = {r["role"]: r for r in o["roles"]}
        self.assertEqual(len(roles), 11)
        self.assertEqual((roles["computer_operator"]["alias"], roles["computer_operator"]["effort"]), ("haiku", "max"))
        self.assertEqual((roles["video_maker"]["alias"], roles["video_maker"]["effort"]), ("sonnet", "max"))
        self.assertEqual((roles["reviewer"]["alias"], roles["reviewer"]["effort"]), ("opus", "high"))
        self.assertEqual(roles["reviewer"]["cross_status"], "불가")  # no public test compares review across vendors
        self.assertEqual(roles["browser_checker"]["cross_status"], "불가")
        self.assertIn(roles["doc_writer"]["cross_status"], ("가능", "부분"))
        for r in roles.values():
            self.assertIn(r["strength"], ("상", "중", "하"))
            self.assertTrue(r["cross_vendor"])
        self.assertIn("reviewer", roles["reviewer"]["existing_agents"])  # the fake agents from setUp are matched to roles
        self.assertIn("explorer", roles["explorer"]["existing_agents"])
        self.assertIsNone(o["other_tools"])

    def test_orchestrate_pro_plan_swaps_fable(self):
        o = self.orch("--plan", "pro", "--pref", "balanced", "--roles", "visual_checker,analyst")
        roles = {r["role"]: r for r in o["roles"]}
        self.assertEqual((roles["visual_checker"]["alias"], roles["visual_checker"]["effort"]), ("opus", "medium"))
        self.assertEqual((roles["analyst"]["alias"], roles["analyst"]["effort"]), ("opus", "xhigh"))
        self.assertTrue(roles["analyst"]["notes"])
        self.assertTrue(all("opus-5-5" in e["id"] for e in roles["analyst"]["evidence"]))  # evidence follows the swapped model
        o = self.orch("--plan", "max", "--pref", "balanced", "--roles", "analyst")
        self.assertEqual(o["roles"][0]["alias"], "fable")
        self.run_cli("orchestrate", "--plan", "max", "--roles", "nope", ok=False)

    def test_other_tools_guidance_is_print_only(self):
        before = sorted(str(p) for p in Path(self.tmp.name).rglob("*"))
        out = self.run_cli("orchestrate", "--plan", "max", "--tool", "all", "--project", str(self.work)).stdout
        self.assertIn('model_reasoning_effort = "', out)
        self.assertIn("model: pro", out)  # Antigravity custom subagents take a tier, not a model name
        self.assertEqual(sorted(str(p) for p in Path(self.tmp.name).rglob("*")), before)
        self.assertFalse((self.home / ".codex").exists())
        self.assertFalse((self.work / ".agents").exists())

    def test_create_agent_apply_and_rollback(self):
        original = sha(self.settings)
        out, pid, path = self.plan("--create-agent", "computer_operator", "--only-main")
        target = self.cfg / "agents" / "computer-operator.md"
        self.assertIn(str(target), out)
        self.assertFalse(target.exists())  # plan never writes
        self.run_cli("apply", "--plan-file", path, "--confirm", pid)
        text = target.read_text()
        self.assertTrue(text.startswith("---\nname: computer-operator\n"))
        self.assertIn("model: haiku", text)
        self.assertIn("effort: max", text)  # max is accepted in subagent frontmatter (not in settings files)
        o = self.orch("--plan", "max", "--roles", "computer_operator")
        self.assertIn("computer-operator", o["roles"][0]["existing_agents"])
        self.run_cli("rollback")
        self.assertFalse(target.exists())
        self.assertEqual(sha(self.settings), original)

    def test_create_agent_refuses_existing_and_project_scope(self):
        before = sha(self.cfg / "agents" / "reviewer.md")
        p = self.run_cli("plan", "--plan", "max", "--work", "feature", "--pref", "balanced", "--project", str(self.work),
                         "--create-agent", "reviewer", ok=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("--agent reviewer=suggested", p.stdout + p.stderr)
        self.assertEqual(sha(self.cfg / "agents" / "reviewer.md"), before)
        out, pid, path = self.plan("--create-agent", "analyst=opus:high", "--agent-scope", "project", "--only-main")
        self.run_cli("apply", "--plan-file", path, "--confirm", pid)
        f = self.work / ".claude" / "agents" / "analyst.md"
        self.assertIn("model: opus", f.read_text())
        self.assertIn("effort: high", f.read_text())
        self.run_cli("rollback")
        self.assertFalse(f.exists())

    def test_role_regex_for_user_agents(self):
        (self.cfg / "agents" / "ui-tester.md").write_text("---\nname: ui-tester\ndescription: Checks the web app in a browser with Playwright\n---\nx\n")
        (self.cfg / "agents" / "frame-reader.md").write_text("---\nname: frame-reader\ndescription: Reads screenshots and video frames\n---\nx\n")
        ex = {e["name"]: e["role_work"] for e in self.orch("--plan", "max")["existing"]}
        self.assertEqual(ex["ui-tester"], "browser")
        self.assertEqual(ex["frame-reader"], "vision")
        self.assertEqual(ex["explorer"], "bulk")


if __name__ == "__main__":
    unittest.main(verbosity=2)
