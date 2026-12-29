# Stage 05 — 이슈별 포스트 초안(render) 구현 STEP

> 관련 문서: [`AGENTS.md`](../../AGENTS.md) · [`docs/WORKFLOW.md`](../../docs/WORKFLOW.md) · [`docs/DESIGN.md`](../../docs/DESIGN.md) — §5 Stage 5 · [`docs/TITLE_RULES.md`](../../docs/TITLE_RULES.md) · [`docs/BODY_RULES.md`](../../docs/BODY_RULES.md)
> 폴더: `stages/stage05_render/`
> 실행 진입점: `python stages/stage05_render/run.py --date today`
> 진행 방법: STEP 하나 끝날 때마다 검증 통과 확인 → 이 문서 진행표·완료 조건 체크 → 코드와 같은 커밋 (1 STEP = 1 커밋).

---

## 0. 목표와 범위

**하는 것**
- `issues.json`에서 선별된 이슈(`selected: true`)마다 **포스트 초안 1편**을 만든다 (이슈 1개 = 포스트 1편)
- 제목 후보 4개 생성 → 코드 채점(`title_check`), 본문은 BODY_RULES 틀 → 코드 검사(`body_check`)
- 사람이 확인할 미리보기(`.md`)와 발행용 블록(`.json`)을 함께 쓴다

**안 하는 것**
- 실제 이미지 넣기(이미지 자리 메모만) → 사람 확인 또는 Stage 06
- 네이버 발행 → Stage 07. 이 단계는 초안까지만

---

## 1. 입출력

### 입력 (`out/{date}/`)
- `issues.json` (Stage 4) — `selected`, `post_order`, 이슈 필드, `sources[]`
- `extracted.jsonl` (Stage 2) — 항목별 `key_facts`, `event_type`
- `news.jsonl`, `posts.jsonl` (Stage 1) — 원문 발췌용 `body_text`
- `sources.yaml` → `settings.llm.writer_model`

### 출력 (`out/{date}/`)
| 파일 | 내용 |
|---|---|
| `drafts/{NN}_{issue_id}.json` | 포스트 1편 (스키마: DESIGN §5 Stage 5) |
| `drafts/{NN}_{issue_id}.md` | 사람 확인용 미리보기 (제목 후보·점수·검사 경고 포함) |
| `render_report.json` | 편별 통과 여부·경고·비용 |
| `llm/render/{model}/{issue_id}.json` | LLM 원 응답 |

---

## 2. 폴더·파일 구성

```
stages/stage05_render/
├─ STEP.md        ← 이 문서
├─ material.py    ← 이슈 → 원문 발췌·사실 묶음 (Writer 입력)
├─ checks.py      ← title_check()·body_check()
├─ writer.py      ← 프롬프트·스키마·호출·재작성 1회·미리보기 렌더
├─ run.py         ← CLI + render_report
└─ tests/
```

---

## 3. 구현 STEP (순서대로)

> 진행표 (끝난 STEP만 `[x]`, 체크 전에 검증 명령 실제 실행):
> - [x] Step 0. 설계 정리(1이슈 1포스트) — `docs(stage05): 이슈 1개 = 포스트 1편으로 Stage 5 설계 정리·STEP 작성`
> - [x] Step 1. 글감 모으기 — `feat(stage05): Step 1 이슈별 원문 발췌·사실 묶음`
> - [x] Step 2. Writer 호출·미리보기 + 1편 시험 작성 — `feat(stage05): Step 2 Writer 호출·미리보기·1편 시험 작성`
> - [x] Step 3. 제목·본문 검사·재작성 (3a~3d) — `feat(stage05): Step 3 title_check·body_check·재작성 1회`
>
> 순서 변경 2026-12-29: 검사(구 Step 2)보다 작성(구 Step 3)을 먼저 한다. 근거: 실제 초안 1편을 먼저 보고 규칙·검사 기준을 다듬는 편이 낫다(사용자 결정).
> - [ ] Step 4. `run.py` + 실데이터·모델 비교 — `feat(stage05): Step 4 run CLI·render_report·모델 비교`

### Step 0. 설계 정리(1이슈 1포스트)
- **목표**: 모음 글 전제를 지우고, Stage 5를 이슈별 포스트로 다시 정의한다.
- **파일**: `docs/DESIGN.md`(Stage 5·§5-1·폴더 구조·Stage 7·M3), `docs/TITLE_RULES.md`(§5·T7·T8·§6), `docs/BODY_RULES.md`(채택 표시), 이 문서
- **검증**: `python -m pytest -q` (문서만 변경 → 기존 테스트 그대로 통과)
- **완료 조건**:
  - [x] DESIGN Stage 5: 이슈별 출력(`drafts/`), BODY_RULES 링크, 원문 사용 원칙(변경 날짜·근거), 출처 표기, 스키마·검사
  - [x] TITLE_RULES `외 N건`·"1위 이슈"·`digest.md` 표현 정리
- **커밋**: `docs(stage05): 이슈 1개 = 포스트 1편으로 Stage 5 설계 정리·STEP 작성`

### Step 1. 글감 모으기
- **파일**: `stages/stage05_render/material.py`, `stages/stage05_render/tests/test_material.py`
- **구현 내용**:
  - `build_material(issue, news_by_id, posts_by_id, extracted_by_id)`: 이슈 필드(제목·요약·key_points·status·tone·event_type 최다값) + 항목별 key_facts + 원문 발췌
  - 발췌 선택: 뉴스(순위 좋은 순) → 블로그(최신순), 최대 6건, 건당 1,500자, 합계 8,000자. 본문을 못 받은 기사는 요약으로 대신하고 뒤로 보냄
  - 원문 찾기: `issues.json`의 `sources[].url`로 `news.jsonl`·`posts.jsonl`·`extracted.jsonl`을 찾는다
  - 따옴표 발언 후보 추출(`"…"`, `“…”`) — Writer 힌트 + 검사 기준
  - `backfill_news_bodies()`: 선별 이슈의 뉴스 중 본문이 없는 기사만 기사 페이지를 열어 본문·정확한 시각을 채운다 (Stage 1 `fetch_article` 재사용, 원본 레코드는 바꾸지 않음)
  - 출처 줄 후보: 뉴스 최대 3(언론사별 1), 블로그 최대 2
- **검증**: `python -m pytest stages/stage05_render/tests -q`
- **완료 조건**:
  - [x] 발췌 개수·길이 상한, 정렬, 원문 없는 항목 처리, 따옴표 추출, 출처 중복 제거 테스트 통과
  - [x] 본문 보강: 빈 본문만 요청·같은 기사 1회·실패 격리·시각 보정 테스트 통과
- **커밋**: `feat(stage05): Step 1 이슈별 원문 발췌·사실 묶음`

### Step 2. Writer 호출·미리보기 + 1편 시험 작성
- **파일**: `stages/stage05_render/writer.py`, `stages/stage05_render/run.py`, `stages/stage05_render/tests/test_writer.py`
- **구현 내용**:
  - 시스템 프롬프트(고정): TITLE_RULES·BODY_RULES 요약 + 원문 사용 원칙. 가변 데이터(material)는 user 메시지
  - 출력 스키마: `title_candidates[4]{text,type,hidden_answer,uses_facts}`, `label`, `intro`, `sections[]{image_note, lines[]}`, `outro`, `tags`
  - 코드가 블록 조립(대표 이미지 자리 → 인용구 → 도입 → 전개 → 마무리 → 출처 → 태그)
  - 제목은 검사 전이라 후보 4개를 모두 보여 주고 1번 후보를 임시 제목으로 둔다
  - `run.py` 기본형: `--date --model --effort --only {issue_id}`, 선별 이슈 본문 보강(`backfill_news_bodies`) 후 작성
  - 미리보기 `.md` 렌더 (가운데 정렬 표시는 생략, 줄바꿈 그대로)
- **검증**: `python -m pytest stages/stage05_render/tests -q` (가짜 LLM)
- **완료 조건**:
  - [x] 정상 작성·LLM 실패 시 해당 편만 실패 처리·블록 순서 테스트 통과
  - [ ] 실제 이슈 1편 초안을 사용자가 읽고 의견 (§4에 기록)
  > 대기: 1편(i04 이효리) 작성 완료, 사용자 의견 대기
- **커밋**: `feat(stage05): Step 2 Writer 호출·미리보기·1편 시험 작성`

### Step 3. 제목·본문 검사·재작성
> 2026-12-29 사용자 결정: 제목·본문·사진 모두 검수 단계를 둔다(사진은 Stage 6 Step 3b). 이 Step이 제목·본문 검수다.
> 기준 원본: `docs/REVIEW_RULES.md` §2(T-1~T-13)·§3(B-1~B-17)·§6(실패 흐름). 4개로 나눠 하나씩 커밋한다. (B-17 원문 거리는 `distance.py`로 먼저 구현됨)

#### Step 3a. 본문 코드 검사 `body_check`
- **파일**: `stages/stage05_render/checks.py`, `stages/stage05_render/tests/test_checks.py`
- **구현 내용**: B-1 지어낸 발언(따옴표 안 문장이 원문 발췌에 없음), B-2 길이, B-3 줄 길이, B-4 머리 인용구, B-6 1인칭 한마디 수,
  B-6c 가독성 코드 부분(문장 줄 수·`~고/~며` 연결·같은 어미 연속), B-7 말투, B-8 금지 문구, B-9 되풀이, B-10 태그, B-13 출처
  → 항목별 {id, grade, reason, block} 목록 + 전체 등급
- **검증**: `python -m pytest stages/stage05_render/tests -q`
- **완료 조건**:
  - [x] 항목별 통과/경고/탈락 테스트 (특히 지어낸 발언, 간접 인용을 직접 인용으로 바꾼 경우)
  - [x] 이효리 편 초안에 돌려 결과 확인 — W: 707자(재료 부족 허용), 22자 줄 1개, 6~7줄 문장 3개, ~고/~며 3번 연결 1개.
    "큰 선물이었다"는 뉴스 원문에 직접 인용으로 있어 B-1 통과(사람이 블로그만 보고 간접 인용으로 잘못 판단했었음)
- **커밋**: `feat(stage05): Step 3a 본문 코드 검사(body_check)`

#### Step 3b. 제목 검사 `title_check` + 제목 고르기 `pick_title`
- **파일**: `stages/stage05_render/checks.py`, `stages/stage05_render/tests/test_checks.py`
- **구현 내용**: T-1~T-12 탈락 사유, T-13 점수(TITLE_RULES §6-4), 최고점(동점이면 §4 1순위) 고르기, 전부 탈락이면 폴백 + W
- **검증**: `python -m pytest stages/stage05_render/tests -q`
- **완료 조건**:
  - [x] TITLE_RULES 좋은 예·나쁜 예 통과/탈락·점수 테스트 — 이효리 편 후보 4개: T2 8점 선택, T3 7점, T1 6점, T5 4점(W)
- **커밋**: `feat(stage05): Step 3b 제목 검사·제목 고르기`

#### Step 3c. 모델 검사 (Haiku 1회) `qa.py`
- **파일**: `stages/stage05_render/qa.py`, `stages/stage05_render/tests/test_qa.py`
- **구현 내용**: 원문 발췌 + 초안 → B-14 없는 사실, B-15 한쪽 주장, B-16 판단·추측(인물 마음 짐작 포함), B-6b 공감 문단, B-6c 가독성(모델 부분). 문장·블록 단위로 표시
- **검증**: `python -m pytest stages/stage05_render/tests -q`
- **완료 조건**:
  - [x] 가짜 모델로 판정 반영 테스트 — 이효리 편 실제 Haiku: B-16 1건("이효리의 눈물도 그런 마음이었나 봅니다", 속마음 짐작)만 잡음, $0.003
- **커밋**: `feat(stage05): Step 3c 본문 모델 검사(qa)`

#### Step 3d. 실패하면 고치기 + 실행 연결
- **파일**: `stages/stage05_render/fix.py`(또는 checks.py), `run.py`, `writer.py`(미리보기 맨 위 검수 결과), 테스트
- **구현 내용**: REVIEW_RULES §6-1·6-2 — 제목 전부 탈락이면 제목만 재요청(2회), 본문 F 블록만 재요청(B-1·B-14~16 2회, 형식 1회),
  다시 쓰면 다시 검사, 남은 F는 미리보기 맨 위에. `render_report.json`에 `review_log`
- **검증**: `python -m pytest -q` + 이효리 편 실제 실행
- **완료 조건**:
  - [x] 가짜 모델로 재요청 흐름 테스트
  - [x] 이효리 편 실행 결과 기록(§4)
- **커밋**: `feat(stage05): Step 3d 검수 실패 시 고치기·실행 연결`

### Step 4. `run.py` + 실데이터·모델 비교
- **파일**: `stages/stage05_render/run.py`, `stages/stage05_render/tests/test_render_run.py`, 이 문서(실측)
- **구현 내용**: 5편 전체 작성, `render_report.json`, `--model` 지정 시 `drafts.{model}/`
- **검증**:
  - `python -m pytest -q`
  - `python stages/stage05_render/run.py --date 2026-12-29 --model claude-opus-5-5`
  - `python stages/stage05_render/run.py --date 2026-12-29 --model claude-haiku-5-5`
- **완료 조건**:
  - [ ] 테스트 통과
  - [ ] 12-29 선별 5편 초안 생성, 검사 결과 기록 (§4)
  - [ ] Opus·Haiku 초안을 사용자가 읽고 writer_model 결정 (글 품질에 결정적이므로 사람 판단)
- **커밋**: `feat(stage05): Step 4 run CLI·render_report·모델 비교`

---

## 4. 실측 기록

- (2026-12-29 Step 1) 선별 5편 재료:

  | 편 | 원문 | 발췌 (본문 있음) | 글자 | 따옴표 발언 |
  |---|---|---|---|---|
  | 1 옥순·영호 | 7 | 6 (3) | 4,857 | 6 |
  | 2 송혜교·수지 | 5 | 5 (4) | 5,756 | 0 |
  | 3 공효진 | 2 | 2 (2) | 2,099 | 4 |
  | 4 이효리 | 2 | 2 (2) | 2,298 | 6 |
  | 5 조윤희 | 2 | 2 (2) | 2,204 | 12 |

  - 뉴스 본문은 Stage 1이 상위 15건만 받아 랭킹 16위 이하는 요약(약 120자)만 있음 → 옥순·영호·송혜교는 블로그 본문이 재료의 대부분
  - **본문 보강 추가 후** (실제 요청 5건·성공 5건, 2.5초):

    | 편 | 본문 있는 발췌 | 글자 | 따옴표 발언 |
    |---|---|---|---|
    | 1 옥순·영호 | 3 → 6 | 4,857 → 7,999 | 6 → 33 |
    | 2 송혜교·수지 | 4 → 5 | 5,756 → 6,185 | 0 → 1 |
    | 3~5 | 변화 없음 (원래 본문 있음, 원문 2건뿐) | | |
  - 송혜교·수지는 따옴표 발언이 0개 → BODY_RULES의 "직접 발언 10~20%"를 채울 수 없음. Step 2 검사에서 발언 비율은 경고로만 둔다

- (2026-12-29 Step 2) 1편 시험 작성 — i04 이효리 '저스트 메이크업2' 손톱 사고 고백, Opus 5.5 · effort medium
  - 68초, $0.34 (입력 시스템 프롬프트 약 22.8k 토큰 — 규칙 문서 2개 전문 포함, 출력 7.7k 중 thinking 5.4k)
  - 제목 후보 4개 모두 33~35자. 1번(임시) `반려견 싸움 말리다 손톱 잃은 이효리, 결승서 눈물 흘린 이유?` [T2]
  - 본문 765자(목표 1,000~1,400 미달), 67줄, 최대 줄 19자, 이미지 자리 13, 전개 12블록, 따옴표 줄 19%
  - 따옴표 발언 7개 모두 원문에 그대로 있음. 날짜(25일)·임윤아·티슈·우승자·JTBC 다큐 등 사실도 원문에 있음
  - 사용자 의견: 1번 제목의 "결승서"가 무슨 뜻인지 모르겠다 → TITLE_RULES §1-1 맥락 규칙 추가(프로그램 이름 필수, 이름 없는 장소·상황 단어 금지, 관계없는 사실 두 개 잇기 금지), §3 탈락 표에 추가, Writer 지시 8번 추가(writer-v2). Step 3 `title_check()`에 같은 규칙을 넣는다
  - 재작성(writer-v2, 맥락·줄임말 규칙 반영): 45초, $0.27. 제목 후보 4개 모두 `저스트 메이크업2` 포함(35~37자), 임시 제목 `반려견 싸움에 손톱 잃은 이효리, 저스트 메이크업2서 울컥한 이유?`. 발언 7개 모두 원문 일치. 본문 688자로 여전히 미달, 원문 순서 따라가는 문제도 그대로
  - 문제: ① 원문이 2건(기사 798자 + 블로그 1,500자)뿐이라 기사 문장 순서를 거의 그대로 따라감 — "원문 순서대로 바꿔 쓰지 않는다" 규칙 위반에 가까움 ② 재료가 적어 길이 미달 ③ LLM이 이미지 메모를 `[이미지: …]` 형식으로 써 와 이중 표기 → 조립 시 껍데기 제거로 수정

---

- (2026-12-29) 원문 거리 검사(B-17) 먼저 구현 (사용자: 원문과의 거리도 검증해야)
  - `distance.py`: 발언 제외 서술에서 원문과 연속 12자 이상 같은 구간 → 걸린 문단만 Writer(Opus)로 1회 다시 쓰기
  - 이효리 편: 다시 쓰기 전 원문 그대로 117/419자(문단 5개) → 다시 쓴 뒤 0/455자, 발언은 그대로. 작성+다시 쓰기 41초 $0.14
- (2026-12-29) 공감 문단 규칙(writer-v4, 사용자 결정: 사실에 감정·비슷한 경험을 적절히, 글 길이에 맞춰 약 400자당 1개)
  - 이효리 편: 707자, 공감 문단 2개(반려견 싸움 말리던 아찔함 / 상처를 알아봐 줄 때의 울컥함). 지어낸 개인 경험 없음
  - 원문 거리: 다시 쓰기 전 96자 → 17자(남은 건 '쿠팡플레이 예능 저스트 메이크업 시즌2' 이름 구간). 작성+다시 쓰기 $0.30
  - 남은 문제: "이효리의 눈물도 그런 마음이었나 봅니다"처럼 인물 마음을 짐작하는 문장(B-16 경계), "큰 선물이었다" 간접 인용의 직접 인용화(B-1)
- (2026-12-29) Step 3d 검수 전체 실행 — 이효리 편: 작성 → 원문 거리(문단 3개 다시 씀) → 본문 검사 W 2건 → 가독성 문단 1개 고침
  → 남은 것 B-2 W(685자, 재료 부족 허용) 1건. 제목 T2 최고점 선택. 전체 56초, API 환산 $0.33
- (2026-12-29) 글쓴이 관점 규칙(writer-v6, 사용자 결정: 감정을 더하지 말고 관점을 더한다)
  - 판단 근거: 감정 문장이 이미 20%(상위 글 9%)인데도 기사 같음 → 원인은 기사 순서·관점 없음·인용 과다
  - 검사 추가: B-7b 대명사, B-3b 줄 끝 마침표(코드가 지움), B-7c ~습니다 비율 60% 이상·~어요체 문장
  - 이효리 편 1차: 관점 문장 생김, 따옴표 줄 19→11%, 하지만 ~어요체로 흐름 → B-7c 추가 후 2차:
    관점 4곳(손끝에서 시작된 감동 / 얼굴이 아닌 네일 / 다큐 때 담담함과 대비 / 가장 빛난 건 손톱 하나), 따옴표 줄 10%, ~습니다 중심
  - 남은 것: B-2 W(745자), B-6 W(1인칭 한마디 6번, 기준 5번). 91초, API 환산 $0.51(다시 쓰기가 늘어 비용 증가)
- (2026-12-29 Step 4 1차) 12-29 선별 5편 전체(사진 → 글 → 검수), writer-v7
  - 사진: i01 7/10(3회차, 454초) · i02 4/10(3회차, 372초) · i03 13/10(2회차, 319초) · i04 10 · i05 10/10(3회차, 424초)
  - 글 5편 417초, API 환산 $1.74 · 검수 F 2(i01·i02: 800자 미만, 재료는 원문 4건) / W 3(짧은 글 허용)
  - 사진 기준 비교(out_cmp/, 같은 후보 재검수 + 인물 사진 허용): 통과 7→9 · 4→3 · 13→19 · 10→12 · 10→13, 인물 사진 0~6장
    - 인물 사진 배치는 자연스러움(i02 수지 사진 → 두 사람 인연 문단, i04 화보 → 다큐 회상 문단)
    - 재검수는 Haiku 판정이 흔들려 i02가 4→3장으로 줄었다(캐시 없이 다시 물음) → 같은 후보라도 판정 편차 있음
  - 검사 오탐 2건 수정(f372a42): B-4 머리 인용구 틀, '때마다/보다' 문장 끝
  - Opus·Haiku 작성 비교와 writer_model 결정은 아직 (Step 4 미완)
## 5. 열린 문제

- BODY_RULES §6: 방송 기반 인물 발언 이슈를 뉴스만 있는 이슈보다 먼저 고르라는 권고 — Stage 4 선별에는 아직 반영하지 않음 (표본이 작아 발행 후 통계로 판단)
- 이미지 자리 8~15개를 사람이 채우는 부담이 큼 — Stage 6 공식 SNS 이미지로 일부 채우는 방안은 Stage 6에서 정함
