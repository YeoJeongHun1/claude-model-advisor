# model-advisor — Claude Code 모델·effort 추천 스킬

내 주 작업, 구독 플랜(Free·Pro·Max·Ultra·Team·Enterprise·API), 비용↔정확도 성향을 묻고, **출처가 달린 벤치마크 수치**를 근거로 Claude Code 의 기본 모델과 effort, 그리고 **역할별 서브에이전트(리뷰·디버깅·문서·컴퓨터 유즈·브라우저 유즈·코드로 영상 만들기·이미지 검수·분석·탐색)의 모델과 effort** 를 추천하는 스킬입니다. 같은 조건에서 잰 GPT·Gemini 점수도 함께 보여 줘, 어떤 일을 어느 회사 도구에 맡길지 판단하는 배경 자료로 쓸 수 있습니다. 바꿀 내용을 먼저 보여 주고, **사용자가 동의할 때만** 백업 후 적용하며, 명령 하나로 되돌릴 수 있습니다.

> English summary at the bottom.

## 무엇을 하나

1. **읽기** — `~/.claude/settings.json`·프로젝트 설정·서브에이전트 정의에서 모델·effort 관련 값만 읽습니다. `env` 블록의 값(API 키 등)은 읽어 출력하지 않고, 인증 변수는 "설정됨/없음"만 알려 줍니다.
2. **묻기** — 플랜, 주 작업(최대 3개), 성향(비용 중시·균형·정확도 중시).
3. **추천** — 기본 세팅(모델·effort)과 작업별로 바꿔 쓸 때를 근거 수치·출처 URL 과 함께 보여 줍니다.
   **배치(선택)** — 역할마다 서브에이전트의 모델·effort·근거 강도와 회사 간 같은 조건 비교를 보여 줍니다. Codex·Antigravity 에서 같은 역할을 어떻게 설정하는지도 안내합니다(그 파일들은 만들거나 고치지 않음).
4. **계획** — 바뀔 키를 diff 로 보여 주고 계획 ID 를 냅니다. 이 단계까지는 아무 파일도 바꾸지 않습니다.
5. **적용(동의 후)** — 계획 ID 가 일치하고 그사이 파일이 바뀌지 않았을 때만, 백업을 만든 뒤 적용합니다.
6. **되돌리기** — `rollback` 한 번으로 원래 바이트 그대로 복원합니다.

선택 기능: 동의하면 로컬 대화 기록에서 최근 30일 동안 어떤 모델·effort 를 얼마나 썼는지 **집계만** 냅니다(메시지 내용은 출력하지 않고, 기기 밖으로 아무것도 보내지 않음).

## 설치

플러그인 마켓플레이스로:

```
/plugin marketplace add YeoJeongHun1/claude-model-advisor
/plugin install model-advisor@claude-model-advisor
```

또는 스킬 폴더만 복사:

```
cp -r plugins/model-advisor/skills/model-advisor ~/.claude/skills/model-advisor
```

요구 사항: Claude Code 2.1.321 이상(Fable 5.2 를 고르려면), Python 3.8+ (표준 라이브러리만 사용).

## 사용

Claude Code 에서 `/model-advisor` 를 입력합니다(플러그인으로 설치했다면 이름 앞에 플러그인 이름이 붙습니다). 스크립트를 직접 돌릴 수도 있습니다.

```
scripts/advisor.py scan
scripts/advisor.py recommend   --plan max --work feature,review --pref balanced
scripts/advisor.py orchestrate --plan max --pref balanced [--roles reviewer,computer_operator] [--tool all]
scripts/advisor.py plan        --plan max --work feature,review --pref balanced [--agent NAME=suggested] [--create-agent ROLE]
scripts/advisor.py apply     --plan-file <계획 파일> --confirm <계획 ID>
scripts/advisor.py backups
scripts/advisor.py rollback  [--backup <이름>] [--force]
scripts/advisor.py usage     --i-consent --days 30
scripts/advisor.py check-data
```

작업 유형: `quick`(빠른 수정·질문) · `feature`(일상 기능 구현) · `bugfix`(버그 수정) · `longrun`(대규모 리팩터·장시간 자율 작업) · `review`(리뷰·보안) · `knowledge`(문서·리서치) · `bulk`(대량 반복·서브에이전트) · `computer`(컴퓨터 유즈) · `browser`(브라우저 유즈) · `video_code`(코드로 영상·애니메이션) · `vision`(이미지·영상 프레임·차트 읽기) · `science`(수학·과학·데이터 분석). `bulk`·`computer`·`browser` 는 서브에이전트용이라 메인 세션 모델을 정하지 않습니다. 영어 출력은 `--lang en`.

## 서브에이전트 배치(오케스트레이션)

`orchestrate` 는 역할마다 어떤 모델·effort 로 서브에이전트를 띄울지 보여 줍니다(읽기 전용). 아래는 Max 플랜·균형 성향 기준입니다. Pro·Team 표준 좌석에선 Fable 이 사용 크레딧(API 단가)으로 과금되므로 Fable 칸은 대안(Opus 5.5)으로 바뀝니다.

| 역할 | 맡길 일 | Claude Code (`model` · `effort`) | 근거 강도 | Codex 안내 (`model` · `model_reasoning_effort`) | 회사 간 같은 조건 비교 |
|---|---|---|---|---|---|
| `explorer` | 탐색·검색·요약(읽기 전용) | `haiku` · `medium` | 중 | gpt-6-luna · high | 부분 |
| `implementer` | 기능 구현 | `opus` · `medium` | 중 | gpt-6.2-sol · high | 가능 |
| `debugger` | 버그 추적 | `opus` · `high` | 중 | gpt-6.3-astra · high | 가능 |
| `reviewer` | 리뷰·보안 점검 | `opus` · `high` | 중 | gpt-6.2-sol · high | 불가 |
| `long_runner` | 긴 자율 작업·마이그레이션 | `opus` · `xhigh` | 중 | gpt-6.3-astra · high | 부분 |
| `doc_writer` | 문서·표·슬라이드 | `opus` · `medium` | 상 | gpt-6.2-sol · high | 부분 |
| `computer_operator` | 컴퓨터 유즈(데스크톱 앱 조작) | `haiku` · `max` | 하 | gpt-6.1-terra · high | 불가 |
| `browser_checker` | 브라우저 확인·웹 테스트 | `haiku` · `max` | 하 | gpt-6.2-sol · medium | 불가 |
| `video_maker` | 코드로 영상·애니메이션 | `sonnet` · `max` | 상 | gpt-6.3-astra · high | 부분 |
| `visual_checker` | 이미지·영상 프레임·차트 검수 | `fable` · `low` | 중 | gpt-6.3-astra · high | 부분 |
| `analyst` | 수학·과학·데이터 분석 | `fable` · `medium` | 상 | gpt-6.3-astra · high | 부분 |

- **근거 강도**: 상 = 독립 기관이 그 작업을 직접 잰 시험 · 중 = 독립 종합 지수 또는 회사 자체 측정 + 공식 문서 권장 · 하 = 회사 자체 측정만 또는 대용 지표.
- **회사 간 같은 조건 비교**: 같은 운영처·같은 시험 판·같은 날(2026-12-12) 값끼리만 비교합니다(가능 = 세 회사 주력 모델 모두 측정, 부분 = 일부 미측정). 회사가 스스로 잰 값만 있으면 "불가"로 표시하고 순위를 매기지 않습니다.
- 역할에 맞는 서브에이전트가 이미 있으면(이름·설명으로 판단) `plan --agent NAME=suggested`, 없으면 `plan --create-agent ROLE` 로 새 파일을 만드는 계획을 냅니다. 둘 다 diff·계획 ID·동의·백업·되돌리기 절차를 그대로 따릅니다.
- 서브에이전트가 세션과 다른 모델로 돌면 세션 effort 가 적용되지 않으므로(공식 문서), 이 스킬은 `effort:` 를 항상 함께 적습니다.

같은 조건 비교에서 회사 불문 최고점(2026-12-12, Artificial Analysis 등 운영처 측정):

| 작업 | 같은 조건 최고점 | 비교 |
|---|---|---|
| 일상 기능·디버깅 | Terminal-Bench 4.1(AA 실행) GPT-6.3 Astra xhigh 66.7% · FrontierCode 2.0 Claude Fable 5.2 high 49.1% · AA Coding Agent Index(도구째) Gemini 4 Neon xhigh 58.6 ≈ Claude Code + Fable 5.2 xhigh 58.5 | 가능 |
| 긴 자율 작업 | Terminal-Bench 4.1 공식 보드(도구째) Codex + GPT-6.3 Astra max 68.2% | 부분 |
| 문서·리서치 | GDPval-AA Claude Opus 5.5 max 1866 · AA-Briefcase Claude Sonnet 5.5 max 1805 · AutomationBench-AA Gemini 4 Neon xhigh 79.3% | 부분 |
| 코드로 영상 | Code2Video-AA Claude Opus 5.5 max 1536(GPT-6.3 Astra·Gemini 4 주력 미측정) · AA-3D Claude Fable 5.2 max 1271 | 부분 |
| 이미지·차트 읽기 | MKA Claude Fable 5.2 max 56.6% ≈ Gemini 4 Neon xhigh 56.5% · MMMU-Pro Gemini 4 Carbon medium 89.2% | 부분 |
| 수학·과학 | HLE Diamond Claude Fable 5.2 max 80.2% · Terminal-Bench-Science GPT-6.3 Astra max 82.9% | 부분 |
| 리뷰·컴퓨터 유즈·브라우저 유즈 | 세 회사 현재 모델을 같은 조건으로 잰 공개 시험 없음(회사 자체 측정·대용 지표만) | 불가 |

근소한 차이(몇 점·수십 Elo)는 순위로 읽지 마세요 — 이 표는 신뢰구간을 모으지 않았습니다. 출처 URL 은 `orchestrate` 출력과 `data.json` 의 `cross_vendor` 에 있습니다.

## 바꾸는 것과 바꾸지 않는 것

| 바꿀 수 있는 것 | 위치 |
|---|---|
| `model` (새 세션 기본 모델: `opus`·`sonnet`·`haiku`·`fable`) | `~/.claude/settings.json` |
| `modelSettings.<모델 ID>.effortLevel` (`low`~`xhigh`) | `~/.claude/settings.json` |
| 서브에이전트의 `model:`·`effort:` — `--agent` 로 이름을 지정한 것만 | `~/.claude/agents/*.md`, `.claude/agents/*.md` |
| 새 역할 서브에이전트 파일 — `--create-agent` 로 지정한 역할만, 같은 이름 파일이 있으면 거부 | `~/.claude/agents/<역할>.md`(기본) 또는 `--agent-scope project` 로 `.claude/agents/<역할>.md` |

Codex(`~/.codex`·`.codex`)·Antigravity(`.agents`·`~/.gemini`) 파일은 **절대 만들거나 고치지 않습니다** — `orchestrate --tool all` 이 공식 문서로 확인한 설정 위치와 값만 출력합니다.

`env`·`permissions`·훅 등 다른 키는 건드리지 않습니다. `max` effort 는 Claude Code 설정 파일에 저장할 수 없어 세션마다 `/effort max` 로 켜야 합니다(서브에이전트 frontmatter 의 `effort: max` 는 공식 문서상 허용). 만든 서브에이전트는 도구를 모두 물려받으니, 탐색·리뷰 같은 읽기 전용 역할엔 `tools:` 를 직접 좁히세요. 사용자 설정 파일의 최상위 `effortLevel` 은 Opus 5.5·Sonnet 5.5·Haiku 5.5·Fable 5.2 에서 무시되므로 모델별 `modelSettings` 를 씁니다.

백업은 `~/.claude/model-advisor/backups/<시각>-apply-<계획 ID>/` 에 권한 600 으로 저장됩니다(설정 파일 사본이므로 시크릿이 들어 있을 수 있습니다 — 공유하지 마세요).

## 데이터 (기준일 2026-12-12)

`plugins/model-advisor/skills/model-advisor/data/data.json` 하나에 모델 단가·기본 effort·플랜 규칙·벤치마크 측정값·추천표·역할 배치(`orchestration`)·회사 간 같은 조건 비교 요약(`cross_vendor`)·Codex/Antigravity 안내(`other_tools`)·출처가 들어 있습니다.

- 모든 측정값은 **condition**(같은 시험·같은 측정 주체·같은 비용 기준) 단위로 묶여 있고, 같은 condition 끼리만 비교합니다.
- 출처 종류를 구분합니다: `operator`(벤치마크 운영처: Artificial Analysis, Terminal-Bench), `vendor`(Anthropic 발표문·문서), 그 밖의 공개되지 않은 값은 `null` + "비공개".
- 손으로 옮긴 수치에는 원문 인용구가 붙어 있습니다.
- 컴퓨터 유즈·브라우저 유즈·코드로 영상·이미지 읽기·수학/과학 칸은 Anthropic 발표문(OSWorld 2.1 오프라인 부분집합·Chartography)과 Artificial Analysis 같은 날 스냅샷(Code2Video-AA·AA-3D·MKA·MMMU-Pro·HLE Diamond·Terminal-Bench-Science·FrontierPhysics)으로 채웠습니다.
- `cross_vendor` 는 Claude·GPT·Gemini 를 같은 운영처·같은 판·같은 날 값으로만 묶은 요약입니다. 회사 자체 측정(OSWorld·LVBench 등)과 하니스가 제각각인 보드(ReviewBench)는 `불가` 로 표시됩니다.

몇 가지 핵심 수치:

| 근거 | 내용 |
|---|---|
| Artificial Analysis 지능 지수 v5.0.2 (운영처) | Opus 5.5 medium 48.3 · 과제당 $2.45 / Fable 5.2 low 53.9 · $3.10 / Sonnet 5.5 high 41.5 · $1.64 / Haiku 5.5 medium 24.6 · $0.34 |
| Terminal-Bench 4.1 공식 보드, Claude Code·max (운영처) | Opus 5.5 65.8% · Fable 5.2 65.8% · Sonnet 5.5 63.9% · Haiku 5.5 40.0% |
| SWE-bench Pro 부분집합 (Anthropic 문서) | Opus 5.5 low 87.4% · medium 92.8% · high 95.3% · xhigh 96.7% (과제당 $0.11 → $0.74) |
| low 로 먼저, 실패만 high 로 (Anthropic 문서) | 약 97% · 과제당 약 $0.17 (전부 high 는 95.3% · $0.29) |
| OSWorld 2.1 오프라인 부분집합 (Anthropic 발표문) | Haiku 5.5 max 72.4% · $0.61 ≈ Sonnet 5.5 high 73.2% · $1.38 / Sonnet 5.5 xhigh 81.1% · $2.22 |
| Code2Video-AA (운영처, max 만 측정) | Opus 5.5 1536 · Sonnet 5.5 1443 · Haiku 5.5 1192 Elo |
| HLE Diamond (운영처) | Fable 5.2 medium 66.3% · AA 과제당 $3.80 ≈ Opus 5.5 xhigh 64.0% · $6.05 |

### 데이터 갱신

`data.json` 의 `as_of` 로부터 `stale_after_days`(60일)가 지나면 스킬이 경고합니다. 새 모델이나 가격이 나오면:

1. 아래 출처를 다시 확인합니다: 모델 개요·가격·effort·비용 최적화 문서(platform.claude.com), Claude Code 모델 설정 문서(code.claude.com), 각 모델 발표문(anthropic.com/news), 요금제(claude.com/pricing), Artificial Analysis 리더보드, Terminal-Bench 리더보드.
2. `data.json` 의 `models`·`plans`·`measurements`·`recommendations.matrix` 를 고치고 `as_of` 를 바꿉니다. 새 수치에는 출처 `source` 와 확인일을 답니다.
3. `cross_vendor`·`orchestration`·`other_tools` 는 GPT·Gemini 쪽 출처(Artificial Analysis 리더보드·평가 페이지, Terminal-Bench, Codex·Antigravity 서브에이전트 문서)를 같은 날 다시 확인해 함께 고칩니다. 날짜가 다른 스냅샷끼리는 비교하지 않습니다.
4. `scripts/advisor.py check-data`(근거 ID·추천표 빈칸·역할·출처를 검사)와 `python3 tests/test_advisor.py` 를 돌립니다.

## 한계

- 구독 한도를 모델·effort 별로 얼마나 쓰는지는 공개되지 않았습니다. 그래서 API 비용 수치는 "한도를 얼마나 빨리 쓰는가"의 **상대적 감**으로만 씁니다.
- 많은 effort 곡선은 모델 제조사의 자체 측정입니다. 출력에 `vendor`/`operator` 를 표시하니 함께 보세요.
- effort 단계는 모델마다 따로 보정되어, 같은 `high` 라도 모델이 다르면 같은 양이 아닙니다.
- 컴퓨터 유즈·브라우저 유즈 칸은 근거가 약합니다(하): 현재 Claude 모델의 독립 측정이 없고, 브라우저는 전용 시험조차 없어 화면 조작 시험(Anthropic 측정)을 대신 썼습니다.
- 코드로 영상 만들기(Code2Video-AA)는 max 만 측정돼 낮은 effort 의 품질은 모릅니다.
- 코드 리뷰를 세 회사 현재 모델로 같은 조건에서 잰 공개 시험은 없습니다(2026-12-12 확인).
- Codex·Antigravity 안내는 각 공식 문서 범위까지만입니다. Antigravity 커스텀 서브에이전트는 모델 '등급'(`inherit`·`flash`·`pro`)만 고를 수 있고, 어떤 등급이 어떤 모델인지는 문서에 없습니다.
- 추천은 출발점입니다. 내 작업에서 effort 두세 단계를 직접 비교해 보는 것이 가장 정확합니다.

## 시험

```
python3 tests/test_advisor.py
```

모든 시험은 임시 HOME 에서 돌며 실제 `~/.claude` 를 건드리지 않습니다(적용·되돌리기·충돌·시크릿 비노출·동의 없는 기록 읽기 차단·역할 배치·새 서브에이전트 만들기와 되돌리기·Codex/Antigravity 안내가 파일을 만들지 않음 등 20개).

## 라이선스

MIT — `LICENSE` 참고. 벤치마크 수치의 저작권은 각 출처에 있습니다.

---

## English summary

**model-advisor** is a Claude Code skill that recommends a default model and effort level for your main kind of work, your plan (Free/Pro/Max/Ultra/Team/Enterprise/API) and your cost-vs-accuracy preference, citing sourced benchmark numbers (benchmark operators such as Artificial Analysis and Terminal-Bench, plus Anthropic's own docs and launch posts, each labelled). It reads only model/effort settings (never prints `env` values), shows a diff with a plan ID, applies **only after you agree** (backup first), and rolls back with one command. It also lays out a model and effort per subagent role (`orchestrate`: explorer, implementer, debugger, reviewer, long runner, doc writer, computer operator, browser checker, video maker, visual checker, analyst) with an evidence grade, can create a role subagent file (`plan --create-agent`, same diff/consent/backup/rollback flow), and shows a same-condition comparison with GPT and Gemini (same operator, same benchmark version, same-day snapshot only; vendor-reported numbers are marked not comparable). For Codex and Antigravity it only prints settings confirmed in their official docs and never writes their files. An optional, consent-gated, local-only usage summary counts which models/effort you used recently. Data snapshot: 2026-12-12; the skill warns when the data is older than 60 days — see "데이터 갱신" for how to refresh it. Run the tests with `python3 tests/test_advisor.py` (temporary HOME only). Use `--lang en` for English output. License: MIT.
