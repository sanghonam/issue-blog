# -*- coding: utf-8 -*-
"""Stage 04 Step 2 테스트: Heat·Opportunity·비율 선별."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST  # noqa: E402
from stages.stage04_merge import score as sc  # noqa: E402

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=KST)


def iss(**over):
    d = {"cluster_ids": ["c01"], "title": "t", "headline_people": ["옥순"], "people": ["옥순", "영호"], "groups": [],
         "works": ["나는 솔로"], "statuses": {"보도": 1}, "importance": 3, "max_key_facts": 3, "item_count": 2,
         "blog_count": 1, "news_count": 1, "channel_best_rank": {}, "item_times": ["2026-12-29T09:00:00+09:00"]}
    d.update(over)
    return d


def test_rank_score():
    assert sc.rank_score(1) == 1 and sc.rank_score(30) == 1 / 30 and sc.rank_score(31) == 0 and sc.rank_score(None) == 0
    assert sc.rank_score(1, size=20) == 1


def test_trend_match_and_first_seen():
    kws = [{"rank": 2, "keyword": "나는솔로 31기 옥순 영호와 갈등"}, {"rank": 9, "keyword": "옥순 근황"}]
    assert sc.trend_match(iss(), kws) == (2, "나는솔로 31기 옥순 영호와 갈등")
    assert sc.trend_match(iss(people=["A"], headline_people=["A"], works=[]), kws) == (None, None)  # 1글자 토큰은 무시
    assert sc.is_first_seen(iss(), None) is True
    assert sc.is_first_seen(iss(), [{"people": ["영호"]}]) is False
    assert sc.is_first_seen(iss(), [{"people": ["임영웅"]}]) is True


def test_heat_parts():
    i = sc.score_issue(iss(channel_best_rank={"most_viewed": 1, "sympathy": 1}, blog_count=5, news_count=6,
                           statuses={"공식입장": 2, "보도": 1}, importance=5), now=NOW)
    b = i["heat_breakdown"]
    assert b["reach"] == 40                      # 40+20 → 상한 40
    assert b["spread"] == 25                     # 블로그 15(상한) + 언론사 10(상한)
    assert b["velocity"] == 12 + 2               # 1시간 전 12 + 최근 3h 1건 2
    assert b["substance"] == 15                  # (5-1)*2 + 5 + 2 = 15
    assert i["heat"] == 94 and i["momentum"] == "신규"
    assert "entertain_most_viewed" in i["signals"] and "blog" in i["signals"]


def test_penalties_and_date_only_times():
    i = sc.score_issue(iss(statuses={"루머": 1}, item_count=1, item_times=["2026-12-27T09:00:00+09:00"]), now=NOW)
    assert set(i["flags"]) == {"rumor", "single_source", "stale", "old_onset"} and i["heat_breakdown"]["penalty"] == 45
    j = sc.score_issue(iss(item_times=["2026-12-29T00:00:00+09:00"]), now=NOW)  # 날짜만 → 경과시간 모름
    assert j["latest_age_hours"] is None and j["heat_breakdown"]["velocity"] == 0 and "stale" not in j["flags"]


def test_opportunity_parts():
    rising = sc.score_issue(iss(channel_best_rank={"five_minutes": 1}, blog_count=3, news_count=1), now=NOW)
    ob = rising["opportunity_breakdown"]
    assert ob["early"] == 20 and ob["blog_edge"] == 18.8 and ob["fresh"] == 20 and ob["saturation"] == 0
    assert rising["momentum"] == "급상승"
    hot = sc.score_issue(iss(channel_best_rank={"most_viewed": 3, "five_minutes": 1}, news_count=6, blog_count=0), now=NOW)
    hb = hot["opportunity_breakdown"]
    assert hb["early"] == 0 and hb["saturation"] == -30 and hb["blog_edge"] == 0


def test_slot_counts_by_ratio():
    assert sc.slot_counts(5, 4, 0.4) == (20, 2)
    assert sc.slot_counts(10, 4, 0.4) == (40, 4)
    assert sc.slot_counts(20, 4, 0.4) == (80, 8)
    assert sc.slot_counts(1, 4, 0.1) == (4, 1)
    assert sc.slot_counts(0, 4, 0.4) == (0, 0)


def _scored(name, heat, opp, early=0.0, news=1, blogs=1):
    return {"title": name, "heat": heat, "opportunity": opp, "news_count": news, "blog_count": blogs,
            "heat_breakdown": {"reach": heat / 2}, "opportunity_breakdown": {"early": early}, "latest_age_hours": 1.0}


def test_low_heat_high_opportunity_outside_pool_is_not_selected():
    issues = [_scored("hot", 80, 10), _scored("warm", 60, 20), _scored("cool", 50, 30), _scored("niche", 30, 90, blogs=3, news=0)]
    # 단순 합산이면 niche(54)가 hot(52)을 앞선다
    assert [i["title"] for i in sc.simple_sum_pick(issues, 2)] == ["niche", "hot"]
    final, info = sc.select_issues(issues, 1, {"candidate_ratio": 3, "anchor_ratio": 0.4})
    assert info["pool_size"] == 3 and info["anchor_slots"] == 1
    sel = [i for i in final if i["selected"]]
    assert [i["title"] for i in sel] == ["hot"]
    niche = next(i for i in final if i["title"] == "niche")
    assert niche["in_pool"] is False and niche["selected"] is False and niche["role"] == "niche"


def test_select_orders_anchor_then_pick_score_and_ids():
    issues = [_scored(f"h{k}", 90 - k * 5, k * 10, early=1.0 if k == 4 else 0.0) for k in range(8)]
    final, info = sc.select_issues(issues, 5, {"candidate_ratio": 1.4, "anchor_ratio": 0.4})
    assert info["pool_size"] == 7 and info["anchor_slots"] == 2 and info["other_slots"] == 3
    sel = [i for i in final if i["selected"]]
    assert [i["title"] for i in sel[:2]] == ["h0", "h1"] and all(i["role"] == "anchor" for i in sel[:2])
    # 나머지는 풀(h2~h6) 안에서 0.6*heat+0.4*opp 순: h6=60, h5=59, h4=58, h3=57, h2=56
    assert [i["title"] for i in sel[2:]] == ["h6", "h5", "h4"] and sel[4]["role"] == "rising"
    assert [i["post_order"] for i in sel] == [1, 2, 3, 4, 5]
    assert final[0]["id"] == "i01" and final[5]["title"] == "h7"  # 풀 밖이지만 비선별 중 pick_score 1위(61)
    assert final[5]["in_pool"] is False and final[5]["selected"] is False and final[-1]["title"] == "h2"


def test_sympathy_weight_and_config_override():
    only_symp = sc.score_issue(iss(channel_best_rank={"sympathy": 1}), now=NOW)
    assert only_symp["heat_breakdown"]["reach"] == 20
    low = sc.score_issue(iss(channel_best_rank={"sympathy": 1}), now=NOW, scoring={"reach_weights": {"sympathy": 10}})
    assert low["heat_breakdown"]["reach"] == 10


def test_old_onset_uses_first_article_not_latest():
    # 2026-12-30: 하루 지난 이슈에 후속 기사 하나가 새로 붙으면 '최신 항목'은 새것 → 처음 터진 시각으로 판단
    old = sc.score_issue(iss(item_times=["2026-12-28T08:00:00+09:00", "2026-12-29T09:30:00+09:00"]), now=NOW)
    assert old["latest_age_hours"] == 0.5 and old["onset_age_hours"] == 26.0
    assert "old_onset" in old["flags"] and "stale" not in old["flags"] and old["heat_breakdown"]["penalty"] == 20
    new = sc.score_issue(iss(item_times=["2026-12-29T01:00:00+09:00", "2026-12-29T09:30:00+09:00"]), now=NOW)
    assert "old_onset" not in new["flags"] and new["onset_age_hours"] == 9.0


def test_select_drops_expired_from_pool():
    mk = lambda t: sc.score_issue(iss(channel_best_rank={"most_viewed": 1}, item_times=t), now=NOW)  # noqa: E731
    fresh = mk(["2026-12-29T08:00:00+09:00"])
    expired = mk(["2026-12-26T08:00:00+09:00", "2026-12-29T09:50:00+09:00"])  # 처음 터진 지 74시간
    out, _ = sc.select_issues([expired, fresh], 2)
    ex = next(i for i in out if i["onset_age_hours"] > 48)
    assert not ex["in_pool"] and not ex["selected"] and "expired" in ex["flags"]
    assert next(i for i in out if i["onset_age_hours"] < 48)["selected"]


def test_negative_event_pick_score_lowered_2026_12_30():
    # h6(60)·h5(59)가 남은 자리 1·2위인데 h6이 논란이면 0.9배(54) → h5·h4·h3 다음으로 밀림
    issues = [_scored(f"h{k}", 90 - k * 5, k * 10) for k in range(8)]
    issues[6]["event_types"] = {"논란": 2, "SNS": 1}
    final, _ = sc.select_issues(issues, 5, {"candidate_ratio": 1.4, "anchor_ratio": 0.4})
    sel = [i["title"] for i in final if i["selected"]]
    assert sel[2:] == ["h5", "h4", "h3"]
    assert next(i for i in final if i["title"] == "h6")["pick_score"] == 54.0
    # 대표 자리(화제성 상위)는 논란이어도 그대로
    issues[0]["event_types"] = {"사건사고": 1}
    final, _ = sc.select_issues(issues, 5, {"candidate_ratio": 1.4, "anchor_ratio": 0.4})
    assert [i["title"] for i in final if i["selected"]][0] == "h0"


def test_episode_recap_excluded_2026_12_30():
    ep = lambda t, e: {"title": t, "event_types": {e: 1}}  # noqa: E731
    assert sc.is_episode_recap(ep("'전설의 사내' 22회, 무명전설 TOP7 연말 대상 무대", "예능"))
    assert sc.is_episode_recap(ep("'사랑이 온다' 44회 방송일 정리", "작품공개"))
    assert sc.is_episode_recap(ep("○○ 최종회 결말, 주인공 정체 밝혀져", "작품공개"))
    assert not sc.is_episode_recap(ep("'두번째 시그널' 최종회 시청률 7.4%로 종영", "시청률"))  # 시청률 기록은 남김
    assert not sc.is_episode_recap(ep("이효리, 3회 연속 대상 후보", "수상"))  # 횟수는 회차 아님
    assert sc.is_episode_recap(ep("'나는 솔로' 230화에서 옥순 선택", "예능"))
    assert not sc.is_episode_recap(ep("김민, 연예대상 신인상 수상 소감", "수상"))
    issues = [_scored("hot", 90, 10), _scored("warm", 60, 20), _scored("cool", 50, 30)]
    issues[0]["title"] = "○○ 7회 줄거리"
    issues[0]["event_types"] = {"작품공개": 1}
    final, _ = sc.select_issues(issues, 1, {"candidate_ratio": 3, "anchor_ratio": 0.4})
    hot = next(i for i in final if i["title"] == "○○ 7회 줄거리")
    assert hot["selected"] is False and hot["in_pool"] is False and "episode" in hot["flags"]
    assert [i["title"] for i in final if i["selected"]] == ["warm"]
