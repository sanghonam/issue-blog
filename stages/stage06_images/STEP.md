# Stage 06 images — STEP 진행표

> 설계: `docs/DESIGN.md` §5 Stage 6 (2026-12-29 변경: 편당 여러 장·공식 채널 우선·크롭/리사이즈·JSONL 이력)

---

### Step 0. 설계 정리
- **목표**: 이미지 출처·가공·저장 방식을 문서로 확정.
- **파일**: `docs/DESIGN.md`, 이 파일
- **완료 조건**:
  - [x] 출처 우선순위(공식 SNS → 프로그램 공식 채널 → 위키미디어), 쓰지 않을 곳 기록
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
- **구현 내용**: 인물·그룹 + 프로그램(works) 기준 쿼리, 등록 계정이 있으면 계정 URL 직접, 승인된 기존 사진이 있으면 재사용 후보로 먼저 표시 → `out/{date}/image_queries.json`
- **완료 조건**:
  - [x] 이효리 편: 인물 쿼리 + `저스트 메이크업`·쿠팡플레이 쿼리가 나온다
- **커밋**: `feat(stage06): Step 2 이미지 검색 쿼리`

### Step 3. 후보 수집 (ego-browser) — 이효리 편 시험
- **목표**: 검색 → 공식 계정 판정 → 후보 이미지 저장·DB 기록.
- **파일**: `ego/collect_images.mjs`, `stages/stage06_images/run.py`
- **구현 내용**: 게시물 간 2~3초 간격, 이슈당 후보 상한, 인스타 로그인 필요 시 중단하고 사용자에게 인계(로그인은 사용자가 직접)
- **완료 조건**:
  - [ ] 이효리 편 후보 수와 출처를 §4에 기록, 사용자가 확인
  > 대기: 이효리 편 1차 수집 완료(후보 14장), 사용자 확인·필터 보완 대기
- **커밋**: `feat(stage06): Step 3 공식 채널 이미지 후보 수집`

### Step 4. 선택·가공·배치
- **목표**: 사람이 고른 사진을 크롭·리사이즈해 초안 이미지 자리에 넣고 캡션에 출처.
- **파일**: `stages/stage06_images/place.py`, `tests/test_image_place.py`
- **구현 내용**: 대표 1:1, 본문 가로형(예: 4:3)으로 중앙 기준 크롭 + 너비 맞춤(Pillow). 좌우반전 없음. `drafts/*.json`의 `image_slot`에 `file`·`credit` 채움, `image_uses` 기록
- **완료 조건**:
  - [ ] 이효리 편 초안에 이미지가 배치된 미리보기 확인
- **커밋**: `feat(stage06): Step 4 이미지 크롭·배치`

### Step 5. 이미지 자리 개수 규칙 확정
- **목표**: Step 3 실측으로 BODY_RULES·Writer의 이미지 자리 수(현재 8~15)를 고친다.
- **파일**: `docs/BODY_RULES.md`, `stages/stage05_render/writer.py`
- **커밋**: `docs: 이미지 자리 수를 실측 기준으로 조정`

---

## 4. 측정 기록

- (2026-12-29 Step 2) 실제 선별 5편 검색어
  - i01 옥순·영호 + 나는 솔로 / i02 송혜교·수지 + 실연당한 사람들을 위한 일곱 시 조찬 모임 / i03 공효진·김고은(작품 없음) / i04 이효리·그레이스안 + 저스트 메이크업(쿠팡플레이) / i05 조윤희 + 솔로라서2(SBS Plus)
  - 작품은 이슈 제목·요약·핵심에 나온 것만(i01의 `무한도전` 제외). 방송사는 본문에서 프로그램명 바로 앞(12자 안)에 붙은 것만 — 처음엔 본문 첫 등장 방송사를 써서 i01이 MBC(영호 글 속 '무한도전')로 잘못 잡혀 고침
  - 등록 계정 0개라 모든 대상에 "공식 계정 찾기" 검색이 붙음 → Step 3에서 찾은 계정을 `official_accounts.yaml`에 쌓는다

- (2026-12-29 Step 3) 이효리 편 1차 수집 — 인스타그램 로그인 없이 실행
  - 계정 찾기: Google `{이름} 공식 인스타그램` 1번째 결과로 @lee_hyolee(인증), @coupangplay(인증) 확인. 그레이스 안 @gracegraceahn·최민석 @_choiminseok은 배지 없음, 본인이 결승 게시물을 올린 계정이라 등록
  - Google `site:instagram.com 이효리 저스트 메이크업` 결과는 대부분 뉴스·연예 요약 계정(@ppo_news, @unnies_all 등) → 공식 아님으로 제외되는 게 맞음
  - 결과: @gracegraceahn 4개 게시물(결승 포함) 9장, @lee_hyolee 이슈 게시물 없음 → 최근 게시물(11/12 "안뇽~") 5장, @coupangplay 0장. 총 14장, 실행 약 6분
  - 문제 ① 로그인 없이는 프로필 격자가 12개까지만 보여, 게시물 많은 방송사 계정(@coupangplay)은 결승 게시물을 못 찾음. Google `site:instagram.com/coupangplay …` 경로를 붙였지만 1건만 나옴 ② 게시물 이미지 셀렉터가 아래 '추천 게시물' 썸네일(640px)까지 잡음 ③ 슬라이드 넘김이 불안정해 같은 게시물도 실행마다 장수가 다름(5→2장) ④ 그레이스 안 결승 사진 중 코스모폴리탄 화보(로고 있음)가 있음 — 계정 주인은 아티스트지만 사진 권리는 잡지 쪽일 수 있음
- (2026-12-29) **방식 변경 — 구글 이미지 검색(단순 방식)**, 사용자 결정: 계정 게시물 방식은 방송 장면 없이 옛날 사진만 나옴
  - `search.py` + `ego/google_images.mjs`: 초안의 머리 인용구(프로그램 표기)·인물 + 이미지 자리 메모 키워드(조사 제거, 2단어)로 검색어 최대 6개 → 구글 이미지(udm=2) 결과의 출처 페이지 상위 4개 → 페이지의 og:image + 본문 큰 사진 2장 저장
  - 이효리 편: 검색어 6개, 후보 37장, 약 4분. 결승 무대 사진(쿠팡 뉴스룸 news.coupang.com 보도자료 6장), 방송 화면(엑스포츠뉴스·뉴스엔·유튜브 썸네일, 손톱 장식 장면 포함), 코스모폴리탄 화보가 나옴 → 계정 방식보다 훨씬 이슈에 맞음
  - 섞여 나온 것: 다른 이슈 카드뉴스(풍자·탑 2장), 콜라주, 연예 요약 계정 카드뉴스 → 고를 때 사람이 뺀다
## 5. 열린 문제
- 인스타그램 로그인·차단 정책 — 하루 수십 건 수준으로 제한
- 프로그램 공식 채널 목록을 `official_accounts.yaml`에 어떻게 쌓을지(프로그램 type 추가)
