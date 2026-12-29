from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from common.http_client import HttpClient  # noqa: E402
from stages.stage08_homefeed import collect  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
POST_HTML = '<div id="_post_property" addDate="1798527044069"></div><div class="se-main-container"></div>'


def make_transport(fail_section=False):
    p1, p2 = json.loads((FIX / "homefeed_session.json").read_text(encoding="utf-8"))
    sec = (FIX / "section_list.txt").read_text(encoding="utf-8")
    top = (FIX / "section_top.txt").read_text(encoding="utf-8")
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        calls.append(url)
        if "mainHomefeed" in url:
            return httpx.Response(200, json=p2 if "sessionId=SESS1" in url else p1)
        if "DirectoryTopPostList" in url:
            return httpx.Response(200, text=top)
        if "DirectoryPostList" in url:
            if fail_section:
                return httpx.Response(404)
            return httpx.Response(200, text=sec if "pageNo=1" in url else ")]}',\n" + '{"result":{"postList":[]}}')
        if "/api/blogs/" in url and "post-list" in url:
            return httpx.Response(200, json={"result": {"items": [
                {"logNo": 224535444146, "titleWithInspectMessage": "t", "sympathyCnt": 7, "commentCnt": 1,
                 "addDate": 1798527044069, "categoryName": "연예"}]}})
        if "/api/blogs/" in url:
            return httpx.Response(200, json={"result": {"blogId": "x", "subscriberCount": 676}})
        if "m.blog.naver.com/" in url:
            return httpx.Response(200, text=POST_HTML)
        return httpx.Response(404)
    return httpx.MockTransport(handler), calls


def make_collector(tmp_path, transport, ego_runner=None):
    http = HttpClient(transport=transport, sleep=lambda s: None, jitter=0, max_retries=0)
    return collect.Collector(tmp_path, http, ego_runner=ego_runner, log=lambda m: None)


def test_round_saves_cards_section_posts_and_blogs(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "OWN_BLOGS", ["mine"])
    transport, calls = make_transport()
    col = make_collector(tmp_path, transport)
    rep = col.run_round(sessions=1, section_pages=2, login=False)
    rdir = tmp_path / "rounds" / rep["round_id"]
    cards = [json.loads(x) for x in (rdir / "cards.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(cards) == 5 and {c["source"] for c in cards} == {"anon"}
    section = (rdir / "section.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(section) == 3 * (2 + 1)  # 주제 3개 × (목록 2개 + TOP 1개)
    assert rep["sources"]["anon1"] == {"ok": True, "pages": 2, "cards": 5}
    # 홈피드 글 2 + 주제별 보기 글 3 + 내 블로그 최근 글 1
    assert rep["posts"]["targets"] == 6 and rep["posts"]["failed"] == 0
    assert collect.read_gz(col.html_path("starblog", 224535444146)) == POST_HTML
    day = rep["round_id"][:8]
    blog = json.loads(col.blog_path("starblog", day).read_text(encoding="utf-8"))
    assert blog["info"]["subscriberCount"] == 676 and blog["posts"][0]["like"] == 7
    assert (tmp_path / "raw" / "feed" / f"{rep['round_id']}_anon1.json.gz").exists()

    # 두 번째 회차: 글·블로그 정보는 다시 받지 않는다
    n_before = len([c for c in calls if "m.blog.naver.com/" in c])
    col.run_round(sessions=1, section_pages=1, login=False)
    n_after = len([c for c in calls if "m.blog.naver.com/" in c])
    assert n_after == n_before


def test_source_failure_is_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "OWN_BLOGS", [])
    transport, _ = make_transport(fail_section=True)
    col = make_collector(tmp_path, transport)
    rep = col.run_round(sessions=1, section_pages=1, login=False, own_blogs=False)
    assert rep["sources"]["section"]["ok"] is False
    assert rep["sources"]["anon1"]["ok"] is True
    assert rep["posts"]["targets"] == 2


def test_login_session_skipped_when_not_logged_in(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "OWN_BLOGS", [])
    transport, _ = make_transport()

    def fake_ego(out_path, pages):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps({"logged_in": False, "error": None, "pages": []}), encoding="utf-8")
        return {"ok": True}

    col = make_collector(tmp_path, transport, ego_runner=fake_ego)
    rep = col.run_round(sessions=0, section_pages=1, login=True, own_blogs=False)
    assert rep["sources"]["login1"]["ok"] is False
    assert "로그인" in rep["sources"]["login1"]["error"]


def test_login_session_cards(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "OWN_BLOGS", [])
    transport, _ = make_transport()
    pages = json.loads((FIX / "homefeed_session.json").read_text(encoding="utf-8"))

    def fake_ego(out_path, n):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps({"logged_in": True, "error": None, "pages": pages}), encoding="utf-8")
        return {"ok": True}

    col = make_collector(tmp_path, transport, ego_runner=fake_ego)
    rep = col.run_round(sessions=0, section_pages=1, login=True, own_blogs=False)
    assert rep["sources"]["login1"]["cards"] == 5
    cards = (tmp_path / "rounds" / rep["round_id"] / "cards.jsonl").read_text(encoding="utf-8")
    assert '"source": "login"' in cards
