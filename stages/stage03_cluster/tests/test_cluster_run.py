# -*- coding: utf-8 -*-
"""Stage 03 Step 2 테스트: run.py CLI + cluster_report."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_jsonl  # noqa: E402
from stages.stage03_cluster import run as run_mod  # noqa: E402

DATE = "2026-12-29"


def rec(i, event, people, **over):
    r = {"id": i, "source_type": "news", "title": f"제목 {i}", "url": "u", "source": "S", "published_at": "2026-12-29T09:00:00+09:00",
         "rank": 1, "channels": [], "people": people, "groups": [], "works": [], "event_type": event, "status": "보도",
         "summary": "s", "importance": 3, "extract_error": False}
    r.update(over)
    return r


def test_run_writes_clusters_and_report(tmp_path):
    out = tmp_path / "out" / DATE
    write_jsonl(out / "extracted.jsonl", [rec("a", "논란", ["옥순", "영호"]), rec("b", "열애", ["영호", "옥순"]),
                                          rec("c", "차트기록", ["임영웅"]), rec("d", "기타", [], extract_error=True)])
    assert run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out")]) == 0
    data = json.loads((out / "clusters.json").read_text(encoding="utf-8"))
    assert data["date"] == DATE and data["window_hours"] == 72
    assert [c["item_ids"] for c in data["clusters"]] == [["a", "b"], ["c"]]
    report = json.loads((out / "cluster_report.json").read_text(encoding="utf-8"))
    assert report["nodes"] == 3 and report["excluded_errors"] == 1 and report["clusters"] == 2
    assert report["edges_by_rule"] == {"people_2plus": 1}
    assert report["top_clusters"][0]["subjects"] == ["옥순", "영호"]
    assert "[cluster]" in (out / "run.log").read_text(encoding="utf-8")


def test_run_custom_input_and_missing(tmp_path):
    out = tmp_path / "out" / DATE
    write_jsonl(out / "extracted.m.jsonl", [rec("a", "논란", ["수지"])])
    assert run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out"), "--input", "extracted.m.jsonl"]) == 0
    assert json.loads((out / "clusters.json").read_text(encoding="utf-8"))["input"] == "extracted.m.jsonl"
    assert run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out"), "--input", "nope.jsonl"]) == 2
