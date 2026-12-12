# model-advisor — Claude Code 모델·effort 추천 스킬

내 주 작업, 구독 플랜(Free·Pro·Max·Ultra·Team·Enterprise·API), 비용↔정확도 성향을 묻고, **출처가 달린 벤치마크 수치**를 근거로 Claude Code 의 기본 모델과 effort 를 추천하는 스킬입니다. 바꿀 내용을 먼저 보여 주고, **사용자가 동의할 때만** 백업 후 적용하며, 명령 하나로 되돌릴 수 있습니다.

> English summary at the bottom.

## 무엇을 하나

1. **읽기** — `~/.claude/settings.json`·프로젝트 설정·서브에이전트 정의에서 모델·effort 관련 값만 읽습니다. `env` 블록의 값(API 키 등)은 읽어 출력하지 않고, 인증 변수는 "설정됨/없음"만 알려 줍니다.
2. **묻기** — 플랜, 주 작업(최대 3개), 성향(비용 중시·균형·정확도 중시).
3. **추천** — 기본 세팅(모델·effort)과 작업별로 바꿔 쓸 때를 근거 수치·출처 URL 과 함께 보여 줍니다.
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
scripts/advisor.py recommend --plan max --work feature,review --pref balanced
scripts/advisor.py plan      --plan max --work feature,review --pref balanced [--agent NAME=suggested]
scripts/advisor.py apply     --plan-file <계획 파일> --confirm <계획 ID>
scripts/advisor.py backups
scripts/advisor.py rollback  [--backup <이름>] [--force]
scripts/advisor.py usage     --i-consent --days 30
scripts/advisor.py check-data
```

작업 유형: `quick`(빠른 수정·질문) · `feature`(일상 기능 구현) · `bugfix`(버그 수정) · `longrun`(대규모 리팩터·장시간 자율 작업) · `review`(리뷰·보안) · `knowledge`(문서·리서치) · `bulk`(대량 반복·서브에이전트). 영어 출력은 `--lang en`.

## 바꾸는 것과 바꾸지 않는 것

| 바꿀 수 있는 것 | 위치 |
|---|---|
| `model` (새 세션 기본 모델: `opus`·`sonnet`·`haiku`·`fable`) | `~/.claude/settings.json` |
| `modelSettings.<모델 ID>.effortLevel` (`low`~`xhigh`) | `~/.claude/settings.json` |
| 서브에이전트의 `model:`·`effort:` — `--agent` 로 이름을 지정한 것만 | `~/.claude/agents/*.md`, `.claude/agents/*.md` |

`env`·`permissions`·훅 등 다른 키는 건드리지 않습니다. `max` effort 는 Claude Code 설정 파일에 저장할 수 없어 세션마다 `/effort max` 로 켜야 합니다. 사용자 설정 파일의 최상위 `effortLevel` 은 Opus 5.5·Sonnet 5.5·Haiku 5.5·Fable 5.2 에서 무시되므로 모델별 `modelSettings` 를 씁니다.

백업은 `~/.claude/model-advisor/backups/<시각>-apply-<계획 ID>/` 에 권한 600 으로 저장됩니다(설정 파일 사본이므로 시크릿이 들어 있을 수 있습니다 — 공유하지 마세요).

## 데이터 (기준일 2026-12-12)

`plugins/model-advisor/skills/model-advisor/data/data.json` 하나에 모델 단가·기본 effort·플랜 규칙·벤치마크 측정값·추천표·출처가 들어 있습니다.

- 모든 측정값은 **condition**(같은 시험·같은 측정 주체·같은 비용 기준) 단위로 묶여 있고, 같은 condition 끼리만 비교합니다.
- 출처 종류를 구분합니다: `operator`(벤치마크 운영처: Artificial Analysis, Terminal-Bench), `vendor`(Anthropic 발표문·문서), 그 밖의 공개되지 않은 값은 `null` + "비공개".
- 손으로 옮긴 수치에는 원문 인용구가 붙어 있습니다.

몇 가지 핵심 수치:

| 근거 | 내용 |
|---|---|
| Artificial Analysis 지능 지수 v5.0.2 (운영처) | Opus 5.5 medium 48.3 · 과제당 $2.45 / Fable 5.2 low 53.9 · $3.10 / Sonnet 5.5 high 41.5 · $1.64 / Haiku 5.5 medium 24.6 · $0.34 |
| Terminal-Bench 4.1 공식 보드, Claude Code·max (운영처) | Opus 5.5 65.8% · Fable 5.2 65.8% · Sonnet 5.5 63.9% · Haiku 5.5 40.0% |
| SWE-bench Pro 부분집합 (Anthropic 문서) | Opus 5.5 low 87.4% · medium 92.8% · high 95.3% · xhigh 96.7% (과제당 $0.11 → $0.74) |
| low 로 먼저, 실패만 high 로 (Anthropic 문서) | 약 97% · 과제당 약 $0.17 (전부 high 는 95.3% · $0.29) |

### 데이터 갱신

`data.json` 의 `as_of` 로부터 `stale_after_days`(60일)가 지나면 스킬이 경고합니다. 새 모델이나 가격이 나오면:

1. 아래 출처를 다시 확인합니다: 모델 개요·가격·effort·비용 최적화 문서(platform.claude.com), Claude Code 모델 설정 문서(code.claude.com), 각 모델 발표문(anthropic.com/news), 요금제(claude.com/pricing), Artificial Analysis 리더보드, Terminal-Bench 리더보드.
2. `data.json` 의 `models`·`plans`·`measurements`·`recommendations.matrix` 를 고치고 `as_of` 를 바꿉니다. 새 수치에는 출처 `source` 와 확인일을 답니다.
3. `scripts/advisor.py check-data` 와 `python3 tests/test_advisor.py` 를 돌립니다.

다른 회사 모델(Gemini·GPT 등)은 `vendors[]` 에 같은 구조로 추가할 수 있습니다.

## 한계

- 구독 한도를 모델·effort 별로 얼마나 쓰는지는 공개되지 않았습니다. 그래서 API 비용 수치는 "한도를 얼마나 빨리 쓰는가"의 **상대적 감**으로만 씁니다.
- 많은 effort 곡선은 모델 제조사의 자체 측정입니다. 출력에 `vendor`/`operator` 를 표시하니 함께 보세요.
- effort 단계는 모델마다 따로 보정되어, 같은 `high` 라도 모델이 다르면 같은 양이 아닙니다.
- 추천은 출발점입니다. 내 작업에서 effort 두세 단계를 직접 비교해 보는 것이 가장 정확합니다.

## 시험

```
python3 tests/test_advisor.py
```

모든 시험은 임시 HOME 에서 돌며 실제 `~/.claude` 를 건드리지 않습니다(적용·되돌리기·충돌·시크릿 비노출·동의 없는 기록 읽기 차단 등 12개).

## 라이선스

MIT — `LICENSE` 참고. 벤치마크 수치의 저작권은 각 출처에 있습니다.

---

## English summary

**model-advisor** is a Claude Code skill that recommends a default model and effort level for your main kind of work, your plan (Free/Pro/Max/Ultra/Team/Enterprise/API) and your cost-vs-accuracy preference, citing sourced benchmark numbers (benchmark operators such as Artificial Analysis and Terminal-Bench, plus Anthropic's own docs and launch posts, each labelled). It reads only model/effort settings (never prints `env` values), shows a diff with a plan ID, applies **only after you agree** (backup first), and rolls back with one command. An optional, consent-gated, local-only usage summary counts which models/effort you used recently. Data snapshot: 2026-12-12; the skill warns when the data is older than 60 days — see "데이터 갱신" for how to refresh it. Run the tests with `python3 tests/test_advisor.py` (temporary HOME only). Use `--lang en` for English output. License: MIT.
