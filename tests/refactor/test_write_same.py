# -*- coding: utf-8 -*-
"""C7 작성 프롬프트 · C8 초안 조립 · C9 검수가 같다."""
import pytest

import harness as h
from conftest import assert_same


@pytest.fixture(scope="module")
def prompts():
    return h.writer_prompts()


def test_writer_system_prompt_same(prompts):
    g = h.golden("writer_prompts")["system"]
    assert prompts["system"].encode("utf-8") == g.encode("utf-8"), "작성 시스템 프롬프트가 바이트 단위로 다름"


def test_writer_user_message_same(prompts):
    g = h.golden("writer_prompts")["users"]
    for iid in g:
        for a, b in zip(prompts["users"][iid], g[iid]):
            assert a.encode("utf-8") == b.encode("utf-8"), f"{iid} 작성 사용자 메시지가 다름"
    assert_same(prompts["users"], g, "작성 사용자 메시지")


def test_emoji_plan_same(prompts):
    assert_same(prompts["emoji_plans"], h.golden("writer_prompts")["emoji_plans"], "이모지 계획")


def test_writer_version_schema_same(prompts):
    g = h.golden("writer_prompts")
    assert prompts["version"] == g["version"]
    assert_same(prompts["schema"], g["schema"], "WRITER_SCHEMA")


@pytest.fixture(scope="module")
def assembled():
    return h.drafts_assembled()


def test_assemble_draft_same(assembled):
    g = h.golden("assembled")
    for iid in g:
        d, e = assembled[iid]["draft"], g[iid]["draft"]
        for key in ("blocks", "tags", "title", "title_candidates", "highlights", "bolds", "label", "mood", "photos"):
            assert_same(d.get(key), e.get(key), f"{iid} 초안 {key}")
        assert_same(d, e, f"{iid} 초안 전체")


def test_body_stats_markdown_same(assembled):
    g = h.golden("assembled")
    for iid in g:
        assert_same(assembled[iid]["draft"]["stats"], g[iid]["draft"]["stats"], f"{iid} body_stats")
        assert assembled[iid]["markdown"] == g[iid]["markdown"], f"{iid} render_markdown가 다름"


@pytest.fixture(scope="module")
def review(golden_assembled):
    return h.review_and_checks(golden_assembled)


def test_review_prompts_same(review):
    assert_same(review["prompts"], h.golden("review")["prompts"], "다듬기·검수 프롬프트")


def test_checks_same(review):
    g = h.golden("review")["checks"]
    for iid in g:
        for key in ("body", "titles", "distance", "picked"):
            assert_same(review["checks"][iid][key], g[iid][key], f"{iid} 검사 {key}")
