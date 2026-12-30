# research — 조사 기록

설계·규칙을 정할 때 근거로 삼은 조사를 주제별 폴더로 모은다. 규칙 문서(`docs/DESIGN.md`, `topics/entertain/write/TITLE_RULES.md`·`BODY_RULES.md` 등)는 여기 보고서를 링크로 참조한다.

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
| 2026-12-29 | 홈판 노출 블로그 제목 분석 (연예 `dearwinterrain`, 경제 `simusimuchig11`, 각 300개) | [title_analysis/report_2026-12-29.md](title_analysis/report_2026-12-29.md) | [TITLE_RULES.md](../../topics/entertain/write/TITLE_RULES.md), [DESIGN.md](../DESIGN.md) Stage 5 |
| 2026-12-29 | 홈판 노출 블로그 글 본문 구조 분석 (같은 두 블로그, 각 20개: 반응 상위·중간·하위) | [post_structure/report_2026-12-29.md](post_structure/report_2026-12-29.md) | [BODY_RULES.md](../../topics/entertain/write/BODY_RULES.md)의 근거로 반영됨 (2026-12-29 채택, 이후 사용자 결정으로 일부 수치·사진 방식 바뀜) |
| 2026-12-30 | 홈판 노출 연예 블로그 벤치마킹 (홈피드 9회차 카드 6,781장, 글 1,530개, 블로그 722곳) | [../HOMEFEED_ANALYSIS.md](../HOMEFEED_ANALYSIS.md) (코드 `stages/stage08_homefeed/`) | 일부 반영 (2026-12-30 사용자 승인분: 태그 8~10개, 굵게 2~4·형광펜 1~2, 소제목 굵게+19, 이모지 1~2, 스티커 뺌, 제목 이름 앞쪽, 밤 발행 회차 등). 제안 목록은 [HOMEFEED_CHANGE_PROPOSAL.md](../HOMEFEED_CHANGE_PROPOSAL.md) |
| 2026-12-30 | 홈판 스타 패션 글 소스 조사 (홈판 스타 패션 36글·14블로그: 출처·상품 정보·사진·링크) | [STAR_FASHION_SOURCES.md](STAR_FASHION_SOURCES.md) (코드 `stages/stage08_homefeed/fashion.py`) | 없음 (수집 전략 제안만, 사진 정책 결정 대기) |
| 2026-12-30 | 연예인 패션 블로그 목록 (후보 948곳 점수: 연예인 패션 비율·발행량·사진·제품 정보·홈판, 추천 30곳) | [FASHION_BLOGS.md](FASHION_BLOGS.md) (코드 `stages/stage08_homefeed/fashion_blogs.py`, 목록 `fashion_blogs.yaml`) | 없음 (목록·흐름 제안만) |

## 다시 실행하기

### title_analysis (2026-12-29)
프로젝트 루트에서 실행한다.
```bash
D=data/research/title_analysis/2026-12-29
S=docs/research/title_analysis/scripts
python $S/fetch.py $D/posts.json                     # 수집 (블로그 ID를 뒤에 붙이면 다른 블로그도 수집)
python $S/analyze.py $D/posts.json $D/stats.json      # 길이·특수문자·후킹 타입·구조 집계 → 보고서 §1~§7
python $S/hook_subtypes.py $D/posts.json              # 후킹 세부 타입 비교 → topics/entertain/write/TITLE_RULES.md §2 수치
```
- 수집은 그날의 최신 글 300개라서, 다시 수집하면 결과가 달라진다. 비교할 때는 날짜 폴더를 새로 만든다.

### post_structure (2026-12-29)
프로젝트 루트에서 실행한다. 표본은 title_analysis의 `posts.json`에서 고른다.
```bash
D=data/research/post_structure/2026-12-29
S=docs/research/post_structure/scripts
python $S/fetch.py data/research/title_analysis/2026-12-29/posts.json $D   # 표본 선정 + 본문 HTML 수집 (이미지 파일은 받지 않음, 이미 받은 HTML은 건너뜀)
python $S/parse.py $D                                                       # SE 컴포넌트 파싱 → posts_parsed.json
python $S/analyze.py $D > $D/summary.txt                                    # 글별 지표·집계 → stats.json
python $S/tables.py $D                                                      # 보고서 표 → tables.md
```
- HTML을 다시 받으면 그사이 글이 수정됐을 수 있다. 같은 집계를 재현하려면 `html/`을 그대로 두고 parse 이후만 실행한다.
