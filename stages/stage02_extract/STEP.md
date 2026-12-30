# Stage 02 — 추출(extract) 구현 STEP

> 관련 문서: [`AGENTS.md`](../../AGENTS.md) · [`docs/WORKFLOW.md`](../../docs/WORKFLOW.md) · [`docs/DESIGN.md`](../../docs/DESIGN.md) — §4.4 LLM 호출, §5 Stage 2, §5-1
> 폴더: `stages/stage02_extract/`
> 실행 진입점: `python stages/stage02_extract/run.py --date today`
> 경로 읽는 법 (2026-12-30 주제별 구조): `sources.yaml` → `settings.yaml`(공통)·`topics/entertain/topic.yaml`(연예), `out/{date}` → `out/entertain/{date}`, 연예 전용 코드는 `topics/entertain/`. 아래 작업 기록은 당시 이름 그대로 둔다.
> 진행 방법: STEP 하나 끝날 때마다 검증 통과 확인 → 이 문서 진행표·완료 조건 체크 → 코드와 같은 커밋 (1 STEP = 1 커밋).

---

## 0. 목표와 범위

**하는 것**
- `news.jsonl` + `posts.jsonl`의 각 항목(뉴스 기사·블로그 글)을 LLM으로 구조화 추출 → `extracted.jsonl`
- LLM은 로그인된 Claude Code CLI(`claude -p`)로 호출, 모델은 `settings.llm.extract_model` (2026-12-29 설계 변경, DESIGN §4.4)
- 배치(기본 8개) 호출, `--json-schema` 구조화 출력, enum·필드 검증/복구, 해시 캐시
- 모델 비교: 같은 입력을 모델별로 돌려 `extracted.{model}.jsonl`로 나란히 저장하고 비교 리포트 생성

**안 하는 것 (다음 단계)**
- 클러스터링(Stage 03), 병합(Stage 04), 본문 작성(Stage 05)
- 연예와 무관한 글 제외 규칙 → 지금은 `event_type: 기타`로 남기고 Stage 03에서 판단

---

## 1. 입출력

### 입력
- `out/entertain/{date}/news.jsonl`, `out/entertain/{date}/posts.jsonl` (Stage 1 출력, 둘 중 하나만 있어도 동작)
- `settings.yaml` → `settings.llm`, `settings.body_excerpt_chars`

### 출력 (`out/entertain/{date}/`)
| 파일 | 내용 |
|---|---|
| `extracted.jsonl` | 항목별 추출 결과 (`--model` 지정 시 `extracted.{model}.jsonl`) |
| `extract_report.json` | 모델·건수·배치 수·오류·캐시 적중·토큰·비용·소요시간 (`--model` 지정 시 `extract_report.{model}.json`) |
| `llm/extract/{model}/batch_NNN.json` | 배치별 프롬프트 입력·응답 원문 (품질 추적용) |
| `run.log` | append |

### 캐시
- `data/cache/entertain/extract/{sha1}.json` — `sha1(model + prompt_version + title + text)` 항목 단위

### `extracted.jsonl` 레코드
```json
{
  "id": "bang_talk_224528345418",
  "source_type": "blog",
  "title": "…",
  "url": "…",
  "published_at": "…",
  "rank": null,
  "channels": [],
  "people": ["수지"],
  "groups": [],
  "works": ["현혹"],
  "event_type": "행사",
  "status": "보도",
  "summary": "…",
  "key_facts": ["…"],
  "importance": 3,
  "model": "claude-haiku-5-5",
  "prompt_version": "extract-v1",
  "extract_error": false
}
```

---

## 2. 폴더·파일 구성

```
common/llm.py                 ← claude -p 래퍼 (실행 파일 탐색, 호출, 결과 파싱)
stages/stage02_extract/
├─ STEP.md                    ← 이 문서
├─ extract.py                 ← 항목 구성·배치·검증·캐시
├─ run.py                     ← CLI + extract_report
├─ compare.py                 ← 모델별 결과 비교 리포트
└─ tests/
topics/entertain/extract_prompt.py ← 연예 추출 프롬프트·분류 목록 (2026-12-30에 extract.py에서 옮김)
```

---

## 3. 구현 STEP (순서대로)

> 진행표 (끝난 STEP만 `[x]`, 체크 전에 검증 명령 실제 실행):
> - [x] Step 0. 설계 변경 기록·STEP 작성 — `docs(stage02): Claude Code 호출로 설계 변경·STEP 작성`
> - [x] Step 1. `claude -p` 호출 모듈 — `feat(stage02): Step 1 claude -p 호출 모듈·llm 설정`
> - [x] Step 2. 항목 추출 로직 — `feat(stage02): Step 2 배치 추출·검증·캐시`
> - [x] Step 3. `run.py` CLI + 리포트 — `feat(stage02): Step 3 run CLI·extract_report`
> - [x] Step 4. 모델 비교 스모크 (Haiku 5.5 vs Opus 5.5) — `test(stage02): Step 4 모델 비교 스모크`
> - [x] Step 5. 추출 프롬프트 v2 — `feat(stage02): Step 5 추출 프롬프트 v2`

### Step 0. 설계 변경 기록·STEP 작성
- **목표**: LLM 호출을 Claude Code CLI로 바꾼 근거를 설계에 남기고 Stage 2 작업을 STEP으로 나눈다.
- **파일**: `docs/DESIGN.md`(§4.3, §4.4 신설, §5 Stage 2 호출, §8 확정 입력), `stages/stage02_extract/STEP.md`
- **검증**: `git diff --stat` (문서만 변경)
- **완료 조건**:
  - [x] DESIGN에 변경 날짜·근거·호출 형태·모델 정의 위치 기록
  - [x] 이 문서에 Step 0~4 기록
- **커밋**: `docs(stage02): Claude Code 호출로 설계 변경·STEP 작성`

### Step 1. `claude -p` 호출 모듈
- **목표**: 모델·시스템 프롬프트·JSON 스키마·사용자 메시지를 받아 구조화 결과를 돌려주는 함수.
- **파일**: `common/llm.py`, `common/config.py`(`settings.llm` 기본값), `sources.yaml`, `.env.example`, `tests/test_llm.py`
- **구현 내용**:
  - `find_claude_bin()`: `CLAUDE_BIN` → PATH의 `claude.exe` → npm 래퍼(`claude.cmd`) 옆 `node_modules/@anthropic-ai/claude-code/bin/claude.exe` → PATH의 `claude`
  - `call_claude(system, user, schema, model, effort, timeout)` → `LlmResult(ok, data, text, usage, cost_usd, duration_ms, error, raw)`
  - 인자는 리스트로 전달(셸 미사용), 사용자 메시지는 stdin(UTF-8), cwd는 임시 폴더
  - `is_error`·비정상 종료·타임아웃·JSON 파싱 실패 → `ok=False` + `error` (예외로 중단하지 않음)
  - `structured_output` 없으면 `result` 텍스트에서 코드펜스 제거 후 JSON 파싱
- **검증**: `python -m pytest tests/test_llm.py -q` (subprocess 가짜 응답, 네트워크 없음)
- **완료 조건**:
  - [x] 성공/`is_error`/타임아웃/비정상 종료/코드펜스 응답 테스트 통과
  - [x] `settings.llm` 기본값·`sources.yaml` 반영
- **커밋**: `feat(stage02): Step 1 claude -p 호출 모듈·llm 설정`

### Step 2. 항목 추출 로직
- **목표**: 뉴스·블로그를 공통 항목으로 만들고, 배치 호출·검증·캐시를 거쳐 추출 레코드를 만든다.
- **파일**: `stages/stage02_extract/extract.py`, `stages/stage02_extract/tests/test_extract.py`
- **구현 내용**:
  - `build_items(news, posts, excerpt_chars)`: `{id, source_type, title, text}` (뉴스는 언론사·요약을 text 앞에), 제목 완전 중복 제거
  - 시스템 프롬프트(고정, 날짜·데이터 없음) + `PROMPT_VERSION`, 배치 응답 스키마 `{"items":[...]}`
  - `normalize_record()`: enum 밖 → `기타`/`보도`, importance 1~5로 자르기, 리스트 필드 정리(공백 제거·중복 제거), 누락 필드 기본값
  - 응답에 빠진 id는 1회 재시도(빠진 항목만), 그래도 없으면 `extract_error: true`
  - 항목 단위 캐시 읽기/쓰기, 캐시 적중 항목은 호출에서 제외
- **검증**: `python -m pytest stages/stage02_extract/tests -q` (가짜 LLM 함수 주입)
- **완료 조건**:
  - [x] 정규화·누락 재시도·에러 표시·캐시 적중 시 호출 0회 테스트 통과
- **커밋**: `feat(stage02): Step 2 배치 추출·검증·캐시`

### Step 3. `run.py` CLI + 리포트
- **목표**: 날짜를 받아 Stage 1 출력을 읽고 `extracted.jsonl`·`extract_report.json`을 쓴다.
- **파일**: `stages/stage02_extract/run.py`, `stages/stage02_extract/tests/test_run.py`
- **구현 내용**:
  - 옵션: `--date`, `--model`(기본 `settings.llm.extract_model`), `--effort`, `--batch-size`, `--limit`(앞 N개만, 시험용), `--refresh`, `--sources`/`--out-dir`/`--cache-dir`
  - `--model`을 지정하면 출력 파일명에 모델명을 붙임 (`extracted.claude-haiku-5-5.jsonl`)
  - 배치별 입력·응답 원문 `out/{date}/llm/extract/{model}/batch_NNN.json` 저장
  - 리포트: 모델, 항목 수, 배치 수, 성공/오류 수, 캐시 적중, 입력·출력 토큰 합, 비용 합, 소요시간
  - 종료 코드: 0 = 정상(일부 오류 포함), 2 = 입력 없음·CLI 없음·전 항목 실패(미로그인 등) 치명적
- **검증**: `python -m pytest stages/stage02_extract/tests -q`
- **완료 조건**:
  - [x] 가짜 LLM으로 CLI 실행 시 출력 파일·리포트 스키마 확인 테스트 통과
- **커밋**: `feat(stage02): Step 3 run CLI·extract_report`

### Step 4. 모델 비교 스모크 (Haiku 5.5 vs Opus 5.5)
- **목표**: 실제 날짜 데이터로 두 모델을 돌려 품질·비용·시간을 비교하고 기본 모델을 정한다.
- **파일**: `stages/stage02_extract/compare.py`, `stages/stage02_extract/tests/test_compare.py`, 이 문서(비교 결과 기록)
- **구현 내용**:
  - `compare.py --date D --models A B`: 항목별 `event_type`·`status` 일치율, `people`/`groups` 집합 Jaccard, 오류 수, 토큰·비용·시간 → `out/{date}/compare_extract.json` + 불일치 항목 목록 `compare_extract.md`
- **검증**:
  - `python -m pytest stages/stage02_extract/tests -q`
  - `python stages/stage02_extract/run.py --date today --model claude-haiku-5-5`
  - `python stages/stage02_extract/run.py --date today --model claude-opus-5-5`
  - `python stages/stage02_extract/compare.py --date today --models claude-haiku-5-5 claude-opus-5-5`
- **완료 조건**:
  - [x] 두 모델 모두 전 항목 추출(오류율 기록)
  - [x] 비교 결과·결론(기본 모델)을 이 문서 §4에 기록
- **커밋**: `test(stage02): Step 4 모델 비교 스모크`

> 해결(2026-12-29): 처음 Opus 5.5 호출이 전부 400(`Claude Code 2.1.114 does not support this model; version 2.1.280 or newer is required`) → `claude update`로 2.1.358 업데이트 후 재실행 성공. 같은 실패에 헛호출 26회가 나간 것은 `fix(stage02)` 커밋(4xx 즉시 중단)으로 막음.

### Step 5. 추출 프롬프트 v2
- **목표**: Step 4 비교에서 드러난 두 문제(`공식입장` 과소 판정, 분류 목록 공백)를 프롬프트로 고치고 Haiku로 다시 확인한다.
- **파일**: `stages/stage02_extract/extract.py`, `stages/stage02_extract/tests/test_extract.py`, `docs/DESIGN.md`(event_type·status 기준), 이 문서
- **구현 내용**:
  - `PROMPT_VERSION = "extract-v2"` (캐시 자동 무효화)
  - event_type에 `차트기록`·`시청률`·`기부선행` 추가, 각 분류의 짧은 정의를 프롬프트에 명시
  - status 판정 기준을 예시와 함께 구체화 (소속사·방송사 발표, 본인 SNS·방송 발언 → `공식입장`)
  - people: 글의 주인공·상대방·사건 당사자만. 지나가며 언급된 인물(출연진 나열, 비교 대상 등)은 넣지 않음. 프로그램 기수 같은 접두어 없이 이름만
- **검증**:
  - `python -m pytest stages/stage02_extract/tests -q`
  - v1 결과를 `extracted.claude-haiku-5-5-v1.jsonl`로 보관 후 `python stages/stage02_extract/run.py --date 2026-12-29 --model claude-haiku-5-5`
  - `python stages/stage02_extract/compare.py --date 2026-12-29 --models claude-opus-5-5 claude-haiku-5-5-v1 claude-haiku-5-5`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] Haiku v2 98건 추출, `기타` 비율 감소·Opus 대비 status 일치율 변화를 §4에 기록
- **커밋**: `feat(stage02): Step 5 추출 프롬프트 v2`

---

## 4. 실측 기록

### 프롬프트 v2 (2026-12-29, Step 5) — Haiku 5.5, 같은 입력 98건. Opus는 다시 돌리지 않음(v1 결과를 참고용으로만 사용)
| 항목 | Haiku v1 | Haiku v2 | (참고) Opus v1 |
|---|---|---|---|
| 성공 / 시간 / 비용 | 98 / 273초 / $0.061 | 98 / 277초 / $0.058 | 98 / 221초 / $1.59 |
| `기타` 분류 | 20 | **3** | 15 |
| `공식입장` | 7 | 43 | 19 |
| 평균 인물 수 / 빈 항목 | 2.27 / 3 | **1.48** / 5 | 2.72 / 1 |

- **분류**: `기타` 20 → 3. 새 분류 사용 `차트기록` 12, `기부선행` 6, `시청률` 3. 남은 `기타`는 쿠바 공습(연예 무관)·입시 합격·시상식 후보 1건.
- **status**: Step 4에서 Opus가 맞았던 15건 중 12건을 v2가 `공식입장`으로 바로잡음. v2는 추가로 본인 SNS 게시물·방송 고백 기사 약 27건을 `공식입장`으로 판정 — v2 규칙("본인이 SNS·방송에서 직접 밝힌 내용")대로이며, Opus(v1 규칙)는 이를 `보도`로 둠. 정의가 바뀐 것이라 Opus 대비 일치율(77% → 64%)은 품질 지표로 쓰지 않음.
- **people**: 주변 인물이 빠져 평균 2.27 → 1.48. 31기 기수 접두어 없이 `옥순`·`영호`로 통일. 빈 항목 5건은 프로그램·방송사 중심 기사(시청률·KBS 투표 논란 등)라 당사자가 없음 — Stage 3에서 `works`·제목 키워드로 보완.
- **결론**: v2 채택 (`PROMPT_VERSION = extract-v2`). Opus 재실행은 하지 않음(추출 모델은 Haiku 확정, DESIGN §4.4).
- **Stage 5 주의**: 분쟁·논란 글의 `공식입장`은 "한쪽 당사자의 주장"이다(예: 옥순·영호 SNS 폭로). 본문 작성 시 `event_type`이 논란·법적분쟁이면 "~라고 주장했다"로 쓴다.

### 모델 비교 (2026-12-29, Step 4) — 입력 98건(뉴스 66 + 블로그 32), batch 8, effort low
| 항목 | Haiku 5.5 | Opus 5.5 |
|---|---|---|
| 성공 | 98/98 | 98/98 |
| 호출 / 전체 시간 | 12회 / 273초 | 13회 / 221초 |
| 비용 (CLI 표시 API 환산값) | $0.061 | $1.59 (약 26배) |
| 출력 토큰 | 61k | 24k |
| 평균 인물 수 / 인물 빈 항목 | 2.27 / 3 | 2.72 / 1 |
| 요약에 출처 표현(보도·밝혔다 등) | 80건 | 20건 |

- 일치율(Haiku 기준): event_type 71%, status 77%, importance 완전일치 74%·±1 이내 100%, people Jaccard 0.84, groups 0.92.
- **status**: 불일치 23건 중 15건이 Haiku `보도` ↔ Opus `공식입장`. 표본 확인 결과 Opus 쪽이 맞음(소속사·방송사 발표, 본인 SNS·방송 발언). Haiku는 기사로 전해지면 일단 `보도`로 둠.
- **people**: Opus는 본문에 잠깐 언급된 인물까지 넣음(25건에서 더 많음, 예: 임영웅 차트 기사에 다른 가수들). 표기 정규화는 Haiku가 나음(`31기영호`(Opus) vs `영호`(Haiku)). 사람 겹침으로 묶는 Stage 3에는 주변 인물이 많으면 과병합 위험.
- **event_type**: 불일치 대부분이 분류 목록 공백 때문(차트·기록·기부 → Haiku `기타`, Opus `수상`/`SNS`). 모델보다 enum 설계 문제.
- **summary**: Haiku가 프롬프트의 "~라는 보도" 지시를 더 잘 따름. Opus는 공식 발표 항목은 단정형으로 씀(틀린 것은 아님).
- **결론**: 기본 모델은 **Haiku 5.5 유지**(비용 1/26, 속도 비슷, 클러스터링에 유리한 인물 목록). 단 prompt v2에서 ① `공식입장` 판정 기준을 구체화(소속사·방송사 발표, 본인 SNS·방송 발언은 기사로 전해져도 공식입장), ② event_type에 `차트기록`·`기부선행` 추가 검토 후 다시 비교한다. (enum 변경은 DESIGN 수정 필요)
- 산출물(비커밋): `out/2026-12-29/compare_extract.md`(불일치 61건 표), `compare_extract.json`

- (2026-12-29 Step 3) `run.py --limit 3` 실제 실행: Haiku 5.5 배치 1회(3건) 13.0초, $0.0036, 캐시 생성 17k 토큰.

- (2026-12-29 Step 1) `call_claude()`로 실제 호출 성공: 자동 탐색 경로 `%APPDATA%\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe`, Haiku 5.5 단건 1.4초.

- (2026-12-29) `claude -p --model claude-haiku-5-5 --tools "" --json-schema …` 단건 호출 1.5초, `structured_output`에 스키마 결과가 옴. 도구를 꺼도 Claude Code 기본 컨텍스트로 호출당 약 1만 토큰이 캐시 생성/읽기로 잡힘 → 배치를 키울수록 유리.
- (2026-12-29) Windows PowerShell에서 `claude`(= `claude.ps1`)는 실행 정책으로 막힐 수 있음 → 코드는 `claude.exe` 직접 실행.
