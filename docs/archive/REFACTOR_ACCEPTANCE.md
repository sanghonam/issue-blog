# 주제별 구조 개편 — 검수 조건

> **완료·보관 (2026-12-30).** 주제별 구조 개편은 끝나 `stage03-cluster`에 합쳤다(`e6d167e`). 이 문서는 `docs/`에서 `docs/archive/`로 옮긴 기록이다. 지금 구조는 `docs/DESIGN.md` §9, 다른 PC 설정은 `docs/SETUP.md`.

> 목표(사용자, 2026-12-30): **"확실하게 구조 개편해서도 이전과 같이 돌아가게끔 하는 것."**
> 설계: `docs/DESIGN.md` §9. 진행표: `docs/archive/REFACTOR_STEP.md`.
> 아래 조건을 **모두** 만족하고 전체 pytest가 통과해야 합칠 수 있다.

## 0. 비교하는 방법

- **기대값(골든 파일)은 구조를 바꾸기 전 코드로 만든다.** 시작 기준 커밋은 `2d5b147`이다.
  - 만드는 명령: `python -X utf8 tests/refactor/make_golden.py`
  - 결과는 `tests/fixtures/refactor/golden/`에 둔다.
- **입력**은 실제 회차 결과 일부를 복사한 것이다. 원래 폴더의 `out/2026-12-29`, `out/2026-12-30`에서 가져와 `tests/fixtures/refactor/input/`에 둔다.
  - 키·쿠키·로그인 정보는 넣지 않는다.
  - 개인 경로(`C:\Users\…`)와 내 블로그 주소·글 주소는 가짜 값으로 바꾼다.
- **비교 테스트**는 `tests/refactor/test_*.py`에 둔다. 새 코드의 결과를 골든 파일과 **글자 하나까지** 비교한다.
- **무작위**(이모지 자리, 계정 배정)는 시드를 고정한 `random.Random(…)`으로 비교한다.
- **LLM 호출은 하지 않는다.** 저장해 둔 실제 응답(`llm/merge`, `llm/render`)을 그대로 돌려주는 가짜 호출을 쓴다.
- **계산은 한 곳**: 골든 만들기와 테스트는 같은 함수(`tests/refactor/harness.py`)로 결과를 계산한다. 이 파일도 고치지 않는다.
  - harness가 부르는 이름이 곧 지켜야 할 겉모습이다: 옛 모듈 경로(`stages.stageNN_*.*`), `run_once` 모듈의 `subprocess`·`load_config`·`load_accounts`·`ROOT`. 새 구조에서 지킬 이름은 `docs/DESIGN.md` §9.12.
- **차이를 정말 잡는지** 확인했다(2026-12-30): 코드를 잠깐 바꿔 보면 테스트가 실패한다. 논란 배수, 이모지 후보, 빈 줄 기준, `--refresh`, 예비 수, 세로 자르기 위치, 추출 버전, `same_draft`를 바꿔 봤다.
  - `news.py`의 `fetched_at` 자리값은 바꿔도 결과가 같아서 실패하지 않는다. 나중에 모든 줄에 실제 값이 덮어써지기 때문이다.
- **시각이 들어가는 값**(`started_at`·`finished_at`·`elapsed`·`fetched_at`)은 비교에서 뺀다. 고정 시각(`now=`)을 줄 수 있는 곳은 고정해서 비교한다.

### 반복(3단계) 중 지킬 것
- `tests/fixtures/refactor/`의 골든·입력 파일, `tests/refactor/`의 비교 테스트, 기존 테스트는 **고치지 않는다.**
  - 고쳐야 할 것 같으면 멈추고 보고한다.
- 테스트를 통과시키려고 이 문서의 조건을 바꾸지 않는다.
- 골든을 다시 만들어도 되는 경우는 하나뿐이다. `stage03-cluster`에 **동작을 일부러 바꾼 커밋**이 들어와 이 브랜치에 합쳤을 때다.
  - 이때는 합치기 직전 코드(구조 개편 전 코드 + 그 커밋)로 다시 만든다.
  - 근거를 `docs/archive/REFACTOR_STEP.md`에 적는다.

### 새 기능 조건
- C12-b, C15, C18은 **새 구조에서만 있는 기능**이다(`--topic`, 주제 추가, 계정 주제).
- 그래서 구조를 바꾸기 전에는 통과할 수 없다. 이 테스트들은 `topics/` 폴더가 생기기 전까지 **건너뛰고(skip)**, 생기면 자동으로 돈다.
- 3단계가 끝날 때 이 테스트가 하나도 건너뛰어지지 않아야 한다(C19).

---

## A. 수집

| # | 조건 | 테스트 |
|---|---|---|
| C1 | **수집 결과가 같다.** 기존 수집 테스트의 가짜 응답(랭킹 3종·트렌드·블로그 목록·RSS·글 본문·기사 본문·뉴스스탠드 파일)으로 Stage 1을 돌린다. 다음이 모두 같아야 한다. ① `news.jsonl`·`posts.jsonl`·`trend_keywords.json` 전체(`fetched_at` 뺌) ② `collect_report.json`(시각 뺌) ③ 보낸 요청 주소와 순서 ④ 캐시 파일 이름·위치 ⑤ `run.log`의 단계 표시(`[start]`·`[news]`·`[blogs]`·`[done]`) 순서 | `tests/refactor/test_collect_same.py::test_collect_outputs_same`, `::test_collect_requests_same`, `::test_collect_cache_files_same`, `::test_collect_log_markers_same` |

## B. 이슈 고르기

| # | 조건 | 테스트 |
|---|---|---|
| C2 | **묶기 결과가 같다.** 같은 `extracted.jsonl`(12-30 실제)로 Stage 3을 돌리면 `clusters.json`이 같다. | `tests/refactor/test_pick_same.py::test_clusters_same` |
| C3 | **`issues.json`이 같다.** 같은 `clusters.json`·`trend_keywords.json`·`collect_report.json`·전날 `issues.json`과 저장된 병합 LLM 응답으로 Stage 4를 돌리면 `issues.json` 전체가 같다. 이슈마다 `selected`·`post_order`·`in_pool`·`rank`·`role`·`flags`·`heat`·`opportunity`·`pick_score`도 따로 비교해서, 다르면 어느 이슈 어느 값인지 보이게 한다. | `::test_issues_json_same`, `::test_issue_pick_fields_same` |
| C4 | **감점·제외 규칙이 같다.** 골든 사례 목록으로 비교한다. ① 신선도: `common_flags`(오래된 이슈·처음 터진 지 오래됨·루머만·글 1건) ② 논란 0.9배: `pick_score`(논란·사건사고·법적분쟁 이슈 vs 아닌 이슈) ③ 회차 줄거리 제외: `is_episode_recap`(제목 사례 '3회 줄거리', '3회 연속 1위', 시청률 이슈 등) ④ `select_issues`의 선택 정보(`selection`) | `::test_freshness_flags_same`, `::test_negative_factor_same`, `::test_episode_recap_same`, `::test_selection_info_same` |
| C5 | **최근 쓴 이슈 거르기가 같다.** (발행 기록에서 같은 글 찾기 `same_draft`·`find_draft`도 포함 → `::test_same_draft_cases_same`) 실제 발행 기록(12-29·12-30, 주소 가림)으로 ① `recent_posted(…, days=3)` 결과 ② `drop_posted` 뒤 `issues` 전체와 `{dropped, chosen}` ③ `pick_pairs`(시드 고정, `extra=True`, `history` 포함) 배정이 같다. `same_issue` 사례 목록 결과도 같다. | `tests/refactor/test_dedup_same.py::test_recent_posted_same`, `::test_drop_posted_same`, `::test_pick_pairs_same`, `::test_same_issue_cases_same` |
| C6 | **추출·병합 프롬프트가 같다.** ① Stage 2 시스템 프롬프트, 응답 스키마, `PROMPT_VERSION`, 배치 사용자 메시지(실제 항목 8건) ② Stage 4 병합 시스템 프롬프트, 사용자 메시지(실제 클러스터), `PROMPT_VERSION`이 바이트 단위로 같다. 추출 캐시 키(`cache_key`)도 같다(같아야 기존 캐시를 그대로 쓴다). | `tests/refactor/test_prompts_same.py::test_extract_prompt_same`, `::test_extract_cache_key_same`, `::test_merge_prompt_same` |

## C. 글 작성

| # | 조건 | 테스트 |
|---|---|---|
| C7 | **작성 프롬프트가 같다.** ① `build_system_prompt()` 전체 문자열 ② 실제 재료 3건(12-30 `llm/render`)의 `build_user_message(재료, 날짜, rng=Random(시드))` 문자열 ③ `emoji_plan` 결과(시드 여러 개, tone 보통·heavy) ④ `PROMPT_VERSION`, `WRITER_SCHEMA`가 바이트 단위로 같다. | `tests/refactor/test_write_same.py::test_writer_system_prompt_same`, `::test_writer_user_message_same`, `::test_emoji_plan_same`, `::test_writer_version_schema_same` |
| C8 | **초안 조립이 같다.** 같은 재료 + 저장된 작성 LLM 응답으로 `assemble_draft` 결과 전체가 같다(블록 순서, 태그, 제목, 굵게·형광펜 구절, 이모지). `body_stats`·`render_markdown` 결과도 같다. | `::test_assemble_draft_same`, `::test_body_stats_markdown_same` |
| C9 | **검수가 같다.** ① 다듬기·검수 프롬프트(`fix.FIX_SYSTEM`·`TITLE_SYSTEM`, `qa.SYSTEM`, `distance.REWRITE_SYSTEM`)와 각 `PROMPT_VERSION` ② 조립된 초안에 대한 `body_check`·`title_check`·`pick_title`·`distance_check` 결과가 같다. | `::test_review_prompts_same`, `::test_checks_same` |

## D. 사진

| # | 조건 | 테스트 |
|---|---|---|
| C10 | **사진 단계가 같다.** ① `fill_posts`: 골든 `issues.json` + 이슈별 통과 사진 수(고정 표)로 `{posts, skipped, tried_spare}`가 같다(예비 이슈 순서 포함) ② `square_crops`: 고정 그림(가로·세로·거의 정사각형 3장)의 자른 안 개수·크기·픽셀 해시가 같다 ③ `square_main`: 가짜 호출로 고른 결과가 같다 ④ 발행 직전 1:1 보장(`ensure_square_main`): 가로·세로·정사각형 대표에서 결과(`from`·`to`·`size`)와 잘린 그림 해시가 같다. | `tests/refactor/test_images_same.py::test_fill_posts_same`, `::test_square_crops_same`, `::test_square_main_same`, `::test_ensure_square_main_same` |

## E. 발행

| # | 조건 | 테스트 |
|---|---|---|
| C11 | **발행 입력이 같다.** C8로 조립한 초안과 실제 초안 2건(12-30 `drafts/`, 경로 가림)에 대한 `build_actions` 결과 전체가 같다. 제목, 사진, 소제목 모양, 굵게·형광펜 구간, 빈 줄, 구분선, 태그, 같이 보면 좋은 글(related) op가 모두 대상이다. | `tests/refactor/test_publish_same.py::test_build_actions_same` |

## F. 설정

| # | 조건 | 테스트 |
|---|---|---|
| C12-a | **설정값이 같다.** 인자 없이 `load_config()`로 읽은(새 구조에선 entertain 주제) 최종 `settings` dict가 지금 `sources.yaml`을 읽은 결과와 키·값 모두 같다. 소스 블로그 목록(`blogs`, `enabled_blogs`)도 같다. `Config.root`는 프로젝트 루트다. | `tests/refactor/test_config_same.py::test_settings_same`, `::test_blogs_same`, `::test_config_root_is_project_root` |
| C12-b | (새 기능) 환경변수 `ISSUE_TOPIC=entertain`으로 읽어도 C12-a와 같다. 모르는 주제 이름은 오류. | `::test_settings_same_with_topic_env`, `::test_unknown_topic_rejected` |

## G. 실행 명령

| # | 조건 | 테스트 |
|---|---|---|
| C13 | **단계 명령과 인자가 같다.** `run_once.py`를 인자 없이 돌린다. 이때 자식 프로세스 실행(`subprocess.run`)을 가짜로 바꿔 기록한다. 부른 단계 명령 목록(순서·인자·작업 폴더)이 골든과 같다. `--mode save`, `--until pick`, `--from publish`도 같다. 기록 파일(`runs/{시각}.json`)의 단계 이름 목록도 같다. | `tests/refactor/test_cli_same.py::test_run_once_commands_same`, `::test_run_once_variants_same` |
| C14 | **단계별 `--help`가 같다.** `stages/stage0{1~5,7}*/run.py`, `stage06_images/{extract,pick_main,run}.py`, `stage07_publish/schedule.py`의 `--help` 출력이 같다(`COLUMNS=200` 고정). | `::test_stage_help_same` |
| C15 | (새 기능) `run_once.py --topic entertain`이 C13의 인자 없는 실행과 **같은 명령 목록**을 부른다. 자식 단계에는 `ISSUE_TOPIC=entertain`이 전해진다. | `::test_run_once_topic_entertain_same` |

## H. 출력 경로

| # | 조건 | 테스트 |
|---|---|---|
| C16 | **출력 파일 이름·위치가 같다.** C2·C3·C8에서 각 단계가 만든 파일의 상대 경로 목록이 골든과 같다(`out/{date}/clusters.json`, `cluster_report.json`, `issues.json`, `merge_report.json`, `llm/merge/…`, `run.log` 등). `run_once.py`의 기록 위치(`out/{date}/runs/`), 발행 기록 위치(`out/{date}/publish/`), 잠금 파일(`data/run_once.lock`), 앞 회차 초안 옮기는 곳(`drafts_old/{시각}/`)이 같다. | `tests/refactor/test_paths_same.py::test_stage_output_files_same`, `::test_run_once_paths_same` |

## I. 문서·루틴 명령

| # | 조건 | 테스트 |
|---|---|---|
| C17 | **문서에 적힌 명령이 그대로 돈다.** `docs/SETUP.md`, `docs/routines/*.md`, `AGENTS.md`의 `python … stages/….py …` 명령을 모두 찾는다. 각 명령에 `--help`를 붙여 실행하면 인자 해석이 통과한다(종료 코드 0). 이때 찾은 명령 목록이 비어 있으면 실패로 본다. | `tests/refactor/test_docs_commands.py::test_doc_commands_parse` |

## J. 주제 추가 (새 기능)

| # | 조건 | 테스트 |
|---|---|---|
| C18 | **가짜 주제를 붙일 수 있다.** (경로 함수 `::test_topic_paths`, 가짜 주제의 모양은 DESIGN §9.12) 시험 전용 `topics/_dummy/`로 ① settings 겹쳐 읽기(공통 값 + 주제 덮어쓰기) ② 수집기 불러오기·실행(가짜 항목 → `out/topics/_dummy/{date}/…` 저장) ③ 계정 `topic`으로 배정 대상 고르기(`topic` 없는 계정은 entertain)가 된다. 그래도 C12-a의 연예 설정과 C3의 연예 결과는 그대로다. 패션 빈 틀(`topics/fashion/`)은 README가 있고, 수집기를 부르면 "아직 없음" 오류로 멈춘다. | `tests/refactor/test_topics.py::test_dummy_topic_settings`, `::test_dummy_topic_collect`, `::test_account_topic_filter`, `::test_entertain_unaffected_by_dummy`, `::test_fashion_skeleton` |

## K. 전체

| # | 조건 | 확인 |
|---|---|---|
| C19 | **전체 pytest가 통과한다.** (git 확인 `tests/refactor/test_guard.py::test_existing_tests_unchanged`·`::test_golden_and_harness_unchanged` — 기존 테스트는 `stage03-cluster`와 같고, 골든·harness는 `tests/fixtures/refactor/BASELINE` 커밋과 같음) 기존 테스트를 지우거나 느슨하게 고치지 않는다. 테스트 수는 시작 기준(362 passed, 1 skipped)보다 줄지 않는다. `tests/refactor/`에서 건너뛴 테스트는 0개다. | `python -m pytest -q` · `python -m pytest tests/refactor -q -rs` · `git diff 2d5b147 --stat -- '*tests/*'`로 기존 테스트 파일이 바뀌지 않았는지 확인 |

---

## 결과 표 (3·4단계에서 채움)

| # | 테스트 | 구조 개편 전 | 구조 개편 후 |
|---|---|---|---|
| C1 | test_collect_same | 통과 | 통과 |
| C2 | test_clusters_same | 통과 | 통과 |
| C3 | test_issues_json_same 외 | 통과 | 통과 |
| C4 | test_freshness_flags_same 외 | 통과 | 통과 |
| C5 | test_dedup_same | 통과 | 통과 |
| C6 | test_prompts_same | 통과 | 통과 |
| C7 | test_writer_* | 통과 | 통과 |
| C8 | test_assemble_draft_same 외 | 통과 | 통과 |
| C9 | test_review_prompts_same 외 | 통과 | 통과 |
| C10 | test_images_same | 통과 | 통과 |
| C11 | test_build_actions_same | 통과 | 통과 |
| C12-a | test_config_same | 통과 | 통과 |
| C12-b | test_settings_same_with_topic_env 외 | (건너뜀) | 통과 |
| C13 | test_run_once_commands_same 외 | 통과 | 통과 |
| C14 | test_stage_help_same | 통과 | 통과 |
| C15 | test_run_once_topic_entertain_same | (건너뜀) | 통과 |
| C16 | test_paths_same | 통과 | 통과 |
| C17 | test_doc_commands_parse | 통과 | 통과 |
| C18 | test_topics | (건너뜀) | 통과 |
| C19 | 전체 pytest | 통과 (419 passed, 10 skipped) | 통과 (430 passed, 1 skipped — 건너뜀은 원래 있던 1개 / `tests/refactor` 68 passed, 건너뜀 0 / 기존 테스트·골든 변경 0) |
