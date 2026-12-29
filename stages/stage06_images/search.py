# -*- coding: utf-8 -*-
"""Stage 06 — 블로그 초안 키워드로 구글 이미지 검색 → 후보 저장 (단순 방식).

2026-12-29 사용자 결정: 공식 계정 게시물에서 찾는 방식(run.py)은 방송 장면이 거의 안 나와서,
초안의 제목·이미지 자리 메모를 검색어로 구글 이미지 검색 → 출처 페이지의 사진을 후보로 모은다.

사용법:
    python stages/stage06_images/search.py --date 2026-12-29 --only i04

출력: data/images/files/ (사진), data/images/index.jsonl (후보 등록),
      out/{date}/images/{issue_id}_search.json · {issue_id}_sheet.jpg (번호 붙인 한 장 보기)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import resolve_date  # noqa: E402
from common.jsonl import write_json  # noqa: E402
from stages.stage06_images.store import ImageStore, norm_name  # noqa: E402

SCRIPT = ROOT / "ego" / "google_images.mjs"
MAX_QUERIES = 6
PER_QUERY = 4  # 쿼리당 출처 페이지 수
PER_PAGE = 2   # 페이지당 사진 수
# 이미지 메모에서 검색어로 쓸모없는 말
STOP = {"장면", "모습", "클로즈업", "이미지", "사진", "공식", "스틸", "대표", "정사각형", "포스터", "출처", "표기", "공개분", "내",
        "함께", "선", "한", "채", "속", "이야기하는", "전하다", "보이는", "비춘", "마주한", "준비한"}


PARTICLE = re.compile(r"(였던|이었던|에게|에서|으로|이의|의|을|를|이|가|은|는|와|과|로|도)$")


def clean_note(note: str) -> list[str]:
    note = re.sub(r"\([^)]*\)", " ", note or "")
    note = re.sub(r"[—·,'\"‘’“”]", " ", note)
    out = []
    for w in note.split():
        w = PARTICLE.sub("", w)  # 조사·어미 떼기: 임윤아가→임윤아, 티슈를→티슈, 진행자였던→진행자
        if w not in STOP and len(w) >= 2 and not re.fullmatch(r"시즌\d+", w):
            out.append(w)
    return out


def build_queries(draft: dict[str, Any], issue: dict[str, Any]) -> list[dict[str, Any]]:
    person = (issue.get("headline_people") or issue.get("people") or [""])[0]
    program = next((w for w in issue.get("works") or [] if norm_name(w) in norm_name(draft.get("title", ""))),
                   (issue.get("works") or [None])[0])
    label = draft.get("label") or ""
    m = re.search(r"([^:]+?)\s*:", label)  # 머리 인용구 '저스트 메이크업 시즌2 : 이효리 편' → 프로그램 표기
    program_label = (m.group(1).strip() if m else program) or ""
    base = " ".join(x for x in [person, program_label] if x)
    queries = [{"slot": 0, "q": base}]
    slots = [b for b in draft.get("blocks") or [] if b.get("type") == "image_slot"]
    for k, b in enumerate(slots[1:], start=1):
        words = clean_note(b.get("note", ""))
        words = [w for w in words if norm_name(w) not in (norm_name(person), norm_name(program or ""))]
        if not words:
            continue
        queries.append({"slot": k, "q": " ".join([base, *words[:2]])})
    out, seen = [], set()
    for q in queries:
        key = norm_name(q["q"])
        if key not in seen:
            seen.add(key)
            out.append(q)
    return out[:MAX_QUERIES]


def run_script(plan_path: Path) -> tuple[int, str]:
    script = f"const PLAN = {json.dumps(str(plan_path).replace(chr(92), '/'))};\n" + SCRIPT.read_text(encoding="utf-8")
    proc = subprocess.run(["ego-browser", "nodejs"], input=script.encode("utf-8"), capture_output=True, timeout=1800)
    return proc.returncode, (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")


def register(results: dict[str, Any], issue: dict[str, Any], store: ImageStore) -> list[dict[str, Any]]:
    from stages.stage06_images.run import image_size

    cands = []
    for q in results.get("queries") or []:
        for p in q.get("pages") or []:
            for im in p.get("images") or []:
                w, h = image_size(im["file"])
                if not w or w < 400:
                    continue
                row, _ = store.add_candidate({
                    "file": im["file"], "source_url": im.get("src"), "post_url": p["page_url"], "platform": "web",
                    "handle": p["site"], "official": False, "subjects": list(issue.get("headline_people") or [])[:2],
                    "program": (issue.get("works") or [None])[0], "credit": f"사진={p['site']}", "width": w, "height": h,
                })
                if any(c["sha256"] == row["sha256"] for c in cands):
                    continue
                cands.append({"n": len(cands) + 1, "sha256": row["sha256"], "file": row["file"], "slot": q["slot"],
                              "query": q["q"], "site": p["site"], "page_url": p["page_url"], "page_title": p.get("title"),
                              "width": w, "height": h})
    return cands


def contact_sheet(cands: list[dict[str, Any]], path: Path, cell: int = 300, cols: int = 5) -> Path | None:
    if not cands:
        return None
    from PIL import Image, ImageDraw, ImageFont

    rows = (len(cands) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 40)), "white")
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 15)
    except OSError:
        font = ImageFont.load_default()
    draw = ImageDraw.Draw(sheet)
    for k, c in enumerate(cands):
        x, y = (k % cols) * cell, (k // cols) * (cell + 40)
        try:
            with Image.open(c["file"]) as im:
                im = im.convert("RGB")
                im.thumbnail((cell - 10, cell - 10))
                sheet.paste(im, (x + (cell - im.width) // 2, y + 5 + (cell - 10 - im.height) // 2))
        except OSError:
            pass
        draw.text((x + 6, y + cell), f"{c['n']}. {c['site'][:22]} · {c['width']}x{c['height']}", fill="black", font=font)
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, quality=85)
    return path


def main(argv: list[str] | None = None, *, script_fn: Callable[[Path], tuple[int, str]] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="stage06_search", description="초안 키워드로 구글 이미지 검색")
    ap.add_argument("--date", default="today")
    ap.add_argument("--only", action="append", required=True, help="이슈 id (여러 번 가능)")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--images-dir", default=None)
    args = ap.parse_args(argv)
    date_iso = resolve_date(args.date).iso_date
    out_dir = (Path(args.out_dir) if args.out_dir else ROOT / "out") / date_iso
    try:
        issues = {i["id"]: i for i in json.loads((out_dir / "issues.json").read_text(encoding="utf-8"))["issues"]}
    except (OSError, ValueError, KeyError):
        print(f"입력 없음: {out_dir / 'issues.json'}", file=sys.stderr)
        return 2
    store = ImageStore(args.images_dir) if args.images_dir else ImageStore()
    code = 0
    for iid in args.only:
        drafts = sorted((out_dir / "drafts").glob(f"*_{iid}.json"))
        if iid not in issues or not drafts:
            print(f"{iid}: 이슈 또는 초안 없음 (Stage 5 먼저)", file=sys.stderr)
            code = 2
            continue
        draft = json.loads(drafts[0].read_text(encoding="utf-8"))
        queries = build_queries(draft, issues[iid])
        work = out_dir / "images"
        plan = {"space": f"issue-blog 이미지 검색 {date_iso} {iid}", "out_dir": str(store.dir / "files" / date_iso).replace("\\", "/"),
                "results": str(work / f"{iid}_search_raw.json").replace("\\", "/"), "delay_ms": 1500,
                "per_query": PER_QUERY, "per_page": PER_PAGE, "queries": queries}
        write_json(work / f"{iid}_plan.json", plan)
        print(f"{iid}: 검색어 {len(queries)}개 — " + " / ".join(q["q"] for q in queries))
        rc, log = (script_fn or run_script)(work / f"{iid}_plan.json")
        print(log.strip()[-1200:])
        try:
            raw = json.loads(Path(plan["results"]).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"{iid}: 검색 결과 없음 (종료 코드 {rc})", file=sys.stderr)
            code = 2
            continue
        cands = register(raw, issues[iid], store)
        write_json(work / f"{iid}_search.json", {"date": date_iso, "issue_id": iid, "queries": queries, "candidates": cands})
        sheet = contact_sheet(cands, work / f"{iid}_sheet.jpg")
        print(f"{iid}: 후보 {len(cands)}장 → {sheet}")
    return code


if __name__ == "__main__":
    sys.exit(main())
