# -*- coding: utf-8 -*-
"""홈판 반복 수집기 — 한 회차(round)에 홈피드 + 블로그 홈 주제별 보기 + 새 글 본문·블로그 정보를 모은다.

사용:
  python stages/stage08_homefeed/collect.py                       # 한 회차
  python stages/stage08_homefeed/collect.py --loop 12 --interval 60   # 60분 간격 12회차
  python stages/stage08_homefeed/collect.py --sessions 1 --section-pages 2 --no-login   # 스모크

저장(data/homefeed/, 커밋 안 함):
  rounds/{round_id}/cards.jsonl     홈피드 카드(비로그인 anon / 로그인 login)
  rounds/{round_id}/section.jsonl   주제별 보기·TOP 글
  rounds/{round_id}/report.json     회차 결과(소스별 ok/error, 개수)
  raw/feed/{round_id}_{source}{n}.json.gz   홈피드 원본 응답
  html/{blogId}_{logNo}.html.gz     글 HTML (한 번만 받음)
  blogs/{blogId}_{YYYYMMDD}.json    블로그 정보 + 최근 글 30개(공감·댓글·시각) — 하루 1번

원칙: 공개 페이지만, 같은 호스트 요청 간격 1.5초 이상, 실패는 소스 단위로 격리, 이미지 파일은 받지 않는다.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.http_client import HttpClient  # noqa: E402
from common.jsonl import write_json, write_jsonl  # noqa: E402
from stages.stage08_homefeed import feed  # noqa: E402

DEFAULT_DATA = ROOT / "data" / "homefeed"
MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
HOST_INTERVAL = {"m.naver.com": 1.5, "section.blog.naver.com": 1.5, "m.blog.naver.com": 1.5}
SECTION_DIRS = [12, 10, 9]           # 스타·연예인, 방송, 드라마
OWN_BLOGS = ["happy-style", "matguide"]   # 비교군(내 블로그)
EGO_SPACE = "homefeed snapshot"
MAX_FEED_PAGES = 15                   # 한 세션 최대 쪽수(보통 10쪽에서 끝남)


def now_iso() -> str:
    return datetime.now(feed.KST).isoformat(timespec="seconds")


def write_gz(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    os.close(fd)
    try:
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_gz(path: Path) -> str:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return f.read()


class Collector:
    def __init__(self, data_dir: Path, http: HttpClient, *, ego_runner: Callable[[Path, int], dict] | None = None,
                 log: Callable[[str], None] = print) -> None:
        self.data = Path(data_dir)
        self.http = http
        self.ego_runner = ego_runner
        self.log = log

    # ------------------------------------------------------------ 홈피드
    def anon_session(self) -> list[dict[str, Any]]:
        """비로그인 홈피드 한 세션의 원본 쪽 목록. 실패하면 받은 데까지."""
        pages: list[dict[str, Any]] = []
        params: dict[str, Any] | None = feed.first_page_params()
        while params is not None and len(pages) < MAX_FEED_PAGES:
            r = self.http.get_text(feed.page_url(params), headers={"Referer": "https://m.naver.com/"})
            if not r.ok:
                raise RuntimeError(f"홈피드 {len(pages) + 1}쪽 실패: {r.error}")
            pj = json.loads(r.text)
            pages.append(pj)
            params = feed.next_params(pj)
        return pages

    # ------------------------------------------------------------ 주제별 보기
    def section(self, collected_at: str, pages: int) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        hdr = {"Referer": "https://section.blog.naver.com/ThemePost.naver"}
        for seq in SECTION_DIRS:
            r = self.http.get_text(f"{feed.SECTION_TOP_URL}?directorySeq={seq}", headers=hdr)
            if r.ok:
                rows += feed.parse_section_list(r.text, directory_seq=seq, collected_at=collected_at, page_no=1, top=True)
            for p in range(1, pages + 1):
                r = self.http.get_text(f"{feed.SECTION_URL}?directorySeq={seq}&pageNo={p}", headers=hdr)
                if not r.ok:
                    raise RuntimeError(f"주제별 보기 {seq}/{p} 실패: {r.error}")
                got = feed.parse_section_list(r.text, directory_seq=seq, collected_at=collected_at, page_no=p)
                rows += got
                if not got:
                    break
        return rows

    # ------------------------------------------------------------ 글·블로그
    def html_path(self, blog_id: str, log_no: int) -> Path:
        return self.data / "html" / f"{blog_id}_{log_no}.html.gz"

    def fetch_post(self, blog_id: str, log_no: int) -> bool:
        """글 HTML을 한 번만 받는다. 이미 있으면 True(새로 받지 않음)."""
        path = self.html_path(blog_id, log_no)
        if path.exists():
            return True
        r = self.http.get_text(f"https://m.blog.naver.com/{blog_id}/{log_no}",
                               headers={"Referer": "https://m.naver.com/"})
        if not r.ok or "se-main-container" not in r.text and "_post_property" not in r.text:
            return False
        write_gz(path, r.text)
        return True

    def blog_path(self, blog_id: str, day: str) -> Path:
        return self.data / "blogs" / f"{blog_id}_{day}.json"

    def fetch_blog(self, blog_id: str, day: str) -> bool:
        """블로그 정보 + 최근 글 30개. 하루 1번."""
        path = self.blog_path(blog_id, day)
        if path.exists():
            return True
        hdr = {"Referer": f"https://m.blog.naver.com/{blog_id}"}
        info = self.http.get_text(f"https://m.blog.naver.com/api/blogs/{blog_id}", headers=hdr)
        posts = self.http.get_text(
            f"https://m.blog.naver.com/api/blogs/{blog_id}/post-list?categoryNo=0&itemCount=30&page=1", headers=hdr)
        if not info.ok and not posts.ok:
            return False
        out: dict[str, Any] = {"blog_id": blog_id, "fetched_at": now_iso(), "info": None, "posts": []}
        try:
            out["info"] = (json.loads(info.text) or {}).get("result") if info.ok else None
        except ValueError:
            pass
        try:
            items = ((json.loads(posts.text) or {}).get("result") or {}).get("items") or [] if posts.ok else []
        except ValueError:
            items = []
        out["posts"] = [{"log_no": it.get("logNo"), "title": it.get("titleWithInspectMessage"),
                         "like": it.get("sympathyCnt"), "comment": it.get("commentCnt"),
                         "added_at": feed.ts_to_iso(it.get("addDate")), "category": it.get("categoryName")}
                        for it in items]
        write_json(path, out)
        return True

    # ------------------------------------------------------------ 한 회차
    def run_round(self, *, sessions: int, section_pages: int, login: bool, own_blogs: bool = True) -> dict[str, Any]:
        round_id = datetime.now(feed.KST).strftime("%Y%m%d-%H%M")
        started = now_iso()
        day = round_id[:8]
        rdir = self.data / "rounds" / round_id
        report: dict[str, Any] = {"round_id": round_id, "started_at": started, "sources": {}}
        cards: list[dict[str, Any]] = []

        for n in range(1, sessions + 1):
            key = f"anon{n}"
            try:
                pages = self.anon_session()
                write_gz(self.data / "raw" / "feed" / f"{round_id}_{key}.json.gz", json.dumps(pages, ensure_ascii=False))
                got = feed.parse_session(pages, snapshot_id=f"{round_id}_{key}", source="anon", collected_at=now_iso())
                cards += got
                report["sources"][key] = {"ok": True, "pages": len(pages), "cards": len(got)}
            except Exception as e:  # 소스 단위 격리
                report["sources"][key] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            self.log(f"[stage08] {key}: {report['sources'][key]}")

        if login and self.ego_runner is not None:
            raw = self.data / "raw" / "feed" / f"{round_id}_login1.json"
            try:
                res = self.ego_runner(raw, MAX_FEED_PAGES)
                body = json.loads(raw.read_text(encoding="utf-8"))
                if not body.get("logged_in"):
                    report["sources"]["login1"] = {"ok": False, "error": "ego 프로필이 로그인 상태가 아님(입력하지 않고 건너뜀)"}
                else:
                    got = feed.parse_session(body["pages"], snapshot_id=f"{round_id}_login1", source="login",
                                             collected_at=now_iso())
                    cards += got
                    report["sources"]["login1"] = {"ok": not body.get("error"), "pages": len(body["pages"]),
                                                   "cards": len(got), "error": body.get("error")}
                write_gz(raw.with_suffix(".json.gz"), raw.read_text(encoding="utf-8"))
                raw.unlink()
            except Exception as e:
                report["sources"]["login1"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            self.log(f"[stage08] login1: {report['sources']['login1']}")

        section_rows: list[dict[str, Any]] = []
        try:
            section_rows = self.section(now_iso(), section_pages)
            report["sources"]["section"] = {"ok": True, "posts": len(section_rows)}
        except Exception as e:
            report["sources"]["section"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        self.log(f"[stage08] section: {report['sources']['section']}")

        write_jsonl(rdir / "cards.jsonl", cards)
        write_jsonl(rdir / "section.jsonl", section_rows)

        # 본문·블로그 정보: 홈피드 블로그 글 전부 + 주제별 보기 글 전부 + 내 블로그
        targets: dict[tuple[str, int], None] = {}
        for c in cards:
            if c.get("blog_id") and c.get("log_no"):
                targets[(c["blog_id"], c["log_no"])] = None
        for s in section_rows:
            if s.get("blog_id") and s.get("log_no"):
                targets[(s["blog_id"], s["log_no"])] = None
        blogs = {b for b, _ in targets}
        if own_blogs:
            for b in OWN_BLOGS:
                blogs.add(b)
        new_posts = fail_posts = 0
        for b in sorted(blogs):
            if not self.fetch_blog(b, day):
                report.setdefault("blog_errors", []).append(b)
        if own_blogs:
            for b in OWN_BLOGS:
                try:
                    bj = json.loads(self.blog_path(b, day).read_text(encoding="utf-8"))
                    for p in bj.get("posts", [])[:30]:
                        if p.get("log_no"):
                            targets[(b, int(p["log_no"]))] = None
                except (OSError, ValueError):
                    pass
        for b, log_no in targets:
            existed = self.html_path(b, log_no).exists()
            if self.fetch_post(b, log_no):
                new_posts += 0 if existed else 1
            else:
                fail_posts += 1
        report["posts"] = {"targets": len(targets), "new": new_posts, "failed": fail_posts}
        report["blogs"] = len(blogs)
        report["finished_at"] = now_iso()
        write_json(rdir / "report.json", report)
        self.log(f"[stage08] round {round_id} 완료: posts={report['posts']} blogs={len(blogs)}")
        return report


def ego_runner_factory(template: Path, space: str = EGO_SPACE) -> Callable[[Path, int], dict]:
    """ego_feed.mjs의 자리표시자를 채워 `ego-browser nodejs`로 실행한다."""
    def run(out_path: Path, pages: int) -> dict:
        ego = shutil.which("ego-browser")
        if not ego:
            raise RuntimeError("ego-browser 없음")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        script = (template.read_text(encoding="utf-8")
                  .replace("__OUT__", out_path.resolve().as_posix())
                  .replace("__PAGES__", str(pages))
                  .replace("__SPACE__", space))
        proc = subprocess.run([ego, "nodejs"], input=script.encode("utf-8"), capture_output=True, timeout=600)
        if proc.returncode != 0 or not out_path.exists():
            tail = proc.stderr.decode("utf-8", "replace")[-300:]
            raise RuntimeError(f"ego-browser 실패(code {proc.returncode}): {tail}")
        return {"ok": True}
    return run


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="홈판(모바일 네이버 홈피드) 반복 수집")
    ap.add_argument("--data-dir", default=str(DEFAULT_DATA))
    ap.add_argument("--sessions", type=int, default=3, help="회차마다 비로그인 홈피드 세션 수")
    ap.add_argument("--section-pages", type=int, default=3, help="주제별 보기 주제마다 받을 쪽 수(쪽당 10개)")
    ap.add_argument("--first-section-pages", type=int, default=0, help="첫 회차만 더 많이 받을 쪽 수(0이면 같음)")
    ap.add_argument("--no-login", action="store_true", help="ego-browser 로그인 홈피드를 건너뜀")
    ap.add_argument("--loop", type=int, default=1, help="반복 횟수")
    ap.add_argument("--interval", type=float, default=60.0, help="반복 간격(분)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    http = HttpClient(timeout=20, host_min_interval=HOST_INTERVAL, jitter=1.0, user_agent=MOBILE_UA)
    runner = None if args.no_login else ego_runner_factory(Path(__file__).with_name("ego_feed.mjs"))
    col = Collector(Path(args.data_dir), http, ego_runner=runner, log=lambda m: print(m, flush=True))
    try:
        for i in range(args.loop):
            t0 = time.monotonic()
            pages = args.first_section_pages if (i == 0 and args.first_section_pages) else args.section_pages
            col.run_round(sessions=args.sessions, section_pages=pages, login=not args.no_login)
            if i + 1 < args.loop:
                wait = args.interval * 60 * random.uniform(0.9, 1.1) - (time.monotonic() - t0)
                if wait > 0:
                    time.sleep(wait)
    finally:
        http.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
