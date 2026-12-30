# -*- coding: utf-8 -*-
"""C18 주제를 붙일 수 있다 (새 기능 — topics/가 생기면 돈다).

시험 전용 가짜 주제 topics/_dummy/ 의 약속 (DESIGN §9.12):
- topic.yaml: blogs: [] / settings: {posts_per_day: 1, llm: {writer_model: dummy-writer}, dummy: {only: true}}
- collect(ctx): items.jsonl 1건(id "dummy_1")과 report {"dummy": {"items": 1}}
"""
import json

import pytest

import harness as h
from conftest import assert_same, new_feature

pytestmark = new_feature


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("SOURCES_PATH", raising=False)
    monkeypatch.delenv("ISSUE_TOPIC", raising=False)


def test_topic_paths():
    from common import topic as tp
    assert tp.DEFAULT_TOPIC == "entertain"
    assert tp.current_topic() == "entertain"
    assert tp.topic_dir("_dummy") == h.ROOT / "topics" / "_dummy"
    # 2026-12-30 사용자 결정: 결과물·캐시는 모든 주제가 주제 폴더 안 (연예도 out/entertain/, DESIGN §9.7)
    assert tp.out_root("entertain") == h.ROOT / "out" / "entertain"
    assert tp.out_root("_dummy") == h.ROOT / "out" / "_dummy"
    assert tp.cache_root("entertain") == h.ROOT / "data" / "cache" / "entertain"
    assert tp.cache_root("_dummy") == h.ROOT / "data" / "cache" / "_dummy"
    assert tp.lock_path("entertain") == h.ROOT / "data" / "run_once.lock"
    assert tp.lock_path("_dummy") == h.ROOT / "data" / "run_once._dummy.lock"
    for bad in ("", "Fashion", "../x", "a-b"):
        with pytest.raises(ValueError):
            tp.topic_dir(bad)


def test_dummy_topic_settings(monkeypatch):
    from common.config import load_config
    entertain = load_config().settings
    monkeypatch.setenv("ISSUE_TOPIC", "_dummy")
    cfg = load_config()
    s = cfg.settings
    assert s["posts_per_day"] == 1                                   # 주제가 덮어씀
    assert s["dummy"] == {"only": True}                              # 주제에만 있는 값
    assert s["llm"]["writer_model"] == "dummy-writer"                # 공통 값 중 하나만 덮어씀
    assert {k: v for k, v in s["llm"].items() if k != "writer_model"} == \
        {k: v for k, v in entertain["llm"].items() if k != "writer_model"}  # 나머지 공통 값은 그대로
    assert s["publish"] == entertain["publish"] and s["timezone"] == entertain["timezone"]
    assert "news" not in s                                           # 연예 수집 설정이 새지 않음
    assert cfg.blogs == [] and cfg.root == h.ROOT


def test_dummy_topic_collect(monkeypatch, tmp_path):
    monkeypatch.setenv("ISSUE_TOPIC", "_dummy")
    run = h.load_script("stages/stage01_collect/run.py", "_rf_stage01_dummy")
    rc = run.main(["--date", "2026-12-23", "--out-dir", str(tmp_path / "out"), "--cache-dir", str(tmp_path / "cache")])
    assert rc == 0
    day = tmp_path / "out" / "2026-12-23"
    rows = h.read_jsonl(day / "items.jsonl")
    assert [r["id"] for r in rows] == ["dummy_1"]
    assert {"id", "source_type", "title", "url", "published_at", "fetched_at"} <= set(rows[0])
    report = json.loads((day / "collect_report.json").read_text(encoding="utf-8"))
    assert report["dummy"] == {"items": 1} and report["date"] == "2026-12-23"
    assert not (day / "news.jsonl").exists()                         # 연예 수집기는 안 돎


def test_account_topic_filter():
    from stages.stage07_publish.accounts import accounts_for_topic
    accs = [{"name": "a"}, {"name": "b", "topic": "fashion"}, {"name": "c", "topic": "entertain"}]
    assert [a["name"] for a in accounts_for_topic(accs, "entertain")] == ["a", "c"]   # topic 없으면 entertain
    assert [a["name"] for a in accounts_for_topic(accs, "fashion")] == ["b"]
    assert accounts_for_topic(accs, "_dummy") == []


def test_entertain_unaffected_by_dummy(monkeypatch):
    from common import topic as tp
    from common.config import load_config
    monkeypatch.setenv("ISSUE_TOPIC", "_dummy")
    load_config()
    tp.load_topic("_dummy")
    monkeypatch.delenv("ISSUE_TOPIC")
    assert_same(h.config_now(), h.golden("config"), "가짜 주제를 읽은 뒤 연예 설정")
    assert_same(h.prompts_extract()["system"], h.golden("prompts_extract")["system"], "가짜 주제를 읽은 뒤 추출 프롬프트")
    assert_same(h.writer_prompts()["system"], h.golden("writer_prompts")["system"], "가짜 주제를 읽은 뒤 작성 프롬프트")


def test_fashion_skeleton():
    from common import topic as tp
    readme = (h.ROOT / "topics" / "fashion" / "README.md").read_text(encoding="utf-8")
    for word in ("착용", "브랜드", "가격", "판매처", "출처"):
        assert word in readme, f"패션 README에 '{word}' 메모가 없음"
    mod = tp.load_topic("fashion")
    with pytest.raises(NotImplementedError):
        mod.collect.collect(None)
