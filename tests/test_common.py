# -*- coding: utf-8 -*-
"""common/ 유틸 단위 테스트 (Step 1)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from common.config import (
    DEFAULT_SOURCES_PATH,
    KST,
    Config,
    deep_merge,
    load_config,
    load_env,
    resolve_date,
)
from common.http_client import HttpClient, is_retryable_status
from common.jsonl import read_jsonl, write_jsonl

# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------


def test_load_default_sources_yaml():
    cfg = load_config()
    assert isinstance(cfg, Config)
    assert cfg.sources_path == DEFAULT_SOURCES_PATH.resolve()
    assert cfg.root == DEFAULT_SOURCES_PATH.resolve().parent
    ids = [b["id"] for b in cfg.blogs]
    assert len(ids) == 7
    assert ids == ["bang_talk", "woaltaa", "leechanhyun_", "starsports_now", "zzamong_meow", "polianna825", "ysn211"]
    assert len(cfg.enabled_blogs) == 7
    # settings 기본값 병합
    assert cfg.settings["timezone"] == "Asia/Seoul"
    assert cfg.settings["body_excerpt_chars"] == 2500
    assert cfg.settings["news"]["body_top_n"] == 15
    assert cfg.settings["news"]["ranking_sources"] == ["most_viewed", "five_minutes", "sympathy"]
    assert cfg.settings["scoring"]["heat_weights"]["reach"] == 40


def test_load_config_partial_settings_and_blog_defaults(tmp_path):
    p = tmp_path / "sources.yaml"
    p.write_text(
        "blogs:\n"
        "  - id: onlyid\n"
        "  - id: disabled_blog\n"
        "    name: 꺼진블로그\n"
        "    enabled: false\n"
        "    categories: [12]\n"
        "    exclude_title: ['공지']\n"
        "settings:\n"
        "  body_excerpt_chars: 1000\n"
        "  news:\n"
        "    body_top_n: 5\n"
        "  scoring:\n"
        "    pick_weights: {heat: 0.7, opportunity: 0.3}\n",
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.root == tmp_path.resolve()
    b0, b1 = cfg.blogs
    assert b0 == {"id": "onlyid", "name": "onlyid", "enabled": True, "categories": [], "exclude_title": []}
    assert b1 == {
        "id": "disabled_blog",
        "name": "꺼진블로그",
        "enabled": False,
        "categories": [12],
        "exclude_title": ["공지"],
    }
    assert [b["id"] for b in cfg.enabled_blogs] == ["onlyid"]
    # 중첩 기본값 유지, 지정값만 교체
    assert cfg.settings["body_excerpt_chars"] == 1000
    assert cfg.settings["news"]["body_top_n"] == 5
    assert cfg.settings["news"]["trend_keywords"] is True
    assert cfg.settings["news"]["newsstand_ct6"] is False
    assert cfg.settings["scoring"]["pick_weights"] == {"heat": 0.7, "opportunity": 0.3}
    assert cfg.settings["scoring"]["heat_weights"]["reach"] == 40


def test_load_config_empty_and_missing(tmp_path, monkeypatch):
    empty = tmp_path / "empty.yaml"
    empty.write_text("", encoding="utf-8")
    cfg = load_config(empty)
    assert cfg.blogs == []
    assert cfg.enabled_blogs == []
    assert cfg.settings["news"]["body_top_n"] == 15

    missing = tmp_path / "nope.yaml"
    with pytest.raises(FileNotFoundError):
        load_config(missing)

    bad = tmp_path / "bad.yaml"
    bad.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(bad)


def test_load_config_invalid_or_duplicate_blogs(tmp_path):
    no_id = tmp_path / "noid.yaml"
    no_id.write_text("blogs:\n  - name: 이름만\n", encoding="utf-8")
    with pytest.raises(ValueError, match="id"):
        load_config(no_id)

    dup = tmp_path / "dup.yaml"
    dup.write_text("blogs:\n  - id: same\n  - id: same\n", encoding="utf-8")
    with pytest.raises(ValueError, match="중복"):
        load_config(dup)

    bad_blogs = tmp_path / "badblogs.yaml"
    bad_blogs.write_text("blogs: not-a-list\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(bad_blogs)


def test_load_config_sources_path_env(tmp_path, monkeypatch):
    p = tmp_path / "custom.yaml"
    p.write_text("blogs:\n  - id: envblog\n", encoding="utf-8")
    monkeypatch.setenv("SOURCES_PATH", str(p))
    cfg = load_config()
    assert cfg.sources_path == p.resolve()
    assert [b["id"] for b in cfg.blogs] == ["envblog"]


def test_deep_merge_does_not_mutate_base():
    base = {"a": {"b": 1, "c": [1, 2]}, "d": 2}
    merged = deep_merge(base, {"a": {"b": 9}})
    assert merged == {"a": {"b": 9, "c": [1, 2]}, "d": 2}
    assert base["a"]["b"] == 1


@pytest.mark.parametrize(
    "value,iso,compact",
    [
        ("2026-12-23", "2026-12-23", "20261223"),
        (" 2026-01-05 ", "2026-01-05", "20260105"),
        ("2024-02-29", "2024-02-29", "20240229"),
    ],
)
def test_resolve_date_explicit(value, iso, compact):
    r = resolve_date(value)
    assert r.iso_date == iso
    assert r.yyyymmdd == compact
    assert isinstance(r.date, date)
    assert r.date.isoformat() == iso


def test_resolve_date_today_uses_kst_boundary():
    # UTC 15:30 = KST 다음날 00:30
    now_utc = datetime(2026, 12, 23, 15, 30, tzinfo=timezone.utc)
    r = resolve_date("today", now=now_utc)
    assert r.iso_date == "2026-12-24"
    assert r.yyyymmdd == "20261224"

    # naive는 KST로 간주
    r2 = resolve_date("today", now=datetime(2026, 12, 23, 23, 59))
    assert r2.iso_date == "2026-12-23"

    # 다른 타임존도 KST로 변환
    est = timezone(timedelta(hours=-5))
    r3 = resolve_date("today", now=datetime(2026, 12, 23, 12, 0, tzinfo=est))
    assert r3.iso_date == "2026-12-24"

    # 기본값·None·빈 문자열은 today
    for v in (None, "", " TODAY "):
        assert resolve_date(v, now=now_utc).iso_date == "2026-12-24"


@pytest.mark.parametrize("bad", ["2026/12/23", "2026-13-01", "2026-02-30", "tomorrow", "20261223", "2026-12-23T00:00"])
def test_resolve_date_invalid(bad):
    with pytest.raises(ValueError):
        resolve_date(bad)


def test_load_env(tmp_path, monkeypatch):
    monkeypatch.delenv("ISSUEBOT_TEST_KEY", raising=False)
    assert load_env(tmp_path) is None
    (tmp_path / ".env").write_text("ISSUEBOT_TEST_KEY=hello\n", encoding="utf-8")
    used = load_env(tmp_path)
    assert used == tmp_path / ".env"
    import os

    assert os.environ.get("ISSUEBOT_TEST_KEY") == "hello"


def test_kst_timezone():
    assert str(KST) == "Asia/Seoul"


# ---------------------------------------------------------------------------
# jsonl
# ---------------------------------------------------------------------------


def test_jsonl_roundtrip_utf8(tmp_path):
    path = tmp_path / "sub" / "rows.jsonl"
    rows = [
        {"id": "1", "title": "표인봉·유정화 이혼 합의", "tags": ["연예", "이슈"], "n": 3},
        {"id": "2", "title": "emoji 🎬 ok", "empty": None, "nested": {"a": True}},
    ]
    out = write_jsonl(path, rows)
    assert out == path
    raw = path.read_text(encoding="utf-8")
    assert "표인봉·유정화" in raw  # ensure_ascii=False
    assert "\\u" not in raw
    assert raw.endswith("\n")
    assert json.loads(raw.splitlines()[0])["title"] == "표인봉·유정화 이혼 합의"
    assert read_jsonl(path) == rows
    # 임시 파일 잔여물 없음
    assert [p.name for p in path.parent.iterdir()] == ["rows.jsonl"]


def test_jsonl_accepts_generator_and_overwrites(tmp_path):
    path = tmp_path / "rows.jsonl"
    write_jsonl(path, ({"i": i} for i in range(3)))
    assert read_jsonl(path) == [{"i": 0}, {"i": 1}, {"i": 2}]
    write_jsonl(path, [{"only": "one"}])
    assert read_jsonl(path) == [{"only": "one"}]
    write_jsonl(path, [])
    assert path.read_text(encoding="utf-8") == ""
    assert read_jsonl(path) == []


def test_jsonl_read_missing_and_bad_lines(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_jsonl(tmp_path / "missing.jsonl")

    p = tmp_path / "mixed.jsonl"
    p.write_text('\n{"a": 1}\n\n[1,2]\n', encoding="utf-8")
    with pytest.raises(ValueError, match="dict"):
        read_jsonl(p)

    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"a": 1}\n{broken\n', encoding="utf-8")
    with pytest.raises(ValueError, match=":2"):
        read_jsonl(bad)

    blank_ok = tmp_path / "blank.jsonl"
    blank_ok.write_text('\n{"a": 1}\n\n', encoding="utf-8")
    assert read_jsonl(blank_ok) == [{"a": 1}]


# ---------------------------------------------------------------------------
# http_client
# ---------------------------------------------------------------------------


def make_client(handler, **kwargs) -> HttpClient:
    kwargs.setdefault("host_min_interval", {})
    kwargs.setdefault("jitter", 0.0)
    kwargs.setdefault("sleep", lambda s: None)
    return HttpClient(transport=httpx.MockTransport(handler), **kwargs)


def test_is_retryable_status():
    assert is_retryable_status(429)
    assert is_retryable_status(500)
    assert is_retryable_status(503)
    assert not is_retryable_status(404)
    assert not is_retryable_status(200)
    assert not is_retryable_status(403)


def test_http_get_success_headers_params():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ua"] = request.headers.get("user-agent")
        seen["referer"] = request.headers.get("referer")
        seen["param"] = request.url.params.get("blogId")
        seen["host"] = request.url.host
        return httpx.Response(200, text="응답 텍스트")

    with make_client(handler) as c:
        res = c.get_text(
            "https://blog.naver.com/PostTitleListAsync.naver",
            headers={"Referer": "https://blog.naver.com/test"},
            params={"blogId": "test"},
        )
    assert res.ok is True
    assert res.status == 200
    assert res.text == "응답 텍스트"
    assert res.error is None
    assert res.from_cache is False
    assert res.attempts == 1
    assert seen["ua"].startswith("Mozilla/5.0")
    assert seen["referer"] == "https://blog.naver.com/test"
    assert seen["param"] == "test"


def test_http_get_retries_5xx_then_succeeds():
    calls = {"n": 0}
    sleeps: list[float] = []

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(500, text="err")
        return httpx.Response(200, text="ok")

    c = make_client(handler, sleep=sleeps.append)
    res = c.get_text("https://example.test/x")
    assert res.ok is True
    assert res.attempts == 2
    assert res.text == "ok"
    assert sleeps == [0.5]
    assert calls["n"] == 2


def test_http_get_gives_up_after_max_retries_429():
    calls = {"n": 0}
    sleeps: list[float] = []

    def handler(request):
        calls["n"] += 1
        return httpx.Response(429, text="slow down")

    c = make_client(handler, sleep=sleeps.append)
    res = c.get_text("https://example.test/x")
    assert res.ok is False
    assert res.status == 429
    assert res.text == ""
    assert res.error == "HTTP 429"
    assert res.attempts == 3
    assert calls["n"] == 3
    assert sleeps == [0.5, 1.0]


def test_http_get_4xx_no_retry():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(404, text="nope")

    c = make_client(handler)
    res = c.get_text("https://example.test/x")
    assert res.ok is False
    assert res.status == 404
    assert res.error == "HTTP 404"
    assert res.attempts == 1
    assert calls["n"] == 1


def test_http_get_network_error_returns_result_not_exception():
    calls = {"n": 0}
    sleeps: list[float] = []

    def handler(request):
        calls["n"] += 1
        raise httpx.ConnectError("boom", request=request)

    c = make_client(handler, sleep=sleeps.append)
    res = c.get_text("https://example.test/x")
    assert res.ok is False
    assert res.status is None
    assert res.attempts == 3
    assert "ConnectError" in (res.error or "")
    assert "boom" in (res.error or "")
    assert calls["n"] == 3
    assert sleeps == [0.5, 1.0]


def test_http_get_retry_then_network_error():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, text="unavailable")
        raise httpx.ReadTimeout("too slow", request=request)

    c = make_client(handler)
    res = c.get_text("https://example.test/x")
    assert res.ok is False
    assert res.attempts == 3
    assert calls["n"] == 3
    assert "ReadTimeout" in (res.error or "")


def test_http_cache_read_write_and_refresh(tmp_path):
    cache = tmp_path / "cache" / "page.html"
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, text=f"version-{calls['n']}")

    with make_client(handler) as c:
        r1 = c.get_text("https://example.test/a", cache_path=cache)
        assert r1.ok and r1.text == "version-1" and not r1.from_cache and r1.attempts == 1
        assert cache.read_text(encoding="utf-8") == "version-1"
        assert calls["n"] == 1

        r2 = c.get_text("https://example.test/a", cache_path=cache)
        assert r2.ok and r2.text == "version-1" and r2.from_cache is True and r2.attempts == 0
        assert calls["n"] == 1

        r3 = c.get_text("https://example.test/a", cache_path=cache, refresh=True)
        assert r3.ok and r3.text == "version-2" and r3.from_cache is False and r3.attempts == 1
        assert cache.read_text(encoding="utf-8") == "version-2"
        assert calls["n"] == 2

        # 캐시가 있으면 네트워크가 실패해도 캐시로 성공
        cache.write_text("cached-only", encoding="utf-8")

        def failing(request):
            raise httpx.ConnectError("down", request=request)

        c2 = make_client(failing)
        r4 = c2.get_text("https://example.test/a", cache_path=cache)
        assert r4.ok is True and r4.from_cache is True and r4.text == "cached-only"
        assert r4.attempts == 0


def test_http_cache_not_written_on_failure(tmp_path):
    cache = tmp_path / "page.html"
    c = make_client(lambda request: httpx.Response(404, text="no"))
    res = c.get_text("https://example.test/x", cache_path=cache)
    assert res.ok is False
    assert not cache.exists()


def test_http_host_throttle_waits_min_interval():
    sleeps: list[float] = []
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, text="ok")

    clock = lambda: 1000.0  # 고정 시계: 직전 요청 후 경과 0
    c = HttpClient(
        transport=httpx.MockTransport(handler),
        host_min_interval={"slow.test": 1.0},
        jitter=0.0,
        monotonic=clock,
        sleep=sleeps.append,
    )
    assert c.get_text("https://slow.test/a").ok
    assert sleeps == []
    assert c.get_text("https://slow.test/b").ok
    assert sleeps == [1.0]
    # 간격 설정 없는 호스트는 대기 없음
    assert c.get_text("https://fast.test/a").ok
    assert c.get_text("https://fast.test/b").ok
    assert sleeps == [1.0]
    assert calls["n"] == 4


def test_http_throttle_jitter_uses_rng():
    class FixedRng:
        def uniform(self, a, b):
            assert (a, b) == (0.0, 0.3)
            return 0.2

    sleeps: list[float] = []
    c = HttpClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text="ok")),
        host_min_interval={"slow.test": 1.0},
        jitter=0.3,
        monotonic=lambda: 1000.0,
        sleep=sleeps.append,
        rng=FixedRng(),
    )
    c.get_text("https://slow.test/a")
    c.get_text("https://slow.test/b")
    assert sleeps == [pytest.approx(1.2)]
