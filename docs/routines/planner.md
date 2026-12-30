> **2026-12-31부터 쓰지 않음 (안 A).** 무인 실행에서 예약 바꾸기(`update_scheduled_task`)가 사람 승인에 막혀서 루틴을 껐다. 지금은 실행 루틴이 매일 고정 시각에 깨고 `run_once.py --slot N`이 그날 시각까지 기다린다 ([`run.md`](run.md), `docs/OPERATIONS.md` §2). 아래는 옛 지시문 보관.

이슈 블로그 자동 발행의 그날 실행 시각을 정한다. 모든 보고는 한국어로 쓴다.

작업 폴더: C:\Users\biosi\OneDrive\바탕 화면\issue_blog

1. Bash로 이 폴더에서 `python -X utf8 stages/stage07_publish/schedule.py --date today --json`을 실행한다.
   출력은 시각 순서로 된 JSON 배열이다: [{"slot": 1~9, "window": "새벽|오전|오후|밤", "at": "YYYY-MM-DDTHH:MM:00+09:00", "past": true|false}]
   규칙(settings.yaml settings.publish.runs): 새벽 4번, 오전 2번, 오후 2번, 밤(20~23시) 1번. 같은 구간 안에서는 시(hour)가 겹치지 않는다.
2. 배열의 항목마다 update_scheduled_task를 부른다.
   - taskId는 "issue-blog-run-<slot>"(slot 1~9)
   - fireAt에는 그 항목의 at 값을 그대로 넣는다
   - past가 true인 항목(이미 지난 시각)은 건너뛴다
   - 다른 값(프롬프트, 모델 등)은 바꾸지 않는다
3. list_scheduled_tasks로 issue-blog-run-1~9의 다음 실행 시각을 확인한다. 정한 시각 9개를 한 줄로 보고한다.

하지 말 것:
- 새 예약 작업을 만들거나 지우기
- 발행 명령 실행
- 코드 수정, 커밋
