# -*- coding: utf-8 -*-
"""Stage 06 Step 3b 테스트: 사진 검수(설명 글 인물 확인·모델 장면 판정) — 가짜 LLM."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm import LlmResult, image_message, last_result_line  # noqa: E402
from stages.stage06_images import review as rv  # noqa: E402
from stages.stage06_images.store import Accounts  # noqa: E402

ISSUE = {"headline_people": ["이효리"], "works": ["저스트 메이크업"]}
DRAFT = {"blocks": [{"type": "image_slot", "note": "대표"}, {"type": "image_slot", "note": "소감 중 눈물을 보이는 이효리"}]}
ACC = Accounts([{"name": "이효리", "aliases": ["Lee Hyori"]}])


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _one_vote(monkeypatch):
    """다른 테스트는 호출 횟수를 세므로 장면 판정 한 번만. 다수결은 test_scene_vote에서 따로."""
    monkeypatch.setattr(rv, "SCENE_VOTES", 1)


def scene(kind="방송화면", people=1, match="맞음", text=""):
    def fn(**kw):
        assert kw["images"] and kw["model"] == "m"
        return LlmResult(ok=True, data={"kind": kind, "people": people, "scene_match": match, "visible_text": text,
                                        "desc": "d"}, cost_usd=0.001)
    return fn


def test_person_check_by_caption():
    assert rv.person_check({"slot": 1, "caption": "가수 이효리가 눈물을 보였다"}, "이효리", ACC)[0] == "caption"
    assert rv.person_check({"slot": 1, "caption": "Lee Hyori at the finale"}, "이효리", ACC)[0] == "caption"
    st, why = rv.person_check({"slot": 0, "caption": "진행자 임윤아가 결승 무대에서 진행하고 있다"}, "이효리", ACC)
    assert st == "fail" and "임윤아" in why
    assert rv.person_check({"slot": 1, "caption": "메이크업 아티스트 최민석"}, "이효리", ACC)[0] == "fail"
    assert rv.person_check({"slot": 1, "caption": "[사진]OSEN DB."}, "이효리", ACC)[0] == "unknown"
    assert rv.person_check({"slot": 1, "caption": "저스트 메이크업2 10화 예고 스틸"}, "이효리", ACC)[0] == "unknown"
    assert rv.person_check({"slot": 1, "caption": "사진=쿠팡플레이"}, "이효리", ACC)[0] == "unknown"
    assert rv.person_check({"slot": 1, "caption": "쿠팡플레이 공식 계정 캡처"}, "이효리", ACC)[0] == "unknown"
    assert rv.person_check({"slot": 1, "caption": ""}, "이효리", ACC)[0] == "unknown"
    assert rv.person_check({"slot": "program", "caption": "임윤아"}, "이효리", ACC)[0] == "skip"


def test_review_rules():
    cands = [
        {"n": 1, "slot": 0, "caption": "진행자 임윤아", "file": "a.jpg"},        # 다른 인물 → 모델 호출 없이 탈락
        {"n": 2, "slot": 1, "caption": "이효리 눈물", "file": "b.jpg"},          # 통과
        {"n": 3, "slot": "program", "caption": "", "file": "c.jpg"},             # 포스터, 사람 0명이어도 통과
    ]
    out, cost = rv.review_candidates(cands, DRAFT, ISSUE, ACC, scene(), "m")
    assert [c["review"]["grade"] for c in out] == ["F", "P", "P"]
    assert out[0]["review"]["kind"] is None and cost == 0.005  # 장면 2장 + 통과 2장 워터마크 검사 + 중복 묶기 1회
    assert out[1]["review"]["note"] == "소감 중 눈물을 보이는 이효리"
    poster, _ = rv.review_candidates([cands[1]], DRAFT, ISSUE, ACC, scene(kind="포스터"), "m")
    assert poster[0]["review"]["grade"] == "F"  # 포스터는 쓰지 않음
    card, _ = rv.review_candidates([cands[1]], DRAFT, ISSUE, ACC, scene(kind="카드뉴스"), "m")
    assert not card[0]["review"]["pass"] and "카드뉴스는 쓰지 않음" in card[0]["review"]["reasons"]
    miss, _ = rv.review_candidates([cands[1]], DRAFT, ISSUE, ACC, scene(match="아님"), "m")
    assert not miss[0]["review"]["pass"]
    nobody, _ = rv.review_candidates([cands[1]], DRAFT, ISSUE, ACC, scene(people=0), "m")
    assert not nobody[0]["review"]["pass"]
    # 설명 글이 없으면 통과가 아니라 '사람 확인 필요'(W) — 다른 인물 단독 사진이 이렇게 통과했었다
    nocap = {"n": 4, "slot": 0, "caption": "", "file": "d.jpg"}
    w, _ = rv.review_candidates([nocap], DRAFT, ISSUE, ACC, scene(match="판단불가"), "m")
    assert w[0]["review"]["grade"] == "W" and not w[0]["review"]["pass"]
    # 사진 속 글자(자막·이름표)에 주인공 이름이 있으면 통과
    p, _ = rv.review_candidates([nocap], DRAFT, ISSUE, ACC, scene(text="JUST Lee Hyori"), "m")
    assert p[0]["review"]["grade"] == "P"


def test_image_message_and_result_line(tmp_path):
    from PIL import Image

    f = tmp_path / "x.jpg"
    Image.new("RGB", (2000, 1000), "red").save(f)
    msg = image_message("hi", [str(f)])
    assert '"type": "image"' in msg and msg.endswith("\n") and '"text": "hi"' in msg
    out = '{"type":"system"}\n{"type":"assistant"}\n{"type":"result","is_error":false,"result":"ok"}\n'
    assert last_result_line(out) == '{"type":"result","is_error":false,"result":"ok"}'
    assert "번 사진]" not in msg  # 1장이면 번호 글자 없음


def test_image_message_labels_each_photo(tmp_path):
    import json

    from PIL import Image

    files = []
    for i in range(3):
        f = tmp_path / f"{i}.jpg"
        Image.new("RGB", (50, 50), "red").save(f)
        files.append(str(f))
    content = json.loads(image_message("고르기", files))["message"]["content"]
    kinds = [c["type"] if c["type"] == "image" else c["text"] for c in content]
    assert kinds == ["[1번 사진]", "image", "[2번 사진]", "image", "[3번 사진]", "image", "고르기"]


def test_long_strip_rejected_without_model():
    strip = {"n": 1, "slot": "article", "caption": "이효리", "file": "x.jpg", "width": 1058, "height": 3390}

    def boom(**kw):
        raise AssertionError("모델을 부르면 안 됨")

    out, cost = rv.review_candidates([strip], DRAFT, ISSUE, ACC, boom, "m")
    assert out[0]["review"]["grade"] == "F" and cost == 0


def test_reference_scene_check():
    """설명 글 없는 사진은 원문 기사 사진(주인공 확인됨)과 같은 장면이면 통과, 다른 장면이면 탈락."""
    ref = {"n": 1, "slot": "article", "origin": "article", "caption": "이효리가 눈물을 쏟았다", "file": "r.jpg"}
    same = {"n": 2, "slot": 1, "origin": "google", "caption": "", "file": "s.jpg"}
    other = {"n": 3, "slot": 0, "origin": "google", "caption": "", "file": "o.jpg"}

    def fn(**kw):
        if kw["schema"] is rv.REF_SCHEMA:
            assert kw["images"][1] == "r.jpg"  # 기준 사진 = 원문 기사 사진
            verdict = "같음" if kw["images"][0] == "s.jpg" else "다름"
            return LlmResult(ok=True, data={"same_scene": verdict, "target": 1, "reason": "x"}, cost_usd=0.002)
        return scene()(**kw)

    out, _ = rv.review_candidates([ref, same, other], DRAFT, ISSUE, ACC, fn, "m")
    assert [c["review"]["grade"] for c in out] == ["P", "P", "F"]
    assert out[1]["review"]["ref"]["refs"] == [1] and out[1]["review"]["pass"]
    assert out[0]["review"]["note"] == "원문 기사에 실린 사진"


def test_caption_only_google_photo_downgraded_when_scene_differs():
    """구글 결과의 기사 공통 캡션에 주인공 이름이 있어도, 원문 기사 사진과 다른 장면이면 '확인 필요'."""
    ref = {"n": 1, "slot": "article", "origin": "article", "caption": "이효리가 눈물을 쏟았다", "file": "r.jpg"}
    odd = {"n": 2, "slot": 1, "origin": "google", "caption": "이효리 저스트 메이크업2", "file": "o.jpg"}

    def fn(**kw):
        if kw["schema"] is rv.REF_SCHEMA:
            return LlmResult(ok=True, data={"same_scene": "다름", "target": 0, "reason": "다른 사람들"}, cost_usd=0.0)
        return scene()(**kw)

    out, _ = rv.review_candidates([ref, odd], DRAFT, ISSUE, ACC, fn, "m")
    assert [c["review"]["grade"] for c in out] == ["P", "W"]


def test_cache_skips_repeat_calls():
    calls = []

    def fn(**kw):
        if "groups" in kw["schema"]["properties"]:  # 중복 묶기(여러 장 한 번)는 따로 센다
            calls.append("dup")
            return LlmResult(ok=True, data={"groups": []}, text="", model="m", usage={}, cost_usd=0.0, duration_ms=1, error=None, raw={})
        calls.append(kw["images"][0])
        return scene()(**kw)

    cands = [{"n": k, "sha256": f"s{k}", "slot": 1, "caption": "이효리", "file": f"{k}.jpg", "origin": "article"}
             for k in range(5)]
    cache: dict = {}
    rv.review_candidates(cands, DRAFT, ISSUE, ACC, fn, "m", cache=cache)
    assert sorted(calls) == sorted([f"{k}.jpg" for k in range(5)] * 2 + ["dup"])  # 장면 판정 + 워터마크 검사 5장 + 중복 묶기 1회
    calls.clear()
    out, cost = rv.review_candidates(cands + [dict(cands[0], n=9, sha256="new", file="9.jpg")], DRAFT, ISSUE, ACC, fn, "m",
                                     cache=cache)
    assert calls == ["9.jpg", "9.jpg", "dup"] and all(c["review"]["grade"] == "P" for c in out)  # 새 사진만 + 통과 묶음이 바뀌어 중복 묶기 1회


def test_watermark_rejected():
    """1차에서 워터마크가 보이면 바로 버리지 않고 3차 워터마크 검사(자르기)로 넘긴다 (I-5d). 구석 방송사 로고는 괜찮다."""
    base = {"ok": True, "kind": "방송화면", "people": 2, "scene_match": "맞음", "visible_text": "", "desc": "d"}
    grade, reasons = rv.decide(("caption", "c"), dict(base, watermark="워터마크"), 1)
    assert grade == "P" and any("워터마크 의심" in r for r in reasons)
    assert rv.decide(("caption", "c"), dict(base, watermark="구석로고"), 1)[0] == "P"


def test_watermark_check_rejects_passed_photo(tmp_path):
    """1차에서 통과해도 워터마크 전용 검사에서 '있음'이면 탈락."""
    f = tmp_path / "a.jpg"
    from PIL import Image
    Image.new("RGB", (800, 500), "gray").save(f)
    cand = {"n": 1, "file": str(f), "slot": 1, "query": "q", "caption": "이효리 눈물", "width": 800, "height": 500, "origin": "article"}

    def fake(system, user, schema, model, effort, images=None, **kw):
        props = schema["properties"]
        if "found" in props:
            data = {"found": "있음", "where": "가운데", "text": "스포츠"}
        else:
            data = {"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "", "watermark": "구석로고", "desc": "d"}
        return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.001, duration_ms=1, error=None, raw={})

    out, _ = rv.review_candidates([cand], {}, {"people": ["이효리"], "title": "t"}, {}, fake, "m")
    assert out[0]["review"]["grade"] == "F" and out[0]["review"]["watermark_check"]["found"] == "있음"


def test_thumbnail_caption_overlay_rejected(tmp_path):
    """올린 사람이 얹은 썸네일 문구가 있으면 탈락 (방송 자막은 괜찮음)."""
    f = tmp_path / "a.jpg"
    from PIL import Image
    Image.new("RGB", (800, 500), "gray").save(f)
    cand = {"n": 1, "file": str(f), "slot": 1, "query": "q", "caption": "이효리 눈물", "width": 800, "height": 500, "origin": "article"}

    def fake(overlay):
        def fn(system, user, schema, model, effort, images=None, **kw):
            if "overlay" in schema["properties"]:
                data = {"found": "없음", "overlay": overlay, "where": "아래", "text": "이효리가 눈물 쏟은 이유"}
            else:
                data = {"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "", "watermark": "구석로고", "desc": "d"}
            return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.0, duration_ms=1, error=None, raw={})
        return fn

    issue = {"people": ["이효리"], "title": "t"}
    assert rv.review_candidates([dict(cand)], {}, issue, {}, fake("있음"), "m")[0][0]["review"]["grade"] == "F"
    assert rv.review_candidates([dict(cand)], {}, issue, {}, fake("없음"), "m")[0][0]["review"]["grade"] == "P"


def test_person_photo_option():
    """I-3b: 장면이 달라도 주인공 1명이 글로 확인되면 인물 사진으로 통과(옵션). 여러 명·확인 안 됨은 그대로 탈락."""
    base = {"ok": True, "kind": "현장사진", "people": 1, "scene_match": "아님", "visible_text": "", "desc": "레드카펫", "watermark": "없음"}
    assert rv.decide(("caption", "설명 글의 주인공이 '이효리'"), base, 1)[0] == "F"  # 기본은 지금처럼 탈락
    grade, reasons = rv.decide(("caption", "설명 글의 주인공이 '이효리'"), base, 1, person_photos=True)
    assert grade == "P" and any("자료 사진" in r for r in reasons)
    assert rv.decide(("caption", "설명 글의 주인공이 '이효리'"), dict(base, people=3), 1, person_photos=True)[0] == "F"
    assert rv.decide(("unknown", "u"), base, 1, person_photos=True)[0] == "F"
    assert rv.decide(("caption", "설명 글의 주인공이 '이효리'"), dict(base, kind="카드뉴스"), 1, person_photos=True)[0] == "F"


def test_person_photo_excludes_magazine_cover_not_photoshoot():
    """잡지 표지·포스터는 뜬금없어 빼고, 표지 글씨 없는 화보는 인물 사진으로 쓴다 (2026-12-29 사용자)."""
    base = {"ok": True, "people": 1, "scene_match": "아님", "visible_text": "", "desc": "d", "watermark": "없음"}
    assert rv.decide(("caption", "설명 글의 주인공이 '이효리'"), dict(base, kind="화보"), 1, person_photos=True)[0] == "P"
    assert rv.decide(("caption", "설명 글의 주인공이 '이효리'"), dict(base, kind="포스터"), 1, person_photos=True)[0] == "F"
    assert rv.decide(("caption", "설명 글의 주인공이 '이효리'"), dict(base, kind="잡지표지", scene_match="맞음"), 1, person_photos=True)[0] == "F"


def test_title_subject_other_person_rejected(tmp_path):
    """제목에 이름이 '들어 있어도' 제목의 주인공이 다른 사람이면 쓰지 않는다 (2026-12-29 최민석 기사 사진)."""
    f = tmp_path / "a.jpg"
    from PIL import Image
    Image.new("RGB", (600, 750), "gray").save(f)
    cand = {"n": 1, "file": str(f), "slot": 1, "query": "q", "width": 600, "height": 750, "origin": "google",
            "caption": "이효리의 두 얼굴 그려낸 최민석…'저스트 메이크업2' 정상에"}
    seen = {}

    def fake(subject):
        def fn(system, user, schema, model, effort, images=None, **kw):
            seen["user"] = user
            if "overlay" in schema["properties"]:
                data = {"found": "없음", "overlay": "없음", "where": "", "text": ""}
            elif "same_scene" in schema["properties"]:
                data = {"same_scene": "같음", "target": 1, "reason": "r"}
            else:
                data = {"kind": "화보", "people": 1, "scene_match": "아님", "visible_text": "", "watermark": "없음",
                        "desc": "금발 인물 사진", "title_subject": subject}
            return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.001, duration_ms=1, error=None, raw={})
        return fn

    issue = {"headline_people": ["이효리"], "title": "t"}
    out, _ = rv.review_candidates([cand], {}, issue, {}, fake("최민석"), "m", person_photos=True)
    assert out[0]["review"]["grade"] == "F" and "최민석" in out[0]["review"]["reasons"][0]
    assert "최민석" in seen["user"]  # 제목이 모델에 전달됨
    out, _ = rv.review_candidates([cand], {}, issue, {}, fake("이효리"), "m", person_photos=True)
    assert out[0]["review"]["grade"] == "P" and out[0]["review"]["use"] == "인물"
    out, _ = rv.review_candidates([cand], {}, issue, {}, fake(""), "m", person_photos=True)
    assert out[0]["review"]["grade"] == "F"  # 주인공을 알 수 없으면 다른 장면 사진으로 쓰지 않음


def test_duplicate_crops_keep_largest(tmp_path):
    """같은 원본을 다르게 자른 사진은 가장 큰 것 하나만 남긴다 (I-3, 2026-12-29 i02)."""
    from PIL import Image
    cands = []
    for n, size in ((1, (600, 500)), (2, (800, 700)), (3, (700, 500))):
        f = tmp_path / f"{n}.jpg"
        Image.new("RGB", size, (n * 40, 90, 90)).save(f)
        cands.append({"n": n, "file": str(f), "slot": 1, "query": "q", "caption": "이효리 눈물", "width": size[0],
                      "height": size[1], "origin": "article", "sha256": f"s{n}"})

    def fn(system, user, schema, model, effort, images=None, **kw):
        props = schema["properties"]
        if "groups" in props:
            data = {"groups": [[1, 2, 3]]}  # 3번은 일대일 확인에서 '다름' → 남는다
        elif "same" in props:
            data = {"same": "같음" if "1.jpg" in images[1] else "다름", "reason": "r"}
        elif "overlay" in props:
            data = {"found": "없음", "overlay": "없음", "where": "", "text": ""}
        else:
            data = {"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "", "watermark": "없음", "desc": "d",
                    "title_subject": "이효리"}
        return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.001, duration_ms=1, error=None, raw={})

    out, _ = rv.review_candidates(cands, {}, {"headline_people": ["이효리"], "title": "t"}, {}, fn, "m")
    grades = {c["n"]: c["review"]["grade"] for c in out}
    assert grades == {1: "F", 2: "P", 3: "P"} and "2번과 같은 원본" in out[0]["review"]["reasons"][-1]


def test_duplicate_groups_merge_overlaps():
    def fn(**kw):
        return LlmResult(ok=True, data={"groups": [[1, 3, 4], [2, 3], [5, 6]]}, text="", model="m", usage={}, cost_usd=0.0,
                         duration_ms=1, error=None, raw={})
    r = rv.duplicate_groups([{"file": f"{k}.jpg"} for k in range(6)], fn, "m")
    assert r["groups"] == [[1, 2, 3, 4], [5, 6]]


def test_subject_check_accepts_other_issue_people_and_empty_words():
    acc = rv.Accounts([]) if hasattr(rv, "Accounts") else {}
    base = ("caption", "c")
    assert rv.subject_check(base, "수지", ["송혜교", "수지"], acc)[0] == "caption"  # 이슈에 나오는 인물
    assert rv.subject_check(base, "최민석", ["이효리", "그레이스안"], acc)[0] == "fail"
    for empty in ('""', "빈 문자열", "없음", " "):
        assert rv.subject_check(base, empty, ["송혜교"], acc) == base


def test_edge_watermark_cropped_or_dropped(tmp_path):
    """가장자리 워터마크는 잘라 내고 다시 검사해 깨끗하면 사본을 쓴다. 가운데거나 잘라도 남으면 탈락 (I-5d)."""
    from PIL import Image
    f = tmp_path / "a.jpg"
    Image.new("RGB", (1000, 600), "gray").save(f)
    cand = {"n": 1, "file": str(f), "slot": 1, "query": "q", "caption": "이효리 눈물", "width": 1000, "height": 600, "origin": "article"}

    def fake(answers):
        seq = iter(answers)

        def fn(system, user, schema, model, effort, images=None, **kw):
            props = schema["properties"]
            if "edge" in props:
                data = next(seq)
            else:
                data = {"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "", "watermark": "없음",
                        "desc": "d", "title_subject": "이효리"}
            return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.0, duration_ms=1, error=None, raw={})
        return fn
    wm = {"found": "있음", "overlay": "없음", "where": "오른쪽 아래", "text": "뉴스", "edge": "아래", "face_ok": "예"}
    clean = {"found": "없음", "overlay": "없음", "where": "", "text": "", "edge": "없음", "face_ok": "예"}
    out, _ = rv.review_candidates([dict(cand)], {}, {"headline_people": ["이효리"], "title": "t"}, {}, fake([wm, clean]), "m")
    c = out[0]
    assert c["review"]["grade"] == "P" and c["file"].endswith("_crop1.jpg") and (c["width"], c["height"]) == (1000, 480)
    assert c["orig_file"] == str(f)
    center = dict(wm, edge="가운데")
    out, _ = rv.review_candidates([dict(cand)], {}, {"headline_people": ["이효리"], "title": "t"}, {}, fake([center]), "m")
    assert out[0]["review"]["grade"] == "F"
    out, _ = rv.review_candidates([dict(cand)], {}, {"headline_people": ["이효리"], "title": "t"}, {}, fake([wm, wm, wm]), "m")
    assert out[0]["review"]["grade"] == "F"  # 두 번 잘라도 남으면 버림
    face = dict(clean, face_ok="아니오")
    out, _ = rv.review_candidates([dict(cand)], {}, {"headline_people": ["이효리"], "title": "t"}, {}, fake([wm, face]), "m")
    assert out[0]["review"]["grade"] == "F"  # 잘라서 얼굴이 잘리면 버림


def test_crop_too_small_dropped(tmp_path):
    from PIL import Image
    f = tmp_path / "a.jpg"
    Image.new("RGB", (480, 384), "gray").save(f)
    assert rv.crop_edge(str(f), "아래", str(tmp_path / "b.jpg"), orig_area=480 * 384) is None  # 폭 500 미만
    Image.new("RGB", (1000, 600), "gray").save(f)
    assert rv.crop_edge(str(f), "위", str(tmp_path / "b.jpg"), orig_area=1000 * 600) == (1000, 480)
    assert rv.crop_edge(str(tmp_path / "b.jpg"), "위", str(tmp_path / "c.jpg"), orig_area=1000 * 600) == (1000, 384)
    assert rv.crop_edge(str(tmp_path / "c.jpg"), "위", str(tmp_path / "d.jpg"), orig_area=1000 * 600) is None  # 원본의 60% 미만


def test_collage_panels_rejected(tmp_path):
    """1차가 방송화면으로 본 사진도 워터마크 검사에서 3칸 이상이면 콜라주로 탈락 (I-5)."""
    f = tmp_path / "a.jpg"
    from PIL import Image
    Image.new("RGB", (1200, 1300), "gray").save(f)
    cand = {"n": 1, "file": str(f), "slot": 1, "query": "q", "caption": "이효리 눈물", "width": 1200, "height": 1300, "origin": "article"}

    def make(panels):
        def fn(system, user, schema, model, effort, images=None, **kw):
            if "edge" in schema["properties"]:
                data = {"found": "없음", "overlay": "없음", "where": "", "text": "", "edge": "없음", "face_ok": "예", "panels": panels}
            else:
                data = {"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "", "watermark": "없음",
                        "desc": "d", "title_subject": "이효리"}
            return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.0, duration_ms=1, error=None, raw={})
        return fn
    issue = {"headline_people": ["이효리"], "title": "t"}
    assert rv.review_candidates([dict(cand)], {}, issue, {}, make(9), "m")[0][0]["review"]["grade"] == "F"
    assert rv.review_candidates([dict(cand)], {}, issue, {}, make(2), "m")[0][0]["review"]["grade"] == "P"


def test_person_photo_two_named_people():
    """자료 사진: 여러 명이면 설명 글에 그만큼 이슈 인물 이름이 있어야 한다."""
    scene = {"scene_match": "아님", "people": 2, "kind": "셀카"}
    person = ("caption", "설명 글의 주인공이 '송혜교'")
    assert rv.is_person_photo(person, scene, named=2)
    assert not rv.is_person_photo(person, scene, named=1)
    assert rv.is_person_photo(person, dict(scene, people=1))
    assert rv.is_person_photo(person, dict(scene, kind="기타"), named=2)  # i02 둘이 찍은 사진이 '기타'로 판정됨
    assert not rv.is_person_photo(person, dict(scene, kind="포스터"), named=2)


def test_scene_vote_majority():
    """2번 같으면 끝, 다르면 3번째로 가른다. 셋 다 다르면 장면은 판단불가."""
    def seq(answers):
        it = iter(answers)
        calls = []

        def fn(system, user, schema, model, effort, images=None, **kw):
            calls.append(1)
            k, m = next(it)
            data = {"kind": k, "people": 1, "scene_match": m, "visible_text": "", "watermark": "없음", "desc": f"{k}{m}",
                    "title_subject": ""}
            return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.001, duration_ms=1, error=None, raw={})
        return fn, calls
    c = {"file": "a.jpg", "caption": ""}
    fn, calls = seq([("방송화면", "맞음"), ("방송화면", "맞음")])
    r = rv.scene_vote(c, "n", fn, "m", 3)
    assert len(calls) == 2 and r["scene_match"] == "맞음"
    fn, calls = seq([("방송화면", "판단불가"), ("방송화면", "아님"), ("방송화면", "아님")])
    r = rv.scene_vote(c, "n", fn, "m", 3)
    assert len(calls) == 3 and r["scene_match"] == "아님" and r["desc"] == "방송화면아님" and abs(r["cost_usd"] - 0.003) < 1e-9
    fn, calls = seq([("방송화면", "맞음"), ("콜라주", "일부"), ("기타", "아님")])
    r = rv.scene_vote(c, "n", fn, "m", 3)
    assert r["scene_match"] == "판단불가"


def test_sex_mismatch_drops_other_person_from_caption():
    """설명 글로만 확인된 사진인데 사람 성별이 주인공과 다르면 탈락 (2026-12-30 전소미 편에 남자 연예인 화보가 들어감)."""
    def c(n, sexes, person="caption", grade="P"):
        return {"n": n, "review": {"grade": grade, "pass": grade == "P", "person": person, "people": len(sexes),
                                   "sexes": sexes, "reasons": []}}
    out = [c(1, ["여"]), c(3, ["여", "여"]), c(7, ["여", "남"]), c(12, ["남"]), c(15, ["여"]), c(20, ["남"], person="pass")]
    assert rv.main_sex(out) == "여"
    rv.sex_mismatch(out, "전소미")
    assert [(x["n"], x["review"]["grade"]) for x in out] == [(1, "P"), (3, "P"), (7, "P"), (12, "F"), (15, "P"), (20, "P")]
    assert "이슈 인물로도 확인 안 됨" in out[3]["review"]["reasons"][-1]


def test_sex_mismatch_skips_when_unclear():
    out = [{"n": k, "review": {"grade": "P", "person": "caption", "sexes": s, "reasons": []}}
           for k, s in enumerate([["여"], ["남"], ["모름"]])]
    assert rv.main_sex(out) is None  # 확인 사진이 모자라거나 갈리면 정하지 않는다
    rv.sex_mismatch(out, "x")
    assert all(x["review"]["grade"] == "P" for x in out)


def test_sex_mismatch_keeps_related_issue_person():
    """주인공 성별이 없어도 설명 글에 이슈의 다른 인물 이름이 있으면 그 인물 사진으로 통과 (사용자: 관련 있는 사람이면 ㅇㅋ)."""
    def c(n, sexes, cap=""):
        return {"n": n, "caption": cap, "review": {"grade": "P", "pass": True, "person": "caption", "people": len(sexes),
                                                   "sexes": sexes, "visible_text": "", "reasons": []}}
    out = [c(1, ["여"]), c(2, ["여"]), c(3, ["여"]), c(4, ["남"], "주종혁·전소미 열혈바지사장 도전"), c(5, ["남"], "전소미 등 생업 대행")]
    rv.sex_mismatch(out, "전소미", ["전소미", "주종혁"], {})
    assert out[3]["review"]["grade"] == "P" and out[3]["review"]["related"] == ["주종혁"]
    assert out[4]["review"]["grade"] == "F"


def test_other_post_thumbnail_fails_person_check():
    """사진 주소의 게시글 번호가 기사 번호와 다르면 다른 기사 썸네일 (2026-12-30 cashfeed)."""
    thumb = {"source_url": "https://cdn.cashfeed.co.kr/post/16613924/thumbnail/05d458a116.jpg",
             "page_url": "https://www.cashfeed.co.kr/posts/16614313", "caption": "전소미 등 생업 대행"}
    assert rv.person_check(thumb, "전소미", Accounts([]))[0] == "fail"
    own = dict(thumb, source_url="https://cdn.cashfeed.co.kr/post/16614313/body/1.jpg")
    assert rv.person_check(own, "전소미", Accounts([]))[0] == "caption"
    plain = dict(thumb, source_url="https://img.example.com/2026/12/30/abc.jpg")  # 번호 없는 주소는 그대로
    assert rv.person_check(plain, "전소미", Accounts([]))[0] == "caption"


def test_related_issue_person_photo_passes(tmp_path):
    """주인공 이름은 없어도 설명 글이 이슈의 다른 인물을 가리키면 그 인물 사진으로 통과 (2026-12-30 SBS 연예대상 편:
    문근영·주우재 사진이 '주인공과 다른 장면'으로 다 떨어져 글 뒤쪽에 사진이 없었다)."""
    issue = {"title": "SBS 연예대상", "summary": "s", "headline_people": ["이서진", "문근영"], "people": ["이서진", "문근영"]}

    def call(**kw):
        subj = "문근영" if "문근영" in kw["user"] else ("이서진" if "이서진" in kw["user"] else "")
        if "기준 사진" in kw["user"]:
            return LlmResult(ok=True, data={"same_scene": "다름", "target": 0, "reason": "옷이 다름"}, cost_usd=0.0)
        if "schema" in kw and "watermark" not in kw["schema"]["properties"] or "kind" not in kw["schema"]["properties"]:
            return LlmResult(ok=True, data={k: ("없음" if v.get("enum") else "") for k, v in kw["schema"]["properties"].items()} , cost_usd=0.0)
        return LlmResult(ok=True, data={"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "",
                                        "watermark": "없음", "desc": "d", "sexes": ["모름"], "title_subject": subj}, cost_usd=0.0)
    cands = [{"n": 1, "file": "a.jpg", "sha256": "a", "caption": "이서진, 올해의 예능인상", "slot": "s1", "origin": "article", "width": 800, "height": 600},
             {"n": 2, "file": "b.jpg", "sha256": "b", "caption": "배우 문근영, 여자 신인상 수상", "slot": "s1", "origin": "google", "width": 800, "height": 600},
             {"n": 3, "file": "c.jpg", "sha256": "c", "caption": "배우 김아무개 축하 무대", "slot": "s1", "origin": "google", "width": 800, "height": 600}]
    out, _ = rv.review_candidates(cands, {}, issue, Accounts([]), call, "m", votes=1, workers=1)
    by = {c["n"]: c["review"] for c in out}
    assert by[1]["grade"] == "P" and not by[1].get("related")
    assert by[2]["grade"] == "P" and by[2]["related"] == ["문근영"]
    assert by[3]["grade"] == "F"
