# -*- coding: utf-8 -*-
"""Stage 06 Step 2 테스트: 이슈별 이미지 검색어."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import unquote_plus

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json, write_jsonl  # noqa: E402
from stages.stage06_images import queries as q  # noqa: E402
from stages.stage06_images.store import Accounts, ImageStore  # noqa: E402

HYORI = {"id": "i04", "post_order": 4, "selected": True, "title": "이효리, '저스트 메이크업2'서 손톱 사고 고백에 눈물",
         "summary": "이효리가 '저스트 메이크업' 시즌2에서 과거 사고를 고백했다.", "key_points": [],
         "headline_people": ["이효리", "그레이스안"], "people": ["이효리", "그레이스안"], "groups": [],
         "works": ["저스트 메이크업"], "tone": "normal"}
OKSUN = {"id": "i01", "post_order": 1, "selected": True, "title": "나는 솔로 옥순·영호, 위장 결별 폭로 공방",
         "summary": "나는 솔로 31기 옥순이 폭로", "key_points": [], "headline_people": ["옥순", "영호"],
         "people": ["옥순", "영호"], "groups": [], "works": ["나는 솔로", "무한도전"]}


def urls(target):
    return {x["kind"]: unquote_plus(x["url"]) for x in target["queries"]}


def test_hyori_targets_and_channel():
    r = q.build_issue_queries(HYORI, Accounts([]), context_text="지난 25일 공개된 쿠팡플레이 '저스트 메이크업'")
    assert [(t["name"], t["type"]) for t in r["targets"]] == [("이효리", "person"), ("그레이스안", "person"),
                                                              ("저스트 메이크업", "program")]
    assert r["channels"] == ["쿠팡플레이"]
    prog = urls(r["targets"][2])
    assert "저스트 메이크업 쿠팡플레이 공식 인스타그램" in prog["find_account"]
    assert "저스트 메이크업 쿠팡플레이 공식 포스터" in prog["promo_images"]
    person = urls(r["targets"][0])
    assert "site:instagram.com 이효리 저스트 메이크업" in person["instagram_posts"] and "promo_images" not in person
    assert "wikimedia" in person


def test_programs_only_mentioned_and_channel_longest_first():
    r = q.build_issue_queries(OKSUN, Accounts([]), context_text="영호는 MBC '무한도전' 특집에 빗대 반박했다")
    assert [t["name"] for t in r["targets"] if t["type"] == "program"] == ["나는 솔로"]  # 무한도전 제외
    assert r["channels"] == []  # 다른 프로그램 앞의 MBC는 쓰지 않음
    assert q.channel_for("솔로라서2", "조윤희가 SBS Plus '솔로라서2'에서") == "SBS Plus"  # 긴 이름 우선
    assert q.find_channels("SBS Plus와 ENA") == ["SBS Plus", "ENA"]


def test_registered_account_skips_find_and_reuse(tmp_path):
    acc = Accounts([{"name": "이효리", "instagram": ["hyolee"]}])
    store = ImageStore(tmp_path / "img")
    store.add_candidate({"sha256": "s1", "subjects": ["이효리"], "file": "x.jpg", "credit": "사진=@hyolee (인스타그램)"})
    store.set_status("s1", "approved")
    r = q.build_issue_queries(HYORI, acc, store)
    t = r["targets"][0]
    assert t["registered"] and t["accounts"][0]["url"] == "https://www.instagram.com/hyolee/"
    assert "find_account" not in urls(t) and "find_account" in urls(r["targets"][1])
    assert r["reuse"] == [{"sha256": "s1", "file": "x.jpg", "credit": "사진=@hyolee (인스타그램)", "for": "이효리"}]


def test_main_writes_file(tmp_path):
    out = tmp_path / "out" / "2026-12-29"
    write_json(out / "issues.json", {"issues": [HYORI, dict(OKSUN, selected=False)]})
    write_jsonl(out / "news.jsonl", [])
    code = q.main(["--date", "2026-12-29", "--out-dir", str(tmp_path / "out"), "--accounts", str(tmp_path / "none.yaml"),
                   "--images-dir", str(tmp_path / "img")])
    doc = json.loads((out / "image_queries.json").read_text(encoding="utf-8"))
    assert code == 0 and [i["issue_id"] for i in doc["issues"]] == ["i04"]
