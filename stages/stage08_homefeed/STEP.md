# Stage 08 homefeed — STEP 진행표

> 목적: 네이버 **홈판**에 노출되는 연예 블로그 글을 대량으로 모아 제목·본문·시간·블로그 신호를 분석하고, 우리 파이프라인(제목 규칙·Stage 5 작성 프롬프트·발행 시간대)에 반영할 것을 제안한다.
> 보고서: `docs/HOMEFEED_ANALYSIS.md`(2026-12-30 분석 스냅샷). 제안과 반영·보류 현황: `docs/HOMEFEED_CHANGE_PROPOSAL.md`. 원자료: `data/homefeed/`(커밋 안 함).
> 경로 읽는 법 (2026-12-30 주제별 구조): `sources.yaml` → `settings.yaml`(공통)·`topics/entertain/topic.yaml`(연예), `out/{date}` → `out/entertain/{date}`, 연예 전용 코드는 `topics/entertain/`. 아래 작업 기록은 당시 이름 그대로 둔다.
> 경계: 공개 페이지만 읽는다. 이미지 파일은 받지 않는다(HTML 속 가로·세로·캡션만). 로그인 정보는 입력·저장하지 않는다.

## 확인한 사실 (2026-12-30, 다음 작업자용)

- **홈판 = 모바일 네이버(m.naver.com) 메인 '추천' 탭의 홈피드.** 내부 API `m.naver.com/nvhaproxy_craft/v1/homefeed/mainHomefeed/1/feeds`(응답 `prid: feedserver-homefeed`, `feedInfo.params.st: homefeed`).
  - 한 세션 = `page=1`부터 `sessionId`·`nextCursor`를 넘기며 `hasNext=false`까지. 보통 **10쪽·카드 150개**쯤.
  - 카드마다 `byPass.retriever`(추천 경로: `demo_pop`, `category_best_global`, `promotion_boost(_tier1)`, `shortents`, `rising_content`, `alpharec`, `following`, `after_search`, `my_place` …), `searched_keyword`, `item.created`(작성 시각, 초)가 온다.
  - 블로그 글 카드는 `reaction.likeServiceId=BLOG`, `categoryId=post`, `contentId={blogId}_{logNo}`. 인플루언서 글(in.naver.com)도 같은 식이다. 클립은 `categoryId=moment`.
  - **로그인 없이도 200으로 받아진다**(비개인화: `demo_pop`·`category_best_global`·`promotion_boost` 위주). 로그인하면 관심사 개인화(`alpharec`·`following`·`after_search`·`my_place`)가 크게 늘어 그 계정 관심사로 치우친다.
  - `searchShortentsNow` 카드: 그날의 '숏텐츠' 토픽(카테고리 `엔터` 포함)과 기사 시각 → 이슈 신선도 기준으로 쓸 수 있다.
- '엔터' 판(`m.naver.com/panels/ENT.shtml`)은 뉴스·클립 위주라 블로그 글이 거의 없다(한 화면 블로그 링크 5개 안팎).
- **블로그 홈 주제별 보기**(section.blog.naver.com): `ajax/DirectoryPostList.naver?directorySeq={N}&pageNo={P}`(쪽당 10개, 최대 1000개), `ajax/DirectoryTopPostList.naver?directorySeq={N}`(주제별 TOP). 응답 앞에 `)]}',` 접두어. 로그인 불필요. 연예 주제 번호: 스타·연예인 12, 방송 10, 드라마 9, 영화 6, 음악 11.
- 글 HTML(`m.blog.naver.com/{blogId}/{logNo}`)의 `#_post_property`에 `addDate`(ms), `commentCount`, `directoryName`(**글 주제**, URL 인코딩), `categoryNo`. `og:image` = 대표 사진. 이미지 모듈 데이터에 `"ai": "false"` 표시가 있다.
- 블로그 정보 `m.blog.naver.com/api/blogs/{blogId}`: `subscriberCount`(이웃 수), `dayVisitorCount`, `totalVisitorCount`, `blogDirectoryName`, `powerBlog`, `officialBlog`.
- 글목록 `m.blog.naver.com/api/blogs/{blogId}/post-list?categoryNo=0&itemCount=30&page=1`: `sympathyCnt`(공감), `commentCnt`, `addDate`, `categoryName`.
- 조회수는 어디에도 공개되지 않는다.

---

### Step 1. 홈피드·주제별 보기 응답 파서
- **목표**: 홈피드 한 세션·주제별 보기 응답을 카드/글 레코드로 바꾼다.
- **파일**: `stages/stage08_homefeed/feed.py`, `tests/test_feed.py`, `tests/fixtures/homefeed_session.json`, `section_list.txt`, `section_top.txt`
- **구현 내용**:
  - 카드 레코드: 세션 안 순번(pos), 추천 경로, 노출 키워드, 종류(blog_post/influencer_post/clip/cafe), blogId·logNo, 작성 시각(KST), 이미지 수, 피드 자르기 비율(1x1·3x4)
  - 모듈 카드(광고·숏텐츠)는 코드만, 숏텐츠는 토픽·시각을 남긴다
  - 다음 쪽 파라미터, 주제별 보기 `)]}',` 접두어 처리
  - fixtures는 실제 응답 구조를 줄이고 제목·ID를 가짜 값으로 바꿨다
- **검증**: `python -m pytest stages/stage08_homefeed -q`
- **완료 조건**:
  - [x] 블로그 글·인플루언서 글·클립·광고·숏텐츠 카드를 구분하고 순번이 쪽을 넘어 이어진다
  - [x] 마지막 쪽에서 다음 파라미터가 None, 주제별 보기·TOP 응답 둘 다 파싱
- **커밋**: `feat(stage08): Step 1 홈피드·주제별 보기 응답 파서`

### Step 2. 반복 수집기
- **목표**: 한 번 실행에 홈피드(비로그인 N세션 + 로그인 1세션) + 주제별 보기 + 새 글 본문·블로그 정보를 모아 `data/homefeed/`에 쌓는다.
- **파일**: `stages/stage08_homefeed/collect.py`, `stages/stage08_homefeed/ego_feed.mjs`, `tests/test_collect.py`
- **구현 내용**:
  - 비로그인 홈피드는 HTTP로, 로그인 홈피드는 ego-browser(`ego_feed.mjs`, 사용자의 ego lite 프로필)로. 로그인이 안 돼 있으면 비로그인만 기록하고 넘어간다
  - 요청 간격: 같은 호스트 1.5초 이상 + 무작위. 실패는 소스 단위로 격리해 `round_report`에 남긴다
  - 글 본문·블로그 정보는 캐시(이미 받은 건 다시 받지 않음, 블로그 정보는 하루 1번)
  - `--loop N --interval 60`: N번 반복(분 간격)
> 순서 변경(2026-12-30): 수집은 오래 쌓을수록 좋아서 본문 파서보다 먼저 만들어 돌린다. 수집기는 HTML 원본만 저장하므로 파서와 독립.
- **검증**: `python -m pytest stages/stage08_homefeed -q` + 스모크 `python stages/stage08_homefeed/collect.py --sessions 1 --section-pages 2 --no-login` → `data/homefeed/rounds/{회차}/report.json` 생성
- **완료 조건**:
  - [x] 가짜 HTTP로 한 회차를 돌려 스냅샷·주제별 보기·본문 저장, 실패 격리 확인
  - [x] 실제 스모크 1회 통과 (2026-12-30 01:54 회차: 홈피드 1세션 10쪽·카드 153, 주제별 보기 87, 글 150·블로그 96, 실패 0, 12분)
- **커밋**: `feat(stage08): Step 2 홈판 반복 수집기`

### Step 3. 글 본문 파서 (SE ONE)
- **목표**: 글 HTML 하나에서 분석 지표를 뽑는다(텍스트만, 이미지 파일은 받지 않음).
- **파일**: `stages/stage08_homefeed/post.py`, `tests/test_post.py`, `tests/fixtures/post_*.html`
- **구현 내용**:
  - 컴포넌트 순서(text·image·sticker·quotation·sectionTitle·horizontalLine·oglink·oembed·video·placesMap…)
  - 글자 수(공백 제외), 줄 수·줄 길이, 정렬 비율, 말투(습니다/요/음슴체), ㅋㅋ·ㅠㅠ·이모지·1인칭
  - **꾸밈 위치**: 굵게·글자색·형광펜(배경색)·글자 크기가 붙은 구절마다 무엇을 꾸몄는지(인물 이름 / 숫자 / 따옴표 발언 / 감정어 / 소제목 줄)와 글 안 위치(도입·중간·마무리, 사진 바로 앞뒤)
  - **소제목**: 어떤 요소로 만들었는지(인용구 스타일 / 소제목 컴포넌트 / 큰 글씨 / 굵은 한 줄)와 문구 구성(번호·이모지·질문형·길이)
  - **사진**: 수, 첫 사진 위치, 사진 사이 글 길이, 대표 사진(og:image) 비율과 순서, 사진마다 캡션·출처 표기 여부, AI 표시
  - 스티커·구분선 수와 위치, 마무리 방식(마지막 글 블록), 내부 링크(같은 블로그 글 링크카드) / 외부 링크, 태그, 작성 시각·주제(directoryName)
- **검증**: `python -m pytest stages/stage08_homefeed -q`
- **완료 조건**:
  - [x] fixture 글에서 컴포넌트·사진·스티커·구분선·소제목·꾸밈 위치가 기대값과 같다
  - [x] 대표 사진 비율·캡션·출처 표기·내부 링크 판정이 맞다
  - 실제 글 150개 파싱 예외 0, 대표 사진(og:image) 매칭 142/150(파일명이 달라 폴더 경로로 맞춤, 못 맞추면 첫 사진)
- **커밋**: `feat(stage08): Step 3 글 본문 파서`

### Step 4. 분석 집계
- **목표**: 쌓인 원자료로 보고서 표를 만든다.
- **파일**: `stages/stage08_homefeed/analyze.py`, `tests/test_analyze.py`
- **구현 내용**: 제목(후킹 타입·인물 이름 위치·길이·기호·숫자), 본문 지표 분포, 발행 시각·노출까지 걸린 시간·이슈 신선도, 반복 노출 빈도, 블로그 규모, 공감·댓글·태그, 홈피드 연예 글 vs 주제별 보기 연예 글 vs 내 블로그 비교
- **검증**: `python -m pytest stages/stage08_homefeed -q` + `python stages/stage08_homefeed/analyze.py` → `data/homefeed/stats.json`, `data/homefeed/tables.md`
- **완료 조건**:
  - [x] 작은 가짜 데이터로 집계값 확인
  - [x] 실데이터로 stats.json·tables.md 생성 (첫 스모크 회차 150글로 확인. 제목 인물 이름은 Haiku로 추출·캐시 `title_labels.json`)
  - 함정: 제목에 U+2028(줄 구분 문자)이 들어 있어 `str.splitlines()`로 JSONL을 읽으면 줄이 깨진다 → `split("\n")`
- **커밋**: `feat(stage08): Step 4 홈판 분석 집계`

### Step 5. 벤치마크 블로그 분석 (2026-12-30 추가: 사용자 요청 "잘 노출되는 블로그를 벤치마킹")
- **목표**: 글 단위 비교에 더해 **블로그 단위**로 본다. 피드메이커(네이버 홈피드 창작자 프로그램)·메이트 표시, 이웃 규모, 발행 빈도, 추천 경로별로 어떤 블로그가 들어오는지, 같은 블로그 안에서 뜬 글과 안 뜬 글의 차이, 노출 상위 블로그 카드.
- **파일**: `benchmark.py`, `tests/test_benchmark.py`
- **검증**: `python -m pytest stages/stage08_homefeed -q` + `python stages/stage08_homefeed/benchmark.py --data-dir <data>/homefeed` → `benchmark.json`·`benchmark.md`
- **완료 조건**:
  - [x] 작은 가짜 데이터로 피드메이커 판정·발행 빈도·경로별 비율·같은 블로그 비교 확인
  - [x] 실데이터로 benchmark.json·benchmark.md 생성
  - 발견: `promotion_boost`(신규 창작자 노출) 경로 글은 카테고리를 확인한 260개가 **전부 피드메이커 카테고리**였다 → 이 경로는 피드메이커 글 전용으로 본다.
- **커밋**: `feat(stage08): Step 5 벤치마크 블로그 분석`

### Step 6. 분석 보고서
- **목표**: `docs/HOMEFEED_ANALYSIS.md`(쉬운 한국어, 표·수치) + 끝에 "우리 파이프라인에 반영할 것"(제안만).
- **파일**: `docs/HOMEFEED_ANALYSIS.md`, `docs/research/README.md`(목록 한 줄)
- **검증**: `python -m pytest -q`(전체) + 보고서 수치가 `tables.md`·`benchmark.md`와 같은지 확인
- **완료 조건**:
  - [x] 홈판 위치 근거, 수집 방식·한계, 항목별 표, 벤치마크 블로그, 반영 제안 목록 (수치는 9회차 `tables.md`·`benchmark.md`에서 옮김)
- **커밋**: `docs: Step 6 홈판 노출 글 분석 보고서`

### Step 7. 스타 패션 글 소스 분석 (2026-12-30 추가: '주제 팩' 첫 후보 조사)
- **목표**: 홈판에 뜬 '스타 패션·가격' 글이 글감·정보·사진을 어디서 가져오는지 본문 신호로 센다(구현 제안 전 조사).
- **파일**: `stages/stage08_homefeed/fashion.py`, `tests/test_fashion.py`
- **구현 내용**:
  - 대상: 홈판 블로그 글 중 제목에 연예인 이름이 있고, 글 주제가 패션·미용이거나 제목에 옷·가방 같은 패션 낱말이 있는 글
  - 본문 줄에서 소스 언급(인스타·유튜브·방송·공항/행사·기사·브랜드 공식·쇼핑몰·커뮤니티·협찬), 출처 표기 줄·캡션과 그 대상
  - 링크 종류(인스타·유튜브·뉴스·네이버 쇼핑·제휴·쇼핑몰·블로그), 상품 정보(가격·'제품명:' 정보 줄·품번·할인·품절/배송·추정 표현·제휴 고지)
  - 사진: 수·비율·PNG·묶음·임베드, **파일 이름으로 본 출처**(폰 스크린샷 `IMG_숫자`, 붙여넣기 `image.png`, 영문 설명 이름 등, 추정)
  - 블로그별: 이웃·피드메이커·메이트·하루 글 수·최근 30개 중 패션 제목 비율·주 발행 시간대
  - 본문 원문은 저장하지 않는다(출처 줄 앞 30자만). 사진 파일은 받지 않는다
- **검증**: `python -m pytest stages/stage08_homefeed -q` + `python stages/stage08_homefeed/fashion.py --data-dir <data>/homefeed` → `fashion.json`·`fashion.md`
- **완료 조건**:
  - [x] 가짜 글 HTML로 소스 언급·출처 줄·캡션·가격·정보 줄·링크 종류·사진 파일 종류 판정 확인
  - [x] 실데이터로 fashion.json·fashion.md 생성 (홈판 스타 패션 36글·14블로그)
  - 주제별 보기(연예 주제) 글은 같은 조건으로 골라도 근황·연애 예능 글이 대부분이라 비교군에서 뺐다
- **커밋**: `feat(stage08): Step 7 스타 패션 글 소스 분석`

### Step 8. 스타 패션 소스 보고서
- **목표**: `docs/research/STAR_FASHION_SOURCES.md` — 홈판 스타 패션 글의 블로그·글 모양·상품 정보·소스(출처·사진·링크) 통계, 소스별 자동 수집·약관 판단, 선정 점수·사진 정책·정확성 확인, 추천 수집 전략과 하지 말 것/열린 질문 (제안만)
- **파일**: `docs/research/STAR_FASHION_SOURCES.md`, `docs/research/README.md`(목록 한 줄), `stages/stage08_homefeed/fashion.py`(임베드 종류를 임베드 요소 안에서만 세도록 수정)
- **검증**: `python -m pytest -q`(전체) + 보고서 수치가 `fashion.md`와 같은지 확인
- **완료 조건**:
  - [x] 수치는 `data/homefeed/fashion.md`(36글)에서 옮김. 웹 확인은 출처 확인용 검색 7번만(공개 페이지)
  - [x] 사진 경계(복제·기사 사진 금지)와 현재 Stage 6 정책의 차이를 열린 질문으로 남김
  - 발견: 홈판 원자료 1,530글의 임베드(`se-oembed`)는 판별한 140개가 전부 유튜브, 인스타 임베드 0개 → 네이버 에디터의 인스타 임베드 지원은 미확인
- **커밋**: `docs: Step 8 스타 패션 글 소스 조사 보고서`

### Step 9. 제품 찾기 3경로 실험 (2026-12-30 추가: 사용자 요청 "패션 기사 여러 개 → 3경로 정확도 체크")
- **목표**: 연예 패션 기사에서 '누가 무엇을 입었나' 사례를 뽑고, 그 제품(브랜드)을 ① 기사 본문 ② 네이버 쇼핑 `{인물} 착용` ③ 블로그 검색 상위 글(2곳 일치) 세 경로로 찾아 응답률·정확도를 비교한다.
- **파일**: `stages/stage08_homefeed/fashion_paths.py`, `tests/test_fashion_paths.py`
- **구현 내용**:
  - 네이버 검색은 일반 HTTP를 403·418로 막아서, 뉴스·쇼핑·블로그 검색 화면은 ego-browser로 천천히 연다(쪽마다 2~3초). 블로그 본문은 m.blog.naver.com HTTP(1.5초 간격, 텍스트만)
  - 추출·판단은 Haiku(`claude -p`): 기사 → 사례(인물·아이템·기사에 적힌 브랜드만), 쇼핑 결과 → 같은 상품 여부, 블로그 글 → 글마다 주장한 브랜드('비슷한 제품'은 제외)
  - 기준 답: 서로 다른 경로 2개 이상이 같은 브랜드 → 자동. 1경로뿐이면 사람 판정(`verdicts.json`)
  - 브랜드 비교는 영문·한글 표기 둘 다로(`바잘(VARZAR)` = `VARZAR` = `바잘`)
- **검증**: `python -m pytest stages/stage08_homefeed -q` + `python stages/stage08_homefeed/fashion_paths.py run --out data/fashion_paths/2026-12-30` → `score.json`·`score.md`
- **완료 조건**:
  - [x] 가짜 사례로 브랜드 정규화·블로그 2곳 일치·경로별 정확도 계산 확인
  - [x] 실데이터 실험: 패션 기사 26개 → 사례 35개. 기사 답 2(실제 5)·정확 100%, 쇼핑 답 1·정확 0%, 블로그 2곳 일치 답 7·정확 71% (사람 판정 `verdicts.json`, 결과는 보고서 §11)
  - 함정 1: 언론사 페이지의 브라우저 **알림 허용 창**이 뜨면 ego 작업 공간이 사용자에게 넘어가 이후 요청이 모두 실패 → 페이지 열기 전에 알림·위치 권한을 '거부'로 두고, 그래도 뜨면 즉시 멈춤
  - 함정 2: 블로그 '2곳 일치'가 같은 사람의 **다른 날 옷**이나 **같은 업체의 블로그 2개**를 맞다고 셀 수 있다 → 날짜·장면 대조 필요(사람 판정에서 `-`)
  - 함정 3: Haiku 기사 추출이 실행마다 달랐다(타미힐피거 3건을 1차엔 뽑고 2차엔 놓침)
- **커밋**: `feat(stage08): Step 9 제품 찾기 3경로 실험`

### Step 10. 연예인 패션 블로그 목록 (2026-12-30 추가: 사용자 요청 "홈판에 잘 노출되는 연예인 패션 블로그 리스트업, 패션 비율·사진 품질·발행 수로 점수")
- **목표**: 패션 글로 주제를 정할 때 매일 읽을 '연예인 패션 블로그' 목록을 만든다. 후보를 넓게 모아 점수를 매기고, 몇 곳이 적당한지 정한다.
- **파일**: `stages/stage08_homefeed/fashion_blogs.py`, `tests/test_fashion_blogs.py`, `stages/stage08_homefeed/fashion_blogs.yaml`(목록), `docs/research/FASHION_BLOGS.md`(보고서)
- **구현 내용**:
  - 후보: 사용자가 준 2곳 + 홈판 수집 데이터의 블로그 720곳 + 3경로 실험의 블로그 검색에 걸린 글쓴이 226곳 = 948곳
  - 블로그 정보·최근 30글 목록은 공개 API(1.5초 간격). 패션 글이 30% 이상인 249곳은 Haiku가 제목 30개를 '연예인 패션 / 일반 패션 / 그 밖'으로 판정
  - A~C 등급 224곳은 최근 연예인 패션 글 3개 HTML로 사진(글당 장수·원본 가로 크기·폰 캡처 이름 비율)과 제품 정보(가격·'브랜드 :' 정보 줄)를 본다. 사진 파일은 받지 않는다
  - 점수 100 = 연예인 패션 비율 30 + 발행량 15 + 사진 20 + 제품 정보 20 + 홈판(홈판 스타 패션 글 8·피드메이커 3·구독자 4) 15. 업체 블로그(안경점·쇼핑몰·홍보)는 제외
- **검증**: `python -m pytest stages/stage08_homefeed -q` + `python stages/stage08_homefeed/fashion_blogs.py --data-root <issue_blog> --out data/fashion_blogs/2026-12-30`
- **완료 조건**:
  - [x] 가짜 데이터로 아이디 추출·패션 비율·LLM 판정 반영·사진/제품 정보 품질·점수 계산 확인 (10개)
  - [x] 실데이터: 948곳 → 등급 A 13·B 18·C 193. 상위 30곳 + 사용자 2곳을 `fashion_blogs.yaml`로
  - 함정 1: 낱말 규칙만으로는 사용자가 준 블로그(30글 모두 연예인 패션)를 3%로 셌다 — 드레스 등 낱말 누락, 목록에 없는 연예인 이름 → 카테고리 이름 + Haiku 제목 판정으로 보완
  - 함정 2: 실험에서 같은 착장을 맞힌 블로그들은 점수 순위가 1위~212위로 흩어져 있다 → 목록 30곳만으로 '3곳 일치'는 어렵다. 목록은 글감 찾기용, 일치 확인은 블로그 검색으로
- **커밋**: `feat(stage08): Step 10 연예인 패션 블로그 목록`

### Step 11. F2 사실 확인 두 방식 비교 (2026-12-30 추가: 구현 세션 경유 사용자 요청 "1번만으로 충분한지 1,2번을 다 거쳐야하는지")
- **목표**: 패션 글감 F2를 ① 블로그끼리 맞춰 보기만 / ①+② 네이버 쇼핑 가격 확인으로 같은 후보에 해 보고 시간·결과를 비교한다.
- **파일**: `stages/stage08_homefeed/fashion_f2.py`, `tests/test_fashion_f2.py`, 결과는 `docs/research/FASHION_BLOGS.md` §8
- **구현 내용**: 목록 30곳 48시간 글 → Haiku 제목 판정(인물·아이템·장면) → 묶음 → 후보 18(정보형 9·장면형 9). 1번: 목록 글 + 블로그 검색(ego) 상위 5 → 본문 텍스트(HTTP) → Haiku가 글마다 장면·브랜드·가격 → 운영자당 1곳으로 세어 판정. 2번: 정보형 중 브랜드 확인된 것만 쇼핑 검색(ego) → Haiku가 같은 제품·정가·최저가·품절. 단계마다 초·LLM 호출·비용 기록
- **검증**: `python -m pytest stages/stage08_homefeed -q` + `python stages/stage08_homefeed/fashion_f2.py run --out data/fashion_f2/2026-12-30`
- **완료 조건**:
  - [x] 가짜 데이터로 48시간 거르기·묶기·후보 고르기·가격 읽기·판정(같은 운영자 1곳)·검색어 만들기 확인
  - [x] 실데이터: 1번 약 9분·$0.07 (브랜드 확인 정보형 7/9, 엇갈림 0), 2번 약 1.2분·$0.013 (같은 제품 3·못 찾음 4·1번 오류 0, 찾은 3개 모두 가격 5% 넘게 다름)
  - 함정 1: LLM이 글 표시를 'B1 (아이디'처럼 돌려줘서 같은 글을 두 곳으로 셌다 → 아이디를 다시 뽑고 URL 중복 제거
  - 함정 2: 제목에서 뽑은 장면이 틀리면(효민 가방 '가요대전') 장면 불일치로 떨어졌다 → 글들이 가장 많이 말하는 장면을 기준으로
  - 함정 3: 쇼핑 검색어에 품번 괄호가 들어가 결과 0 → 괄호 빼기. 쇼핑 '정가'는 판매처마다 달라 공식몰·백화점 것만 믿을 만함
  - 발견: 블로그끼리 맞아도 장면이 옛날(2024년 AAA)인 후보가 섞임 → 1번에 장면 날짜 확인 필요
- **커밋**: `feat(stage08): Step 11 F2 사실 확인 두 방식 비교`

### Step 12. 연예인 패션 글 홈판·검색 분석 (2026-12-31 추가: 사용자 요청 "연예인 패션 블로그·인기글 수집 분석", "홈판/검색 나눠서 진행")
- **목표**: 홈판(A)에 실제로 뜬 연예인 패션 글과 검색(B)에 걸리는 연예인 패션 글을 따로 모아, 블로그 운영·제목·썸네일·사진·본문·꾸밈·링크·신선도를 비교하고 우리 글과 견준다. 규칙은 제안만 한다.
- **파일**: `stages/stage08_homefeed/fashion_search.py`(B 수집), `fashion_home.py`(A 비교군), `fashion_analyze.py`(공통 지표·LLM 판정), `fashion_report.py`(표), `fashion_own.py`(우리 글), `docs/research/FASHION_SEARCH_ANALYSIS.md`·`FASHION_HOMEFEED_ANALYSIS.md`·`FASHION_AB_COMPARE.md`
- **구현 내용**:
  - B: Haiku가 뽑은 연예인 120명 × 패션 낱말 + 행사 검색어 752개 → 검색 결과 22,551개 → 지난번 948곳 뺀 최근 2주 블로그 2,215곳 → 패션 20% 이상·업체 아님 1,442곳 → 종류별 최대 250곳(피드메이커 43·메이트 5·인플루언서 90·일반 250) → 글 896편
  - A: 익명 홈판 30분 간격 19회차(14:35~23:32) → 블로그 글 707편, 연예인 패션 34편(24곳) + 같은 블로그 안 뜬 글 68편
  - 지표: SE ONE 파서 + 사진 비율·사진 사이 글·견해 문장·가격/브랜드 줄·꾸밈·링크·위험 신호. 제목 분해·견해 비율·썸네일 판정은 Haiku, 썸네일 90장은 Opus로 검산(일치 89%·83%). 모든 글에 `recheck=True`·잰 시각·그때 반응
- **검증**: `python -m pytest stages/stage08_homefeed -q` + `python stages/stage08_homefeed/fashion_report.py search|home|own`
- **완료 조건**:
  - [x] B 표: 블로그 388곳·글 896편, 순위별·종류별·구간별 비교 (`data/fashion_search/report.md`)
  - [x] A 표: 19회차, 뜬 글 34 vs 안 뜬 글 68, 노출 지연·지속·경로 (`data/homefeed_1231/report.md`)
  - [x] 우리 글 11편 비교 + 보고서 3개 + 규칙 제안(규칙 파일은 안 고침)
  - 함정 1: 검색 `start=31`이 2쪽을 안 줘서 30위까지만 봤다 → 검색어 수와 주제별 보기(패션·미용)로 넓힘
  - 함정 2: 지난번 948곳을 빼니 메이트 5곳·피드메이커 43곳뿐 → 250곳씩 못 맞추고 있는 만큼만
  - 함정 3: og:image 주소는 w2만 줘서 썸네일 판정이 안 됐다 → mblogthumb-phinf 주소 + `type=w400`
  - 발견: 익명 홈판 블로그 글의 94%가 피드메이커 글. 우리 3계정 글은 이틀 동안 홈판에 안 보였다
- **커밋**: `feat(stage08): Step 12 연예인 패션 글 홈판·검색 분석`
