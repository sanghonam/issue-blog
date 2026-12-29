from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage08_homefeed import post  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def r():
    return post.parse_post((FIX / "post_sample.html").read_text(encoding="utf-8"))


def test_meta(r):
    assert r["title"] == "가짜배우, 가짜예능서 눈물 고백한 이유?"
    assert r["added_at"] == "2026-12-29T15:50:44+09:00"
    assert r["comment_count"] == 12
    assert r["directory"] == "스타·연예인"
    assert r["tags"] == ["가짜배우", "가짜예능"]


def test_components_and_text(r):
    assert r["components"] == ["text", "image", "sectionTitle", "image", "text", "quotation", "sticker",
                               "horizontalLine", "text", "oglink", "oglink", "text"]
    assert r["align"] == {"center": 10, "left": 1}
    assert r["empty_lines"] == 1
    assert r["laugh"] == 1 and r["emoji"] >= 2  # 😂, ✨
    assert r["styles"]["formal"] == 1 and r["styles"]["polite"] >= 2
    assert r["first_person"] >= 1


def test_images_caption_source_and_rep(r):
    assert r["n_images"] == 2
    first, second = r["images"]
    assert first["caption"] == "사진=가짜방송 화면 캡처" and first["caption_source"] is True
    assert second["after_source"] is True  # 사진 바로 뒤 '출처:' 줄
    assert second["ai"] is True and first["ai"] is False
    assert r["rep_image"] == {"index": 1, "w": 673, "h": 673, "from_og": True}
    # 캡션은 본문 줄에 들어가지 않는다
    assert not any("캡처" in d["text"] for d in r["decorations"])
    assert "출처: 가짜채널 공식 SNS" in r["source_lines"]


def test_stickers_hr_links_ending(r):
    assert r["stickers"] == [{"pos": "middle", "pack": "motion2d_01"}]
    assert r["hr"] == ["middle"]
    assert r["internal_links"] == 1 and r["external_links"] == 1
    assert r["related_heading"] is True
    assert r["ending"]["asks_reaction"] is True and r["ending"]["question"] is True
    assert r["ending"]["after_last_hr"] == 4


def test_headings(r):
    els = [(h["element"], h["text"]) for h in r["headings"]]
    assert ("bold_line", "1. 고백이 나온 배경") in els
    assert ("sectionTitle", "눈물 흘린 진짜 이유는?") in els
    assert ("quotation:quotation_line", "✨ 앞으로의 활동") in els
    h = {h["text"]: h for h in r["headings"]}
    assert h["1. 고백이 나온 배경"]["numbered"] is True
    assert h["눈물 흘린 진짜 이유는?"]["question"] is True
    assert h["✨ 앞으로의 활동"]["emoji"] is True


def test_decorations_where_and_how(r):
    hl = [d for d in r["decorations"] if "highlight" in d["kinds"]]
    assert len(hl) == 1
    assert hl[0]["targets"][:2] == ["whole_line", "quote"] and hl[0]["pos"] == "intro"
    assert hl[0]["bg"] == "#fff593"
    red = [d for d in r["decorations"] if "color" in d["kinds"]]
    assert red[0]["text"] == "10년" and "number" in red[0]["targets"] and "bold" in red[0]["kinds"]
    assert red[0]["near_image"] is True


def test_ending_style_and_keywords():
    assert post.ending_style("고백했습니다.") == "formal"
    assert post.ending_style("정말 좋았어요!!") == "polite"
    assert post.ending_style("완전 레전드였음ㅋㅋ") == "eum"
    assert post.ending_style("결국 눈물을 보였다") == "plain"
    assert "가짜배우" in post.title_keywords("가짜배우, 가짜예능서 눈물 고백한 이유?")


def test_empty_page():
    out = post.parse_post("<html></html>")
    assert out["n_images"] == 0 and out["chars"] == 0 and out["rep_image"] is None


def test_neutral_colors_are_not_decoration():
    assert post.is_neutral("#fcfcfc") and post.is_neutral("#0d0d0d") and post.is_neutral("#242c30")
    assert not post.is_neutral("#fff8b2") and not post.is_neutral("#ff0010") and not post.is_neutral("#5c3207")
