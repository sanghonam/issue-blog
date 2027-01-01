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
import hashlib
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
from common.topic import cache_rel, current_topic, out_rel  # noqa: E402,F401  주제별 위치 (DESIGN §9.7)

SCRIPT = ROOT / "ego" / "google_images.mjs"
MAX_QUERIES = 7
SITE_QUERIES = ("youtube.com", "instagram.com")  # 1회차에 site: 검색 추가
PER_QUERY = 4  # 쿼리당 출처 페이지 수
PAGE_CANDIDATES = 8  # 페이지에서 받아 올 사진 수 (이 중 구글 썸네일과 닮은 1장만 남김)
MATCH_MAX = 12
DUP_MAX = 6  # 이 거리 이하면 같은 사진으로 본다  # dHash 64비트 거리 — 이보다 멀면 구글이 보여 준 사진이 아님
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
    # 프로그램 포스터 검색어는 두지 않는다 (사용자 결정 2026-12-29: 포스터는 불필요, 프로그램 속 주인공 장면만)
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


def program_label(issue: dict[str, Any]) -> str:
    """제목 따옴표 안의 프로그램 표기('저스트 메이크업2')를 우선, 없으면 works 첫 번째."""
    works = issue.get("works") or []
    for quoted in re.findall(r"[‘'\"“]([^’'\"”]+)[’'\"”]", issue.get("title") or ""):
        if any(norm_name(w) in norm_name(quoted) for w in works):
            return quoted.strip()
    return works[0] if works else ""


def issue_queries(issue: dict[str, Any], round_no: int) -> list[dict[str, Any]]:
    """이슈 재료로 검색어 (초안 없이, 2026-12-29 이미지 먼저 방식). 회차가 오를수록 넓게.

    1회차: {주인공} {프로그램} + 핵심 포인트마다 키워드 2개
    2회차: 함께 나온 인물, 요약 문장의 다른 키워드 조합
    3회차: {주인공} {프로그램} 방송·출연·장면, {주인공} {사건 키워드}
    """
    person = (issue.get("headline_people") or issue.get("people") or [""])[0]
    prog = program_label(issue)
    base = " ".join(x for x in [person, prog] if x)
    skip = {norm_name(person), *(norm_name(w) for w in issue.get("works") or []), norm_name(prog)}

    def words(text: str) -> list[str]:
        return [w for w in clean_note(text) if norm_name(w) not in skip and not any(norm_name(w) in s for s in skip if s)]

    qs: list[dict[str, Any]] = []
    if round_no == 1:
        qs.append({"slot": 0, "q": base, "note": f"{person}이(가) 잘 보이는 '{prog}' 장면"})
        # 사이트를 좁힌 검색 (사용자 결정 2026-12-29: 인스타·유튜브. 네이버 연예 뉴스·쿠팡 뉴스룸은 쓰지 않음)
        for site in SITE_QUERIES:
            qs.append({"slot": f"site:{site}", "q": f"site:{site} {base}", "note": f"{person}이(가) 나온 '{prog}' 장면"})
        for k, kp in enumerate(issue.get("key_points") or [], start=1):
            w = words(kp)
            if w:
                qs.append({"slot": k, "q": " ".join([base, *w[:2]]), "note": kp})
    elif round_no == 2:
        for other in (issue.get("headline_people") or [])[1:3]:
            qs.append({"slot": "r2", "q": f"{base} {other}", "note": f"{person}와(과) {other}가 함께 나온 장면"})
        for clause in re.split(r"[.,]|(?<=다)\s", issue.get("summary") or ""):
            w = words(clause)
            if len(w) >= 2:
                qs.append({"slot": "r2", "q": " ".join([base, *w[:3]]), "note": clause.strip()})
    else:
        for tail in ["방송 장면", "출연", "방송 캡처"]:
            qs.append({"slot": "r3", "q": f"{base} {tail}", "note": f"'{prog}'에 나온 {person}"})
        w = words(issue.get("title") or "")
        if w:
            qs.append({"slot": "r3", "q": " ".join([person, *w[:2]]), "note": issue.get("title")})
    out, seen = [], set()
    for q in qs:
        key = norm_name(q["q"])
        if key not in seen:
            seen.add(key)
            out.append(q)
    return out[:MAX_QUERIES]


def dhash(path: str, size: int = 8) -> int | None:
    """차이 해시(64비트). 크기·압축이 달라도 같은 사진이면 거리가 가깝다."""
    try:
        from PIL import Image

        with Image.open(path) as im:
            g = im.convert("L").resize((size + 1, size), Image.LANCZOS)
            px = list(g.get_flattened_data() if hasattr(g, "get_flattened_data") else g.getdata())
    except Exception:  # noqa: BLE001
        return None
    bits = 0
    for r in range(size):
        for c in range(size):
            bits = (bits << 1) | (px[r * (size + 1) + c] > px[r * (size + 1) + c + 1])
    return bits


def best_match(thumb: str | None, images: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, int | None]:
    """구글 썸네일과 가장 닮은 사진. 썸네일이 없으면 첫 사진(og:image), 너무 다르면 None."""
    if not images:
        return None, None
    th = dhash(thumb) if thumb else None
    if th is None:  # 구글 썸네일이 없으면 어느 사진인지 확인할 수 없다 → 버림 (사용자 결정 2026-12-29)
        return None, None
    scored = [(bin(th ^ h).count("1"), im) for im in images if (h := dhash(im["file"])) is not None]
    if not scored:
        return None, None
    dist, im = min(scored, key=lambda x: x[0])
    return (im, dist) if dist <= MATCH_MAX else (None, dist)


def run_script(plan_path: Path) -> tuple[int, str]:
    script = f"const PLAN = {json.dumps(Path(plan_path).resolve().as_posix())};\n" + SCRIPT.read_text(encoding="utf-8")
    proc = subprocess.run(["ego-browser", "nodejs"], input=script.encode("utf-8"), capture_output=True, timeout=1800)
    return proc.returncode, (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")


_SURROGATE = re.compile(r"[\ud800-\udfff]")


def clean_text(text: Any) -> str:
    """브라우저에서 글자 수로 자른 설명에 남은 반쪽 이모지 제거 (2026-12-29: 인스타 설명 때문에 결과 저장이 멈췄다)."""
    return _SURROGATE.sub("", text) if isinstance(text, str) else ""


def register(results: dict[str, Any], issue: dict[str, Any], store: ImageStore, keep_dir: Path) -> list[dict[str, Any]]:
    import shutil

    from stages.stage06_images.run import image_size

    cands = []
    hashes: list[int] = []
    keep_dir.mkdir(parents=True, exist_ok=True)
    for q in results.get("queries") or []:
        for p in q.get("pages") or []:
            if q["slot"] == "article":  # 원문 기사 사진: 이슈를 가져온 기사 자체라 전부 후보
                picked = [(im, None) for im in p.get("images") or []]
            elif p.get("direct"):  # 구글 미리보기 창의 원본 = 검색 결과에 보인 바로 그 사진 (2026-12-29)
                picked = [(im, None) for im in (p.get("images") or [])[:1]]
            else:
                im, dist = best_match(p.get("thumb"), p.get("images") or [])
                picked = [] if im is None else [(im, dist)]
            for im, dist in picked:
                h = dhash(im["file"])
                if h is not None and any(bin(h ^ o).count("1") <= DUP_MAX for o in hashes):
                    continue  # 거의 같은 사진(원문 기사 사진과 같은 구글 결과 등)은 한 번만 (REVIEW_RULES I-3)
                # 보관 파일명: 이슈 + 내용 해시 (2026-12-29). 이름이 같으면 내용도 같다.
                #  예전: 이슈·회차 폴더·원래 이름 → 같은 날짜를 다시 추출하면 i04_r1_g_035.jpg가 다른 사진으로 덮여
                #  이미 쓴 초안의 사진이 바뀌었다(검수한 사진과 실제 파일이 달라짐)
                src_path = Path(im["file"])
                digest = hashlib.sha256(src_path.read_bytes()).hexdigest()[:16]
                kept = keep_dir / f"{issue.get('id') or 'x'}_{digest}{src_path.suffix or '.jpg'}"
                if not kept.exists():
                    shutil.copyfile(im["file"], kept)
                im = dict(im, file=str(kept).replace("\\", "/"), match_dist=dist)
                w, ht = image_size(im["file"])
                if not w or w < 400:
                    continue
                if h is not None:
                    hashes.append(h)
                row, _ = store.add_candidate({
                    "file": im["file"], "source_url": im.get("src"), "post_url": p["page_url"], "platform": "web",
                    "handle": p["site"], "official": False, "subjects": list(issue.get("headline_people") or [])[:2],
                    "program": (issue.get("works") or [None])[0], "credit": im.get("credit") or f"사진={p['site']}", "width": w, "height": ht,
                })
                if any(c["sha256"] == row["sha256"] for c in cands):
                    continue
                cands.append({"n": len(cands) + 1, "sha256": row["sha256"], "file": row["file"], "slot": q["slot"],
                              "match_dist": im.get("match_dist"), "caption": clean_text(im.get("caption")),
                              "query": q["q"], "note": q.get("note") or "", "site": p["site"], "page_url": p["page_url"], "page_title": clean_text(p.get("title")),
                              "source_url": im.get("src"),  # 다른 기사 썸네일 거르기용 (review.other_post_thumb)
                              "width": w, "height": ht, "origin": "article" if q["slot"] == "article" else "google"})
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
        rv = c.get("review")
        grade = None if rv is None else rv.get("grade") or ("P" if rv.get("pass") else "F")
        mark = {None: "", "P": "O ", "W": "? ", "F": "X "}[grade]
        color = {None: "black", "P": "black", "W": "darkorange", "F": "red"}[grade]
        draw.text((x + 6, y + cell), f"{mark}{c['n']}. {c['site'][:22]} · {c['width']}x{c['height']}", fill=color, font=font)
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, quality=85)
    return path


def main(argv: list[str] | None = None, *, script_fn: Callable[[Path], tuple[int, str]] | None = None,
         article_fn: Callable[[dict[str, Any], Path], list[dict[str, Any]]] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="stage06_search", description="초안 키워드로 구글 이미지 검색")
    ap.add_argument("--date", default="today")
    ap.add_argument("--only", action="append", required=True, help="이슈 id (여러 번 가능)")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--images-dir", default=None)
    args = ap.parse_args(argv)
    date_iso = resolve_date(args.date).iso_date
    # 절대 경로로 고정: ego-browser nodejs는 다른 폴더에서 돌아서 상대 경로면 파일을 못 찾는다 (2027-01-01 사용자 "절대경로 사용하도록 고정해라")
    out_dir = ((Path(args.out_dir) if args.out_dir else ROOT / out_rel(current_topic())) / date_iso).resolve()
    try:
        issues = {i["id"]: i for i in json.loads((out_dir / "issues.json").read_text(encoding="utf-8"))["issues"]}
    except (OSError, ValueError, KeyError):
        print(f"입력 없음: {out_dir / 'issues.json'}", file=sys.stderr)
        return 2
    store = ImageStore(Path(args.images_dir).resolve()) if args.images_dir else ImageStore()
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
        scratch = work / f"{iid}_work"  # 썸네일·페이지 사진 전부 (비교용, out/ 아래라 커밋 안 됨)
        if scratch.exists():
            import shutil

            shutil.rmtree(scratch)
        plan = {"space": f"issue-blog 이미지 검색 {date_iso} {iid}", "out_dir": str(scratch).replace("\\", "/"),
                "results": str(work / f"{iid}_search_raw.json").replace("\\", "/"), "delay_ms": 1500,
                "per_query": PER_QUERY, "per_page": PAGE_CANDIDATES, "queries": queries}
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
        # 원문 기사 사진을 맨 앞에 (사용자 결정 2026-12-29: 원문 기사 사진 + 구글 이미지 검색 둘 다)
        if article_fn is None:
            from stages.stage06_images import article_photos as ap_

            html_fn = ap_.default_html(ROOT / cache_rel(current_topic()) / "news" / date_iso)
            article_fn = lambda issue, wd: ap_.collect(issue, wd, html_fn)  # noqa: E731
        scratch.mkdir(parents=True, exist_ok=True)
        art = article_fn(issues[iid], scratch)
        print(f"{iid}: 원문 기사 사진 {sum(len(p['images']) for p in art)}장")
        raw["queries"] = [{"slot": "article", "q": "원문 기사", "pages": art, "error": None}] + list(raw.get("queries") or [])
        cands = register(raw, issues[iid], store, store.dir / "files" / date_iso)
        write_json(work / f"{iid}_search.json", {"date": date_iso, "issue_id": iid, "queries": queries, "candidates": cands})
        sheet = contact_sheet(cands, work / f"{iid}_sheet.jpg")
        print(f"{iid}: 후보 {len(cands)}장 → {sheet}")
    return code


if __name__ == "__main__":
    sys.exit(main())

