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

> docs/routines/run.md 로 루틴 등록해줘. 발행 9개(issue-blog-run-1~9, 매일 반복, 시각은 schedule.fire_times, 프롬프트의 `--slot 1`은 루틴 번호로).

- 프롬프트 원문: [`docs/routines/run.md`](routines/run.md)(발행 한 번). 계획 루틴(`planner.md`)은 2026-12-31부터 쓰지 않는다
- 반복 시각: 1~9번 차례로 `45 0`, `45 1`, `45 2`, `45 3`, `45 8`, `45 9`, `45 12`, `45 13`, `45 19` (cron 분·시, 매일)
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

## 주제별 구조 되돌리는 법 (2026-12-30 합침)

주제별 구조는 `stage03-cluster`에 합쳐 끝났다(합친 커밋 `e6d167e`). 되돌려야 하면 그 합친 커밋을 거꾸로 적용하고(`git revert -m 1 e6d167e`, 그 뒤 커밋이 있으면 충돌을 살핀다), 옮긴 기록(`out/entertain/` → `out/`)과 루틴 프롬프트 경로도 되돌린다.
자세한 순서는 [`docs/archive/topic_structure_merge_2026-12-30.md`](archive/topic_structure_merge_2026-12-30.md) 9번.
