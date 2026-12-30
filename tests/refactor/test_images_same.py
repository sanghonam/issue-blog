# -*- coding: utf-8 -*-
"""C10 사진 단계가 같다."""
import pytest

import harness as h
from conftest import assert_same


@pytest.fixture(scope="module")
def got(tmp_path_factory, golden_issues):
    return h.images(tmp_path_factory.mktemp("images"), golden_issues)


def test_fill_posts_same(got):
    g = h.golden("images")
    assert_same(got["fill"], g["fill"], "fill_posts")
    assert_same(got["fill_limits"], g["fill_limits"], "fill_posts(한도 바꿈)")


def test_square_crops_same(got):
    assert_same(got["crops"], h.golden("images")["crops"], "square_crops")


def test_square_main_same(got):
    assert_same(got["square_main"], h.golden("images")["square_main"], "square_main")


def test_ensure_square_main_same(got):
    assert_same(got["ensure"], h.golden("images")["ensure"], "발행 직전 1:1 보장")
