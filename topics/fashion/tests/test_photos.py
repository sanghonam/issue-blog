"""패션 사진 단계 — LLM·네트워크 없이 (가짜 이미지·가짜 모델)."""
import json
from types import SimpleNamespace

from PIL import Image, ImageDraw

from stages.stage06_images import review as R6
from topics.fashion.photos import collect as C
from topics.fashion.photos import review as PR
from topics.fashion.photos import run as RUN

PAGE = """<div class="se-component se-text">글</div>
<div class="se-component se-image se-l-default"><a data-linkdata='{"id" : "SE-1", "src" : "https://mblogthumb-phinf.pstatic.net/a/b.jpg", "originalWidth" : "900", "originalHeight" : "1200", "fileSize": "1"}'></a>
<div class="se-module se-module-text se-caption"><p class="se-text-paragraph"><span>사진=OSEN</span></p></div></div>
<div class="se-component se-image se-l-default"><a data-linkdata='{"id" : "SE-2", "src" : "https://mblogthumb-phinf.pstatic.net/a/small.png", "originalWidth" : "200", "originalHeight" : "200", "fileSize": "1"}'></a></div>
"""


def test_parse_post_images():
    ims = C.parse_post_images(PAGE)
    assert ims == [{"src": "https://mblogthumb-phinf.pstatic.net/a/b.jpg?type=w966", "width": 900, "height": 1200, "caption": "사진=OSEN"}]


def test_scene_sources_only_same_scene():
    c = {"claims": [{"blog": "a", "about": True, "same_scene": True}, {"blog": "b", "about": True, "same_scene": False}],
         "read": [{"blog": "a", "url": "u1"}, {"blog": "b", "url": "u2"}]}
    assert [s["url"] for s in C.scene_sources(c)] == ["u1"]


def test_classify_reject_rules():
    base = {"ok": True, "kind": "스타", "outfit_match": "맞음", "ai_generated": "아니오", "text_heavy": "아니오",
            "model_person": "아니오", "product_match": "판단불가"}
    assert PR.classify_reject(base, info=False) is None
    assert PR.classify_reject(dict(base, ai_generated="예"), False) == "AI 생성 이미지"
    assert PR.classify_reject(dict(base, kind="블로거 개인"), False) == "블로거 개인 사진"
    assert PR.classify_reject(dict(base, text_heavy="예"), False) == "글자 많은 캡처"
    assert PR.classify_reject(dict(base, outfit_match="아님"), False) == "다른 착장"
    shop = dict(base, kind="상품컷", product_match="맞음", model_person="예")
    assert PR.classify_reject(shop, info=False) == "상품컷 (장면형이라 안 씀)"
    assert PR.classify_reject(shop, info=True) is None and PR.use_of(shop) == "상품 확인용 (모델 화보)"
    assert PR.wm_reject({"ok": True, "found": "있음"}) == "워터마크 (가운데라 못 자름)"
    assert PR.wm_reject({"ok": True, "found": "있음", "crops": [{"edge": "아래"}]}) == "워터마크 (잘라도 남음)"
    assert "구석의 작은 로고라도 언론사" in PR.WM_SYSTEM
    assert PR.wm_reject({"ok": True, "found": "없음", "overlay": "없음", "panels": 4}) == "콜라주"


def _img(path, color, size=(800, 1000), mark=None):
    """서로 다른 사진: 색·씨앗마다 다른 무늬 (dHash가 구분하도록)."""
    import random
    rnd = random.Random(sum(color) * 7 + (sum(mark) if mark else 0))
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    for _ in range(12):
        x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
        d.rectangle([x, y, x + rnd.randrange(50, 300), y + rnd.randrange(50, 300)],
                    fill=(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
    im.save(path, "JPEG")
    return str(path)


class FakeModel:
    """파일 이름의 표시로 답한다: blogger / ai / wm / other(다른 장면)."""

    def __call__(self, system, user, schema, model, effort, images):
        f = " ".join(images)
        cost = 0.001
        if system == PR.CLASSIFY_SYS:
            kind = "블로거 개인" if "blogger" in f else "상품컷" if "shop" in f else "스타"
            return SimpleNamespace(ok=True, cost_usd=cost, data={
                "kind": kind, "outfit_match": "맞음", "ai_generated": "예" if "ai" in f else "아니오", "text_heavy": "아니오",
                "model_person": "아니오", "product_match": "맞음", "press_mark": "아니오", "face_visible": "예", "reason": "가짜"})
        if system == PR.WM_SYSTEM:   # wm: 가운데 워터마크(버림), edgewm: 아래 가장자리 → 잘라 낸 사본(_crop)은 깨끗
            edge = "edgewm" in f and "_crop" not in f
            return SimpleNamespace(ok=True, cost_usd=cost, data={"found": "있음" if ("wm" in f and "edgewm" not in f) or edge else "없음",
                                                                 "overlay": "없음", "where": "", "text": "",
                                                                 "edge": "아래" if edge else "가운데", "face_ok": "예", "panels": 1})
        if system == PR.PERSON_SYS:
            main = [k for k, im in enumerate(images, 1) if "other" not in im]
            oth = [k for k, im in enumerate(images, 1) if "other" in im]
            return SimpleNamespace(ok=True, cost_usd=cost, data={"groups": [main, oth] if oth else [main], "unsure": [], "reason": "가짜"})
        if system == PR.PICK_SYS:   # 모두 다른 묶음, 받은 순서대로
            n = len(images)
            return SimpleNamespace(ok=True, cost_usd=cost, data={"groups": [{"photos": [k], "best": k, "framing": "전신", "place": "거리"}
                                                                            for k in range(1, n + 1)], "order": list(range(1, n + 1)), "reason": "가짜"})
        if system == PR.PRODUCT_SYS:   # 파일 이름에 otherprod가 있으면 다른 모델
            same = [k for k, im in enumerate(images, 1) if "otherprod" not in im]
            oth = [k for k, im in enumerate(images, 1) if "otherprod" in im]
            return SimpleNamespace(ok=True, cost_usd=cost, data={"groups": [{"photos": g, "what": "가짜"} for g in (same, oth) if g]})
        if system == R6.DUP_SYSTEM:
            return SimpleNamespace(ok=True, cost_usd=cost, data={"groups": []})
        if system == PR.MAIN_SYS:   # 대표 사진 순위: 받은 순서대로
            return SimpleNamespace(ok=True, cost_usd=cost, data={"ranking": list(range(1, len(images) + 1)), "reason": "가짜"})
        if "정사각형" in system:
            return SimpleNamespace(ok=True, cost_usd=cost, data={"best": 1, "reason": "가짜"})
        raise AssertionError(system[:30])


def test_review_pipeline(tmp_path):
    colors = {"s1": (10, 20, 30), "s2": (200, 30, 40), "s3": (30, 200, 60), "blogger": (90, 90, 10), "ai": (5, 150, 220),
              "wm": (220, 220, 0), "edgewm": (60, 60, 200), "other": (120, 0, 120)}
    photos = []
    for k, (name, col) in enumerate(colors.items()):
        f = _img(tmp_path / f"{name}.jpg", col, mark=(k * 30 % 255, 255, 0))
        photos.append({"file": f, "origin": "blog", "blog": f"b{k}", "caption": ""})
    photos.append({"file": _img(tmp_path / "tiny.jpg", (0, 0, 0), size=(300, 300)), "origin": "blog", "blog": "b9", "caption": ""})
    c = {"id": "f01", "person": "차정원", "item": "실버 패딩", "scene_used": "부산 바다", "type": "장면형", "m1": {}}
    rv = PR.Reviewer(FakeModel(), workers=2, log=lambda m: None).review(c, photos, tmp_path)
    why = {p["file"].split("\\")[-1].split("/")[-1]: p.get("reject") for p in photos}
    assert why["tiny.jpg"] == "작은 사진" and why["blogger.jpg"] == "블로거 개인 사진" and why["ai.jpg"] == "AI 생성 이미지"
    assert why["wm.jpg"] == "워터마크 (가운데라 못 자름)" and why["other.jpg"].startswith("다른 사람")
    edge = next(p for p in photos if "edgewm" in p.get("orig_file", ""))      # 가장자리 워터마크는 잘라 낸 사본으로 남는다
    assert edge["reject"] is None and edge["file"].endswith("_crop1.jpg") and edge["watermark"]["crops"][0]["edge"] == "아래"
    assert rv["kept"] == 4 and rv["enough"] and rv["main"]["ok"] and rv["by_kind"]["블로거 개인"] == 1


def test_run_with_fakes(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    files = {f"https://x/{k}.jpg": _img(src / f"{k}.jpg", (k * 40, 10, 10), mark=(0, k * 60, 0)) for k in range(4)}
    page = "".join(f"""<div class="se-component se-image"><a data-linkdata='{{"src" : "https://x/{k}.jpg", "originalWidth" : "800", "originalHeight" : "1000"}}'></a></div>"""
                   for k in range(4))
    c = {"id": "f04", "person": "전소연", "person_key": "전소연", "item": "드레스", "type": "장면형", "m1": {},
         "claims": [{"blog": "a", "about": True, "same_scene": True}], "read": [{"blog": "a", "url": "https://m.blog.naver.com/a/1"}]}

    def dl(url, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(open(files[url.split("?")[0]], "rb").read())
        return True
    rep = RUN.run([c], ["f04"], tmp_path / "out", "2026-12-30", get_page=lambda u: page, browser=None,
                  reviewer=PR.Reviewer(FakeModel(), workers=2), script_fn=None, download_fn=dl, log=lambda m: None)
    assert rep["items"][0]["kept"] == 4 and rep["items"][0]["collected"]["blog"] == 4
    assert json.loads((tmp_path / "out" / "photos.json").read_text(encoding="utf-8"))["items"][0]["decision"] == "사용"


def test_main_person_group():
    assert PR.main_person_group([[1, 2], [3, 4, 5]], 5, named=set()) == {3, 4, 5}
    assert PR.main_person_group([[1, 2], [3, 4, 5]], 5, named={1}) == {1, 2}   # 이름 있는 사진 쪽
    assert PR.main_person_group([], 3, set()) == set()


def test_judge_needs_face():
    star = lambda face: {"use": "스타 사진", "classify": {"face_visible": face}}
    prod = {"use": "상품 사진"}
    assert PR.judge([star("예"), star("아니오"), star("아니오"), star("아니오")]) == (True, "사용")
    assert PR.judge([star("예"), star("아니오"), star("아니오"), prod, prod]) == (True, "사용")   # 스타 3 + 상품 1
    assert PR.judge([star("아니오")] * 4)[1] == "글감 바꿈 (얼굴 보이는 스타 사진 없음)"
    assert PR.judge([star("예"), star("예"), prod, prod, prod])[1] == "글감 바꿈 (글에 넣을 사진 4장 미만)"   # 탑 신발: 스타 2 + 상품
    assert PR.judge([star("예"), star("예"), star("예"), {"use": "상품 확인용 (모델 화보)"}])[1] == "글감 바꿈 (글에 넣을 사진 4장 미만)"


def test_split_two_panel(tmp_path):
    """2단 사진은 경계에서 두 장으로, 한 장짜리 사진은 그대로."""
    import numpy as np
    from PIL import Image
    from topics.fashion.photos.split import find_split, split_file
    rng = np.random.default_rng(0)
    left = rng.integers(0, 90, (500, 380, 3), dtype=np.uint8)
    right = rng.integers(160, 255, (500, 400, 3), dtype=np.uint8)
    two = tmp_path / "two.jpg"
    Image.fromarray(np.concatenate([left, right], axis=1)).save(two)
    kind, a, b = find_split(two)
    assert kind == "v" and abs(a - 380) <= 2
    files = split_file(two, tmp_path / "out", "two")
    assert len(files) == 2 and all(min(Image.open(f).size) >= 300 for f in files)
    one = tmp_path / "one.jpg"
    Image.fromarray(rng.integers(0, 255, (500, 780, 3), dtype=np.uint8)).save(one)
    assert find_split(one) is None


def test_pick_plan_one_per_group_and_limit():
    r = {"groups": [{"photos": [1, 2, 3], "best": 2}, {"photos": [4], "best": 4}, {"photos": [5, 6], "best": 9}],
         "order": [3, 1, 2]}
    use, drop = PR.pick_plan(r, n=7, limit=3)
    assert use == [5, 2, 4]                       # 묶음 순서대로 묶음마다 1장, best가 이상하면 묶음 첫 장
    assert drop[1] == 2 and drop[3] == 2 and drop[6] == 5
    assert drop[7] is None                        # 묶음에 없던 7은 혼자 한 묶음 → 3장 넘어 빠짐
    use, drop = PR.pick_plan({"groups": [], "order": []}, n=2)
    assert use == [1, 2] and not drop             # 답이 비어도 다 쓴다


def test_llm_queries_clean_and_fallback():
    from types import SimpleNamespace as NS
    from topics.fashion.photos import collect as CC
    c = {"id": "f04", "person": "탑", "person_key": "탑", "item": "신발", "type": "정보형", "scene_used": "크리스마스 탑·나나 데이트",
         "m1": {"brand": {"brand": "발렌시아가", "product": "스페이스 슈 실버"}}, "claims": [{"same_scene": True, "scene": "탑·나나 반려견과 외출"}]}
    good = lambda **k: NS(ok=True, data={"queries": [{"role": "scene", "q": "빅뱅 탑 크리스마스 데이트"}, {"role": "with", "q": "탑 나나, 반려견 (외출)"},
                                                     {"role": "item", "q": "탑 은색 발렌시아가 신발"}, {"role": "product", "q": "발렌시아가 스페이스 슈 실버 689242W0FOC8101"},
                                                     {"role": "event", "q": "탑"}]})
    qs, by = CC.llm_queries(c, good)
    assert by == "llm" and [x["q"] for x in qs] == ["빅뱅 탑 크리스마스 데이트", "탑 나나 반려견 외출", "탑 은색 발렌시아가 신발", "발렌시아가 스페이스 슈 실버"]
    qs, by = CC.llm_queries(c, lambda **k: NS(ok=False, data=None))
    assert by == "rule" and qs == CC.google_queries(c)
    qs, by = CC.llm_queries({**c, "type": "장면형"}, good)     # 장면형이면 product 검색어는 버림
    assert "발렌시아가 스페이스 슈 실버" not in [x["q"] for x in qs]


def test_product_keep_uses_blog_photos_as_reference():
    P = lambda origin, cap="": {"origin": origin, "caption": cap}
    prods = [P("blog"), P("blog"), P("google", "남성's 슈즈 | 발렌시아가 KR"), P("google", "발렌시아가 - 23SS 스페이스 슈즈")]
    prod, bw = "Space Shoe Silver (스페이스 슈 실버), 모델번호 689242W0FOC8101", ("발렌시아가", "Balenciaga")
    assert PR.product_keep([{"photos": [1, 2, 4]}, {"photos": [3]}], prods, prod, bw) == {1, 2, 4}   # 블로그 사진이 든 묶음
    assert not PR.caption_names_product("남성's 슈즈 | 발렌시아가 KR", prod, bw)                        # 목록 페이지 (슈 ≠ 슈즈)
    assert PR.caption_names_product("Balenciaga Space Shoe Silver 남성 - 689242", prod, bw)
    g_only = [P("google", "남성's 슈즈 | 발렌시아가 KR"), P("google", "발렌시아가 - 23SS 스페이스 슈즈")]
    assert PR.product_keep([{"photos": [1]}, {"photos": [2]}], g_only, prod, bw) == {2}             # 블로그 사진 없으면 제목에 이름 있는 쪽
    assert PR.product_keep([{"photos": [1]}], g_only[:1], prod, bw) == set()                        # 이름도 없으면 안 남김


def test_trim_stars_rejects_overflow_instead_of_passing():
    # 2026-12-31 장도연 글: 사람 검사는 앞 16장만 받고 나머지가 그대로 통과해 다른 사람 사진 34장이 발행됨
    ph = [{"n": k, "origin": "google", "caption": "MBC 방송연예대상 포토월", "width": 1000 + k, "height": 1000} for k in range(1, 21)]
    ph += [{"n": 21, "origin": "blog", "caption": "", "width": 500, "height": 500},
           {"n": 22, "origin": "google", "caption": "장도연 화이트 드레스", "width": 500, "height": 500}]
    kept = PR.trim_stars(ph, {"장도연"}, 5)
    assert [p["n"] for p in kept] == [18, 19, 20, 21, 22]
    assert all(p.get("reject", "").startswith("장수 넘침") for p in ph if p["n"] < 18) and not any(p.get("reject") for p in kept)


def test_extra_photos_need_name_event_and_same_kind():
    # 2026-12-31 사용자: 다른 시상식 드레스는 보태도 되지만 "시상식 하는데 갑자기 낚시 옷이 나오면 안 되잖어"
    ph = [{"n": 1, "reject": "다른 착장", "caption": "포토] 장도연, '여신' (2025 MBC 방송연예대상)", "width": 900, "height": 1200},
          {"n": 2, "reject": "장수 넘침 (검수는 40장까지)", "caption": "오마이포토] 'SBS 연예대상' 장도연, 당당한 멋짐", "width": 800, "height": 1200},
          {"n": 3, "reject": "다른 착장", "caption": "장도연 낚시 예능 2025 도시어부", "width": 800, "height": 1200},
          {"n": 4, "reject": "다른 착장", "caption": "MBC 방송연예대상 포토월", "width": 800, "height": 1200},      # 이름 없음
          {"n": 5, "reject": "글자 많은 캡처", "caption": "장도연 2025 시상식", "width": 800, "height": 1200},        # 다른 이유로 탈락
          {"n": 6, "caption": "장도연 2026 MBC 방송연예대상", "width": 800, "height": 1200}]                        # 본문 사진
    cands = PR.extra_candidates(ph, {"장도연"})
    assert [p["n"] for p in cands] == [1, 3, 2]
    ok = {"other_event": True, "same_place_kind": True, "same_item_kind": True, "clear_subject": True}
    items = [{"no": 1, "event": "2025 MBC 방송연예대상", "outfit": "흰 원숄더 드레스", "look": 1, **ok},
             {"no": 2, "event": "2025 도시어부", "outfit": "낚시 조끼", "look": 2, **{**ok, "same_place_kind": False, "same_item_kind": False}},
             {"no": 3, "event": "2025 SBS 연예대상", "outfit": "검은 벨벳 드레스", "look": 3, **ok}]   # 설명에 '2025'가 없음 → 지어낸 행사 이름
    assert PR.extra_plan(items, cands) == [(1, "2025 MBC 방송연예대상", "흰 원숄더 드레스")]
    assert PR.extra_plan([dict(items[0], clean_photo=False)], cands) == []   # 방송 화면 캡처는 안 씀
    items[2]["event"] = "SBS 연예대상"
    assert [k for k, _, _ in PR.extra_plan(items, cands)] == [1, 3]
    assert PR.extra_plan([dict(items[0], look=1), dict(items[2], look=1)], cands) == [(1, "2025 MBC 방송연예대상", "흰 원숄더 드레스")]
