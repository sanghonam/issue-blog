from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage07_publish import run_once as ro  # noqa: E402


def test_drop_posted_replaces_with_pool_issue():
    issues = [
        {"id": "i01", "selected": True, "post_order": 1, "in_pool": True, "rank": 1, "headline_people": ["송혜교", "수지"], "works": []},
        {"id": "i02", "selected": True, "post_order": 2, "in_pool": True, "rank": 2, "headline_people": ["이효리"], "works": ["저스트 메이크업"]},
        {"id": "i03", "selected": False, "in_pool": True, "rank": 3, "headline_people": ["최준희"], "works": []},
        {"id": "i04", "selected": False, "in_pool": False, "rank": 4, "headline_people": ["유재석"], "works": []},
    ]
    posted = [{"tags": ["이효리", "그레이스안", "저스트메이크업", "쿠팡플레이"]}]
    res = ro.drop_posted(issues, posted, 2)
    assert res == {"dropped": ["i02"], "chosen": ["i01", "i03"]}
    assert [(i["id"], i["selected"], i["post_order"]) for i in issues] == [
        ("i01", True, 1), ("i02", False, None), ("i03", True, 2), ("i04", False, None)]
