# 설계도 — 무엇을 왜 이렇게 만드는가

> 2026-12-30 정리. **지금 설계만** 적는다.
> - 지금 어떻게 도는지(일정·고르기 규칙·사진 규칙·글 모양·설정 위치): [`OPERATIONS.md`](OPERATIONS.md)
> - 정리 전 전체 문서(처음 설계·옛 결정 과정): [`archive/DESIGN_2026-12-29.md`](archive/DESIGN_2026-12-29.md)
> - 코드 주석의 옛 절 번호(§4.4, §9.7 등)는 맨 아래 [§8 옛 절 번호 찾기](#8-옛-절-번호-찾기)에서 찾는다.

## 1. 목적과 원칙

**목적**: 네이버 엔터 랭킹과 소스 블로그에서 그 시각에 뜬 연예 이슈를 모아, 이슈마다 사진을 갖춘 글 1편을 써서 내 네이버 블로그에 올린다.

**원칙**

| 원칙 | 뜻 |
|---|---|
| 이슈 1개 = 글 1편 | 모음 글은 쓰지 않는다 |
| 사람 없이 끝까지 | 사진·글 검수는 모델과 규칙이 한다. 사람이 확인하는 단계는 없다 |
| 바로 발행 | 회차 시각이 이미 무작위라 예약하지 않는다(`mode: now`). 예약·임시저장은 설정으로 남김 |
| 실행마다 새로 조사 | 수집은 매번 캐시 없이. 글은 그 시각에 떠 있는 이슈여야 한다 |
| 사진 먼저, 글은 나중 | 있는 사진에 맞춰 글을 쓴다 (Stage 6 → Stage 5) |
| 코드가 할 일은 코드 | 수집·묶기·점수·조립은 코드. LLM은 역할이 정해진 단발 호출만 |
| 원문을 베끼지 않는다 | 사실을 다시 구성해 쓴다. 큰따옴표 발언은 원문에 있는 문장만 |

**안 하는 것**: 비공개 글 수집, 이미지 생성(카드뉴스), 원문 본문 복제, 글 안의 출처 링크·사진 출처 설명.

## 2. 전체 흐름

```
topics/entertain/topic.yaml (소스·주제 설정) + settings.yaml (공통 설정)
   │
   ▼
[1 수집]   뉴스 랭킹·트렌드 키워드·기사 + 소스 블로그 → news.jsonl, posts.jsonl, trend_keywords.json
[2 추출]   글마다 인물·사건·요약 (LLM 배치)        → extracted.jsonl
[3 묶기]   같은 사건끼리 (규칙)                    → clusters.json
[4 병합]   묶음 병합 (LLM 1회) + 점수 + 고르기      → issues.json
   │       └ run_once: 최근 쓴 이슈 빼고 예비로 채움
[6 사진]   기사 사진 → 구글 → 검수 → 대표 1:1       → images/
[5 작성]   사진 목록에 맞춰 글 + 검수·고치기 (LLM)   → drafts/
[7 발행]   계정마다 한 글자씩 입력 → 바로 발행       → publish/{계정}.json
```

- 결과물은 모두 `out/<주제>/{date}/`(연예 `out/entertain/{date}/`), 캐시는 `data/cache/<주제>/`.
- 단계는 앞 단계 파일만 읽고 자기 파일을 쓴다. 그래서 단계 하나만 다시 돌릴 수 있다.
- 단계 명령: `python stages/stageNN_*/run.py --date today`. 한 회차 전체: `python stages/stage07_publish/run_once.py`.
- 브라우저(ego-browser)는 사진 검색(Stage 6)과 발행(Stage 7)에서만 쓴다.

## 3. 주제별 구조

> 2026-12-30 설계·반영. 근거: 홈판 분석(`HOMEFEED_ANALYSIS.md`)에서 패션·미용이 가장 많아(43%) '스타 패션'을 붙이기 위함. 한 저장소 안에 `topics/<주제>/`로 둔다(사용자 결정). 연예는 구조를 바꾼 뒤에도 똑같이 돈다(검수: `docs/archive/REFACTOR_ACCEPTANCE.md`).

### 3.1 공통 / 주제별 경계

| 구분 | 어디 | 무엇 |
|---|---|---|
| 주제마다 다른 것 | `topics/<주제>/` | 수집기, 추출·병합 프롬프트, 고르는 기준(배점·감점·제외), 글쓰기 프롬프트·제목/본문 규칙·검사 값, 소스 목록 |
| 모든 주제 공통 | `common/`, `stages/` | 설정 읽기·HTTP·JSON·LLM 호출, 수집 실행 틀(날짜·캐시·저장·보고서·로그), 추출·병합 계산, 묶기, 점수 계산, 사진, 발행, 발행 기록, 최근 쓴 이슈 거르기 |

연예 주제 파일:

| 파일 | 내용 |
|---|---|
| `topics/entertain/__init__.py` | 이름·표시 이름 |
| `topics/entertain/topic.yaml` | 소스 블로그 목록(`blogs`) + 주제 settings(`posts_per_day`, `news`, `scoring`) |
| `topics/entertain/collect/` | 수집기 `collect(ctx)` + `news.py`·`blogs.py`·`parsers.py`·`newsstand_ct6.mjs` |
| `topics/entertain/extract_prompt.py` | Stage 2 프롬프트·사건 종류·상태 |
| `topics/entertain/merge_prompt.py` | Stage 4 병합 프롬프트 |
| `topics/entertain/pick.py` | 기본 배점, 논란 0.9배 목록, 회차 줄거리 제외 |
| `topics/entertain/write/prompt.py` | 작성 프롬프트·스키마·이모지 후보·굵게/형광펜 수·`PROMPT_VERSION` |
| `topics/entertain/write/check_rules.py` | 제목·본문 검사의 주제별 값(길이 기준 등) |
| `topics/entertain/write/review_prompts.py` | 다듬기·검수 프롬프트 |
| `topics/entertain/write/TITLE_RULES.md`, `BODY_RULES.md` | 제목·본문 규칙. 프롬프트에 전문이 그대로 들어간다 |

다른 주제: `topics/fashion/`(빈 틀, `README.md`에 설계 메모, 수집기는 `NotImplementedError`), `topics/_dummy/`(시험 전용).

- 주제 이름: 영어 소문자·숫자·밑줄(`^[a-z_][a-z0-9_]*$`). 밑줄로 시작하면 시험 전용.
- 주제가 모듈을 안 두면 연예 값을 빌려 쓰지 않고 **오류로 멈춘다**(주제가 섞이면 엉뚱한 글이 나옴).

### 3.2 수집기 결과 모양

주제 수집기는 `topics/<주제>/collect/__init__.py`의 `collect(ctx) -> CollectResult` 하나다. 공통 틀(`stages/stage01_collect/run.py`)이 부르고, 파일 쓰기·보고서·로그는 틀이 한다.

**입력 `ctx`**: `client`(공통 HTTP), `date_iso`, `now`(KST), `settings`(겹쳐 읽은 최종값), `sources`(연예: 켜진 블로그), `cache_root`, `refresh`, `options`(`skip_news`·`skip_blogs`·`skip_bodies`·`skip_newsstand`·`body_top_n`), `log`.

**결과**: `files`(틀이 `out/<주제>/{date}/`에 쓸 파일. `.jsonl`은 줄마다 1건, `.json`은 통째로) + `report`(`collect_report.json` 본문).

- 건너뛴 파일은 `files`에 넣지 않는다 → 이전 파일이 그대로 남는다.
- 실패는 채널·소스 단위로 `report`에 적는다. 전체를 멈추지 않는다.

**항목 한 건** (Stage 2가 읽는 모양)

| 필드 | 필수 | 뜻 |
|---|---|---|
| `id` | 필수 | 주제 안에서 고유 (연예: `news_{office}_{article}`, `{blogId}_{logNo}`) |
| `source_type` | 필수 | `news` \| `blog` (모르는 값은 `blog`처럼 다룸) |
| `title`, `url`, `fetched_at` | 필수 | 제목(HTML 정리 끝), 원문 주소, 받은 시각 |
| `published_at` | 필수 | ISO 8601 +09:00, 모르면 `null` |
| `body_text`, `summary`, `press`/`source_name`, `tags`, `count` | 선택 | 본문 앞부분, 요약, 언론사/블로그 이름, 태그, 조회 수 |
| `channels`, `rank` | 선택 | 순위 채널 이름(화제성 배점 키와 같아야 함), 가장 좋은 순위 |

화제성 보조 신호 파일(연예 `trend_keywords.json`)은 없어도 된다. 없으면 Stage 4가 신호 없음으로 계산한다.

### 3.3 설정 읽는 순서

| 파일 | 담는 것 |
|---|---|
| `settings.yaml` (루트) | 모든 주제 공통: `timezone`, `cluster_window_hours`, `body_excerpt_chars`, `llm`, `publish` |
| `topics/<주제>/topic.yaml` | 그 주제: `blogs` + `settings`의 `posts_per_day`, `news`, `scoring` |

겹쳐 읽는 순서(뒤가 앞을 덮어씀, `deep_merge`: dict는 재귀, 리스트·값은 통째로 교체):

1. 공통 코드 기본값 (`common/config.py`)
2. 주제 코드 기본값 (연예: `pick.py` 등)
3. `settings.yaml`
4. `topics/<주제>/topic.yaml`

- 주제는 공통 값도 덮어쓸 수 있다(예: 패션만 다른 `llm.writer_model`).
- `Config.root`(`out/`·`data/`의 부모)는 늘 프로젝트 루트다.
- 호환: `load_config(path)`로 파일을 직접 주거나 `SOURCES_PATH`·`--sources`가 있으면 그 파일 하나만 읽는다(옛 테스트·시험용, 결과는 그 파일 옆 `out/`).
- **`posts_per_day`(topic.yaml)**: Stage 4를 따로 돌릴 때 고를 편수 기본값이다. 운영 회차(`run_once`)는 Stage 4에 `--posts posts_per_run`(2)을 넘기므로 쓰지 않는다. 계정별 하루 최대 편수는 이것이 아니라 `publish_accounts.yaml`의 `posts_per_day`다(없으면 하루 회차 수).

### 3.4 주제 고르기와 출력 위치

- 입구: `run_once.py --topic entertain` (기본값 `entertain`). 루틴은 인자 없이 부른다.
- 단계별 `run.py`에는 `--topic`이 없다. 환경변수 **`ISSUE_TOPIC`**으로 받는다(없으면 `entertain`). `run_once`가 자식 단계에 항상 넘긴다.
- 모르는 주제 이름이면 설정 오류로 멈춘다(종료 코드 2).

| 무엇 | 위치 |
|---|---|
| 결과물 | `out/<주제>/{date}/…` |
| 캐시 | `data/cache/<주제>/…` (연예 `data/cache/entertain/{news,raw,extract}/`) |
| 발행 기록 | `out/<주제>/{date}/publish/{계정}.json`. `--out-dir`를 줘도 늘 이 자리 |
| 잠금 | 연예 `data/run_once.lock`, 다른 주제 `data/run_once.<주제>.lock` (주제끼리는 서로 막지 않음) |
| 사진 저장소 | `data/images/` (주제와 상관없음) |

- 최근 쓴 이슈 거르기는 **같은 주제 기록만** 본다. 다른 주제가 같은 스타를 다룰 때 서로 거를지는 그 주제를 만들 때 정한다.

### 3.5 계정별 주제

`publish_accounts.yaml`의 계정마다 `topic`(없으면 `entertain`). `run_once --topic X`는 `topic`이 X인 계정에만 배정한다(`accounts_for_topic`).

- `settings.publish.topic`과는 다른 값이다. 그쪽은 네이버 발행 창의 "주제" 선택(지금 `null`)이다.

### 3.6 옛 경로 별칭

기존 테스트는 옛 경로(`stages.stage01_collect.news` 등)를 불러 `monkeypatch`한다. 그래서 옛 파일은 새 모듈을 **같은 모듈 객체**로 가리킨다.

```python
# stages/stage01_collect/news.py
import sys
import topics.entertain.collect.news as _m
sys.modules[__name__] = _m
```

- `from ... import *`는 쓰지 않는다(바꿔 끼운 함수가 진짜 모듈에 안 닿음).
- 상수만 옮긴 곳(예: `writer.PROMPT_VERSION`)은 옛 모듈에서 같은 객체를 다시 내보낸다.
- 별칭은 테스트를 새 경로로 옮길 때까지 둔다. 언제 지울지는 패션 붙일 때 정한다.

### 3.7 새 구조에서 지킬 이름

검수 테스트(`tests/refactor/`)가 부르는 이름이다. 바꾸지 않는다.

- `common/topic.py`: `DEFAULT_TOPIC = "entertain"`, `current_topic()`, `topic_dir(name)`(이름 규칙 위반 시 `ValueError`), `load_topic(name)`, `out_root(name)`, `cache_root(name)`, `lock_path(name)`
- `common.config.load_config()`: 인자·`SOURCES_PATH`가 없으면 `current_topic()` 주제로 겹쳐 읽음. 모르는 주제는 `ValueError`/`FileNotFoundError`
- `stages/stage07_publish/accounts.py`: `accounts_for_topic(accounts, topic)`
- `stages/stage07_publish/run_once.py`: `--topic`, 자식에 `ISSUE_TOPIC`을 항상 `env=`로. 모듈 이름 `subprocess`, `load_config`, `load_accounts`, `ROOT` 유지
- `topics/_dummy/`: `topic.yaml` = `blogs: []`, `settings: {posts_per_day: 1, llm: {writer_model: dummy-writer}, dummy: {only: true}}`. `collect(ctx)` → `items.jsonl` 1건(`id: dummy_1`) + `report: {"dummy": {"items": 1}}`
- `topics/fashion/`: `README.md` + `collect.collect(ctx)` → `NotImplementedError`

### 3.8 아직 안 한 것 (패션 때 다시 봄)

- Stage 6 프롬프트의 "연예" 낱말, 검색어의 방송사 목록(`queries.CHANNELS`)은 공통에 그대로 있다.
- Stage 6이 연예 수집 캐시에서 기사 사진을 읽는 부분도 그대로다.
- `REVIEW_RULES.md`는 공통 검수 문서로 둔다.
- 패션 루틴은 패션 수집기가 생긴 뒤 따로 만든다.

## 4. LLM 호출

모든 LLM은 로그인된 **Claude Code CLI(`claude -p`)**로 부른다. API 키는 두지 않는다. (`common/llm.py`)

| 역할 | 모델 (`settings.llm`) | 어디서 | 입력 → 출력 |
|---|---|---|---|
| ① 추출 | `extract_model` Haiku | Stage 2 | 글 8개 배치(제목 + 본문 앞 2,500자) → 인물·사건·상태·요약 |
| ② 병합 | `merge_model` Haiku | Stage 4 | 묶음 요약만(본문 없음) → 이슈 병합·제목·요약 |
| ③ 작성 | `writer_model` Opus | Stage 5 | 이슈 재료 + 원문 발췌 + 사진 목록 + 규칙 문서 → 제목 후보·본문 |
| ④ 검수 | `qa_model` Haiku | Stage 5 | 초안 vs 재료 → 문제 항목 |
| 사진(글) | `qa_model` Haiku | Stage 6 | 사진 계획(검색어)·관련 기사·출처 페이지 거르기 |
| 사진(보기) | `image_model` Opus | Stage 6 | 사진 검수·대표 사진 고르기 (2026-12-31부터. 그전에는 Haiku) |

- **모델 고르는 원칙**(2026-12-29): 같은 입력으로 Haiku·Opus를 비교해 차이가 없으면 Haiku, 글 품질에 결정적이면 Opus. 실행 때 `--model`로 덮어써 비교할 수 있다.
- 호출: `claude -p --model M --effort E --tools "" --no-session-persistence --output-format json --system-prompt S --json-schema J`, 사용자 메시지는 stdin. 결과는 `structured_output`.
- `effort: low`(글쓰기·고쳐 쓰기만 `writer_effort: medium`, 2026-12-31부터), `timeout_sec: 300`, `batch_size: 8`, `concurrency: 4`(추출 배치·글쓰기를 동시에).
- 작업 폴더는 프로젝트 밖 임시 폴더(프로젝트 `CLAUDE.md`가 프롬프트에 섞이지 않게).
- Windows는 npm 래퍼 대신 `.../@anthropic-ai/claude-code/bin/claude.exe`를 직접 실행.
- `temperature`는 Claude Code가 노출하지 않는다. 결정성은 스키마·enum 검증·캐시로 챙긴다.
- `claude`가 없으면 추출·병합·작성 단계는 종료 코드 2로 멈춘다. 병합 호출만 실패하면 묶음을 그대로 이슈로 올린다.
- 시스템 프롬프트는 날짜·데이터 없이 고정, 바뀌는 데이터는 사용자 메시지에만. 프롬프트를 바꾸면 `PROMPT_VERSION`을 올린다.

## 5. 단계별 설계

### Stage 1. 수집

**출력**: `news.jsonl`, `posts.jsonl`, `trend_keywords.json`, `collect_report.json`

**뉴스 (1-A)**

| 소스 | 접근 |
|---|---|
| 많이 본 뉴스 / 5분 많이 본 / 공감 많은 | `GET https://api-gw.entertain.naver.com/ranking/{most-viewed,five-minutes,sympathy}` (JSON, 각 30건) |
| 트렌드 키워드 | `GET https://api-gw.entertain.naver.com/ranking/trend-keyword` (JSON, 20개) |
| 뉴스스탠드 스포츠/연예(ct6) | ego-browser 순회. 지금 꺼 둠(`newsstand_ct6: false`) |

- 기사 id `{officeId}_{articleId}`, 주소 `https://n.news.naver.com/article/{officeId}/{articleId}`.
- 여러 채널에 나온 기사는 하나로 합치고 `channels[]`에 모두, `rank`는 가장 좋은 순위.
- 상위 `body_top_n`(15)건은 본문 앞부분도 받는다.
- 채널 하나가 실패하면 그 채널만 건너뛰고 보고서에 적는다.

**소스 블로그 (1-B)**

- 목록: `PostTitleListAsync.naver`(최신 30건) → 날짜는 `addDate`로 거른다. 실패하면 `PostList.naver` HTML → RSS 순으로 대신 쓴다.
- 시각 보강: RSS `pubDate`를 `logNo`로 맞춘다.
- 본문: `m.blog.naver.com/{blogId}/{logNo}`의 `.se-main-container`(없으면 `#postViewArea`).
- 요청 간격 1.0~1.5초 + 흔들림, 동시 3, 타임아웃 10초, 2회 재시도. 블로그 하나가 실패해도 전체는 계속.
- 블로그가 하나도 없으면 뉴스만으로 돈다.

**news.jsonl 한 줄**

```json
{"id": "news_076_0004312345", "source_type": "news", "channels": ["most_viewed", "sympathy"], "rank": 3,
 "title": "…", "press": "스포츠조선", "office_id": "076", "article_id": "0004312345",
 "url": "https://n.news.naver.com/article/076/0004312345", "published_at": "2026-12-23T09:40:00+09:00",
 "summary": "…", "count": 1234, "body_text": "상위 기사만", "fetched_at": "2026-12-23T10:00:03+09:00"}
```

**posts.jsonl 한 줄**

```json
{"id": "blogid1_223456789012", "source_type": "blog", "blog_id": "blogid1", "source_name": "블로그이름",
 "log_no": "223456789012", "title": "…", "url": "https://blog.naver.com/blogid1/223456789012",
 "published_at": "2026-12-23T09:12:00+09:00", "category_no": "12", "tags": ["…"],
 "body_text": "…", "body_chars": 1234, "fetched_at": "…"}
```

### Stage 2. 추출

**입력**: `news.jsonl` + `posts.jsonl` → **출력**: `extracted.jsonl`

- 8개씩 배치로 ① 추출 모델에 보낸다(동시 4). 결과는 `id`로 원본과 합친다.
- 글마다 출력:

```json
{"id": "…", "people": ["장원영"], "groups": ["IVE"], "works": [], "event_type": "열애", "status": "보도",
 "summary": "…", "key_facts": ["…"], "importance": 3}
```

- `event_type`(하나): 열애, 결별, 결혼, 임신출산, 이혼, 컴백, 신곡, 앨범, 작품출연, 캐스팅, 작품공개, 수상, 차트기록, 시청률, 기부선행, 예능, 방송발언, SNS, 사건사고, 법적분쟁, 논란, 건강, 사망, 광고화보, 행사, 기타
- `status`: `보도` | `공식입장` | `루머` | `의견/분석`. 소속사·방송사 발표, 본인 SNS·방송 발언·인터뷰를 전하는 글은 `공식입장`.
- 정규화: 인물은 실명/활동명만(직함·띄어쓰기 없이), 솔로 활동도 그룹을 같이 적는다.
- enum 밖 값은 `기타`/`보도`로. JSON이 깨지면 1번 다시, 그래도 안 되면 `extract_error: true`로 남기고 진행.
- 캐시: `sha1(model + prompt_version + 제목 + 본문 앞부분)` → `data/cache/<주제>/extract/`. 같은 기사는 다시 부르지 않는다.

### Stage 3. 묶기

**입력**: `extracted.jsonl` → **출력**: `clusters.json`, `cluster_report.json`. LLM은 쓰지 않는다.

아래 중 하나라도 맞고 시간차가 `cluster_window_hours`(72) 안이면 연결한다(Union-Find).

| 규칙 | 조건 |
|---|---|
| `same_event_person` | 같은 사건 종류 + 공유 인물 1명 이상 |
| `same_event_group` | 같은 사건 종류 + 공유 그룹 + 그룹 단위 사건(컴백·신곡·앨범·작품출연·예능·행사·수상·광고화보) |
| `etc_entities` | 한쪽이 `기타` + 공유 인물·그룹·작품 2개 이상 |
| `people_2plus` | 공유 인물 2명 이상 (사건 종류 무관) |
| `person_work` | 공유 인물 1명 + 공유 작품 1개 이상 (사건 종류 무관) |

- 정렬: 글 수 → 뉴스 최고 순위 → 이른 시각. id `c01…`.
- 묶음마다 `size`, `news_count`, `blog_count`, `event_types`, `statuses`, `subjects`, `people`, `groups`, `works`, `best_rank`, `channels`, `max_importance`, `item_ids`, `sources`, `time_range`, `items[]`(원문 요약), `evidence[]`(왜 묶였는지).

### Stage 4. 병합·점수·고르기

**입력**: `clusters.json` → **출력**: `issues.json`, `merge_report.json`

**병합 (LLM 1회)**

- 묶음 요약만 보낸다(본문 없음). "같은 실제 사건만 합치고, 같은 인물이라도 다른 사건이면 합치지 말 것."
- 출력: 이슈마다 `cluster_ids`, `title`, `summary`, `status`, `key_points`, `headline_people`, `importance`.
- 코드 후처리: 모르는 id 무시, 중복 배정은 첫 이슈만, 빠진 묶음은 단독 이슈로. 제목 60자·요약 300자 컷.
- 이슈에 `sources[]`, `blog_count`(서로 다른 블로그), `news_count`(서로 다른 언론사), `max_news_rank`, `signals`를 붙인다.

**① 화제성 Heat (0~100)**

| 축 | 배점 | 계산 |
|---|---|---|
| Reach | 40 | `min(40, 40·R_most + 15·R_five + 20·R_symp + 15·T_trend)` · `R(r)=(31−r)/30`, `T(r)=(21−r)/20` (`reach_weights`) |
| Spread | 25 | `min(15, 5·블로그 수) + min(10, 2.5·언론사 수)` |
| Velocity | 20 | 최신 항목 ≤2h 12 / ≤6h 8 / ≤12h 4 + 최근 3시간 새 항목 `min(5, 2·N)` + 랭킹 상승폭(지금 0) |
| Substance | 15 | `(importance−1)·2` + 공식입장 5 / 보도 2 / 루머만 0 + `key_facts` 2개 이상 2 |

감점: 루머만 −10, 단일 출처 −5, 24시간 새 항목 없음 −10, **처음 터진 지 24시간 넘음 −20**(48시간 넘으면 후보에서 뺌), 회차 줄거리 이슈는 후보에서 뺌. 무거운 이슈(사망·사건사고 등)는 `tone: "heavy"`.

**② 진입 기회 Opportunity (0~100)** — 수요는 오르는데 경쟁 글은 적은가

| 요소 | 배점 |
|---|---|
| 초기 급상승 | 30 — 5분·트렌드엔 있고 많이 본 뉴스엔 아직 없음 `20·R_five + 10·T_trend` |
| 블로그 우위 | 25 — `25 · 블로그 / (블로그 + 언론사)` |
| 신규·싱싱함 | 20 — 오늘 첫 등장 10 + 최신 ≤2h 10 (≤6h 5) |
| 랭킹 상승 | 15 — 지금 0 (스냅샷 없음) |
| 포화 감점 | 많이 본 1~10위 −20, 11~30위 −10, 언론사 5곳 이상 −10 |

**③ 고르기 — 화제성 관문 + 비율 자리**

1. 후보 풀: Heat 상위 `편수 × candidate_ratio(4)`개.
2. 대표 자리: `max(1, round(편수 × anchor_ratio(0.4)))`개를 Heat 순으로 → `role: anchor`.
3. 나머지: `pick_score = 0.6·heat + 0.4·opportunity` 순 → `rising` / `niche` / `pick`. 논란·사건사고·법적분쟁은 `pick_score` ×0.9.
4. 고른 이슈는 `selected: true`, `post_order`. 풀 안 나머지는 `in_pool: true`(예비).

- 단순 합산 대신 관문을 둔 이유: 진입 기회는 포화 감점 때문에 가장 뜨거운 이슈에서 낮게 나온다. 합산만 하면 미지근한 이슈가 앞선다.
- 원시 조회 수 대신 **순위**를 쓴다(언론사·시간대별 편차가 큼).
- 지금 계산 못 하는 것: 랭킹 상승폭(스냅샷 없음 → 0), 채널별 순위(최소 순위로 근사). 오늘 첫 등장은 전날 `issues.json`과 인물이 겹치는지로 본다.
- 운영 회차에서 최근 쓴 이슈를 빼고 채우는 규칙은 [`OPERATIONS.md` §4](OPERATIONS.md#4-이슈-고르기-규칙-한곳에-모음).

**issues.json 이슈 한 건 (줄임)**

```json
{"id": "i01", "rank": 1, "title": "…", "summary": "…", "key_points": ["…"], "status": "복합",
 "headline_people": ["…"], "importance": 4, "blog_count": 3, "news_count": 2, "max_news_rank": 4,
 "signals": ["entertain_most_viewed", "trend_keyword", "blog"],
 "heat": 87.4, "heat_breakdown": {"reach": 34.0, "spread": 22.5, "velocity": 18.0, "substance": 13.0, "penalty": 0},
 "opportunity": 41.0, "pick_score": 66.5, "role": "anchor", "tone": "normal", "flags": [],
 "selected": true, "post_order": 1, "in_pool": true, "sources": [{"type": "news", "press": "OSEN", "rank": 4, "url": "…"}]}
```

### Stage 6. 사진 (글쓰기보다 먼저)

**입력**: `issues.json`(selected) → **출력**: `images/{이슈}_photos.json`, `images/selection.json`, `{이슈}_main_1x1.jpg`

> 순서를 사진 → 글로 바꾼 이유(2026-12-29): 글을 먼저 쓰면 사진 없는 자리가 생기고, 자리 메모로 검색하다 엉뚱한 사진이 들어왔다.

1. **사진 계획** (`query_plan.py`, Haiku 1회): 이슈 종류, 필요한 장면 2~4개와 장면별 사진 출처·검색어, 모자랄 때 넓은 검색어. 실패하면 이슈 재료로 만든 기존 검색어.
2. **0회차 — 이슈 기사 사진** (`article_list.py`): 기사 목록(원문 기사 + 네이버 뉴스 검색, 최대 30) → 날짜(이슈일 −3~+1일)·Haiku로 이번 이슈 기사만 → 사진 수·설명에 인물 이름이 있는 상위 5개 기사의 사진.
3. **1·2회차 — 구글 이미지** (`search.py`, 동시 탭 3): 목표에 모자랄 때만. 출처 페이지 제목으로 이번 이슈인지 먼저 거른다.
4. **검수** (`review.py`): 회차마다 전체를 다시 본다(이미 판정한 사진은 다시 부르지 않음). 같은 원본 묶음은 주인공이 보이고 장면이 맞는 사본 하나만.
5. **고르기** (`extract.py`): 목표 10장, 최소 5장(2026-12-30 2 → 5, 사용자: "2장은 오바", "5장은 있어야"). 구글 1회차 맨 앞에 이슈 자체를 찾는 검색어 2개(인물 + 이슈 핵심어, 예: "박나래 무혐의"). 이번 장면 사진이 5장 미만이면 자료 사진 허용, 그래도 최소에 못 미치면 '이번 이슈 아님'으로 뺀 구글 페이지에서 주인공 단독 사진으로 최소까지만 채움(`fill_person`, 사용자: "조보아 단독사진들로 최소만 채우면되지"). 최소에 못 미치면 예비 이슈로 바꾼다(최대 5개). 예비는 후보 풀 안 rank 순 → 바닥나면 풀 밖 rank 순(최근에 쓴 이슈·`expired`·`episode`는 건너뜀. 2026-12-30 21:20 회차에 풀 8개 중 4개가 오늘 쓴 이슈라 예비 2개로 1편만 발행 → 사용자 결정 "없으면 후보풀 밖이라도") → `selection.json`(`posts`, `skipped`).
6. **대표 사진** (`pick_main.py`): 코드 점수(주인공·1~2명·해상도·정사각형 여유·사용 이력) 상위를 Haiku에 보여 순위 → 1:1로 자른 안을 보여 고른다. 쓸 만한 안이 없으면 다음 순위로.

- 검수 기준·실패 처리: [`REVIEW_RULES.md`](REVIEW_RULES.md). 규칙 요약: [`OPERATIONS.md` §5](OPERATIONS.md#5-사진-규칙).
- 가공은 자르기·크기 조정만. 좌우반전은 하지 않는다.
- **사진 이력** (`store.py`, 비커밋 JSONL 2개 — 하루 수십 장이라 DB는 필요 없음):
  - `data/images/index.jsonl`: 사진 1장 = 1줄 `{sha256, file, source_url, post_url, platform, handle, official, subjects, program, credit, width, height, status, found_at}`. 같은 해시는 다시 저장하지 않는다.
  - `data/images/uses.jsonl`: `{sha256, date, issue_id, slot, crop, file}` — 어느 글 어느 자리에 썼는지.
- `official_accounts.yaml`: 인물·그룹·프로그램의 공식 계정 목록. 검수에서 공식 출처인지 볼 때 참고한다.

### Stage 5. 작성

**입력**: `issues.json` + `images/selection.json`(있으면 그 목록·순서) + 사진 목록 + 원문 발췌 → **출력**: `drafts/{NN}_{이슈}.json·.md`, `render_report.json`

**재료** (`material.py`)

- 원문 발췌: 뉴스(순위 순) → 블로그(최신순), 최대 6건, 건당 1,500자, 합계 8,000자.
- 고른 이슈의 뉴스 중 본문이 없는 기사만 기사 페이지를 열어 채운다(이슈당 최대 6건, 캐시).
- ③ 작성 모델도 원문을 본다. 이유: 직접 발언과 장면 순서는 추출 결과에 없어서, 원문 없이 쓰면 발언을 지어내게 된다.

**작성** (`writer.py` + `topics/entertain/write/prompt.py`)

- 시스템 프롬프트 = 고정 지시 + `TITLE_RULES.md`·`BODY_RULES.md` 전문. 규칙 문서가 곧 프롬프트다.
- 출력: `title_candidates`(4개, 타입 T1~T8), `label`(머리 인용구), `intro_lines`, `sections`(사진 번호 + 소제목 + 줄), `outro_lines`, `bolds`, `highlights`, `mood`, `tags`.
- 이모지 개수·자리·후보는 코드가 글마다 무작위로 정해 준다(LLM에 맡기면 같은 자리로 굳음).
- 형광펜이 문장 중간 줄에서 끝나면 코드가 문장 끝 줄까지 늘린다.

**검수·고치기** (`fix.py`, `distance.py`, `qa.py`, `checks.py`)

1. 줄 끝 마침표 같은 형식 문제는 코드가 먼저 고친다.
2. 원문 거리: 원문을 연속 12글자 이상 그대로 옮긴 문단(고유명사 빼고 10글자 이상)만 다시 쓴다.
3. 본문 검사(코드 + ④ 검수 모델) → 걸린 문단만 다시 요청(최대 2회). 다시 쓴 문단의 발언이 원문에 없으면 원래대로.
4. 제목: 후보를 검사·채점해 최고점. 전부 탈락이면 제목만 다시 요청(최대 2회), 그래도 안 되면 폴백.
5. 결과는 초안의 `review`에.

**초안 JSON (줄임)**

```json
{"date": "2026-12-30", "issue_id": "i01", "post_order": 1, "title": "…", "title_status": "…",
 "title_candidates": [{"text": "…", "type": "T1", "score": 7, "rejected": null}],
 "label": "…",
 "blocks": [{"type": "image_slot", "main": true, "file": "…"}, {"type": "quote", "text": "…"},
            {"type": "heading", "text": "…"}, {"type": "paragraph", "lines": ["…"], "role": "outro"},
            {"type": "sources", "items": [{"text": "스타뉴스 기사", "url": "…"}]}],
 "highlights": ["…"], "bolds": ["…"], "mood": "감동", "tags": ["…"],
 "model": "claude-opus-5-5", "prompt_version": "writer-v17", "photos": [], "stats": {}, "checks": {}, "review": {}}
```

`sources` 블록은 기록용이다. 발행 때 글에 넣지 않는다.

### Stage 7. 발행

**입력**: 초안 1편 + 계정 → **출력**: `publish/{계정}.json`

- `run.py`가 초안을 입력 순서(actions)로 바꾸고 → `ego/publish_naver.mjs`를 ego-browser로 실행한다.
- **계정 하나 = ego lite 브라우저 프로필 하나.** 사용자가 프로필마다 네이버에 직접 로그인해 둔다. 로그인 안 돼 있으면 멈추고 종료 코드 1. 로그인 정보는 어디에도 남기지 않는다.
- 계정 목록: `publish_accounts.yaml`(커밋 안 함, 예시 `publish_accounts.example.yaml`) — `name`, `blog_id`, `ego_profile`, `category`, `posts_per_day`, `topic`.
- **사람처럼 입력**: 복사-붙여넣기 없이 키보드로 한 글자씩, 간격은 일정하지 않게. 문단·사진 사이는 더 쉰다.
- 서식: 굵게·형광펜은 친 뒤 그 구간을 골라 입힌다. 소제목은 본문 줄을 굵게 + 19. 마무리 앞 구분선. 대표 사진이 1:1이 아니면 한 번 더 자른다.
- 글 끝: "같이 보면 좋은 글 👀" + 링크 카드 2개(`related.py`). 넣은 뒤 카드 수·중복을 확인한다.
- 발행 방식(`settings.publish.mode`): `now` 바로 발행(기본) / `schedule` 입력 후 `lead_minutes` 뒤로 예약 / `save` 임시저장만.
- **멱등성**: 발행 기록에 같은 **제목**의 글이 `saved`·`scheduled`·`published`로 있으면 다시 하지 않는다(`--force`만). 이슈 번호는 회차마다 새로 매겨져 믿지 않는다.
- 에디터 DOM은 바뀔 수 있어 셀렉터를 스크립트 위쪽에 모은다. 실패하면 화면 기록을 `publish/{계정}_{이슈}_{시각}/`에 남긴다.
- 종료 코드: 0 = 저장·예약·발행됨, 1 = 로그인 필요, 2 = 입력 없음·설정 오류·실패.
- 참고: 네이버 운영정책상 자동화로 쓴 글은 제재될 수 있다. 같은 이슈를 여러 계정에 올리지 않고, 계정마다 편수를 다르게 둔다.

**publish/{계정}.json 한 글**: `{status, title, draft, at, blog, chars, images, check, error, dir, mode, tags, label, publish_at, post_url, mood, related, related_cards, related_ok}`

## 6. 오류 처리

| 상황 | 처리 |
|---|---|
| 블로그 목록 API 실패 | 대체 경로(HTML → RSS) → 모두 실패하면 그 블로그만 건너뜀 |
| 뉴스 채널 실패 | 그 채널만 건너뛰고 나머지로 진행 |
| 본문 파싱 실패 | 제목만으로 추출 (`body_text=""`) |
| LLM JSON 깨짐 | 1번 다시 → 실패한 글은 `extract_error`로 빼고 진행 |
| 병합 LLM 실패 | 묶음을 그대로 이슈로 |
| `claude` 없음 | 해당 단계 종료 코드 2 → 회차 멈춤 |
| 사진 5장 미만(단독 사진으로 채운 뒤에도) | 그 이슈를 빼고 예비 이슈로 (텍스트만 발행하지 않는다) |
| 최근 쓴 이슈뿐 | 그 회차는 발행 없이 끝 |
| 네이버 로그인 풀림 | 종료 코드 1, 사람이 로그인 |
| 앞 회차가 아직 돎 | 잠금 때문에 건너뜀(종료 코드 3) |
| 같은 날 다시 돌림 | 추출 캐시로 비용 줄임, 발행은 제목으로 중복 확인 |
| 명예·사실 | 루머는 `status=루머`, 글은 "~라는 보도/주장" 표현. 한쪽 주장은 "~라고 주장했습니다" |

## 7. 주요 결정 기록

지금도 유효한 결정만. 옛 결정 과정은 [`archive/DESIGN_2026-12-29.md`](archive/DESIGN_2026-12-29.md).

| 날짜 | 결정 | 근거 |
|---|---|---|
| 12-29 | LLM은 Claude Code CLI(`claude -p`) | 별도 API 키·과금 없이 구독으로. 스키마 출력·모델 지정 동작 확인 |
| 12-29 | 추출·병합은 Haiku, 작성은 Opus | 비교에서 추출 차이는 상태 판정 정도(Opus 비용 26배), 병합은 같은 결과($0.013 vs $0.42) |
| 12-29 | 이슈 1개 = 글 1편 | 사용자 결정. 모음 글 폐기 |
| 12-29 | 사건 종류에 차트기록·시청률·기부선행 추가 | 98건 중 20건이 `기타`였고 대부분 이 셋 |
| 12-29 | 묶기 규칙 `people_2plus`·`person_work` 추가 | 같은 사건이 글마다 다른 사건 종류로 갈라짐(67 → 62 묶음, 잘못 합친 것 0) |
| 12-29 | 공감 많은 배점 10 → 20 | 공감 1위 이슈가 Reach 10점에 그침. 독자가 직접 반응한 신호 |
| 12-29 | 고르기를 화제성 관문 + 비율 자리로 | 단순 합산이면 미지근한 이슈가 뜨거운 이슈를 앞섬 |
| 12-29 | 사진 먼저, 글은 나중 | 글 먼저면 사진 없는 자리·엉뚱한 사진 |
| 12-29 | 사진은 이슈 기사 먼저, 구글은 모자랄 때만 | 구글은 작년 글·광고 후기까지 가져옴 |
| 12-29 | 사진 2장 미만이면 다른 이슈 | "그정도면 그냥 다른 주제 쓰자" |
| 12-29 | 공식 SNS만 쓰는 방식 보류 | 오래된 사진만 나옴 |
| 12-29 | 사람처럼 한 글자씩 입력 | 사용자 결정 |
| 12-29 | 하루 여러 회차, 회차마다 새로 조사, 바로 발행 | 이슈 글은 그 시각 주제가 중요. 시각이 무작위라 예약 불필요 |
| 12-29 | 대표 사진 1:1 | 네이버 썸네일이 정사각형 |
| 12-29 | 글에 출처 링크·사진 출처 설명 안 넣음 | 사용자 결정. 초안·이미지 이력에만 |
| 12-29 | 자동 실행은 Claude 앱 루틴 | Windows 작업 스케줄러 아님 |
| 12-30 | 밤 회차 1번 추가 (총 9번) | 홈판 연예 글은 18~23시 발행이 50% |
| 12-31 | 하루 9번 → 6번 (새벽 2·오전 1·오후 1·밤 2) | 사용자 결정. 글감이 모자라 뒤 회차가 이미 쓴 이슈·약한 이슈로 채워졌고, 사진 최소 5장 기준까지 생김. 계정당 하루 9편은 많다고 판단 |
| 12-31 | 남은 사실·주장·추측 F(B-14~16)는 글을 막지 않고 한 번 더 고친 뒤, 그래도 남으면 걸린 문장만 빼고 그 문단을 이어지게 다듬어 발행. B-14는 상식 수준 보충을 걸지 않음 | 사용자 결정. 차태현 글이 "입시" → "대학 입시" 한 단어로 통째로 막혀 이슈콕 05:30 글이 빠짐. 문장을 빼면 없는 사실도 같이 사라지므로 신뢰는 그대로 지켜짐. B-1 지어낸 발언은 계속 막음 (Stage 5 Step 4i) |
| 12-31 | 사진을 보는 검수(사진 판정·대표 사진)를 Haiku → Opus (`llm.image_model`) | 사용자 결정. 패션 쪽에서 사진 검수를 Opus로 올린 뒤 다른 사람·다른 옷을 걸러내는 정확도가 좋아짐(`topics/fashion/STEP.md` Step 30·31). 글만 읽는 검색어·페이지 거르기는 Haiku 그대로. 패션 실측으로 사진 40장 검수가 API 값 $11.79(Haiku $0.29)라 사용량 한도를 지켜봐야 함 |
| 12-31 | 글쓰기·고쳐 쓰기의 생각 깊이 low → medium (`llm.writer_effort`). 시험 운영 | 사용자 결정. 12-30~31 초안 31편 중 29편이 800자 미만(평균 673자). 같은 글감 3개 비교에서 medium이 박나래 747 → 936자, 홍진경 609 → 713자, 차태현 498 → 535자. 글 한 편 쓰는 시간은 18~50초 → 75~96초. 재료가 적은 글은 거의 안 늘어남. 검사·추출·병합은 low 그대로. 12-31 오후 회차 글을 보고 계속 쓸지 정함 (Stage 5 Step 4j) |
| 01-02 | 대표 사진(홈피드 카드 썸네일)을 "눌러 보고 싶게": 연예는 제목 인물 확인 + 인물이 크게 + 눈길(자극·궁금증), 1:1 자를 때 얼굴 쪽 65% 당긴 안 2개 추가. 패션은 Opus로 대표 사진 순위(아이템 보이는 상반신 + 눈길), 당기기는 80%까지 | 사용자 결정 ("자극적인게 좋을거같고 인물이 잘 나타나는것도 중요", "패션쪽은 얼굴이 확대되면서 옷이나 가방같은 것들이 잘리긴하네"). 발행 글 25편 전후 시험: 연예 9편 중 4편 다른 사진·4편 얼굴 당김, 제목에 없는 인물이 뽑힌 1편은 제목 인물 확인으로 막음. 패션 16편: 지금 규칙 상반신 9·전신 7 → 상반신 15·얼굴 1, 아이템 보임 16/16. 홈판에 뜬 패션 글 썸네일은 상반신 65%·얼굴 클로즈업 3% (Stage 6 Step 3i, 패션 Step 39b). 실제로 더 눌리는지는 통계로 확인 전 |
| 12-30 | 처음 터진 지 24h 감점 −20, 48h 제외 | "자꾸 한참 전 이슈가 잡힌다" — 후속 기사 하나로 새것처럼 보였음 |
| 12-30 | 논란·사건 이슈 ×0.9 | 홈판 연예 글 0%, 반응 상위 2% |
| 12-30 | 회차 줄거리 이슈 제외 | 같은 블로그 안에서 홈판에 뜬 글 0% |
| 12-30 | 최근 3일 쓴 이슈 제외, 같은 이슈 = 머리말 또는 주인공 같음 | '태그 2개 겹침'은 다른 주인공 글까지 같은 이슈로 봄 |
| 12-30 | 태그 8~10개, 굵게 2~4·형광펜 1~2, 이모지 1~2, 스티커 없음, 소제목 = 굵게 + 19 | 홈판 분석(`HOMEFEED_ANALYSIS.md`) |
| 12-30 | 주제별 구조 `topics/<주제>/`, 결과물도 `out/<주제>/` | 스타 패션을 붙이기 위함. "각각 결과물 out은 그 토픽 안으로" |

## 8. 옛 절 번호 찾기

코드·다른 문서 주석에 남은 옛 번호가 지금 어디인지.

| 옛 번호 | 지금 |
|---|---|
| §1 이미지 전략 | §5 Stage 6 (공식 SNS만 쓰는 방식은 보류) |
| §4.2 `official_accounts.yaml` | §5 Stage 6 끝 |
| §4.4 LLM 호출 | §4 |
| §5 Stage 1~7, "Stage 7 운영 방식" | §5 같은 이름의 Stage, 운영은 `OPERATIONS.md` |
| §5-1 LLM 역할 | §4 |
| §9 주제별 구조 | §3 |
| §9.3 경계 | §3.1 |
| §9.4 수집기 결과 모양 | §3.2 |
| §9.5 폴더 구성 | §3.1 |
| §9.6 설정 읽는 순서 | §3.3 |
| §9.7 주제 고르기·출력 위치 | §3.4 |
| §9.8 계정별 주제 | §3.5 |
| §9.9 별칭 모듈 | §3.6 |
| §9.10 이번에 안 하는 것 | §3.8 |
| §9.11 합치는 방법 | 반영 끝. 기록은 archive, 순서는 `SETUP.md` |
| §9.12 지킬 이름 | §3.7 |
