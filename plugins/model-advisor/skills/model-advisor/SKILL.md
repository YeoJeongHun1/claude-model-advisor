---
name: model-advisor
description: Recommend the Claude Code model and effort level that fit the user's main work, subscription plan (Free/Pro/Max/Ultra/Team/Enterprise/API) and cost-vs-accuracy preference, backed by public benchmark numbers with sources; shows a diff and applies it only after the user agrees, with backup and one-command rollback. Use when the user asks which model or effort to use in Claude Code, wants their model/effort setup reviewed or optimised, or says "모델 뭐 써", "effort 추천", "내 세팅 최적화", "model advisor".
when_to_use: Questions like which model should I use, Opus or Sonnet, what effort level, optimise my Claude Code settings, 내 Claude Code 모델 세팅 봐줘, model-advisor 로 바꾼 설정 되돌려줘.
argument-hint: "[scan | rollback]"
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/scripts/advisor.py" scan *), Bash("${CLAUDE_SKILL_DIR}/scripts/advisor.py" recommend *), Bash("${CLAUDE_SKILL_DIR}/scripts/advisor.py" plan *), Bash("${CLAUDE_SKILL_DIR}/scripts/advisor.py" backups *), Bash("${CLAUDE_SKILL_DIR}/scripts/advisor.py" check-data *)
---

# model-advisor

Help the user pick a Claude Code **model** (how capable) and **effort** (how hard it works) for their kind of work, plan and taste, using the measured numbers in `data/data.json`. Reply in the user's language (Korean if they write Korean; pass `--lang en` for English output).

The script is `"${CLAUDE_SKILL_DIR}/scripts/advisor.py"` (Python 3.8+, standard library only). If it is not executable on this machine, run it as `python3 "${CLAUDE_SKILL_DIR}/scripts/advisor.py" ...` (Windows: `python`).

## Ground rules

1. **Never change a file without an explicit "yes" from the user in this conversation**, given after they have seen the exact diff and plan ID. A request to "look at" or "recommend" is not consent to apply.
2. **Never print secrets.** Only use the script's output; do not `cat`/Read `settings.json` yourself, because its `env` block can hold API keys. The script prints only model/effort keys and only *whether* credential variables are set.
3. **Every number you quote comes from the script output or `data/data.json`, with its source URL.** Say which numbers are the vendor's own (`vendor`) and which come from the benchmark operator (`operator`). Don't put numbers from different conditions in one comparison as if they were the same test.
4. If `check-data` or `recommend` says the data is stale, tell the user before recommending and point to README › Updating the data.
5. Reading local conversation history (`usage`) happens only if the user opts in; it stays on the machine and prints aggregates only.

## Flow

### 1. Look at the current setup (read-only)

```
"${CLAUDE_SKILL_DIR}/scripts/advisor.py" scan --format text
```

Summarise in 3-5 lines: current default model, saved effort per model, subagents and their model/effort, and every warning (e.g. `ANTHROPIC_MODEL` or `CLAUDE_CODE_EFFORT_LEVEL` overrides, project settings that override user settings, an API key that bills the API instead of the subscription, the ignored top-level `effortLevel`).

### 2. Ask three short questions (one message, numbered choices)

1. **Plan**: Free / Pro / Max / Ultra / Team standard seat / Team premium seat / Enterprise (usage-based) / API pay-as-you-go → `free|pro|max|ultra|team_standard|team_premium|enterprise|api`
2. **Main work** (pick up to 3, first = most common): quick edits & questions (`quick`) · everyday feature work (`feature`) · bug fixing/debugging (`bugfix`) · large refactors/migrations/long autonomous runs (`longrun`) · code review/security (`review`) · docs/research/reports (`knowledge`) · bulk or subagent work: search, summarise, classify (`bulk`)
3. **Preference**: cost first (`cost`) · balanced (`balanced`) · accuracy first (`accuracy`)

Optionally offer: "I can also count which models/effort you actually used in the last 30 days from your local transcripts (nothing leaves your machine, no message text is shown). Want that?" Only on a yes:

```
python3 "${CLAUDE_SKILL_DIR}/scripts/advisor.py" usage --i-consent --days 30
```

Use the result only to adjust the questions above (e.g. most output tokens are on Opus at `max`), never to print conversation content.

### 3. Recommend, with evidence

```
"${CLAUDE_SKILL_DIR}/scripts/advisor.py" recommend --plan <plan> --work <w1,w2,w3> --pref <pref> --format text
```

Present:
- **Default setup** (model · effort) and why, in one or two sentences.
- **When to switch** for each other work type (e.g. `/model sonnet` for quick edits, `/effort high` before a tricky bug, `ultrathink` for one hard turn, `/effort max` only per session).
- 1-3 evidence lines per item exactly as the script prints them (value, condition, operator/vendor, URL).
- Plan notes (e.g. on Pro, Fable bills usage credits at API rates; on Max/Ultra, Fable is capped at half the weekly limit).
- The rule of thumb: wrong because it skipped files or tests → raise effort; wrong despite full context → bigger model.

### 4. Show the change plan (still read-only)

```
"${CLAUDE_SKILL_DIR}/scripts/advisor.py" plan --plan <plan> --work <...> --pref <pref>
```

Options: `--only-main` (only the main model and its effort), `--keep-model` (keep `model`, change effort only), `--agent NAME=suggested` or `--agent NAME=model:effort` (repeatable; subagent files change **only** when named here). The script lists subagent suggestions; offer them, don't apply them by default.

Show the diff lines and the **plan ID** to the user and ask: "Apply these changes? A backup is taken first and you can undo with one command." If the user asks for different choices, re-run `plan` with them.

### 5. Apply only after "yes"

```
python3 "${CLAUDE_SKILL_DIR}/scripts/advisor.py" apply --plan-file <path printed by plan> --confirm <plan ID>
```

The script refuses if the ID doesn't match or if a file changed since the plan. It backs up every touched file to `~/.claude/model-advisor/backups/<timestamp>-apply-<id>/` (mode 600) before writing. Tell the user the backup name, that a running session picks up the new effort on the next message (use `/model` to switch the current session), and how to undo.

### 6. Undo

```
"${CLAUDE_SKILL_DIR}/scripts/advisor.py" backups
python3 "${CLAUDE_SKILL_DIR}/scripts/advisor.py" rollback            # latest apply
python3 "${CLAUDE_SKILL_DIR}/scripts/advisor.py" rollback --backup <name>
```

Rollback first saves a `pre-rollback` snapshot. If a file was edited after apply, it stops and asks for `--force`; ask the user before adding it.

## What the settings mean (for explaining)

- `model` in `~/.claude/settings.json`: default model for new sessions (alias `opus`/`sonnet`/`haiku`/`fable`).
- `modelSettings.<model-id>.effortLevel`: saved effort per model (`low`/`medium`/`high`/`xhigh`; `max` can't be saved). `/effort` writes here.
- A top-level `effortLevel` in the *user* settings file is ignored for Opus 5.5, Sonnet 5.5, Haiku 5.5 and Fable 5.2.
- Precedence: `CLAUDE_CODE_EFFORT_LEVEL` env > session pick (`/effort`, `/model`) > `--effort` > settings > model default (`medium` for all four models in Claude Code). `ANTHROPIC_MODEL` beats the `model` key.
- Subagent files (`~/.claude/agents/*.md`, `.claude/agents/*.md`): `model:` and `effort:` in the frontmatter.
