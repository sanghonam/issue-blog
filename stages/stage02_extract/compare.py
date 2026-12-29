# -*- coding: utf-8 -*-
"""Stage 02 모델 비교 — 같은 날짜의 extracted.{model}.jsonl을 나란히 비교.

사용법:
    python stages/stage02_extract/compare.py --date 2026-12-29 --models claude-haiku-5-5 claude-opus-5-5

출력:
    out/{date}/compare_extract.json   모델별 비용·시간·분포 + 기준 모델(첫 번째) 대비 일치율
    out/{date}/compare_extract.md     사람이 읽는 요약 + 불일치 항목 표

정답 데이터가 없으므로 "일치율"은 품질이 아니라 두 모델이 같은 판단을 했는지를 본다.
불일치 항목을 사람이 읽고 어느 쪽이 맞는지 판단하는 데 쓴다.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import load_config, resolve_date  # noqa: E402
from common.jsonl import read_jsonl, write_json  # noqa: E402
from stages.stage02_extract.run import output_paths  # noqa: E402

SET_FIELDS = ["people", "groups", "works"]


def jaccard(a: list[str], b: list[str]) -> float:
    sa, sb = {x.lower() for x in a}, {x.lower() for x in b}
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / len(sa | sb)


def model_summary(records: list[dict[str, Any]], report: dict[str, Any] | None) -> dict[str, Any]:
    ok = [r for r in records if not r.get("extract_error")]
    n = len(ok) or 1
    report = report or {}
    return {
        "items": len(records),
        "ok": len(ok),
        "errors": len(records) - len(ok),
        "calls": report.get("calls"),
        "failed_calls": report.get("failed_calls"),
        "retried_items": report.get("retried_items"),
        "cost_usd": report.get("cost_usd"),
        "llm_sec": report.get("llm_sec"),
        "elapsed_sec": report.get("elapsed_sec"),
        "tokens": report.get("tokens"),
        "avg_people": round(sum(len(r["people"]) for r in ok) / n, 2),
        "avg_key_facts": round(sum(len(r["key_facts"]) for r in ok) / n, 2),
        "avg_summary_chars": round(sum(len(r["summary"]) for r in ok) / n, 1),
        "avg_importance": round(sum(r["importance"] for r in ok) / n, 2),
        "empty_people": sum(1 for r in ok if not r["people"]),
        "event_types": dict(Counter(r["event_type"] for r in ok).most_common()),
        "statuses": dict(Counter(r["status"] for r in ok).most_common()),
    }


def compare_pair(base: list[dict[str, Any]], other: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """기준 모델 대비 일치율과 불일치 항목 목록."""
    a = {r["id"]: r for r in base if not r.get("extract_error")}
    b = {r["id"]: r for r in other if not r.get("extract_error")}
    common = [i for i in a if i in b]
    n = len(common)
    if n == 0:
        return {"common": 0}, []

    stats: dict[str, Any] = {"common": n}
    stats["event_type_match"] = round(sum(a[i]["event_type"] == b[i]["event_type"] for i in common) / n, 3)
    stats["status_match"] = round(sum(a[i]["status"] == b[i]["status"] for i in common) / n, 3)
    stats["importance_exact"] = round(sum(a[i]["importance"] == b[i]["importance"] for i in common) / n, 3)
    stats["importance_within_1"] = round(sum(abs(a[i]["importance"] - b[i]["importance"]) <= 1 for i in common) / n, 3)
    stats["importance_mean_diff"] = round(sum(b[i]["importance"] - a[i]["importance"] for i in common) / n, 2)
    for f in SET_FIELDS:
        stats[f"{f}_jaccard"] = round(sum(jaccard(a[i][f], b[i][f]) for i in common) / n, 3)
        stats[f"{f}_exact"] = round(sum(jaccard(a[i][f], b[i][f]) == 1.0 for i in common) / n, 3)

    diffs: list[dict[str, Any]] = []
    for i in common:
        fields = []
        if a[i]["event_type"] != b[i]["event_type"]:
            fields.append("event_type")
        if a[i]["status"] != b[i]["status"]:
            fields.append("status")
        if abs(a[i]["importance"] - b[i]["importance"]) >= 2:
            fields.append("importance")
        for f in ("people", "groups"):
            if jaccard(a[i][f], b[i][f]) < 1.0:
                fields.append(f)
        if fields:
            diffs.append({"id": i, "title": a[i]["title"], "source_type": a[i]["source_type"], "fields": fields,
                          "base": {k: a[i][k] for k in ("people", "groups", "event_type", "status", "importance", "summary")},
                          "other": {k: b[i][k] for k in ("people", "groups", "event_type", "status", "importance", "summary")}})
    return stats, diffs


def _cell(v: Any) -> str:
    s = ", ".join(v) if isinstance(v, list) else str(v)
    return s.replace("|", "/").replace("\n", " ") or "-"


def render_md(date_iso: str, models: list[str], summaries: dict[str, Any], pairs: dict[str, Any]) -> str:
    lines = [f"# Stage 2 추출 모델 비교 — {date_iso}", ""]
    lines += ["## 모델별 요약", "", "| 항목 | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    rows = [("성공/전체", lambda s: f"{s['ok']}/{s['items']}"), ("호출 수", lambda s: s["calls"]),
            ("재시도 항목", lambda s: s["retried_items"]), ("비용(USD, CLI 표시값)", lambda s: s["cost_usd"]),
            ("LLM 시간(초)", lambda s: s["llm_sec"]), ("전체 시간(초)", lambda s: s["elapsed_sec"]),
            ("출력 토큰", lambda s: (s["tokens"] or {}).get("output")),
            ("평균 인물 수", lambda s: s["avg_people"]), ("인물 빈 항목", lambda s: s["empty_people"]),
            ("평균 key_facts", lambda s: s["avg_key_facts"]), ("평균 요약 길이", lambda s: s["avg_summary_chars"]),
            ("평균 importance", lambda s: s["avg_importance"])]
    for name, fn in rows:
        lines.append(f"| {name} | " + " | ".join(_cell(fn(summaries[m])) for m in models) + " |")
    lines.append("")
    lines += ["### event_type 분포", ""]
    for m in models:
        lines.append(f"- **{m}**: " + ", ".join(f"{k} {v}" for k, v in summaries[m]["event_types"].items()))
    lines.append("")

    for other, data in pairs.items():
        st = data["stats"]
        lines += [f"## {models[0]} 대비 {other} 일치율 (공통 {st.get('common', 0)}건)", ""]
        if st.get("common"):
            lines += ["| 지표 | 값 |", "|---|---|"]
            for k in ("event_type_match", "status_match", "importance_exact", "importance_within_1", "importance_mean_diff",
                      "people_jaccard", "people_exact", "groups_jaccard", "groups_exact", "works_jaccard"):
                lines.append(f"| {k} | {st[k]} |")
            lines.append("")
        diffs = data["diffs"]
        lines += [f"### 불일치 항목 {len(diffs)}건", "",
                  f"| 제목 | 다른 필드 | {models[0]} | {other} |", "|---|---|---|---|"]
        for d in diffs:
            def fmt(x: dict[str, Any]) -> str:
                return (f"{_cell(x['event_type'])}/{_cell(x['status'])}/중요도{x['importance']} · "
                        f"인물: {_cell(x['people'])} · 그룹: {_cell(x['groups'])} · {_cell(x['summary'])}")
            lines.append(f"| {_cell(d['title'][:45])} | {', '.join(d['fields'])} | {fmt(d['base'])} | {fmt(d['other'])} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="stage02_compare", description="Stage 2 추출 결과 모델 비교")
    parser.add_argument("--date", default="today")
    parser.add_argument("--models", nargs="+", required=True, help="비교할 모델 (첫 번째가 기준)")
    parser.add_argument("--sources", default=None)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args(argv)
    if len(args.models) < 2:
        print("모델을 두 개 이상 지정하세요", file=sys.stderr)
        return 2

    config = load_config(args.sources)
    date_iso = resolve_date(args.date).iso_date
    out_dir = (Path(args.out_dir) if args.out_dir else config.root / "out") / date_iso

    records: dict[str, list[dict[str, Any]]] = {}
    summaries: dict[str, Any] = {}
    for m in args.models:
        ext_path, rep_path = output_paths(out_dir, m, True)
        if not ext_path.is_file():
            print(f"결과 없음: {ext_path} (run.py --model {m} 먼저 실행)", file=sys.stderr)
            return 2
        records[m] = read_jsonl(ext_path)
        report = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.is_file() else None
        summaries[m] = model_summary(records[m], report)

    base = args.models[0]
    pairs: dict[str, Any] = {}
    for m in args.models[1:]:
        stats, diffs = compare_pair(records[base], records[m])
        pairs[m] = {"stats": stats, "diffs": diffs}

    write_json(out_dir / "compare_extract.json", {"date": date_iso, "models": args.models, "summaries": summaries,
                                                  "pairs": pairs})
    (out_dir / "compare_extract.md").write_text(render_md(date_iso, args.models, summaries, pairs), encoding="utf-8")
    print(f"비교 완료: {out_dir / 'compare_extract.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
