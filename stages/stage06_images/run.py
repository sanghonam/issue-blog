# -*- coding: utf-8 -*-
"""Stage 06 이미지 후보 수집 실행 (Step 3).

사용법:
    python stages/stage06_images/run.py --date 2026-12-29 --only i04

흐름: image_queries.json(Step 2) + official_accounts.yaml → 수집 계획(plan.json)
      → ego-browser로 공식 계정 게시물 열람·이미지 저장(ego/collect_images.mjs)
      → data/images/index.jsonl 후보 등록 → out/{date}/image_candidates.json·.md (사람이 고름)

종료 코드: 0 = 완료, 3 = 인스타그램 로그인 필요(브라우저에서 사용자가 로그인 후 다시 실행), 2 = 입력 없음·오류
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import resolve_date  # noqa: E402
from common.jsonl import write_json  # noqa: E402
from stages.stage06_images.store import Accounts, ImageStore, load_accounts, norm_name  # noqa: E402
from common.topic import current_topic, out_rel  # noqa: E402,F401  주제별 위치 (DESIGN §9.7)

COLLECTOR = ROOT / "ego" / "collect_images.mjs"
SINCE_DAYS = 7  # 이슈 시작 시각 기준 며칠 전 게시물까지
MAX_SCAN = 12
MAX_SCAN_PROGRAM = 30  # 방송사·OTT 계정은 여러 프로그램 게시물이 섞여 더 많이 본다
MAX_KEEP = 4


def issue_since(issue: dict[str, Any] | None) -> str | None:
    tr = (issue or {}).get("time_range") or []
    if not tr or not tr[0]:
        return None
    try:
        start = datetime.fromisoformat(str(tr[0]))
    except ValueError:
        return None
    return (start - timedelta(days=SINCE_DAYS)).isoformat()


def target_keywords(target: dict[str, Any], entry: dict[str, Any], accounts: Accounts) -> list[str]:
    """게시물 캡션에서 찾을 말. 인물 계정 → 이슈 프로그램명(+별칭), 프로그램 계정 → 프로그램명(+별칭)·이슈 인물명(+별칭)."""
    others = [t for t in entry["targets"] if t["name"] != target["name"]]
    if target["type"] == "program":
        names = [target["name"]] + [t["name"] for t in others if t["type"] in ("person", "group")]
    else:
        names = [t["name"] for t in others if t["type"] == "program"]
    out: list[str] = []
    for n in names:
        acc = accounts.get(n)
        out += [n, *((acc or {}).get("aliases") or [])]
    return list(dict.fromkeys(x for x in out if len(norm_name(x)) >= 2))


def google_query(handle: str, target: dict[str, Any], entry: dict[str, Any]) -> str:
    """이 계정에서 이슈 게시물을 찾는 Google 검색어. 예: site:instagram.com/coupangplay 저스트 메이크업 이효리"""
    people = [t["name"] for t in entry["targets"] if t["type"] in ("person", "group") and t["name"] != target["name"]]
    program = next((t["name"] for t in entry["targets"] if t["type"] == "program"), None)
    words = ([program] if program and program != target["name"] else []) + people[:1]
    if target["type"] == "program":
        words = [target["name"], *people[:1]]
    return " ".join([f"site:instagram.com/{handle}", *words])


def build_plan(entries: list[dict[str, Any]], issues_by_id: dict[str, dict[str, Any]], accounts: Accounts,
               out_dir: Path, results: Path, space: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    targets, missing = [], []
    for e in entries:
        for t in e["targets"]:
            handles = [a["handle"] for a in t["accounts"] if a["platform"] == "instagram"]
            if not handles:
                missing.append({"issue_id": e["issue_id"], "name": t["name"], "type": t["type"],
                                "find": next((q["url"] for q in t["queries"] if q["kind"] == "find_account"), None)})
                continue
            for h in handles:
                targets.append({"issue_id": e["issue_id"], "name": t["name"], "type": t["type"], "platform": "instagram",
                                "handle": h, "keywords": target_keywords(t, e, accounts),
                                "since": issue_since(issues_by_id.get(e["issue_id"])), "max_scan": MAX_SCAN_PROGRAM if t["type"] == "program" else MAX_SCAN,
                                "max_keep": MAX_KEEP, "recent_fallback": t["type"] == "person",
                                "google_query": google_query(h, t, e)})
    plan = {"space": space, "out_dir": str(out_dir).replace("\\", "/"), "results": str(results).replace("\\", "/"),
            "delay_ms": 2500, "targets": targets}
    return plan, missing


def run_collector(plan_path: Path) -> tuple[int, str]:
    script = f"const PLAN = {json.dumps(Path(plan_path).resolve().as_posix())};\n" + COLLECTOR.read_text(encoding="utf-8")
    proc = subprocess.run(["ego-browser", "nodejs"], input=script.encode("utf-8"), capture_output=True, timeout=1800)
    out = (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")
    return proc.returncode, out


def image_size(path: str) -> tuple[int | None, int | None]:
    try:
        from PIL import Image

        with Image.open(path) as im:
            return im.width, im.height
    except Exception:  # noqa: BLE001 — 크기를 못 읽어도 후보는 남긴다
        return None, None


def register(results: dict[str, Any], entries: list[dict[str, Any]], store: ImageStore) -> list[dict[str, Any]]:
    """수집 결과 → 이미지 이력 후보 등록 → 이슈별 후보 목록."""
    by_issue: dict[str, dict[str, Any]] = {e["issue_id"]: {"issue_id": e["issue_id"], "title": e["title"], "candidates": [],
                                                           "errors": []} for e in entries}
    names_by_issue = {e["issue_id"]: [t["name"] for t in e["targets"]] for e in entries}
    programs_by_issue = {e["issue_id"]: next((t["name"] for t in e["targets"] if t["type"] == "program"), None) for e in entries}
    for r in results.get("targets") or []:
        slot = by_issue.get(r["issue_id"])
        if slot is None:
            continue
        if r.get("error"):
            slot["errors"].append({"handle": r["handle"], "error": r["error"]})
        for p in r.get("posts") or []:
            cap = norm_name(p.get("caption"))
            subjects = [n for n in names_by_issue[r["issue_id"]] if norm_name(n) in cap] or [r["name"]]
            for im in p.get("images") or []:
                w, h = image_size(im["file"])
                row, new = store.add_candidate({
                    "file": im["file"], "source_url": im.get("src"), "post_url": p.get("post_url"), "platform": "instagram",
                    "handle": r["handle"], "official": True, "subjects": subjects, "program": programs_by_issue[r["issue_id"]],
                    "credit": f"사진=@{r['handle']} (인스타그램)", "width": w, "height": h,
                })
                slot["candidates"].append({"sha256": row["sha256"], "file": row["file"], "credit": row["credit"],
                                           "post_url": row["post_url"], "time": p.get("time"), "match": p.get("match"),
                                           "subjects": row["subjects"], "width": row["width"], "height": row["height"],
                                           "status": row["status"], "new": new})
    return list(by_issue.values())


def render_md(date_iso: str, issues: list[dict[str, Any]], missing: list[dict[str, Any]], base: Path) -> str:
    out = [f"# 이미지 후보 · {date_iso}", "", "> 공식 계정 게시물에서 모은 후보. 쓸 사진을 골라 알려주세요 (번호).", ""]
    for i in issues:
        out += [f"## {i['issue_id']} {i['title']}", ""]
        if not i["candidates"]:
            out += ["후보 없음", ""]
        for k, c in enumerate(i["candidates"], start=1):
            rel = Path(c["file"]).resolve()
            try:
                rel = rel.relative_to(base.resolve())
                link = rel.as_posix()
            except ValueError:
                link = rel.as_uri()
            tag = "이슈 게시물" if c["match"] else "최근 게시물"
            out += [f"{k}. {c['credit']} · {tag} · {(c['time'] or '')[:10]} · {c['width']}x{c['height']} · [게시물]({c['post_url']})",
                    f"   ![]({link})", ""]
        for e in i["errors"]:
            out.append(f"- 오류 @{e['handle']}: {e['error']}")
    if missing:
        out += ["## 계정 미등록 (검색으로 찾아 official_accounts.yaml에 추가)", ""]
        out += [f"- {m['issue_id']} {m['name']}({m['type']}): {m['find']}" for m in missing]
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None, *, collect_fn: Callable[[Path], tuple[int, str]] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="stage06_images", description="공식 계정 이미지 후보 수집")
    ap.add_argument("--date", default="today")
    ap.add_argument("--only", action="append", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--accounts", default=None)
    ap.add_argument("--images-dir", default=None)
    args = ap.parse_args(argv)
    date_iso = resolve_date(args.date).iso_date
    # 절대 경로로 고정: ego-browser nodejs는 다른 폴더에서 돌아서 상대 경로면 파일을 못 찾는다 (2027-01-01 사용자 "절대경로 사용하도록 고정해라")
    out_root = (Path(args.out_dir) if args.out_dir else ROOT / out_rel(current_topic())).resolve()
    out_dir = out_root / date_iso
    try:
        entries = json.loads((out_dir / "image_queries.json").read_text(encoding="utf-8"))["issues"]
        issues = json.loads((out_dir / "issues.json").read_text(encoding="utf-8")).get("issues") or []
    except (OSError, ValueError, KeyError):
        print(f"입력 없음: {out_dir}/image_queries.json (queries.py 먼저 실행)", file=sys.stderr)
        return 2
    if args.only:
        entries = [e for e in entries if e["issue_id"] in set(args.only)]
    store = ImageStore(Path(args.images_dir).resolve()) if args.images_dir else ImageStore()
    files_dir = store.dir / "files"
    work = out_dir / "image_collect"
    work.mkdir(parents=True, exist_ok=True)
    plan, missing = build_plan(entries, {i["id"]: i for i in issues}, load_accounts(args.accounts), files_dir,
                               work / "results.json", f"issue-blog 이미지 후보 {date_iso}")
    write_json(work / "plan.json", plan)
    print(f"수집 대상 계정 {len(plan['targets'])}개, 미등록 {len(missing)}개")
    results: dict[str, Any] = {"targets": []}
    code = 0
    if plan["targets"]:
        rc, log = (collect_fn or run_collector)(work / "plan.json")
        (work / "collect.log").write_text(log, encoding="utf-8")
        print(log.strip()[-1500:])
        try:
            results = json.loads((work / "results.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"수집 결과 없음 (ego-browser 종료 코드 {rc})", file=sys.stderr)
            return 2
        if "LOGIN_REQUIRED" in log:
            code = 3
    by_issue = register(results, entries, store)
    write_json(out_dir / "image_candidates.json", {"date": date_iso, "issues": by_issue, "missing_accounts": missing})
    (out_dir / "image_candidates.md").write_text(render_md(date_iso, by_issue, missing, out_dir), encoding="utf-8")
    total = sum(len(i["candidates"]) for i in by_issue)
    print(f"후보 {total}장 → {out_dir / 'image_candidates.md'}")
    if code == 3:
        print("인스타그램 로그인이 필요합니다. 브라우저에서 직접 로그인한 뒤 다시 실행하세요.", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
