# Stage 01 — 수집(collect) 구현 STEP

> 관련 문서: [`AGENTS.md`](../../AGENTS.md) · [`docs/WORKFLOW.md`](../../docs/WORKFLOW.md) · [`docs/DESIGN.md`](../../docs/DESIGN.md) — Stage 1 (1-A 뉴스 / 1-B 블로그)
> 폴더: `stages/stage01_collect/`(실행 틀) + `topics/entertain/collect/`(연예 수집 코드)
> 실행 진입점: `python stages/stage01_collect/run.py --date today` (보통은 `stages/stage07_publish/run_once.py`가 부름)
> 경로 읽는 법 (2026-12-30 주제별 구조): `sources.yaml` → `settings.yaml`(공통)·`topics/entertain/topic.yaml`(연예), `out/{date}` → `out/entertain/{date}`, 연예 전용 코드는 `topics/entertain/`. 아래 작업 기록은 당시 이름 그대로 둔다.
> 진행 방법: STEP 하나 끝날 때마다 검증 통과 확인 → 이 문서 진행표·완료 조건 체크 → 코드와 같은 커밋 (1 STEP = 1 커밋).

---

## 0. 목표와 범위

**하는 것**
- 1-A: 네이버 엔터 랭킹 API(많이 본 / 5분 많이 본 / 공감 많은) + 트렌드 키워드 수집
- 1-A(선택): 뉴스스탠드 스포츠/연예(`?list=ct6`) 순회 수집 (ego-browser, JS 렌더 + 랜덤 회전)
- 1-A: 상위 기사 본문 앞부분 수집 (`body_top_n`) — 언론사 사진은 수집하지 않음
- 1-B: `sources.yaml`의 네이버 블로그 오늘 글 목록 + 본문 수집 (공개 글만)
- 결과를 `out/{date}/` 아래 JSONL/JSON으로 저장, `collect_report.json`·`run.log` 기록

**안 하는 것 (다음 단계)**
- LLM 인물/이벤트 추출 → Stage 02
- 클러스터링/병합/점수 → Stage 03·04
- 이미지 수집 → Stage 06, 블로그 발행 → Stage 07
- 뉴스/블로그 이미지 다운로드 일절 없음

---

## 1. 입출력

### 입력
- `topics/entertain/topic.yaml`(블로그 목록 + `settings.news`) + `settings.yaml`(`settings.body_excerpt_chars` 등 공통)
- 대상 날짜 — `--date today`(KST 오늘) 또는 `YYYY-MM-DD`
- (선택) `data/cache/entertain/news/{date}/newsstand_ct6.json` — ego-browser가 미리 긁어둔 뉴스스탠드 결과

### 출력 (`out/entertain/{YYYY-MM-DD}/`)
| 파일 | 내용 |
|---|---|
| `news.jsonl` | 랭킹/본문 수집한 뉴스 기사 (아래 레코드) |
| `trend_keywords.json` | 엔터 트렌드 키워드 top 20 + `basis_date` |
| `posts.jsonl` | 소스 블로그 오늘 글 (아래 레코드) |
| `collect_report.json` | 채널·블로그별 수집 건수/오류/소요시간 |
| `run.log` | 단계 시작/종료/건수/오류 로그 append |

### 캐시 (`data/cache/entertain/`)
```
data/cache/entertain/news/{date}/ranking_most_viewed.json
data/cache/entertain/news/{date}/ranking_five_minutes.json
data/cache/entertain/news/{date}/ranking_sympathy.json
data/cache/entertain/news/{date}/trend_keywords.json
data/cache/entertain/news/{date}/article_{officeId}_{articleId}.html
data/cache/entertain/news/{date}/newsstand_ct6.json
data/cache/entertain/raw/{date}/{blogId}/list_p{n}.json
data/cache/entertain/raw/{date}/{blogId}/{logNo}.html
```
- 같은 날 재실행 시 캐시 존재하면 재다운로드 스킵 (`--refresh`로 강제)
- 원본 응답은 그대로 저장(디버깅·파서 수정 후 재파싱용)

---

## 2. 폴더·파일 구성

지금 구조 (2026-12-30 주제별 구조 이후):
```
stages/stage01_collect/
├─ STEP.md                  ← 이 문서
├─ run.py                   ← CLI 진입점: 오케스트레이션 + 출력 저장
├─ news.py·blogs.py·parsers.py ← 옛 경로 별칭 (진짜 코드는 topics/entertain/collect/)
└─ tests/
   ├─ fixtures/             ← 실제 응답 샘플(익명화 불필요, 공개 응답)
   └─ test_*.py             ← 단위 테스트(pytest)

topics/entertain/collect/   ← 연예 수집 코드
├─ news.py                  ← [1-A] 랭킹 API + 뉴스스탠드 병합 + 본문 수집
├─ blogs.py                 ← [1-B] 블로그 목록/본문 수집
├─ parsers.py               ← 날짜/JSON/HTML 텍스트 정제 파서 모음
└─ newsstand_ct6.mjs        ← (ego-browser) 뉴스스탠드 ct6 순회 수집 → raw JSON

common/                     ← 여러 단계가 공유하는 유틸
├─ config.py                ← settings.yaml + topics/<주제>/topic.yaml / .env 로드, KST 날짜 유틸
├─ topic.py                 ← 주제 이름 → 설정·출력(out/<주제>/)·캐시(data/cache/<주제>/) 위치
├─ jsonl.py                 ← JSONL 읽기/쓰기(원자적 저장)
└─ http_client.py           ← httpx 래퍼(UA, 타임아웃, 재시도, 호스트별 스로틀, raw 캐시)
```

---

## 3. 구현 STEP (순서대로)

> 형식·규칙: `docs/WORKFLOW.md` §1. **STEP 하나 = 검증 통과 → 이 문서 체크 → 코드와 함께 커밋 1개.**
> 진행표 (끝난 STEP만 `[x]`, 체크 전에 검증 명령 실제 실행):
> - [x] Step 1. 공통 기반 만들기 — `feat(stage01): Step 1 공통 기반 유틸 추가`
> - [x] Step 2. 뉴스 랭킹·트렌드 키워드·상위 본문 수집 — `feat(stage01): Step 2 뉴스 랭킹·트렌드·상위 본문 수집`
> - [x] Step 3. 뉴스스탠드 ct6 (선택) — `feat(stage01): Step 3 뉴스스탠드 ct6 병합`
> - [x] Step 4. 블로그 목록·본문 수집 — `feat(stage01): Step 4 블로그 목록·본문 수집`
> - [x] Step 5. `run.py` CLI + 리포트 — `feat(stage01): Step 5 run CLI·collect_report`
> - [x] Step 6. 테스트·스모크 검증 — `test(stage01): Step 6 fixtures·테스트·스모크 검증`
> - [x] Step 7. 완료 기준(DoD) 확인 — `docs(stage01): Step 7 완료 기준 확인`

### Step 1. 공통 기반 만들기
- **파일**: `requirements.txt`, `common/__init__.py`, `common/config.py`, `common/jsonl.py`, `common/http_client.py`, `tests/test_common.py`
- **검증**: `python -m pytest tests/test_common.py -q` → 32 passed (2026-12-23)
- **완료 조건**:
  - [x] `load_config()`가 기본 `sources.yaml`의 7개 블로그·`settings` 기본값 병합 로드, 누락/중복 id·잘못된 형식은 예외
  - [x] `resolve_date("today")`가 KST 기준 날짜 반환(UTC 경계 변환 포함), 잘못된 날짜는 `ValueError`
  - [x] `write_jsonl`·`read_jsonl` 왕복 일치, UTF-8/`ensure_ascii=False`, 원자적 교체(임시 파일 잔여물 없음)
  - [x] `HttpClient.get_text`가 실패 시 예외 대신 `FetchResult(ok=False, error=...)` 반환, `cache_path` 캐시 읽기·쓰기·`refresh` 동작, 호스트별 스로틀·재시도(429/5xx) 테스트 통과
- **커밋**: `feat(stage01): Step 1 공통 기반 유틸 추가`
- `requirements.txt`: `httpx`, `PyYAML`, `python-dotenv`, `tzdata`, `pytest` — **Windows는 `zoneinfo("Asia/Seoul")`에 `tzdata` 패키지가 필요** (없으면 `ZoneInfoNotFoundError`)
- `common/config.py`
  - `load_config()` → `sources.yaml` 파싱, `settings` 기본값 병합
  - `resolve_date("today" | "YYYY-MM-DD")` → KST 기준 `date` 객체, `yyyymmdd`, `iso_date` 반환
  - 환경변수 `TZ` 대신 `zoneinfo.ZoneInfo("Asia/Seoul")` 사용
- `common/jsonl.py`
  - `write_jsonl(path, rows)` / `read_jsonl(path)`: UTF-8, `ensure_ascii=False`, tmp 파일에 쓴 뒤 `os.replace`로 원자적 교체
- `common/http_client.py`
  - `class HttpClient`
    - 기본 헤더: 브라우저 UA, `Referer` 인자로 받음
    - timeout 10s, 최대 재시도 2회(0.5s → 1s 백오프), `429/5xx`만 재시도
    - 호스트별 최소 요청 간격: `blog.naver.com` 1.0s, `m.blog.naver.com` 1.0s, `n.news.naver.com` 0.5s, `api-gw.entertain.naver.com` 0.2s (+ 지터 0~0.3s)
    - `get_text(url, *, headers=None, params=None, cache_path=None, refresh=False)` → `FetchResult(ok, status, text, error)`
    - `cache_path` 있으면 파일 읽기/쓰기
  - 실패해도 예외를 밖으로 던지지 않고 `FetchResult(ok=False, error=...)` 반환 → 채널/블로그 단위로 격리

### Step 2. 뉴스 랭킹·트렌드 키워드·상위 본문 수집 (`parsers.py`, `news.py`)
- **파일**: `stages/stage01_collect/parsers.py`, `stages/stage01_collect/news.py`, `stages/stage01_collect/tests/test_news.py`, `stages/stage01_collect/tests/fixtures/`(실제 응답)
- **검증**: `python -m pytest stages/stage01_collect/tests/test_news.py -q` → 42 passed (2026-12-23)
- **완료 조건**:
  - [x] 랭킹 3종 정규화(`thumbnail` 미포함·URL·id 규칙): `id=news_{officeId}_{articleId}`, `url=https://n.news.naver.com/article/{oid}/{aid}`, `NEWS_FIELDS` 고정
  - [x] 채널 병합: `channels` 합집합(정규 순서), `rank` 최소값, 빈 `press`/`summary`/`published_at` 보강, rank 순 정렬(순위 없으면 뒤)
  - [x] 트렌드 키워드 20개 정제(`rank`·`keyword`·`topicId`·`searchUrl`만, `thumbnail` 제거, `basis_date`)
  - [x] 상위 `body_top_n` 본문 추출·`body_excerpt_chars`(2500) 컷, 사진 캡션 제외
  - [x] 실패 채널/기사 격리(`errors[]`), 캐시 파일(`ranking_{ch}.json`·`trend_keywords.json`·`article_{oid}_{aid}.html`) 생성·재사용
- **커밋**: `feat(stage01): Step 2 뉴스 랭킹·트렌드·상위 본문 수집`
- **실제 응답에서 확인한 것 (2026-12-23 fixtures 기준)**
  - `most_viewed` 30건에는 `officeName`·`date`(`20261223`)·`url`이 모두 있음
  - `five_minutes`·`sympathy` 30건에는 **`officeName`·`date`가 없음** → `press=""`, `published_at=None`으로 두고, 기사 HTML(`extract_news_article`)에서 `press`/`published_at` 보강
  - 그래서 기사 HTML 요청 = **상위 `body_top_n`건(본문) ∪ `press` 또는 `published_at`이 빈 기사(메타)**. `fetch_article_body: false`면 기사 HTML 요청 자체를 안 함
  - `sympathy`의 `url`은 `https://m.entertain.naver.com/article/...`지만 저장 URL은 `n.news.naver.com`으로 통일
  - 트렌드 키워드 순위는 연속이 아님(실제: 8·18 빠지고 21·22 포함) → 순위 오름차순 정렬만 보장, 20개
  - 기사 HTML 본문 컨테이너: `#comp_news_article` / `._article_content`(현재 엔터 Next), 레거시 `#dic_area`도 지원. 사진 캡션(`end_photo_org`/`img_desc`)·`script`/`style` 제외
  - 응답 1건의 실제 `date` 형식은 `YYYYMMDD` → `parse_news_date`가 ISO(+09:00)로 변환(날짜만 있으므로 `T00:00:00+09:00`)
- 엔드포인트 상수 (2026-12 응답 검증 완료)
```python
ENTERTAIN_API = "https://api-gw.entertain.naver.com"
RANKING_ENDPOINTS = {
    "most_viewed":  "/ranking/most-viewed",    # 30건, rank/officeId/officeName/articleId/title/subContent/count/date
    "five_minutes": "/ranking/five-minutes",   # 30건
    "sympathy":     "/ranking/sympathy",       # 30건 (+ basisTime)
}
TREND_KEYWORDS = "/ranking/trend-keyword"      # 20개, basisDate/rank/keyword/topicId/searchUrl
REFERER = "https://m.entertain.naver.com/ranking"
```
- `fetch_rankings()`: 채널별 GET(JSON 파싱) → 실패 채널은 `errors[]`에 기록 후 계속
- 정규화·병합:
  - 키 `(officeId, articleId)`, `id = f"news_{officeId}_{articleId}"`
  - `channels`: 노출된 채널 전부(중복 제거), `rank`: 가장 작은(좋은) 순위
  - `url = f"https://n.news.naver.com/article/{officeId}/{articleId}"`
  - `press = officeName`, `summary = subContent`, `count`(참고용 저장, 점수에는 미사용), `date` 원값 보관 + `published_at` ISO(+09:00)로 변환
  - `thumbnail` 필드는 **버림** (수집 안 함)
  - `date` 필드 실제 형식은 첫 실행 때 확인해 `parsers.py::parse_news_date()`에 고정 (형식 예: epoch/`YYYY-MM-DD HH:MM` 등 관대하게 처리)
- `fetch_trend_keywords()` → `{"basis_date": ..., "keywords": [{"rank","keyword","topicId","searchUrl"}]}` (`thumbnail` 버림)
- 상위 `body_top_n`(15) 기사 본문 수집:
  - 병합 결과를 `rank` 오름차순 정렬 → 앞에서 `body_top_n`건만
  - `GET https://n.news.naver.com/article/{officeId}/{articleId}` (모바일 `m.news.naver.com` 대체 가능) → 본문 영역 파싱(실제 DOM 확인 후 셀렉터 확정: `#dic_area` 등) → `script/style` 제거 → 공백 정리 → `body_excerpt_chars`(2500자)로 잘라 `body_text`에 저장
  - 본문 실패는 치명적 아님 → `body_text=""`로 두고 진행

### Step 3. 뉴스스탠드 ct6 (ego-browser, 선택 기능)
- **파일**: `stages/stage01_collect/news.py`(병합), `stages/stage01_collect/newsstand_ct6.mjs`, `stages/stage01_collect/tests/test_news.py`
- **검증**: `python -m pytest stages/stage01_collect/tests/test_news.py -q -k newsstand` → 7 passed (2026-12-23) + `newsstand_ct6.mjs` ego-browser 1회 실제 수집 성공(2회 순회, 85건 → `data/cache/news/2026-12-23/newsstand_ct6.json`)
- **완료 조건**:
  - [x] 파일 있으면 `channels: ["newsstand_ct6"]`, `rank: null`로 중복 없이 병합(같은 네이버 URL이면 기존 랭킹 행에 채널만 추가)
  - [x] 파일 없으면 `collect_report.json`에 `newsstand_ct6: skipped`
  - [x] `newsstand_ct6.mjs`는 ego-browser로 1회 실제 수집 성공
- **커밋**: `feat(stage01): Step 3 뉴스스탠드 ct6 병합`
- **실제 페이지에서 확인한 DOM (2026-12-23)**
  - `https://newsstand.naver.com/?list=ct6` — 언론사 패널 `.panel` 3개가 한 화면에 있고, 각 패널 안 `iframe.ifr_arc`가 `include/page/{pressId}.html`을 로드
  - 언론사명: 패널 `h3 a[onclick]`의 `onClickLogo(this, event, '언론사명')` 인자(또는 로고 `img[alt]`)
  - 기사 링크: iframe `contentDocument`의 `a[href]` — 대부분 **언론사 원문 URL**(예: `sports.donga.com/NewsStand/...`, `osen.co.kr/article/...`). 기사 ID(숫자 4자리 이상) 없는 사이트 루트·섹션·언어 링크는 제외
  - `page.reload()`마다 다른 언론사 3곳이 랜덤 로드됨(15초 자동 넘김도 있음) → 2회 순회로 6개 언론사 85건 수집
- **설계 반영 (news.py)**
  - 뉴스스탠드 항목 URL이 네이버 기사면 랭킹과 같은 `id`로 병합, **언론사 원문 URL이면 `office_id=""`, `article_id=""`, `id="news_ns_{sha1(url)[:12]}"`, `url` 원문 유지** → `merge_news_items` 키를 `id` 기준으로 변경
  - `office_id`/`article_id`가 빈 뉴스스탠드 항목은 기사 HTML(본문·메타) 요청 대상에서 제외
  - `newsstand_ct6.json` 형식: `{"collected_at","date","rounds","items":[{title,press,url}]}` (리스트 형식도 허용)
- `python` 쪽: `out/{date}/news.jsonl` 만들 때 `data/cache/news/{date}/newsstand_ct6.json`이 있으면 읽어서 병합
  - 각 항목: `{title, press, url}` → `channels: ["newsstand_ct6"]`, `rank: null`
- `newsstand_ct6.mjs` (ego-browser 스크립트):
  - `createTaskSpace("newsstand-ct6")` → `p1`에서 `https://newsstand.naver.com/?list=ct6` 열기
  - 카드에서 제목/언론사/링크 추출 → `page.reload()` 또는 재이동으로 회전 → `newsstand_rounds`(2)회 반복, 중복 URL 제거
  - 결과를 `data/cache/news/{date}/newsstand_ct6.json`으로 저장, 완료 시 `task.finish()`
  - DOM 셀렉터는 실제 페이지 스냅샷을 보면서 확정 (JS 렌더 대기 필요)
- 이 단계는 **나중에 붙여도 됨**: 파일 없으면 그냥 스킵 (`collect_report.json`에 `newsstand_ct6: skipped`)

### Step 4. 블로그 목록·본문 수집 (`blogs.py`)
- **파일**: `stages/stage01_collect/blogs.py`, `stages/stage01_collect/parsers.py`, `stages/stage01_collect/tests/test_blogs.py`, `stages/stage01_collect/tests/fixtures/`
- **검증**: `python -m pytest stages/stage01_collect/tests/test_blogs.py -q` → 28 passed (2026-12-23) + `python -m pytest -q` → 108 passed
- **완료 조건**:
  - [x] `PostTitleListAsync` 비표준 JSON(`\'`) 정규화 파싱 (`parse_naver_json`)
  - [x] `unquote_plus` 제목 해제 (`decode_title`)
  - [x] `addDate` 상대(`방금 전`/`N분 전`/`N시간 전`/`N일 전`)·절대(`2026. 12. 11.`) 파싱 → `parse_blog_add_date` (now 기준 역산, precision minute/date)
  - [x] 날짜·카테고리·제외어·비공개 필터 (`select_blog_posts`, 최근 글부터 내림차순)
  - [x] RSS `pubDate` 초 단위 시각 승격 (logNo 매칭 → `published_at_precision: "minute"`, 태그 보강)
  - [x] 본문 컨테이너 3종 폴백(`.se-main-container` → `#postViewArea` → `.post-view`)·해시태그 추출·8000자 컷 (`extract_blog_post`)
  - [x] 블로그 오류 격리 (`collect_blogs`: 블로그 1개 실패해도 나머지 저장, `enabled: false` 스킵, 예상 못한 예외도 격리)
- **커밋**: `feat(stage01): Step 4 블로그 목록·본문 수집`
- **구현 노트 (2026-12-23)**
  - `fetch_blog_list`: 목록 API를 `currentPage=1..`로 넘기며 **페이지 전체가 대상 날짜 이전이면 중단**, `countPerPage` 30 고정 → 폴백 체인 `PostList.naver` HTML(앵커별 구간에서 날짜 탐색, 실패 항목 제외) → RSS(최근 50건을 목록 대체, `source="rss"`)
  - 폴백 HTML의 날짜 매칭은 **앵커 뒤 구간(다음 앵커 직전까지) 우선, 없으면 앞 200자** — 앞뒤 넓게 보던 초안은 다음 글의 날짜를 잘못 가져오는 버그가 있어 수정
  - 캐시: `data/cache/raw/{date}/{blogId}/` 아래 `list_p{n}.json`·`list_fallback.html`·`rss.xml`·`{logNo}.html`. **성공 응답만 캐시** → 재실행 시 실패(404 등)했던 요청만 재시도
  - 본문 HTML에 발행 시각 메타가 없어 `published_at`은 목록 `addDate`(역산) 또는 RSS `pubDate`(우선)로 결정
  - fixtures: `blog_list_bang_talk.json`(실제 목록 응답)·`blog_post_bang_talk_224528345418.html`·`blog_rss_bang_talk.xml`

> **2026-12-23 실제 응답으로 검증한 목록 API 동작 (7개 블로그 모두 정상 응답)**
> - `GET https://blog.naver.com/PostTitleListAsync.naver?blogId={id}&currentPage=1&countPerPage=30&categoryNo=0&parentCategoryNo=0` + `Referer: https://blog.naver.com/{id}` → JSON, 30건씩
> - **`viewdate`/`viewDate` 파라미터는 무시됨** (응답 `parameters.viewDate`가 빈 값, 날짜를 바꿔도 같은 최신 30건 반환). 목록은 **최신순으로만** 받아오고 **날짜 필터는 클라이언트에서 `addDate`를 보고** 한다
> - `countPerPage=50`처럼 30 초과로 보내면 서버가 5로 잘라버림 → **30 고정**
> - 응답은 **Java/JS 스타일 JSON**이라 `pagingHtml` 안에 `\'` 같은 JSON 비표준 이스케이프가 섞임 → `json.loads` 전에 정규화 필요(백슬래시+비허용 문자에서 백슬래시 제거, `parsers.py::parse_naver_json()`). `pagingHtml`은 쓰지 않으므로 제거해도 됨
> - `title`은 **URL 퍼센트 인코딩(UTF-8, `+` = 공백)** 상태 → `urllib.parse.unquote_plus(title)`. (HTML 엔티티가 섞인 경우(`&#39;` 등)만 추가 `html.unescape`)
> - `addDate` 형식: 최근 글은 상대표기 `N분 전` / `N시간 전` (예: `34분 전`, `2시간 전`, `11시간 전`), 오래된 글은 절대표기 `2026. 12. 11.` → `parsers.py::parse_blog_add_date(addDate, now_kst)`가 `(published_at_iso, precision)` 반환 (`minute` | `date`)
> - 같은 글 메타: `logNo`(문자열), `categoryNo`(문자열), `commentCount`, `openType`, `isPostNotOpen`
> - **RSS(`https://rss.blog.naver.com/{id}.xml`)가 더 정확한 시각을 줌**: 최근 50건에 대해 `<pubDate>Wed, 23 Dec 2026 20:11:06 +0900</pubDate>`(초 단위) + 카테고리/태그. 그래서 목록 API와 같이 받아 `logNo`로 매칭 → `published_at_precision: "minute"`로 승격. RSS 실패 시 `addDate` 파싱값 사용(`minute` 또는 `date`)

- `fetch_blog_list(blog, date)`:
  - `GET https://blog.naver.com/PostTitleListAsync.naver`
    params: `blogId`, `currentPage=1..`, `countPerPage=30`, `categoryNo=0`, `parentCategoryNo=0`
    headers: `Referer: https://blog.naver.com/{blogId}`
  - `postList[]`를 `currentPage=1,2,…`로 넘기며 **대상 날짜 이전 `addDate`가 나오면 중단** (날짜 필터가 서버에 없으므로). `totalCount`는 블로그 전체 글 수라 페이지 상한으로만 사용
  - `title`: `unquote_plus` → `html.unescape` → 태그 제거
  - 필터: `addDate`가 대상 날짜(과거 날짜를 돌릴 땐 그 날짜)와 같은 글만, `categories` 지정 시 `categoryNo` 포함만, `exclude_title` 매칭 제외, `isPostNotOpen != 0` 제외
  - 폴백 체인: 목록 API 실패 시 `https://blog.naver.com/PostList.naver?blogId=...&viewdate=...` HTML 파싱 → 그래도 실패하면 RSS(최근 50건, `pubDate`로 날짜 필터, `source="rss"` 표시)
- `fetch_post_body(blogId, logNo)`:
  - `GET https://m.blog.naver.com/{blogId}/{logNo}`
  - 컨테이너 우선순위: `.se-main-container` → `#postViewArea` → `.post-view`
  - `script/style` 제거 후 텍스트 정규화, 8000자 상한
  - 태그(`#해시태그`) 있으면 추출, 없으면 `[]`
  - `published_at`: RSS `pubDate`(우선) 또는 목록의 `addDate`(상대표기면 `fetched_at` 기준 역산, 절대표기면 날짜만). 날짜만 있을 때 `published_at_precision: "date"` (예: `2026-12-23T00:00:00+09:00`), 상대/절대 시각이 있으면 `"minute"`
- 실행: 블로그 단위 비동기/스레드 3개 동시, `enabled: false` 스킵, 블로그별 오류 격리
- `posts.jsonl` 레코드:
```json
{
  "id": "bang_talk_224528345418",
  "source_type": "blog",
  "blog_id": "bang_talk",
  "source_name": "연예 INSIDE",
  "log_no": "224528345418",
  "title": "박성광♥ 이솔이 20억 펜트하우스 매각.. 10년 이사 없다던 약속 뒤집고 떠나는 이유는?",
  "url": "https://blog.naver.com/bang_talk/224528345418",
  "published_at": "2026-12-23T20:11:06+09:00",
  "published_at_precision": "minute",
  "category_no": "1",
  "tags": ["박성광", "이솔이"],
  "body_text": "정제된 본문…",
  "body_chars": 1234,
  "fetched_at": "2026-12-23T22:40:05+09:00"
}
```
- `news.jsonl` 레코드 (Stage 2 입력 겸용):
```json
{
  "id": "news_076_0004312345",
  "source_type": "news",
  "channels": ["most_viewed", "five_minutes", "sympathy"],
  "rank": 3,
  "title": "‘에일리와 이혼’ 최시훈, 과거 교제 주장女 등판…",
  "press": "스포츠조선",
  "office_id": "076",
  "article_id": "0004312345",
  "url": "https://n.news.naver.com/article/076/0004312345",
  "published_at": "2026-12-23T09:40:00+09:00",
  "summary": "subContent(있으면)",
  "count": 1234,
  "body_text": "상위 기사만: 본문 앞부분…",
  "fetched_at": "2026-12-23T10:00:03+09:00"
}
```

### Step 5. `run.py` CLI + 리포트
- **파일**: `stages/stage01_collect/run.py`, `stages/stage01_collect/tests/test_run.py`, `common/jsonl.py`(`write_json` 추가)
- **검증**: `python -m pytest stages/stage01_collect/tests/test_run.py -q` → 13 passed (2026-12-23) + `python -m pytest -q` → 121 passed
- **완료 조건**:
  - [x] `--date/--skip-news/--skip-blogs/--skip-newsstand/--skip-bodies/--refresh/--body-top-n/--sources` 동작
  - [x] 4개 출력 파일(`news.jsonl`·`trend_keywords.json`·`posts.jsonl`·`collect_report.json`) + `run.log` 생성
  - [x] 채널·블로그 일부 실패 시 종료코드 0 (오류는 report에 기록), 설정 파일 없음·형식 오류(yaml 오류 포함)·실행 중 치명 오류 시 2
- **커밋**: `feat(stage01): Step 5 run CLI·collect_report`
- **구현 노트 (2026-12-23)**
  - `main(argv, *, client=None, now=None)` — 테스트에서 Mock client 주입 가능. CLI 실행은 `python stages/stage01_collect/run.py`
  - 출력·캐시 기본 위치는 `sources.yaml` 기준: `out/{date}/`, `data/cache/{news,raw}/{date}/`. 테스트용으로 `--out-dir`·`--cache-dir` 추가
  - **스킵한 섹션의 출력 파일은 건드리지 않는다** (재실행 시 기존 `news.jsonl` 보존). report에 `skipped: {news, blogs}`로 명시
  - `settings.news.enabled: false` 또는 enabled 블로그 0개면 해당 섹션 자동 스킵 (뉴스 단독 모드)
  - `collect_report.json`: `{date, started_at, finished_at, skipped, news{channels, unique_articles, bodies_fetched, trend_keywords, newsstand_ct6, errors}, blogs[{blog_id, name, posts_today, bodies_fetched, source, errors}]}`
  - `run.log`는 append: `[start]` → `[news]`/`[blogs]`(건수·오류) → `[done] elapsed`
  - `trend_keywords.json`·`collect_report.json`은 `common/jsonl.py::write_json`(원자적)으로 저장
- 인자:
  - `--date today|YYYY-MM-DD` (기본 `today`)
  - `--skip-news` / `--skip-blogs` / `--skip-newsstand` / `--skip-bodies`
  - `--refresh` (캐시 무시)
  - `--body-top-n N` (기본 `settings.news.body_top_n` = 15)
  - `--sources PATH` (기본 프로젝트 루트 `sources.yaml`)
- 흐름: 설정 로드 → 뉴스(랭킹→트렌드 키워드→뉴스스탠드 병합→상위 본문) → 블로그(목록→본문) → 출력 원자적 저장 → `collect_report.json` 작성 → `run.log` append
- `collect_report.json` 예:
```json
{
  "date": "2026-12-23",
  "started_at": "…", "finished_at": "…",
  "news": {
    "channels": {"most_viewed": 30, "five_minutes": 30, "sympathy": 30, "newsstand_ct6": 0},
    "unique_articles": 58,
    "bodies_fetched": 15,
    "trend_keywords": 20,
    "errors": []
  },
  "blogs": [
    {"blog_id": "blogid1", "name": "블로그이름1", "posts_today": 7, "bodies_fetched": 7, "errors": []}
  ]
}
```
- 종료 코드: 0(정상, 일부 채널 오류 포함), 2(설정 파일 없음/형식 오류 등 치명적)

### Step 6. 테스트·스모크 검증
- **파일**: `stages/stage01_collect/tests/` 전체(`fixtures/`, `test_parsers.py`, `test_news.py`, `test_blogs.py`, `test_run.py`), `tests/test_common.py`
- **검증**: `python -m pytest -q` → **121 passed** (2026-12-23) + 아래 스모크 4개 실제 실행 통과
- **완료 조건**:
  - [x] 전체 pytest 통과 (121 passed)
  - [x] `--skip-blogs --skip-newsstand` 스모크: `news.jsonl` 71건(≥30), `trend_keywords.json` 20개, 본문 15건, errors 0 (31.8s)
  - [x] 전체 실행 스모크: 블로그 7/7 성공, `posts.jsonl` 75건(본문 75건, RSS `minute` precision), 88.2s
  - [x] 뉴스스탠드 파일 있으면 병합(임시 settings `newsstand_ct6: true`): 85건 병합 → 156건, `merged` / 설정 false면 `skipped` (파일 없이도 정상 종료는 단위 테스트 `test_newsstand_file_missing_is_skipped`로 확인)
  - [x] 재실행 시 캐시로 요청 최소화: 재실행 0.2s, 뉴스 캐시 파일 mtime 불변 (`--refresh` 시만 재요청)
- **커밋**: `test(stage01): Step 6 fixtures·테스트·스모크 검증`
- **실측 결과 (2026-12-23, `out/2026-12-23/`)**
  - 뉴스: 랭킹 3채널 30+30+30 → 중복 제거 71건, 상위 15건 본문 수집, 오류 0
  - 블로그: bang_talk 10 / woaltaa 19 / leechanhyun_ 7 / starsports_now 21 / zzamong_meow 5 / polianna825 7 / ysn211 6 = 75건, 전부 본문·태그 포함
  - 뉴스스탠드 ct6 (설정 true 시): 스포티비뉴스 20 / KBS World 18 / 조이뉴스24 16 / 스포츠투데이 13 / 코리아타임스 11 / TV리포트 7 = 85건, 전부 언론사 원문 URL(`news_ns_*`)
  - ysn211은 연예 외(정치/사회) 글 섞임 확인 → 필요 시 `categories`/`exclude_title`로 조정(사용자 결정 사항)
- `tests/fixtures/`: 각 API/페이지 실제 응답 1개씩 저장 (ranking 3종, trend-keyword, 뉴스 본문 HTML, 블로그 목록 JSON, 블로그 본문 HTML)
- 단위 테스트(`pytest stages/stage01_collect/tests`):
  - 랭킹 응답 → 레코드 정규화(필드명, URL, id, thumbnail 미포함)
  - 채널 병합: 같은 기사 2채널 노출 시 `channels` 합집합, `rank` 최소값
  - `trend_keywords` 정제(20개, thumbnail 제거)
  - `addDate`/뉴스 `date` 파서(형식 변형 케이스)
  - 블로그 목록 필터(날짜/카테고리/제외어), 제목 엔티티 해제
  - 본문 정제(스크립트/스타일 제거, 공백 정규화, 길이 컷)
- 스모크:
  - `python stages/stage01_collect/run.py --date 2026-12-23 --skip-blogs --skip-newsstand` → `news.jsonl` ≥ 30건, `trend_keywords.json` 20개
  - `python stages/stage01_collect/run.py --date 2026-12-23 --skip-news` (테스트 블로그 1개) → `posts.jsonl`에 오늘 글
  - `newsstand_ct6.json` 없이도 정상 종료, 있으면 `news.jsonl`에 `newsstand_ct6` 채널 추가
  - 같은 날 재실행 시 캐시로 요청 수가 늘지 않음 (`--refresh` 시만 재요청)

### Step 7. 완료 기준 (Definition of Done)
- **파일**: `stages/stage01_collect/STEP.md`(진행표·체크 갱신), 필요 시 `docs/DESIGN.md`
- **검증**: 아래 체크리스트 전부 + `python -m pytest -q` → 121 passed (2026-12-23)
- **커밋**: `docs(stage01): Step 7 완료 기준 확인`
- [x] `news.jsonl`(14필드)·`trend_keywords.json`(basis_date+20)·`posts.jsonl`(14필드)·`collect_report.json` 스키마대로 생성 (스모크 실측)
- [x] 채널/블로그 하나가 실패해도 나머지는 정상 저장 (단위 테스트: 채널 오류 격리·`test_collect_blogs_records_isolation_and_cache`·run 격리)
- [x] 캐시 재실행 시 네트워크 요청 최소화 (재실행 31.8s→0.2s, 캐시 mtime 불변, 실패 응답만 재시도)
- [x] `--skip-blogs`(뉴스 단독 71건) / `--skip-news`(블로그 단독 75건, news.jsonl 보존) 모드 동작
- [x] pytest 통과(121), 실제 날짜(2026-12-23) 스모크 성공
- **Stage 1 완료. 다음 단계**: Stage 02 (LLM 인물/이벤트 추출) — 이후 Claude Code CLI(`claude -p`)로 확정, API 키 불필요

---

## 4. 설정 (Stage 1이 읽는 부분 — 지금은 `topics/entertain/topic.yaml`의 `blogs`·`settings.news`, 공통값은 `settings.yaml`)
```yaml
blogs:
  - id: blogid1
    name: 블로그이름1
    enabled: true
    categories: []
    exclude_title: ["공지", "이벤트"]
settings:
  timezone: Asia/Seoul
  body_excerpt_chars: 2500
  news:
    enabled: true
    ranking_sources: [most_viewed, five_minutes, sympathy]
    trend_keywords: true
    newsstand_ct6: false          # ego-browser 수집 파일이 있을 때만 반영
    newsstand_rounds: 2
    fetch_article_body: true
    body_top_n: 15
```
- `blogs`가 비어 있거나 모두 `enabled: false`면 `--skip-blogs`와 동일하게 뉴스 단독으로 동작

---

## 5. 구현 시 확인할 것 (실제 응답 기준)
1. 랭킹 API 응답의 `date` 필드 형식 (→ `parse_news_date` 확정)
   - **수정 2026-12-29**: `date`는 날짜만(`YYYYMMDD` → 자정 `T00:00:00`) 온다. 기존에는 값이 있으면 기사 HTML의 정확한 입력 시각으로 덮어쓰지 않아, 12-29 뉴스 66건 중 30건이 자정으로 남았다(많이 본 1위 아일릿 원희 기사도 실제 12-28 14:17). 이제 기사 HTML을 받는 경우(본문 상위 N건·메타 누락 건) 날짜만 있는 값을 정확한 시각으로 바꾼다 → 30건 → 22건. 남은 22건은 본문을 받지 않는 랭킹 8~30위 기사 (요청 수를 늘리지 않으려고 추가 요청은 하지 않음)
2. 랭킹 응답에 `officeName`이 항상 오는지 (없으면 `officeId` → 언론사명 매핑 필요)
3. 뉴스 본문 컨테이너 셀렉터 (`n.news.naver.com/article/...` 실제 DOM 확인)
4. ~~블로그 목록 응답 `addDate` 형식/페이지네이션 동작~~ → **검증 완료(2026-12-23)**: `viewdate` 무시됨·최신 30건 고정·`countPerPage` 30 고정·`addDate`는 `N분 전`/`N시간 전`(최근) 또는 `YYYY. M. D.`(과거)·`title`은 %인코딩 UTF-8·`\'` 비표준 이스케이프 존재·RSS가 초 단위 `pubDate` 제공 (Step 4 상단 참고)
5. `m.blog.naver.com/{id}/{logNo}` 본문 컨테이너가 모든 블로그에서 동일한지 (구 에디터: `#postViewArea`, 스마트에디터ONE: `.se-main-container`)
6. 뉴스스탠드 ct6 페이지의 카드 DOM (ego-browser 스냅샷으로 셀렉터 확정)

---

## 6. 실제 소스 블로그 (2026-12-23 등록)

`sources.yaml`에 등록 완료(지금은 `topics/entertain/topic.yaml`). 7곳 모두 목록 API 응답 확인됨.

| # | blog_id | 이름(RSS 기준) | 주소(제공된 것) | 비고 |
|---|---|---|---|---|
| 1 | `bang_talk` | 연예 INSIDE | https://blog.naver.com/bang_talk/224528345418 | 글번호 포함 주소 제공 → 아이디만 사용 |
| 2 | `woaltaa` | ♡ 순이네 ♡ | https://blog.naver.com/woaltaa | |
| 3 | `leechanhyun_` | 한 사람의 생애, 그 시대의 기록. | https://blog.naver.com/leechanhyun_ | 언더스코어로 끝남 |
| 4 | `starsports_now` | 트렌드 리플레이 | https://blog.naver.com/starsports_now | |
| 5 | `zzamong_meow` | 자몽꾸의 연예소식zip | https://blog.naver.com/zzamong_meow | |
| 6 | `polianna825` | 폴리안나's drama | https://blog.naver.com/polianna825/224523990943 | 글번호 포함 주소 제공 → 아이디만 사용 |
| 7 | `ysn211` | 정보컬렉션 | https://blog.naver.com/ysn211 | 연예 외(정치/사회) 글 섞임 — 필요 시 `exclude_title`/`categories`로 조정 |
