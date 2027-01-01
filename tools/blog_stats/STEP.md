# 블로그 통계 대시보드 — STEP

> 내 블로그 5곳(연예 2 · 패션 3)의 네이버 통계를 모아, 방문자·조회수·공감·유입경로를 한 화면으로 본다.
> 발행 파이프라인과는 따로 도는 도구다. 발행 코드는 건드리지 않는다.

## 통계를 가져오는 곳 (2026-12-31 확인)

계정마다 ego lite 프로필(`publish_accounts.yaml`의 `ego_profile`)에 네이버 로그인이 돼 있다.
그 프로필로 `https://blog.stat.naver.com/blog/daily/daily/cv?blogId=<id>`를 열고, 같은 사이트의 JSON을 읽는다.

| 무엇 | 주소 (`?timeDimension=DATE&startDate=YYYY-MM-DD`) | 쓰는 값 |
|---|---|---|
| 방문자수 | `/api/blog/visit/uv` | 그날부터 15일 전까지 날짜별 `total` |
| 조회수·유입경로·검색어·그날 공감 | `/api/blog/daily/cv` (`&exclude=`) | `dashboard`(dailyCv·dailyLike·dailyComment·dailyRelationDelta), `rankCv`, `refererTotal`, `refererDetail` |
| 글별 공감 | `/api/blog/rank/like` | `rankLike` (글 제목·주소·공감 수) |
| 이웃 증감 | `/api/blog/user/relationDelta` | 그날부터 15일 전까지 `add`(새 이웃)·`friend`(서로이웃)·`delete`(끊김). dashboard의 `dailyRelationDelta`는 순증감이라 −로 보여서 이것으로 바꿈 (2026-12-31) |

- **기준은 어제까지** (2026-12-31 사용자: 오늘 말고 전날 기준). 오늘은 숫자가 아직 쌓이는 중이고 방문자수도 안 와서 받지 않는다.
- 지난 날짜는 `data/blog_stats/<블로그>/<날짜>.json`에 모아 두고 다시 안 받는다. 어제 것은 늘 새로 받는다(다음 날 아침까지 숫자가 조금 바뀔 수 있음).
- 발행 회차가 도는 중(`data/run_once.lock`, `data/run_once_fashion.lock`)이면 같은 프로필을 건드리지 않으려고 받지 않고 종료 코드 3.
- 방문자 합계는 날짜별 방문자수를 더한 값이다(같은 사람이 이틀 오면 2로 셈). 네이버 통계 화면도 날짜별로 이렇게 보여 준다.

---

### Step 1. 계정별 통계 받아 모으기

- **목표**: 명령 하나로 5개 블로그의 최근 N일 통계를 받아 날짜별 파일로 쌓는다.
- **파일**: `tools/blog_stats/fetch_stats.mjs`, `tools/blog_stats/report.py`(수집 부분), `tools/blog_stats/test_report.py`
- **구현 내용**:
  - `fetch_stats.mjs`: JOB(프로필·블로그·날짜 목록)을 받아 위 3가지 주소를 읽고 결과 JSON을 파일로 쓴다. 로그인이 풀려 있으면 `login_required`.
  - `report.py collect`: 계정마다 받을 날짜를 정하고(어제부터 N일 중 캐시에 없는 날 + 어제) ego-browser로 위 스크립트를 돌려 날짜 파일로 나눠 저장.
  - 네이버 응답(열 이름 + 열별 배열)을 행 목록으로 바꾸는 함수와 날짜 고르기 함수는 테스트로 지킨다.
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 `python -X utf8 tools/blog_stats/report.py --days 7`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 5개 블로그 모두 `data/blog_stats/<블로그>/` 아래 날짜 파일이 생김
- **커밋**: `feat(blog_stats): Step 1 블로그 5곳 통계 받아 모으기`

### Step 2. 대시보드와 보고 요약 만들기

- **목표**: 모은 통계로 기간(어제·최근 7일·최근 30일, 모두 어제까지)별 대시보드 HTML과 채팅용 요약을 만든다.
- **파일**: `tools/blog_stats/report.py`(집계·화면), `tools/blog_stats/test_report.py`
- **구현 내용**:
  - 기간 합계: 총 방문자·조회수·공감, 블로그별 방문자와 비율(연예/패션 묶음 합계 포함)
  - 글 순위: 조회수 높은 순, 공감 많은 순 (5개 블로그를 합쳐서, 어느 블로그 글인지 표시)
  - 유입경로(네이버 통합검색·홈판·블로그 등) 합계와 비율, 많이 들어온 검색어
  - 날짜별 방문자 흐름(블로그별)
  - `out/blog_stats/dashboard.html` 한 파일(외부 파일 없이 열림), 터미널에는 어제·7일 요약을 글로 출력
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 `python -X utf8 tools/blog_stats/report.py --offline`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 대시보드를 열어 기간 버튼을 바꾸면 숫자·순위가 바뀜 (2026-12-31 브라우저로 확인)
- **커밋**: `feat(blog_stats): Step 2 대시보드와 보고 요약`
- 메모: 네이버가 지웠거나 비공개로 돌린 글은 제목을 비워 준다 → 조회수·공감 순위에서 뺀다(2026-12-31 사용자: 삭제된 글은 넣지 말 것). 방문자·조회수 합계는 네이버 숫자 그대로. 검색어가 빈 줄은 네이버가 안 알려 준 검색어.

### Step 3. 별명 대신 블로그 이름으로 보여 주기

- **목표**: 보고·대시보드에서 계정 별명(issuekok·test1…) 대신 실제 블로그 이름(이슈콕·컷라인…)을 쓴다. 지운 글은 순위에서 뺀다.
- **파일**: `tools/blog_stats/report.py`, `tools/blog_stats/dashboard.html`, `tools/blog_stats/test_report.py`
- **구현 내용**:
  - 블로그 공개 RSS(`https://rss.blog.naver.com/<아이디>.xml`)의 첫 `<title>`을 블로그 이름으로 읽어 `data/blog_stats/blog_names.json`에 둔다. 못 읽으면 전에 받은 이름, 그것도 없으면 별명.
  - 제목이 비어 오는 글(지웠거나 비공개)은 조회수·공감 순위에서 뺀다.
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 `python -X utf8 tools/blog_stats/report.py`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 대시보드에 이슈콕·컷라인·사복사복·핏덕·룩찾으로 나옴, 제목 없는 글이 순위에 없음
- **커밋**: `feat(blog_stats): Step 3 블로그 이름으로 보여 주기, 지운 글은 순위에서 빼기`

---

## 글 쓸 근거 분석 (2026-12-31 사용자: 홈판·통합검색으로 들어온 글이 어떤 글인지, 어떤 검색어로 들어왔는지)

글별 유입은 `/api/blog/article/referer/total?timeDimension=DATE&startDate=<날짜>&contentId=<글번호>&exclude=articleInfo,dashboard,summary`
에서 날짜별로 온다 (`refererTotal` = 유입경로, `refererDetail` = 검색어). 월·주 단위는 비어서 오므로 날짜별로 받는다.

### Step 4. 글별 유입경로·검색어 받아 모으기

- **목표**: 날마다 조회가 있었던 글마다 어디서 들어왔는지와 검색어를 받아 날짜 파일에 같이 둔다.
- **파일**: `tools/blog_stats/fetch_stats.mjs`, `tools/blog_stats/report.py`, `tools/blog_stats/test_report.py`
- **구현 내용**:
  - 그날 글 조회 순위에 나온 글마다 위 주소를 읽어 `days[날짜].posts[글번호]`에 담는다. 순위는 `daily/cv`의 `rankCv`가 상위 6편뿐이라 `/api/blog/rank/cvContent`(더 많이 줌)로 받는다 (`v: 3`).
  - 날짜 파일에 `post_refs: {글번호: {referers, queries}}`와 `v: 2`를 넣는다. `v`가 2보다 낮은 지난 파일은 한 번 다시 받는다.
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 `python -X utf8 tools/blog_stats/report.py`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 날짜 파일에 `post_refs`가 들어 있음 (이슈콕 12-30 서인영 글: 통합검색 + "서인영 재혼식 현장 공개")
- **커밋**: `feat(blog_stats): Step 4 글별 유입경로·검색어 받아 모으기`

### Step 5. 홈판·검색으로 들어온 글 분석

- **목표**: 기간 안 글마다 유입을 홈판·통합검색·블로그검색·블로그 안·다른 곳으로 나누고, 우리 발행 기록과 이어 붙여 글 특징을 본다.
- **파일**: `tools/blog_stats/analyze.py`, `tools/blog_stats/report.py`, `tools/blog_stats/test_analyze.py`
- **구현 내용**:
  - 유입 묶기: `네이버 메인_*`(홈판·건강판 등 메인 판) = 홈판, `네이버 통합검색_*` = 통합검색, `네이버 블로그검색_*` = 블로그검색, `네이버 블로그_*` = 블로그 안, 그 밖 = 다른 곳.
  - 발행 기록(`out/<주제>/<날짜>/publish/<계정>.json`의 `post_url`)으로 글을 찾아 제목 타입(T1~T8, 초안의 `title_candidates`), 태그, 글자 수, 사진 수, 소제목 수, 발행 시각, 분위기를 붙인다. 못 찾은 글은 제목만으로 본다.
  - 제목 모양: 길이, `..` 리액션으로 시작, `?`로 끝남, 숫자 들어감.
  - 홈판: 홈판 조회가 있는 글 순위 + 홈판 글과 나머지 글의 평균 비교.
  - 검색: 검색 조회가 있는 글 순위 + 글마다 검색어, 검색어 단어가 제목·태그에 있는지, 검색어 단어 수, 자주 나온 검색 단어.
  - 검색어 비율은 조회수 기준과 검색어 종류 기준을 같이 낸다 (12-30 서인영 글 하나가 검색 조회의 95%라 조회수 기준만 보면 그 글에 끌려감).
- **검증**: `python -m pytest tools/blog_stats -q`
- **완료 조건**:
  - [x] 테스트 통과
- **커밋**: `feat(blog_stats): Step 5 홈판·검색으로 들어온 글 분석`

### Step 6. 대시보드를 탭으로 나누기

- **목표**: 대시보드를 `전체 요약` · `홈판 유입` · `검색 유입` 탭으로 나눈다. 기간 버튼은 모든 탭에 같이 적용.
- **파일**: `tools/blog_stats/dashboard.html`, `tools/blog_stats/report.py`
- **검증**: `python -X utf8 tools/blog_stats/report.py --offline` 후 브라우저로 탭·기간 바꿔 보기
- **구현 내용**:
  - 홈판 탭: 유입 갈래 막대, 홈판 글 vs 나머지 글 비교표(제목 길이·`..`·`?`·숫자·본문·사진·소제목·태그·제목 타입·분위기·발행 시각) + 한눈에 요약, 홈판 글 목록
  - 검색 탭: 검색 조회·검색어 종류·검색 단어가 제목에 있던 비율, 많이 검색된 단어, 제목·태그에 없던 검색 단어, 검색어 단어 수, 글마다 검색어(단어별 제목/태그/없음 표시)
  - "우리가 자동 발행한 글만 보기"(처음엔 켜짐): 컷라인의 예전 맛집 글 같은 손으로 쓴 글이 검색 단어를 흐려서 (2026-12-31)
  - 지운 글로 들어온 조회는 순위에서 빼고 몇 회였는지만 따로 적는다 (30일 홈판 조회 대부분이 지운 글이었음)
- **완료 조건**:
  - [x] 탭 3개가 바뀌고, 기간을 바꾸면 홈판·검색 탭 숫자도 바뀜 (2026-12-31 브라우저로 확인)
- **커밋**: `feat(blog_stats): Step 6 대시보드 탭(전체·홈판·검색)`

### Step 7. 이웃 증감을 새 이웃·서로이웃·끊김으로 나누기

- **목표**: "이웃 늘어난 수 −15"처럼 순증감이 −로 보이던 것을 새 이웃·서로이웃·끊김으로 나눠 보여 준다 (2026-12-31 사용자).
- **파일**: `tools/blog_stats/fetch_stats.mjs`, `tools/blog_stats/report.py`, `tools/blog_stats/dashboard.html`, `tools/blog_stats/test_report.py`
- **구현 내용**: `/api/blog/user/relationDelta`(15일씩)를 uv와 같이 받아 날짜 파일에 `nb_add`·`nb_friend`·`nb_delete`로 둔다 (`v: 4`). 카드는 "늘어난 이웃 = 새 이웃 + 서로이웃", 아래에 끊김을 따로.
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 `python -X utf8 tools/blog_stats/report.py`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 컷라인 12-30이 새 이웃 0 · 서로이웃 2 · 끊김 6으로 나옴
- **커밋**: `fix(blog_stats): Step 7 이웃 증감을 새 이웃·서로이웃·끊김으로 나누기`

### Step 8. 블로그별 발행 글 한눈에 보기

- **목표**: 블로그(아이디)마다 우리가 발행한 글을 한 화면에서 본다 (2026-12-31 사용자).
- **파일**: `tools/blog_stats/analyze.py`, `tools/blog_stats/report.py`, `tools/blog_stats/dashboard.html`, `tools/blog_stats/test_analyze.py`
- **구현 내용**:
  - 발행 기록(`out/<주제>/<날짜>/publish/<계정>.json`, 상태 published) 전부를 블로그별로 모은다. 글 주소가 기록 안 된 글도 "주소 기록 없음"으로 넣는다.
  - 글마다 제목(링크)·발행 시각·제목 타입·태그와, 고른 기간의 조회·공감·홈판·검색 조회를 붙인다.
  - 대시보드 `발행 글` 탭: 블로그 고르기(전체/블로그별), 블로그마다 발행 편수·조회 합계, 최근 발행 순 표.
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 대시보드에서 블로그를 바꿔 보기
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 5개 블로그 모두 발행 글이 나오고, 기간을 바꾸면 조회·공감이 바뀜
- **커밋**: `feat(blog_stats): Step 8 블로그별 발행 글 한눈에 보기`

### Step 9. 오늘 발행한 글은 0 대신 "아직 안 셈"으로

- **목표**: 오늘 발행한 글이 발행 글 탭에서 조회 0으로 보여 안 읽힌 글처럼 보이던 것을 고친다 (2026-12-31 사용자: 장도연 글이 모바일에선 6읽음인데 0).
- **까닭**: 통계는 어제까지만 센다(Step 1 결정). 오늘 07:40에 올린 글은 아직 숫자가 없다.
- **파일**: `tools/blog_stats/dashboard.html`, `tools/blog_stats/report.py`(만든 날짜 `today`를 넘김)
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 발행 글 탭에서 오늘 글 칸 보기
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 오늘 글은 "오늘 발행이라 아직 안 셈"으로 나오고, 블로그 합계 옆에 "오늘 발행 N편은 내일 셈"이 붙음
- **커밋**: `fix(blog_stats): Step 9 오늘 발행한 글은 0 대신 아직 안 셈으로`

### Step 11. 다시 어제 기준으로만 (Step 9·10 되돌림)

- **목표**: 모든 숫자와 발행 글 목록을 어제까지로 맞춘다 (2026-12-31 사용자: "어제 기준으로만 하는게 맞겠다"). 오늘 발행한 글은 목록에서 빼고 다음 날 나온다.
- **파일**: `tools/blog_stats/fetch_stats.mjs`, `tools/blog_stats/report.py`, `tools/blog_stats/analyze.py`, `tools/blog_stats/dashboard.html`, 테스트 2개
- **구현 내용**: Step 10(커밋 `ffb50b7`, 발행 글마다 돌린 시점까지 누적 조회·공감 칸)을 되돌리고, Step 9의 "오늘 발행이라 아직 안 셈" 표시 대신 발행 글 목록을 기간 끝(어제)까지 발행한 글로 한정. 날짜 파일만 읽는 고침(`YYYY-MM-DD.json`)은 남긴다. 받아 둔 `live.json`은 지움.
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 발행 글 탭에 12-31 글이 없는지 보기
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 발행 글 탭에 오늘(12-31) 글이 없고, "지금까지" 칸이 없음
- **커밋**: `fix(blog_stats): Step 11 다시 어제 기준으로만 (지금까지 칸 되돌림)`

### Step 12. 오늘 현황 대시보드 (원할 때 보기)

- **목표**: 어제 최종본(`dashboard.html`, 매일 아침 자동)과 따로, 보고 싶을 때 그 시각까지 쌓인 오늘 숫자로 `out/blog_stats/today.html`을 만든다 (2026-12-31 사용자).
- **파일**: `tools/blog_stats/report.py`(`--today`), `tools/blog_stats/dashboard.html`, `tools/blog_stats/test_report.py`
- **구현 내용**:
  - `--today`: 블로그마다 오늘 하루치(조회·공감·유입·검색어·글별 유입·이웃)를 받아 `data/blog_stats/<블로그>/today.json`에 덮어쓴다(날짜 파일·캐시와 섞지 않음, 다른 날 받은 것은 버림).
  - 오늘 방문자수는 네이버가 다음 날 주므로 오늘 현황은 **조회수 기준**(블로그별 비율·주제별도 조회수). 방문자 카드는 "-"와 "네이버가 내일 알려 줘요".
  - 기간 버튼은 "오늘 HH:MM 기준" 하나. 30일 흐름 그래프는 어제까지 그대로. 발행 글 탭은 오늘까지 발행한 글 + 오늘 몫 숫자.
  - 화면이 처음 고르는 기간을 데이터의 첫 기간으로 (오늘 현황엔 "yesterday"가 없어서 비어 보였음).
- **검증**: `python -m pytest tools/blog_stats -q` 그리고 `python -X utf8 tools/blog_stats/report.py --today`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] today.html이 열리고 탭 4개가 오늘 숫자로 나옴 (12-31 12:39 기준 조회 245회)
- **커밋**: `feat(blog_stats): Step 12 오늘 현황 대시보드 (--today)`

### Step 13. 루틴 2개 (아침 어제 최종본 · 원할 때 오늘 현황)

- **목표**: 어제 최종본은 매일 아침 자동으로, 오늘 현황은 보고 싶을 때 돌린다 (2026-12-31 사용자).
- **파일**: `tools/blog_stats/report.py`(`--wait-lock`), `docs/routines/blog_report.md`, `docs/routines/blog_today.md`, `AGENTS.md`
- **구현 내용**:
  - `--wait-lock 분`: 발행 회차 잠금 파일이 있으면 1분마다 보며 그만큼 기다렸다가 받는다(아직 있으면 종료 코드 3). 아침 08:00 전후로 패션·연예 회차가 돌 수 있어서.
  - 루틴 `blog-stats-morning`(매일 08:00, `report.py --wait-lock 90`)과 `blog-stats-today`(예약 없음, "지금 실행"으로 돌림, `report.py --today --wait-lock 30`). 지시문 원본은 `docs/routines/`.
- **검증**: `python -m pytest tools/blog_stats -q`, `python -X utf8 tools/blog_stats/report.py --help`, 예약 작업 목록에 두 루틴이 있는지
- **완료 조건**:
  - [x] 테스트 통과, `--wait-lock` 도움말 나옴
  - [x] 루틴 2개 등록됨 (아침 것은 다음 실행 2027-01-01 08:00대)
- **커밋**: `feat(blog_stats): Step 13 아침 자동 보고·오늘 현황 루틴`

### Step 14. 오늘 현황에서 오늘 발행한 글만 보기

- **목표**: 오늘 현황의 발행 글 탭에서 오늘 올린 글만 골라 본다 (2027-01-01 사용자: "오늘 글들에 대한 대시보드").
- **파일**: `tools/blog_stats/dashboard.html`
- **구현 내용**: 오늘 현황(`mode: today`)일 때만 발행 글 탭 맨 위에 "오늘 발행한 글 N / 전체 N" 버튼. 기본은 오늘 발행한 글. 블로그별 합계·표·정렬이 모두 그 고른 글로 바뀐다. 어제 최종본에서는 버튼이 안 보인다.
- **검증**: `python -m pytest tools/blog_stats -q`, `report.py --today`로 만든 today.html에서 버튼과 글 수 보기
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 01-01 21:27 기준 오늘 발행 22편(전체 63편)이 나오고 블로그별 합계가 그 22편 기준
- **커밋**: `feat(blog_stats): Step 14 오늘 현황에서 오늘 발행한 글만 보기`
