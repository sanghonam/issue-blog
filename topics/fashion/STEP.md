# 스타 패션 글감 고르기 (F1~F3) — STEP 진행표

> 목적: 패션 블로그 목록 30곳에서 오늘의 연예인 착장 글감을 찾고(F1), 블로그끼리 맞춰 보고 쇼핑 가격을 확인해(F2), 점수를 매겨 정보형·장면형 글감을 고른다(F3).
> 근거: `docs/research/FASHION_BLOGS.md` §5·§8 (F2 비교 시험 `de2420c`). 사진(4)과 글쓰기·발행 연결은 사진 방식이 정해진 뒤에 한다.
> 경계: 패션 코드는 `topics/fashion/`에만 둔다. `stages/`·`common/`·`topics/entertain/`은 고치지 않는다(읽어 쓰기만). 사진 파일은 받지 않는다. 사람 확인 단계는 없다.

**F2 확인 규칙 (2026-12-30 사용자 승인 "ㅇㅇ", 구현 세션 경유)**
- 장면형: 1번(블로그끼리 맞춰 보기)만. 서로 다른 블로그 2곳 이상이 같은 인물·장면 + 장면 날짜가 7일 이내(블로그 글 속 날짜로).
- 정보형: 1번 + 2번(네이버 쇼핑 지금 가격·판매 여부) 항상 둘 다. 1번에서 브랜드가 확인되지 않으면 정보형에서 빼고, 장면형 조건이 되면 장면형으로 돌린다. 쇼핑에 없으면 블로그 가격에 '○월 ○일 기준'을 붙인다.
- 뉴스 검색 없음. 사람 확인 없음.
- 장면 날짜(2026-12-30 추가 결정): 블로그 글 속 날짜로만 확인. 날짜가 있으면 7일 상한.
- 날짜 없는 착장(2026-12-30 확정, Step 6): 정보형은 브랜드가 확인되면(품절이어도, Step 7), 장면형은 첫 글이 48시간 안이면 쓴다. 지난 일을 말하면 뺀다(README §8).

**Stage 1 수집 틀에 끼우지 않은 이유**: 구조 개편 골든 테스트 `tests/refactor/test_topics.py::test_fashion_skeleton`이 "패션 `collect()`는 NotImplementedError"를 확인한다. 골든 테스트는 고치지 않기로 해서, F1~F3은 `topics/fashion/select/run.py --date`로 따로 돈다. 틀에 끼우려면 그 테스트를 바꿔야 한다(승인 필요).

### Step 1. 맞춰 보기 계산 (LLM·네트워크 없는 순수 함수)
- **파일**: `topics/fashion/select/match.py`, `topics/fashion/tests/test_match.py`
- **구현 내용**: 브랜드 정규화·비교(영문·한글), 블로그 일치(운영자당 1곳), 가격 읽기(원), 쇼핑 검색어, 글 표시 → 블로그 아이디, URL 중복 제거, 인물·아이템 묶기, 후보 고르기, F2 판정(장면 7일 조건 포함), 가격 표기('○월 ○일 기준'), F3 점수
- **검증**: `python -m pytest topics/fashion -q`
- **완료 조건**:
  - [x] 가짜 데이터로 F2 판정(같은 운영자 1곳, 옛 장면 탈락, 정보형→장면형 돌리기)과 F3 점수 확인
- **커밋**: `feat(fashion): Step 1 글감 맞춰 보기 계산`

### Step 2. 실행기 (F1 수집 → F2 확인 → F3 고르기)
- **파일**: `topics/fashion/select/prompts.py`, `topics/fashion/select/browser.py`, `topics/fashion/select/run.py`, `topics/fashion/topic.yaml`(블로그 목록·설정), `topics/fashion/tests/test_select_run.py`
- **구현 내용**: 목록 30곳 최근 글(공개 API, 1.5초 간격) → Haiku 제목 판정 → 후보. 1번: 목록 글 + 네이버 블로그 검색(ego-browser) 상위 글 본문(텍스트만) → Haiku. 2번: 쇼핑 검색(ego-browser) → Haiku. LLM은 4개씩 동시에. 단계별 시간·LLM 호출·비용을 `select_report.json`에. 결과 `out/fashion/{date}/select/`
- **검증**: `python -m pytest topics/fashion -q` (가짜 LLM·브라우저로 실행기 한 바퀴) + 전체 `python -m pytest -q`
- **완료 조건**:
  - [x] 가짜 입력으로 F1→F3 한 바퀴, 결과 파일 모양 확인
- **커밋**: `feat(fashion): Step 2 글감 고르기 실행기`

### Step 3. 하루치 실행·보고
- **파일**: `topics/fashion/README.md`(F1~F3 절 추가), 이 `STEP.md`, 실행하며 고친 `select/run.py`·`select/browser.py`·`tests/test_select_run.py`
- **검증**: `python topics/fashion/select/run.py --date <오늘>`
- **완료 조건**:
  - [x] 하루치 결과: 정보형·장면형 글감 수, 걸린 시간·비용 (2026-12-30: 정보형 6·장면형 5 / 고친 뒤 5·4, 9분 $0.11 — README §6)
  - [x] 돌리며 고친 것: 블로그 API Referer(403), LLM이 블로그 아이디로 답할 때 발행일 붙이기, 탈락 사유 순서, 사용자에게 넘어간 브라우저 공간은 되찾지 않기
- **커밋**: `docs(fashion): Step 3 하루치 글감 고르기 결과`

### Step 4. 장면 날짜는 글 속 날짜로만 + 확인 단계 나누기
- **파일**: `select/match.py`, `select/prompts.py`, `select/run.py`, `select/browser.py`, `tests/`, `README.md` §6
- **구현 내용**: LLM이 장면 날짜 근거(`date_basis`)를 적고 '없음'이면 날짜를 버림(날짜 모름 → 탈락). F2 확인을 `f2_checks` 순서·`checks`로 나눠 뉴스 등을 나중에 끼울 수 있게(`retype`). 브라우저 캐시를 후보 번호 대신 주소로 묶음(번호가 바뀌면 다른 후보 결과가 섞이던 버그)
- **검증**: `python -m pytest -q`, `python topics/fashion/select/run.py --date 2026-12-30`
- **완료 조건**:
  - [x] 날짜 근거 없음 → 탈락, 끼운 단계가 m1을 고치면 다시 판정하는 테스트
  - [x] 하루치 다시: 정보형 2·장면형 7, 날짜 모름 5·오래됨 4 (README §6)
- **커밋**: `feat(fashion): Step 4 장면 날짜는 글 속 날짜로만, F2 확인 단계 나누기`

### Step 5. 신선도 기준 재기 (장면 나이·읽는 범위·하루 횟수)
- **파일**: `select/freshness.py`, `tests/test_freshness.py`, `README.md` §7, `topic.yaml`(설정 설명)
- **구현 내용**: 홈판 스타 패션 글 36편의 장면 날짜(글 속 날짜만, Haiku) → 입은 날·올린 날·홈판에서 본 날 분포. 목록 블로그 7일치로 같은 착장이 퍼지는 속도(6·12·24·48시간), 읽는 범위·장면 나이 상한별 글감 수
- **검증**: `python -m pytest topics/fashion -q`, `python topics/fashion/select/freshness.py --date 2026-12-30 --homefeed <data/homefeed>`
- **완료 조건**:
  - [x] 분포·퍼지는 속도·기준별 글감 수 표 (README §7) — 추천: 7일·48시간 유지, 하루 2번
- **커밋**: `feat(fashion): Step 5 신선도 기준 재기`

### Step 6. 날짜 없는 착장 규칙 + 지난 후보에 다시 적용
- **파일**: `select/match.py`(`_judge_scene`·`after_sale_check`·첫 글 시각), `select/prompts.py`(`old_scene`), `select/run.py`(`--candidates`·`--rejudge`, 발행 시각 ISO), `select/browser.py`(절대 경로), `topic.yaml`(`undated`·`runs_per_day`), `tests/`, `README.md` §8
- **검증**: `python -m pytest -q`, `run.py --candidates … [--rejudge]`로 두 묶음
- **완료 조건**:
  - [x] 날짜 없는 정보형은 판매 확인, 장면형은 첫 글 48시간, 지난 일 언급이나 첫 글 7일 넘으면 뺌. 테스트 있음
  - [x] 지난 후보 두 묶음: 살아남 1·2, 오래된 장면은 모두 빠짐 (README §8)
- **커밋**: `feat(fashion): Step 6 날짜 없는 착장 규칙`

### Step 7. 정보형은 품절이어도 쓴다 + 판매 상태를 글쓰기 재료로
- **파일**: `select/run.py`(`shop_price`), `select/match.py`, `topic.yaml`(`info_needs_sale: false`), `tests/`, `README.md` §8
- **검증**: `python -m pytest -q`, 두 묶음 `--rejudge`
- **완료 조건**:
  - [x] 판매 중 / 품절 / 검색 안 됨 별로 가격·상태 문구 테스트
  - [x] 다시 적용: A 정보형 5·장면형 5, B 정보형 8·장면형 3
- **커밋**: `feat(fashion): Step 7 정보형은 품절이어도 쓰기`

### Step 8. 사진 단계 (4단계)
- **파일**: `photos/collect.py`, `photos/review.py`, `photos/run.py`, `tests/test_photos.py`, `select/run.py`(읽은 글 `read` 남김), `select/browser.py`(화면 이미지 주소)
- **구현 내용**: 같은 장면 블로그 글의 본문 사진 + 정보형 쇼핑 상품 이미지 + 모자라면 구글 이미지(연예 `ego/google_images.mjs`). 검수: 크기·비율·같은 사진·이력 → 분류(스타/상품컷/블로거 개인/기타, 착장·AI·글자) → 워터마크(연예 검사, **자르지 않고 버림**) → 같은 장면(연예 `ref_check`) → 같은 원본 → 대표 1:1(연예 `square_main`). 2장 미만이면 글감 바꿈
- **검증**: `python -m pytest -q`
- **완료 조건**:
  - [x] 가짜 이미지·가짜 모델로 빠지는 이유(작은 사진·블로거 개인·AI·워터마크·다른 장면)와 대표 1:1 확인
- **커밋**: `feat(fashion): Step 8 사진 단계`

### Step 9. 사진 시험 (f01·f04·f14)
- **검증**: `python topics/fashion/photos/run.py --date 2026-12-30 --candidates out/fashion/2026-12-30/select_f2set/candidates.json --ids f01,f04,f14`
- **완료 조건**:
  - [x] 글감마다 남은 장수·빠진 이유·분류별 장수 (README §9)
  - [x] 시험에서 나온 구멍 고침: 구석 언론사 로고(`press_mark`), 같은 옷 다른 사람(사람별 묶음), 얼굴 보이는 스타 사진 1장 이상
- **커밋**: `feat(fashion): Step 9 사진 시험과 검수 보강`

### Step 10. 글 규칙 문서 (제목·본문) + 공통 규칙 분리
- **파일**: `topics/COMMON_WRITE_RULES.md`(새로), `write/TITLE_RULES.md`, `write/BODY_RULES.md`, `README.md`
- **구현 내용**: 연예에서 고쳐 온 주제와 상관없는 규칙(맥락·금지 특수문자·낚시·가독성·관점·꾸밈·사진 출처)을 공통 문서로 모으고, 패션 문서는 패션만의 것과 공통과 다른 것만 적는다. 연예 문서는 운영 프롬프트에 그대로 들어가므로 손대지 않는다
- **검증**: `python -m pytest -q` (문서만 바뀌어 기존 테스트가 그대로 통과하는지)
- **완료 조건**:
  - [x] 패션 제목 규칙: 홈판 스타 패션 제목 36개 숫자 근거, 후킹 타입 6개, 금지·점수
  - [x] 패션 본문 규칙: 정보 줄·판매 상태별 쓰는 법·사진 수에 맞춘 길이·`~요` 체
  - [x] 공통 규칙 문서, 패션 두 문서가 그것을 먼저 따른다고 적음
- **커밋**: `docs(fashion): Step 10 글 규칙과 공통 규칙`

### Step 11. 글쓰기 코드 + f01·f04 시험 글
- **파일**: `write/prompt.py`, `write/checks.py`, `write/run.py`, `tests/test_write.py`, `write/BODY_RULES.md`(짧은 글 막기)
- **구현 내용**: 공통·제목·본문 규칙 전문을 프롬프트에 넣고(Opus), 정보 줄은 코드가 재료에서 만든다. 제목 검사·점수(TITLE_RULES §3·§5), 본문 검사(장면형 브랜드·가격, ~습니다, 사진 번호, 길이, 줄 길이). 오류가 있으면 이유를 붙여 최대 2번 다시 쓰게 한다. 초안 .md(사진 출처 포함)와 사진을 넣은 preview.html
- **검증**: `python -m pytest -q`, `python -X utf8 topics/fashion/write/run.py --date 2026-12-30 --candidates out/fashion/2026-12-30/select_f2set/candidates.json --photos out/fashion/2026-12-30/photos/photos.json --ids f01,f04`
- **완료 조건**:
  - [x] LLM 없는 테스트 (정보 줄·제목 검사·본문 검사·다시 쓰기)
  - [x] f01(정보형) 608자·f04(장면형) 498자, 검사 오류 0. 1회차는 265자·160자로 짧아서 규칙·검사를 고침
- **커밋**: `feat(fashion): Step 11 글쓰기와 시험 글`

### Step 12. 2단 사진 잘라 쓰기
- **파일**: `photos/split.py`(새), `photos/review.py`, `tests/test_photos.py`, `README.md`
- **구현 내용**: 분류·워터마크 검사 중 하나라도 2칸으로 본 사진을, 같은 사람 검사 뒤 남은 사진이 4장보다 적을 때만 경계(사이 띠 또는 가장 큰 세로·가로 변화)에서 두 장으로 자르고 다시 분류·워터마크 검사를 한다. 원본은 "2단 사진 → 잘라 씀"으로 남긴다. 3칸 이상은 버린다.
- **검증**: `python -m pytest -q`, `python -X utf8 topics/fashion/photos/run.py --date 2026-12-30 --candidates out/fashion/2026-12-30/select_f2set/candidates.json --ids f04 --out out/fashion/2026-12-30/photos_split`
- **완료 조건**:
  - [x] LLM 없는 테스트 (2단 → 두 장, 한 장짜리는 그대로)
  - [x] f04 실제 2단 사진(전소연 앞·뒷모습)이 두 장으로 잘려 둘 다 통과: 쓸 사진 2장 → 3장
- **시험에서 고친 것**: ① 칸 수를 워터마크 검사만 보면 같은 사진을 한 번은 2칸, 한 번은 1칸으로 봐서 분류 검사에도 `panels`를 물음 ② 자를지는 같은 사람 검사 뒤 남은 수로 정함 (전에는 다른 사람 사진이 빠지기 전이라 4장으로 셈) ③ 뒷모습 반쪽은 원본의 착장 '맞음'·짝 반쪽의 '스타 묶음'을 물려받음 ('다른 착장'·'다른 사람'은 그대로 버림)
- **커밋**: `feat(fashion): Step 12 2단 사진 잘라 쓰기`

### Step 13. 사실 검수 (사진과 재료 대조)
- **파일**: `write/qa.py`(새), `write/run.py`, `tests/test_write.py`, `README.md`
- **구현 내용**: 코드 검사를 통과한 글을 Haiku에 쓴 사진과 같이 보내, 사진마다 찍힌 범위를 적은 뒤 없는 사실·사진과 다른 묘사를 문장으로 고르게 한다. 걸린 문장은 고친 예와 함께 다시 쓰기 이유로 넘긴다. 정보 줄은 검수 본문에서 빼고 재료로 보여 준다. 미리보기 검사 칸에 사실 검수 결과를 적는다.
- **검증**: `python -m pytest -q`, f01·f04 다시 쓰기 (`write/run.py`, f04는 2단 사진을 자른 사진 결과)
- **완료 조건**:
  - [x] LLM 없는 테스트 (사진 파일을 보냄, 정보 줄은 검수 본문에서 뺌, 걸리면 다시 쓰기)
  - [x] 모델 비교: f01 진짜 오류 2건을 Haiku 2건·Sonnet 1건 잡음 → Haiku
  - [x] f01·f04 다시 쓴 글에 사실 검수가 남긴 오류 0 (f01 634자, f04 528자)
- **시험에서 고친 것**: ① 다시 쓰기에 지난 답을 같이 주고 모자란 글자 수를 알려 줌 (처음부터 다시 쓰게 하니 세 번 다 470자 안팎으로 짧았다) ② 재료에 있는 사실은 위 사진에 안 보여도 고르지 않게 함 (f04 '발끝까지' 오탐) ③ 다시 쓰기 2 → 3번 (길이를 채우면 사실 검수에 새로 걸림: '바람 부는', '크리스마스 밤', 귀걸이가 보이는데 '장식을 더하지 않고')
- **커밋**: `feat(fashion): Step 13 사실 검수`

### Step 14. 발행 연결 (한 회차 실행)
- **파일**: `publish/draft.py`(새), `run_once.py`(새), `tests/test_publish.py`, `README.md`
- **구현 내용**: 패션 글을 Stage 7 초안 모양(heading·paragraph·image_slot)으로 바꾸고, 남은 사실 검수 오류는 review B-14 F로 적어 Stage 7이 발행하지 않게 한다. `run_once.py`가 글감 고르기 → 사진(계정 수 + 2개) → 글쓰기·사실 검수 → 초안 → 계정마다 1편 발행(Stage 7 run.py)을 돈다. 최근 dedup_days일에 쓴 인물은 뺀다. 계정은 publish_accounts.yaml의 topic: fashion (커밋 안 함).
- **검증**: `python -m pytest -q`, `python -X utf8 topics/fashion/run_once.py --mode now` (2026-12-30 19:38)
- **완료 조건**:
  - [x] LLM 없는 테스트 (초안 블록·발행 입력 순서·사실 오류면 막음·글감 순서·최근 인물 빼기)
  - [x] 세 블로그 첫 발행: 사복사복 윈터 체크 후드, 핏덕 나연 드레스, 룩찾 전소연 드레스
- **시험에서 드러난 것 (아직 안 고침)**: ① 핏덕은 처음 글쓰기 화면의 '도움말' 창이 발행 버튼을 가려 실패 → 창을 손으로 닫고 다시 발행 (발행 코드 `ego/publish_naver.mjs`가 이 창을 닫지 않음) ② 공효진 글이 사실 검수로 빠지고 여유 글감(차정원)도 사진에서 빠져 룩찾 몫이 없었음 → 전소연 글을 따로 써서 발행. 여유 글감을 늘리고, 빠진 계정에 다음 글을 쓰게 해야 함 ③ 회차 32분 (고르기 4·사진 11·글 10·발행 1편 5~6분, 모두 차례로) ④ PC에서 본문 글자가 스킨 기본색 회색(#666)으로 보임 (모바일은 검정)
- **커밋**: `feat(fashion): Step 14 발행 연결`

### Step 15. 사진 더 모으기 (구글 늘 쓰기 + 워터마크 가장자리 자르기)
- **파일**: `photos/run.py`, `photos/collect.py`, `photos/review.py`, `tests/test_photos.py`, `README.md`
- **구현 내용**: 구글 이미지를 모자랄 때만이 아니라 늘 쓴다(검색어 4~5개, 검색어마다 12개, 탭 3). 워터마크는 가장자리면 잘라 쓰고(연예 I-5d와 같은 흐름, 구석 언론사 로고도 워터마크로 봄) 가운데·잘라도 남음·얼굴 잘림·너무 작아짐이면 버린다.
- **검증**: `python -m pytest -q`, 나연·공효진 키워드 검색 사진 재검수 (2026-12-30)
- **완료 조건**:
  - [x] 가장자리 워터마크 사진이 잘린 사본으로 남는 테스트
  - [x] 나연 35장 → 통과 1장에서 17장 (자르기 18장 중 16장 통과). 공효진은 워터마크가 아니라 장면 사진이 적어 1장 그대로
- **남은 것**: 아래쪽을 1/5 자르면 전신 사진의 발끝이 잘린다. 사진 검색어는 아직 자동 생성(장면 문장 앞부분)이라 시험 때 손으로 쓴 정확한 키워드보다 덜 맞음
- **커밋**: `feat(fashion): Step 15 사진 더 모으기`

### Step 16. 사진 골라 쓰기
- **파일**: `photos/review.py`(4-1 단계, `PICK_SYS`, `pick_plan`), `tests/test_photos.py`, `README.md`
- **구현 내용**: 검수를 통과한 스타 사진을 한 번에 보여 비슷한 사진(같은 자리·구도, 자세·표정만 다름)끼리 묶고, 묶음마다 1장을 글 순서대로 최대 8장. 나머지는 '비슷한 사진 (#n)' / '장수 넘침'으로 뺀다. 대표 사진은 고른 순서를 우선.
- **검증**: `python -m pytest -q`, 나연 통과 17장으로 고르기만 시험 (2026-12-30)
- **완료 조건**:
  - [x] 묶음마다 1장·장수 제한·답이 이상할 때 테스트
  - [x] 나연 17장 → 9묶음 → 8장 ($0.02)
- **시험에서 본 것 (아직 안 고침)**: 자리가 다른 '대기 공간' 사진이 장수 넘침으로 빠지고 레드카펫 사진이 7장 남음. 묶음 설명(자리)이 사진과 안 맞는 것 1개
- **커밋**: `feat(fashion): Step 16 사진 골라 쓰기`

### Step 17. 글 규칙을 홈판 본문 구조에 맞춤 (fashion-writer-v4)
- **파일**: `docs/research/FASHION_BODY_STRUCTURE.md`(새), `write/BODY_RULES.md`, `write/prompt.py`, `write/checks.py`, `write/run.py`, `tests/test_write.py`
- **구현 내용**: 홈판 스타 패션 글 36편의 본문 구조(줄 수·위치)와 글 덩어리 역할(Haiku 표시, $0.21)을 분석. 틀을 도입 → 대표 → 장면 → 소제목 섹션 1~3개([스타 사진 1~2장 + 3~5줄]) → (정보형) 첫 섹션 뒤 정보 섹션 → 짧은 마무리로 바꿈. 사진 없는 블록·끝의 따라 입기 블록 없앰. 길이는 사진 수로(60×n+100~90×n+200자, 60% 미만만 되돌림). 마지막 사진 뒤 250자 넘으면 경고·300자 넘으면 되돌림. 한 줄 15~23자, 문단 2~4줄(최대 5).
- **검증**: `python -m pytest -q`, 나연 사진 8장으로 다시 쓰기 (2026-12-30)
- **완료 조건**:
  - [x] 새 틀 조립·사진 없는 블록·마지막 사진 뒤 길이·대표 사진 재사용 테스트
  - [x] 나연: 사진 사이 49~66자, 마지막 사진 뒤 91자 (전 463자, 홈판 중앙 88자), 오류 0
- **남은 것**: 본문 471자로 목표(580자)보다 짧음(경고만). 정보형 글로는 아직 시험 안 함. 발행 변환(`publish/draft.py`)은 블록 목록을 그대로 써서 바꾸지 않음
- **커밋**: `feat(fashion): Step 17 글 규칙을 홈판 본문 구조에 맞춤`

### Step 18. 말투·꾸밈·글쓴이 목소리를 홈판 글에 맞춤 (fashion-writer-v5)
- **파일**: `docs/research/FASHION_STYLE_ANALYSIS.md`(새), `write/BODY_RULES.md`, `write/prompt.py`, `write/checks.py`, `tests/test_write.py`
- **구현 내용**: 홈판 스타 패션 글 36편의 문단 끝 말투, 굵게·형광펜·색, 사진 사이 줄 수, 문단 종류(사실·묘사·의견·감정·경험·말 걸기, Haiku $0.17)를 분석 (2026-12-30 사용자 "너무 부실해", "조사한거 기반으로 규칙 다시 잡어봐"). 규칙을 바꿈:
  - 문단 끝 섞기(~요 절반, 명사 끝 4분의 1, 사실 ~습니다 15%까지, 가끔 느낌표). ~요 75% 넘으면 되돌림, ~습니다 20% 넘으면 되돌림
  - 사진 밑 4~6줄, 길이 75×n+100~110×n+200자. 사진 5장 넘으면 소제목 2~3개
  - 블록마다 글쓴이 의견·감정 한마디, 도입은 계기, 정보형은 가격 반응 한 번
  - 가벼운 말 걸기 1~2번 허용(공통 규칙과 다름), 공감·댓글·구독·이웃 부탁은 그대로 금지. 물음 3번 넘으면 경고
  - 굵게 2~3곳(제품명·가격 + 핵심 문장), 형광펜은 정보형 제품명 0~1곳만, 이모지 0~2개(절반은 안 씀)
- **검증**: `python -m pytest -q` (520 passed, 2 skipped), 윈터(정보형 9장)·나연(장면형 8장) 다시 쓰기 (2026-12-30)
- **완료 조건**:
  - [x] 문단 끝 말투 판별·~요 비율 되돌림 테스트
  - [x] 윈터: 사진 사이 48~71자, 마지막 사진 뒤 95자, 가격 반응·말 걸기 1번, 오류 0
  - [x] 나연: 사진 사이 53~68자, 문단 끝 ~요 8 / 명사 7 / ~습니다 2, 오류 0
- **남은 것**: 윈터는 문단 끝 ~요 78%로 75% 기준을 정한 뒤 쓴 글이라 지금 기준이면 한 번 되돌림. 두 글 모두 목표 길이보다 짧음(경고만). 가격 빨간 글씨는 발행 코드(`ego/`)에 색 기능이 있어야 함
- **고침 (같은 날)**: 사용자 "이것도 다 요 짜로 끝나는데?" → 문단 끝만 세서 놓친 것. 줄 단위로 세면 홈판 ~요 줄 22%, v5 첫 글 30~36%. ~요 줄 30% 넘으면 되돌리고 26% 넘으면 경고. 다시 쓴 글은 11~12%로 홈판보다 오히려 적고 명사 끝 줄이 많아짐 (`out/.../compare_v5_new.html`)
- **커밋**: `feat(fashion): Step 18 말투·꾸밈·글쓴이 목소리를 홈판 글에 맞춤`
