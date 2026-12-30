# Stage 03 — 묶기(cluster) 구현 STEP

> 관련 문서: [`AGENTS.md`](../../AGENTS.md) · [`docs/WORKFLOW.md`](../../docs/WORKFLOW.md) · [`docs/DESIGN.md`](../../docs/DESIGN.md) — §5 Stage 3
> 폴더: `stages/stage03_cluster/`
> 실행 진입점: `python stages/stage03_cluster/run.py --date today`
> 경로 읽는 법 (2026-12-30 주제별 구조): `sources.yaml` → `settings.yaml`(공통)·`topics/entertain/topic.yaml`(연예), `out/{date}` → `out/entertain/{date}`, 연예 전용 코드는 `topics/entertain/`. 아래 작업 기록은 당시 이름 그대로 둔다.
> 진행 방법: STEP 하나 끝날 때마다 검증 통과 확인 → 이 문서 진행표·완료 조건 체크 → 코드와 같은 커밋 (1 STEP = 1 커밋).

---

## 0. 목표와 범위

**하는 것**
- `extracted.jsonl`의 항목(뉴스·블로그)을 같은 사건끼리 규칙으로 묶어 `clusters.json` 생성 (LLM 없음)
- 묶인 근거(어떤 두 글이 어떤 규칙·이름으로 연결됐는지)를 함께 저장

**안 하는 것 (다음 단계)**
- LLM 병합·점수·포스트 대상 선별 → Stage 04
- 본문 작성 → Stage 05 (이슈 1개 = 포스트 1개)

---

## 1. 입출력

### 입력
- `out/entertain/{date}/extracted.jsonl` (Stage 2)
- `settings.yaml` → `settings.cluster_window_hours`

### 출력 (`out/entertain/{date}/`)
| 파일 | 내용 |
|---|---|
| `clusters.json` | 클러스터 목록 (스키마: DESIGN §5 Stage 3) |
| `cluster_report.json` | 입력 수·제외 수·클러스터 수·크기 분포·규칙별 엣지 수 |
| `run.log` | append |

---

## 2. 폴더·파일 구성

```
stages/stage03_cluster/
├─ STEP.md        ← 이 문서
├─ cluster.py     ← 정규화·엣지 규칙·Union-Find·클러스터 요약
├─ run.py         ← CLI + cluster_report
└─ tests/
```

---

## 3. 구현 STEP (순서대로)

> 진행표 (끝난 STEP만 `[x]`, 체크 전에 검증 명령 실제 실행):
> - [x] Step 0. 규칙 변경 기록·STEP 작성 — `docs(stage03): 묶기 규칙 보강(인물 2명·인물+작품) 기록·STEP 작성`
> - [x] Step 1. 묶기 로직 — `feat(stage03): Step 1 엣지 규칙·Union-Find·클러스터 요약`
> - [x] Step 2. `run.py` CLI + 실데이터 스모크 — `feat(stage03): Step 2 run CLI·cluster_report`

### Step 0. 규칙 변경 기록·STEP 작성
- **목표**: 실데이터로 확인한 규칙 보강(`people_2plus`, `person_work`)과 스키마 변경을 설계에 남긴다.
- **파일**: `docs/DESIGN.md`(§5 Stage 3), 이 문서
- **검증**: `git diff --stat` (문서만 변경)
- **완료 조건**:
  - [x] DESIGN에 규칙 5개·변경 날짜·근거(12-29 실데이터)·스키마 기록
- **커밋**: `docs(stage03): 묶기 규칙 보강(인물 2명·인물+작품) 기록·STEP 작성`

### Step 1. 묶기 로직
- **목표**: 추출 레코드 리스트 → 클러스터 리스트 (순수 함수, 네트워크·LLM 없음).
- **파일**: `stages/stage03_cluster/cluster.py`, `stages/stage03_cluster/tests/test_cluster.py`
- **구현 내용**:
  - `norm_tokens()`: 공백 제거·라틴 소문자화
  - `edge_rule(a, b, window_hours)` → `(rule, shared)` 또는 `None`. 규칙 우선순위: `same_event_person` → `same_event_group` → `people_2plus` → `person_work` → `etc_entities`. 시간 정보가 없으면 시간 조건은 통과로 본다
  - Union-Find로 연결 요소 계산
  - `summarize_cluster()`: size·news/blog 수·event_type/status 빈도·subjects(빈도 상위 인물 3명, 없으면 그룹)·people/groups/works(빈도순)·best_rank·channels·max_importance·sources·time_range·items·evidence
  - 정렬(글 수 → best_rank → 이른 시각)과 `c01…` id 부여
- **검증**: `python -m pytest stages/stage03_cluster/tests -q`
- **완료 조건**:
  - [x] 규칙 5개 각각·시간창 밖·작품만 겹침(미연결)·전이 연결·정렬/id 테스트 통과
  - [x] 12-29 사례 재현 테스트: 같은 인물 2명·다른 분류 → 묶임 / 같은 인물·다른 분류·다른 작품 → 분리
- **커밋**: `feat(stage03): Step 1 엣지 규칙·Union-Find·클러스터 요약`

### Step 2. `run.py` CLI + 실데이터 스모크
- **목표**: 날짜를 받아 `extracted.jsonl`을 읽고 `clusters.json`·`cluster_report.json`을 쓴다.
- **파일**: `stages/stage03_cluster/run.py`, `stages/stage03_cluster/tests/test_cluster_run.py`, 이 문서(스모크 결과)
- **구현 내용**:
  - 옵션: `--date`, `--input`(기본 `extracted.jsonl`, 모델별 파일 지정 가능), `--sources`, `--out-dir`
  - 리포트: 입력 수, `extract_error` 제외 수, 클러스터 수, 크기 분포, 규칙별 엣지 수, 상위 클러스터 요약
  - 종료 코드: 0 = 정상, 2 = 입력 없음
- **검증**:
  - `python -m pytest stages/stage03_cluster/tests -q`
  - `python stages/stage03_cluster/run.py --date 2026-12-29`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] 12-29 실데이터: 옥순·영호 7건이 한 클러스터, 임영웅 차트·기부가 별도 클러스터 (§4에 기록)
- **커밋**: `feat(stage03): Step 2 run CLI·cluster_report`

---

## 4. 실측 기록

- (2026-12-29 Step 0) 규칙 후보 비교 — 입력 98건(Haiku v2 추출):
  - 설계 초안 규칙(1·2·3): 67 묶음. 옥순·영호 폭로전이 `논란` 5건 / `열애` 2건으로 갈라짐
  - + `people_2plus`: 66 묶음 (옥순·영호 7건 합쳐짐)
  - + `person_work`: 62 묶음 (이찬원 전국노래자랑 4건, 무명전설2 3건, 이효리 저스트 메이크업 2건, 두번째 시그널 2건 추가로 합쳐짐). 잘못 합쳐진 묶음 없음
  - 관계·분쟁 분류를 한 가족으로 보는 안(열애~이혼, 논란~법적분쟁)은 추가로 합쳐지는 것이 없어 채택하지 않음
- (2026-12-29 Step 2) `run.py --date 2026-12-29` 실행: 98건 → **62 클러스터**(1건짜리 48), 0.05초. 엣지 `same_event_person` 76 / `people_2plus` 10 / `person_work` 9.
  - c01 임영웅 차트기록 9건, **c02 옥순·영호 7건(논란 5 + 열애 2)**, c03 임영웅 등 연말 기부 5건, c04 수지·송혜교 시사회 5건, c05 이찬원 전국노래자랑 4건, c06 이서진 SBS 연예대상 3건, c07 무명전설2 3건
  - 임영웅은 차트기록(c01)·기부선행(c03)·장관 표창 수상(c22)이 별도 클러스터로 유지됨
  - 남은 과제(Stage 4 LLM 병합 대상): 같은 인물 표기 차이(`하루카`/`하루카토요다`)는 다른 공유 인물 덕에 묶였지만, 단독이면 갈라질 수 있음 → Stage 04 LLM 병합(`same_story`)이 맡음
