# Stage 06 images — STEP 진행표

> 설계: `docs/DESIGN.md` §5 Stage 6 (2026-12-29 변경: 편당 여러 장·공식 채널 우선·크롭/리사이즈·JSONL 이력)
> 경로 읽는 법 (2026-12-30 주제별 구조): `sources.yaml` → `settings.yaml`(공통)·`topics/entertain/topic.yaml`(연예), `out/{date}` → `out/entertain/{date}`, 연예 전용 코드는 `topics/entertain/`. 아래 작업 기록은 당시 이름 그대로 둔다.
> **지금 사진 흐름 (2026-12-30)**: 이슈 기사 사진 먼저 → 부족하면 구글 이미지 → 검수 → 대표 사진 1:1. 최소 2장(못 채우면 그 이슈는 빼고 다음 이슈). 공식 SNS 계정 방식(Step 1~3)은 그만뒀다. 실행: `python stages/stage06_images/extract.py --date today` → `pick_main.py` (보통은 `stages/stage07_publish/run_once.py`가 부름). 요약은 §4.

---

### Step 0. 설계 정리
- **목표**: 이미지 출처·가공·저장 방식을 문서로 확정.
- **파일**: `docs/DESIGN.md`, 이 파일
- **완료 조건**:
  - [x] 출처 우선순위(공식 SNS → 프로그램 공식 채널 → 위키미디어), 쓰지 않을 곳 기록 (이후 바뀜: 기사 사진 → 구글 이미지)
  - [x] 저장: `official_accounts.yaml`(계정) + `data/images/index.jsonl`·`uses.jsonl`(이미지 이력) 형식 기록
- **커밋**: `docs(stage06): 이미지 출처·가공·저장 설계 + STEP`

### Step 1. 저장소 — 공식 계정 목록·이미지 이력
- **목표**: 계정 목록을 읽고, 이미지 후보·승인·사용 이력을 JSONL에 저장/조회.
- **파일**: `official_accounts.yaml`(빈 틀 + 예시 주석), `stages/stage06_images/store.py`, `tests/test_image_store.py`
- **구현 내용**:
  - `load_accounts()`: 인물·그룹·프로그램 → 플랫폼별 핸들, `is_official(platform, handle)`
  - `ImageStore(dir)`: index·uses 읽기, `add_candidate()`(sha256 중복 무시), `set_status()`, `approved_for(subject)`, `record_use()`, `used_in(date, issue_id)`
- **검증**: `python -m pytest stages/stage06_images -q`
- **완료 조건**:
  - [x] 같은 파일 두 번 넣으면 1건, 승인 사진 인물별 조회, 같은 글 중복 사용 방지 테스트 통과
  - [x] `official_accounts.yaml` 빈 목록 + 예시 주석, 핸들 정규화(@·대소문자·끝 /), 별칭·공식 사이트 URL 앞부분 일치
- **커밋**: `feat(stage06): Step 1 공식 계정 목록·이미지 이력`

### Step 2. 검색 쿼리 생성
- **목표**: 이슈별로 인물·프로그램 공식 채널을 찾는 검색어/URL 생성.
- **파일**: `stages/stage06_images/queries.py`, `tests/test_image_queries.py`
- **구현 내용**: 인물·그룹 + 프로그램(works) 기준 쿼리, 등록 계정이 있으면 계정 URL 직접, 승인된 기존 사진이 있으면 재사용 후보로 먼저 표시 → `out/{date}/image_queries.json` (이후 바뀜: 검색어는 Step 3f 사진 계획)
- **완료 조건**:
  - [x] 이효리 편: 인물 쿼리 + `저스트 메이크업`·쿠팡플레이 쿼리가 나온다
- **커밋**: `feat(stage06): Step 2 이미지 검색 쿼리`

### Step 3. 후보 수집 (ego-browser) — 이효리 편 시험
- **목표**: 검색 → 공식 계정 판정 → 후보 이미지 저장·DB 기록.
- **파일**: `ego/collect_images.mjs`, `stages/stage06_images/run.py`
- **구현 내용**: 게시물 간 2~3초 간격, 이슈당 후보 상한, 인스타 로그인 필요 시 중단하고 사용자에게 인계(로그인은 사용자가 직접)
- **완료 조건**:
  - [x] ~~이효리 편 후보 수와 출처를 §4에 기록, 사용자가 확인~~ 없어짐: 기록은 했고(후보 14장, `docs/archive/stage06_log_2026-12-29.md`), 사용자가 계정 게시물 방식을 그만두고 구글 이미지 검색으로 바꾸기로 결정(2026-12-29)
- **커밋**: `feat(stage06): Step 3 공식 채널 이미지 후보 수집`

### Step 3b. 사진 검수 (인물·장면)
- **목표**: 엉뚱한 사진(다른 인물 단독, 메모와 다른 장면, 카드뉴스·콜라주)을 사람이 보기 전에 걸러낸다. 사용자 결정(2026-12-29): 제목·본문·사진 모두 검수 단계를 둔다.
- **파일**: `ego/google_images.mjs`(사진 캡션·alt 수집), `stages/stage06_images/review.py`, `stages/stage06_images/tests/test_image_review.py`
- **구현 내용**:
  - 썸네일 비교를 못 한 사진은 버린다(출처 페이지 대표 사진을 확인 없이 가져오던 경우)
  - **인물 확인은 글로**: 모델은 얼굴로 누구인지 판별하지 않는다 → 사진 alt·캡션·바로 주변 글에 주인공 이름이 있으면 통과, 다른 인물 이름만 있으면 탈락, 둘 다 없으면 '확인 안 됨'. 프로그램 포스터 검색어로 찾은 사진은 인물 확인 생략
  - **장면 확인은 모델로**(Haiku, 이미지 입력): 사진 종류(방송 화면·현장 사진·포스터·화보·카드뉴스·콜라주·기타), 사람 수, 이미지 자리 메모와 맞는지(맞음/일부/아님), 한 줄 설명 → 카드뉴스·콜라주·'아님'은 탈락
  - 결과를 후보마다 `review: {pass, reasons, kind, scene_match, desc}`로 저장, 한 장 보기에 통과/탈락 표시
- **검증**: `python -m pytest stages/stage06_images -q`
- **완료 조건**:
  - [x] 이효리 편: 임윤아 단독 사진(쿠팡 뉴스룸)이 통과하지 못하고(확인 필요) 그 이유가 남는다
  - [x] 등급 3단계: 통과(P) / 확인 필요(W: 설명 글·사진 속 글자로 주인공 확인 안 됨) / 탈락(F) — `docs/REVIEW_RULES.md` §4
  - [x] `python -m pytest -q` 217 passed
- **커밋**: `feat(stage06): Step 3b 사진 검수(캡션 인물·모델 장면 확인)`

> 2026-12-29 순서 변경(사용자 결정): 이미지 추출 → 대표 사진 선정 → 글 작성. 검수 통과 목표 10장, 모자라면 추가 검색 후 있는 만큼. 아래 Step 3c~3e가 먼저, Step 4·5는 그 뒤.

### Step 3c. 이슈 재료로 검색어 + 10장 될 때까지 추가 검색
- **목표**: 초안 없이 이슈 재료만으로 사진을 모으고 검수해, 통과 10장을 채운다(안 되면 있는 만큼).
- **파일**: `stages/stage06_images/search.py`(검색어), `stages/stage06_images/extract.py`(회차 반복: 수집 → 검수 → 부족하면 다음 회차), 테스트
- **구현 내용**:
  - 1회차 검색어: `{주인공} {프로그램}` + 핵심 포인트마다 `{주인공} {프로그램} {키워드 2개}`
  - 2회차: 요약 문장의 다른 키워드 조합, 쿼리당 출처 페이지 4 → 8
  - 3회차: `{주인공} {프로그램} 방송`, `{주인공} {프로그램} 출연`
  - 회차마다 새 후보만 추가하고 전체를 다시 검수(기준 사진은 누적), 통과 10장이면 멈춤
- **검증**: `python -m pytest stages/stage06_images -q`
- **완료 조건**:
  - [x] 초안 없이 이효리 편 실행, 회차별 통과 수가 기록된다 (1회차 2장 → 2회차 6장 → 3회차 후보 27장)
  - [x] `python -m pytest -q` 226 passed
- **커밋**: `feat(stage06): Step 3c 이슈 재료 검색어·통과 10장까지 추가 검색`

### Step 3d. 대표 사진 선정
- **목표**: 통과 사진 중 가장 관련 있고 클릭할 만한 1장을 대표로 고른다.
- **파일**: `stages/stage06_images/pick_main.py`, 테스트
- **구현 내용**: 코드 점수(주인공 1~2명, 가로 800px 이상, 정사각형으로 잘라도 얼굴이 남는 비율, 미사용) → 상위 4장을 모델(Haiku)에 보여 주고 핵심 장면·표정으로 1장 + 순위. 결과에 후보 2~3장 남김
- **완료 조건**:
  - [x] 이효리 편 대표 사진과 이유가 나온다 (15번 매일경제 휴지로 눈물 닦는 장면, 대체 6·1번)
- **커밋**: `feat(stage06): Step 3d 대표 사진 선정`

### Step 3e. Writer에 사진 목록 넘기기 (Stage 5와 함께)
- **목표**: Writer가 사진 번호를 골라 배치하고 그 사진에 맞는 문단을 쓴다.
- **파일**: `stages/stage05_render/writer.py`, `stages/stage05_render/run.py`, 테스트
- **구현 내용**: 입력에 `photos: [{no, desc, kind, caption}]`, 대표 사진 고정. 스키마 `sections[{photo_no, lines}]`. `image_slot`에 file·credit·desc가 채워진 채로 조립. B-11 검사(없는 번호·중복)
- **완료 조건**:
  - [x] Writer 입력에 사진 목록(1번 = 대표 고정), 스키마 `sections[{photo_no, image_note, lines}]`, 같은 장면 연달아 쓰지 않기 지시 (writer-v3)
  - [x] 조립: 사진 번호 → `image_slot`에 file·credit·desc, 없는 번호·중복·대표 재사용은 사진 없이 글만 남기고 `photos.issues`에 기록(B-11)
  - [x] 미리보기 .md에 실제 사진(상대 경로)과 출처 표시, `--no-photos`로 예전 방식
  - [x] `python -m pytest -q` 227 passed
  - [x] 이효리 편을 처음부터(추출 → 대표 → 글) 다시 만들어 미리보기 확인
- **커밋**: `feat(stage05): Writer가 확보한 사진 번호로 배치`

### Step 3f. 사진 계획 — 검색어를 Haiku가 만든다 (2026-12-29 사용자 결정)
- 목표: 이슈 종류 → 필요한 장면 → 장면별 검색어. "{주인공} {프로그램}+문장 조각" 방식 대체 (DESIGN Stage 6 "검색어 — 사진 계획")
- 바꿀 파일: `query_plan.py`(새), `extract.py`(계획 사용·저장·실패 시 기존 방식), `review.py`(제목 주인공 = 이슈 인물 누구든), `search.py`(반쪽 이모지 제거), 테스트
- 검증: `python -m pytest -q` + 5편 계획 실제 생성 + i02·i03 실제 검색
- [x] Haiku 계획 → 1회차 장면 검색어, 2회차 넓은 검색어. 유튜브·인스타 검색 빠지면 채움, 30자 넘으면 자름, 포스터·프로필 검색어 금지 (query-plan-v2)
- [x] 계획을 `{iid}_query_plan.json`에 저장해 다시 돌릴 때 그대로 씀. 모델 실패 시 기존 `issue_queries`
- [x] 제목 주인공 검사: 이슈에 나오는 인물(수지·김고은)이면 통과, 모델이 `""`·"빈 문자열"로 답하면 판단 없음으로
- [x] 인스타 설명의 반쪽 이모지 때문에 결과 저장이 멈추던 문제 수정
- 측정 (12-29, 편당 계획 6~7초 $0.002):
  - 검색어: 문장 조각이 사라짐 (예: i02 "송혜교 수지 VIP 시사회", "site:youtube.com 송혜교 수지 시사회"). 후보 설명이 이번 이슈 기사로 모임
  - i02 후보 92장 → 통과 2장, i03 68장 → 3장 (예전 검색어: 중복 빼면 1장·3장 정도). 탈락은 다른 매체 워터마크(i02 27장)·카드뉴스(16·18장)·기준 사진과 다른 장면
  - > 남은 문제: 이 두 이슈는 원본 사진이 본인 SNS 몇 장뿐이고, 기사마다 같은 사진에 자기 워터마크를 얹어 퍼 나른다. 검색어로는 더 늘지 않는다 → 사용자 결정 필요
  - → 결정됨(2026-12-29): 워터마크는 잘라서 쓰고 남으면 버림(I-5d), 이번 장면이 5장 미만이면 자료 사진도 씀(I-4d), 2장 미만이면 그 이슈는 빼고 다음 이슈

### Step 3g. 사진 검수 모델 Haiku → Opus (2026-12-31 사용자 결정)
- **목표**: 사진을 보고 판정하는 정확도 올리기. 패션 쪽에서 사진 검수를 Opus로 올린 뒤 좋아졌다는 사용자 판단 (`topics/fashion/STEP.md` Step 30·31). 모델만 올리고 패션의 다른 로직(보태는 사진 등)은 가져오지 않는다
- **파일**: `settings.yaml`(`llm.image_model: claude-opus-5-5`), `extract.py`·`review.py`·`pick_main.py`(모델 읽는 곳), 골든 `c12_config.json`(llm에 한 줄)
- **구현 내용**: 사진 검수·대표 사진 고르기는 `image_model`(없으면 `qa_model`). 글만 읽는 사진 계획·관련 기사·출처 페이지 거르기는 `qa_model` Haiku 그대로 (`extract_issue`의 `text_model`). `--model`을 주면 예전처럼 전부 그 모델
- **검증**: `python -m pytest -q`
- **완료 조건**:
  - [x] 전체 pytest 통과 (551 passed, 2 skipped). 골든은 설정 한 줄만 추가
  - [ ] 실제 회차에서 걸리는 시간·사용량 확인 (다음 회차 기록으로 확인)
- **커밋**: `chore(stage06): 사진 검수 모델 Haiku → Opus`

### Step 3h. 사진 목록 저장이 잠깐 막혀도 다시 시도 (2026-12-31)
- **목표**: 12-31 14:10 회차가 사진 단계에서 `PermissionError: [WinError 5]`(`index.tmp` → `index.jsonl` 바꾸기)로 멈춰 2편 모두 발행 못 함. 목록 파일(1.2MB)을 사진 한 장 넣을 때마다 통째로 다시 쓰는데, 원드라이브 동기화나 백신이 그 파일을 잠깐 잡고 있으면 윈도우가 바꾸기를 거부한다. 잠깐 쉬고 다시 하게 한다
- **파일**: `stages/stage06_images/store.py`, `stages/stage06_images/tests/test_image_store.py`
- **구현**: `_replace_with_retry` — PermissionError면 0.25초×회차만큼 쉬고 최대 8번(합쳐 약 7초), 그래도 안 되면 오류 그대로
- **검증**: `python -m pytest stages/stage06_images/tests/test_image_store.py -q`
- **완료 조건**:
  - [x] 두 번 막힌 뒤 세 번째에 저장되는 테스트 통과
  - [x] 계속 막히면 8번 뒤 오류를 내는 테스트 통과
  - [ ] 실제 회차에서 같은 오류가 다시 안 나는지 확인
- **커밋**: `fix(stage06): 사진 목록 저장이 잠깐 막히면 다시 시도`

### Step 3i. 대표 사진을 "눌러 보고 싶게" (2027-01-02 사용자 "자극적인게 좋을거같고 인물이 잘 나타나는것도 중요")
- **목표**: 홈피드 카드(1:1 썸네일 + 제목)에서 눌리는 대표 사진. 인물이 크게, 눈길을 끌게, 제목 인물만.
- **바꿀 파일**: `stages/stage06_images/pick_main.py`, `stages/stage06_images/tests/test_image_pick_main.py`, `docs/DESIGN.md`
- **구현 내용**:
  - `SYSTEM`(pick-main-v3): 0 제목 인물 확인(꼭) · 1 인물이 크게 · 2 눈길(강한 표정·극적 순간·과감한 옷) · 3 제목과 맞되 숨긴 답은 남김 · 4 1:1로 잘라도 얼굴
  - 사진마다 `[제목 인물 확인: 설명 글에 OOO / 확인 안 됨]`을 붙이고, 확인된 사진을 먼저 보여 준다(`lead_names`, `title_person_seen`). 시험에서 제목에 없는 사람(에바 차우 SNS 사진)이 뽑혀 넣음
  - `square_crops(..., tight=)`: 지금 자른 안 뒤에 얼굴 쪽을 당긴 안 2개(짧은 변의 65%, 위쪽·한가운데). `square_main(..., system=, tight=)`. 기본값은 그대로라 골든(`tests/refactor`)은 안 바뀜. `main()`만 `SQUARE_FACE_SYSTEM`·`FACE_TIGHT`로 부름
- **근거**: 발행 글 연예 9편 전후 시험(대표 사진 4편 바뀜, 4편 얼굴 당김), 보고서 scratchpad `thumb_test/thumb_compare.html`
- **검증**: `python -m pytest -q --ignore=tools/blog_stats`
- **완료 조건**:
  - [x] 테스트 통과 (당긴 안 2개, 제목 인물 사진 먼저)
  - [ ] 실제 회차 대표 사진에서 제목에 없는 인물이 안 나오는지 확인
- **커밋**: `feat(stage06): Step 3i 대표 사진을 눌러 보고 싶게 (제목 인물 확인·얼굴 당김)`

### Step 4. 이미지 크롭·배치
> 없어짐(2026-12-30 정리): 사람이 사진을 고르지 않게 됐다. 배치는 Writer가 사진 번호로(Step 3e), 대표 1:1 자르기는 `pick_main.py`(Stage 7 STEP 4i, `174084c`)와 발행 직전 확인(Stage 7 Step 5d)이 맡는다. 본문 사진은 비율을 맞춰 자르지 않는다(워터마크 자르기만). `place.py`는 만들지 않았다.
- **목표**: 사람이 고른 사진을 크롭·리사이즈해 초안 이미지 자리에 넣고 캡션에 출처.
- **파일**: `stages/stage06_images/place.py`, `tests/test_image_place.py`
- **구현 내용**: 대표 1:1, 본문 가로형(예: 4:3)으로 중앙 기준 크롭 + 너비 맞춤(Pillow). 좌우반전 없음. `drafts/*.json`의 `image_slot`에 `file`·`credit` 채움, `image_uses` 기록
- **완료 조건**:
  - [x] ~~이효리 편 초안에 이미지가 배치된 미리보기 확인~~ 없어짐: 위 사유. 배치된 미리보기는 Step 3e에서 확인함
- **커밋**: `feat(stage06): Step 4 이미지 크롭·배치`

### Step 5. 이미지 자리 개수 규칙 확정
> 2026-12-29 사용자 결정으로 정함: 목표 10장, 모자라면 있는 만큼 (BODY_RULES §1·§4 반영 완료). 이 Step은 Step 3e와 함께 끝난다.
- **목표**: Step 3 실측으로 BODY_RULES·Writer의 이미지 자리 수(현재 8~15)를 고친다.
- **파일**: `docs/BODY_RULES.md`, `stages/stage05_render/writer.py`
- **완료 조건**:
  - [x] 목표 10장·모자라면 있는 만큼으로 확정 (Step 3e와 함께 끝남). 최소 2장 규칙은 `a70655e`
- **커밋**: `docs: 이미지 자리 수를 실측 기준으로 조정` (따로 커밋하지 않고 Step 3e·BODY_RULES 반영으로 끝남)

---

## 4. 측정 기록

> 날짜별 시행착오 기록(2026-12-29)은 [`docs/archive/stage06_log_2026-12-29.md`](../../docs/archive/stage06_log_2026-12-29.md)로 옮겼다. 결론만 아래에 둔다.

### 이후 바뀐 것 요약 (2026-12-29~30)
- **사진 출처**: 공식 SNS 계정 방식(Step 1~3) → 그만둠(방송 장면 없이 옛 사진만 나옴). 지금은 **이슈 기사 사진 먼저 → 부족하면 구글 이미지** (`fa5c0c3`)
- **검색어**: Haiku가 이슈 종류·장면별로 만든다(Step 3f), 1회차에 `site:youtube.com`·`site:instagram.com` 포함 (`02287a2`). 구글 미리보기 창 원본을 바로 받음 (`28e7f23`)
- **검수**: 설명 글로 인물 확인 + 기준 사진과 같은 장면인지 모델 판정, 장면 판정은 2~3번 물어 다수결 (`fa4fc63`), 판정 결과 재사용 (`c5184d0`)
- **탈락·가공**: 포스터·잡지 표지·카드뉴스·콜라주(3칸 이상) 탈락, 썸네일 문구·워터마크는 잘라서 쓰고 남으면 버림(I-5d, `535503e`), 같은 원본은 한 장만(I-3, `ed37dcd`), 기사 제목 주인공이 다르면 안 씀(I-4a, `1bf8cb2`)
- **장수**: 목표 10장, 안 되면 있는 만큼. 이번 장면 사진이 5장 미만이면 자료 사진도 씀(I-4d, `15310ee`). **통과 2장 미만인 이슈는 빼고 다음 이슈로 채움** (`a70655e`)
- **대표 사진**: `pick_main.py`가 고르고 **1:1로 잘라** 얼굴 온전·글자 아님을 확인, 못 쓰면 다음 후보 (`174084c`, Stage 7 4i). 발행 직전에도 1:1 확인 (Stage 7 Step 5d)
- **속도**: 3탭 동시 검색·검수 동시 16 (`f4463ed`), 이슈별 사진 동시 처리 (`9dfc5a1`)
- **정답 비교**: `gold/2026-12-29.json` + `gold_eval.py` — 12-29 i02·i04 잘못 통과 0, 놓침 0

## 5. 열린 문제
- 인스타그램 차단 정책 — 지금은 로그인 없이 구글 검색 결과의 게시물 사진만 받는다. 하루 9번 돌며 요청이 늘었으니 막히는지 지켜본다
- ~~프로그램 공식 채널 목록을 `official_accounts.yaml`에 어떻게 쌓을지~~ 없어짐: 공식 계정 방식을 그만둠. 파일은 코드가 아직 읽지만(빈 목록) 쓰지 않는다
- 같은 원본 묶기 흔들림 — 실행마다 통과 수가 2~6장 오르내린 적 있음(12-29 i02). 정답 비교에서는 문제 없음
