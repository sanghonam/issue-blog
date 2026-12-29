"""정답 사진 목록(gold/*.json)과 검수 결과({issue}_photos.json)를 비교해 정확도를 센다.

정답은 sha256으로 사진을 찾는다(후보 번호는 실행마다 바뀔 수 있음).
같은 원본 중복으로 빠진 사진은 놓친 것으로 세지 않는다(중복 묶기는 의도된 탈락).

    python stages/stage06_images/gold_eval.py --gold stages/stage06_images/gold/2026-12-29.json --images out/2026-12-29/images
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

DUP_MARK = "같은 원본 사진"


def compare(gold_rows: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    by_sha = {c.get("sha256"): c for c in candidates}
    wrong_pass, missed, dup = [], [], 0
    tp = 0
    for g in gold_rows:
        c = by_sha.get(g["sha256"])
        if c is None or g["use"] == "자료":  # 자료 사진은 사진이 부족할 때만 → 세지 않음
            continue
        rv = c.get("review") or {}
        passed = rv.get("grade") == "P"
        if passed and g["use"]:
            tp += 1
        elif passed and not g["use"]:
            wrong_pass.append({"n": c["n"], "gold": g["why"], "reason": (rv.get("reasons") or [""])[-1]})
        elif g["use"] and any(DUP_MARK in r for r in rv.get("reasons") or []):
            dup += 1
        elif g["use"]:
            missed.append({"n": c["n"], "gold": g["why"], "reason": (rv.get("reasons") or [""])[-1]})
    usable = tp + len(missed)
    return {"passed_ok": tp, "wrong_pass": wrong_pass, "missed": missed, "dup_dropped": dup,
            "precision": round(tp / (tp + len(wrong_pass)), 3) if tp + len(wrong_pass) else None,
            "recall": round(tp / usable, 3) if usable else None}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gold_eval", description="정답 사진 목록과 비교")
    ap.add_argument("--gold", required=True)
    ap.add_argument("--images", required=True, help="{issue}_photos.json이 있는 폴더")
    args = ap.parse_args(argv)
    gold = json.loads(Path(args.gold).read_text(encoding="utf-8"))
    for iid, rows in gold["issues"].items():
        path = Path(args.images) / f"{iid}_photos.json"
        if not path.is_file():
            print(f"{iid}: 결과 없음")
            continue
        r = compare(rows, json.loads(path.read_text(encoding="utf-8"))["candidates"])
        print(f"{iid}: 맞게 통과 {r['passed_ok']} · 잘못 통과 {len(r['wrong_pass'])} · 놓침 {len(r['missed'])} "
              f"(중복으로 뺀 것 {r['dup_dropped']}) — 정밀도 {r['precision']} 재현율 {r['recall']}")
        for x in r["wrong_pass"]:
            print(f"   잘못 통과 {x['n']}번: 정답 '{x['gold']}' / 검수 '{x['reason'][:60]}'")
        for x in r["missed"]:
            print(f"   놓침 {x['n']}번: 정답 '{x['gold']}' / 검수 '{x['reason'][:60]}'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
