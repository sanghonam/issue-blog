# -*- coding: utf-8 -*-
"""연예 주제 — Stage 5 검사 기준값 (docs/REVIEW_RULES.md, TITLE_RULES.md §1-1·§3·§4·§6, §9.3).
검사 방법(body_check·title_check·pick_title)은 공통이라 stages/stage05_render/checks.py에 남는다.
예전 checks.py에 있던 값을 그대로 옮김(2026-12-30)."""
from __future__ import annotations

# B-2 길이 (공백 제외)
LEN_OK = (1000, 1400)
LEN_WARN_MIN = 800
LEN_SHORT_OK = 600       # 재료가 원문 2건 이하면 짧은 글 허용 (REVIEW_RULES §6-2)

# 제목
TITLE_LEN = (25, 40)
BROADCAST_EVENTS = {"예능", "방송발언", "작품출연", "작품공개", "시청률", "수상"}
HEAVY_EVENTS = {"사건사고", "사망", "건강"}
# TITLE_RULES §4: event_type → (1순위, 2순위)
TYPE_TABLE = {
    **dict.fromkeys(["열애", "결혼", "임신출산"], ("T1", "T3")),
    **dict.fromkeys(["결별", "이혼"], ("T2", "T1")),
    **dict.fromkeys(["근황", "가족", "자녀", "예능", "방송발언", "SNS"], ("T2", "T3")),
    **dict.fromkeys(["캐스팅", "작품출연"], ("T5", "T6")),
    **dict.fromkeys(["작품공개", "시청률"], ("T7", "T6")),
    **dict.fromkeys(["수상", "차트기록"], ("T6", "T4")),
    **dict.fromkeys(["컴백", "신곡", "앨범"], ("T4", "T1")),
    "기부선행": ("T1", "T4"),
    **dict.fromkeys(["사건사고", "사망", "건강"], ("T8", "T8")),
}
TYPE_BONUS = {"T2": 3, "T3": 3, "T1": 2, "T6": 2, "T4": 2, "T5": 1, "T7": 0, "T8": 0}
# 누구나 아는 장수 프로그램 줄임말만 허용 (TITLE_RULES §1-1)
WORK_ALIASES = {"슈퍼맨이돌아왔다": ["슈돌"], "나혼자산다": ["나혼산"], "미운우리새끼": ["미우새"]}
