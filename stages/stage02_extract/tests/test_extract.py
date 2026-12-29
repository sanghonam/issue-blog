# -*- coding: utf-8 -*-
"""Stage 02 Step 2 테스트: 항목 구성·정규화·배치 추출·재시도·캐시 (가짜 LLM)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm import LlmResult  # noqa: E402
from stages.stage02_extract import extract as ex  # noqa: E402

NEWS = [
    {"id": "news_1_1", "source_type": "news", "title": "아이유, 새 앨범 발매", "press": "OSEN", "summary": "아이유가 앨범을 낸다",
     "body_text": "가수 아이유가 정규 앨범을 발매한다.", "rank": 1, "channels": ["most_viewed"], "url": "u1", "published_at": "t1"},
    {"id": "news_2_2", "source_type": "news", "title": "수지 시사회 참석", "press": "스타뉴스", "summary": "수지가 시사회에",
     "body_text": "", "rank": 2, "channels": ["sympathy"], "url": "u2", "published_at": "t2"},
]
POSTS = [
    {"id": "blog_a_1", "source_type": "blog", "title": "수지 시사회  참석", "body_text": "중복 제목 글", "source_name": "블로그A", "url": "b1"},
    {"id": "blog_a_2", "source_type": "blog", "title": "카리나 미모 순위", "body_text": "", "tags": ["카리나", "에스파"], "source_name": "블로그A", "url": "b2"},
]


def good_row(item_id, **over):
    row = {"id": item_id, "people": ["아이유"], "groups": [], "works": [], "event_type": "앨범", "status": "보도",
           "summary": "요약", "key_facts": ["사실"], "importance": 3}
    row.update(over)
    return row


class FakeLlm:
    """배치 입력을 보고 응답을 만드는 가짜 call_fn. drop_once에 든 id는 첫 호출에서 빠뜨린다."""

    def __init__(self, drop_once=(), drop_always=(), fail_calls=()):
        self.calls = []
        self.drop_once = set(drop_once)
        self.drop_always = set(drop_always)
        self.fail_calls = set(fail_calls)

    def __call__(self, *, system, user, schema, model, effort):
        self.calls.append(json.loads(user))
        n = len(self.calls)
        if n in self.fail_calls:
            return LlmResult(ok=False, model=model, error="CLI 오류 500")
        rows = []
        for it in json.loads(user)["items"]:
            if it["id"] in self.drop_always:
                continue
            if it["id"] in self.drop_once:
                self.drop_once.discard(it["id"])
                continue
            rows.append(good_row(it["id"]))
        return LlmResult(ok=True, model=model, data={"items": rows}, usage={"input_tokens": 10, "output_tokens": 5}, cost_usd=0.01, duration_ms=100)


def test_build_items_text_and_dedupe():
    items, dropped = ex.build_items(NEWS, POSTS, excerpt_chars=30)
    assert [it["id"] for it in items] == ["news_1_1", "news_2_2", "blog_a_2"]
    assert dropped == 1  # "수지 시사회  참석"(공백만 다름) 중복
    assert items[0]["text"].startswith("[OSEN] 아이유가 앨범을 낸다\n가수 아이유")
    assert len(items[0]["text"]) <= 30
    assert items[1]["text"] == "[스타뉴스] 수지가 시사회에"
    assert items[2]["text"] == "태그: 카리나, 에스파"
    assert items[0]["meta"]["rank"] == 1 and items[2]["meta"]["channels"] == []


def test_normalize_record_repairs_values():
    rec = ex.normalize_record({"people": ["장 원영", "장원영", " ", 3], "groups": "IVE", "works": ["'현혹'"],
                               "event_type": "스캔들", "status": "확정", "summary": " 요약 ", "key_facts": ["a", "b", "c", "d"],
                               "importance": "9"})
    assert rec["people"] == ["장원영"]
    assert rec["groups"] == ["IVE"]
    assert rec["works"] == ["현혹"]
    assert rec["event_type"] == "기타" and rec["status"] == "보도"
    assert rec["summary"] == "요약"
    assert rec["key_facts"] == ["a", "b", "c"]
    assert rec["importance"] == 5
    assert ex.normalize_record({"importance": None})["importance"] == 3
    assert ex.normalize_record({"importance": 0})["importance"] == 1


def test_extract_items_batches_and_keeps_order(tmp_path):
    items, _ = ex.build_items(NEWS, POSTS)
    llm = FakeLlm()
    records, stats = ex.extract_items(items, call_fn=llm, model="m", batch_size=2, cache_dir=tmp_path)
    assert [len(c["items"]) for c in llm.calls] == [2, 1]
    assert [r["id"] for r in records] == ["news_1_1", "news_2_2", "blog_a_2"]
    assert all(not r["extract_error"] for r in records)
    r0 = records[0]
    assert r0["event_type"] == "앨범" and r0["model"] == "m" and r0["prompt_version"] == ex.PROMPT_VERSION
    assert r0["url"] == "u1" and r0["source"] == "OSEN" and r0["channels"] == ["most_viewed"]
    assert stats.calls == 2 and stats.errors == 0 and stats.input_tokens == 20 and abs(stats.cost_usd - 0.02) < 1e-9


def test_extract_items_retries_missing_only_once():
    items, _ = ex.build_items(NEWS, POSTS)
    llm = FakeLlm(drop_once={"news_2_2"})
    records, stats = ex.extract_items(items, call_fn=llm, model="m", batch_size=8)
    assert len(llm.calls) == 2
    assert [it["id"] for it in llm.calls[1]["items"]] == ["news_2_2"]
    assert stats.retried_items == 1 and stats.errors == 0
    assert not any(r["extract_error"] for r in records)


def test_extract_items_marks_error_after_retry():
    items, _ = ex.build_items(NEWS, POSTS)
    llm = FakeLlm(drop_always={"blog_a_2"})
    records, stats = ex.extract_items(items, call_fn=llm, model="m")
    bad = [r for r in records if r["extract_error"]]
    assert [r["id"] for r in bad] == ["blog_a_2"]
    assert bad[0]["people"] == [] and bad[0]["event_type"] == "기타" and bad[0]["error"]
    assert stats.errors == 1 and len(llm.calls) == 2


def test_extract_items_failed_call_retried():
    items, _ = ex.build_items(NEWS, POSTS)
    llm = FakeLlm(fail_calls={1})
    records, stats = ex.extract_items(items, call_fn=llm, model="m")
    assert stats.failed_calls == 1 and stats.calls == 2 and stats.errors == 0
    assert "500" in stats.call_errors[0]
    llm_all_fail = FakeLlm(fail_calls={1, 2})
    records, stats = ex.extract_items(items, call_fn=llm_all_fail, model="m")
    assert stats.errors == 3 and all(r["extract_error"] and "500" in r["error"] for r in records)


def test_extract_items_cache_hit_skips_calls(tmp_path):
    items, _ = ex.build_items(NEWS, POSTS)
    ex.extract_items(items, call_fn=FakeLlm(), model="m", cache_dir=tmp_path)
    llm = FakeLlm()
    records, stats = ex.extract_items(items, call_fn=llm, model="m", cache_dir=tmp_path)
    assert llm.calls == [] and stats.cache_hits == 3 and stats.calls == 0
    assert records[0]["event_type"] == "앨범"
    # 모델이 다르면 캐시 키가 달라 다시 호출
    other = FakeLlm()
    ex.extract_items(items, call_fn=other, model="m2", cache_dir=tmp_path)
    assert len(other.calls) == 1
    # refresh면 무시
    again = FakeLlm()
    ex.extract_items(items, call_fn=again, model="m", cache_dir=tmp_path, refresh=True)
    assert len(again.calls) == 1


def test_failed_items_not_cached(tmp_path):
    items, _ = ex.build_items(NEWS, POSTS)
    ex.extract_items(items, call_fn=FakeLlm(drop_always={"blog_a_2"}), model="m", cache_dir=tmp_path)
    llm = FakeLlm()
    ex.extract_items(items, call_fn=llm, model="m", cache_dir=tmp_path)
    assert [[it["id"] for it in c["items"]] for c in llm.calls] == [["blog_a_2"]]


def test_on_batch_hook_receives_raw():
    items, _ = ex.build_items(NEWS, POSTS)
    seen = []
    ex.extract_items(items, call_fn=FakeLlm(), model="m", batch_size=2, on_batch=lambda no, b, u, r: seen.append((no, len(b), r.ok)))
    assert seen == [(1, 2, True), (2, 1, True)]


def test_system_prompt_is_static_and_schema_enums():
    assert "{" not in ex.SYSTEM_PROMPT.replace('{"items": [...]}', "").replace("{id, source_type(news|blog), title, text}", "")
    assert ex.ITEM_SCHEMA["properties"]["event_type"]["enum"] == ex.EVENT_TYPES
    assert set(ex.BATCH_SCHEMA["required"]) == {"items"}


def test_non_retryable_failure_aborts_remaining_calls():
    items, _ = ex.build_items(NEWS, POSTS)
    calls = []

    def fatal(*, system, user, schema, model, effort):
        calls.append(user)
        return LlmResult(ok=False, model=model, error="CLI 오류 400: version too old", retryable=False)

    records, stats = ex.extract_items(items, call_fn=fatal, model="m", batch_size=1)
    assert len(calls) == 1
    assert stats.aborted and "400" in stats.aborted
    assert stats.errors == 3 and all(r["extract_error"] and "400" in r["error"] for r in records)
    assert stats.retried_items == 0


def test_prompt_v2_categories_and_status_rules():
    assert ex.PROMPT_VERSION == "extract-v2"
    for cat in ("차트기록", "시청률", "기부선행"):
        assert cat in ex.EVENT_TYPES and f"  - {cat}: " in ex.SYSTEM_PROMPT
    assert ex.EVENT_TYPES[-1] == "기타" and len(ex.EVENT_TYPES) == len(set(ex.EVENT_TYPES)) == 26
    assert "기사로 전해졌어도 출처가 당사자 쪽이면 공식입장" in ex.SYSTEM_PROMPT
    assert "지나가며 언급된 인물" in ex.SYSTEM_PROMPT
    assert ex.normalize_record({"event_type": "차트기록"})["event_type"] == "차트기록"
