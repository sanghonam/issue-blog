# SETUP — 다른 PC에서 처음 실행하기

> 저장소에는 **코드·설정·문서만** 있다. 실행 결과(`out/`), 캐시·사진 이력(`data/`), 계정 목록(`publish_accounts.yaml`), 키(`.env`)는 올라가지 않는다.
> 결과는 실행하면 다시 생긴다. 사진 사용 이력(`data/images/`)도 새로 쌓인다.

## 1. 준비물

| 무엇 | 왜 | 확인 |
| --- | --- | --- |
| Python 3.12 | 파이프라인 | `python --version` |
| Claude Code (로그인된 상태) | 글 추출·작성·검수를 `claude -p`로 부름 (API 키 불필요) | `claude --version` |
| ego lite + `ego-browser` | 사진 찾기·네이버 글쓰기 | `ego-browser skill` |
| Claude 데스크톱 앱 | 자동 발행 루틴(예약 작업) | 앱 왼쪽 메뉴 → 루틴 |

## 2. 받기·설치

```powershell
git clone https://github.com/sanghonam/issue-blog.git
cd issue-blog
git checkout stage03-cluster
pip install -r requirements.txt
python -m pytest -q
```

## 3. 이 PC 전용 파일 만들기 (커밋하지 않음)

1. **계정 목록**: `publish_accounts.example.yaml`을 `publish_accounts.yaml`로 복사해 채운다.
   - `blog_id`: 네이버 블로그 주소의 아이디 (예: `happy-style`)
   - `ego_profile`: ego lite 프로필 이름. **PC마다 다를 수 있다** — ego lite에서 각 프로필에 네이버 로그인 후 이름 확인
   - `category`: 발행 카테고리 (예: `스타·연예`)
2. **`.env`** (선택): `.env.example`을 복사. `claude` 실행 파일을 못 찾을 때만 `CLAUDE_BIN`을 채운다.
3. **네이버 로그인**: ego lite의 각 프로필에서 사람이 직접 로그인해 둔다 (스크립트는 로그인하지 않는다).

## 4. 한 번 돌려 보기

```powershell
python -X utf8 stages/stage07_publish/run_once.py --mode save
```

`--mode save`는 임시저장까지만 한다(발행 안 함). 결과: `out/entertain/<날짜>/runs/*.json`, 임시저장 글은 각 블로그 글쓰기 화면에서 확인.
발행 방식 기본값은 `settings.yaml`의 `settings.publish.mode` (`now` 즉시 발행).

## 5. 자동 발행 루틴 다시 등록

루틴은 앱(이 PC의 `~/.claude/scheduled-tasks/`)에 저장돼 저장소로 따라오지 않는다. 새 PC에서 Claude Code에게 아래처럼 부탁하면 된다.

> docs/routines/run.md 와 planner.md 로 루틴 등록해줘. 발행 9개(issue-blog-run-1~9, 한 번짜리) + 매일 00:20 계획 1개(issue-blog-planner).

- 프롬프트 원문: [`docs/routines/run.md`](routines/run.md)(발행 한 번), [`docs/routines/planner.md`](routines/planner.md)(그날 시각 정하기)
- **프롬프트 안 "작업 폴더" 경로를 새 PC의 경로로 바꾼다.**
- 등록 뒤 각 루틴 편집에서 **🛡 권한을 "자동"으로**, **워크트리는 끔**(발행 기록 `out/`을 같이 써야 함).
- 시각 규칙: `settings.yaml` `settings.publish.runs` (새벽 4·오전 2·오후 2·밤 1, 구간 안에서 시 안 겹침. 밤 1은 2026-12-30 추가).
- 앱이 켜져 있고 PC가 깨어 있어야 돈다.

## 설정 파일 위치 (2026-12-30 주제별 구조)

주제(연예, 나중에 스타 패션 …)를 붙일 수 있게 폴더를 나눴다. 설계: `docs/DESIGN.md` §9.

| 고칠 것 | 파일 |
|---|---|
| LLM 모델·발행 방식·발행 시각 등 공통 설정 | `settings.yaml` |
| 연예 소스 블로그·수집·점수 설정 | `topics/entertain/topic.yaml` |
| 연예 글 제목·본문 규칙 (작성 프롬프트에 그대로 들어감) | `topics/entertain/write/TITLE_RULES.md`, `BODY_RULES.md` |

- 명령은 그대로다. `run_once.py`는 기본이 연예(`--topic entertain`)다.
- 결과물·캐시는 주제 폴더 안: `out/<주제>/<날짜>/`, `data/cache/<주제>/` (연예 `out/entertain/…`). 발행 기록도 `out/entertain/<날짜>/publish/`.
- 계정마다 주제를 정하려면 `publish_accounts.yaml`의 계정에 `topic:`을 쓴다(없으면 연예).

## 주제별 구조 합치기 (한 번만, 2026-12-30)

`claude/topic-structure-*` 브랜치를 루틴이 도는 폴더에 합치는 순서. 하루 9번 실제 발행 중이므로 **회차 사이 빈 시간**에 하고, **1~8을 한 번에 끝낸다**(중간에 회차가 돌면 결과물이 예전 위치와 새 위치로 갈림).

1. **빈 시간 고르기**: `issue-blog-run-1~9`의 다음 실행 시각을 보고, 다음 회차까지 40분 이상 남은 때를 고른다(한 회차는 20~30분).
2. **도는 회차 없음 확인**: 작업 폴더에 `data/run_once.lock`이 **없어야** 한다. 있으면 앞 회차가 도는 중이니 기다린다.
   ```powershell
   Test-Path data/run_once.lock
   ```
3. **사용자 수정분 확인**: `git status`로 커밋 안 된 수정을 본다.
   - `sources.yaml`을 손으로 고친 게 있으면, 합친 뒤 그 값을 `settings.yaml`(공통) 또는 `topics/entertain/topic.yaml`(연예)에 옮긴다. 합치면 `sources.yaml`은 없어진다.
   - `docs/TITLE_RULES.md`·`BODY_RULES.md` 수정분은 `topics/entertain/write/` 같은 이름 파일로 옮긴다.
   - `docs/WORKFLOW.md`는 이 브랜치가 건드리지 않았으므로 수정분이 있어도 합치기에 걸리지 않는다. 합친 뒤 표의 `sources.yaml` 한 줄만 `topics/entertain/topic.yaml`(공통 설정은 `settings.yaml`)로 바꾼다.
4. **합치기**: `stage03-cluster`에서 브랜치를 합친다.
   ```powershell
   git merge --no-ff claude/topic-structure-63a3ae
   ```
5. **기록 옮기기**: 예전 위치(`out/<날짜>/`, `data/cache/{extract,news,raw}/`)를 주제 폴더로 옮긴다. 먼저 미리보기로 목록을 보고, 맞으면 `--apply`.
   ```powershell
   python -X utf8 tools/move_to_topic_dirs.py
   ```
   ```powershell
   python -X utf8 tools/move_to_topic_dirs.py --apply
   ```
   - 지우는 것 없이 폴더 이름만 옮긴다. 회차가 도는 중이면(잠금 있음) 종료 코드 3으로 거부, 옮길 곳에 이미 있으면 종료 코드 2로 하나도 안 옮긴다.
   - 옮겨야 "최근 3일 쓴 이슈 빼기"와 추출 캐시(LLM 다시 안 부름)가 이어진다.
6. **루틴 프롬프트 바꾸기**: 발행 루틴 9개(`issue-blog-run-1~9`)의 프롬프트를 [`docs/routines/run.md`](routines/run.md) 지금 내용으로 바꾼다. 바뀐 곳은 결과 보고에서 읽는 경로 한 군데(`out/<오늘 날짜>/runs/` → `out/entertain/<오늘 날짜>/runs/`)다. Claude Code에게 이렇게 부탁하면 된다.
   > issue-blog-run-1~9 프롬프트를 docs/routines/run.md 내용으로 바꿔줘. 실행 시각·다른 설정은 그대로.
   - 계획 루틴(`issue-blog-planner`)은 부르는 명령(`schedule.py`)이 그대로라 안 바꿔도 된다(설명 문구만 `sources.yaml` → `settings.yaml`).
   - 확인: 각 루틴 프롬프트에 `out/entertain/`이 들어갔는지, 다음 실행 시각이 그대로인지.
7. **테스트**: 전체가 통과해야 한다(436 passed, 1 skipped 기준).
   ```powershell
   python -m pytest -q
   ```
8. **임시저장 시험 1번**: 발행하지 않고 임시저장까지만. test1 계정 글쓰기 화면에서 임시저장 글을 확인한다.
   ```powershell
   python -X utf8 stages/stage07_publish/run_once.py --mode save
   ```
   - 확인할 것: 종료 코드 0, `out/entertain/<오늘>/runs/` 최신 json에 단계가 다 있음, `out/entertain/<오늘>/run.log` 시작 줄이 `sources=…settings.yaml`, `out/<오늘>/`(예전 위치)이 새로 생기지 않음.
   - 이 시험 글도 오늘 쓴 이슈로 기록된다(예전과 같음).
9. **문제가 있으면 되돌리기**: 다음 회차 전에 되돌린다. 되돌리면 `sources.yaml`도 돌아온다.
   - 합치는 중(충돌 등): `git merge --abort`
   - 합친 뒤: 합친 커밋을 거꾸로 적용하는 새 커밋을 만든다(커밋 안 된 수정은 그대로 남음). `git reset --hard`는 커밋 안 된 수정까지 지우므로 쓰지 않는다.
   ```powershell
   git revert -m 1 HEAD
   ```
   - 5에서 옮긴 기록은 손으로 되돌린다: `out/entertain/<날짜>/` → `out/<날짜>/`, `data/cache/entertain/*` → `data/cache/*`.
   - 6에서 바꾼 루틴 프롬프트도 경로를 `out/<오늘 날짜>/runs/`로 되돌린다.

- 합친 뒤 잠금 파일 위치(`data/run_once.lock`)와 사진 저장소(`data/images/`)는 그대로다.
