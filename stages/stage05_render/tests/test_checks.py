"""제목·본문 코드 검사 테스트 (오프라인)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage05_render import checks as ck  # noqa: E402

SRC = ('이효리는 "예전에 좀 큰 사고로 가운데 손톱을 잃어버렸다"고 털어놨다. '
       '"팔레트 몬스터님을 만난 게 큰 선물이었다"고 고마움을 전했다. 그레이스 안을 만난 것 자체가 선물이었다는 뜻도 전했다.')
MATERIAL = {"headline_people": ["이효리"], "works": ["저스트 메이크업"],
            "excerpts": [{"n": 1, "title": "t", "text": SRC}],
            "references": {"news": [{"source": "텐아시아"}], "blogs": [{"source": "블로그"}]}}


def draft_of(*paras, tags=("이효리", "저스트메이크업2"), label="저스트 메이크업 시즌2 : 이효리 편"):
    blocks = [{"type": "image_slot", "main": True}, {"type": "quote", "text": label}]
    blocks += [{"type": "paragraph", "role": "body", "lines": list(p)} for p in paras]
    return {"blocks": blocks, "tags": list(tags), "photos": {"issues": []}}


def ids(r, grade=None):
    return [i["id"] for i in r["items"] if grade is None or i["grade"] == grade]


GOOD = ["이효리가 눈물을 보였습니다", "\"예전에 좀 큰 사고로", "가운데 손톱을 잃어버렸다\"", "라고 털어놨네요.."]


def test_quote_in_source_passes_and_invented_fails():
    r = ck.body_check(draft_of(GOOD), MATERIAL)
    assert "B-1" not in ids(r)
    bad = draft_of(["이효리는", "\"그레이스 안을 만난 게 선물이었다\"", "라고 전했습니다"])  # 원문은 간접 인용
    r = ck.body_check(bad, MATERIAL)
    assert ids(r, "F").count("B-1") == 1 and "그레이스 안을 만난 게" in r["items"][0]["reason"]


def test_length_grades():
    short = ck.body_check(draft_of(GOOD), MATERIAL)
    assert [i["grade"] for i in short["items"] if i["id"] == "B-2"] == ["F"]  # 800자 미만, 원문 1건이어도 600자 미만이면 F
    many = dict(MATERIAL, excerpts=[{"n": k, "title": "", "text": SRC} for k in range(3)])
    lines = ["이효리가 오늘 방송에서 말했습니다"] * 60
    r = ck.body_check(draft_of(lines), many)  # 15자 × 60줄 = 900자
    assert [i["grade"] for i in r["items"] if i["id"] == "B-2"] == ["W"]  # 800~999자


def test_line_length_and_label():
    r = ck.body_check(draft_of(["이효리가 저스트 메이크업 결승에서 울었습니다 정말로"], label="그냥 인용"), MATERIAL)
    assert "B-3" in ids(r, "F") and "B-4" in ids(r, "F")


def test_readability_long_sentence_and_connectors():
    long_sent = ["이효리는 결승에서", "모델로 나섰고", "메이크업을 받았으며", "소감을 말하다가", "눈물을 보였고",
                 "참가자들도 울었습니다"]
    r = ck.body_check(draft_of(long_sent), MATERIAL)
    reasons = [i["reason"] for i in r["items"] if i["id"] == "B-6c"]
    assert any("6줄" in x for x in reasons) and any("이어 붙인" in x for x in reasons)


def test_same_ending_in_a_row():
    r = ck.body_check(draft_of(["이효리가 울며", "사연을 털어놨습니다"], ["그레이스 안도", "마음을 털어놨습니다"]), MATERIAL)
    assert any("같은 끝맺음" in i["reason"] for i in r["items"])


def test_plain_style_and_banned_phrases():
    r = ck.body_check(draft_of(["이효리가 울었다"], ["공감 꾹 눌러주세요"]), MATERIAL)
    assert "B-7" in ids(r, "F") and "B-8" in ids(r, "F")
    # 따옴표 안 반말은 발언이라 괜찮다
    r = ck.body_check(draft_of(["이효리는", "\"예전에 좀 큰 사고로 가운데 손톱을 잃어버렸다\"", "라고 털어놨습니다"]), MATERIAL)
    assert "B-7" not in ids(r)


def test_tags_and_sources():
    r = ck.body_check(draft_of(GOOD, tags=("쿠팡플레이",)), MATERIAL)
    reasons = [i["reason"] for i in r["items"] if i["id"] == "B-10"]
    assert any("1개" in x for x in reasons) and any("이효리" in x for x in reasons)
    r = ck.body_check(draft_of(GOOD), dict(MATERIAL, references={"news": [], "blogs": []}))
    assert "B-13" in ids(r, "F")


def test_sentence_split_respects_quotes():
    s = ck.sentences(["이효리는 \"지금도", "손톱이 없다\"고", "밝혔습니다", "뭉클하네요.."])
    assert [len(x) for x in s] == [3, 1]
