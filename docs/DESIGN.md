# 연예 이슈 블로그 자동 정리·발행 시스템 설계도

> 목표: 연예 이슈를 다루는 네이버 블로그 목록과 **네이버 엔터 랭킹(많이 본 뉴스·트렌드 키워드 등)·뉴스스탠드(스포츠/연예)**에서 **오늘 올라온 글/기사**를 모아, 중복/관련 항목을 **이슈 단위로 묶고**, 요약·대표 이미지를 갖춰 내 네이버 블로그에 **ego-browser로 자동 작성(초안→확인→발행)**한다.

---

## 1. 범위

### 하는 것
1. 소스 블로그 목록에서 오늘(KST) 올라온 글 목록 수집
2. **네이버 엔터 랭킹(많이 본 뉴스·5분 많이 본·공감 많은·트렌드 키워드) + 뉴스스탠드 스포츠/연예(ct6)**에서 오늘의 이슈 신호(랭킹·화제 키워드·언론사 커버리지) 수집 → 이슈 발견·교차 검증
3. 오늘 글/기사 본문 수집·정제 (공개 페이지만)
4. 글·기사별 인물/그룹/이벤트유형/상태/요약 추출 (LLM)
5. 같은 사건을 다룬 항목끼리 묶기 (규칙 1차 → LLM 2차 병합)
6. 이슈 다이제스트(제목·요약·출처 링크) 렌더링
7. **공식 SNS 이미지 반자동 수집**: Google 검색으로 후보를 찾고, 출처가 인스타그램/X/위버스 등 **공식 계정**이면 원본 이미지를 내려받아 이슈별 대표 이미지로 저장 (ego-browser, 사람 확인)
8. ego-browser로 네이버 블로그 글쓰기 화면에 제목·본문·이미지 입력

### 안 하는 것 (정책)
- (2026-12-29 삭제) 기존 "원문 블로그 사진 재사용 금지(좌우반전·크롭·로고 제거·인페인팅 금지)" 항목 — 사용자 결정으로 문서에서 제외. AGENTS.md 경계 항목도 함께 삭제됨
- 이미지 자체 생성(카드뉴스) 안 함 — 사용자 결정으로 제외
- 원문 본문 전체 복제 금지 → 제목·링크·짧은 요약만 저장/게시
- 비공개(이웃공개/비밀글) 글 수집 안 함
- 발행은 첫 운용 동안 **초안 저장 → 사람 확인 → 발행** (완전 자동 발행은 신뢰 확보 후)

### 이미지 전략
- **기본: 공식 SNS 이미지 반자동 수집** (Google 검색 → 출처가 Instagram/X/Weverse → 해당 게시물에서 원본 다운로드)
- 조건:
  - **공식 계정만**: 소속사·아티스트·그룹·방송사·제작사가 운영하는 계정(인증마크 또는 `official_accounts.yaml` 등록 계정)
  - 팬 계정, 재업로드 계정, 뉴스 기사 사진은 제외
  - 출처 표기(`사진=@{계정} (인스타그램)`)
  - 사람 확인 단계: 후보를 모아 보여주고 대표 1장 선택 (반자동)
  - 요청 간격을 두고 소량만 접근 (SNS 자동화 제한/차단 회피용 스크래핑 안 함)

---

## 2. 전체 아키텍처

```
sources.yaml ──┐
               ├─► [1-A discover] 네이버 엔터 랭킹 API + 트렌드 키워드 + 뉴스스탠드 ct6 ─► news.jsonl ─┐
               │                                                                    │
               └─► [1-B collect]  소스 블로그 오늘 글 목록·본문 ─► posts.jsonl ──────┤
                                                                                    ▼
                                                                       [2 extract(LLM 배치)]
                                                                                    │
                                                                                    ▼
                                                                            extracted.jsonl
                                                                                    │
                                                                                    ▼
                                                                           [3 cluster(규칙)]
                                                                                    │
                                                                                    ▼
                                                                             clusters.json
                                                                                    │
                                                                                    ▼
                                                                         [4 merge(LLM 1회)]
                                                                                    │
                                                                                    ▼
                                                                              issues.json
                                                                                    │
                              ┌─────────────────────────────────────────────────────┴──────┐
                              ▼                                                            ▼
                      [5 render]  drafts/ (이슈별 포스트)                  [6 images]  검색 쿼리 → ego-browser
                              │                                                    │  Google → 공식 SNS 원본 다운로드
                              │                                                    ▼
                              │                                           images/issue-NN.jpg
                              │                                           image_candidates.json
                              └───────────────────────────────┬────────────────────────────┘
                                                              ▼
                                                 [7 publish] ego-browser 스크립트
                                                 네이버 글쓰기 화면에 제목·본문·이미지 입력 → 초안/발행
```

**핵심 원칙**
- 수집(블로그+뉴스)·필터·1차 묶기·렌더·검색 쿼리 생성은 **코드(결정론적)**.
- 블로그 목록은 "필수 소스"가 아니라 **요약 재료 + 블로그판 이슈 탐지**, 뉴스(네이버 엔터 랭킹·트렌드 키워드·뉴스스탠드)는 **오늘 화제성 발견 신호 + 교차 검증 출처**로 역할 분담.
- 블로그 소스는 **선택형 보조 소스**(권장 10개 이하): 목록이 비거나 `enabled: false`면 **뉴스 단독 모드**로 동작. 이때 `blog_count=0`, Opportunity의 `blog_edge` 항목은 0 처리. 수집량은 블로그 10개 × 하루 7~10글 = 70~100글 → 목록 10요청 + 본문 70~100요청(동시 3·간격 1초면 1~2분), LLM 추출은 배치 8개 기준 13회 호출 수준.
- LLM은 **두 군데만**: ① 글별 구조화 추출(배치), ② 클러스터 최종 병합(단일 컨텍스트 1회).
- 전체를 한 컨텍스트에 넣지 않음: 본문 원문은 LLM 추출 후 버리고, 병합 단계에는 축약된 클러스터 요약만 들어감.
- 멀티에이전트 미사용. ego-browser는 **이미지 후보 수집**과 **발행** 두 단계의 브라우저 조작에만 사용.

---

## 3. 디렉터리 구조

> **경로 읽는 법 (2026-12-30 주제별 구조, §9.7)**: 이 절의 `out/{date}/…`는 지금 `out/<주제>/{date}/…`(연예 `out/entertain/{date}/…`), `data/cache/{news,raw,extract}/…`는 `data/cache/<주제>/…`(연예 `data/cache/entertain/…`)다. 설정 `sources.yaml`은 `settings.yaml`(공통) + `topics/<주제>/topic.yaml`(주제)로 나뉘었다(§9.6). 아래 본문은 그 전에 쓴 글이라 예전 표기를 그대로 둔다.

> 2026-12-30: 주제를 늘릴 수 있게 `topics/<주제>/`로 나누는 설계는 **§9 주제별 구조**에 있다. 아래 트리는 처음 설계(issuebot/) 기록이다.

```
issue_blog/
├─ docs/DESIGN.md                ← 이 문서
├─ sources.yaml                  ← 소스 블로그 목록/옵션
├─ official_accounts.yaml        ← 공식 SNS 계정 화이트리스트 (아티스트/그룹 → 인스타/X/위버스 핸들)
├─ .env.example                  ← 환경변수 예시
├─ requirements.txt
├─ issuebot/
│  ├─ __init__.py
│  ├─ config.py                  ← .env, sources.yaml, official_accounts.yaml 로드
│  ├─ models.py                  ← Post / Extracted / Cluster / Issue / Draft 스키마
│  ├─ news.py                    ← [1-A] 네이버 엔터 랭킹(많이 본 등)·트렌드 키워드·뉴스스탠드 ct6 수집
│  ├─ collect.py                 ← [1-B] 네이버 블로그 목록·본문 수집
│  ├─ llm.py                     ← Claude Code CLI `claude -p` 호출 (§4.4)
│  ├─ extract.py                 ← [2] 글별 정보 추출 (배치 + 캐시)
│  ├─ cluster.py                 ← [3] 규칙 기반 1차 클러스터링 (Union-Find)
│  ├─ merge.py                   ← [4] LLM 최종 병합
│  ├─ render.py                  ← [5] 이슈별 포스트 초안(drafts/) 렌더
│  ├─ image_queries.py           ← [6-a] 이슈별 이미지 검색 쿼리/링크 생성, 후보 목록 관리
│  └─ cli.py                     ← 단계별/일괄 실행 CLI
├─ ego/
│  ├─ collect_images.mjs         ← [6-b] Google 이미지 검색 → 공식 SNS 게시물 원본 다운로드
│  └─ publish_naver.mjs          ← [7] 네이버 블로그 발행 스크립트
├─ data/
│  ├─ cache/raw/{date}/{blogId}/{logNo}.html
│  ├─ cache/news/{date}/...
│  └─ cache/extract/{sha1}.json
└─ out/{YYYY-MM-DD}/
   ├─ news.jsonl
   ├─ trend_keywords.json
   ├─ posts.jsonl
   ├─ extracted.jsonl
   ├─ clusters.json
   ├─ issues.json
   ├─ drafts/{NN}_{issue_id}.json / .md  ← 이슈별 포스트 초안 (이슈 1개 = 포스트 1편)
   ├─ render_report.json
   ├─ image_queries.json         ← 이슈별 검색 쿼리/URL
   ├─ image_candidates.json      ← 수집된 후보(경로·계정·원문 URL·검증 여부)
   ├─ images/issue-01.jpg, ...   ← 최종 선택된 이슈 대표 이미지
   ├─ publish.json               ← 발행 결과(URL, 상태)
   └─ run.log
```

---

## 4. 설정

### 4.1 `sources.yaml`
```yaml
blogs:
  - id: blogid1
    name: 블로그이름1
    enabled: true
    categories: []              # 빈 배열 = 전체 카테고리. categoryNo 지정 시 해당만
    exclude_title: ["공지", "이벤트"]   # 제목에 있으면 제외
  - id: blogid2
    name: 블로그이름2
    enabled: true
    categories: []
    exclude_title: []
settings:
  timezone: Asia/Seoul
  posts_per_day: 5              # 하루 발행 편수 (이슈 1개 = 포스트 1편)
  cluster_window_hours: 72      # 같은 이슈로 묶을 최대 시간차
  body_excerpt_chars: 2500      # LLM 추출에 넣을 본문 앞부분 길이
  news:
    enabled: true
    ranking_sources: [most_viewed, five_minutes, sympathy]  # api-gw.entertain.naver.com/ranking/* (각 30건)
    trend_keywords: true        # 엔터 트렌드 키워드 top 20 → trend_keywords.json
    newsstand_ct6: true         # 뉴스스탠드 스포츠/연예(ct6) 언론사별 기사 보드 (선택)
    newsstand_rounds: 2         # 뉴스스탠드 순회 수집 횟수 (노출 랜덤 → 여러 번 순회)
    fetch_article_body: true    # 상위 N개 기사는 본문 앞부분도 수집 (추출 품질용)
    body_top_n: 15
  scoring:
    heat_weights: {reach: 40, spread: 25, velocity: 20, substance: 15}
    pick_weights: {heat: 0.6, opportunity: 0.4}
    candidate_ratio: 4          # 후보 풀 = 편수 × 4 (화제성 순)
    anchor_ratio: 0.4           # 대표 자리 = 편수 × 0.4 (반올림, 최소 1)
    blog_point: 5               # 서로 다른 블로그 1곳당 (상한 15)
    press_point: 2.5            # 서로 다른 언론사 1곳당 (상한 10)
    snapshot_interval_hours: 1  # 랭킹 상승폭(velocity) 계산용 스냅샷 주기 (선택)
```

### 4.2 `official_accounts.yaml` (공식 계정 화이트리스트)
```yaml
accounts:
  - name: 장원영
    type: person
    instagram: ["for_everyoung10"]
    x: []
    weverse: ["IVE"]
  - name: IVE
    type: group
    instagram: ["ivestarship"]
    x: ["IVEstarship"]
    weverse: ["IVE"]
```
- 검색 결과 계정이 여기 등록돼 있거나, 인증마크가 있거나, 소속사 공식 계정이 태그/링크한 경우에만 "공식"으로 판정
- 초기값은 비워두고, Google 검색 결과에서 찾은 계정을 사람이 확인해 추가

### 4.3 `.env`
```
NAVER_BLOG_ID=내블로그아이디
CLAUDE_BIN=                              # (선택) claude 실행 파일 경로. 비우면 자동 탐색
```
- LLM 키는 두지 않는다. LLM은 로그인된 Claude Code CLI(`claude -p`)로 호출한다 → §4.4.
- `claude`가 없거나 로그인되지 않았으면 `extract`/`merge`는 건너뛰고 제목 기반 축소 모드로 동작(품질↓, 동작은 함).

### 4.4 LLM 호출 — Claude Code 헤드리스 (`sources.yaml` → `settings.llm`)
> 변경 2026-12-29: OpenAI 호환 API(`LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`) → **Claude Code CLI `claude -p`** 로 교체.
> 근거: OpenRouter 등 별도 API 키·과금 없이 사용자의 Claude 구독(로그인된 CLI)으로 호출하기 위함. 실측으로 `--json-schema` 구조화 출력·`--model` 지정·`--tools ""`(도구 차단)이 동작함을 확인.

```yaml
settings:
  llm:
    extract_model: claude-haiku-5-5   # ① Extractor (대량·단순)
    merge_model: claude-haiku-5-5     # ② Merger (2026-12-29 비교 후 확정)
    writer_model: claude-opus-5-5     # ③ Writer
    qa_model: claude-haiku-5-5        # ④ QA
    effort: low                       # claude --effort (low|medium|high|xhigh|max)
    timeout_sec: 300
    batch_size: 8
```
- **모델 선택 원칙 (2026-12-29 결정)**: 같은 입력으로 Haiku와 Opus를 비교해서 결과에 큰 차이가 없으면 저렴한 모델(Haiku)을 쓴다. 차이가 최종 글 품질에 결정적이면 Opus를 쓴다. 새 LLM 역할을 만들 때마다 `compare.py` 방식으로 비교한 뒤 정한다.
  - ① 추출: **Haiku** — 2026-12-29 비교에서 Opus는 비용이 약 26배였고 차이는 `status`(공식입장↔보도) 판정 정도. Haiku의 오류는 공식입장을 보도로 낮춰 잡는 쪽이라 글이 단정적으로 써지는 위험은 없음 (STEP02 §4)
  - ② 병합: **Haiku** (확정 2026-12-29). 12-29 클러스터 62개로 비교 — Haiku·Opus가 같은 3쌍을 병합(임영웅 기부+장관 표창, 이찬원 전국노래자랑, 오나라), 보정 0건. 비용 $0.013 vs $0.42. 이슈 제목은 Opus가 조금 더 구체적이지만 최종 포스트 제목은 ③에서 다시 쓰므로 차이가 결정적이지 않음
  - ③ 작성: 잠정 **Opus** (글 품질에 직결). Stage 5 구현 시 비교 후 확정
  - ④ QA: 잠정 Haiku
- 모델은 **역할별로 `settings.llm.*_model`에 정의**(비밀값이 아니므로 `.env`가 아닌 `sources.yaml`). 실행 시 `--model`로 덮어쓸 수 있음(모델 비교용).
- 호출 형태: `claude -p --model M --effort E --tools "" --no-session-persistence --output-format json --system-prompt S --json-schema J`, 사용자 메시지는 stdin.
  - 응답 JSON의 `structured_output`이 스키마 검증된 결과, `usage`·`total_cost_usd`·`duration_ms`는 로그/비교용으로 보관.
  - `is_error: true`(인증 401 등)는 호출 실패로 처리.
- 작업 디렉터리는 프로젝트 밖 임시 폴더로 둔다 → 프로젝트 `CLAUDE.md`/`AGENTS.md`가 추출 프롬프트에 섞이지 않게.
- Windows: npm 래퍼(`claude.cmd`/`claude.ps1`)는 인자 인용 문제·실행 정책 오류가 있어 `.../@anthropic-ai/claude-code/bin/claude.exe`를 직접 실행.
- Claude Code는 `temperature`를 노출하지 않음 → §5-1의 temperature 값은 적용하지 않고, 결정성은 스키마·enum 검증·캐시로 확보.

---

## 5. 단계별 상세 설계

> **경로 읽는 법 (2026-12-30 주제별 구조, §9.7)**: 이 절의 `out/{date}/…`는 지금 `out/<주제>/{date}/…`(연예 `out/entertain/{date}/…`), `data/cache/{news,raw,extract}/…`는 `data/cache/<주제>/…`(연예 `data/cache/entertain/…`)다. 설정 `sources.yaml`은 `settings.yaml`(공통) + `topics/<주제>/topic.yaml`(주제)로 나뉘었다(§9.6). 아래 본문은 그 전에 쓴 글이라 예전 표기를 그대로 둔다.

### Stage 1. collect — 수집 (1-A 뉴스 / 1-B 블로그)

**입력**: `sources.yaml`, 대상 날짜(기본 오늘 KST)
**출력**: `out/{date}/news.jsonl`, `out/{date}/posts.jsonl`

#### 1-A. 네이버 뉴스 (네이버 엔터 랭킹 + 트렌드 키워드 + 뉴스스탠드)

**출력**: `out/{date}/news.jsonl`, `out/{date}/trend_keywords.json` — 오늘의 이슈 **발견 신호**(랭킹·화제 키워드·언론사 커버리지)와 교차 검증용 출처

**확인된 소스 (2026-12 기준, 실제 응답으로 검증함)**
- 화면(사람 확인용): `https://m.entertain.naver.com/ranking` — 탭: 많이 본 뉴스 / 5분 많이 본 / 공감 많은 / 트렌드 키워드
- 참고: `https://news.naver.com/section/106`은 `https://m.entertain.naver.com/home`으로 리다이렉트(SPA, "네이버 엔터")

| 소스 | 접근 | 내용 |
|---|---|---|
| 네이버 엔터 `많이 본 뉴스` | `GET https://api-gw.entertain.naver.com/ranking/most-viewed` (JSON, 30건) | 연예 기사 많이 본 순위. `rank`, `officeId`, `articleId`, `title`, `subContent`, `count`, `date` |
| 네이버 엔터 `5분 많이 본` | `GET https://api-gw.entertain.naver.com/ranking/five-minutes` (JSON, 30건) | 실시간 급상승 연예 기사 |
| 네이버 엔터 `공감 많은` | `GET https://api-gw.entertain.naver.com/ranking/sympathy` (JSON, 30건) | 공감(좋아요) 순위, `basisTime` |
| 네이버 엔터 `트렌드 키워드` | `GET https://api-gw.entertain.naver.com/ranking/trend-keyword` (JSON, 20개) | 그 시각 화제 키워드. `rank`, `keyword`, `topicId`, `searchUrl` |
| 뉴스스탠드 스포츠/연예 | `https://newsstand.naver.com/?list=ct6` (HTML, JS 렌더) | 언론사별 최신 연예 기사 보드. 방문/새로고침마다 언론사·기사가 랜덤 회전 → 여러 번 순회 수집하면 커버리지 확대. **랭킹 없음** |
| (참고) 연예 홈 레거시 | `https://news.naver.com/main/list.naver?mode=LSD&mid=sec&sid1=106` | 서버 렌더 HTML(기사 100+건). `news.naver.com/section/106`은 `m.entertain.naver.com/home`(SPA)로 리다이렉트되므로 레거시 URL 사용 |
| (참고) 랭킹뉴스 전체 | `https://news.naver.com/main/ranking/popularDay.naver` | 전체 카테고리 언론사별 많이 본 뉴스 5건 × 83곳(410건). 연예 전용 필터 없음 → 전체 화제성 보조 신호로만 |

- **수집 규칙**
  - 위 API/페이지는 `news.py`의 어댑터 상수로 분리. 실패한 채널은 스킵하고 `collect_report.json`에 기록
  - 기사 식별자: `{officeId}_{articleId}`, 기사 URL `https://n.news.naver.com/article/{officeId}/{articleId}`
  - 여러 랭킹 채널에 동시에 나온 기사는 URL 기준으로 합치고 `channels[]`에 모두 기록, `rank`는 가장 좋은(작은) 순위
  - 뉴스스탠드 ct6는 ego-browser로 `newsstand_rounds`회 순회해 노출된 기사만 수집 (`channels: ["newsstand_ct6"]`, 순위 없음)
  - 상위 `body_top_n`개 기사는 `n.news.naver.com` 기사 본문 앞 `body_excerpt_chars`만 추가 수집. **언론사 사진은 수집하지 않음**
  - 캐시: `data/cache/news/{date}/`에 원본 JSON/HTML 저장 → 같은 날 재실행 시 스킵
  - 블로그 글과 같은 `Item` 형태로 정규화되어 Stage 2로 넘어감 (`source_type: "news"`)

**news.jsonl 레코드**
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

**trend_keywords.json 예**
```json
{
  "basis_date": "2026-12-23T22:00:00",
  "keywords": [
    {"rank": 1, "keyword": "내새끼의연애3 얽히고설킨 사각관계", "topicId": "47…", "searchUrl": "…"}
  ]
}
```
- 트렌드 키워드는 Stage 4(병합)에서 "오늘 화제성" 보조 신호로 전달, 이슈의 인물/키워드와 매칭되면 `signals`에 `trend_keyword` 추가

#### 1-B. 소스 블로그 (네이버 블로그)

**글 목록**
- 주 엔드포인트:
  `GET https://blog.naver.com/PostTitleListAsync.naver?blogId={id}&viewdate={YYYYMMDD}&currentPage={n}&countPerPage=30&categoryNo=0&parentCategoryNo=0`
  헤더: 일반 브라우저 UA + `Referer: https://blog.naver.com/{id}`
- 응답 JSON의 `postList[]`에서 `logNo`, `title`, `addDate`, `categoryNo` 추출. `totalCount`로 페이지네이션.
- `title`은 HTML 엔티티/태그 정리.
- `addDate`가 대상 날짜와 다르면 제외. (형식 변형 대비 파서는 관대하게)
- `categoryNo`가 `categories`에 없으면 제외, `exclude_title` 매칭 시 제외.
- **폴백 체인**: `PostTitleListAsync` 실패 → `https://blog.naver.com/PostList.naver?blogId=...&viewdate=...` HTML 파싱 → `https://rss.blog.naver.com/{id}.xml`(최근 글 제한, `source="rss"` 표시)

**본문** (오늘 글만)
- `GET https://m.blog.naver.com/{blogId}/{logNo}`
- 본문 컨테이너: `.se-main-container` 우선, 없으면 `#postViewArea` / `.post-view`
- `script/style` 제거 후 텍스트 정규화(공백 정리, 8000자 상한 저장)
- 가능하면 태그(`#해시태그`)와 발행 시각 추출, 실패 시 날짜만 사용

**매너/안정성**
- 블로그당 요청 간격 1.0~1.5초 + 지터, 전체 동시성 3
- 타임아웃 10초, 실패 시 2회 백오프 재시도
- 429/403 등은 해당 블로그만 실패 처리하고 전체는 계속
- 원본 HTML은 `data/cache/raw/`에 저장 → 같은 날 재실행 시 재다운로드 스킵(`--refresh`로 강제)
- 실행 결과 요약: `out/{date}/collect_report.json` (블로그별 수집 수/오류)

**posts.jsonl 레코드**
```json
{
  "id": "blogid1_223456789012",
  "blog_id": "blogid1",
  "source_name": "블로그이름1",
  "log_no": "223456789012",
  "title": "장원영 열애설…",
  "url": "https://blog.naver.com/blogid1/223456789012",
  "published_at": "2026-12-23T09:12:00+09:00",
  "category_no": "12",
  "tags": ["장원영", "열애설"],
  "body_text": "정제된 본문…",
  "body_chars": 1234,
  "fetched_at": "2026-12-23T10:00:05+09:00"
}
```

---

### Stage 2. extract — 글별 정보 추출 (LLM)

**입력**: `posts.jsonl` + `news.jsonl` (블로그 글과 뉴스 기사를 같은 `Item`으로 취급) → **출력**: `extracted.jsonl`

- 배치: 한 호출에 8개 항목. 각 항목은 `{id, source_type, title, text: body_text[:2500]}` (뉴스는 `source`=언론사명, 요약 문구가 있으면 text 앞에 붙임)
- 추출 결과는 `id`로 원본과 조인 (`source_type`, `rank`, `channels`는 원본에서 가져옴)
- 호출: `common/llm.py`의 `claude -p` 래퍼 (§4.4, 2026-12-29 변경). 모델 = `settings.llm.extract_model`
  - system: "너는 연예 이슈 분석가다. 반드시 JSON만 출력한다." + 정규화 규칙
  - JSON 강제: `--json-schema`(배치 결과 `{"items":[...]}`) → `structured_output` 사용. 없으면 `result` 텍스트에서 코드펜스 제거 후 파싱
- 출력 항목(글별):
```json
{
  "id": "blogid1_223456789012",
  "people": ["장원영"],
  "groups": ["IVE"],
  "works": [],
  "event_type": "열애",
  "status": "보도",
  "summary": "장원영이 ○○와 열애설에 휩싸였다는 보도가 나왔다.",
  "key_facts": ["…", "…"],
  "importance": 3
}
```
- **event_type enum** (하나만):
  `열애, 결별, 결혼, 임신출산, 이혼, 컴백, 신곡, 앨범, 작품출연, 캐스팅, 작품공개, 수상, 차트기록, 시청률, 기부선행, 예능, 방송발언, SNS, 사건사고, 법적분쟁, 논란, 건강, 사망, 광고화보, 행사, 기타`
  > 변경 2026-12-29 (prompt `extract-v2`): `차트기록`(음원·차트·조회수·순위·판매 기록), `시청률`(시청률·화제성 성적), `기부선행` 추가.
  > 근거: 12-29 실데이터 98건에서 Haiku가 20건을 `기타`로 분류했는데 대부분 차트 기록·기부·시청률 기사였음. 모델마다 `수상`/`SNS`/`기타`로 흩어져 같은 사건 묶기에 불리.
- **status enum**: `보도` | `공식입장` | `루머` | `의견/분석`
  - 판정 기준 (v2에서 구체화): 소속사·방송사·제작사·주최 측 발표, 본인의 SNS 글·방송 발언·인터뷰를 전하는 글은 기사로 전해져도 `공식입장`. 기자가 취재해 사실로 전하면 `보도`, 확인되지 않은 의혹·네티즌 추측은 `루머`, 글쓴이의 해석·평가·정리가 중심이면 `의견/분석`.
- **정규화 규칙** (프롬프트에 명시):
  - 인물은 실명/활동명만, 직함·수식어 제거, 띄어쓰기 제거
  - 그룹은 공식 그룹명. 솔로 활동 글이라도 그룹이 확인되면 `groups`에 병기
  - `people`에는 주인공 + 상대방(있으면). 사건 피해자/가해자도 포함하되 `summary`에 역할 명시
  - `people`/`groups`가 비면 cluster 단계에서 제목 키워드로 보완
- **검증/복구**: enum 밖 값 → `기타`/`보도`; 누락 필드 기본값; JSON 파싱 실패 → 1회 재시도 → 실패 글은 `extract_error: true`로 남기고 진행
- **캐시**: `sha1(model + prompt_version + title + body_excerpt)` → `data/cache/extract/{hash}.json`. 프롬프트 바꾸면 `prompt_version` 올려 무효화.

---

### Stage 3. cluster — 규칙 기반 1차 묶기

**입력**: `extracted.jsonl` (Stage 2 출력. url·출처·순위·채널 등 원본 메타 포함) → **출력**: `clusters.json`, `cluster_report.json`

- 노드: 추출 성공한 항목 각각 (블로그 글 + 뉴스 기사). `extract_error` 항목은 제외하고 리포트에 개수만 남김
- 토큰 정규화: 공백 제거, 라틴 소문자화
- **엣지 조건** — 아래 중 하나라도 맞고, 시간차 ≤ `cluster_window_hours`면 연결:
  1. `same_event_person`: 같은 `event_type` + 공유 인물 1명 이상
  2. `same_event_group`: 같은 `event_type` + 공유 그룹 + 그룹 단위 이벤트(`컴백, 신곡, 앨범, 작품출연, 예능, 행사, 수상, 광고화보`)
  3. `etc_entities`: 한쪽이 `기타` + 공유 엔티티(인물·그룹·작품) 2개 이상
  4. `people_2plus`: 공유 인물 2명 이상 (event_type 무관)
  5. `person_work`: 공유 인물 1명 이상 + 공유 작품 1개 이상 (event_type 무관)
  > 변경 2026-12-29: 4·5 추가.
  > 근거: 12-29 실데이터 98건에서 같은 사건이 글마다 다른 event_type으로 분류돼 갈라짐 — 옥순·영호 폭로전(`논란` 5건 / `열애` 2건), 이찬원 전국노래자랑(`예능`/`작품출연`), 무명전설2(`캐스팅`/`작품공개`), 이효리 저스트 메이크업(`방송발언`/`예능`), 두번째 시그널(`시청률`/`작품공개`). 4·5를 넣으면 5건 모두 합쳐지고 잘못 합쳐진 묶음은 없었음(67 → 62 묶음). 같은 인물이라도 작품이 다르면 다른 이슈로 남음(임영웅 차트 기록 vs 기부는 분리 유지) — 이슈 1개 = 포스트 1개 구조에 맞음.
- Union-Find로 연결 요소 = 클러스터. 엣지가 없으면 1글 = 1클러스터
- 클러스터 정렬: 글 수 많은 순 → 뉴스 최고 순위 → 이른 시각. `id: c01…`
- 클러스터에 `subjects`(빈도 상위 인물/그룹), `evidence[]`(왜 묶였는지: pair + 규칙 + 공유 토큰) 저장
- LLM은 쓰지 않는다. 규칙이 놓친 병합(다른 표현으로 쓰인 같은 사건 등)은 Stage 4에서 처리

**clusters.json 요약**
```json
{
  "date": "2026-12-29",
  "clusters": [
    {
      "id": "c01",
      "size": 7,
      "news_count": 4,
      "blog_count": 3,
      "event_types": {"논란": 5, "열애": 2},
      "statuses": {"공식입장": 6, "보도": 1},
      "subjects": ["옥순", "영호"],
      "people": ["옥순", "영호"],
      "groups": [],
      "works": ["나는 솔로"],
      "best_rank": 4,
      "channels": ["most_viewed"],
      "max_importance": 4,
      "item_ids": ["news_…", "bang_talk_…"],
      "sources": ["스타뉴스", "연예 INSIDE"],
      "time_range": ["2026-12-29T07:12:00+09:00", "2026-12-29T09:40:00+09:00"],
      "items": [{"id": "…", "source_type": "news", "title": "…", "url": "…", "source": "…", "event_type": "논란", "summary": "…"}],
      "evidence": [{"pair": ["news_…", "bang_talk_…"], "rule": "people_2plus", "shared": ["영호", "옥순"]}]
    }
  ]
}
```
> 변경 2026-12-29: `post_ids` → `item_ids`(뉴스 포함이므로), Stage 4 점수 계산용 `news_count`·`blog_count`·`best_rank`·`channels`·`max_importance`, 원문 요약 `items[]` 추가.

---

### Stage 4. merge — LLM 최종 병합 (단일 컨텍스트 1회)

**입력**: `clusters.json` (축약본만) → **출력**: `issues.json`

- 한 번의 호출에 **클러스터 요약만** 전달 (본문·원문 없음):
```json
[
  {"cluster_id": "c01", "event_type": "열애", "statuses": ["보도","공식입장"],
   "subjects": ["장원영"], "people": ["장원영","○○"], "groups": ["IVE"],
   "blog_count": 3, "news_count": 2, "max_news_rank": 4,
   "titles": ["…", "…"], "summaries": ["…", "…"]}
]
```
- 요청: "같은 실제 사건을 다룬 클러스터를 하나의 이슈로 병합. 같은 인물이라도 다른 사건이면 합치지 말 것. 각 클러스터는 정확히 하나의 이슈에 포함."
- 출력:
```json
{
  "issues": [
    {
      "cluster_ids": ["c01", "c03"],
      "title": "장원영 열애설, 소속사 입장은",
      "summary": "두 문장 이내 정리. 확인된 사실과 공식 입장 구분.",
      "status": "복합",
      "key_points": ["…", "…"],
      "headline_people": ["장원영"],
      "importance": 4
    }
  ]
}
```
- **후처리 검증(코드)**:
  - 모르는 cluster_id 무시, 중복 배정은 첫 이슈만 인정
  - 어느 이슈에도 없는 클러스터 → 단독 이슈로 자동 추가
  - 이슈 `title` 60자 컷, `summary` 300자 컷
  - LLM 호출 실패/키 없음 → 클러스터를 그대로 이슈로 승격 (규칙 결과 유지)
- **이슈 조립(코드)**: 각 이슈에 `sources[]`(블로그/뉴스 출처, 제목, url, 시각, `type: blog|news`, `press`(뉴스), `rank`(많이 본 뉴스)) 합치고 `blog_count`(서로 다른 블로그 수), `news_count`(서로 다른 언론사 수), `max_news_rank` 계산
- 랭킹·트렌드 키워드에 오른 이슈는 "오늘 화제성" 근거로 `signals`에 기록 (`entertain_most_viewed`, `entertain_five_minutes`, `entertain_sympathy`, `trend_keyword`, `newsstand_ct6`, `blog`)

**이슈 점수 모델 — '화제성(Heat)'과 '진입 기회(Opportunity)' 두 점수로 계산**

> 화제성만으로 줄 세우면 이미 언론·대형 블로그가 도배한 이슈가 상위를 차지해 신규/소형 블로그가 들어가도 묻힌다. 그래서 **얼마나 뜨거운가(Heat)** 와 **지금 내가 써서 들어갈 틈이 있는가(Opportunity)** 를 따로 계산해 섞는다.

**① 화제성 Heat (0~100) — 4개 축의 합에서 감점**

| 축 | 배점 | 계산 |
|---|---|---|
| ①-1 화제성 Reach | 40 | `min(40, 40*R_most + 15*R_five + 20*R_symp + 15*T_trend)` (채널별 배점은 `scoring.reach_weights`) · `R(r)=(31-rank)/30` (most-viewed / five-minutes / sympathy), `T(r)=(21-rank)/20` (트렌드 키워드가 이슈 인물·키워드와 매칭) · 여러 기사가 매칭되면 가장 좋은(작은) 순위 사용 |
| ①-2 확산도 Spread | 25 | `min(15, 5*blog_count) + min(10, 2.5*news_count)` · 블로그·언론사 모두 **중복 제거한 서로 다른 출처** 수 기준 |
| ①-3 신선도/속도 Velocity | 20 | 최신 항목 경과시간: ≤2h 12점 / ≤6h 8점 / ≤12h 4점 / 그 외 0 + 최근 3시간 신규 항목 `min(5, 2*N3)` + 직전 스냅샷 대비 랭킹 상승폭 `clamp(rank_prev - rank_now, 0, 3)` |
| ①-4 중요도/확실성 Substance | 15 | LLM `importance`: `(importance-1)*2` (0~8) + 상태: 공식입장 포함 5 / 보도 2 / 루머만 0 + `key_facts` 2개 이상 2 |

> 변경 2026-12-29: 공감 많은(`sympathy`) 배점 10 → 20, 채널별 배점을 `scoring.reach_weights`로 설정화.
> 근거: 12-29 임영웅 '아이돌차트 300주 연속 1위'(기사 9건·언론사 6곳)가 공감 많은 1위인데 많이 본·5분 랭킹에 없어 Reach 10점에 그침. 공감은 독자가 직접 반응한 신호라 많이 본(40)의 1/4은 과소평가로 판단, 절반(20)으로 올림.

**Heat 감점·보정**
- 루머만 있고 보도/공식 없음: -10 (`rumor` 플래그)
- 단일 출처(블로그 1 + 언론사 0, 또는 기사 1건만): -5
- 24시간 이상 새 항목 없음(stale): -10
- (2026-12-30 추가) 처음 터진 지 24시간 넘음(`old_onset`, 가장 이른 시각 있는 기사·글 기준): -20. 48시간 넘으면(`expired`) 후보 풀에서 아예 뺌. 값은 `scoring.old_onset_hours`·`old_onset_penalty`·`max_onset_hours`.
- (2026-12-30 추가) 대표 사건이 `논란`·`사건사고`·`법적분쟁`인 이슈는 선정 점수(pick_score) 0.9배. 대표 자리(화제성 상위)는 그대로. 근거: 홈판 연예 글 0%, 반응 상위 글 2%(하위 16%). 값은 `scoring.negative_events`·`negative_factor`.
- (2026-12-30 추가) 드라마·예능 회차 줄거리 이슈(제목에 N회·N화·최종회·회차·줄거리·결말, 시청률 이슈 제외)는 후보 풀에서 뺌(`episode` 표시). 근거: 같은 블로그 안에서 홈판에 뜬 글 0%(안 뜬 글 17%).
  근거: 사용자 지적 "자꾸 한참 전 이슈가 잡힌다". stale은 '최신 항목' 기준이라, 며칠 된 이슈도 후속 기사 하나만 붙으면 새것으로 보였고, 많이 본 뉴스(하루 단위) 순위 덕에 Reach도 그대로 높았다.
- 사망·재난·사건사고 등 무거운 이슈: 점수와 별개로 `tone: "heavy"` 태그 → 제목/노출 정책은 편집자가 결정
- `heat = clamp(0, 100, Reach + Spread + Velocity + Substance - penalty)` (소수 1자리), 동점이면 Reach 높은 순 → 최신순
- `momentum`: `five_minutes` 매칭 또는 랭킹 5계단 이상 상승 시 `급상승`, 오늘 첫 등장 시 `신규`, 그 외 `지속`

**② 진입 기회 Opportunity (0~100) — 수요는 오르는데 경쟁 공급은 빈틈**

| 요소 | 배점 | 계산 |
|---|---|---|
| 초기 급상승 | 30 | `five-minutes`·`trend-keyword`에 있으면서 `most-viewed`엔 아직 없음 → `20*R_five + 10*T_trend` (이미 most-viewed 상위면 "새로운 유입"이 아님) |
| 블로그 우위(틈새) | 25 | `25 * blog_count / (blog_count + news_count)` — 블로그가 먼저/더 많이 다룰수록↑, 언론이 도배할수록↓ (`blog_count+news_count=0`이면 0) |
| 싱싱함/신규 등장 | 20 | 오늘 첫 등장 10 + 최신 항목 ≤2h 10 (≤6h는 5) |
| 랭킹 상승세 | 15 | 직전 스냅샷 대비 `min(15, 3*상승계단)`, `five-minutes` 신규 진입 시 +5 |
| 포화 감점 | - | `most-viewed` 1~10위: -20, 11~30위: -10 · 서로 다른 언론사 5곳 이상: -10 |
| 공통 감점 | - | 루머만 -10 · 단일 출처 -5 · 24h 이상 새 항목 없음 -10 |

- `opportunity = clamp(0, 100, 합산 - 감점)`

**③ 발행 대상 선별 — 화제성 관문 + 비율 슬롯** (이슈 1개 = 포스트 1편)

> 변경 2026-12-29: `pick_score = 0.55*heat + 0.45*opportunity` 단순 합산 → 화제성 관문 + 비율 슬롯.
> 근거: 진입 기회는 포화 감점(많이 본 뉴스 상위·언론사 5곳 이상) 때문에 가장 뜨거운 이슈에서 오히려 낮게 나온다. 단순 합산이면 화제성 30·진입 기회 90 이슈(54점)가 화제성 80·진입 기회 10 이슈(52점)를 앞선다. 또 "글 한 편에 anchor 2~3 + rising 3~4 + niche 2~3" 구성은 모음 글 전제였으므로 "하루 N편 구성"으로 바꾼다. 편수가 10·20편으로 늘어도 같은 규칙이 되도록 자리 수는 비율로 계산한다.

- `N = posts_per_day`
- 1) **후보 풀**: Heat 상위 `round(N × candidate_ratio)`개 (이슈 수보다 많으면 전체). 풀 밖 이슈는 진입 기회가 높아도 선별되지 않는다
- 2) **대표 자리**: `max(1, round(N × anchor_ratio))`개를 Heat 순으로 먼저 채운다 → `role: anchor`
- 3) **나머지 자리**: 풀 안 남은 이슈를 `pick_score = 0.6*heat + 0.4*opportunity` 순으로 채운다. `role`은 `rising`(초기 급상승 점수 > 0) / `niche`(`news_count=0`, `blog_count≥2`) / `pick`(그 외)
- 예) N=5 → 풀 20, 대표 2, 나머지 3 · N=10 → 풀 40, 대표 4, 나머지 6 · N=20 → 풀 80, 대표 8, 나머지 12
- 선별된 이슈는 `selected: true`, `post_order`(1…N: 대표 → 나머지 순). 나머지 이슈도 점수와 함께 `issues.json`에 보관
- 포화 이슈(`anchor`)는 뉴스와 같은 각도로 쓰지 않고 "한 줄 정리/타임라인/반응" 각도를 우선한다 (Stage 5)
- `issues.json`에 `heat`, `opportunity`, `pick_score`, breakdown, `role`을 남겨 점수 근거를 검증

**현재 데이터로 계산할 수 없는 항목 (2026-12-29 기준)**
- 랭킹 상승폭·`급상승` 모멘텀: 스냅샷이 하루 1회뿐이라 0으로 둔다 (스냅샷 수집 추가 시 활성화)
- 채널별 순위: Stage 1이 채널 목록과 **최소 순위 하나**만 저장하므로, 기사가 속한 각 채널의 순위를 그 최소 순위로 근사한다
- 오늘 첫 등장: 전날 `out/{어제}/issues.json`이 있으면 인물이 겹치는 이슈가 있는지로 판정, 없으면 모두 신규로 본다
- 트렌드 키워드 매칭: 이슈의 인물·그룹·작품 이름(공백 제거)이 키워드 문자열(공백 제거)에 포함되면 매칭, 가장 좋은 순위 사용

**운영 원칙**
- 원시 `count`(조회수) 대신 **순위**를 쓴다 (언론사·시간대별 편차가 큼)
- 랭킹 상승폭 계산을 위해 `discover`를 하루 2~3회(또는 1시간 간격) 실행하고 스냅샷을 `data/snapshots/{date}/{HHMM}/`에 저장 (선택, 스냅샷이 없으면 상승폭 0 처리)
- 가중치·비율은 `sources.yaml`의 `scoring`에서 조정 가능. 발행 후 네이버 블로그 유입 통계로 `anchor_ratio`와 `pick_weights`를 보정

**issues.json 항목 예**
```json
{
  "id": "i01",
  "rank": 1,
  "title": "장원영 열애설, 소속사 입장은",
  "summary": "…",
  "key_points": ["…"],
  "status": "복합",
  "headline_people": ["장원영"],
  "importance": 4,
  "blog_count": 3,
  "news_count": 2,
  "max_news_rank": 4,
  "signals": ["entertain_most_viewed", "entertain_sympathy", "trend_keyword", "blog"],
  "heat": 87.4,
  "heat_breakdown": {"reach": 34.0, "spread": 22.5, "velocity": 18.0, "substance": 13.0, "penalty": 0},
  "opportunity": 41.0,
  "opportunity_breakdown": {"early": 0, "blog_edge": 15.0, "fresh": 15.0, "rise": 6.0, "saturation": -30, "common": 0},
  "pick_score": 66.5,
  "role": "anchor",
  "momentum": "급상승",
  "tone": "normal",
  "flags": [],
  "sources": [
    {"type": "blog", "name": "블로그이름1", "title": "…", "url": "https://blog.naver.com/blogid1/223…", "published_at": "2026-12-23T09:12:00+09:00"},
    {"type": "news", "press": "OSEN", "rank": 4, "title": "…", "url": "https://n.news.naver.com/article/…", "published_at": "2026-12-23T09:40:00+09:00"}
  ]
}
```

---

### Stage 5. render — 이슈별 포스트 초안 생성 (이슈 1개 = 포스트 1편)

> 변경 2026-12-29: 하루 1편 모음 글(`digest.md` 1개 + `post.json` 1개, 이슈 섹션 반복) → **선별된 이슈마다 포스트 1편**.
> 근거: 운영 방식이 "이슈 1개 = 포스트 1개"로 확정(사용자 결정). 본문 형식은 홈판 노출 연예 블로그의 인물 이슈 글 분석을 따른 [docs/BODY_RULES.md](BODY_RULES.md)로 정한다.

**입력**: `issues.json`의 `selected: true` 이슈(`post_order` 순) + 그 이슈의 원문 발췌(`news.jsonl`·`posts.jsonl` 본문)
**출력** (`out/{date}/`):
| 파일 | 내용 |
|---|---|
| `drafts/{post_order:02d}_{issue_id}.json` | 포스트 1편 (발행용 블록, 제목 후보, 검사 결과) |
| `drafts/{post_order:02d}_{issue_id}.md` | 사람 확인용 미리보기 (줄바꿈·이미지 자리 그대로) |
| `render_report.json` | 편별 검사 통과 여부·경고·비용 |

- **제목**: [docs/TITLE_RULES.md](TITLE_RULES.md)를 따른다 (근거: [홈판 노출 블로그 제목 분석](research/title_analysis/report_2026-12-29.md))
  > 변경 2026-12-29: `[12.23 연예 이슈] {1위}, {2위} 외 N건`(최대 45자) → **후킹 타입 8가지 중 이슈에 맞는 타입으로 후보를 만들고 코드로 채점해 고르는 방식**으로 바꿨다. 1이슈 1포스트이므로 `외 N건`은 쓰지 않는다.
  - 길이 30~38자(최대 40자). 후킹 타입 T1 리액션 떡밥, T2 궁금증·답 숨김, T3 전언·놀람, T4 숫자, T5 관계 도치, T6 대비, T7 작품 리뷰, T8 담담 사실(heavy 전용)
  - ③ Writer가 후보 4개(§4 추천 타입 2개 + T2 1개 + 자유 1개)를 만들고, `title_check()`가 탈락 검사와 점수 계산을 한다. 최고점 후보를 쓰고, 4개 모두 미리보기에 남긴다
- **본문**: [docs/BODY_RULES.md](BODY_RULES.md)를 따른다
  - 틀: 대표 이미지 자리 → 머리 인용구 1줄 → 도입 1문단(날짜·출처·인물·무엇) → 전개([이미지 자리] + 문단 3~5줄) 8~12회 → 마무리 2~3줄 → 출처 → 태그 8~10개 (2026-12-30 변경: 2~5개 → 8~10개, 근거 [HOMEFEED_ANALYSIS.md](HOMEFEED_ANALYSIS.md) §9)
  - 공백 제외 1,000~1,400자, `~습니다` 문체, 한 줄 12~20자·가운데 정렬, 직접 발언 큰따옴표(줄의 10~20%), 1인칭 한마디 2~4회
  - **이미지 자리**만 만든다: `[이미지: {필요한 장면/사진 설명}]` 8~15개. 실제 이미지는 사람 확인 단계 또는 Stage 6에서 채운다
  - 변경 2026-12-29: Stage 6 `{issue}_photos.json`이 있으면 사진 목록(1번 = 대표)을 입력으로 받아 블록마다 `photo_no`를 고르고 그 사진에 맞는 문단을 쓴다(writer-v3). 사진 수만큼 블록(목표 본문 9장), 없는 번호·중복은 사진 없이 글만
- **원문 사용 원칙** (BODY_RULES §7 보강)
  > 변경 2026-12-29: §5-1 "본문 원문은 ①에만 들어가고 버린다" → ③ Writer도 그 이슈의 원문 발췌를 본다.
  > 근거: BODY_RULES는 장면 순서와 직접 발언(큰따옴표)을 요구하는데, ① 추출 결과(요약·key_facts 3개)에는 발언 원문과 순서가 없다. 발언을 지어내지 않으려면 원문을 봐야 한다. 대신 입력량을 제한한다.
  - 이슈당 원문 최대 6건(뉴스 순위·최신순), 건당 1,500자, 합계 8,000자
  - 본문 보강: Stage 1은 랭킹 상위 N건만 본문을 받으므로, **선별된 이슈에 속한 뉴스 중 본문이 없는 기사만** 기사 페이지를 열어 채운다(이슈당 최대 6건, 캐시 사용). 12-29: 5건 요청·5건 성공 2.5초, 옥순·영호 발췌 본문 3→6건·따옴표 발언 6→33개 (변경 2026-12-29, 사용자 결정)
  - 기사가 원래 적은 이슈(원문 2~3건)를 검색으로 더 찾는 단계는 보류 — 초안 품질을 본 뒤 결정
  - 큰따옴표 발언은 원문에 있는 문장만 쓴다 → 코드가 원문 발췌에 그대로 있는지 검사(공백·문장부호 무시), 없으면 경고
  - 기사 문장을 순서대로 바꿔 쓰지 않는다. 사실을 재구성하고, 판단·추측은 쓰지 않는다. 한쪽 주장은 "~라고 주장했습니다"
- **출처 표기** (BODY_RULES에 없는 이 프로젝트 규칙)
  > 근거: 원문 기사·블로그를 요약하는 글이므로 출처를 밝힌다. BODY_RULES의 "링크카드 0~1개"와 별개로, 마무리 뒤 태그 앞에 짧은 출처 줄을 둔다.
  - `참고: {언론사} 기사, {블로그명} 글` 1~2줄 + 링크 (뉴스 최대 3, 블로그 최대 2)

**drafts/{NN}_{issue_id}.json 스키마**
```json
{
  "date": "2026-12-29",
  "issue_id": "i01",
  "post_order": 1,
  "title": "…",
  "title_candidates": [{"text": "…", "type": "T1", "score": 7, "rejected": null}],
  "label": "나는 솔로 : 옥순·영호 편",
  "blocks": [
    {"type": "image_slot", "note": "대표 이미지 — 옥순 정사각형", "main": true},
    {"type": "quote", "text": "나는 솔로 : 옥순·영호 편"},
    {"type": "paragraph", "lines": ["…", "…"]},
    {"type": "image_slot", "note": "…"},
    {"type": "sources", "items": [{"text": "스타뉴스 기사", "url": "https://…"}]}
  ],
  "tags": ["옥순", "나는솔로"],
  "checks": {"chars": 1180, "max_line": 19, "quote_line_ratio": 0.15, "image_slots": 10, "unverified_quotes": [], "warnings": []},
  "model": "claude-opus-5-5"
}
```
- 검사(`body_check()`, 코드): 글자 수·줄 길이·이미지 자리 수·태그 수·금지 문구(공감/댓글/구독 부탁, 인사말)·음슴체·원문에 없는 따옴표 발언. 길이·금지 문구 위반은 1회 재작성, 그 외는 경고로 남기고 사람이 확인

---

### Stage 6. images — 공식 SNS 이미지 반자동 수집

> 변경 2026-12-29 (사용자 결정, 아래 이전 결정보다 우선)
> - **순서**: 이미지 추출 → 대표 사진 선정 → 글 작성. 근거: 글을 먼저 쓰고 이미지 자리 메모로 사진을 찾으면 사진 없는 자리가 생기고, 메모 문구로 검색하다 엉뚱한 사진(다른 출연자 단독)이 들어왔다. 사진을 먼저 확보하면 Writer가 실제로 있는 사진에 맞춰 쓴다.
>   - 실행 순서: Stage 4 선별 → **Stage 6 이미지 추출·검수·대표 선정** → Stage 5 글 작성(사진 목록 입력) → 검수
> - **가져오는 곳**: 원문 기사 사진(이슈를 가져온 뉴스의 사진 + 사진 설명) + 구글 이미지 검색. 공식 SNS 계정 방식은 오래된 사진만 나와 보류
> - **장수**: 검수 통과 **목표 10장**(대표 포함). 모자라면 검색어를 넓혀 추가 검색(최대 2회 더), 그래도 모자라면 있는 만큼 쓴다. 3장 미만이면 경고
> - **사진 출처 — 이슈 기사 먼저 (변경 2026-12-29, 사용자 결정)**: ① 기사 목록(이슈 원문 기사 + 네이버 뉴스 검색, 사진 계획의 장면 검색어, 최대 30개) → ② 날짜(이슈일 -3~+1일)·Haiku(제목·첫 문단)로 이번 이슈 기사만 → ③ 사진 수 + 설명에 인물 이름 있는 사진 점수 상위 5개 기사만 사진을 받는다(`article_list.py`). 기사 사진을 먼저 검수하고 목표에 모자랄 때만 구글 이미지 검색, 구글 결과도 출처 페이지 제목으로 이번 이슈인지 먼저 거른다. 근거: 구글 이미지는 검색어와 대충 맞으면 작년 글·광고 후기까지 가져왔다('검은 수녀들' 시사회 후기 인플루언서 사진이 송혜교 자료 사진으로 통과). 같은 원본 묶음에서는 주인공이 보이고 이번 장면에 맞는 사본을 남긴다(크기는 그다음)
> - **사진 부족 이슈는 쓰지 않음 (변경 2026-12-29, 사용자 결정: "그정도면 그냥 다른 주제 쓰자")**: Stage 6을 `--only` 없이 돌리면 선별 이슈를 post_order 순으로 사진을 모으고, 통과 사진이 `MIN_OK`(2장)보다 적은 이슈는 빼고 선별 밖 후보 풀(in_pool) 이슈를 rank 순으로 최대 5개까지 대신 본다. 결과는 `out/{date}/images/selection.json`(posts·skipped), Stage 5는 이 파일이 있으면 그 목록·순서로 글을 쓴다. 근거: 사진 없이 억지로 채운 글보다 사진이 맞는 다른 이슈가 낫다
> - **검색어 — 사진 계획 (변경 2026-12-29, 사용자 결정, 아래 줄보다 우선)**: Haiku가 이슈를 읽고 ① 이슈 종류(방송 발언·행사·SNS 근황·논란·열애결혼·작품공개·컴백음원·사건사고·기타) ② 필요한 장면 2~4개와 장면마다 사진 출처(방송 캡처·행사 현장·본인 SNS·공식 스틸·최근 공식 석상) ③ 장면별 검색어 ④ 모자랄 때 쓸 넓은 검색어를 정한다(`query_plan.py`, 편당 1회). 근거: 기존 코드는 "이슈 = 프로그램에 나온 사람"을 가정해 `{주인공} {프로그램}` 뒤에 문장 조각을 붙였다 — "영호에 재반격하", "부부 보낸" 같은 검색어, 21자 영화 제목이 모든 검색어 앞에 붙음, 행사 이슈에 "방송 캡처", 유튜브·인스타 검색에 핵심어 없음. 프로그램이 없는 이슈(열애·사건·SNS)는 자리가 없었다. 코드는 중복·길이 정리, 유튜브·인스타 검색이 빠지면 채운다. 모델 호출이 실패하면 아래 기존 방식으로 돌아간다
> - (이전) **검색어**: 초안이 아니라 이슈 재료(주인공·프로그램·핵심 포인트·요약)로 만든다. 1회차에 `site:youtube.com`·`site:instagram.com` 검색을 함께 넣는다(사용자 결정 2026-12-29: 사이트를 좁히면 사진 품질이 좋다. 네이버 연예 뉴스·프로그램 뉴스룸은 넣지 않음)
> - **대표 사진**: 통과 사진 중 코드 점수(주인공 중심·해상도·정사각형 크롭 여유·미사용) + 모델 판단(핵심 장면·클릭할 만한 표정) → 1장 추천, 후보 2~3장을 미리보기에
> - **포스터는 쓰지 않는다**(인물이 없거나 다른 출연자 포스터). 검수 기준: `docs/REVIEW_RULES.md` §4

> 변경 2026-12-29 (사용자 결정)
> - **글 1편에 이미지 여러 장**(목표 3~6장): 대표 1장 + 본문 이미지 자리. 공식 채널에서 이슈에 맞는 사진은 편당 3~6장이 현실적 한계라, Stage 5 이미지 자리 수(8~15)는 이 결과를 보고 다시 정한다.
> - **가져오는 곳 우선순위**: ① 인물·소속사 공식 SNS ② 프로그램·방송사·OTT 공식 채널(인스타·유튜브·프로그램 페이지의 홍보 이미지) ③ 위키미디어 공용(CC). 뉴스 기사 사진·다른 블로그 방송 캡처는 쓰지 않는다(저작권 신고 위험이 가장 큼).
> - **가공**: 블로그 규격에 맞춘 크롭·크기 조정만(대표 1:1, 본문 가로형). 좌우반전은 하지 않는다. 캡션에 출처 표기.
> - **저장**: 공식 계정 목록은 `official_accounts.yaml`(사람이 고치기 쉽고 커밋). 이미지 이력은 **JSONL 파일 2개**(비커밋) — 다른 단계와 같은 형식이고 직접 열어볼 수 있다. 하루 25장 안팎이라 DB가 필요한 규모가 아니다(SQLite 검토 후 보류, 수만 건을 넘거나 조회가 느려지면 다시 검토).
>   - `data/images/index.jsonl`: 사진 1장 = 1줄 `{sha256, file, source_url, post_url, platform, handle, official, subjects, program, credit, width, height, status(candidate/approved/rejected), found_at}` — 같은 해시는 저장하지 않음, 같은 인물이 다시 나오면 approved 사진을 재사용 후보로
>   - `data/images/uses.jsonl`: `{sha256, date, issue_id, slot, crop, file}` — 어느 글 어느 자리에 썼는지, 한 글 안 중복 사용 방지
> - 진행표: `stages/stage06_images/STEP.md`

**(a) `image_queries.py` (코드)**
- **입력**: `issues.json` → **출력**: `image_queries.json`
- 이슈별 검색 쿼리 생성 (우선순위):
  1. Google 웹: `site:instagram.com {대표 인물/그룹} {이벤트 키워드}`
  2. Google 이미지: `https://www.google.com/search?tbm=isch&q=site%3Ainstagram.com+{이름}+{키워드}`
  3. (있으면) `official_accounts.yaml`의 공식 계정 핸들 직접 검색 URL
  4. X: `https://x.com/search?q={이름} filter:images`
- `image_queries.json`:
```json
{
  "date": "2026-12-23",
  "queries": [
    {
      "issue_id": "i01",
      "subject": "장원영",
      "keywords": "장원영 열애설",
      "google_instagram": "https://www.google.com/search?q=site%3Ainstagram.com+%EC%9E%A5%EC%9B%90%EC%98%81+%EC%97%B4%EC%95%A0%EC%84%A4",
      "google_images": "https://www.google.com/search?tbm=isch&q=site%3Ainstagram.com+%EC%9E%A5%EC%9B%90%EC%98%81",
      "x_search": "https://x.com/search?q=%EC%9E%A5%EC%9B%90%EC%98%81&f=media"
    }
  ]
}
```

**(b) `ego/collect_images.mjs` (ego-browser, 사용자 로그인 세션 활용)**
1. `image_queries.json`을 읽고 TaskSpace 하나로 시작
2. 이슈별로 `google_images`(또는 `google_instagram`) URL 열기 → 결과에서 링크가 `instagram.com/p/…`인 항목 수집 (스크롤로 더 로드)
3. 후보 게시물을 탭으로 열어 계정 확인:
   - `official_accounts.yaml`에 등록된 핸들, 또는 인증마크 표시, 또는 소속사 공식 계정이 태그
   - 아니면 후보에서 제외 (`reason: "not_official"`)
4. 게시물 본문 이미지 URL 추출 (DOM의 `img` `srcset`에서 최고 해상도, 보통 `cdninstagram.com/...`) → 페이지 컨텍스트 안에서 받아 Node로 저장
   - 저장 경로: `out/{date}/image_candidates/{issue_id}_{n}.jpg`
   - 같은 세션/쿠키 사용, 게시물 간 2~3초 간격, 이슈당 후보 2~3개까지만
5. 결과를 `image_candidates.json`에 기록:
```json
{
  "issue_id": "i01",
  "candidates": [
    {
      "path": "image_candidates/i01_1.jpg",
      "platform": "instagram",
      "handle": "for_everyoung10",
      "official": true,
      "post_url": "https://www.instagram.com/p/…",
      "credit": "사진=@for_everyoung10 (인스타그램)",
      "width": 1440,
      "height": 1800
    }
  ]
}
```
6. 실패 시(로그인 월, 게시물 비공개, 결과 없음) 해당 이슈는 후보 없음으로 기록 → 텍스트만 발행

**(c) 최종 선택 (사람 확인)**
- `image_candidates.json`에서 이슈별 후보를 보여주고 대표 1장을 `out/{date}/images/issue-NN.jpg`로 복사
- 초기에는 에이전트/사용자가 확인 후 선택, 안정화되면 "official=true 첫 후보 자동 선택 + 이상하면 사람이 교체"

**주의**
- Google/Instagram DOM은 자주 바뀜 → 셀렉터는 스크립트 상단에 모으고, 실패 시 스냅샷 저장 후 사람에게 보고
- 인스타그램 로그인 안 되어 있으면 중단하고 사용자에게 로그인 인계
- 대량 크롤링/장시간 반복 접근 금지 (하루 수십 건 수준)

---

### Stage 7. publish — ego-browser로 네이버 블로그 작성

**실행 방식**: 에이전트가 `ego-browser nodejs`로 `ego/publish_naver.mjs` 실행
(스크립트가 `NAVER_BLOG_ID`, `DATE`, `MODE` 환경변수와 `out/{date}/drafts/{NN}_{issue_id}.json` **1편**을 읽음 — 이슈 1개 = 포스트 1편이므로 편마다 1회 실행)

**흐름**
1. `createTaskSpace("issue-blog-publish-{date}")` → Page `p1`
2. `https://blog.naver.com/{NAVER_BLOG_ID}/postwrite` (또는 `PostWriteForm.naver?blogId=…`) 이동
3. 로그인 안 되어 있으면 **중단하고 사용자에게 로그인 인계** (자격증명 추측/입력 금지)
4. 제목 입력란(placeholder `제목`)에 `post.title` 입력
5. 본문 영역 클릭 후 `blocks[]`를 순서대로 처리:
   - `paragraph`/`heading`: 텍스트 입력 + 줄바꿈 (heading은 굵게/크기 옵션은 에디터 사정에 맞게 후속 조정)
   - `list`: 줄 단위 입력
   - `links`: 텍스트 입력 후 URL 입력(에디터 링크 기능 또는 `url` 텍스트 병기)
   - `image`: 파일 업로드(input file / FileChooser) 후 업로드 대기 → 이미지 아래 출처 캡션(`credit`) 입력. 파일이 없으면(`optional`) 건너뜀
6. `MODE=preview`(기본): 최종 발행 버튼 누르지 않고 임시저장/화면 유지 + 스냅샷 출력 → 사용자 확인
7. `MODE=schedule`(운영 기본): 발행 창에서 **예약 발행**을 골라 정해진 날짜·시각을 넣고 예약 → 예약 시각·글 주소를 `out/{date}/publish.json`에 기록
   - 바로 발행(`MODE=publish`)은 쓰지 않는다 (2026-12-29 사용자 결정: 발행은 바로 하지 않고 예약을 걸어서 진행)
   - 예약 시각은 설정 `settings.publish.schedule`(예: 편마다 시각 목록, 또는 시작 시각 + 간격)에서 읽는다. 편마다 다른 시각으로 하루에 나눠 둔다
   - 예약이 이미 걸린 글은 다시 예약하지 않는다(멱등성)
8. `task.finish()`는 목표 완료 시에만

**글 끝 "같이 보면 좋은 글" (2026-12-29 사용자 결정, 2026-12-29 구현: `stages/stage07_publish/related.py`)**
- 후보는 같은 계정 RSS(rss.blog.naver.com/{blog_id}.xml)의 스타·연예 글 — 실제로 올라간 글만 잡힌다. 무거운 글은 무거운 글끼리만.
- 맨 끝에 **같은 계정에 내가 올린 연예 이슈 글 2개 정도**를 링크로 넣는다. 지금은 올린 글이 없어 넣지 않는다.
- 후보: 그 계정의 `publish/{account}.json`에서 발행된(예약 시각이 지난) 글. 같은 인물·프로그램 글을 먼저, 없으면 최근 글.
- 형태(2026-12-29 사용자 확정): "같이 보면 좋은 글 👀" 한 줄(가운데·굵게) + 링크 카드 2개. 카드가 생긴 뒤 남는 주소 글자 줄은 지운다.
- 참고 기사·블로그 링크(sources)와 사진 출처 설명은 글에 넣지 않는다(같은 날 사용자 결정). 출처는 초안 파일·이미지 이력에만 남음.

**계정 여러 개 (변경 2026-12-29, 사용자 결정: 계정을 여러 개 쓴다)**
- 계정 목록은 `publish_accounts.yaml`(커밋 안 함, 예시 `publish_accounts.example.yaml`): 별명·블로그 아이디·ego lite 프로필 id·하루 편수·(선택) 예약 구간.
- **계정 하나 = ego lite 브라우저 프로필 하나.** 프로필마다 사용자가 직접 네이버에 로그인해 둔다. 스크립트는 `createTaskSpace(name, { profileId })`로 그 계정의 프로필에서 연다. 로그인 정보는 코드·문서·로그에 남기지 않는다.
- 예약 시각은 계정마다 따로 정한다(계정마다 `publish.json` 기록). 같은 글을 두 계정에 올리지 않는다.
- 배정: 지금은 모든 계정이 **같은 주제(연예 이슈)를 나눠** 쓴다 — 목록 순서대로 돌려가며 계정별 하루 편수 안에서(2026-12-29 사용자 결정). 계정마다 주제를 다르게 하는 건 나중에.
- 참고: 한 사람이 여러 계정으로 같은 성격의 자동 글을 올리면 네이버 운영정책(어뷰징·저품질)에 걸릴 위험이 커진다. 계정마다 편수·시각을 다르게 두고, 같은 이슈를 여러 계정에 올리지 않는다.

**입력 방식 — 사람처럼 한 글자씩 (변경 2026-12-29, 사용자 결정)**
- 제목·본문·캡션은 **복사-붙여넣기(클립보드·HTML 한 번에 넣기)를 쓰지 않고 키보드로 한 글자씩** 입력한다. 줄바꿈도 Enter로.
- 글자 사이 간격은 일정하지 않게(사람이 치는 속도), 문단·사진 사이에는 조금 더 쉰다.
- 영향: 편당 입력 시간이 크게 는다(1,000자 × 글자당 0.1~0.3초 ≈ 2~5분 + 사진 업로드). 하루 5편이면 입력만 10~25분. 실제 공개 시각은 예약으로 나누므로 입력은 몰아서 해도 된다.
- 참고: 네이버 운영정책상 자동화 프로그램으로 쓴 글은 입력 방식과 관계없이 제재 대상이 될 수 있다. 하루 편수·발행 간격은 보수적으로 잡는다.

**특성**
- 스마트에디터 DOM은 변경될 수 있어 **가장 취약한 단계**. 첫 구현 시 ego-browser로 편집 화면을 먼저 탐색(스냅샷)해서 셀렉터 확정 후 스크립트화
- 발행 스크립트는 셀렉터를 한 곳(상단 상수)에 모아 수정 쉽게 유지
- 실패 시 페이지를 닫지 않고 상태 스냅샷을 남겨 재시도 가능하게 함
- **멱등성**: `publish.json`에 `status: scheduled`·`published`가 있으면 같은 글을 다시 예약·발행하지 않음(`--force` 시에만)
- 대체안(에디터 자동화가 막히면): `drafts/*.md`를 사용자가 복사-붙여넣기

---

## 5-1. LLM 역할 분담·토큰 예산·품질 관리

> "단계별 에이전트"로 쪼개지 않는다. **자율 루프·도구 호출이 있는 에이전트는 ego-browser 단계(6-b 이미지, 7 발행)뿐**이고, LLM은 **역할이 고정된 단발 호출 3~4개**로만 쓴다. 단계 사이는 코드(JSON 파일)로 연결.

| 역할 | 호출 수/일 | 입력 | 출력 | 모델 | 토큰 예상/일 |
|---|---|---|---|---|---|
| ① Extractor | 배치 8개 → 15~20회 | 제목 + 본문 앞 2500자 | 사람/그룹/이벤트/상태/요약/key_facts/importance | 저렴·빠른 모델 | 입력 ~80k / 출력 ~20k |
| ② Merger | 1회 | 코드로 1차 묶은 클러스터 요약만 (본문 없음) | 이슈 병합·대표 제목/요약/key_points | 상위 모델 | ~8k / ~4k |
| ③ Writer | 선별 이슈 수(N)회 | 이슈 facts + 원문 발췌(≤8,000자) + 제목·본문 규칙 | 제목 후보 4개·머리 인용구·본문 블록·태그 | 상위 모델(비교 후 확정) | 편당 ~6k / ~2k |
| ④ QA(팩트체크) | 선별 이슈 수(N)회 | 원문 추출 요약 vs 작성된 문단 | claim별 근거 ID / 불일치 플래그 JSON | 저렴한 모델 | ~4k / ~1k |

**토큰 효율 원칙**
- 본문 원문은 ①과 ③에만 들어간다. ③은 그 이슈의 원문 발췌만(≤8,000자) 본다 (2026-12-29 변경, Stage 5 "원문 사용 원칙"). ②④는 구조화 사실만 본다
- ① 앞단에서 제목 완전 중복 제거, ② 앞단에서 코드 Union-Find로 쌍 비교를 N² → 클러스터 수로 축소
- ①은 해시 캐시(`data/cache/extract/`)로 같은 글 재호출 금지, ②③④ 결과도 `out/{date}/llm/`에 저장해 단계별 재실행 시 재호출 방지
- 시스템 프롬프트는 날짜·데이터 없이 고정(프로바이더 프롬프트 캐싱 활용), 가변 데이터는 user 메시지에만
- JSON 스키마 강제 + `max_tokens` 제한 + temperature(①0.1, ②0.2, ③0.5, ④0)
- 모델 라우팅: 대량 단순 작업(①②④)은 저렴한 모델, 품질이 중요한 ③만 상위 모델 (②는 2026-12-29 비교 후 Haiku로 변경)
- 점수·정렬·링크 조립·본문 템플릿 렌더는 LLM 없이 코드로

**품질 관리**
- ③ 스타일 가이드: 사실과 추측 분리("~라는 보도", "소속사는 ~라고 밝혔다"), 확정 전 단정 금지, 자극적 표현 금지, 사망·사건사고는 담담한 톤, 제목은 `docs/TITLE_RULES.md`(후킹 타입 T1~T8, 30~38자, 최대 40자)를 따른다. 훅 한마디는 글쓴이 반응만 쓰고 인물을 깎아내리지 않는다
- ②는 각 주장에 근거 `source_post_ids`를 붙이게 하고, ④가 작성 문단의 claim이 입력 요약에 실제로 있는지 검사 → 불일치 시 해당 이슈만 ③ 재호출(최대 1회), 계속 실패하면 템플릿 문장으로 폴백
- 모든 LLM 출력은 코드로 스키마 검증(enum/길이/필수필드), 실패 시 1회 재시도
- `out/{date}/llm/`에 프롬프트·응답 원문 저장 → 품질 문제 추적과 프롬프트 개선
- 발행 후 사용자가 수정한 diff를 기록해 스타일 가이드 few-shot에 반영 (선택)

---

## 6. 오케스트레이션

```
python -m issuebot discover  --date today     # [1-A] 네이버 엔터 랭킹 + 트렌드 키워드 (+ 뉴스스탠드 ct6는 ego-browser로 별도 수집)
python -m issuebot collect   --date today     # [1-B] 소스 블로그 오늘 글 수집
python -m issuebot extract   --date today     # [2] 뉴스+블로그 항목별 추출
python -m issuebot cluster   --date today
python -m issuebot merge     --date today
python -m issuebot render    --date today
python -m issuebot queries   --date today     # [6-a] 이슈별 이미지 검색 쿼리 생성
python -m issuebot run       --date today     # discover~queries 일괄
```
- 각 단계는 이전 단계 산출물만 읽고 자기 산출물을 `out/{date}/`에 저장 → 단계별 재실행/디버깅 용이
- `run`은 스케줄러(작업 스케줄러/cron)로 매일 1회 실행 가능 (LLM API 키만 있으면 무인 동작)
- [6-b] `ego/collect_images.mjs`(이미지 후보 수집)와 [7] `ego/publish_naver.mjs`(발행)는 사용자의 ego-browser 세션이 필요하므로 **에이전트가 실행** (또는 사용자가 확인 후 발행)
- 로그: 각 단계 시작/종료/건수/오류를 `out/{date}/run.log`에 append

---

## 7. 오류 처리·정책 요약

| 항목 | 처리 |
|---|---|
| 특정 블로그 목록 API 실패 | 폴백 체인 → 모두 실패 시 해당 블로그만 스킵하고 리포트 |
| 네이버 엔터 랭킹 API/뉴스스탠드 구조 변경·실패 | `news.py` 어댑터에서 채널별로 격리 → 실패 채널 스킵 + 리포트, 나머지 파이프라인은 계속 |
| 뉴스스탠드 ct6(JS 렌더, 랜덤 회전) | ego-browser 순회 수집 결과만 반영, 실패해도 랭킹 API 결과로 진행 |
| 뉴스 랭킹은 있는데 매칭 블로그 글 없음 | 뉴스만으로 이슈 구성 (출처에 기사 링크만 표기) |
| 본문 파싱 실패 | 제목만으로 추출 진행 (`body_text=""`) |
| LLM JSON 깨짐 | 1회 재시도 → 실패 글 `extract_error` 표시 후 제외 |
| LLM 키 없음 | 규칙 모드: 제목 토큰 유사도(Jaccard ≥ 0.4, 같은 날)로 묶고 요약 없이 제목/링크만 |
| 이미지 후보 없음/비공식 계정뿐 | 해당 이슈는 이미지 없이 텍스트로 발행 |
| Google/Instagram DOM 변경 | 셀렉터 상단 집중, 실패 시 스냅샷 저장 후 보고, 사람이 수정 |
| 같은 날 재실행 | raw/extract 캐시로 비용 최소화, publish는 멱등성 체크 |
| 저작권 | 원문 본문은 제목·링크·요약만. 이미지는 출처 표기 |
| 개인정보/명예 | 루머는 `status=루머` 표기, 요약은 "…라는 보도/주장" 표현 유지 |

---

## 8. 마일스톤

| 단계 | 내용 | 완료 기준 |
|---|---|---|
| M1 | `news.py` + `collect.py` + `sources.yaml` | 블로그 2곳 오늘 글 수집(`posts.jsonl`) + 네이버 엔터 랭킹 API·트렌드 키워드 수집(`news.jsonl`, `trend_keywords.json`) 성공 |
| M2 | `extract.py` + `cluster.py` + `merge.py` | 블로그 글+뉴스 기사 10건 이상에서 `issues.json` 생성, 같은 사건이 뉴스·블로그 교차로 묶임 확인 |
| M3 | `render.py` + `image_queries.py` | 선별 이슈별 `drafts/*.json·*.md`, `image_queries.json` 생성 및 육안 확인 |
| M4 | `ego/collect_images.mjs` | 이슈 1건에서 Google 검색 → 인스타그램 공식 계정 원본 이미지 저장 성공 |
| M5 | `ego/publish_naver.mjs` | 초안 모드로 내 블로그에 제목·본문·이미지 입력 성공 → 확인 후 실제 발행 1회 |

### 확정 필요한 입력
1. 수집할 블로그 목록(아이디/URL)
2. ~~LLM API 키 + provider (OpenAI 호환)~~ → 2026-12-29 확정: 로그인된 Claude Code CLI (§4.4)
3. 내 네이버 블로그 아이디
4. 공식 계정 화이트리스트 초기값(없으면 검색하면서 채움)

## Stage 7 운영 방식 — 하루 7번, 한 번에 2편, 계정마다 다른 주제 (2026-12-29 사용자 결정)

- 근거: 이슈 글은 그때그때 뜨는 주제가 중요하다. 한 번에 몰아 예약하지 않고, 무작위 시각에 그때의 좋은 주제를 골라 쓴다.
- 실행 시각: `settings.publish.runs` — 새벽(01~06시) 4번(2026-12-29 사용자: 3→4), 오전(09~12시) 2번, 오후(13~18시) 2번. 구간마다 무작위, 같은 구간 안에서 시(hour)는 겹치지 않음.
- 한 번 돌 때: 좋은 이슈 `posts_per_run`(2)개 → 계정마다 1편씩, 서로 다른 이슈. 같은 날 이미 쓴 이슈는 다시 쓰지 않음.
- 발행 방식: `settings.publish.mode` 한 줄로 바꿈 — `now`(즉시) | `schedule`(입력을 마친 뒤 `lead_minutes` 뒤로 예약) | `save`(임시저장만, 시험용).
  이전 결정(예약 구간 새벽 3·오전 1·오후 1에 미리 예약)은 이것으로 바뀜.
- 2026-12-29 사용자 결정: 실행 시각 자체가 무작위이므로 **즉시 발행(`mode: now`)이 기본**. 예약 발행은 설정으로 남겨 둠.
- **실행할 때마다 이슈를 새로 조사한다 (2026-12-29 사용자 결정).** 글은 그 실행 시각에 떠 있는 이슈여야 한다.
  - Stage 1 수집은 매번 캐시 없이 새로 받는다(`--refresh`). 같은 날 앞서 받은 랭킹·기사를 다시 쓰지 않는다.
    (근거: 12-29 22시 시험에서 캐시를 그대로 써 아침 랭킹으로 이슈를 골랐고, 이미 예약한 이효리 이슈가 다시 뽑혔다)
  - Stage 2 추출 캐시는 기사별이라 써도 된다(새 기사만 새로 추출).
  - 이슈 고르기는 그 시각 기준으로 한다. 오래된 이슈(마지막 기사가 오래됨)는 뒤로, 오늘 이미 쓴 이슈는 고르는 단계에서 뺀다.
  - (2026-12-30 변경) '같은 이슈' 판단: 머리말이 같거나 **주인공(첫 태그)이 같으면** 같은 이슈. 예전 기준 '태그 2개 이상 겹침'은 같은 시상식에 서로 이름이 나오는 다른 주인공 글(김연경 대상 ↔ 전현무 사과)까지 같은 이슈로 봐서 02:50 회차가 아무것도 발행하지 않았다. 대신 같은 날 같은 인물의 다른 이슈도 한 번만 쓴다.
  - (2026-12-30) 발행 기록은 이슈 번호가 아니라 **제목**으로 같은 글인지 본다(번호는 회차마다 새로 매겨짐). 앞 회차 초안은 작성 전에 `drafts_old/{시각}/`로 옮긴다.
  - (2026-12-30 사용자: 이전에 쓴 이슈도 거르기) 오늘만이 아니라 **최근 `settings.publish.dedup_days`일(기본 3일, 오늘 포함)** 동안 어느 계정이든 저장·예약·발행한 이슈는 고르기·배정에서 뺀다. 하루 편수 한도는 지금처럼 오늘 글만 센다.
- 대표 사진은 1:1로 잘라 올린다(2026-12-29 사용자: 네이버 썸네일이 정사각형). 잘랐을 때 얼굴이 잘리거나 글자만 남으면 다음 후보로 대표를 다시 고른다(`pick_main.square_main`).
- 자동 실행: **Claude 데스크톱 앱 예약 작업**(2026-12-29 사용자 결정, Windows 작업 스케줄러 아님).
  - 실행 작업 `issue-blog-run-1`~`8`(한 번짜리): 정해진 시각에 `run_once.py`를 돌리고 결과 보고
  - 계획 작업 `issue-blog-planner`(매일 00:20): `schedule.py --json`으로 그날 시각 8개를 정해 실행 작업 8개의 시각을 바꿈
  - 앱이 열려 있고 PC가 깨어 있어야 돈다. 앱이 닫혀 있으면 다음에 열 때 돈다. 한 번 돌기가 겹치면 뒤 회차는 건너뜀(run_once 잠금)


---

## 9. 주제별 구조 — 연예 다음에 스타 패션을 붙이기 위한 구조 (2026-12-30 설계)

### 9.1 왜 바꾸나
- 근거: 2026-12-30 홈판 분석(`docs/HOMEFEED_ANALYSIS.md`). 홈판 블로그 카드에서 가장 많은 주제는 패션·미용(43%)이었다. 노출 상위 10곳 중 6곳이 스타 패션 블로그였다.
- 그래서 '스타 패션' 주제를 붙인다. 앞으로 주제가 더 늘어도 같은 틀에 끼울 수 있게 만든다.
- 사용자 결정(2026-12-30):
  - 주제마다 브랜치·저장소를 나누지 않는다. **한 저장소(모노레포)** 안에 `topics/<주제>/`로 둔다.
  - 수집은 주제마다 다르다.
  - 지금 돌고 있는 연예 파이프라인은 그대로 둔다. 별도 워크트리에서 바꾸고 충분히 시험한 뒤 합친다.
  - **목표: 구조를 바꿔도 연예는 이전과 똑같이 돈다.** 검수 조건은 `docs/REFACTOR_ACCEPTANCE.md`.

### 9.2 한눈에 보기
- **주제마다 다른 것** → `topics/<주제>/`
  - 수집기 (어디서 무엇을 모으나)
  - 이슈 고르는 기준 (감점·제외 규칙, 점수 배점)
  - 글쓰기 지시 (작성 프롬프트, 제목·본문 규칙 문서, 제목·본문 검사의 주제별 값)
  - 소스 목록 (소스 블로그 등)
- **모든 주제가 같이 쓰는 것** → 지금 자리(`common/`, `stages/`)에 그대로
  - `common/` (설정 읽기, HTTP, JSON 저장, LLM 호출)
  - 수집 실행 틀: 날짜·시각, 요청 간격, 캐시, 저장 위치, `collect_report.json`, `run.log`
  - 묶기(Stage 3), 사진(Stage 6), 발행(Stage 7), 발행 기록, 최근 쓴 이슈 거르기
- 실행 명령은 그대로다. `run_once.py`에 `--topic`만 더한다(기본값 `entertain`). 루틴 프롬프트는 바꾸지 않는다.

### 9.3 공통 / 주제별 경계 (파일·함수 단위)
> "옮김"은 코드가 `topics/entertain/`으로 가는 것. 옛 경로는 **별칭 모듈**로 남긴다(§9.9). "공통"은 자리도 코드도 그대로.

| 지금 위치 | 함수·상수 | 구분 | 새 위치 / 비고 |
|---|---|---|---|
| `stages/stage01_collect/news.py` | 전부 (`collect_news`, `fetch_rankings`, `fetch_trend_keywords`, `fetch_article`, `load_newsstand_items` …) | 주제 | `topics/entertain/collect/news.py` |
| `stages/stage01_collect/blogs.py` | 전부 (`collect_blogs`, `fetch_blog_list` …) | 주제 | `topics/entertain/collect/blogs.py` (네이버 블로그 수집. 다른 주제가 쓰면 그때 공통으로 올림) |
| `stages/stage01_collect/parsers.py` | 전부 | 주제 | `topics/entertain/collect/parsers.py` |
| `stages/stage01_collect/newsstand_ct6.mjs` | — | 주제 | `topics/entertain/collect/newsstand_ct6.mjs` |
| (새 파일) | `collect(ctx) -> CollectResult` | 주제 | `topics/entertain/collect/__init__.py` — 수집기 입구. 지금 `run_collect`의 뉴스·블로그 부분을 그대로 옮긴 것 |
| `stages/stage01_collect/run.py` | `parse_args`, `append_log`, `run_collect`(틀), `main` | 공통 | 그대로. 날짜·저장 위치·캐시 위치·파일 쓰기·`collect_report.json`·`run.log`는 여기서. 수집 자체는 주제의 `collect(ctx)`를 부름 |
| `stages/stage02_extract/extract.py` | `SYSTEM_PROMPT`, `EVENT_DEFINITIONS`, `EVENT_TYPES`, `STATUSES`, `DEFAULT_EVENT`, `PROMPT_VERSION`, `BATCH_SCHEMA` | 주제 | `topics/entertain/extract_prompt.py` (사건 종류가 주제마다 다름) |
| `stages/stage02_extract/extract.py` | `build_items`, `normalize_record`, `cache_*`, `extract_items`, `build_user_message` | 공통 | 그대로. 프롬프트·사건 종류는 주제에서 받아 씀 |
| `stages/stage03_cluster/*` | 전부 | 공통 | 그대로 |
| `stages/stage04_merge/merge.py` | `SYSTEM_PROMPT`, `PROMPT_VERSION` | 주제 | `topics/entertain/merge_prompt.py` ("한국 연예 뉴스 편집자") |
| `stages/stage04_merge/merge.py` | 나머지 (`build_merge_input`, `merge_clusters` …) | 공통 | 그대로 |
| `stages/stage04_merge/score.py` | `DEFAULT_SCORING`(배점·논란 0.9배 목록), `_EPISODE`, `EPISODE_KEEP_EVENTS`, `is_episode_recap` | 주제 | `topics/entertain/pick.py` (고르는 기준) |
| `stages/stage04_merge/score.py` | `score_issue`, `common_flags`, `pick_score`, `select_issues`, `trend_match` … | 공통 | 그대로. 감점·제외 판단은 주제의 `pick` 모듈 값을 받아 씀 |
| `stages/stage05_render/writer.py` | `BASE_INSTRUCTIONS`, `RULE_FILES`, `TITLE_TYPES`, `WRITER_SCHEMA`, `MOODS`, `EMOJI_POOL`, `EMOJI_PLACES`, `TAG_MAX`, `MAX_BODY_PHOTOS`, `PROMPT_VERSION`, `build_system_prompt` | 주제 | `topics/entertain/write/prompt.py` |
| `docs/TITLE_RULES.md`, `docs/BODY_RULES.md` | (프롬프트에 그대로 들어가는 규칙 문서) | 주제 | `topics/entertain/write/TITLE_RULES.md`, `BODY_RULES.md`. `docs/`에는 옮긴 곳을 가리키는 한 줄만 남김 |
| `stages/stage05_render/writer.py` | `emoji_plan`, `build_user_message`, `assemble_draft`, `render_markdown`, `write_post` … | 공통 | 그대로. 주제 값(이모지 후보·태그 수 등)은 주제에서 받아 씀 |
| `stages/stage05_render/checks.py` | `TYPE_TABLE`, `TYPE_BONUS`, `BROADCAST_EVENTS`, `HEAVY_EVENTS`, `WORK_ALIASES`, 길이 기준 `LEN_*`, `TITLE_LEN` | 주제 | `topics/entertain/write/check_rules.py` |
| `stages/stage05_render/checks.py` | `body_check`, `title_check`, `pick_title`, 문장 쪼개기 정규식 | 공통 | 그대로 |
| `stages/stage05_render/fix.py`, `qa.py`, `distance.py` | `FIX_SYSTEM`, `TITLE_SYSTEM`, `SYSTEM`, `REWRITE_SYSTEM` (글 다듬기·검수 프롬프트) | 주제 | `topics/entertain/write/review_prompts.py` |
| `stages/stage05_render/material.py`, `run.py` | 전부 | 공통 | 그대로 |
| `stages/stage06_images/*` | 전부 | 공통 | 그대로. 프롬프트에 "연예" 낱말이 있지만 이번 범위에선 옮기지 않음 → 패션 때 다시 봄(§9.10) |
| `official_accounts.yaml` | 공식 SNS 계정 목록 | 공통 | 그대로 (사진 단계가 씀) |
| `stages/stage07_publish/*` | 전부 | 공통 | 그대로. `run_once.py`에 `--topic` 추가, 계정 고르기에 `topic` 추가 |
| `sources.yaml` | `blogs` + `settings` | 나눔 | 공통 값은 `settings.yaml`, 연예 값은 `topics/entertain/topic.yaml` (§9.6) |
| `common/config.py` | `load_config`, `deep_merge`, `resolve_date`, `load_env` | 공통 | 그대로 + 주제별 설정 겹쳐 읽기 추가 |
| (새 파일) | `current_topic()`, `load_topic(name)`, `topic_dir(name)` | 공통 | `common/topic.py` — 주제 이름 확인·불러오기 |

### 9.4 수집기 결과 모양
주제의 수집기는 `topics/<주제>/collect/__init__.py`에 `collect(ctx)` 하나를 둔다. 공통 틀(`stage01 run.py`)이 부르고, 파일 쓰기·보고서·로그는 틀이 한다.

**입력 `ctx` (CollectContext)**

| 필드 | 타입 | 뜻 |
|---|---|---|
| `client` | `HttpClient` | 공통 HTTP (요청 간격·재시도·UA) |
| `date_iso` | `str` | 대상 날짜 `YYYY-MM-DD` (KST) |
| `now` | `datetime` (KST) | 실행 시각 |
| `settings` | `dict` | 겹쳐 읽은 최종 settings (§9.6) |
| `sources` | `list[dict]` | 주제 소스 목록 (연예: 켜진 블로그 `enabled_blogs`) |
| `cache_root` | `Path` | 캐시 루트 (`data/cache`). 주제가 하위 폴더를 정함 |
| `refresh` | `bool` | 캐시 무시하고 새로 받기 |
| `options` | `dict` | 실행 인자 (`skip_news`, `skip_blogs`, `skip_bodies`, `skip_newsstand`, `body_top_n`) |
| `log` | `Callable[[str], None]` | `run.log`에 한 줄 쓰기 |

**결과 `CollectResult`**

| 필드 | 타입 | 뜻 |
|---|---|---|
| `files` | `dict[str, list[dict] \| dict]` | 틀이 `out/{date}/`에 쓸 파일. 이름이 `.jsonl`이면 줄마다 1건, `.json`이면 통째로. 연예: `news.jsonl`, `posts.jsonl`, `trend_keywords.json` |
| `report` | `dict` | `collect_report.json`에 들어갈 본문. 연예: `{"skipped": {...}, "news": ..., "blogs": [...]}` (지금과 같은 키) |

- 수집을 건너뛴 파일은 `files`에 넣지 않는다 → 이전 파일이 그대로 남는다(지금 동작).
- 실패는 채널·소스 단위로 `report`에 적고, 예외로 전체를 멈추지 않는다(WORKFLOW §4).

**항목 한 건 (Stage 2가 읽는 모양)** — `*.jsonl`의 각 줄

| 필드 | 타입 | 필수 | 뜻 |
|---|---|---|---|
| `id` | `str` | 필수 | 항목 고유 id. 주제 안에서 겹치지 않게 (연예: `news_{office}_{article}`, `{blogId}_{logNo}`) |
| `source_type` | `str` | 필수 | `news` \| `blog` (새 주제는 값을 늘릴 수 있음. Stage 2가 모르는 값은 `blog`처럼 다룸) |
| `title` | `str` | 필수 | 제목 (HTML 정리 끝난 것) |
| `url` | `str` | 필수 | 원문 주소 |
| `published_at` | `str \| null` | 필수 | ISO 8601 +09:00. 모르면 `null` |
| `body_text` | `str` | 선택 | 본문 앞부분 |
| `summary` | `str` | 선택 | 요약(뉴스) |
| `press` / `source_name` | `str` | 선택 | 언론사 / 블로그 이름 |
| `channels` | `list[str]` | 선택 | 순위 채널 이름 (화제성 Reach 배점 키와 같아야 함) |
| `rank` | `int \| null` | 선택 | 채널 중 가장 좋은 순위 |
| `count` | `int \| null` | 선택 | 조회 수 등 |
| `tags` | `list[str]` | 선택 | 블로그 태그 |
| `fetched_at` | `str` | 필수 | 받은 시각 |

- 연예 수집기의 실제 레코드는 §5 Stage 1의 `news.jsonl`·`posts.jsonl` 예와 같다. 이번 개편에서 필드는 **하나도 바꾸지 않는다**.
- 화제성 보조 신호 파일(연예: `trend_keywords.json`)은 주제가 있으면 만들고, 없으면 Stage 4가 신호 없음으로 계산한다(지금도 파일이 없으면 그렇게 동작).

### 9.5 `topics/<주제>/` 폴더 구성
```
topics/
├─ __init__.py
├─ entertain/                  ← 연예 (지금 돌고 있는 것)
│  ├─ __init__.py              ← TOPIC = 이름·표시 이름·출력 폴더 규칙
│  ├─ README.md                ← 이 주제가 무엇을 어디서 모으고 어떻게 쓰나
│  ├─ topic.yaml               ← 소스 목록(blogs) + 주제 settings
│  ├─ collect/                 ← 수집기
│  │  ├─ __init__.py           ← collect(ctx) -> CollectResult
│  │  ├─ news.py · blogs.py · parsers.py · newsstand_ct6.mjs
│  ├─ extract_prompt.py        ← Stage 2 프롬프트·사건 종류
│  ├─ merge_prompt.py          ← Stage 4 병합 프롬프트
│  ├─ pick.py                  ← 고르는 기준 (기본 배점, 논란 0.9배 목록, 회차 줄거리 제외)
│  └─ write/
│     ├─ prompt.py             ← 작성 프롬프트·스키마·이모지 후보·PROMPT_VERSION
│     ├─ check_rules.py        ← 제목·본문 검사의 주제별 값
│     ├─ review_prompts.py     ← 다듬기·검수 프롬프트
│     ├─ TITLE_RULES.md
│     └─ BODY_RULES.md
├─ fashion/                    ← 스타 패션 (이번엔 빈 틀)
│  ├─ __init__.py · topic.yaml · collect/__init__.py (NotImplementedError)
│  └─ README.md                ← 설계 메모: 착용 사진 소재, 상품(브랜드·가격·판매처) 확인, 사진 출처 원칙
└─ _dummy/                     ← 시험 전용 가짜 주제 (밑줄로 시작 → 실제 실행 대상 아님)
```
- 주제 이름 규칙: 영어 소문자·숫자·밑줄(`^[a-z_][a-z0-9_]*$`). 밑줄로 시작하는 주제는 시험 전용이다.
- 주제가 모듈을 안 두면(예: `merge_prompt.py` 없음) 연예 값을 쓰지 않고 **오류로 멈춘다**. 주제가 섞이면 엉뚱한 글이 나오기 때문이다. 빈 틀인 패션은 `collect`에서 바로 멈춘다.

### 9.6 설정 읽는 순서
**파일**
- `settings.yaml` (프로젝트 루트, 새 파일) — 모든 주제 공통: `timezone`, `cluster_window_hours`, `body_excerpt_chars`, `llm`, `publish`
- `topics/<주제>/topic.yaml` — 그 주제: `blogs`(소스 목록), `settings`의 `posts_per_day`, `news`, `scoring`
- 지금의 `sources.yaml`은 이 두 파일로 나누고 지운다.

**겹쳐 읽는 순서** (뒤가 앞을 덮어씀, `deep_merge` — dict는 재귀, 리스트·값은 통째로 교체)
1. 코드 기본값: `common/config.py`의 공통 기본값
2. 주제 코드 기본값: `topics/<주제>/pick.py` 등의 기본값 (연예: `news`·`scoring` 기본값 — 지금 `DEFAULT_SETTINGS`에 있던 것)
3. `settings.yaml`의 `settings`
4. `topics/<주제>/topic.yaml`의 `settings`

- 연예에서 이 순서로 읽은 최종 dict는 **지금 `sources.yaml`을 읽은 결과와 키·값 모두 같아야 한다** (검수 조건 7).
- 주제는 공통 값도 덮어쓸 수 있다(예: 패션만 `llm.writer_model`이나 `publish.runs`를 다르게).
- `Config.root`(= `out/`, `data/`의 부모)는 **항상 프로젝트 루트**다. 지금은 `sources.yaml`이 있는 폴더라 루트와 같았는데, 주제 파일이 `topics/` 아래로 가도 바뀌지 않게 따로 정한다.
- 호환: `load_config(path)`처럼 파일을 직접 주거나 환경변수 `SOURCES_PATH`가 있으면 **지금처럼 그 파일 하나만** 읽는다(`root` = 그 파일 폴더). 기존 테스트와 `--sources` 인자가 그대로 돈다.

### 9.7 실행 인자 — 주제 고르기
- 입구 명령: `python stages/stage07_publish/run_once.py --topic entertain`. **기본값 `entertain`** → 인자 없는 지금 명령(루틴)이 그대로 연예를 돈다.
- 단계별 `run.py`에는 `--topic`을 더하지 않는다. 대신 환경변수 **`ISSUE_TOPIC`**으로 주제를 받는다(없으면 `entertain`).
  - 근거: 단계 명령·`--help`가 지금과 똑같아야 한다(검수 조건 8). `SOURCES_PATH`처럼 이미 환경변수로 설정을 바꾸는 방식이 있다.
  - `run_once.py`는 자식 단계를 부를 때 `ISSUE_TOPIC`을 넘긴다. 단계 인자 목록은 지금과 같다.
- 모르는 주제 이름이면 설정 오류로 멈춘다(종료 코드 2, 지금의 설정 오류와 같음).
- 출력 위치
  - **모든 주제가 주제 폴더 안** (2026-12-30 사용자 결정 "각각 결과물 out은 그 토픽 안으로", 처음 설계는 연예만 `out/{date}/`에 남겼음):
    - 결과물 `out/<주제>/{date}/…` (연예 `out/entertain/{date}/…`), 캐시 `data/cache/<주제>/…` (연예 `data/cache/entertain/{news,raw,extract}/…`)
    - 발행 기록도 그 주제 안: `out/<주제>/{date}/publish/{계정}.json`. 계정마다 주제가 하나(§9.8)라 계정 하루 몫이 나뉘지 않는다. `--out-dir`로 시험 폴더를 줘도 발행 기록은 늘 이 자리에서 읽고 쓴다(옛 코드와 같음, 2026-12-30 합친 뒤 시험에서 읽는 곳만 시험 폴더로 가던 것 바로잡음).
      최근 쓴 이슈 거르기는 **같은 주제 기록만** 본다. 지금은 연예뿐이라 결과가 같다. 다른 주제가 같은 스타를 다룰 때 서로 거를지는 그 주제를 만들 때 정한다.
    - 잠금은 결과물이 아니라서 `data/` 바로 아래: 연예 `data/run_once.lock`(그대로), 다른 주제 `data/run_once.<주제>.lock`. 주제끼리 회차가 겹쳐도 서로 막지 않는다(계정·브라우저 프로필이 다르기 때문).
    - 사진 저장소 `data/images/`는 그대로(사진 파일 모음, 주제와 상관없음).
    - `--sources`·`SOURCES_PATH`로 파일 하나를 직접 주면 예전처럼 그 파일 옆 `out/`·`data/cache/` (기존 테스트·시험용).
  - 예전 위치 기록은 합칠 때 `tools/move_to_topic_dirs.py --apply`로 한 번 옮긴다(최근 3일 발행 기록·전날 `issues.json`을 이어 읽어야 함). 루틴 프롬프트의 `out/<오늘 날짜>/runs/`도 그때 `out/entertain/<오늘 날짜>/runs/`로 바꾼다(`docs/SETUP.md` "주제별 구조 합치기").

### 9.8 계정별 주제 — `publish_accounts.yaml`의 `topic`
```yaml
accounts:
  - name: issuekok
    topic: entertain       # 이 계정이 쓰는 주제. 없으면 entertain
    ...
```
- `run_once.py --topic X`는 `topic`이 X인 계정에만 배정한다. `topic`이 없는 계정은 `entertain`으로 본다 → **지금 파일을 고치지 않아도** 두 계정 모두 연예를 쓴다.
- 이름이 비슷한 `settings.publish.topic`과는 다른 값이다. 그쪽은 네이버 발행 창의 "주제" 선택(지금 `null`)이다. 헷갈리지 않게 문서에 같이 적어 두고, 이름은 이번에 바꾸지 않는다(동작이 바뀌므로).

### 9.9 옛 경로 유지 — 별칭 모듈
- 기존 테스트는 고치지 않는다(사용자 결정). 테스트는 `stages.stage01_collect.news` 같은 옛 경로를 불러오고, 그 모듈 안의 함수를 `monkeypatch`로 바꾼다.
- 그래서 옛 파일은 새 모듈을 **같은 모듈 객체**로 가리키게 둔다.
  ```python
  # stages/stage01_collect/news.py
  import sys
  import topics.entertain.collect.news as _m
  sys.modules[__name__] = _m
  ```
  `from ... import *`로 다시 내보내면 바꿔 끼운 함수가 진짜 모듈에 안 닿아서 쓰지 않는다.
- 상수만 옮긴 경우(예: `writer.PROMPT_VERSION`)는 옛 모듈에서 주제 값을 이름 그대로 다시 내보낸다. 값이 같은 객체라 비교 결과가 같다.
- 별칭은 기존 테스트를 새 경로로 옮길 때까지 둔다. 언제 지울지는 패션 붙일 때 다시 정한다.

### 9.10 이번에 안 하는 것 (패션 때 다시 볼 것)
- 사진 단계(Stage 6) 프롬프트의 "연예" 낱말, 검색어 만들기의 방송사 목록(`queries.CHANNELS`)은 공통에 그대로 둔다. 패션은 착용 사진·상품 사진이 필요해서 사진 단계를 주제별로 나눌지 그때 정한다.
- Stage 6이 연예 수집 캐시(`data/cache/news/`)에서 기사 사진을 읽는 부분도 그대로 둔다. 패션 수집기가 생기면 캐시 위치를 주제에서 받게 바꾼다.
- `docs/REVIEW_RULES.md`는 공통 검수 문서로 둔다. 연예에만 맞는 항목은 패션 때 나눈다.
- 루틴(issue-blog-run-1~9, planner)은 바꾸지 않는다. 패션 루틴은 패션 수집기가 생긴 뒤 따로 만든다.

### 9.11 합치는 방법 (반영)
- 회차 사이 빈 시간에 합친다. 합치기 전에 `data/run_once.lock`이 없는지(앞 회차가 안 도는지) 확인한다.
- 합친 뒤 원래 폴더에 `settings.yaml`·`topics/entertain/topic.yaml`이 있는지, `sources.yaml`의 사용자 수정분이 옮겨졌는지 확인한다.
- 합친 뒤 test1 계정으로 임시저장 시험 1회: `python -X utf8 stages/stage07_publish/run_once.py --mode save`.
- 자세한 순서: `docs/SETUP.md` "주제별 구조 합치기".

### 9.12 새 구조에서 지킬 이름 (비교 테스트가 부르는 것, 2026-12-30)
> 검수 테스트(`tests/refactor/`)는 구조를 바꾸기 전에 썼다. 그래서 아래 이름·모양을 이대로 만든다.

- `common/topic.py`
  - `DEFAULT_TOPIC = "entertain"`
  - `current_topic()` — 환경변수 `ISSUE_TOPIC`, 없으면 `entertain`
  - `topic_dir(name)` — `topics/<name>`. 이름 규칙(§9.5)에 안 맞으면 `ValueError`
  - `load_topic(name)` — `topics.<name>` 패키지. 하위 모듈(예: `.collect`)을 속성으로 쓸 수 있게 불러 둔다
  - `out_root(name)` — `out/<name>/` (2026-12-30 변경, §9.7. 처음엔 연예만 `out/`)
  - `cache_root(name)` — `data/cache/<name>/`
  - `lock_path(name)` — 연예 `data/run_once.lock`, 다른 주제 `data/run_once.<name>.lock`
- `common.config.load_config()` — 인자·`SOURCES_PATH`가 없으면 `current_topic()`의 주제로 겹쳐 읽는다. 모르는 주제는 `ValueError` 또는 `FileNotFoundError`(단계 `run.py`는 이걸 설정 오류로 받아 종료 코드 2)
- `stages/stage07_publish/accounts.py`의 `accounts_for_topic(accounts, topic)` — `topic`이 없는 계정은 `entertain`
- `stages/stage07_publish/run_once.py`
  - `--topic` 인자(기본 `entertain`), 자식 단계에 `ISSUE_TOPIC`을 **항상** 넘긴다(`env=`)
  - 모듈 이름 `subprocess`, `load_config`, `load_accounts`, `ROOT`를 그대로 둔다(테스트가 바꿔 끼움)
- 시험 전용 `topics/_dummy/`
  - `topic.yaml`: `blogs: []`, `settings: {posts_per_day: 1, llm: {writer_model: dummy-writer}, dummy: {only: true}}`
  - `collect(ctx)`: `items.jsonl`에 1건(`id: dummy_1`, 필수 필드 §9.4)과 `report: {"dummy": {"items": 1}}`
- `topics/fashion/`: `README.md`(착용 사진 소재, 상품 브랜드·가격·판매처 확인, 사진 출처 원칙)와 `collect.collect(ctx)` → `NotImplementedError`
