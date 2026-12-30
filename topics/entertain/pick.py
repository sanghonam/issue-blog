# -*- coding: utf-8 -*-
"""연예 주제 — 고르는 기준 (DESIGN §5 Stage 4, §9.3).
기본 배점·논란 0.9배 목록·회차 줄거리 제외. 예전 stages/stage04_merge/score.py에 있던 값을 그대로 옮김(2026-12-30).
계산 방법(score_issue·select_issues 등)은 공통이라 score.py에 남는다."""
from __future__ import annotations

import re
from typing import Any

DEFAULT_SCORING: dict[str, Any] = {
    "heat_weights": {"reach": 40, "spread": 25, "velocity": 20, "substance": 15},
    "pick_weights": {"heat": 0.6, "opportunity": 0.4},
    "candidate_ratio": 4,
    "anchor_ratio": 0.4,
    # Reach 채널별 배점 (1위 기준). 2026-12-29 sympathy 10 → 20
    "reach_weights": {"most_viewed": 40, "five_minutes": 15, "sympathy": 20, "trend": 15},
    "blog_point": 5,
    "press_point": 2.5,
    # 2026-12-30: 이슈가 처음 터진 시각(가장 이른 기사·글) 기준 신선도. 후속 기사 하나만 새로 나와도
    # '최신 항목'은 새것이라, 하루 지난 이슈가 계속 화제성 상위로 잡혔다.
    "old_onset_hours": 24,   # 처음 터진 지 이 시간 넘으면 old_onset 감점
    "old_onset_penalty": 20,
    "max_onset_hours": 48,   # 이 시간 넘으면 후보 풀에서 아예 뺌
    # 2026-12-30: 논란·사건 이슈는 선정 점수 0.9배. 근거: 홈판 연예 글 0%, 반응 상위 글 2%(하위 16%)
    "negative_events": ["논란", "사건사고", "법적분쟁"],
    "negative_factor": 0.9,
}


# 2026-12-30: 드라마·예능 회차 줄거리 이슈는 후보에서 뺌. 근거: 같은 블로그 안에서 홈판에 뜬 글 0%(안 뜬 글 17%)
# 회차 표시(N회·N화·최종회·회차)나 줄거리·결말이 제목에 있으면 회차 이슈. 시청률 기록 이슈는 남김
_EPISODE = re.compile(r"\d+\s*(회|화)(?!\s*(연속|째|만에|이상|우승|수상|차|장|식|사))|최종회|회차|줄거리|결말")  # '3회 연속' 같은 횟수는 빼고
EPISODE_KEEP_EVENTS = {"시청률"}


def is_episode_recap(issue: dict[str, Any]) -> bool:
    from stages.stage04_merge.score import main_event  # 공통 계산 (서로 불러오기 피해 함수 안에서)

    return bool(_EPISODE.search(issue.get("title") or "")) and main_event(issue) not in EPISODE_KEEP_EVENTS
