# 주제별 구조 개편 — 작업 지시서 + 진행표

> **완료·보관 (2026-12-30).** 주제별 구조 개편은 끝나 `stage03-cluster`에 합쳤다(`e6d167e`). 이 문서는 `docs/`에서 `docs/archive/`로 옮긴 기록이다. 지금 구조는 `docs/DESIGN.md` §9, 다른 PC 설정은 `docs/SETUP.md`.

> 설계: `docs/DESIGN.md` §9. 검수 조건: `docs/archive/REFACTOR_ACCEPTANCE.md`(2단계에서 작성).
> 작업 브랜치: `claude/topic-structure-63a3ae` (워크트리). 실제 발행 중인 원래 폴더·`stage03-cluster` 브랜치는 건드리지 않는다.
> 시작 기준 커밋: `2d5b147` (stage03-cluster와 같음). 이 기준에서 전체 테스트 362 passed, 1 skipped.

## 진행 순서
1. 설계 — `docs/DESIGN.md` §9
2. 검수 문서 + 비교 테스트 (구조는 아직 안 바꿈)
3. 구조 옮기기 (반복 방식, 검수 조건 하나씩)
4. 마무리 (SETUP·루틴 문서, 합치는 방법, 보고)

---

### Step 1. 주제별 구조 설계 적기
- **목표**: 공통/주제별 경계, 수집기 결과 모양, 폴더 구성, 설정 읽는 순서, 실행 인자, 계정별 주제를 문서로 정한다.
- **파일**: `docs/DESIGN.md`(§3에 안내 한 줄, §9 추가), `docs/archive/REFACTOR_STEP.md`(이 파일)
- **구현 내용**:
  - §9.3 공통/주제별 경계 표 (파일·함수 단위)
  - §9.4 수집기 입력(`ctx`)·결과(`CollectResult`)·항목 한 건의 필드·타입
  - §9.5 `topics/<주제>/` 폴더 구성 (entertain / fashion 빈 틀 / _dummy 시험용)
  - §9.6 설정 읽는 순서: 공통 기본값 → 주제 기본값 → `settings.yaml` → `topics/<주제>/topic.yaml`
  - §9.7 `run_once.py --topic` (기본 entertain), 단계에는 환경변수 `ISSUE_TOPIC`
  - §9.8 `publish_accounts.yaml`의 `topic` (없으면 entertain)
  - §9.9 옛 경로 별칭 모듈 (기존 테스트를 고치지 않기 위해)
- **검증**: `python -m pytest -q` (코드 변경 없음 → 그대로 통과)
- **완료 조건**:
  - [x] 검증 명령 통과 (362 passed, 1 skipped)
  - [x] 경계 표·수집기 결과 모양·폴더·설정 순서·실행 인자·계정 주제가 §9에 모두 있음
- **커밋**: `docs: 주제별 구조 설계 (DESIGN §9)`

### Step 2. 검수 조건 문서 쓰기
- **목표**: `docs/archive/REFACTOR_ACCEPTANCE.md`에 검수 조건을 번호 매겨 적고, 조건마다 확인할 테스트 이름을 짝짓는다.
- **파일**: `docs/archive/REFACTOR_ACCEPTANCE.md`, `docs/archive/REFACTOR_STEP.md`
- **검증**: `python -m pytest -q` (코드 변경 없음)
- **완료 조건**:
  - [x] 검증 명령 통과
  - [x] 사용자가 정한 12가지(고르기·거르기·프롬프트·조립·발행 입력·사진·설정·CLI·경로·문서 명령·주제 추가·전체 pytest)가 모두 조건(C1~C19)에 들어 있고, 조건마다 테스트 이름이 있음
  - [x] 새 구조에서만 되는 조건(C12-b·C15·C18)은 `topics/`가 생길 때까지 건너뛴다고 적음
- **커밋**: `docs: 구조 개편 검수 조건`

### Step 3. 입력 픽스처 복사 + 골든 파일 만들기
- **목표**: 실제 회차 결과 일부를 가려서 복사하고, 지금 코드로 기대값을 만든다.
- **파일**: `tests/refactor/copy_inputs.py`(입력 복사·가리기), `tests/refactor/harness.py`(골든과 테스트가 같이 쓰는 계산), `tests/refactor/make_golden.py`, `tests/fixtures/refactor/input/…`, `tests/fixtures/refactor/golden/…`
- **검증**: `python -X utf8 tests/refactor/make_golden.py` 를 두 번 돌려 골든이 바뀌지 않음(`git status`로 확인) + 개인 경로·블로그 주소가 픽스처에 없음(`grep`)
- **완료 조건**:
  - [x] 세 번 돌려도 같은 골든 (발행은 계정끼리 동시에 돌아 순서가 바뀔 수 있어 발행 호출만 정렬해 비교)
  - [x] 픽스처에 `C:\Users\<사용자>`, 내 블로그 아이디, 계정 별명, 쿠키·키 없음 (경로는 `<ROOT>`·`<HOME>`, 블로그는 `blog-a`·`blog-b`, 계정은 `acc_a`·`acc_b`)
  - 입력: 원래 폴더 `out/2026-12-29`·`2026-12-30`에서 복사 (720KB). 골든 16개 (약 1.1MB)
- **커밋**: `test: 구조 개편 비교용 입력·골든 파일`

### Step 4. 비교 테스트 쓰기 (지금 코드에서 통과)
- **목표**: C1~C18 테스트를 쓰고, 구조를 바꾸기 전 코드에서 통과하는 것을 확인한다.
- **파일**: `tests/refactor/test_*.py`
- **검증**: `python -m pytest -q`, `python -m pytest tests/refactor -q -rs`
- **완료 조건**:
  - [x] 전체 통과 (419 passed, 10 skipped). 건너뛴 것은 기존 1개 + 새 기능 조건(C12-b·C15·C18) 9개뿐
  - [x] 결과 표의 "구조 개편 전" 칸 채움
  - [x] 코드를 잠깐 바꿔 보면 테스트가 실패하는지 확인 (9가지 중 결과가 실제로 바뀌는 8가지를 잡음). 이때 빠져 있던 `same_draft`·`find_draft`를 추가하고 골든을 다시 만듦(구조 개편 전 코드)
  - 새 기능 테스트가 기대하는 이름은 DESIGN §9.12에 적음
- **커밋**: `test: 구조 개편 비교 테스트`

### Step 5. 골든·비교 계산 지킴이
- **목표**: 반복 중에 기존 테스트·골든·harness가 바뀌면 바로 실패하게 한다.
- **파일**: `tests/refactor/test_guard.py`, `tests/fixtures/refactor/BASELINE`
- **검증**: `python -m pytest -q`
- **완료 조건**:
  - [x] 기존 테스트가 `stage03-cluster`와 같음, 골든·harness가 BASELINE(Step 4 커밋 afff2c5)과 같음
  - [x] 검증 명령 통과
- **커밋**: `test: 골든·기존 테스트 지킴이`

---
## 3단계 — 구조 옮기기 (/loop 반복, 2026-12-30 시작)
> 반복마다: 미충족 조건 하나 → 옮기기·고치기 → 전체 pytest → 통과하면 커밋. 골든·비교·기존 테스트는 고치지 않는다.
> 멈춤: 모든 조건 충족 + 전체 통과 / 반복 20번 초과 / 같은 실패 3번.

### Step 6. (반복 1) 주제 틀 — 설정 겹쳐 읽기·--topic·계정 주제·가짜 주제·패션 빈 틀
- **목표**: `topics/`를 만들고 새 기능 조건(C12-b·C15·C18)을 채운다. `topics/`가 생기면 새 기능 테스트가 돌기 시작하므로 틀 전체를 한 번에.
- **파일**: `common/topic.py`(새), `common/collect.py`(새), `common/config.py`, `settings.yaml`(새), `topics/entertain/{__init__.py,topic.yaml,collect/__init__.py}`, `topics/_dummy/…`, `topics/fashion/{README.md,…}`, `stages/stage01_collect/run.py`, `stages/stage07_publish/{run_once.py,accounts.py}`, `sources.yaml`(지움)
- **구현 내용**:
  - `sources.yaml` → `settings.yaml`(공통: timezone·cluster_window_hours·body_excerpt_chars·llm·publish) + `topics/entertain/topic.yaml`(blogs·posts_per_day·news·scoring). 주석도 함께 옮김
  - `load_config()`: 공통 기본값 → 주제 기본값(`topics/entertain.SETTINGS_DEFAULTS`) → settings.yaml → topic.yaml. 파일을 직접 주면 예전처럼 그 파일 하나
  - Stage 1 실행 틀은 공통, 수집은 `topics/entertain/collect.collect(ctx)`. 받자마자 쓰기(`ctx.write`)로 파일 쓰는 시점도 예전과 같게
  - `run_once.py --topic`(기본 entertain): 자식 단계에 `ISSUE_TOPIC`, 주제별 잠금·출력 위치, 그 주제 계정만
- **검증**: `python -m pytest -q`, `python -m pytest tests/refactor -q -rs`
- **완료 조건**:
  - [x] 전체 430 passed, 1 skipped(원래 있던 것). `tests/refactor` 68 passed, 건너뜀 0
  - [x] `run_once.py --topic nope` → 종료 코드 2, `schedule.py --date today --json` 그대로 동작
  - 바뀐 것(동작 아님): `run.log`의 `[start] … sources=` 경로가 `sources.yaml` → `settings.yaml`. 단계 `--help`의 `--sources` 설명 문구는 C14(도움말 같음) 때문에 그대로 둠 — 지금도 "파일 하나를 직접 줄 때" 뜻으로 맞음
- **커밋**: `refactor: 주제 틀 (topics/, 설정 겹쳐 읽기, run_once --topic)`

### Step 7. (반복 2) 연예 수집 코드 옮기기 — C1
- **목표**: `news.py`·`blogs.py`·`parsers.py`·`newsstand_ct6.mjs`를 `topics/entertain/collect/`로.
- **파일**: `topics/entertain/collect/{news,blogs,parsers}.py`, `newsstand_ct6.mjs`(옮김), `stages/stage01_collect/{news,blogs,parsers}.py`(옛 경로 별칭), `stages/stage05_render/run.py`, `stages/stage06_images/{article_list,article_photos}.py`(새 경로로 불러옴)
- **구현 내용**:
  - 옛 경로 파일은 `sys.modules[__name__] = 새 모듈` 별칭 (DESIGN §9.9). 기존 테스트의 `import news`·`monkeypatch`가 그대로 진짜 모듈에 닿음
  - `newsstand_ct6.mjs`가 프로젝트 루트를 "두 단계 위"로 계산하던 것을 "세 단계 위"로 (옮긴 깊이만큼). 자동 테스트가 없는 스크립트라 경로를 따로 확인
  - Stage 5·6이 연예 기사 본문 코드를 직접 쓰는 곳은 새 경로로 바꾸고 표시만 남김(DESIGN §9.10, 패션 때 다시)
- **검증**: `python -m pytest -q`
- **완료 조건**:
  - [x] 전체 430 passed, 1 skipped / `tests/refactor` 68 passed (C1 수집 결과·요청·캐시·로그 같음)
  - [x] `path.resolve('topics/entertain/collect','..','..','..')` = 프로젝트 루트
- **커밋**: `refactor: 연예 수집 코드를 topics/entertain/collect로`

### Step 8. (반복 3) 추출·병합 프롬프트 옮기기 — C6
- **목표**: Stage 2·4의 연예 프롬프트를 주제 몫으로.
- **파일**: `topics/entertain/extract_prompt.py`(새), `topics/entertain/merge_prompt.py`(새), `stages/stage02_extract/extract.py`, `stages/stage04_merge/merge.py`(다시 내보내기만), `stages/stage0{2,4}_*/run.py`, `common/topic.py`(`require_part`)
- **구현 내용**:
  - 프롬프트·사건 종류·응답 모양·길이 한도를 글자 하나 안 바꾸고 옮김. 옛 모듈은 같은 이름으로 다시 내보내 기존 테스트·캐시 키(`PROMPT_VERSION`) 그대로
  - 프롬프트가 없는 주제(패션)로 Stage 2·4를 부르면 연예 값으로 돌지 않고 "설정 오류" 종료 코드 2
- **검증**: `python -m pytest -q`, `ISSUE_TOPIC=fashion python stages/stage02_extract/run.py --date today`
- **완료 조건**:
  - [x] 전체 430 passed, 1 skipped / `tests/refactor` 68 passed (C6 프롬프트 글자 같음)
  - [x] 패션 주제로 Stage 2·4 → 종료 코드 2
- **커밋**: `refactor: 추출·병합 프롬프트를 topics/entertain으로`

### Step 9. (반복 4) 고르는 기준 옮기기 — C3·C4
- **목표**: Stage 4의 연예 고르는 기준을 주제 몫으로.
- **파일**: `topics/entertain/pick.py`(새), `stages/stage04_merge/score.py`(다시 내보내기만), `stages/stage04_merge/run.py`
- **구현 내용**:
  - `DEFAULT_SCORING`(기본 배점·논란 0.9배 목록), `_EPISODE`·`EPISODE_KEEP_EVENTS`·`is_episode_recap`(회차 줄거리 제외)을 그대로 옮김. 계산 함수(`score_issue`·`select_issues` …)는 공통이라 남김
  - `is_episode_recap`은 공통 `main_event`를 함수 안에서 불러 서로 불러오기(순환)를 피함
  - Stage 4는 주제에 `pick`이 없어도 종료 코드 2
- **검증**: `python -m pytest -q`
- **완료 조건**:
  - [x] 전체 430 passed, 1 skipped / `tests/refactor` 68 passed (C3 issues.json, C4 감점 규칙 같음)
- **커밋**: `refactor: 고르는 기준을 topics/entertain/pick.py로`

### Step 10. (반복 5) 작성 프롬프트·제목/본문 규칙 문서 옮기기 — C7
- **목표**: Stage 5 작성 프롬프트와 그 안에 그대로 들어가는 규칙 문서를 주제 몫으로.
- **파일**: `topics/entertain/write/{__init__,prompt}.py`(새), `topics/entertain/write/{TITLE_RULES,BODY_RULES}.md`(`docs/`에서 옮김), `docs/{TITLE_RULES,BODY_RULES}.md`(옮긴 곳 안내 한 줄), `stages/stage05_render/{writer,run}.py`, `AGENTS.md`(문서 지도)
- **구현 내용**:
  - `BASE_INSTRUCTIONS`·`WRITER_SCHEMA`·`TITLE_TYPES`·`MOODS`·`EMOJI_POOL`·`EMOJI_PLACES`·`TAG_MAX`·`MAX_BODY_PHOTOS`·`HIGHLIGHT_MAX/BOLD_MAX`·`PROMPT_VERSION`·`build_system_prompt`를 그대로 옮기고 writer.py는 다시 내보내기만
  - `RULE_FILES`만 새 경로로. 프롬프트 글자는 같음(C7 골든이 확인)
  - Stage 5도 주제에 `write`가 없으면 종료 코드 2
- **검증**: `python -m pytest -q`, `ISSUE_TOPIC=fashion python stages/stage05_render/run.py --date today`
- **완료 조건**:
  - [x] 전체 430 passed, 1 skipped / `tests/refactor` 68 passed (C7 작성 프롬프트 같음)
  - [x] 패션 주제로 Stage 5 → 종료 코드 2
- **커밋**: `refactor: 작성 프롬프트·규칙 문서를 topics/entertain/write로`

### Step 11. (반복 6) 검사 기준값·검수 프롬프트 옮기기 — C9
- **목표**: Stage 5의 연예 검사 기준값과 글 다듬기·검수 프롬프트를 주제 몫으로.
- **파일**: `topics/entertain/write/check_rules.py`(새), `topics/entertain/write/review_prompts.py`(새), `stages/stage05_render/{checks,fix,qa,distance}.py`(다시 내보내기만)
- **구현 내용**:
  - `LEN_OK`·`LEN_WARN_MIN`·`LEN_SHORT_OK`·`TITLE_LEN`·`BROADCAST_EVENTS`·`HEAVY_EVENTS`·`TYPE_TABLE`·`TYPE_BONUS`·`WORK_ALIASES` → `check_rules.py`. 검사 함수는 공통이라 남김. 이름이 checks 모듈에 묶이므로 `monkeypatch(ck.LEN_OK)`도 그대로 들음
  - `FIX_SYSTEM`·`TITLE_SYSTEM`(fix.py), `SYSTEM`(qa.py, 새 이름 `QA_SYSTEM`), `REWRITE_SYSTEM`(distance.py) → `review_prompts.py`. 응답 모양·흐름은 남김
- **검증**: `python -m pytest -q`. 옮긴 프롬프트 4개에 각각 한 글자를 넣어 보면 비교 테스트가 실패하는지 확인(확인 뒤 되돌림)
- **완료 조건**:
  - [x] 전체 430 passed, 1 skipped / `tests/refactor` 68 passed (C9 검수 프롬프트·검사 결과 같음)
  - [x] 프롬프트 4개 모두 한 글자 바꾸면 실패 → 비교 테스트가 실제로 지킴
- **커밋**: `refactor: 검사 기준값·검수 프롬프트를 topics/entertain/write로`

### Step 12. (반복 7) 단계 기본 출력·캐시 위치를 주제 기준으로 — C16
- **목표**: 단계를 `run_once` 없이 따로 돌려도 주제별 위치(DESIGN §9.7)를 쓰게.
- **파일**: `stages/stage0{1,2,3,4,5,7}_*/run.py`, `stages/stage02_extract/compare.py`, `stages/stage07_publish/run_once.py`(주석)
- **구현 내용**:
  - `config.root / "out"` → `config.out_root`, `config.root / "data" / "cache"` → `config.cache_root`. 연예는 `out/`·`data/cache/` 그대로, 다른 주제는 `out/topics/<주제>/`·`data/cache/topics/<주제>/`
  - `run_once`는 원래부터 모든 단계에 `--out-dir`를 넘김(반복 1). 발행 기록 `out/{date}/publish/`는 주제와 상관없이 한곳(계정 하루 몫)이라 그대로
  - Stage 6 뉴스 캐시 경로는 이번 범위 밖(DESIGN §9.10)
- **검증**: `python -m pytest -q`, `_dummy`·`entertain`의 `out_root`·`cache_root` 출력
- **완료 조건**:
  - [x] 전체 430 passed, 1 skipped / `tests/refactor` 68 passed (C16 출력 경로 같음)
  - [x] `_dummy` → `out/topics/_dummy`, `data/cache/topics/_dummy` / `entertain` → `out`, `data/cache`
- **커밋**: `refactor: 단계 기본 출력·캐시 위치를 주제 기준으로`

### Step 13. (반복 8) 결과 표 채우고 3단계 마침 — C19
- **목표**: 모든 조건 확인 후 `docs/archive/REFACTOR_ACCEPTANCE.md` 결과 표의 "구조 개편 후" 칸 채우기.
- **검증**:
  - `python -m pytest -q` → 430 passed, 1 skipped (원래 있던 1개)
  - `python -m pytest tests/refactor -rA -q` → 68 PASSED, 건너뜀 0 (새 기능 C12-b·C15·C18 포함)
  - `git diff 2d5b147 --name-status -- '*tests/*'` → 추가(A)만, 바뀌거나 지운 기존 테스트 없음
  - `git diff 1eabbda --name-status -- tests stages/*/tests` → 없음 (3단계 동안 골든·비교·기존 테스트 손대지 않음)
  - `stage03-cluster` 새 커밋 없음(`2d5b147` 그대로) → 합치기·골든 다시 만들기 필요 없었음
- **완료 조건**:
  - [x] C1~C19 모두 "구조 개편 후: 통과"
  - [x] 반복 8번(한도 20), 같은 실패 반복 없음
- **커밋**: `docs: 구조 개편 검수 결과 (3단계 마침)`

---
## 4단계 — 마무리 (2026-12-30)

### Step 14. SETUP·루틴 문서와 합치는 법
- **목표**: 바뀐 파일 위치를 문서에 반영하고, 실제 발행 중인 폴더에 안전하게 합치는 순서를 적는다.
- **파일**: `docs/SETUP.md`(설정 파일 위치 표, "주제별 구조 합치기"), `docs/routines/{run,planner}.md`(설명 문구 `sources.yaml` → `settings.yaml`), `docs/REVIEW_RULES.md`(규칙 문서 위치), `docs/DESIGN.md` §9.11(SETUP 가리킴)
- **구현 내용**:
  - 루틴은 다시 등록하지 않는다: 등록된 10개 프롬프트는 `sources.yaml`을 설명 문장으로만 언급하고, 부르는 명령(`run_once.py`·`schedule.py`)은 그대로
  - 합치는 순서: 빈 시간 고르기 → `data/run_once.lock` 없음 확인 → 사용자 수정분 옮기기 → `git merge --no-ff` → 전체 pytest → `run_once.py --mode save` 임시저장 시험 1번 → 문제면 `git revert -m 1 HEAD`(커밋 안 된 수정을 지우는 `reset --hard`는 쓰지 않음)
  - `docs/WORKFLOW.md`는 원래 폴더에 사용자 미커밋 수정이 있어서 이 브랜치에서 고치지 않음 → 합치기가 그 파일 때문에 막히지 않음. 표의 `sources.yaml` 한 줄은 합친 뒤 고치라고 SETUP에 적음
- **검증**: `python -m pytest -q`, 원래 폴더 `git status`(읽기만), `git merge-base --is-ancestor stage03-cluster claude/topic-structure-63a3ae`
- **완료 조건**:
  - [x] 전체 430 passed, 1 skipped
  - [x] 원래 폴더의 미커밋 수정(`docs/WORKFLOW.md`)과 이 브랜치가 바꾼 파일이 겹치지 않음, 새 파일(`settings.yaml`·`topics/`)과 같은 이름의 파일도 원래 폴더에 없음
  - [x] `stage03-cluster`가 이 브랜치의 조상 → 충돌 없이 합쳐짐
- **커밋**: `docs: SETUP·루틴 문서와 주제별 구조 합치는 법`

### Step 15. 결과물·캐시를 주제 폴더 안으로 (2026-12-30 사용자 결정)
- **왜**: 사용자 "각각 결과물에 대한 out은 그 토픽 안으로 들어가야", "합치는 시점에 루틴 경로도 변경". 처음 설계(§9.7)는 루틴·기록 때문에 연예만 `out/{date}/`에 남겼다 → 의도한 동작 변경. 근거·날짜는 DESIGN §9.7에 적음.
- **파일**: `common/topic.py`, `common/config.py`, `stages/stage07_publish/run_once.py`, `stages/stage06_images/{run,extract,pick_main,queries,review,search}.py`, `topics/entertain/collect/newsstand_ct6.mjs`, `tools/move_to_topic_dirs.py`(새), `tests/test_move_to_topic_dirs.py`·`tests/test_topic_paths.py`(새), `tests/refactor/test_topics.py`(경로 기대값 4줄), `docs/{DESIGN,SETUP}.md`, `docs/routines/run.md`, `AGENTS.md`
- **구현 내용**:
  - 모든 주제: 결과물 `out/<주제>/{date}/`, 캐시 `data/cache/<주제>/`. 발행 기록도 `out/<주제>/{date}/publish/`(계정마다 주제 하나). 잠금 `data/run_once.lock`·사진 저장소 `data/images/`는 그대로
  - `--sources`·`SOURCES_PATH`로 파일 하나를 직접 주면 예전처럼 그 옆 `out/` (기존 테스트 그대로 통과)
  - Stage 6이 `ROOT/"out"`·`ROOT/data/cache/news`를 직접 쓰던 곳도 주제 위치로
  - `tools/move_to_topic_dirs.py`: 예전 위치 → 주제 폴더 (미리보기 기본, `--apply`로 실행, 잠금 있으면 거부, 덮어쓰기 거부, 지우는 것 없음)
  - 루틴 프롬프트 `docs/routines/run.md`: `out/<오늘 날짜>/runs/` → `out/entertain/<오늘 날짜>/runs/`. 등록된 루틴은 합칠 때 바꿈(SETUP 6번)
- **골든·비교 테스트**: 골든 파일·하네스는 안 바뀜(하네스가 `--out-dir`을 직접 넘김 → C13·C16 그대로 통과). 기본 위치를 확인하는 `test_topics.py::test_topic_paths`의 기대값 4줄만 새 위치로(사용자 결정에 따른 의도한 변경). 기존 테스트(`stages/*/tests`, `tests/test_common.py` 등)는 그대로
- **검증**:
  - `python -m pytest -q` → 436 passed, 1 skipped
  - 실제 발행 폴더에 옮기기 스크립트 미리보기만 → 5건(`out/2026-12-29`, `out/2026-12-30`, `data/cache/{extract,news,raw}`), 아무것도 안 옮김
  - 합치는 날 흉내(임시 폴더): 오늘 실제 데이터를 예전 위치에 둠 → 옮기기 `--apply` → 새 코드를 `--out-dir` 없이 Stage 2~4 실행 → 옛 코드(예전 위치) 결과와 파일 10개 모두 같음, 추출 캐시 82건 그대로 씀, 예전 위치가 다시 생기지 않음
- **완료 조건**:
  - [x] 전체 통과, 골든·하네스·기존 테스트 변경 없음
  - [x] 옮긴 뒤 실제 데이터 결과가 옛 코드와 같음
- **커밋**: `refactor: 결과물·캐시를 주제 폴더 안으로 (out/<주제>/)`

### Step 16. 옮긴 기록 속 경로·도움말 설명·설계 문서 정리 (2026-12-30)
- **왜**: Step 15 뒤 점검에서 나온 3가지. ① 초안 JSON의 대표 사진이 절대경로(`…/out/<날짜>/images/…`)라 기록을 옮기면 옛 초안을 `--from publish`로 다시 낼 때 사진이 조용히 빠짐 ② 단계 `--help`가 "sources.yaml 옆 out/"이라고 틀리게 안내 ③ DESIGN 본문의 옛 경로 표기
- **파일**: `tools/move_to_topic_dirs.py`, `tests/test_move_to_topic_dirs.py`, `stages/stage0{1,2,3}_*/run.py`·`stages/stage07_publish/{run,run_once}.py`(도움말 문구만), `tests/fixtures/refactor/golden/c14_help.json`(다시 만듦), `docs/DESIGN.md`
- **구현 내용**:
  - 옮기기 도구가 옮긴 날짜 폴더 안 `.json`·`.jsonl`·`.md`의 그 폴더 절대경로(`/`·JSON `\\`·`\` 세 모양)를 새 위치로 고침. 프로젝트 루트로 시작하는 경로만 고침(사진 저장소 `data/images/` 경로·그냥 글자는 안 건드림)
  - 도움말: `--sources` "설정 파일 하나를 직접 줄 때 (기본: settings.yaml + topics/<주제>/topic.yaml)", `--out-dir` "출력 루트 (기본: out/<주제>/, 연예 out/entertain/)", `--cache-dir` "캐시 루트 (기본: data/cache/<주제>/)" 등. 인자·기본값·동작은 그대로
  - **C14 골든 다시 만듦**(사용자 결정에 따른 의도한 변경): `c14_help.json`만. 바뀐 줄을 하나씩 출력해 고친 설명 줄만 다른 것을 확인(그 밖의 줄·종료 코드 같음). 지킴이 `BASELINE`은 다음 커밋에서 이 커밋으로 바꿈(골든을 바꾼 커밋을 가리켜야 하므로 커밋 둘)
  - DESIGN §3·§5 머리에 "경로 읽는 법" 안내(본문은 그때 기록이라 예전 표기 유지)
- **검증**:
  - `python -m pytest -q`
  - 실제 출력 파일(.json·.jsonl·.md) 복사본으로 옮기기 `--apply` → 100개 파일 경로 고침, 옛 위치를 가리키는 루트 경로 0개
  - 실제 발행 폴더 미리보기: 회차가 도는 중이라(잠금 있음) 종료 코드 3으로 거부 — 의도한 동작
- **커밋**: `fix: 옮긴 기록 속 경로 고치기, 도움말 위치 설명 (C14 골든 갱신)` + `test: 골든 지킴이 BASELINE 갱신`

### Step 17. 빠졌던 시험 입력 파일 커밋 (2026-12-30, 합친 뒤 발견)
- **왜**: 원래 폴더에 합친 뒤 전체 pytest에서 6 failed·3 errors. `tests/fixtures/refactor/input/out/`(입력 9개 파일, 464KB)이 `.gitignore`의 `out/`에 걸려 2단계부터 **커밋되지 않았다**. 워크트리에는 파일이 있어서 계속 통과했다. 코드·동작 문제 아님.
- **한 일**: 그 9개를 `git add -f`로 커밋(내용은 2단계에 만든 그대로, 홈 경로 `<HOME>`·계정 이름 가림 확인). 지킴이 `BASELINE`은 다음 커밋에서 이 커밋으로.
- **배운 것**: 새 픽스처가 무시 규칙에 걸리는지 `git status --ignored`로 확인해야 했다.
- **커밋**: `test: 빠졌던 구조 개편 시험 입력(out/) 커밋` + `test: 골든 지킴이 BASELINE 갱신 (시험 입력 추가)`
