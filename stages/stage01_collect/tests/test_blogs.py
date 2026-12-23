# -*- coding: utf-8 -*-
"""Stage 01 Step 4 테스트: 블로그 파서(parsers.py) + 블로그 수집(blogs.py)."""
from __future__ import annotations

import json
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[3]
STAGE = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(STAGE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import blogs as blogs_mod  # noqa: E402
import parsers  # noqa: E402
from common.config import KST  # noqa: E402
from common.http_client import HttpClient  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
NOW = datetime(2026, 12, 23, 23, 16, 57, tzinfo=KST)


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_client(handler, **kwargs) -> HttpClient:
    kwargs.setdefault("jitter", 0.0)
    kwargs.setdefault("host_min_interval", {})
    kwargs.setdefault("sleep", lambda s: None)
    return HttpClient(transport=httpx.MockTransport(handler), **kwargs)


def _post(log_no: str, title: str, add_date: str, category_no: str = "1", not_open=0) -> dict:
    return {
        "logNo": log_no,
        "title": urllib.parse.quote_plus(title),
        "addDate": add_date,
        "categoryNo": category_no,
        "isPostNotOpen": not_open,
    }


def _list_json(posts: list[dict], total: int | None = None) -> str:
    return json.dumps(
        {
            "resultCode": "00",
            "postList": posts,
            "totalCount": len(posts) if total is None else total,
            "countPerPage": 30,
        },
        ensure_ascii=False,
    )


def _rss_xml(entries: list[tuple[str, str, str]]) -> str:
    """entries: (logNo, title, pubDate)."""
    items = "".join(
        f"<item><title>{title}</title>"
        f"<guid>https://blog.naver.com/bang_talk/{log_no}</guid>"
        f"<pubDate>{pub_date}</pubDate>"
        f"<tag>태그1,태그2</tag></item>"
        for log_no, title, pub_date in entries
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<rss version=\"2.0\"><channel><title>t</title>{items}</channel></rss>"
    )


# ---------------------------------------------------------------------------
# parsers: addDate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,iso,precision",
    [
        ("3시간 전", "2026-12-23T20:16:57+09:00", "minute"),
        ("34분 전", "2026-12-23T22:42:57+09:00", "minute"),
        ("방금 전", "2026-12-23T23:16:57+09:00", "minute"),
        ("2일 전", "2026-12-21T23:16:57+09:00", "minute"),
        ("2026. 12. 11.", "2026-12-11T00:00:00+09:00", "date"),
        ("2026. 12. 11. 오후 8:11", "2026-12-11T20:11:00+09:00", "minute"),
        ("2026.12.23", "2026-12-23T00:00:00+09:00", "date"),
    ],
)
def test_parse_blog_add_date(value, iso, precision):
    assert parsers.parse_blog_add_date(value, NOW) == (iso, precision)


@pytest.mark.parametrize("bad", [None, "", "garbage", "2026.13.40.", "2026.02.30."])
def test_parse_blog_add_date_invalid(bad):
    assert parsers.parse_blog_add_date(bad, NOW) == (None, None)


# ---------------------------------------------------------------------------
# parsers: 블로그 본문 HTML
# ---------------------------------------------------------------------------


def test_extract_blog_post_real_fixture():
    parsed = parsers.extract_blog_post(fixture_text("blog_post_bang_talk_224528345418.html"))
    body = parsed["body_text"]
    assert body.startswith("코미디언 박성광의 아내 이솔이가")
    assert "이솔이" in body
    assert 500 < len(body) <= 8000
    # 해시태그 span은 본문에서 빼고 tags로
    assert "#박성광" not in body
    assert parsed["tags"] == [
        "박성광",
        "이솔이",
        "박성광이솔이",
        "자양동펜트하우스",
        "연예인부부",
        "이사",
        "부동산",
        "연예인집",
        "박성광결혼",
        "이솔이SNS",
        "자양동아파트",
        "연예인부부근황",
    ]


def test_extract_blog_post_container_fallbacks_and_inline_tags():
    html_post_area = (
        "<html><body><div id=\"postViewArea\">"
        "<p>본문 첫 줄</p><script>var hidden='스크립트';</script>"
        "<style>.x{color:red}</style>"
        "<p>둘째 줄 #태그하나 #태그둘</p>"
        "</div></body></html>"
    )
    parsed = parsers.extract_blog_post(html_post_area)
    assert parsed["body_text"].startswith("본문 첫 줄")
    assert "둘째 줄" in parsed["body_text"]
    assert "스크립트" not in parsed["body_text"]
    assert "color:red" not in parsed["body_text"]
    assert parsed["tags"] == ["태그하나", "태그둘"]

    # .se-main-container 우선 (postViewArea보다 우선)
    html_both = (
        '<div id="postViewArea">옛 본문</div>'
        '<div class="se-main-container"><p>새 본문 #새태그</p></div>'
    )
    parsed2 = parsers.extract_blog_post(html_both)
    assert "새 본문" in parsed2["body_text"]
    assert "옛 본문" not in parsed2["body_text"]
    assert parsed2["tags"] == ["새태그"]

    # .post-view 폴백 (postViewArea가 비어 있을 때)
    html_post_view = (
        '<div id="postViewArea">   </div><div class="post-view"><p>포스트뷰 본문</p></div>'
    )
    parsed3 = parsers.extract_blog_post(html_post_view)
    assert "포스트뷰 본문" in parsed3["body_text"]
    assert parsed3["tags"] == []


def test_extract_blog_post_hash_tag_spans_removed_from_body():
    html = (
        '<div class="se-main-container"><p>본문입니다</p>'
        '<p><span class="__se-hash-tag">#첫태그</span> '
        '<span class="__se-hash-tag">#둘째태그</span></p></div>'
    )
    parsed = parsers.extract_blog_post(html)
    assert parsed["body_text"] == "본문입니다"
    assert parsed["tags"] == ["첫태그", "둘째태그"]


def test_extract_blog_post_default_limit_8000():
    long_text = "가" * 8100
    html = f'<div class="se-main-container"><p>{long_text}</p></div>'
    parsed = parsers.extract_blog_post(html)
    assert len(parsed["body_text"]) == 8000
    assert parsed["body_text"] == "가" * 8000
    full = parsers.extract_blog_post(html, body_limit=None)
    assert len(full["body_text"]) == 8100


# ---------------------------------------------------------------------------
# blogs: 목록 JSON 파싱·필터
# ---------------------------------------------------------------------------


def test_parse_blog_list_json_real_fixture():
    items, total = blogs_mod.parse_blog_list_json(fixture_text("blog_list_bang_talk.json"))
    assert len(items) == 30
    assert total == 68
    first = items[0]
    assert first["log_no"] == "224528375546"
    assert first["title"] == "표인봉, 아내 유정화와 이혼 합의 후 6개월간 별거…미국 공항서 재회한 사연"
    assert first["add_date"] == "3시간 전"
    assert first["category_no"] == "1"
    assert first["is_not_open"] is False
    assert items[-1]["add_date"] == "2026. 12. 11."
    assert all(it["log_no"].isdigit() for it in items)


def test_parse_blog_list_json_escaped_apostrophe_and_shapes():
    raw = r"""{"postList": [
        {"logNo": "100000000001", "title": "it\'s+%EC%A0%9C%EB%AA%A9", "addDate": "1시간 전", "categoryNo": "2", "isPostNotOpen": "1"},
        {"logNo": "", "title": "no logNo"},
        "not a dict"
    ], "totalCount": "2"}"""
    items, total = blogs_mod.parse_blog_list_json(raw)
    assert total == 2
    assert len(items) == 1
    assert items[0]["log_no"] == "100000000001"
    assert items[0]["title"] == "it's 제목"
    assert items[0]["add_date"] == "1시간 전"  # addDate는 퍼센트 인코딩되지 않고 온다
    assert items[0]["category_no"] == "2"
    assert items[0]["is_not_open"] is True

    assert blogs_mod.parse_blog_list_json("{}") == ([], 0)
    with pytest.raises(ValueError):
        blogs_mod.parse_blog_list_json("{broken")
    with pytest.raises(TypeError):
        blogs_mod.parse_blog_list_json("[]")


def test_select_blog_posts_filters():
    items = [
        {"log_no": "1", "title": "오늘 상대표기", "add_date": "3시간 전", "category_no": "1", "is_not_open": False},
        {"log_no": "2", "title": "오늘 절대표기", "add_date": "2026. 12. 23.", "category_no": "1", "is_not_open": False},
        {"log_no": "3", "title": "어제 글", "add_date": "2026. 12. 22.", "category_no": "1", "is_not_open": False},
        {"log_no": "4", "title": "비공개 글", "add_date": "2026. 12. 23.", "category_no": "1", "is_not_open": True},
        {"log_no": "5", "title": "다른 카테고리", "add_date": "2026. 12. 23.", "category_no": "9", "is_not_open": False},
        {"log_no": "6", "title": "이 글은 광고 입니다", "add_date": "2026. 12. 23.", "category_no": "1", "is_not_open": False},
        {
            "log_no": "7",
            "title": "RSS 시각 있음",
            "add_date": "1일 전",
            "category_no": "1",
            "is_not_open": False,
            "published_at": "2026-12-23T09:00:00+09:00",
            "published_at_precision": "minute",
        },
        {"log_no": "8", "title": "오늘 새벽 상대표기", "add_date": "10시간 전", "category_no": "1", "is_not_open": False},
    ]
    blog = {"categories": ["1"], "exclude_title": ["광고"]}
    selected = blogs_mod.select_blog_posts(items, date_iso="2026-12-23", blog=blog, now=NOW)
    # published_at 내림차순: 1(20:16) > 8(13:16) > 7(09:00) > 2(00:00)
    assert [s["log_no"] for s in selected] == ["1", "8", "7", "2"]
    by_no = {s["log_no"]: s for s in selected}
    assert by_no["1"]["published_at"] == "2026-12-23T20:16:57+09:00"
    assert by_no["1"]["published_at_precision"] == "minute"
    assert by_no["2"]["published_at_precision"] == "date"
    assert by_no["7"]["published_at"] == "2026-12-23T09:00:00+09:00"
    assert by_no["7"]["published_at_precision"] == "minute"

    # 카테고리/제외어 미설정이면 통과
    selected2 = blogs_mod.select_blog_posts(items, date_iso="2026-12-23", blog={}, now=NOW)
    assert {s["log_no"] for s in selected2} == {"1", "2", "5", "6", "7", "8"}


# ---------------------------------------------------------------------------
# blogs: 목록 API + RSS 시각 승격 + 페이지네이션
# ---------------------------------------------------------------------------


def test_fetch_blog_list_api_rss_merge(tmp_path):
    requests: list[httpx.Request] = []
    posts = [
        _post("100000000001", "오늘 글 A", "3시간 전"),
        _post("100000000002", "오늘 글 B", "5시간 전"),
        _post("100000000003", "오래된 글", "2026. 12. 11."),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/PostTitleListAsync.naver":
            return httpx.Response(200, text=_list_json(posts, total=68))
        if request.url.path == "/bang_talk.xml":
            return httpx.Response(
                200,
                text=_rss_xml(
                    [
                        ("100000000001", "오늘 글 A", "Wed, 23 Dec 2026 20:11:06 +0900"),
                        ("100000000002", "오늘 글 B", "Wed, 23 Dec 2026 18:00:00 +0900"),
                        ("100000000003", "오래된 글", "Fri, 11 Dec 2026 11:40:37 +0900"),
                    ]
                ),
            )
        raise AssertionError("unexpected " + str(request.url))

    cache = tmp_path / "bang_talk"
    blog = {"id": "bang_talk", "name": "연예 INSIDE", "enabled": True, "categories": [], "exclude_title": []}
    with make_client(handler) as c:
        items, meta = blogs_mod.fetch_blog_list(c, blog, "2026-12-23", cache_dir=cache, now=NOW)

    assert meta == {"source": "api", "errors": []}
    assert [it["log_no"] for it in items] == ["100000000001", "100000000002"]
    assert items[0]["title"] == "오늘 글 A"
    # RSS pubDate로 초 단위 시각 승격
    assert items[0]["published_at"] == "2026-12-23T20:11:06+09:00"
    assert items[0]["published_at_precision"] == "minute"
    assert items[0]["tags"] == ["태그1", "태그2"]
    assert items[1]["published_at"] == "2026-12-23T18:00:00+09:00"

    list_req = [r for r in requests if r.url.path == "/PostTitleListAsync.naver"]
    assert len(list_req) == 1
    q = dict(list_req[0].url.params)
    assert q["blogId"] == "bang_talk"
    assert q["currentPage"] == "1"
    assert q["countPerPage"] == "30"
    assert list_req[0].headers.get("referer") == "https://blog.naver.com/bang_talk"
    assert (cache / "list_p1.json").is_file()
    assert (cache / "rss.xml").is_file()


def test_fetch_blog_list_pagination_stops_on_older(tmp_path):
    page_requests: list[int] = []
    page1 = [_post(f"1000000000{i:02d}", f"오늘 글 {i}", "1시간 전") for i in range(30)]
    page2 = [_post(f"2000000000{i:02d}", f"어제 글 {i}", "2026. 12. 22.") for i in range(30)]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/PostTitleListAsync.naver":
            page = int(request.url.params["currentPage"])
            page_requests.append(page)
            return httpx.Response(200, text=_list_json(page1 if page == 1 else page2, total=100))
        if request.url.path == "/bang_talk.xml":
            return httpx.Response(404)
        raise AssertionError("unexpected " + str(request.url))

    blog = {"id": "bang_talk", "name": "연예 INSIDE", "enabled": True}
    with make_client(handler) as c:
        items, meta = blogs_mod.fetch_blog_list(c, blog, "2026-12-23", cache_dir=tmp_path / "b", now=NOW)

    # page2는 모두 이전 날짜 → page3는 요청하지 않음
    assert page_requests == [1, 2]
    assert len(items) == 30
    assert all(it["log_no"].startswith("10000000") for it in items)
    assert meta["source"] == "api"
    assert meta["errors"] == []


# ---------------------------------------------------------------------------
# blogs: 폴백 체인 (HTML → RSS)
# ---------------------------------------------------------------------------


def _fallback_html() -> str:
    return (
        "<html><body><ul>"
        '<li><a href="https://blog.naver.com/bang_talk/100000000010">HTML 오늘 글</a>'
        "<span class=\"date\">2026. 12. 23.</span></li>"
        '<li><a href="https://blog.naver.com/bang_talk/100000000011">HTML 어제 글</a>'
        "<span class=\"date\">2026. 12. 22.</span></li>"
        "</ul></body></html>"
    )


def test_fetch_blog_list_fallback_html_when_api_fails(tmp_path):
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/PostTitleListAsync.naver":
            return httpx.Response(404)
        if request.url.path == "/PostList.naver":
            return httpx.Response(200, text=_fallback_html())
        if request.url.path == "/bang_talk.xml":
            return httpx.Response(
                200,
                text=_rss_xml([("100000000010", "HTML 오늘 글", "Wed, 23 Dec 2026 09:30:00 +0900")]),
            )
        raise AssertionError("unexpected " + str(request.url))

    blog = {"id": "bang_talk", "name": "연예 INSIDE", "enabled": True}
    with make_client(handler) as c:
        items, meta = blogs_mod.fetch_blog_list(c, blog, "2026-12-23", cache_dir=tmp_path / "b", now=NOW)

    assert meta["source"] == "html"
    assert len(meta["errors"]) == 1 and "list api" in meta["errors"][0]
    assert [it["log_no"] for it in items] == ["100000000010"]
    assert items[0]["published_at"] == "2026-12-23T09:30:00+09:00"  # RSS 승격
    assert "/PostList.naver" in paths


def test_fetch_blog_list_fallback_rss_and_all_fail(tmp_path):
    def handler_rss_ok(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/PostTitleListAsync.naver":
            return httpx.Response(404)
        if request.url.path == "/PostList.naver":
            return httpx.Response(404)
        if request.url.path == "/bang_talk.xml":
            return httpx.Response(
                200,
                text=_rss_xml(
                    [
                        ("100000000020", "RSS 오늘 글", "Wed, 23 Dec 2026 12:00:00 +0900"),
                        ("100000000021", "RSS 어제 글", "Tue, 22 Dec 2026 12:00:00 +0900"),
                    ]
                ),
            )
        raise AssertionError("unexpected " + str(request.url))

    def handler_all_fail(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    blog = {"id": "bang_talk", "name": "연예 INSIDE", "enabled": True}
    with make_client(handler_rss_ok) as c:
        items, meta = blogs_mod.fetch_blog_list(c, blog, "2026-12-23", cache_dir=tmp_path / "a", now=NOW)
    assert meta["source"] == "rss"
    assert [it["log_no"] for it in items] == ["100000000020"]
    assert items[0]["published_at"] == "2026-12-23T12:00:00+09:00"
    assert items[0]["published_at_precision"] == "minute"
    assert items[0]["tags"] == ["태그1", "태그2"]
    assert any("list api" in e for e in meta["errors"])
    assert any("list html" in e for e in meta["errors"])
    assert not any("list rss" in e for e in meta["errors"])

    with make_client(handler_all_fail) as c:
        items2, meta2 = blogs_mod.fetch_blog_list(c, blog, "2026-12-23", cache_dir=tmp_path / "b", now=NOW)
    assert items2 == []
    assert meta2["source"] == "none"
    assert any("list api" in e for e in meta2["errors"])
    assert any("list html" in e for e in meta2["errors"])
    assert any("list rss" in e for e in meta2["errors"])


# ---------------------------------------------------------------------------
# blogs: RSS 파서
# ---------------------------------------------------------------------------


def test_parse_blog_rss_real_fixture():
    entries = blogs_mod.parse_blog_rss(fixture_text("blog_rss_bang_talk.xml"))
    assert len(entries) == 50
    entry = entries["224528345418"]
    assert entry["title"].startswith("박성광♥ 이솔이 20억 펜트하우스 매각")
    assert entry["published_at"] == "2026-12-23T19:41:03+09:00"
    assert len(entry["tags"]) == 12 and entry["tags"][0] == "박성광"
    assert entries["224528375546"]["published_at"] == "2026-12-23T20:11:06+09:00"
    with pytest.raises(ET.ParseError):
        blogs_mod.parse_blog_rss("<rss><channel>")


# ---------------------------------------------------------------------------
# blogs: 본문·전체 수집·격리·캐시
# ---------------------------------------------------------------------------


def test_fetch_blog_body_and_errors(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/bang_talk/224528345418":
            return httpx.Response(200, text=fixture_text("blog_post_bang_talk_224528345418.html"))
        if request.url.path == "/bang_talk/224528375546":
            return httpx.Response(404)
        if request.url.path == "/bang_talk/224528000000":
            return httpx.Response(200, text="<html><body>본문 컨테이너 없음</body></html>")
        raise AssertionError("unexpected " + str(request.url))

    with make_client(handler) as c:
        ok, err = blogs_mod.fetch_blog_body(c, "bang_talk", "224528345418", cache_dir=tmp_path / "b")
        assert err is None and ok is not None
        assert ok["body_text"].startswith("코미디언 박성광의 아내 이솔이가")
        assert len(ok["tags"]) == 12
        assert (tmp_path / "b" / "224528345418.html").is_file()

        missing, err2 = blogs_mod.fetch_blog_body(c, "bang_talk", "224528375546", cache_dir=tmp_path / "b")
        assert missing is None and err2 == "HTTP 404"

        empty, err3 = blogs_mod.fetch_blog_body(c, "bang_talk", "224528000000", cache_dir=tmp_path / "b")
        assert err3 is None and empty == {"body_text": "", "tags": []}


def test_collect_blogs_records_isolation_and_cache(tmp_path):
    requests: list[str] = []
    posts = [
        _post("224528345418", "박성광♥ 이솔이 20억 펜트하우스 매각.. 10년 이사 없다던 약속 뒤집고 떠나는 이유는?", "3시간 전"),
        _post("224528375546", "표인봉, 아내 유정화와 이혼 합의 후 6개월간 별거…미국 공항서 재회한 사연", "3시간 전"),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(f"{request.url.host}{request.url.path}")
        path = request.url.path
        if path == "/PostTitleListAsync.naver":
            bid = request.url.params.get("blogId")
            if bid == "bang_talk":
                return httpx.Response(200, text=_list_json(posts))
            return httpx.Response(404)
        if path == "/PostList.naver":
            return httpx.Response(404)
        if path == "/bang_talk.xml":
            return httpx.Response(
                200,
                text=_rss_xml(
                    [
                        ("224528345418", "t1", "Wed, 23 Dec 2026 19:41:03 +0900"),
                        ("224528375546", "t2", "Wed, 23 Dec 2026 20:11:06 +0900"),
                    ]
                ),
            )
        if path == "/bang_talk/224528345418":
            return httpx.Response(200, text=fixture_text("blog_post_bang_talk_224528345418.html"))
        if path == "/bang_talk/224528375546":
            return httpx.Response(404)
        return httpx.Response(404)

    blog_list = [
        {"id": "bang_talk", "name": "연예 INSIDE", "enabled": True, "categories": [], "exclude_title": []},
        {"id": "broken", "name": "고장난 블로그", "enabled": True, "categories": [], "exclude_title": []},
        {"id": "off_blog", "name": "꺼진 블로그", "enabled": False, "categories": [], "exclude_title": []},
    ]
    cache = tmp_path / "raw" / "2026-12-23"
    with make_client(handler) as c:
        posts_out, report = blogs_mod.collect_blogs(
            c, blog_list, date_iso="2026-12-23", cache_dir=cache, now=NOW
        )

    # enabled=false 블로그는 조회하지 않음
    assert not any("off_blog" in r for r in requests)
    assert [r["blog_id"] for r in report] == ["bang_talk", "broken"]

    # 성공 블로그: 2건 (본문 1건 성공, 1건 실패는 글 자체는 유지)
    assert len(posts_out) == 2
    by_log = {p["log_no"]: p for p in posts_out}
    good = by_log["224528345418"]
    assert list(good.keys()) == list(blogs_mod.POST_FIELDS)
    assert good["id"] == "bang_talk_224528345418"
    assert good["source_type"] == "blog"
    assert good["blog_id"] == "bang_talk"
    assert good["source_name"] == "연예 INSIDE"
    assert good["url"] == "https://blog.naver.com/bang_talk/224528345418"
    assert good["published_at"] == "2026-12-23T19:41:03+09:00"
    assert good["published_at_precision"] == "minute"
    assert good["category_no"] == "1"
    assert len(good["tags"]) == 12
    assert good["body_text"].startswith("코미디언 박성광의 아내 이솔이가")
    assert good["body_chars"] == len(good["body_text"])
    assert good["fetched_at"] == NOW.isoformat(timespec="seconds")

    bad_body = by_log["224528375546"]
    assert bad_body["body_text"] == "" and bad_body["body_chars"] == 0
    assert bad_body["published_at"] == "2026-12-23T20:11:06+09:00"
    assert bad_body["tags"] == ["태그1", "태그2"]  # RSS 태그 유지

    r_ok = report[0]
    assert r_ok == {
        "blog_id": "bang_talk",
        "name": "연예 INSIDE",
        "posts_today": 2,
        "bodies_fetched": 1,
        "source": "api",
        "errors": ["224528375546: HTTP 404"],
    }
    r_bad = report[1]
    assert r_bad["blog_id"] == "broken"
    assert r_bad["posts_today"] == 0 and r_bad["bodies_fetched"] == 0
    assert r_bad["source"] == "none"
    assert len(r_bad["errors"]) == 3
    assert any("list api" in e for e in r_bad["errors"])
    assert any("list html" in e for e in r_bad["errors"])
    assert any("list rss" in e for e in r_bad["errors"])

    # 같은 날 재실행: 성공한 응답(목록·RSS·본문)은 캐시 hit → 재요청 없음.
    # 실패(404)했던 본문 1건만 재시도된다 (실패 응답은 캐시하지 않음).
    ok_before = [r for r in requests if "bang_talk" in r]
    with make_client(handler) as c:
        posts_again, _report_again = blogs_mod.collect_blogs(
            c, blog_list, date_iso="2026-12-23", cache_dir=cache, now=NOW
        )
    ok_after = [r for r in requests if "bang_talk" in r]
    assert ok_after == ok_before + ["m.blog.naver.com/bang_talk/224528375546"]
    assert [p["id"] for p in posts_again] == [p["id"] for p in posts_out]


def test_collect_blogs_skip_bodies(tmp_path):
    paths: list[str] = []
    posts = [_post("224528345418", "제목", "3시간 전")]

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(f"{request.url.host}{request.url.path}")
        if request.url.path == "/PostTitleListAsync.naver":
            return httpx.Response(200, text=_list_json(posts))
        if request.url.path == "/bang_talk.xml":
            return httpx.Response(
                200, text=_rss_xml([("224528345418", "제목", "Wed, 23 Dec 2026 19:41:03 +0900")])
            )
        raise AssertionError("unexpected " + str(request.url))

    blog_list = [
        {"id": "bang_talk", "name": "연예 INSIDE", "enabled": True, "categories": [], "exclude_title": []}
    ]
    with make_client(handler) as c:
        out, report = blogs_mod.collect_blogs(
            c, blog_list, date_iso="2026-12-23", cache_dir=tmp_path / "r", skip_bodies=True, now=NOW
        )
    assert len(out) == 1
    assert out[0]["body_text"] == "" and out[0]["body_chars"] == 0
    assert out[0]["tags"] == ["태그1", "태그2"]
    assert report[0]["bodies_fetched"] == 0
    assert not any("m.blog.naver.com" in p for p in paths)


def test_collect_blogs_unexpected_error_isolated(monkeypatch, tmp_path):
    def fake_fetch(client, blog, date_iso, **kwargs):
        if blog["id"] == "boom":
            raise RuntimeError("boom!")
        return (
            [
                {
                    "log_no": "100000000001",
                    "title": "정상 글",
                    "category_no": "",
                    "published_at": "2026-12-23T12:00:00+09:00",
                    "published_at_precision": "minute",
                    "tags": [],
                }
            ],
            {"source": "api", "errors": []},
        )

    monkeypatch.setattr(blogs_mod, "fetch_blog_list", fake_fetch)
    monkeypatch.setattr(blogs_mod, "fetch_blog_body", lambda *a, **k: ({"body_text": "본문", "tags": []}, None))
    blog_list = [
        {"id": "boom", "name": "터짐", "enabled": True},
        {"id": "ok", "name": "정상", "enabled": True},
    ]
    with make_client(lambda request: httpx.Response(500)) as c:
        out, report = blogs_mod.collect_blogs(c, blog_list, date_iso="2026-12-23", now=NOW)
    assert len(out) == 1 and out[0]["id"] == "ok_100000000001"
    assert out[0]["body_text"] == "본문" and out[0]["body_chars"] == 2
    assert report[0]["blog_id"] == "boom" and report[0]["posts_today"] == 0
    assert report[0]["errors"] and "RuntimeError: boom!" in report[0]["errors"][0]
    assert report[1]["blog_id"] == "ok" and report[1]["errors"] == []
