# -*- coding: utf-8 -*-
"""C5 최근 쓴 이슈 거르기가 같다."""
import pytest

import harness as h
from conftest import assert_same


@pytest.fixture(scope="module")
def got(golden_issues):
    return h.dedup(golden_issues)


def test_recent_posted_same(got):
    g = h.golden("dedup")
    assert_same(got["recent3"], g["recent3"], "recent_posted(3일)")
    assert_same(got["recent1"], g["recent1"], "recent_posted(1일)")


def test_drop_posted_same(got):
    assert_same(got["drop"], h.golden("dedup")["drop"], "drop_posted")


def test_pick_pairs_same(got):
    g = h.golden("dedup")
    assert_same(got["pairs"], g["pairs"], "pick_pairs")
    assert_same(got["pairs_tight"], g["pairs_tight"], "pick_pairs(하루 편수 꽉 참)")


def test_same_issue_cases_same(got):
    assert_same(got["same_issue"], h.golden("dedup")["same_issue"], "same_issue 사례")


def test_same_draft_cases_same(got):
    g = h.golden("dedup")
    assert_same(got["same_draft"], g["same_draft"], "same_draft 사례 (발행 기록에서 같은 글 찾기)")
    assert_same(got["find_draft"], g["find_draft"], "find_draft")
