# -*- coding: utf-8 -*-
"""Stage 02 Step 4 테스트: 모델 비교 리포트."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json, write_jsonl  # noqa: E402
from stages.stage02_extract import compare as cmp  # noqa: E402

DATE = "2026-12-29"


def rec(i, **over):
    r = {"id": i, "title": f"제목 {i}", "source_type": "news", "people": ["수지"], "groups": [], "works": [],
         "event_type": "행사", "status": "보도", "summary": "요약", "key_facts": ["a"], "importance": 3, "extract_error": False}
    r.update(over)
    return r


def test_jaccard():
    assert cmp.jaccard([], []) == 1.0
    assert cmp.jaccard(["IVE"], ["ive"]) == 1.0
    assert cmp.jaccard(["a", "b"], ["b", "c"]) == 1 / 3


def test_compare_pair_stats_and_diffs():
    base = [rec("1"), rec("2"), rec("3", extract_error=True)]
    other = [rec("1"), rec("2", event_type="논란", people=["수지", "김선호"], importance=5), rec("3")]
    stats, diffs = cmp.compare_pair(base, other)
    assert stats["common"] == 2
    assert stats["event_type_match"] == 0.5 and stats["status_match"] == 1.0
    assert stats["importance_exact"] == 0.5 and stats["importance_within_1"] == 0.5
    assert stats["people_jaccard"] == 0.75
    assert [d["id"] for d in diffs] == ["2"]
    assert diffs[0]["fields"] == ["event_type", "importance", "people"]


def test_main_writes_reports(tmp_path):
    out = tmp_path / "out" / DATE
    write_jsonl(out / "extracted.a.jsonl", [rec("1"), rec("2")])
    write_jsonl(out / "extracted.b.jsonl", [rec("1"), rec("2", status="루머")])
    write_json(out / "extract_report.a.json", {"calls": 1, "cost_usd": 0.01, "llm_sec": 3.0, "elapsed_sec": 3.5,
                                               "tokens": {"output": 100}, "retried_items": 0, "failed_calls": 0})
    assert cmp.main(["--date", DATE, "--models", "a", "b", "--out-dir", str(tmp_path / "out")]) == 0
    data = json.loads((out / "compare_extract.json").read_text(encoding="utf-8"))
    assert data["summaries"]["a"]["cost_usd"] == 0.01 and data["summaries"]["b"]["calls"] is None
    assert data["pairs"]["b"]["stats"]["status_match"] == 0.5
    md = (out / "compare_extract.md").read_text(encoding="utf-8")
    assert "a 대비 b" in md and "불일치 항목 1건" in md


def test_main_missing_model_output(tmp_path):
    (tmp_path / "out" / DATE).mkdir(parents=True)
    assert cmp.main(["--date", DATE, "--models", "a", "b", "--out-dir", str(tmp_path / "out")]) == 2
    assert cmp.main(["--date", DATE, "--models", "a", "--out-dir", str(tmp_path / "out")]) == 2
