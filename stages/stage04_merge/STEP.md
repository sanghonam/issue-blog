# Stage 04 — 병합·점수·선별(merge) 구현 STEP

> 관련 문서: [`AGENTS.md`](../../AGENTS.md) · [`docs/WORKFLOW.md`](../../docs/WORKFLOW.md) · [`docs/DESIGN.md`](../../docs/DESIGN.md) — §5 Stage 4
> 폴더: `stages/stage04_merge/`
> 실행 진입점: `python stages/stage04_merge/run.py --date today`
> 경로 읽는 법 (2026-12-30 주제별 구조): `sources.yaml` → `settings.yaml`(공통)·`topics/entertain/topic.yaml`(연예), `out/{date}` → `out/entertain/{date}`, 연예 전용 코드는 `topics/entertain/`. 아래 작업 기록은 당시 이름 그대로 둔다.
> 진행 방법: STEP 하나 끝날 때마다 검증 통과 확인 → 이 문서 진행표·완료 조건 체크 → 코드와 같은 커밋 (1 STEP = 1 커밋).

---

## 0. 목표와 범위

**하는 것**
- Stage 3 클러스터 중 같은 실제 사건을 LLM 1회 호출로 합쳐 **이슈**로 만든다 (이슈 제목·요약·핵심 포인트 포함)
- 이슈마다 화제성(Heat)·진입 기회(Opportunity) 점수를 코드로 계산한다
- 하루 발행 편수 N에 비율을 곱해 후보 풀·대표 자리를 정하고, 오늘 쓸 이슈 N개를 고른다 (이슈 1개 = 포스트 1편)

**안 하는 것 (다음 단계)**
- 포스트 본문·제목 작성 → Stage 05

---

## 1. 입출력

### 입력 (`out/entertain/{date}/`)
- `clusters.json` (Stage 3)
- `trend_keywords.json`, `collect_report.json` (Stage 1, 없으면 해당 점수 0)
- `out/entertain/{어제}/issues.json` (있으면 "오늘 첫 등장" 판정)
- `settings.yaml`(`settings.llm.merge_model` 등 공통) + `topics/entertain/topic.yaml`(`settings.scoring` 등 연예 값)

### 출력 (`out/entertain/{date}/`)
| 파일 | 내용 |
|---|---|
| `issues.json` | 이슈 전체(점수·breakdown·role·selected·post_order·sources) |
| `merge_report.json` | 입력 클러스터 수·이슈 수·LLM 병합 내역·검증 보정·비용·선별 결과 |
| `llm/merge/{model}.json` | LLM 원 응답 |

---

## 2. 폴더·파일 구성

```
stages/stage04_merge/
├─ STEP.md     ← 이 문서
├─ merge.py    ← LLM 입력 축약·응답 검증·폴백·이슈 조립
├─ score.py    ← Heat·Opportunity·비율 선별 (계산 방법, 주제 공통)
├─ run.py      ← CLI + merge_report
└─ tests/
topics/entertain/merge_prompt.py ← 연예 병합 프롬프트 (2026-12-30에 merge.py에서 옮김)
topics/entertain/pick.py         ← 연예 고르는 기준: 기본 배점·논란 0.9배·회차 줄거리 제외 (2026-12-30에 score.py에서 옮김)
```

---

## 3. 구현 STEP (순서대로)

> 진행표 (끝난 STEP만 `[x]`, 체크 전에 검증 명령 실제 실행):
> - [x] Step 0. 선별 방식 변경 기록·STEP 작성 — `docs(stage04): 화제성 관문·비율 슬롯 선별로 설계 변경·STEP 작성`
> - [x] Step 1. LLM 병합·검증·이슈 조립 — `feat(stage04): Step 1 LLM 병합·검증·이슈 조립`
> - [x] Step 2. 점수·비율 선별 — `feat(stage04): Step 2 Heat·Opportunity·비율 선별`
> - [x] Step 3. `run.py` CLI + 실데이터·모델 비교 — `feat(stage04): Step 3 run CLI·merge_report·모델 비교`
> - [x] Step 4. 처음 터진 시각 기준 신선도 — `feat(stage04): 처음 터진 시각 기준 신선도 감점·후보 제외`
> - [x] Step 5. 논란·사건 이슈 선정 점수 0.9배 — `feat(stage04): 논란·사건 이슈 선정 점수 0.9배`
> - [x] Step 6. 회차 줄거리 이슈 후보에서 빼기 — `feat(stage04): 회차 줄거리 이슈 후보에서 빼기`

### Step 0. 선별 방식 변경 기록·STEP 작성
- **목표**: 단순 합산 → 화제성 관문 + 비율 슬롯으로 바꾼 근거를 남기고, `max_issues_in_post`를 `posts_per_day`로 바꾼다.
- **파일**: `docs/DESIGN.md`, `sources.yaml`, `common/config.py`, 이 문서
- **검증**: `python -m pytest -q`
- **완료 조건**:
  - [x] DESIGN에 변경 날짜·근거·비율 규칙·N별 예시·계산 못 하는 항목 기록
  - [x] 설정 키 `posts_per_day`, `candidate_ratio`, `anchor_ratio`, `pick_weights 0.6/0.4` 반영, 전체 테스트 통과
- **커밋**: `docs(stage04): 화제성 관문·비율 슬롯 선별로 설계 변경·STEP 작성`

### Step 1. LLM 병합·검증·이슈 조립
- **파일**: `stages/stage04_merge/merge.py`, `stages/stage04_merge/tests/test_merge.py`
- **구현 내용**:
  - `build_merge_input(clusters)`: 클러스터별 id·subjects·people·groups·works·event_types·size·제목 최대 3·요약 최대 2 (본문 없음)
  - 시스템 프롬프트: "같은 실제 사건이면 하나의 이슈로. 같은 인물이라도 다른 사건이면 합치지 말 것. 모든 클러스터는 정확히 하나의 이슈에." + 이슈 제목·2문장 요약·핵심 포인트·status·headline_people·importance
  - `validate_issues(resp, clusters)`: 모르는 id 무시, 중복 배정은 첫 이슈만, 빠진 클러스터는 단독 이슈로 추가, title 60자·summary 300자 컷, enum 보정
  - `fallback_issues(clusters)`: LLM 실패 시 클러스터 = 이슈
  - Stage 3 `items[]`에 `channels`·`key_facts`를 추가(채널별 순위·Substance 계산용)
  - `assemble_issue(...)`: 소속 클러스터의 항목 합쳐 `sources[]`, 서로 다른 블로그 수·언론사 수, `max_news_rank`, 채널, 시간 범위
- **검증**: `python -m pytest stages/stage04_merge/tests -q`
- **완료 조건**:
  - [x] 정상 병합·모르는 id·중복 배정·누락 클러스터·길이 컷·LLM 실패 폴백 테스트 통과
- **커밋**: `feat(stage04): Step 1 LLM 병합·검증·이슈 조립`

### Step 2. 점수·비율 선별
- **파일**: `stages/stage04_merge/score.py`, `stages/stage04_merge/tests/test_score.py`
- **구현 내용**:
  - Heat(Reach·Spread·Velocity·Substance − 감점), Opportunity(초기 급상승·블로그 우위·싱싱함·랭킹 상승 − 포화·공통 감점) — DESIGN 표 그대로, 계산 못 하는 항목은 0
  - 날짜만 있는 기사 시각(`T00:00:00`, 12-29 뉴스 66건 중 30건)은 경과 시간 계산에서 제외
  - 트렌드 키워드 매칭, 전날 이슈와 인물 겹침으로 신규 판정
  - `select_issues(issues, N, candidate_ratio, anchor_ratio, pick_weights)`: 풀 → 대표 → 나머지, `role`·`selected`·`post_order`
- **검증**: `python -m pytest stages/stage04_merge/tests -q`
- **완료 조건**:
  - [x] 점수 항목별 테스트(순위 환산·출처 수 상한·감점)
  - [x] 화제성 낮고 진입 기회 높은 이슈가 풀 밖이면 선별되지 않는 테스트
  - [x] N=5/10/20에서 풀·대표 자리 수가 비율대로 나오는 테스트
- **커밋**: `feat(stage04): Step 2 Heat·Opportunity·비율 선별`

### Step 3. `run.py` CLI + 실데이터·모델 비교
- **파일**: `stages/stage04_merge/run.py`, `stages/stage04_merge/tests/test_merge_run.py`, 이 문서(실측)
- **구현 내용**: 옵션 `--date --model --effort --posts --no-llm --sources --out-dir`. `--model` 지정 시 `issues.{model}.json`
- **검증**:
  - `python -m pytest -q`
  - `python stages/stage04_merge/run.py --date 2026-12-29 --model claude-haiku-5-5`
  - `python stages/stage04_merge/run.py --date 2026-12-29 --model claude-opus-5-5`
- **완료 조건**:
  - [x] 테스트 통과
  - [x] Haiku·Opus 병합 결과·비용 비교와 merge_model 결정 (§4에 기록)
  - [x] 단순 합산 vs 관문 방식 선별 결과 비교 (§4에 기록)
- **커밋**: `feat(stage04): Step 3 run CLI·merge_report·모델 비교`

---

## 4. 실측 기록

- (2026-12-29 Step 3) 입력: 클러스터 62개 (Stage 3, 98건). 기준 시각 = 수집 종료 09:36. 편수 5 → 후보 풀 20, 대표 2, 나머지 3.
- **병합 모델 비교** (LLM 1회 호출)

  | 모델 | 이슈 수 | 병합 쌍 | 보정 | 비용 | 시간 |
  |---|---|---|---|---|---|
  | Haiku 5.5 | 59 | 3 | 0 | $0.013 | 57s |
  | Opus 5.5 | 59 | 3 (Haiku와 동일) | 0 | $0.417 | 87s |

  - 병합 쌍: 임영웅 연말 기부 + 장관 표창, 이찬원 전국노래자랑 + 관련 글, 오나라 2건
  - 결론: 결과가 같으므로 원칙대로 **merge_model = Haiku**로 확정 (DESIGN §4.4, sources.yaml)
- **선별 결과** (Haiku): ① 송혜교·수지 VIP 시사회 [anchor] ② 옥순·영호 폭로전 [anchor] ③ 이효리 손가락 사고 고백 ④ 이서진 SBS 연예대상 후보 ⑤ 공효진 뉴욕 귀국
  - 단순 합산(6:4)도 오늘은 같은 5개를 고름 — 오늘은 진입 기회가 높은 이슈가 거의 없어(대부분 0~22점) 역전이 일어나지 않음
- **고친 문제** (12-29에 발견, 같은 날 고침)
  - 뉴스 66건 중 30건의 시각이 날짜만(`T00:00:00`) 있어 Velocity 0 → **Stage 1 수정(2026-12-29)으로 22건으로 줄임**. 재실행 결과 선별: ① 옥순·영호 ② 송혜교·수지 ③ 이효리 ④ 공효진 ⑤ 조윤희. 아일릿 원희 기사는 실제로 20시간 전 기사라 Velocity 0이 맞았음
  - 임영웅 300주 1위(9건)는 '공감 많은' 1위에만 있어 Reach 10점 → 화제성 44로 선별 밖. **수정(2026-12-29)**: 공감 배점 10 → 20, `scoring.reach_weights`로 설정화 → 화제성 50.0(전체 9위), 후보 풀 안. 5편 기준으로는 여전히 선별 밖(5위 66.5와 차이 16.5). 편수를 9편 이상으로 늘리면 선별 대상이 될 수 있음

### Step 4. 처음 터진 시각 기준 신선도 (2026-12-30)
- **목표**: 며칠 된 이슈가 후속 기사 하나로 '새 이슈'처럼 상위에 잡히지 않게 한다 (사용자 지적: "자꾸 한참 전 이슈가 잡힌다").
- **파일**: `stages/stage04_merge/score.py`, `stages/stage04_merge/tests/test_score.py`, `sources.yaml`, `docs/DESIGN.md`
- **완료 조건**:
  - [x] `onset_age_hours` = 가장 이른 (시각 있는) 기사·글 이후 시간. 24시간 넘으면 `old_onset` -20
  - [x] 48시간 넘으면 `expired` 표시, 후보 풀에서 뺌 (사진 단계 예비로도 안 들어감)
  - [x] 값은 `settings.scoring`에서 바꿈. pytest 통과
- **커밋**: `feat(stage04): 처음 터진 시각 기준 신선도 감점·후보 제외`

### Step 5. 논란·사건 이슈 선정 점수 0.9배 (2026-12-30 사용자 승인, 홈판 분석 제안 9)
- **근거**: 홈판 연예 글 논란·사건형 0%, 반응 상위 글 2%(하위 16%). "너무 낮추지 말고"(사용자) → 제안 0.8 대신 0.9
- **파일**: `score.py`(`main_event`, `pick_score`에 배수), `sources.yaml`, `docs/DESIGN.md`, 테스트
- **완료 조건**:
  - [x] 대표 사건이 논란·사건사고·법적분쟁이면 pick_score × 0.9. 대표 자리(화제성 상위)는 영향 없음
  - [x] 검증: pytest 통과
- **커밋**: `feat(stage04): 논란·사건 이슈 선정 점수 0.9배`

### Step 6. 회차 줄거리 이슈 후보에서 빼기 (2026-12-30 사용자 승인, 홈판 분석 제안 9)
- **근거**: 같은 블로그 안에서 회차형은 홈판에 뜬 글 0%(안 뜬 글 17%)
- **파일**: `score.py`(`is_episode_recap`, 풀에서 제외·`episode` 표시), `docs/DESIGN.md`, 테스트
- **완료 조건**:
  - [x] 제목에 N회·N화·최종회·회차·줄거리·결말이면 제외. 시청률 이슈와 '3회 연속' 같은 횟수는 남김
  - [x] 12-29·30 실제 이슈 3건으로 확인: 회차 2건 제외, 최종회 시청률 1건 남김
  - [x] 검증: pytest 통과
- **커밋**: `feat(stage04): 회차 줄거리 이슈 후보에서 빼기`

