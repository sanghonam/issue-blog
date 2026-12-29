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
                                    "이효리 저스트 메이크업 시즌2 진행자"]  # 포스터 검색어 없음
    assert [q["slot"] for q in qs] == [0, 1, 2]
    assert se.clean_note("결승 진출자 최민석·그레이스 안과 모델 (공식 스틸)") == ["결승", "진출자", "최민석", "그레이스", "모델"]


def _jpg(path: Path, size=(800, 600), pattern="h"):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    w, h = size
    if pattern == "h":  # 왼쪽 어둡고 오른쪽 밝은 그라데이션
        for x in range(w):
            d.line([(x, 0), (x, h)], fill=(x * 255 // w,) * 3)
    else:  # 반대 방향
        for x in range(w):
            d.line([(x, 0), (x, h)], fill=(255 - x * 255 // w,) * 3)
    im.save(path)
    return str(path).replace("\\", "/")


def test_best_match_picks_thumbnail_lookalike(tmp_path):
    thumb = _jpg(tmp_path / "t.jpg", (200, 150), "h")
    other = {"file": _jpg(tmp_path / "o.jpg", (800, 600), "r")}  # 같은 기사의 다른 사진
    same = {"file": _jpg(tmp_path / "s.jpg", (1200, 900), "h")}  # 구글이 보여 준 그 사진(크기만 다름)
    im, dist = se.best_match(thumb, [other, same])
    assert im is same and dist <= se.MATCH_MAX
    assert se.best_match(thumb, [other]) [0] is None  # 닮은 게 없으면 버림
    assert se.best_match(None, [other, same])[0] is None  # 썸네일 없으면 확인 불가 → 버림


def test_main_registers_and_makes_sheet(tmp_path):
    out = tmp_path / "out" / "2026-12-29"
    write_json(out / "issues.json", {"issues": [ISSUE]})
    write_json(out / "drafts" / "04_i04.json", DRAFT)
    a = _jpg(tmp_path / "a.jpg")
    thumb = _jpg(tmp_path / "t.jpg", (200, 150))
    small = _jpg(tmp_path / "s.jpg", (300, 200))

    art = _jpg(tmp_path / "art.jpg", (900, 700), "r")

    def fake_article(issue, work_dir):
        return [{"page_url": "https://n.news.naver.com/article/312/1", "site": "텐아시아", "title": "t",
                 "images": [{"file": art, "src": "https://imgnews/1.jpg", "caption": "이효리가 눈물을 쏟았다./사진제공=쿠팡플레이",
                             "credit": "사진=쿠팡플레이"}]}]

    def fake(plan_path):
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        raw = {"queries": [{"slot": 0, "q": plan["queries"][0]["q"], "error": None, "pages": [
            {"page_url": "https://www.newsen.com/x", "site": "newsen.com", "title": "t", "thumb": thumb,
             "images": [{"file": a, "src": "https://p/a.jpg"}]},
            {"page_url": "https://www.newsen.com/y", "site": "newsen.com", "title": "t", "thumb": None,
             "images": [{"file": small, "src": "https://p/s.jpg"}]}]}]}
        Path(plan["results"]).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        return 0, "ok"

    code = se.main(["--date", "2026-12-29", "--only", "i04", "--out-dir", str(tmp_path / "out"),
                    "--images-dir", str(tmp_path / "img")], script_fn=fake, article_fn=fake_article)
    assert code == 0
    doc = json.loads((out / "images" / "i04_search.json").read_text(encoding="utf-8"))
    first, google = doc["candidates"]  # 원문 기사 사진이 맨 앞, 400px 미만 제외
    assert first["origin"] == "article" and first["slot"] == "article" and "이효리" in first["caption"]
    assert google["origin"] == "google" and google["site"] == "newsen.com"
    assert google["file"].startswith(str(tmp_path / "img" / "files").replace("\\", "/"))  # 고른 사진만 보관
    assert (out / "images" / "i04_sheet.jpg").is_file()
    credits = sorted(r["credit"] for r in ImageStore(tmp_path / "img").images.values())
    assert credits == ["사진=newsen.com", "사진=쿠팡플레이"]


def test_parse_naver_article_photos():
    from stages.stage06_images.article_photos import credit_of, parse_photos

    page = ('<div>[텐아시아]<span class="end_photo_org"><span><span><img alt="" width="647" '
            'src="https://imgnews.pstatic.net/image/312/a_001.jpg?type=w647"/></span></span>'
            '<em class="img_desc">이효리가 손가락 사고를 언급하며 눈물을 쏟았다./사진제공=쿠팡플레이</em></span><br/></div>')
    ph = parse_photos(page)
    assert ph == [{"src": "https://imgnews.pstatic.net/image/312/a_001.jpg",
                   "caption": "이효리가 손가락 사고를 언급하며 눈물을 쏟았다./사진제공=쿠팡플레이"}]
    assert credit_of(ph[0]["caption"], "텐아시아") == "사진=쿠팡플레이"
    assert credit_of("이효리", "텐아시아") == "사진=텐아시아"


def test_register_keeps_same_named_files_apart(tmp_path):
    """회차가 달라도 파일 이름이 같으면(c_000_0.jpg) 보관할 때 덮어쓰지 않는다."""
    a = _jpg((tmp_path / "r1").mkdir() or tmp_path / "r1" / "c_000_0.jpg", (800, 600), "h")
    b = _jpg((tmp_path / "r2").mkdir() or tmp_path / "r2" / "c_000_0.jpg", (800, 600), "r")
    raw = {"queries": [{"slot": 0, "q": "q1", "pages": [{"page_url": "u1", "site": "s", "thumb": a, "images": [{"file": a}]}]},
                       {"slot": 1, "q": "q2", "pages": [{"page_url": "u2", "site": "s", "thumb": b, "images": [{"file": b}]}]}]}
    cands = se.register(raw, dict(ISSUE, id="i04"), ImageStore(tmp_path / "img"), tmp_path / "keep")
    assert len(cands) == 2 and cands[0]["file"] != cands[1]["file"]
    assert se.dhash(cands[0]["file"]) != se.dhash(cands[1]["file"])


def test_register_direct_preview_image(tmp_path):
    """구글 미리보기 창 원본(direct)은 썸네일 비교 없이 그 사진 1장을 쓴다. 작은 썸네일 대체본은 크기로 걸러짐."""
    big = _jpg(tmp_path / "g_001.jpg", (1200, 800))
    small = _jpg(tmp_path / "g_002.jpg", (250, 180))
    raw = {"queries": [{"slot": 0, "q": "q", "pages": [
        {"page_url": "u1", "site": "a.com", "direct": True, "images": [{"file": big, "src": "https://a/1.jpg", "caption": "이효리 눈물"}]},
        {"page_url": "u2", "site": "b.com", "direct": True, "images": [{"file": small, "src": "data:thumbnail"}]}]}]}
    cands = se.register(raw, dict(ISSUE, id="i04"), ImageStore(tmp_path / "img"), tmp_path / "keep")
    assert [c["site"] for c in cands] == ["a.com"] and cands[0]["caption"] == "이효리 눈물" and cands[0]["match_dist"] is None


def test_register_rerun_does_not_replace_kept_photo(tmp_path):
    """같은 날짜를 다시 추출해 같은 이름(r1/g_035.jpg)의 다른 사진이 와도, 먼저 보관한 사진 파일은 그대로다 (2026-12-29)."""
    keep = tmp_path / "keep"
    first = _jpg((tmp_path / "a").mkdir() or tmp_path / "a" / "g_035.jpg", (800, 600), "h")
    c1 = se.register({"queries": [{"slot": 0, "q": "q", "pages": [{"page_url": "u", "site": "s", "direct": True,
                                                               "images": [{"file": first}]}]}]},
                     dict(ISSUE, id="i04"), ImageStore(tmp_path / "img1"), keep)
    before = Path(c1[0]["file"]).read_bytes()
    second = _jpg((tmp_path / "b").mkdir() or tmp_path / "b" / "g_035.jpg", (800, 600), "r")
    c2 = se.register({"queries": [{"slot": 0, "q": "q", "pages": [{"page_url": "u2", "site": "s", "direct": True,
                                                               "images": [{"file": second}]}]}]},
                     dict(ISSUE, id="i04"), ImageStore(tmp_path / "img2"), keep)
    assert Path(c1[0]["file"]).read_bytes() == before and c1[0]["file"] != c2[0]["file"]
