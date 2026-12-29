# -*- coding: utf-8 -*-
"""Stage 06 Step 3c 테스트: 이슈 재료 검색어, 통과 목표까지 회차 반복 — 가짜 브라우저·LLM."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from common.llm import LlmResult  # noqa: E402
from stages.stage06_images import extract as ex  # noqa: E402
from stages.stage06_images import search as se  # noqa: E402

ISSUE = {"id": "i04", "title": "이효리, '저스트 메이크업2'서 손톱 사고 고백에 눈물",
         "summary": "이효리가 반려견 싸움을 말리다 손톱을 잃은 사고를 고백했다. 결승에서 그레이스 안이 손톱 장식을 준비했다.",
         "key_points": ["이효리가 과거 손가락 사고 고백", "방송에서 눈물을 보임"],
         "headline_people": ["이효리", "그레이스안"], "works": ["저스트 메이크업"],
         "sources": [{"type": "news", "url": "https://n.news.naver.com/article/312/1", "source": "텐아시아"}]}


def test_issue_queries_by_round():
    assert se.program_label(ISSUE) == "저스트 메이크업2"
    r1 = se.issue_queries(ISSUE, 1)
    assert [q["q"] for q in r1] == ["이효리 저스트 메이크업2", "site:youtube.com 이효리 저스트 메이크업2",
                                    "site:instagram.com 이효리 저스트 메이크업2", "이효리 저스트 메이크업2 과거 손가락",
                                    "이효리 저스트 메이크업2 방송 눈물"]
    assert r1[4]["note"] == "방송에서 눈물을 보임"
    r2 = [q["q"] for q in se.issue_queries(ISSUE, 2)]
    assert r2[0] == "이효리 저스트 메이크업2 그레이스안" and len(r2) >= 2
    assert "이효리 저스트 메이크업2 방송 장면" in [q["q"] for q in se.issue_queries(ISSUE, 3)]


def _jpg(path: Path, shade: int, size=(900, 600)):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for x in range(size[0]):  # 사진마다 다른 무늬 → dHash가 달라 중복으로 안 걸림
        d.line([(x, 0), (x, size[1])], fill=(((x * shade) // 7) % 256,) * 3)
    im.save(path)
    return str(path).replace("\\", "/")


def test_rounds_until_target(tmp_path):
    out = tmp_path / "out" / "2026-12-29"
    write_json(out / "issues.json", {"issues": [ISSUE]})
    calls = []

    def fake_script(plan_path):
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        r = len(calls) + 1
        calls.append(plan["per_query"])
        qs = []
        for k, q in enumerate(plan["queries"]):
            f = _jpg(Path(plan["out_dir"]) / f"c{k}.jpg", 3 + r * 10 + k)
            qs.append({"slot": q["slot"], "q": q["q"], "error": None, "pages": [
                {"page_url": f"https://x/{r}/{k}", "site": "x.com", "title": "t", "thumb": f,
                 "images": [{"file": f, "src": "s", "caption": "이효리가 울었다"}]}]})
        Path(plan["results"]).write_text(json.dumps({"queries": qs}, ensure_ascii=False), encoding="utf-8")
        return 0, "ok"

    def fake_llm(**kw):
        if "same_scene" in kw["schema"]["properties"]:
            return LlmResult(ok=True, data={"same_scene": "같음", "target": 1, "reason": "r"}, cost_usd=0.0)
        return LlmResult(ok=True, data={"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "",
                                        "desc": "d"}, cost_usd=0.0)

    code = ex.main(["--date", "2026-12-29", "--only", "i04", "--target", "5", "--out-dir", str(tmp_path / "out"),
                    "--images-dir", str(tmp_path / "img")],
                   script_fn=fake_script, article_fn=lambda issue, wd: [], call_fn=fake_llm)
    assert code == 0
    doc = json.loads((out / "images" / "i04_photos.json").read_text(encoding="utf-8"))
    # 1회차 3장 → 목표 5장 미달 → 2회차(출처 페이지 수 늘림)에서 채우고 멈춤
    assert [r["round"] for r in doc["rounds"]] == [1, 2] and calls == [se.PER_QUERY, 8]
    assert doc["rounds"][0]["passed"] < 5 <= doc["passed"] and doc["warning"] is None
    assert next(c["note"] for c in doc["candidates"] if "과거 손가락" in c["query"]) == "이효리가 과거 손가락 사고 고백"
    assert (out / "images" / "i04_passed.jpg").is_file()
