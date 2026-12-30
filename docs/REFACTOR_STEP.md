# 주제별 구조 개편 — 작업 지시서 + 진행표

> 설계: `docs/DESIGN.md` §9. 검수 조건: `docs/REFACTOR_ACCEPTANCE.md`(2단계에서 작성).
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
- **파일**: `docs/DESIGN.md`(§3에 안내 한 줄, §9 추가), `docs/REFACTOR_STEP.md`(이 파일)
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
- **목표**: `docs/REFACTOR_ACCEPTANCE.md`에 검수 조건을 번호 매겨 적고, 조건마다 확인할 테스트 이름을 짝짓는다.
- **완료 조건**:
  - [ ] 조건 1~12 이상, 조건마다 테스트 이름
- **커밋**: `docs: 구조 개편 검수 조건`

(3단계 이후 STEP은 2단계를 마친 뒤 이어서 적는다.)
