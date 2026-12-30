# -*- coding: utf-8 -*-
"""C2 묶기 · C3 issues.json · C4 감점·제외 규칙이 같다."""
import pytest

import harness as h
from conftest import assert_same


@pytest.fixture(scope="module")
def merged(tmp_path_factory):
    return h.run_merge(tmp_path_factory.mktemp("merge"))


def test_clusters_same(tmp_path):
    got = h.run_cluster(tmp_path)
    g = h.golden("cluster")
    assert got["rc"] == g["rc"] == 0
    assert_same(got["clusters"], g["clusters"], "clusters.json")
    assert_same(got["report"], g["report"], "cluster_report.json")


def test_issues_json_same(merged):
    g = h.golden("merge")
    assert merged["rc"] == g["rc"] == [0, 0]
    assert_same(merged["issues"], g["issues"], "issues.json")
    assert_same(merged["report"], g["report"], "merge_report.json")


def test_issue_pick_fields_same(merged):
    got, exp = h.pick_fields(merged["issues"]), h.pick_fields(h.golden("merge")["issues"])
    assert len(got) == len(exp)
    for a, b in zip(got, exp):
        assert_same(a, b, f"이슈 {b['id']}의 고르기 값")


@pytest.fixture(scope="module")
def rules(golden_issues):
    return h.pick_rules(golden_issues)


def test_freshness_flags_same(rules):
    g = h.golden("pick_rules")
    for key in ("flags_now", "flags_none", "flags_old6", "main_event"):
        assert_same(rules[key], g[key], f"신선도 {key}")


def test_negative_factor_same(rules):
    g = h.golden("pick_rules")
    for key in ("pick_score_real", "pick_score_synth", "pick_score_nocfg", "default_scoring"):
        assert_same(rules[key], g[key], f"논란 0.9배 {key}")


def test_episode_recap_same(rules):
    assert_same(rules["episode"], h.golden("pick_rules")["episode"], "회차 줄거리 제외")


def test_selection_info_same(merged, rules):
    assert_same(rules["selection"], h.golden("pick_rules")["selection"], "선택 정보(골든 입력)")
    assert_same(merged["issues"]["selection"], h.golden("merge")["issues"]["selection"], "선택 정보(새로 계산)")
