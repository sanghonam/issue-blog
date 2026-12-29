from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage07_publish import accounts as ac  # noqa: E402


def write(tmp_path, body):
    p = tmp_path / "publish_accounts.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def test_load_and_defaults(tmp_path):
    p = write(tmp_path, "accounts:\n  - {name: a, blog_id: x, ego_profile: 'Profile 1', posts_per_day: 2}\n"
                        "  - {name: b, blog_id: y, ego_profile: 'Profile 2'}\n")
    accs = ac.load_accounts(p, {"windows": [{"name": "새벽"}]})
    assert [a["posts_per_day"] for a in accs] == [2, 5] and accs[0]["windows"] == [{"name": "새벽"}]


def test_load_rejects_bad(tmp_path):
    with pytest.raises(ac.AccountError):
        ac.load_accounts(write(tmp_path, "accounts:\n  - {name: a, blog_id: x, ego_profile: ''}\n"))
    with pytest.raises(ac.AccountError):
        ac.load_accounts(write(tmp_path, "accounts:\n  - {name: a, blog_id: x, ego_profile: p}\n  - {name: a, blog_id: y, ego_profile: q}\n"))
    with pytest.raises(ac.AccountError):
        ac.load_accounts(tmp_path / "none.yaml")


def test_assign_round_robin_with_limits():
    accs = [{"name": "a", "posts_per_day": 2}, {"name": "b", "posts_per_day": 5}]
    got = ac.assign_posts(["i1", "i2", "i3", "i4", "i5"], accs)
    assert got == {"a": ["i1", "i3"], "b": ["i2", "i4", "i5"]}
    got = ac.assign_posts(["i1", "i6", "i7"], accs, already={"a": ["i1", "i2"]})
    assert got == {"a": [], "b": ["i6", "i7"]}  # i1은 이미 a에, a는 한도 다 참
