# -*- coding: utf-8 -*-
"""Stage 8 — 우리 패션 계정 3곳(publish_accounts.yaml의 패션 계정) 최근 글을 같은 지표로 잰다 (2026-12-31).

    python -X utf8 stages/stage08_homefeed/fashion_own.py   → data/fashion_search/own/
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from stages.stage08_homefeed.fashion_search import DATA, MOBILE_UA, fetch_blog, http_client  # noqa: E402

OWN_FASHION = {"9392a": "사복사복", "fit-duck": "핏덕", "tnsdlrla3927": "룩찾"}
OWN = DATA / "own"


def main() -> int:
    http = http_client(MOBILE_UA)
    rows = []
    try:
        for b, name in OWN_FASHION.items():
            f = DATA / "blogs" / f"{b}.json"
            if f.exists():
                f.unlink()  # 우리 블로그는 늘 새로 읽는다
            bj = fetch_blog(http, b) or {"posts": []}
            for p in (bj.get("posts") or [])[:15]:
                path = OWN / "html" / f"{b}_{p['log_no']}.html.gz"
                if not path.exists():
                    r = http.get_text(f"https://m.blog.naver.com/{b}/{p['log_no']}", headers={"Referer": "https://m.naver.com/"})
                    if not (r.ok and "se-main-container" in r.text):
                        continue
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with gzip.open(path, "wt", encoding="utf-8") as fh:
                        fh.write(r.text)
                rows.append({"blog_id": b, "log_no": p["log_no"], "title": p.get("title"), "like": p.get("like"),
                             "comment": p.get("comment"), "added_at": p.get("added_at"), "account": name})
    finally:
        http.close()
    write_json(OWN / "posts.json", rows)
    print(f"[own] 우리 글 {len(rows)}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
