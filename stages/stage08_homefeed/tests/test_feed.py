from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage08_homefeed import feed  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def load_session():
    return json.loads((FIX / "homefeed_session.json").read_text(encoding="utf-8"))


def test_parse_session_cards_and_positions():
    rows = feed.parse_session(load_session(), snapshot_id="S1", source="anon",
                              collected_at="2026-12-30T02:00:00+09:00")
    assert [r["pos"] for r in rows] == [1, 2, 3, 4, 5]
    assert [r["page"] for r in rows] == [1, 1, 1, 1, 2]
    post = rows[0]
    assert post["kind"] == "blog_post"
    assert (post["blog_id"], post["log_no"]) == ("starblog", 224535444146)
    assert post["retriever"] == "rising_content"
    assert post["searched_keyword"] == "가짜배우사건"
    assert post["created_at"] == "2026-12-29T15:50:00+09:00"
    assert post["image_count"] == 2
    assert post["crop_ratios"] == ["1x1", "3x4"]
    assert post["session_id"] == "SESS1"


def test_module_cards_ad_and_shortents_topics():
    rows = feed.parse_session(load_session(), snapshot_id="S1", source="anon", collected_at="x")
    ad, topics = rows[1], rows[2]
    assert ad["code"] == "ad" and "kind" not in ad
    assert topics["topics"][0]["keyword"] == "가짜 배우 결혼"
    assert topics["topics"][0]["category"] == "엔터"
    assert topics["topics"][0]["created_at"].startswith("2026-12-29T")


def test_clip_and_influencer_kinds():
    rows = feed.parse_session(load_session(), snapshot_id="S1", source="anon", collected_at="x")
    clip, inf = rows[3], rows[4]
    assert clip["kind"] == "clip" and clip["blog_id"] is None
    assert clip["summary"].startswith("클립 설명")
    assert inf["kind"] == "influencer_post"
    assert (inf["blog_id"], inf["log_no"]) == ("influ", 224533650672)


def test_next_params_until_last_page():
    p1, p2 = load_session()
    nxt = feed.next_params(p1)
    assert nxt["sessionId"] == "SESS1" and nxt["page"] == 2 and nxt["nextCursor"] == 13
    assert feed.next_params(p2) is None
    assert "sessionId=SESS1" in feed.page_url(nxt)


def test_ts_to_iso_seconds_and_millis():
    assert feed.ts_to_iso(1798527000) == feed.ts_to_iso(1798527000000)
    assert feed.ts_to_iso(None) is None and feed.ts_to_iso("bad") is None


def test_parse_section_list_and_top():
    rows = feed.parse_section_list((FIX / "section_list.txt").read_text(encoding="utf-8"),
                                   directory_seq=12, collected_at="t", page_no=3)
    assert len(rows) == 2
    r = rows[0]
    assert r["directory_name"] == "스타·연예인" and r["list"] == "list" and r["page"] == 3
    assert (r["blog_id"], r["log_no"], r["like"], r["comment"]) == ("starblog", 224535751927, 159, 4)
    assert r["added_at"].startswith("2026-12-29T") and r["thumb_count"] == 2
    top = feed.parse_section_list((FIX / "section_top.txt").read_text(encoding="utf-8"),
                                  directory_seq=12, collected_at="t", page_no=1, top=True)
    assert top[0]["list"] == "top" and top[0]["blog_id"] == "topblog"
