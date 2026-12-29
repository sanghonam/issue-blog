# -*- coding: utf-8 -*-
"""Stage 06 구글 이미지 검색(단순 방식) 테스트: 검색어 만들기·후보 등록 (가짜 브라우저)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from stages.stage06_images import search as se  # noqa: E402
from stages.stage06_images.store import ImageStore  # noqa: E402

ISSUE = {"id": "i04", "headline_people": ["이효리", "그레이스안"], "people": ["이효리"], "works": ["저스트 메이크업"]}
DRAFT = {"title": "반려견 싸움에 손톱 잃은 이효리, 저스트 메이크업2서 울컥한 이유?", "label": "저스트 메이크업 시즌2 : 이효리 편",
         "blocks": [{"type": "image_slot", "note": "대표 이미지 — 이효리 정사각형", "main": True},
                    {"type": "paragraph", "lines": ["a"]},
                    {"type": "image_slot", "note": "임윤아가 이효리에게 티슈를 건네는 장면"},
                    {"type": "image_slot", "note": "시즌1 진행자였던 이효리의 모습 (공식 프로그램 이미지)"},
                    {"type": "image_slot", "note": "(공식 스틸)"}]}


def test_build_queries_from_draft_keywords():
    qs = se.build_queries(DRAFT, ISSUE)
    assert [q["q"] for q in qs] == ["이효리 저스트 메이크업 시즌2", "이효리 저스트 메이크업 시즌2 임윤아 티슈",
                                    "이효리 저스트 메이크업 시즌2 진행자"]
    assert [q["slot"] for q in qs] == [0, 1, 2]
    assert se.clean_note("결승 진출자 최민석·그레이스 안과 모델 (공식 스틸)") == ["결승", "진출자", "최민석", "그레이스", "모델"]


def _jpg(path: Path, size=(800, 600)):
    from PIL import Image

    Image.new("RGB", size, (200, 100, 50)).save(path)
    return str(path).replace("\\", "/")


def test_main_registers_and_makes_sheet(tmp_path):
    out = tmp_path / "out" / "2026-12-29"
    write_json(out / "issues.json", {"issues": [ISSUE]})
    write_json(out / "drafts" / "04_i04.json", DRAFT)
    a = _jpg(tmp_path / "a.jpg")
    small = _jpg(tmp_path / "s.jpg", (300, 200))

    def fake(plan_path):
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        raw = {"queries": [{"slot": 0, "q": plan["queries"][0]["q"], "error": None, "pages": [
            {"page_url": "https://www.newsen.com/x", "site": "newsen.com", "title": "t",
             "images": [{"file": a, "src": "https://p/a.jpg"}, {"file": small, "src": "https://p/s.jpg"}]}]}]}
        Path(plan["results"]).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        return 0, "ok"

    code = se.main(["--date", "2026-12-29", "--only", "i04", "--out-dir", str(tmp_path / "out"),
                    "--images-dir", str(tmp_path / "img")], script_fn=fake)
    assert code == 0
    doc = json.loads((out / "images" / "i04_search.json").read_text(encoding="utf-8"))
    assert len(doc["candidates"]) == 1 and doc["candidates"][0]["site"] == "newsen.com"  # 400px 미만 제외
    assert (out / "images" / "i04_sheet.jpg").is_file()
    row = next(iter(ImageStore(tmp_path / "img").images.values()))
    assert row["credit"] == "사진=newsen.com" and not row["official"]
