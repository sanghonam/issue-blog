# -*- coding: utf-8 -*-
"""Stage 01 Step 5 테스트: run.py CLI + collect_report."""
from __future__ import annotations

import json
import sys
import urllib.parse
from datetime import datetime
from pathlib import Path

import httpx
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
STAGE = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(STAGE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import run as run_mod  # noqa: E402
from common.config import KST  # noqa: E402
from common.http_client import HttpClient  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
NOW = datetime(2026, 12, 23, 23, 16, 57, tzinfo=KST)
DATE = "2026-12-23"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_client(handler, **kwargs) -> HttpClient:
    kwargs.setdefault("jitter", 0.0)
    kwargs.setdefault("host_min_interval", {})
    kwargs.setdefault("sleep", lambda s: None)
    return HttpClient(transport=httpx.MockTransport(handler), **kwargs)


def make_sources(
    tmp_path: Path,
    *,
    blogs: list[dict] | None = None,
    news: dict | None = None,
    body_excerpt_chars: int = 100,
) -> Path:
    data = {
        "blogs": blogs
        if blogs is not None
        else [
            {"id": "bang_talk", "name": "연예 INSIDE", "enabled": True, "categories": [], "exclude_title": []},
            {"id": "off_blog", "name": "꺼진 블로그", "enabled": False},
        ],
        "settings": {
            "body_excerpt_chars": body_excerpt_chars,
            "news": news
            if news is not None
            else {
                "ranking_sources": ["most_viewed"],
                "trend_keywords": True,
                "newsstand_ct6": True,
                "fetch_article_body": False,
                "body_top_n": 0,
            },
        },
    }
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


# 모의 블로그 응답 (test_blogs.py와 같은 형식)
def _post(log_no: str, title: str, add_date: str, category_no: str = "1") -> dict:
    return {
        "logNo": log_no,
        "title": urllib.parse.quote_plus(title),
        "addDate": add_date,
        "categoryNo": category_no,
        "isPostNotOpen": 0,
    }


def _list_json(posts: list[dict]) -> str:
    return json.dumps({"postList": posts, "totalCount": 100, "countPerPage": 30}, ensure_ascii=False)


def _rss_xml(entries: list[tuple[str, str, str]]) -> str:
    items = "".join(
        f"<item><title>{title}</title>"
        f"<guid>https://blog.naver.com/bang_talk/{log_no}</guid>"
        f"<pubDate>{pub_date}</pubDate></item>"
        for log_no, title, pub_date in entries
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>t</title>{items}</channel></rss>'


LIST_POSTS = [
    _post("224528345418", "오늘 글 하나", "3시간 전"),
    _post("224528375546", "오늘 글 둘", "5시간 전"),
    _post("224500000001", "어제 글", "2026. 12. 22."),
]
RSS_ENTRIES = [
    ("224528345418", "오늘 글 하나", "Wed, 23 Dec 2026 19:41:03 +0900"),
    ("224528375546", "오늘 글 둘", "Wed, 23 Dec 2026 17:00:00 +0900"),
    ("224500000001", "어제 글", "Tue, 22 Dec 2026 12:00:00 +0900"),
]


def make_handler(requests: list[str]) -> object:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(f"{request.url.host}{request.url.path}")
        host, path = request.url.host, request.url.path
        if host == "api-gw.entertain.naver.com":
            if path == "/ranking/most-viewed":
                return httpx.Response(200, text=fixture_text("ranking_most_viewed.json"))
            if path == "/ranking/trend-keyword":
                return httpx.Response(200, text=fixture_text("trend_keyword.json"))
        if host == "blog.naver.com" and path == "/PostTitleListAsync.naver":
            return httpx.Response(200, text=_list_json(LIST_POSTS))
        if host == "rss.blog.naver.com" and path == "/bang_talk.xml":
            return httpx.Response(200, text=_rss_xml(RSS_ENTRIES))
        if host == "m.blog.naver.com" and path.startswith("/bang_talk/"):
            return httpx.Response(200, text=fixture_text("blog_post_bang_talk_224528345418.html"))
        if host == "n.news.naver.com" and path.startswith("/article/"):
            return httpx.Response(200, text=fixture_text("article_312_0000790144.html"))
        return httpx.Response(404)

    return handler


def make_argv(tmp_path: Path, extra: list[str] | None = None, sources: Path | None = None) -> list[str]:
    """tmp 기준 기본 argv (out/cache는 tmp 하위)."""
    return [
        "--date", DATE,
        "--sources", str(sources or make_sources(tmp_path)),
        "--out-dir", str(tmp_path / "out"),
        "--cache-dir", str(tmp_path / "cache"),
        *(extra or []),
    ]


def write_newsstand_file(cache_root: Path) -> None:
    ns_dir = cache_root / "news" / DATE
    ns_dir.mkdir(parents=True, exist_ok=True)
    (ns_dir / "newsstand_ct6.json").write_text(
        json.dumps(
            {
                "collected_at": "2026-12-23T23:16:57+09:00",
                "date": DATE,
                "rounds": 2,
                "items": [{"title": "외부 기사", "press": "OSEN", "url": "http://www.osen.co.kr/article/G1112926413"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# parse_args
# ---------------------------------------------------------------------------


def test_parse_args_defaults():
    args = run_mod.parse_args([])
    assert args.date == "today"
    assert not args.skip_news and not args.skip_blogs and not args.skip_newsstand
    assert not args.skip_bodies and not args.refresh
    assert args.body_top_n is None
    assert args.sources is None


def test_parse_args_flags():
    args = run_mod.parse_args(
        ["--date", "2026-12-01", "--skip-news", "--skip-blogs", "--skip-newsstand",
         "--skip-bodies", "--refresh", "--body-top-n", "5", "--sources", "x.yaml"]
    )
    assert args.date == "2026-12-01"
    assert args.skip_news and args.skip_blogs and args.skip_newsstand and args.skip_bodies
    assert args.refresh and args.body_top_n == 5
    assert args.sources == "x.yaml"


# ---------------------------------------------------------------------------
# 종료 코드 2: 설정 오류
# ---------------------------------------------------------------------------


def test_main_missing_sources_returns_2(tmp_path, capsys):
    rc = run_mod.main(["--sources", str(tmp_path / "nope.yaml")], now=NOW)
    assert rc == 2
    assert "설정 오류" in capsys.readouterr().err


def test_main_broken_yaml_returns_2(tmp_path, capsys):
    p = tmp_path / "broken.yaml"
    p.write_text("foo: [unclosed", encoding="utf-8")
    rc = run_mod.main(["--sources", str(p)], now=NOW)
    assert rc == 2
    assert "설정 오류" in capsys.readouterr().err


def test_main_invalid_sources_structure_returns_2(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump({"blogs": "not-a-list"}), encoding="utf-8")
    assert run_mod.main(["--sources", str(p)], now=NOW) == 2


def test_main_invalid_date_returns_2(tmp_path):
    sources = make_sources(tmp_path)
    assert run_mod.main(["--sources", str(sources), "--date", "2026-13-99"], now=NOW) == 2


# ---------------------------------------------------------------------------
# 전체 흐름
# ---------------------------------------------------------------------------


def test_run_collect_full_flow(tmp_path):
    requests: list[str] = []
    sources = make_sources(tmp_path)
    write_newsstand_file(tmp_path / "cache")

    with make_client(make_handler(requests)) as client:
        rc = run_mod.main(make_argv(tmp_path, sources=sources), client=client, now=NOW)
    assert rc == 0

    out = tmp_path / "out" / DATE
    # news.jsonl: 랭킹 30 + 뉴스스탠드 외부 1
    news_rows = [json.loads(l) for l in (out / "news.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(news_rows) == 31
    assert all(r["source_type"] == "news" for r in news_rows)
    ns_rows = [r for r in news_rows if "newsstand_ct6" in r["channels"]]
    assert len(ns_rows) == 1 and ns_rows[0]["url"] == "http://www.osen.co.kr/article/G1112926413"

    # trend_keywords.json
    trend = json.loads((out / "trend_keywords.json").read_text(encoding="utf-8"))
    assert len(trend["keywords"]) == 20 and trend["basis_date"]
    assert all(set(k) == {"rank", "keyword", "topicId", "searchUrl"} for k in trend["keywords"])

    # posts.jsonl: 오늘 글 2건(어제 글 제외), 본문·RSS 시각
    posts = [json.loads(l) for l in (out / "posts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [p["log_no"] for p in posts] == ["224528345418", "224528375546"]
    assert posts[0]["published_at"] == "2026-12-23T19:41:03+09:00"
    assert posts[0]["published_at_precision"] == "minute"
    assert posts[0]["body_text"] and posts[0]["body_chars"] > 0
    assert all(p["source_type"] == "blog" and p["blog_id"] == "bang_talk" for p in posts)

    # collect_report.json
    report = json.loads((out / "collect_report.json").read_text(encoding="utf-8"))
    assert report["date"] == DATE
    assert report["started_at"] == NOW.isoformat(timespec="seconds")
    assert report["skipped"] == {"news": False, "blogs": False}
    assert report["news"]["channels"] == {"most_viewed": 30, "newsstand_ct6": 1}
    assert report["news"]["unique_articles"] == 31
    assert report["news"]["trend_keywords"] == 20
    assert report["news"]["newsstand_ct6"] == "merged"
    assert report["news"]["errors"] == []
    assert report["blogs"] == [
        {
            "blog_id": "bang_talk",
            "name": "연예 INSIDE",
            "posts_today": 2,
            "bodies_fetched": 2,
            "source": "api",
            "errors": [],
        }
    ]

    # run.log
    log_text = (out / "run.log").read_text(encoding="utf-8")
    for marker in ("[start]", "[news]", "[blogs]", "[done]"):
        assert marker in log_text

    # 캐시 파일
    cache = tmp_path / "cache"
    assert (cache / "news" / DATE / "ranking_most_viewed.json").is_file()
    assert (cache / "news" / DATE / "trend_keywords.json").is_file()
    assert (cache / "news" / DATE / "newsstand_ct6.json").is_file()
    assert (cache / "raw" / DATE / "bang_talk" / "list_p1.json").is_file()
    assert (cache / "raw" / DATE / "bang_talk" / "rss.xml").is_file()
    assert (cache / "raw" / DATE / "bang_talk" / "224528345418.html").is_file()


def test_run_collect_rerun_uses_cache_and_refresh(tmp_path):
    requests: list[str] = []
    sources = make_sources(tmp_path)
    argv = make_argv(tmp_path, sources=sources)

    with make_client(make_handler(requests)) as client:
        assert run_mod.main(argv, client=client, now=NOW) == 0
        api_after_run1 = [r for r in requests if r.startswith("api-gw")]
        assert len(api_after_run1) == 2  # most_viewed + trend

        # 재실행: 캐시로 랭킹/트렌드 재요청 없음 (블로그도 캐시)
        assert run_mod.main(argv, client=client, now=NOW) == 0
        assert [r for r in requests if r.startswith("api-gw")] == api_after_run1

        # --refresh: 강제 재다운로드
        assert run_mod.main([*argv, "--refresh"], client=client, now=NOW) == 0
        assert len([r for r in requests if r.startswith("api-gw")]) == 4


def test_run_collect_skip_news_and_skip_blogs(tmp_path):
    sources = make_sources(tmp_path)
    argv = make_argv(tmp_path, sources=sources)

    with make_client(make_handler(requests1 := [])) as client:
        assert run_mod.main(argv, client=client, now=NOW) == 0
    out = tmp_path / "out" / DATE
    news_before = (out / "news.jsonl").read_text(encoding="utf-8")
    posts_before = (out / "posts.jsonl").read_text(encoding="utf-8")

    requests2: list[str] = []
    with make_client(make_handler(requests2)) as client:
        rc = run_mod.main([*argv, "--skip-news", "--skip-blogs"], client=client, now=NOW)
    assert rc == 0
    # 스킵한 섹션의 출력 파일은 그대로 유지
    assert (out / "news.jsonl").read_text(encoding="utf-8") == news_before
    assert (out / "posts.jsonl").read_text(encoding="utf-8") == posts_before
    report = json.loads((out / "collect_report.json").read_text(encoding="utf-8"))
    assert report["skipped"] == {"news": True, "blogs": True}
    assert report["news"] is None
    assert report["blogs"] == []
    assert requests2 == []  # 네트워크 요청 없음


def test_run_collect_skip_bodies_and_newsstand(tmp_path):
    requests: list[str] = []
    sources = make_sources(tmp_path)
    with make_client(make_handler(requests)) as client:
        rc = run_mod.main(
            make_argv(tmp_path, extra=["--skip-bodies", "--skip-newsstand"], sources=sources),
            client=client,
            now=NOW,
        )
    assert rc == 0
    out = tmp_path / "out" / DATE
    report = json.loads((out / "collect_report.json").read_text(encoding="utf-8"))
    assert report["news"]["newsstand_ct6"] == "skipped"
    assert report["news"]["channels"]["newsstand_ct6"] == 0
    assert report["news"]["bodies_fetched"] == 0
    # 뉴스스탠드 파일을 만들지 않았으므로 어차피 skipped. 본문 요청(기사 HTML)도 없어야 함
    assert not any(r.startswith("n.news.naver.com") for r in requests)
    posts = [json.loads(l) for l in (out / "posts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(p["body_text"] == "" and p["body_chars"] == 0 for p in posts)


def test_run_collect_body_top_n_override(tmp_path):
    requests: list[str] = []
    news = {
        "ranking_sources": ["most_viewed"],
        "trend_keywords": False,
        "newsstand_ct6": False,
        "fetch_article_body": True,
        "body_top_n": 2,
    }
    sources = make_sources(tmp_path, news=news)
    with make_client(make_handler(requests)) as client:
        rc = run_mod.main(
            make_argv(tmp_path, extra=["--skip-blogs"], sources=sources),
            client=client,
            now=NOW,
        )
    assert rc == 0
    report = json.loads(((tmp_path / "out" / DATE) / "collect_report.json").read_text(encoding="utf-8"))
    assert report["news"]["bodies_fetched"] == 2
    article_reqs = [r for r in requests if r.startswith("n.news.naver.com")]
    assert len(article_reqs) == 2  # 상위 2건만 본문 요청
    news_rows = [json.loads(l) for l in ((tmp_path / "out" / DATE) / "news.jsonl").read_text(encoding="utf-8").splitlines()]
    with_body = [r for r in news_rows if r["body_text"]]
    assert len(with_body) == 2
    assert all(len(r["body_text"]) <= 100 for r in with_body)  # body_excerpt_chars=100


def test_run_collect_no_enabled_blogs_is_news_only(tmp_path):
    sources = make_sources(tmp_path, blogs=[{"id": "off1", "name": "꺼짐1", "enabled": False}])
    requests: list[str] = []
    with make_client(make_handler(requests)) as client:
        rc = run_mod.main(make_argv(tmp_path, sources=sources), client=client, now=NOW)
    assert rc == 0
    out = tmp_path / "out" / DATE
    assert not (out / "posts.jsonl").exists()
    report = json.loads((out / "collect_report.json").read_text(encoding="utf-8"))
    assert report["skipped"] == {"news": False, "blogs": True}
    assert report["blogs"] == []
    assert not any("blog.naver.com" in r for r in requests)


def test_run_collect_news_disabled_in_settings(tmp_path):
    sources = make_sources(tmp_path, news={"enabled": False, "ranking_sources": ["most_viewed"]})
    requests: list[str] = []
    with make_client(make_handler(requests)) as client:
        rc = run_mod.main(
            make_argv(tmp_path, extra=["--skip-blogs"], sources=sources),
            client=client,
            now=NOW,
        )
    assert rc == 0
    out = tmp_path / "out" / DATE
    assert not (out / "news.jsonl").exists()
    report = json.loads((out / "collect_report.json").read_text(encoding="utf-8"))
    assert report["skipped"]["news"] is True and report["news"] is None
    assert not any("api-gw" in r for r in requests)
