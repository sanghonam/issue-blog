# -*- coding: utf-8 -*-
"""Stage 04 Step 3 테스트: run.py CLI (가짜 LLM)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from common.llm import LlmResult  # noqa: E402
from stages.stage04_merge import run as run_mod  # noqa: E402

DATE = "2026-12-29"


def item(i, st="news", source="S", rank=5, channels=("most_viewed",)):
    return {"id": i, "source_type": st, "title": f"제목 {i}", "url": "u", "source": source,
            "published_at": "2026-12-29T09:00:00+09:00", "rank": rank if st == "news" else None,
            "channels": list(channels) if st == "news" else [], "event_type": "논란", "status": "보도",
            "importance": 3, "summary": f"요약 {i}", "key_facts": ["a", "b"]}


def cluster(cid, items, people):
    return {"id": cid, "size": len(items), "event_types": {"논란": len(items)}, "statuses": {"보도": len(items)},
            "subjects": people, "people": people, "groups": [], "works": [], "max_importance": 3, "items": items}


def setup(tmp_path):
    out = tmp_path / "out" / DATE
    clusters = [cluster("c01", [item("n1", rank=2)], ["옥순", "영호"]), cluster("c02", [item("b1", "blog", "블로그A")], ["영호"]),
                cluster("c03", [item("n3", source="OSEN", rank=20)], ["임영웅"])]
    write_json(out / "clusters.json", {"date": DATE, "clusters": clusters})
    write_json(out / "trend_keywords.json", {"keywords": [{"rank": 1, "keyword": "옥순 영호 갈등"}]})
    write_json(out / "collect_report.json", {"finished_at": "2026-12-29T10:00:00+09:00"})
    return out


def fake(**kw):
    data = {"issues": [{"cluster_ids": ["c01", "c02"], "title": "옥순·영호 폭로전", "summary": "s", "key_points": ["p"],
                        "status": "복합", "headline_people": ["옥순", "영호"], "importance": 4}]}
    return LlmResult(ok=True, data=data, model="m", cost_usd=0.02, duration_ms=1000)


def test_run_with_llm_writes_issues_and_report(tmp_path):
    out = setup(tmp_path)
    code = run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out"), "--model", "claude-haiku-5-5", "--posts", "1"], call_fn=fake)
    assert code == 0
    data = json.loads((out / "issues.claude-haiku-5-5.json").read_text(encoding="utf-8"))
    assert len(data["issues"]) == 2 and data["selection"]["posts_per_day"] == 1
    top = data["issues"][0]
    assert top["title"] == "옥순·영호 폭로전" and top["selected"] and top["role"] == "anchor"
    assert top["cluster_ids"] == ["c01", "c02"] and "trend_keyword" in top["signals"]
    rep = json.loads((out / "merge_report.claude-haiku-5-5.json").read_text(encoding="utf-8"))
    assert rep["merged_groups"] == [["c01", "c02"]] and rep["llm"]["fixes"]["missing_added"] == ["c03"]
    assert (out / "llm" / "merge" / "claude-haiku-5-5.json").is_file()


def test_run_no_llm_and_missing_input(tmp_path):
    out = setup(tmp_path)
    assert run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out"), "--no-llm"]) == 0
    data = json.loads((out / "issues.json").read_text(encoding="utf-8"))
    assert len(data["issues"]) == 3 and data["model"] is None
    assert sum(i["selected"] for i in data["issues"]) == 3  # 기본 5편 > 이슈 3개
    assert run_mod.main(["--date", "2026-12-28", "--out-dir", str(tmp_path / "out"), "--no-llm"]) == 2
