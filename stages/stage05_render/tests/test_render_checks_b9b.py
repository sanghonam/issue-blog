from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage05_render import checks as ck  # noqa: E402


def _draft(*paras):
    return {"title": "t", "tags": ["이효리", "저스트메이크업"], "blocks": [{"type": "paragraph", "role": "body", "lines": p} for p in paras]}


def test_b9b_repeat_phrase_across_paragraphs():
    d = _draft(["소감을 전하던 이효리는", "돌연 눈물을 보이며", "예전 이야기를 꺼냈습니다"],
               ["이효리는 돌연 눈물을 보이며", '"예전에 사고로 손톱을 잃었다"', "라고 털어놨습니다"])
    got = [i for i in ck.body_check(d, {"headline_people": ["이효리"], "works": []})["items"] if i["id"] == "B-9b"]
    assert len(got) == 1 and got[0]["block"] == 1 and "눈물을 보이며" in got[0]["reason"]


def test_b9b_ignores_quotes_and_same_paragraph():
    d = _draft(['"손톱이 지금도 없다"고 했습니다'], ['다시 "손톱이 지금도 없다"고 했습니다'])
    assert not [i for i in ck.body_check(d, {"headline_people": [], "works": []})["items"] if i["id"] == "B-9b"]


def test_b9c_heading_boundaries():
    d = {"title": "t", "tags": ["이효리", "x"], "blocks": [
        {"type": "paragraph", "role": "body", "lines": ["강아지 키우는 집이라면", "한 번쯤은 있을 텐데요"]},
        {"type": "heading", "text": "손끝에 준비된 선물"},
        {"type": "paragraph", "role": "body", "lines": ["그런 이효리를 울린 건", "손톱 장식이었습니다"]},
    ]}
    got = [i for i in ck.body_check(d, {"headline_people": [], "works": []})["items"] if i["id"] == "B-9c"]
    assert {i["block"] for i in got} == {0, 2}
