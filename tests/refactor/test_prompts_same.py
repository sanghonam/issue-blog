# -*- coding: utf-8 -*-
"""C6 추출·병합 프롬프트가 같다."""
import harness as h
from conftest import assert_same


def test_extract_prompt_same():
    got, g = h.prompts_extract(), h.golden("prompts_extract")
    for key in ("system", "schema", "version", "event_types", "statuses", "items", "dropped", "user", "empty"):
        assert_same(got[key], g[key], f"추출 {key}")


def test_extract_cache_key_same():
    assert_same(h.prompts_extract()["cache_keys"], h.golden("prompts_extract")["cache_keys"], "추출 캐시 키")


def test_merge_prompt_same(tmp_path):
    got, g = h.prompts_merge(h.run_merge(tmp_path)), h.golden("prompts_merge")
    for key in ("system", "version", "schema", "calls"):
        assert_same(got[key], g[key], f"병합 {key}")
