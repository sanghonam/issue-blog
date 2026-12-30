# -*- coding: utf-8 -*-
"""Stage 04 score — 이슈별 화제성(Heat)·진입 기회(Opportunity) 계산과 비율 선별.

설계: docs/DESIGN.md §5 Stage 4 (① Heat ② Opportunity ③ 화제성 관문 + 비율 슬롯)

계산 못 하는 항목(2026-12-29): 랭킹 상승폭(스냅샷 1회) → 0.
시각이 날짜만 있는 기사(`T00:00:00`)는 경과 시간 계산에서 뺀다.
"""
from __future__ import annotations

import re
from datetime import datetime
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
BLOG_CAP = 15
PRESS_CAP = 10
MIN_TOKEN_LEN = 2


# ---------------------------------------------------------------------------
# 보조
# ---------------------------------------------------------------------------


def rank_score(rank: int | None, size: int = 30) -> float:
    """순위 → 0~1. 1위 = 1, size위 = 1/size, 범위 밖 = 0."""
    if not isinstance(rank, int) or rank < 1 or rank > size:
        return 0.0
    return (size + 1 - rank) / size


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()


def _parse(t: Any) -> datetime | None:
    if not isinstance(t, str) or not t:
        return None
    try:
        return datetime.fromisoformat(t)
    except ValueError:
        return None


def precise_times(times: list[str]) -> list[datetime]:
    """날짜만 있는 시각(자정 정각)은 뺀다."""
    out = []
    for t in times:
        dt = _parse(t)
        if dt is not None and not (dt.hour == 0 and dt.minute == 0 and dt.second == 0):
            out.append(dt)
    return out


def issue_tokens(issue: dict[str, Any]) -> set[str]:
    names = list(issue.get("headline_people") or []) + list(issue.get("people") or []) + \
        list(issue.get("groups") or []) + list(issue.get("works") or [])
    return {t for t in (_norm(n) for n in names) if len(t) >= MIN_TOKEN_LEN}


def trend_match(issue: dict[str, Any], keywords: list[dict[str, Any]]) -> tuple[int | None, str | None]:
    """이슈 이름 토큰이 트렌드 키워드 문자열에 포함되면 매칭. 가장 좋은 순위를 돌려준다."""
    tokens = issue_tokens(issue)
    best: tuple[int | None, str | None] = (None, None)
    for kw in keywords or []:
        text, rank = _norm(kw.get("keyword", "")), kw.get("rank")
        if not isinstance(rank, int) or not text:
            continue
        if any(tok in text for tok in tokens) and (best[0] is None or rank < best[0]):
            best = (rank, kw.get("keyword"))
    return best


def is_first_seen(issue: dict[str, Any], prev_issues: list[dict[str, Any]] | None) -> bool:
    """전날 이슈와 인물이 겹치지 않으면 오늘 첫 등장. 전날 데이터가 없으면 True."""
    if not prev_issues:
        return True
    mine = {_norm(p) for p in (issue.get("headline_people") or []) + (issue.get("people") or []) if p}
    for prev in prev_issues:
        theirs = {_norm(p) for p in (prev.get("headline_people") or []) + (prev.get("people") or []) if p}
        if mine & theirs:
            return False
    return True


# ---------------------------------------------------------------------------
# 점수
# ---------------------------------------------------------------------------


def onset_age_hours(issue: dict[str, Any], now: datetime | None) -> float | None:
    """이슈가 처음 터진 뒤 지난 시간 = 가장 이른 (시각까지 있는) 기사·글 기준."""
    times = precise_times(issue.get("item_times") or [])
    return (now - min(times)).total_seconds() / 3600 if (now and times) else None


def common_flags(issue: dict[str, Any], now: datetime | None, old_onset_hours: float = 24) -> list[str]:
    flags = []
    statuses = issue.get("statuses") or {}
    if statuses and set(statuses) <= {"루머"}:
        flags.append("rumor")
    if issue.get("item_count", 0) <= 1:
        flags.append("single_source")
    times = precise_times(issue.get("item_times") or [])
    if now is not None and times and (now - max(times)).total_seconds() > 24 * 3600:
        flags.append("stale")
    onset = onset_age_hours(issue, now)
    if onset is not None and onset > old_onset_hours:
        flags.append("old_onset")
    return flags


def score_issue(
    issue: dict[str, Any],
    *,
    now: datetime | None,
    trend_keywords: list[dict[str, Any]] | None = None,
    prev_issues: list[dict[str, Any]] | None = None,
    scoring: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """이슈에 heat·opportunity·breakdown·signals·momentum·flags를 붙여 돌려준다 (새 dict)."""
    cfg = {**DEFAULT_SCORING, **(scoring or {})}
    hw = {**DEFAULT_SCORING["heat_weights"], **(cfg.get("heat_weights") or {})}
    ch = issue.get("channel_best_rank") or {}
    r_most, r_five, r_symp = rank_score(ch.get("most_viewed")), rank_score(ch.get("five_minutes")), rank_score(ch.get("sympathy"))
    trend_rank, trend_kw = trend_match(issue, trend_keywords or [])
    t_trend = rank_score(trend_rank, size=20)
    blogs, press = int(issue.get("blog_count") or 0), int(issue.get("news_count") or 0)
    times = precise_times(issue.get("item_times") or [])
    age_h = (now - max(times)).total_seconds() / 3600 if (now and times) else None
    recent3 = sum(1 for t in times if now and 0 <= (now - t).total_seconds() <= 3 * 3600)
    first_seen = is_first_seen(issue, prev_issues)
    flags = common_flags(issue, now, float(cfg["old_onset_hours"]))
    penalty = 10 * ("rumor" in flags) + 5 * ("single_source" in flags) + 10 * ("stale" in flags) \
        + float(cfg["old_onset_penalty"]) * ("old_onset" in flags)
    onset_h = onset_age_hours(issue, now)

    # ① Heat
    rw = {**DEFAULT_SCORING["reach_weights"], **(cfg.get("reach_weights") or {})}
    reach = min(hw["reach"], rw["most_viewed"] * r_most + rw["five_minutes"] * r_five
                + rw["sympathy"] * r_symp + rw["trend"] * t_trend)
    spread = min(BLOG_CAP, cfg["blog_point"] * blogs) + min(PRESS_CAP, cfg["press_point"] * press)
    spread = min(hw["spread"], spread)
    fresh_pts = 0 if age_h is None else 12 if age_h <= 2 else 8 if age_h <= 6 else 4 if age_h <= 12 else 0
    velocity = min(hw["velocity"], fresh_pts + min(5, 2 * recent3) + 0)  # 랭킹 상승폭: 스냅샷 없음 → 0
    statuses = issue.get("statuses") or {}
    status_pts = 5 if "공식입장" in statuses else 2 if ({"보도", "의견/분석"} & set(statuses)) else 0
    substance = min(hw["substance"], (int(issue.get("importance") or 1) - 1) * 2 + status_pts
                    + (2 if int(issue.get("max_key_facts") or 0) >= 2 else 0))
    heat = max(0.0, min(100.0, reach + spread + velocity + substance - penalty))

    # ② Opportunity
    early = 0.0 if r_most > 0 else 20 * r_five + 10 * t_trend
    blog_edge = 25 * blogs / (blogs + press) if (blogs + press) else 0.0
    fresh = (10 if first_seen else 0) + (0 if age_h is None else 10 if age_h <= 2 else 5 if age_h <= 6 else 0)
    rise = 0.0  # 스냅샷 없음
    most = ch.get("most_viewed")
    saturation = -(20 if isinstance(most, int) and most <= 10 else 10 if isinstance(most, int) and most <= 30 else 0)
    saturation -= 10 if press >= 5 else 0
    opportunity = max(0.0, min(100.0, early + blog_edge + fresh + rise + saturation - penalty))

    signals = [f"entertain_{c}" for c in ("most_viewed", "five_minutes", "sympathy") if c in ch]
    if trend_rank is not None:
        signals.append("trend_keyword")
    if blogs:
        signals.append("blog")
    momentum = "급상승" if "five_minutes" in ch else "신규" if first_seen else "지속"

    out = dict(issue)
    out.update({
        "heat": round(heat, 1),
        "heat_breakdown": {"reach": round(reach, 1), "spread": round(spread, 1), "velocity": round(velocity, 1),
                           "substance": round(substance, 1), "penalty": penalty},
        "opportunity": round(opportunity, 1),
        "opportunity_breakdown": {"early": round(early, 1), "blog_edge": round(blog_edge, 1), "fresh": fresh,
                                  "rise": rise, "saturation": saturation, "common": -penalty},
        "signals": signals,
        "trend_keyword": {"rank": trend_rank, "keyword": trend_kw} if trend_rank is not None else None,
        "first_seen": first_seen,
        "latest_age_hours": round(age_h, 1) if age_h is not None else None,
        "onset_age_hours": round(onset_h, 1) if onset_h is not None else None,
        "momentum": momentum,
        "flags": flags,
    })
    return out


# ---------------------------------------------------------------------------
# 선별
# ---------------------------------------------------------------------------


def half_up(x: float) -> int:
    return int(x + 0.5)


def slot_counts(n: int, candidate_ratio: float, anchor_ratio: float) -> tuple[int, int]:
    """(후보 풀 크기, 대표 자리 수). 대표는 최소 1, 최대 n."""
    if n <= 0:
        return 0, 0
    pool = max(n, half_up(n * candidate_ratio))
    anchors = min(n, max(1, half_up(n * anchor_ratio)))
    return pool, anchors


# 2026-12-30: 드라마·예능 회차 줄거리 이슈는 후보에서 뺌. 근거: 같은 블로그 안에서 홈판에 뜬 글 0%(안 뜬 글 17%)
# 회차 표시(N회·N화·최종회·회차)나 줄거리·결말이 제목에 있으면 회차 이슈. 시청률 기록 이슈는 남김
_EPISODE = re.compile(r"\d+\s*(회|화)(?!\s*(연속|째|만에|이상|우승|수상|차|장|식|사))|최종회|회차|줄거리|결말")  # '3회 연속' 같은 횟수는 빼고
EPISODE_KEEP_EVENTS = {"시청률"}


def is_episode_recap(issue: dict[str, Any]) -> bool:
    return bool(_EPISODE.search(issue.get("title") or "")) and main_event(issue) not in EPISODE_KEEP_EVENTS


def main_event(issue: dict[str, Any]) -> str:
    """묶인 글들의 event_type 중 가장 많은 것."""
    et = issue.get("event_types") or {}
    return max(et, key=et.get) if et else ""


def pick_score(issue: dict[str, Any], weights: dict[str, float], cfg: dict[str, Any] | None = None) -> float:
    s = weights.get("heat", 0.6) * issue["heat"] + weights.get("opportunity", 0.4) * issue["opportunity"]
    if cfg and main_event(issue) in (cfg.get("negative_events") or []):
        s *= float(cfg.get("negative_factor", 1.0))
    return round(s, 1)


def _heat_key(i: dict[str, Any]) -> tuple:
    return (-i["heat"], -i["heat_breakdown"]["reach"], i.get("latest_age_hours") if i.get("latest_age_hours") is not None else 1e9)


def select_issues(issues: list[dict[str, Any]], n: int, scoring: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """화제성 관문 + 비율 슬롯으로 n개 선별. 반환: (정렬·id 부여된 이슈 전체, 선별 정보)."""
    cfg = {**DEFAULT_SCORING, **(scoring or {})}
    weights = {**DEFAULT_SCORING["pick_weights"], **(cfg.get("pick_weights") or {})}
    pool_size, anchor_n = slot_counts(n, float(cfg["candidate_ratio"]), float(cfg["anchor_ratio"]))
    scored = [dict(i, pick_score=pick_score(i, weights, cfg)) for i in issues]
    max_onset = float(cfg["max_onset_hours"])
    too_old = lambda i: (i.get("onset_age_hours") or 0) > max_onset  # noqa: E731 — 처음 터진 지 오래된 이슈는 후보에서 뺌
    by_heat = sorted((i for i in scored if not too_old(i) and not is_episode_recap(i)), key=_heat_key)
    pool = by_heat[:pool_size]
    anchors = pool[:anchor_n]
    rest = sorted(pool[anchor_n:], key=lambda i: (-i["pick_score"], _heat_key(i)))[: max(0, n - len(anchors))]
    chosen = anchors + rest
    chosen_ids = {id(i) for i in chosen}
    pool_ids = {id(i) for i in pool}
    anchor_ids = {id(i) for i in anchors}
    for i in scored:
        if id(i) in anchor_ids:
            i["role"] = "anchor"
        elif i["opportunity_breakdown"]["early"] > 0:
            i["role"] = "rising"
        elif i.get("news_count", 0) == 0 and i.get("blog_count", 0) >= 2:
            i["role"] = "niche"
        else:
            i["role"] = "pick"
        i["in_pool"] = id(i) in pool_ids
        if too_old(i):
            i["flags"] = list(i.get("flags") or []) + ["expired"]
        if is_episode_recap(i):
            i["flags"] = list(i.get("flags") or []) + ["episode"]
        i["selected"] = id(i) in chosen_ids
        i["post_order"] = None
    for order, i in enumerate(chosen, start=1):
        i["post_order"] = order
    others = sorted((i for i in scored if not i["selected"]), key=lambda i: (-i["pick_score"], _heat_key(i)))
    final = chosen + others
    width = max(2, len(str(len(final))))
    final = [{"id": f"i{k:0{width}d}", "rank": k, **i} for k, i in enumerate(final, start=1)]
    info = {"posts_per_day": n, "pool_size": min(pool_size, len(scored)), "anchor_slots": len(anchors),
            "other_slots": len(rest), "pick_weights": weights, "candidate_ratio": cfg["candidate_ratio"],
            "anchor_ratio": cfg["anchor_ratio"]}
    return final, info


def simple_sum_pick(issues: list[dict[str, Any]], n: int, weights: dict[str, float] | None = None) -> list[dict[str, Any]]:
    """비교용: 관문 없이 pick_score 단순 합산 상위 n개."""
    w = {**DEFAULT_SCORING["pick_weights"], **(weights or {})}
    return sorted(issues, key=lambda i: (-pick_score(i, w), _heat_key(i)))[:n]
