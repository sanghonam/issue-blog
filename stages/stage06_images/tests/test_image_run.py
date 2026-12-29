# -*- coding: utf-8 -*-
"""Stage 06 Step 3 테스트: 수집 계획·후보 등록 (가짜 수집기)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from stages.stage06_images import queries as q  # noqa: E402
from stages.stage06_images import run as run_mod  # noqa: E402
from stages.stage06_images.store import Accounts, ImageStore  # noqa: E402

ISSUE = {"id": "i04", "post_order": 4, "selected": True, "title": "이효리, '저스트 메이크업2'서 눈물", "summary": "",
         "key_points": [], "headline_people": ["이효리", "그레이스안"], "people": ["이효리"], "groups": [],
         "works": ["저스트 메이크업"], "time_range": ["2026-12-28T10:00:00+09:00", "2026-12-29T09:00:00+09:00"]}
ACC = [{"name": "이효리", "instagram": ["lee_hyolee"]},
       {"name": "저스트 메이크업", "type": "program", "aliases": ["저스트메이크업"], "instagram": ["coupangplay"]}]


def test_build_plan_keywords_and_missing(tmp_path):
    acc = Accounts(ACC)
    entry = q.build_issue_queries(ISSUE, acc)
    plan, missing = run_mod.build_plan([entry], {"i04": ISSUE}, acc, tmp_path / "files", tmp_path / "r.json", "s")
    by = {t["handle"]: t for t in plan["targets"]}
    assert set(by) == {"lee_hyolee", "coupangplay"}
    assert by["lee_hyolee"]["keywords"] == ["저스트 메이크업", "저스트메이크업"] and by["lee_hyolee"]["recent_fallback"]
    assert by["coupangplay"]["keywords"] == ["저스트 메이크업", "저스트메이크업", "이효리", "그레이스안"] and not by["coupangplay"]["recent_fallback"]
    assert by["coupangplay"]["since"].startswith("2026-12-21")
    assert by["coupangplay"]["google_query"] == "site:instagram.com/coupangplay 저스트 메이크업 이효리"
    assert by["lee_hyolee"]["google_query"] == "site:instagram.com/lee_hyolee 저스트 메이크업 그레이스안"
    assert [m["name"] for m in missing] == ["그레이스안"] and missing[0]["find"].startswith("https://www.google.com/search?q=")


def test_main_registers_candidates(tmp_path):
    out = tmp_path / "out" / "2026-12-29"
    acc_file = tmp_path / "acc.yaml"
    acc_file.write_text(json.dumps({"accounts": ACC}, ensure_ascii=False), encoding="utf-8")  # JSON은 YAML로도 읽힘
    write_json(out / "issues.json", {"issues": [ISSUE]})
    write_json(out / "image_queries.json", {"issues": [q.build_issue_queries(ISSUE, Accounts(ACC))]})
    img = tmp_path / "a.jpg"
    img.write_bytes(b"fakejpg")

    def fake(plan_path):
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        res = {"targets": [{"issue_id": "i04", "name": "저스트 메이크업", "handle": "coupangplay", "scanned": 3, "error": None,
                            "posts": [{"post_url": "https://www.instagram.com/coupangplay/p/X/", "time": "2026-12-28T01:00:00Z",
                                       "caption": "저스트 메이크업 결승 이효리", "match": True,
                                       "images": [{"file": str(img), "src": "https://cdn/x.jpg"}]}]},
                           {"issue_id": "i04", "name": "이효리", "handle": "lee_hyolee", "scanned": 0, "posts": [],
                            "error": "login_required"}]}
        Path(plan["results"]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        return 0, "LOGIN_REQUIRED"

    code = run_mod.main(["--date", "2026-12-29", "--out-dir", str(tmp_path / "out"), "--accounts", str(acc_file),
                         "--images-dir", str(tmp_path / "img")], collect_fn=fake)
    assert code == 3  # 로그인 필요 표시
    doc = json.loads((out / "image_candidates.json").read_text(encoding="utf-8"))
    c = doc["issues"][0]["candidates"]
    assert len(c) == 1 and c[0]["credit"] == "사진=@coupangplay (인스타그램)" and c[0]["subjects"] == ["이효리", "저스트 메이크업"]
    assert doc["issues"][0]["errors"] == [{"handle": "lee_hyolee", "error": "login_required"}]
    store = ImageStore(tmp_path / "img")
    assert len(store.images) == 1 and next(iter(store.images.values()))["program"] == "저스트 메이크업"
    md = (out / "image_candidates.md").read_text(encoding="utf-8")
    assert "1. 사진=@coupangplay (인스타그램) · 이슈 게시물" in md and "계정 미등록" in md
