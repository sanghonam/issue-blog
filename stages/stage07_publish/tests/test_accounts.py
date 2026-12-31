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
    accs = ac.load_accounts(p, {"runs": [{"count": 3}, {"count": 2}, {"count": 2}]})
    assert [a["posts_per_day"] for a in accs] == [2, 7]  # 없으면 하루 실행 횟수


def test_load_rejects_bad(tmp_path):
    with pytest.raises(ac.AccountError):
        ac.load_accounts(write(tmp_path, "accounts:\n  - {name: a, blog_id: x, ego_profile: ''}\n"))
    with pytest.raises(ac.AccountError):
        ac.load_accounts(write(tmp_path, "accounts:\n  - {name: a, blog_id: x, ego_profile: p}\n  - {name: a, blog_id: y, ego_profile: q}\n"))
    with pytest.raises(ac.AccountError):
        ac.load_accounts(tmp_path / "none.yaml")
