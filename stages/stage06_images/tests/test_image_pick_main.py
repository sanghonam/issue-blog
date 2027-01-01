# -*- coding: utf-8 -*-
"""Stage 06 Step 3d 테스트: 대표 사진 선정(코드 점수 → 모델 순위) — 가짜 LLM."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm import LlmResult  # noqa: E402
from stages.stage06_images import pick_main as pm  # noqa: E402


def c(n, grade="P", person="pass", people=1, kind="방송화면", w=1200, h=900, origin="google"):
    return {"n": n, "sha256": f"s{n}", "file": f"{n}.jpg", "width": w, "height": h, "origin": origin,
            "review": {"grade": grade, "person": person, "people": people, "kind": kind, "desc": f"d{n}"}}


ISSUE = {"title": "t", "summary": "s", "headline_people": ["이효리"]}


def test_score_prefers_clear_single_subject():
    good, _ = pm.score(c(1))
    strip, _ = pm.score(c(2, people=3, w=600, h=2000, kind="화보"))
    used, why = pm.score(c(3), use_count=1)
    assert good > used > strip and "사용 1회 −3" in why


def test_pick_main_uses_model_ranking_and_skips_failed():
    cands = [c(1), c(2), c(3, grade="F"), c(4, people=2), c(5, w=500, h=400), c(6, person="unknown", grade="W")]
    seen = {}

    def fn(**kw):
        seen.update(kw)
        return LlmResult(ok=True, data={"ranking": [2, 1, 3], "reason": "눈물 장면"}, cost_usd=0.001)

    out = pm.pick_main(cands, ISSUE, fn, "m")
    assert len(seen["images"]) == pm.MAX_SHOWN and "3.jpg" not in seen["images"] and "6.jpg" not in seen["images"]
    assert out["n"] == 2 and out["alternatives"] == [1, 4] and out["reason"] == "눈물 장면"


def test_pick_main_falls_back_to_score():
    out = pm.pick_main([c(1, people=2), c(2)], ISSUE, lambda **kw: LlmResult(ok=False, error="x"), "m")
    assert out["n"] == 2 and "코드 점수" in out["reason"]
    assert pm.pick_main([c(1, grade="F")], ISSUE, lambda **kw: None, "m")["n"] is None


def _img(path, w, h):
    from PIL import Image

    Image.new("RGB", (w, h), (200, 100, 50)).save(path)
    return str(path)


def test_square_crops_shapes(tmp_path):
    wide = pm.square_crops(_img(tmp_path / "w.jpg", 1600, 900), tmp_path / "sq", "w")
    tall = pm.square_crops(_img(tmp_path / "t.jpg", 800, 1400), tmp_path / "sq", "t")
    sq = pm.square_crops(_img(tmp_path / "s.jpg", 1000, 1020), tmp_path / "sq", "s")
    from PIL import Image

    assert len(wide) == 3 and len(tall) == 3 and len(sq) == 1
    for p in wide + tall + sq:
        with Image.open(p) as im:
            assert im.width == im.height


def test_square_main_repicks_when_crop_unusable(tmp_path):
    cands = [dict(c(1), file=_img(tmp_path / "1.jpg", 1600, 900)), dict(c(2), file=_img(tmp_path / "2.jpg", 900, 900))]
    answers = iter([{"best": 0, "reason": "얼굴 잘림"}, {"best": 1, "reason": "얼굴 온전"}])
    fn = lambda **kw: LlmResult(ok=True, data=next(answers), cost_usd=0.001)  # noqa: E731
    out = pm.square_main({"n": 1, "alternatives": [2]}, cands, fn, "m", tmp_path, "i01")
    assert out["ok"] and out["n"] == 2 and Path(out["file"]).is_file() and len(out["tried"]) == 2


def test_square_main_falls_back_to_center_crop(tmp_path):
    cands = [dict(c(1), file=_img(tmp_path / "1.jpg", 1600, 900))]
    out = pm.square_main({"n": 1, "alternatives": []}, cands, lambda **kw: LlmResult(ok=True, data={"best": 0, "reason": "x"}),
                         "m", tmp_path, "i01")
    assert not out["ok"] and out["n"] == 1 and Path(out["file"]).is_file()


def test_square_crops_tight_adds_two_face_crops(tmp_path):
    tall = pm.square_crops(_img(tmp_path / "t.jpg", 800, 1400), tmp_path / "sq", "t", tight=0.65)
    wide = pm.square_crops(_img(tmp_path / "w.jpg", 1600, 900), tmp_path / "sq", "w", tight=0.8)
    from PIL import Image
    assert len(tall) == 5 and len(wide) == 5
    assert Image.open(tall[-1]).size == (520, 520) and Image.open(wide[-2]).size == (720, 720)


def test_pick_main_puts_title_person_photos_first():
    cands = [c(1), c(2), c(3), c(4), c(5)]
    cands[4]["caption"] = "이효리, 눈물 고백"          # 점수는 같아도 설명 글에 제목 인물이 있는 사진이 앞
    seen = {}

    def fn(**kw):
        seen.update(kw)
        return LlmResult(ok=True, data={"ranking": [1], "reason": "r"})

    out = pm.pick_main(cands, {"title": "이효리 눈물", "headline_people": ["이효리", "이상순"]}, fn, "m")
    assert seen["images"][0] == "5.jpg" and out["n"] == 5
    assert "1. [제목 인물 확인: 설명 글에 이효리]" in seen["user"] and "확인 안 됨" in seen["user"]
    assert pm.lead_names({"title": "t", "headline_people": ["가", "나"]}) == ["가", "나"]
