# AGENTS.md — 작업 규칙

> 작업자(사람/에이전트)가 매번 먼저 읽는 규칙 요약. 상세 규칙은 `docs/WORKFLOW.md`.

## 프로젝트 한 줄

네이버 연예 이슈를 **소스 블로그 목록 + 네이버 엔터 랭킹**에서 수집·정리해, 내 네이버 블로그에 **자동 작성(초안 → 사람 확인 → 발행)** 하는 파이프라인.

## 문서 지도

| 문서                       | 역할                                                 |
| -------------------------- | ---------------------------------------------------- |
| `docs/SETUP.md`            | 다른 PC에서 처음 실행하기 (설치·계정 파일·루틴 다시 등록) |
| `docs/BIG_PICTURE.md`      | 큰그림: 지금 상태·단계별 실측 시간·남은 문제·다음 순서 |
| `docs/DESIGN.md`           | 무엇을 왜 이렇게 만드는지 (설계·스키마·점수)         |
| `topics/entertain/write/TITLE_RULES.md` | 연예 글 제목 규칙 (후킹 타입·금지 규칙·채점, Stage 5). 본문 규칙은 같은 폴더 `BODY_RULES.md` |
| `docs/REVIEW_RULES.md`     | 제목·본문·사진 검수 체크리스트 + 실패 시 흐름        |
| `docs/WORKFLOW.md`         | 작업 방법 상세 (STEP·커밋·검증·코딩 규칙)            |
| `stages/stageNN_*/STEP.md` | 그 단계의 **작업 지시서 + 진행표** (STEP별 체크박스) |
| `settings.yaml`            | 공통 설정 (LLM·발행 등)                              |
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
2. `docs/WORKFLOW.md`
3. `docs/DESIGN.md`에서 해당 단계 부분
4. `stages/stageNN_*/STEP.md` — **다음 미체크 STEP부터**

## 경계 (하면 안 되는 것)

- `out/`, `data/`, `.env`는 커밋하지 않는다. `.env.example`만 커밋.
- 설계를 바꿔야 하면 임의로 바꾸지 말고 `docs/DESIGN.md`에 근거·날짜와 함께 기록.
- 키·쿠키·로그인 정보를 코드·문서·로그에 남기지 않는다.

## 자주 쓰는 명령

```bash
python -m pytest -q                          # 전체 테스트
python -m pytest <경로> -q -k <키워드>        # 일부 테스트
python stages/stage01_collect/run.py --date today   # Stage 1 실행 (구현 후)
```

- 의존성 설치는 `pip install -r requirements.txt` (설치 전 requirements.txt 존재 확인).

## 폴더

- `common/` — 여러 단계가 공유하는 유틸
- `stages/stageNN_<이름>/` — 단계별 코드 + `STEP.md` + `tests/`
- `docs/` — 설계·규칙 문서
- `out/<주제>/{date}/` — 결과물 (비커밋, 연예는 `out/entertain/{date}/`)
- `data/` — 원본 캐시 (비커밋)
