# -*- coding: utf-8 -*-
"""C11 발행 입력이 같다."""
import harness as h
from conftest import assert_same


def test_build_actions_same(tmp_path, golden_assembled):
    got, g = h.publish_actions(tmp_path, golden_assembled), h.golden("actions")
    assert sorted(got) == sorted(g)
    for name in g:
        assert_same(got[name], g[name], f"build_actions({name})")
