"""가짜 HTTP·LLM·브라우저로 F1→F3 한 바퀴 (네트워크·LLM 없음)."""
import json
from datetime import datetime
from types import SimpleNamespace

from topics.fashion.select import run as R
from topics.fashion.select.browser import Browser

NOW = datetime(2026, 12, 30, 21, 0, tzinfo=R.KST)
MS = int(datetime(2026, 12, 30, 10, 0, tzinfo=R.KST).timestamp() * 1000)
OLD = int(datetime(2026, 12, 20, 10, 0, tzinfo=R.KST).timestamp() * 1000)

LISTS = {
    "a": [{"logNo": 224000000001, "titleWithInspectMessage": "장원영 코트 410만원 정보", "addDate": MS},
          {"logNo": 224000000002, "titleWithInspectMessage": "옛날 글", "addDate": OLD}],
    "b": [{"logNo": 224000000011, "titleWithInspectMessage": "아이브 장원영 롱코트", "addDate": MS}],
    "c": [{"logNo": 224000000021, "titleWithInspectMessage": "수지 드레스 레드카펫", "addDate": MS}],
    "d": [{"logNo": 224000000031, "titleWithInspectMessage": "수지 백상 드레스", "addDate": MS}],
}
PAGE = ('<div id="_post_property" addDate="{ms}"></div><div class="se-main-container">'
        '<p class="se-text-paragraph">{t}</p></div><div class="_checkVisible"></div>')


class FakeHttp:
    def __init__(self):
        self.urls = []

    def get_text(self, url, headers=None, cache_path=None):
        self.urls.append(url)
        if "/api/blogs/" in url:
            bid = url.split("/api/blogs/")[1].split("/")[0]
            return SimpleNamespace(ok=True, text=json.dumps({"result": {"items": LISTS.get(bid, [])}}))
        return SimpleNamespace(ok=True, text=PAGE.format(ms=MS, t="본문 " + url[-3:]))


def fake_llm(system, user, schema, **kw):
    if system.startswith("너는 네이버 블로그 글 제목"):
        labels = []
        for line in user.splitlines():
            i, t = line.split(". ", 1)
            if "장원영" in t:
                labels.append({"i": int(i), "person": "장원영", "item": "블랙 코트", "scene": "공항"})
            elif "수지" in t:
                labels.append({"i": int(i), "person": "수지", "item": "화이트 드레스", "scene": "레드카펫"})
        return SimpleNamespace(ok=True, data={"labels": labels}, cost_usd=0.001)
    if "블로그 글 여러 개" in system:
        n = user.count("[B")
        won = "장원영" in user
        # 블로그 아이디로 답하는 경우(실제 Haiku가 그렇게 답함)도 섞는다
        ids = [x.split(", ")[0] for x in user.split("[B")[1:]]
        ids = [x.split("(")[1] for x in ids]
        claims = [{"blog": f"B{k}" if k % 2 else ids[k - 1], "about": True, "scene": "공항", "same_scene": True, "scene_date": "2026-12-29",
                   "similar": False, "brand": "미우미우" if won else "", "brand_en": "MIU MIU" if won else "",
                   "product": "울 롱코트" if won else "", "price": "4,100,000원" if won else ""} for k in range(1, n + 1)]
        return SimpleNamespace(ok=True, data={"scene_used": "공항 출국", "claims": claims}, cost_usd=0.002)
    if "네이버 쇼핑" in system:
        return SimpleNamespace(ok=True, data={"found": True, "same": True, "official_price": "3,900,000원",
                                              "low_price": "3,500,000원", "seller": "미우미우 공식", "sold_out": False,
                                              "evidence": "MIU MIU 울 롱코트"}, cost_usd=0.001)
    raise AssertionError(system[:20])


def fake_ego(script):
    out = json.loads(script.split("const OUT = ")[1].split(";")[0]) if "const OUT" in script else None
    if out:
        jobs = json.loads(script.split("const JOBS = ")[1].split(";\nconst OUT")[0])
        res = [{"id": j["id"], "ok": True, "text": "결과 " + j["url"],
                "links": ["https://blog.naver.com/zz9/224000000099", "https://blog.naver.com/a/224000000001"]} for j in jobs]
        open(out, "w", encoding="utf-8").write(json.dumps(res))
    return "done"


def test_one_round(tmp_path):
    http = FakeHttp()
    blogs = [{"id": b, "same_operator": "g1" if b in ("c", "d") else None} for b in "abcd"]
    br = Browser(tmp_path / "out", "t", runner=fake_ego, log=lambda m: None)
    r = R.Runner("2026-12-30", tmp_path / "out", tmp_path / "cache", blogs, {"llm_workers": 2},
                 http=http, llm=fake_llm, browser=br, now=NOW, log=lambda m: None)
    rep = r.run()
    assert rep["posts"] == 4 and rep["candidates"] == 2
    picks = json.loads((tmp_path / "out" / "picks.json").read_text(encoding="utf-8"))
    info, scene = picks["정보형"], picks["장면형"]
    assert len(info) == 1 and info[0]["person"] == "장원영" and info[0]["brand"] == "미우미우"
    assert info[0]["price"]["source"] == "shop" and info[0]["price"]["won"] == 3900000
    assert "12월 30일 네이버 쇼핑 기준" in info[0]["price"]["text"]
    # 수지: c·d는 같은 운영자지만 검색 글 zz9·a가 더해져 장면 블로그 3곳
    assert len(scene) == 1 and scene[0]["person"] == "수지" and scene[0]["scene_blogs"] == 3
    assert rep["llm_calls"] == 1 + 2 + 1 and rep["cost_usd"] > 0
    assert set(rep["steps"]) >= {"F1 글 목록", "F1 제목 판정", "F2-1 맞춰 보기(LLM)", "F2-2 쇼핑 판정(LLM)"}
    assert (tmp_path / "out" / "picks.md").read_text(encoding="utf-8").count("|") > 10
    # 같은 글은 한 번만 읽는다
    reads = [u for u in http.urls if "/api/" not in u]
    assert len(reads) == len(set(reads))
    # 두 번째 회차: 읽은 글이 같으니 맞춰 보기 판정을 다시 쓴다 (LLM 2번 줄어듦)
    r2 = R.Runner("2026-12-30", tmp_path / "out2", tmp_path / "cache", blogs, {"llm_workers": 2},
                  http=FakeHttp(), llm=fake_llm, browser=Browser(tmp_path / "out2", "t", runner=fake_ego, log=lambda m: None),
                  now=NOW, log=lambda m: None)
    rep2 = r2.run()
    assert rep2["llm_calls"] == 1 + 0 + 1 and r2.reused == 2
    assert json.loads((tmp_path / "out2" / "picks.json").read_text(encoding="utf-8"))["정보형"][0]["brand"] == "미우미우"


def test_shop_missing_uses_blog_price(tmp_path):
    def llm(system, user, schema, **kw):
        if "네이버 쇼핑" in system:
            return SimpleNamespace(ok=True, data={"found": False, "same": False, "official_price": "", "low_price": "",
                                                  "seller": "", "sold_out": False, "evidence": ""}, cost_usd=0)
        return fake_llm(system, user, schema)
    blogs = [{"id": b} for b in "ab"]
    r = R.Runner("2026-12-30", tmp_path / "o", tmp_path / "c", blogs, {}, http=FakeHttp(), llm=llm,
                 browser=Browser(tmp_path / "o", "t", runner=fake_ego, log=lambda m: None), now=NOW, log=lambda m: None)
    r.run()
    p = json.loads((tmp_path / "o" / "picks.json").read_text(encoding="utf-8"))["정보형"][0]["price"]
    assert p["source"] == "blog" and p["won"] == 4100000 and "12월 30일 블로그 글 기준" in p["text"]
    c = json.loads((tmp_path / "o" / "candidates.json").read_text(encoding="utf-8"))
    assert all(cl["posted"].startswith("2026-12-30T10:00") for x in c for cl in x["claims"])


def test_post_text_and_window():
    txt, posted = R.post_text(PAGE.format(ms=MS, t="가&amp;나\u200b"))
    assert txt == "가&나" and posted == "2026-12-30T10:00+09:00"
    end = R.window_end("2026-12-29", NOW)
    assert end.isoformat().startswith("2026-12-30T00:00")
    rows = [{"added_at": datetime(2026, 12, 28, 1, tzinfo=R.KST).isoformat()},
            {"added_at": datetime(2026, 12, 27, 1, tzinfo=R.KST).isoformat()}, {"added_at": None}]
    assert len(R.in_window(rows, end, 48)) == 1


def test_drop_reason():
    assert R.drop_reason({"scene_blogs": 1, "scene_date": "2026-12-29"}, 2) == "장면 일치 블로그 부족"
    assert R.drop_reason({"scene_blogs": 3, "scene_date": None}, 2) == "장면 날짜 모름"
    assert R.drop_reason({"scene_blogs": 3, "scene_date": "2026-11-01"}, 2) == "장면 날짜 오래됨"


def test_brand_product():
    assert R.brand_product("휠라", "휠라 에어플로우 다운") == "휠라 에어플로우 다운"
    assert R.brand_product("얀얀 (YANYAN)", "얀얀 LAZA 재킷") == "얀얀 LAZA 재킷"
    assert R.brand_product("로에베", "나파 재킷") == "로에베 나파 재킷"


def test_extra_check_between(tmp_path):
    """나중에 끼울 확인 단계(예: 뉴스) 자리: blogs와 shop 사이에서 m1을 고치고 retype."""
    seen = []

    def fake_news(runner, cands):
        for c in cands:
            seen.append(c["id"])
            if c["person"] == "수지":
                c["m1"]["scene_date"] = "2020-01-01"   # 옛 장면으로 확인됐다고 치면
                runner.retype(c)

    blogs = [{"id": b} for b in "abcd"]
    r = R.Runner("2026-12-30", tmp_path / "o", tmp_path / "c", blogs, {"f2_checks": ["blogs", "news", "shop"]},
                 http=FakeHttp(), llm=fake_llm, browser=Browser(tmp_path / "o", "t", runner=fake_ego, log=lambda m: None),
                 now=NOW, log=lambda m: None, checks={"news": fake_news})
    rep = r.run()
    assert len(seen) == 2 and rep["picks"] == {"정보형": 1, "장면형": 0} and rep["dropped"] == {"장면 날짜 오래됨": 1}


def test_browser_cache_by_url(tmp_path):
    calls = []

    def ego(script):
        calls.append(script)
        return fake_ego(script)
    b = Browser(tmp_path, "t", runner=ego, log=lambda m: None)
    r1 = b.fetch([{"id": "f01", "url": "https://x/a"}, {"id": "f02", "url": "https://x/b"}], "s")
    # 다음 실행에서 번호가 바뀌어도 주소로 맞는 결과를 받는다
    r2 = b.fetch([{"id": "f01", "url": "https://x/b"}, {"id": "f02", "url": "https://x/a"}], "s")
    assert len(calls) == 1 and r2["f01"]["text"] == r1["f02"]["text"] == "결과 https://x/b"


def test_reuse_candidates_skips_f1(tmp_path):
    old = [{"person": "아이브 장원영", "item": "블랙 코트", "scene": "공항", "info_hint": True,
            "posts": [{"blog_id": "a", "log_no": 224000000001, "title": "장원영 코트"},
                      {"blog_id": "b", "log_no": 224000000011, "title": "장원영 코트"}],
            "m1": {"x": 1}, "type": "정보형"}]
    r = R.Runner("2026-12-30", tmp_path / "o", tmp_path / "c", [{"id": "a"}, {"id": "b"}], {}, http=FakeHttp(),
                 llm=fake_llm, browser=Browser(tmp_path / "o", "t", runner=fake_ego, log=lambda m: None), now=NOW,
                 log=lambda m: None)
    rep = r.run(old)
    assert rep["candidates"] == 1 and rep["picks"]["정보형"] == 1
    assert not any("제목 판정" in k for k in rep["steps"])


def test_rejudge_without_llm(tmp_path):
    out = tmp_path / "o"
    r = R.Runner("2026-12-30", out, tmp_path / "c", [{"id": b} for b in "abcd"], {}, http=FakeHttp(), llm=fake_llm,
                 browser=Browser(out, "t", runner=fake_ego, log=lambda m: None), now=NOW, log=lambda m: None)
    r.run()
    saved = json.loads((out / "candidates.json").read_text(encoding="utf-8"))

    def no_llm(**kw):
        raise AssertionError("LLM을 부르면 안 됨")
    r2 = R.Runner("2026-12-30", tmp_path / "o2", tmp_path / "c", [{"id": b} for b in "abcd"], {"scene_days": 0},
                  http=None, llm=no_llm, browser=None, now=NOW, log=lambda m: None)
    rep = r2.run(saved, rejudge=True)
    # 장면 날짜 12-29는 상한 0일이면 오래됨
    assert rep["picks"] == {"정보형": 0, "장면형": 0} and rep["dropped"] == {"장면 날짜 오래됨": 2} and rep["llm_calls"] == 0


def test_shop_price_status():
    from datetime import date
    m1 = {"blog_price": 259000, "blog_price_date": "2026-12-28T10:00+09:00"}
    t = date(2026, 12, 30)
    a = R.shop_price({"same": True, "sold_out": False, "official_price": "239,000원", "low_price": ""}, m1, t)
    assert a["status"] == "판매 중" and a["won"] == 239000 and "네이버 쇼핑 기준" in a["text"]
    b = R.shop_price({"same": True, "sold_out": True, "official_price": "", "low_price": ""}, m1, t)
    assert b["status"] == "품절" and b["status_text"] == "12월 30일 기준 품절" and b["won"] == 259000 and "블로그 글 기준" in b["text"]
    c = R.shop_price({"found": False, "same": False}, m1, t)
    assert c["status"] == "검색 안 됨" and c["text"] == "259,000원 (12월 28일 블로그 글 기준)"


def test_skip_before_picking(tmp_path):
    from datetime import date as D
    from topics.fashion.select import match as MM, skip as SK
    g = lambda person, kind, posts: {"person": person, "person_key": person.split()[-1], "item": kind, "kind": kind, "info_hint": False,
                                     "blogs": ["a", "b"], "posts": [{"blog_id": "a", "log_no": n} for n in posts]}
    groups = [g("트와이스 나연", "드레스", [1]), g("탑", "신발", [2, 3]), g("공효진", "재킷", [4]), g("송지효", "드레스", [5])]
    path, today = tmp_path / "rejected.json", D(2026, 12, 31)
    SK.remember(path, today, [(groups[1], "글감 바꿈 (글에 넣을 사진 4장 미만)"), (g("공효진", "재킷", [9]), "장면 날짜 오래됨")])
    rej, skipped = SK.load(path, today), []
    out = MM.pick_candidates(groups, 2, skip=lambda d: SK.why_skip(d, {"나연"}, rej), skipped=skipped)
    # 나연: 발행함 / 탑: 탈락했고 새 글 없음 / 공효진: 탈락했지만 새 글(4)이 생겨 다시 봄
    assert [c["person"] for c in out] == ["공효진", "송지효"] and [x["why"].split(":")[0] for x in skipped] == ["최근에 발행한 인물", "지난 회차 탈락"]
    assert SK.load(path, D(2027, 1, 3)) == {}      # 3일 지나면 잊는다
