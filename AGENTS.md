# AGENTS.md — 작업 규칙

> 작업자(사람/에이전트)가 매번 먼저 읽는 규칙 요약. 상세 규칙은 `docs/WORKFLOW.md`.

## 프로젝트 한 줄

네이버 연예 이슈를 **소스 블로그 목록 + 네이버 엔터 랭킹**에서 모아, 이슈 1개 = 글 1편으로 써서 내 네이버 블로그에 **사람 확인 없이 바로 발행**하는 파이프라인. 순서는 이슈 수집 → 사진(Stage 6) → 글(Stage 5) → 발행(Stage 7).

## 운영 중 주의

- **이 폴더가 곧 운영 중인 코드다.** Claude 앱 루틴이 하루 6번, 계정 2개로 이 폴더에서 `run_once.py`를 돌려 바로 발행한다 (`docs/routines/`, `docs/OPERATIONS.md`).
- `data/run_once.lock`이 있으면 회차가 도는 중이다. 그동안은 `run_once.py`를 또 돌리거나, 운영 코드를 고치거나, 브랜치를 합치지 않는다.
- `tests/refactor/`의 골든 비교 테스트는 지금 동작을 지키는 장치다. 통과시키려고 기준을 느슨하게 하거나 골든을 함부로 다시 만들지 않는다.
- `topics/entertain/write/TITLE_RULES.md`·`BODY_RULES.md`는 글쓰기 프롬프트에 **전문이 그대로** 들어간다. 고치면 다음 회차 글이 바로 달라진다.

## 문서 지도

| 문서                       | 역할                                                 |
| -------------------------- | ---------------------------------------------------- |
| `docs/OPERATIONS.md`       | **지금 운영 기준**: 무엇이 어떻게 돌고 있는지, 단계별 시간, 남은 문제 |
| `docs/SETUP.md`            | 다른 PC에서 처음 실행하기 (설치·계정 파일·루틴 다시 등록) |
| `docs/routines/`           | Claude 앱 루틴에 넣는 지시문 (`run.md` 연예 발행 회차, `fashion_run.md` 패션 발행 회차, `blog_report.md` 매일 아침 어제 통계, `blog_today.md` 원할 때 오늘 현황) |
| `docs/DESIGN.md`           | 무엇을 왜 이렇게 만드는지 (설계·스키마·점수)         |
| `docs/REVIEW_RULES.md`     | 제목·본문·사진 검수 항목과 떨어졌을 때 흐름          |
| `docs/WORKFLOW.md`         | 작업 방법 상세 (STEP·커밋·검증·코딩 규칙)            |
| `topics/entertain/write/TITLE_RULES.md` | 연예 글 제목 규칙 (후킹 타입·금지 규칙·채점). 본문은 같은 폴더 `BODY_RULES.md` |
| `topics/fashion/README.md` | 스타 패션 주제 설계 메모 (빈 틀, 아직 안 돌림)        |
| `ego/naver_editor_notes.md`| 네이버 스마트에디터 셀렉터 메모 (`ego/publish_naver.mjs`와 같이 고침) |
| `docs/HOMEFEED_ANALYSIS.md`, `docs/HOMEFEED_CHANGE_PROPOSAL.md` | 홈판 노출 분석과 그에 따른 수정 제안 |
| `docs/research/`           | 규칙의 근거가 된 조사 보고서                         |
| `docs/archive/`            | 지난 설계·끝난 작업 문서 보관 (지금 기준 아님)        |
| `stages/stageNN_*/STEP.md` | 그 단계의 **작업 지시서 + 진행표** (STEP별 체크박스) |
| `settings.yaml`            | 공통 설정 (LLM·발행 방식·하루 실행 시각 등)          |
| `topics/<주제>/topic.yaml` | 주제별 소스 목록 + 설정 (연예: `topics/entertain/`, 구조는 DESIGN §9) |
| `.env.example`             | 필요한 환경변수 목록 (실제 키는 `.env`)              |

## 핵심 작업 규칙 — STEP 단위 구현 + STEP별 커밋

1. **지시받은 작업은 작업자가 이해하기 좋은 단위로 STEP을 나눠 구현한다.**
   - STEP 하나 = "한 가지가 끝나서 검증 명령/테스트로 확인되는" 단위. 보통 파일 1~3개, 반나절 이내.
   - 작업 시작 전 해당 단계 `STEP.md`에 STEP을 적거나 다듬는다: **목표 / 바꿀 파일 / 구현 내용 / 검증 명령 / 완료 조건(`- [ ]`) / 커밋 메시지**.
2. **STEP 하나 끝날 때마다 검증하고 커밋한다.** (1 STEP = 1 커밋)
   - 검증 명령 통과 확인 → `STEP.md` 완료 조건 체크 → 코드와 `STEP.md`를 **같은 커밋**에 담는다.
   - 커밋 메시지: `feat(stage01): ...` / `fix(stage01): ...` / `test(stage01): ...` / `docs: ...` / `chore: ...`
   - 검증 실패·막힘: 체크하지 말고 `> 보류: 사유`를 남기고 작업자에게 보고. 통과하지 않은 채 다음 STEP으로 넘어가지 않는다.
3. **작업 완료 보고**에는 어느 STEP까지 했는지, STEP별 커밋 해시·메시지, 검증 결과를 적는다.

## 작업 읽는 순서

1. 이 파일
2. `docs/OPERATIONS.md` (지금 무엇이 돌고 있는지)
3. `docs/WORKFLOW.md`
4. `docs/DESIGN.md`에서 해당 단계 부분
5. `stages/stageNN_*/STEP.md` — **다음 미체크 STEP부터**

## 경계 (하면 안 되는 것)

- `out/`, `data/`, `.env`는 커밋하지 않는다. `.env.example`만 커밋.
- 설계를 바꿔야 하면 임의로 바꾸지 말고 `docs/DESIGN.md`에 근거·날짜와 함께 기록.
- 키·쿠키·로그인 정보를 코드·문서·로그에 남기지 않는다.

## 자주 쓰는 명령

```bash
python -m pytest -q                                          # 전체 테스트
python -m pytest <경로> -q -k <키워드>                        # 일부 테스트
python -X utf8 stages/stage07_publish/run_once.py            # 한 회차 (루틴이 부르는 명령, 실제 발행)
python -X utf8 stages/stage07_publish/run_once.py --mode save   # 이번만 임시저장 (시험)
python -X utf8 stages/stage07_publish/run_once.py --until pick  # 이슈 고르기까지만 (발행 안 함)
python -X utf8 tools/blog_stats/report.py                   # 내 블로그 5곳 통계 → out/blog_stats/dashboard.html (어제 기준)
python -X utf8 tools/blog_stats/report.py --today           # 오늘 지금까지 현황 → out/blog_stats/today.html
```

- 시험할 때 결과를 운영 폴더와 나누려면 `--out-dir <폴더>`를 붙인다. 발행 기록은 그래도 `out/<주제>/{date}/publish`에 남는다.
- 의존성 설치는 `pip install -r requirements.txt`.

## 폴더

- `common/` — 여러 단계가 공유하는 유틸
- `stages/stageNN_<이름>/` — 단계별 코드 + `STEP.md` + `tests/`
- `topics/<주제>/` — 주제별 소스·프롬프트·규칙 문서 (연예 `topics/entertain/`)
- `ego/` — 브라우저 자동화 스크립트 (사진 모으기·네이버 발행)
- `docs/` — 설계·규칙·운영 문서
- `out/<주제>/{date}/` — 결과물 (비커밋, 연예는 `out/entertain/{date}/`)
- `data/` — 원본 캐시·잠금 파일 (비커밋)
