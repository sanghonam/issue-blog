# research — 조사 기록

설계·규칙을 정할 때 근거로 삼은 조사를 주제별 폴더로 모은다. 규칙 문서(`docs/DESIGN.md`, `docs/TITLE_RULES.md` 등)는 여기 보고서를 링크로 참조한다.

## 폴더 규칙

```
docs/research/
  README.md                      ← 이 목차 (조사를 추가하면 아래 표에 한 줄 추가)
  {주제}/
    report_{YYYY-MM-DD}.md       ← 보고서 (같은 주제를 다시 조사하면 날짜별로 새 파일)
    scripts/                     ← 수집·분석 스크립트 (커밋)
data/research/{주제}/{YYYY-MM-DD}/  ← 원자료·집계 JSON (data/ 규칙대로 커밋하지 않음)
```

- 보고서 맨 앞에 **대상·표본·기간·방법·한계**를 적는다.
- 보고서의 수치는 `scripts/`를 다시 실행하면 같은 값이 나와야 한다. 실행 명령은 아래 표에 적는다.
- 조사 결과로 규칙을 바꿨다면 보고서 끝에 "반영한 문서"를 적는다.

## 조사 목록

| 날짜 | 주제 | 보고서 | 반영한 문서 |
|---|---|---|---|
| 2026-12-29 | 홈판 노출 블로그 제목 분석 (연예 `dearwinterrain`, 경제 `simusimuchig11`, 각 300개) | [title_analysis/report_2026-12-29.md](title_analysis/report_2026-12-29.md) | [TITLE_RULES.md](../TITLE_RULES.md), [DESIGN.md](../DESIGN.md) Stage 5 |

## 다시 실행하기

### title_analysis (2026-12-29)
프로젝트 루트에서 실행한다.
```bash
D=data/research/title_analysis/2026-12-29
S=docs/research/title_analysis/scripts
python $S/fetch.py $D/posts.json                     # 수집 (블로그 ID를 뒤에 붙이면 다른 블로그도 수집)
python $S/analyze.py $D/posts.json $D/stats.json      # 길이·특수문자·후킹 타입·구조 집계 → 보고서 §1~§7
python $S/hook_subtypes.py $D/posts.json              # 후킹 세부 타입 비교 → TITLE_RULES.md §2 수치
```
- 수집은 그날의 최신 글 300개라서, 다시 수집하면 결과가 달라진다. 비교할 때는 날짜 폴더를 새로 만든다.
