# -*- coding: utf-8 -*-
"""Stage 06 Step 2 — 이슈별 이미지 검색어 만들기 (코드만, LLM 없음).

설계: docs/DESIGN.md §5 Stage 6 (2026-12-29 변경)

이슈 1개 → 찾을 대상(인물·그룹·프로그램) + 대상별 검색 URL
- 등록된 공식 계정이 있으면 계정 URL을 먼저 (검색 불필요)
- 없으면 공식 계정을 찾는 Google 검색 + site:instagram.com 검색
- 프로그램은 방송사·OTT 이름을 붙여 공식 채널·홍보 이미지 검색
- 위키미디어 공용 검색 (CC 라이선스, 보조)
- 이미 승인된 사진이 있으면 재사용 후보로 먼저 표시

사용법:
    python stages/stage06_images/queries.py --date 2026-12-29
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage06_images.store import Accounts, ImageStore, norm_name  # noqa: E402
from common.topic import cache_rel, current_topic, out_rel  # noqa: E402,F401  주제별 위치 (DESIGN §9.7)

MAX_PEOPLE = 2
MAX_PROGRAMS = 1
MAX_REUSE = 3
# 본문에서 찾아 프로그램 검색어에 붙일 방송사·OTT (긴 이름 먼저 맞춘다)
CHANNELS = ["쿠팡플레이", "넷플릭스", "디즈니+", "티빙", "웨이브", "SBS Plus", "KBS Joy", "JTBC", "tvN", "ENA", "MBN",
            "TV조선", "채널A", "Mnet", "E채널", "KBS2", "KBS", "MBC", "SBS"]
ACCOUNT_URL = {
    "instagram": "https://www.instagram.com/{}/",
    "x": "https://x.com/{}",
    "youtube": "https://www.youtube.com/@{}",
    "weverse": "https://weverse.io/{}",
}


def google(q: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(q)


def google_images(q: str) -> str:
    return "https://www.google.com/search?tbm=isch&q=" + quote_plus(q)


def wikimedia(q: str) -> str:
    return "https://commons.wikimedia.org/w/index.php?search=" + quote_plus(q) + "&title=Special:MediaSearch&type=image"


def issue_text(issue: dict[str, Any]) -> str:
    return " ".join([issue.get("title") or "", issue.get("summary") or "", *(issue.get("key_points") or [])])


def pick_people(issue: dict[str, Any]) -> list[str]:
    names = list(issue.get("headline_people") or []) or list(issue.get("people") or [])
    return list(dict.fromkeys(n for n in names if str(n).strip()))[:MAX_PEOPLE]


def pick_programs(issue: dict[str, Any]) -> list[str]:
    """이슈 제목·요약·핵심에 나오는 작품만 (재료에 덤으로 섞인 작품 제외). 없으면 첫 작품."""
    works = [w for w in issue.get("works") or [] if str(w).strip()]
    text = norm_name(issue_text(issue))
    hit = [w for w in works if norm_name(w) in text]
    return (hit or works[:1])[:MAX_PROGRAMS]


def find_channels(text: str) -> list[str]:
    found, rest = [], text or ""
    for ch in CHANNELS:  # 긴 이름 먼저: 'SBS Plus'를 잡으면 'SBS'는 다시 잡지 않음
        if ch in rest:
            found.append(ch)
            rest = rest.replace(ch, " ")
    order = {ch: (text or "").find(ch) for ch in found}
    return sorted(found, key=lambda c: order[c])


def channel_for(program: str, text: str, window: int = 12) -> str | None:
    """프로그램명 바로 앞(window자 안)에 붙은 방송사·OTT. 예: "쿠팡플레이 '저스트 메이크업'" → 쿠팡플레이.
    본문 아무 데나 나온 방송사는 다른 프로그램 얘기일 수 있어 쓰지 않는다."""
    text = text or ""
    start = text.find(program)
    while start >= 0:
        before = text[max(0, start - window):start]
        hits = find_channels(before)
        if hits:
            return max(hits, key=lambda c: before.rfind(c))  # 가장 가까운 것
        start = text.find(program, start + 1)
    return None


def account_links(acc: dict[str, Any] | None) -> list[dict[str, str]]:
    if not acc:
        return []
    out = []
    for p, tpl in ACCOUNT_URL.items():
        out += [{"platform": p, "handle": h, "url": tpl.format(h.lstrip("@"))} for h in acc.get(p) or []]
    out += [{"platform": "site", "handle": u, "url": u} for u in acc.get("site") or []]
    return out


def target_queries(name: str, kind: str, accounts: Accounts, *, channel: str | None = None,
                   context: str | None = None) -> dict[str, Any]:
    acc = accounts.get(name)
    links = account_links(acc)
    label = f"{name} {channel}" if channel else name
    q: list[dict[str, str]] = []
    if not links:  # 공식 계정을 아직 모름 → 계정부터 찾는다
        q.append({"kind": "find_account", "url": google(f"{label} 공식 인스타그램")})
    q.append({"kind": "instagram_posts", "url": google(f"site:instagram.com {name}" + (f" {context}" if context else ""))})
    if kind == "program":
        q.append({"kind": "promo_images", "url": google_images(f"{label} 공식 포스터 스틸")})
    q.append({"kind": "wikimedia", "url": wikimedia(name)})
    return {"name": name, "type": kind, "registered": bool(links), "accounts": links, "queries": q}


def build_issue_queries(issue: dict[str, Any], accounts: Accounts, store: ImageStore | None = None,
                        context_text: str = "") -> dict[str, Any]:
    people = pick_people(issue)
    programs = pick_programs(issue)
    full = issue_text(issue) + " " + (context_text or "")
    channel = next((c for c in (channel_for(w, full) for w in programs) if c), None)
    channels = [channel] if channel else []
    context = programs[0] if programs else None  # 인물 게시물 검색에 프로그램명을 붙여 이슈 사진에 가깝게
    targets = [target_queries(p, "person", accounts, context=context) for p in people]
    targets += [target_queries(g, "group", accounts) for g in (issue.get("groups") or [])[:1]]
    targets += [target_queries(w, "program", accounts, channel=channel) for w in programs]
    reuse = []
    if store is not None:
        seen = set()
        for t in targets:
            for r in store.approved_for(t["name"]):
                if r["sha256"] not in seen and len(reuse) < MAX_REUSE:
                    seen.add(r["sha256"])
                    reuse.append({"sha256": r["sha256"], "file": r.get("file"), "credit": r.get("credit"), "for": t["name"]})
    return {"issue_id": issue.get("id"), "post_order": issue.get("post_order"), "title": issue.get("title"),
            "tone": issue.get("tone"), "channels": channels, "targets": targets, "reuse": reuse}


def build_queries(issues: list[dict[str, Any]], accounts: Accounts, store: ImageStore | None = None,
                  context_by_issue: dict[str, str] | None = None) -> list[dict[str, Any]]:
    sel = sorted((i for i in issues if i.get("selected")), key=lambda i: i.get("post_order") or 0)
    ctx = context_by_issue or {}
    return [build_issue_queries(i, accounts, store, ctx.get(i.get("id"), "")) for i in sel]


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    import json

    from common.config import resolve_date
    from common.jsonl import read_jsonl, write_json
    from stages.stage05_render.material import build_material, index_by_url, source_text
    from stages.stage06_images.store import load_accounts

    ap = argparse.ArgumentParser(prog="stage06_queries", description="선별 이슈별 이미지 검색어")
    ap.add_argument("--date", default="today")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--accounts", default=None)
    ap.add_argument("--images-dir", default=None)
    args = ap.parse_args(argv)
    date_iso = resolve_date(args.date).iso_date
    out_dir = (Path(args.out_dir) if args.out_dir else ROOT / out_rel(current_topic())) / date_iso
    try:
        issues = json.loads((out_dir / "issues.json").read_text(encoding="utf-8")).get("issues") or []
    except (OSError, ValueError):
        print(f"입력 없음: {out_dir / 'issues.json'}", file=sys.stderr)
        return 2

    def rows(n: str) -> list[dict[str, Any]]:
        return read_jsonl(out_dir / n) if (out_dir / n).is_file() else []

    raws = index_by_url(rows("news.jsonl") + rows("posts.jsonl"))
    extracted = index_by_url(rows("extracted.jsonl"))
    ctx = {i["id"]: source_text(build_material(i, raws, extracted)) for i in issues if i.get("selected")}
    result = build_queries(issues, load_accounts(args.accounts), ImageStore(args.images_dir) if args.images_dir else ImageStore(),
                           ctx)
    write_json(out_dir / "image_queries.json", {"date": date_iso, "issues": result})
    for r in result:
        names = ", ".join(f"{t['name']}({t['type']}{'·등록' if t['registered'] else ''})" for t in r["targets"])
        print(f"  {r['issue_id']}: {names} 채널={r['channels'] or '-'} 재사용={len(r['reuse'])}")
    print(f"검색어 저장: {out_dir / 'image_queries.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
