from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage08_homefeed import analyze as an  # noqa: E402
from stages.stage08_homefeed.post import parse_post  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
BASE = parse_post((FIX / "post_sample.html").read_text(encoding="utf-8"))


def post(title, directory="스타·연예인", added="2026-12-29T15:50:44+09:00"):
    p = copy.deepcopy(BASE)
    p.update(title=title, directory=directory, added_at=added)
    return p


def card(snap, blog, log, at, pos=1, retr="demo_pop", src="anon"):
    return {"snapshot_id": snap, "source": src, "collected_at": at, "pos": pos, "code": "searchFeed",
            "kind": "blog_post", "blog_id": blog, "log_no": log, "retriever": retr, "searched_keyword": "",
            "crop_ratios": ["1x1", "3x4"]}


def fake_data():
    posts = {
        ("ent", 1): post("가짜배우, 가짜예능서 눈물 고백한 이유?"),
        ("fash", 2): post("가짜배우 패딩 얼마?", directory="패션·미용"),
        ("food", 3): post("동네 맛집 후기", directory="맛집"),
        ("sec", 4): post("가짜가수 결혼 발표", added="2026-12-29T10:00:00+09:00"),
        ("happy-style", 5): post("내 글 가짜배우 근황", added="2026-12-29T04:10:00+09:00"),
    }
    cards = [card("R1_anon1", "ent", 1, "2026-12-29T17:50:44+09:00", pos=3),
             card("R2_anon1", "ent", 1, "2026-12-29T18:50:44+09:00", pos=9),
             card("R1_anon1", "fash", 2, "2026-12-29T17:00:00+09:00", retr="category_best_global"),
             card("R1_anon1", "food", 3, "2026-12-29T17:00:00+09:00"),
             {"snapshot_id": "R1_anon1", "source": "anon", "collected_at": "2026-12-29T17:00:00+09:00", "pos": 2,
              "code": "searchShortentsNow", "topics": [{"category": "엔터", "keyword": "가짜배우 눈물 고백",
                                                       "created_at": "2026-12-29T13:50:44+09:00"}]}]
    section = [{"collected_at": "2026-12-29T17:00:00+09:00", "directory_seq": 12, "directory_name": "스타·연예인",
                "list": "list", "blog_id": "sec", "log_no": 4, "like": 30, "comment": 2},
               {"collected_at": "2026-12-29T17:00:00+09:00", "directory_seq": 12, "directory_name": "스타·연예인",
                "list": "top", "blog_id": "ent", "log_no": 1, "like": 100, "comment": 9}]
    blogs = {"ent": {"blog_id": "ent", "info": {"subscriberCount": 1000, "dayVisitorCount": 5000}, "posts": []},
             "sec": {"blog_id": "sec", "info": {"subscriberCount": 50}, "posts": []}}
    return {"cards": cards, "section": section, "posts": posts, "blogs": blogs}


LABELS = {"가짜배우, 가짜예능서 눈물 고백한 이유?": {"names": ["가짜배우"], "celeb": True},
          "가짜배우 패딩 얼마?": {"names": ["가짜배우"], "celeb": True},
          "동네 맛집 후기": {"names": [], "celeb": False},
          "가짜가수 결혼 발표": {"names": ["가짜가수"], "celeb": True},
          "내 글 가짜배우 근황": {"names": ["가짜배우"], "celeb": True}}


def test_groups_and_feed_lag_repeat():
    s = an.analyze(fake_data(), LABELS)
    assert s["counts"] == {"HF_ENT": 1, "HF_CELEB": 1, "HF_ALL": 3, "SEC": 1, "SEC_TOP": 1, "OWN": 1}
    lag = s["feed"]["lag_HF_ENT"]
    assert lag["median_h"] == 2.0 and lag["within_6h"] == 100.0
    assert s["feed"]["repeat_HF_ENT"]["exposures_median"] == 2
    anon = s["feed"]["anon"]
    assert anon["sessions"] == 2 and anon["ent_share_of_blog_cards"] == 50.0
    assert anon["retriever_ent"] == {"demo_pop": 100.0}
    assert s["groups"]["HF_ENT"]["reaction"]["like_median"] == 100  # TOP 목록 공감 수
    assert s["groups"]["HF_ENT"]["title"]["name_pos"] == {"맨 앞": 100.0}
    assert s["freshness"]["HF_ENT"]["matched"] == 1 and s["freshness"]["HF_ENT"]["median_h"] == 2.0


def test_body_stats_from_fixture():
    s = an.analyze(fake_data(), LABELS)
    b = s["groups"]["HF_ENT"]["body"]
    assert b["images_median"] == 2 and b["rep_ratio"] == {"1:1": 100.0}
    assert b["sticker_any"] == 100.0 and b["hr_any"] == 100.0
    assert b["internal_links_any"] == 100.0 and b["post_any_image_source"] == 100.0
    assert b["deco_kind_post"]["highlight"] == 100.0
    assert s["groups"]["HF_ENT"]["time"]["band"]["오후(14~17시)"] == 100.0


def test_name_position_and_ratio():
    assert an.name_position("가짜배우, 결혼", ["가짜배우"]) == "맨 앞"
    assert an.name_position("충격 고백한 가짜배우", ["가짜배우"]) == "뒤쪽"
    assert an.name_position("제목", []) == "없음"
    assert an.ratio_label(886, 499) == "16:9" and an.ratio_label(673, 673) == "1:1"
    assert an.ratio_label(600, 800) == "3:4" and an.ratio_label(None, 3) == "알 수 없음"


def test_label_titles_cache_and_filter(tmp_path):
    calls = []

    def fake(chunk):
        calls.append(list(chunk))
        return [{"i": i, "names": ["가짜배우", "없는이름"], "celeb": True} for i in range(len(chunk))]

    cache = tmp_path / "labels.json"
    got = an.label_titles(["가짜배우 근황", "가짜배우 결혼"], cache, fake, batch=1, workers=1)
    assert got["가짜배우 근황"] == {"names": ["가짜배우"], "celeb": True}  # 제목에 없는 이름은 버린다
    assert len(calls) == 2
    an.label_titles(["가짜배우 근황"], cache, fake)
    assert len(calls) == 2  # 캐시 사용
    assert json.loads(cache.read_text(encoding="utf-8"))["가짜배우 결혼"]["celeb"] is True


def test_tables_render():
    md = an.to_tables(an.analyze(fake_data(), LABELS))
    assert "## 제목" in md and "홈판 연예 글 (n=1)" in md and "대표 사진 비율 1:1(%)" in md


def test_load_keeps_line_separator_inside_title(tmp_path):
    from common.jsonl import write_jsonl
    write_jsonl(tmp_path / "rounds" / "R1" / "cards.jsonl", [{"title": "줄\u2028바꿈 제목", "pos": 1}, {"pos": 2}])
    data = an.load(tmp_path)
    assert [c["pos"] for c in data["cards"]] == [1, 2]
