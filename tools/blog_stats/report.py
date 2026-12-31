# -*- coding: utf-8 -*-
"""내 블로그 통계 대시보드 — 블로그 5곳(연예 2 · 패션 3)의 네이버 통계를 모아 한 화면으로 본다.

쓰는 법:
    python -X utf8 tools/blog_stats/report.py              # 최근 30일 받아 모으고 대시보드 만들기
    python -X utf8 tools/blog_stats/report.py --days 7     # 최근 7일만 받기
    python -X utf8 tools/blog_stats/report.py --offline    # 받지 않고 모아 둔 것만으로 대시보드

- 계정 목록은 publish_accounts.yaml (ego_profile에 네이버 로그인이 돼 있어야 함)
- 받은 것: data/blog_stats/<블로그>/<날짜>.json (지난 날짜는 다시 안 받음, 오늘·어제는 늘 새로)
- 대시보드: out/blog_stats/dashboard.html
- 발행 회차가 도는 중(data/run_once*.lock)이면 받지 않고 종료 코드 3 (--wait-lock 분을 주면 그만큼 기다림).
  로그인 풀린 계정이 있으면 종료 코드 4.
- 오늘 현황: --today → out/blog_stats/today.html (그 시각까지 쌓인 오늘 숫자, 방문자수는 내일 나와 조회수 기준)
- 상세: tools/blog_stats/STEP.md
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.request
import shutil
import subprocess
import time
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FETCH_JS = HERE / "fetch_stats.mjs"
STATS_DIR = ROOT / "data" / "blog_stats"
OUT_DIR = ROOT / "out" / "blog_stats"
LOCKS = [ROOT / "data" / "run_once.lock", ROOT / "data" / "run_once_fashion.lock"]
KST = timezone(timedelta(hours=9))
TOPIC_LABEL = {"entertain": "연예", "fashion": "패션"}
UV_SPAN = 15  # visit/uv 한 번에 오는 날 수 (그날 포함 15일)
DAY_VERSION = 4  # 날짜 파일 모양. 4: 이웃을 새 이웃·서로이웃·끊김으로 나눠 받음. 2: 글별 유입(post_refs) 추가 (Step 4). 3: 글 순위를 rank/cvContent로 (상위 6편 → 더 많이). 이보다 낮은 지난 파일은 다시 받는다


# ---------- 계정 ----------

def load_accounts(path: Path = ROOT / "publish_accounts.yaml") -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    names = load_blog_names()
    out = []
    for a in data.get("accounts") or []:
        if not a.get("blog_id") or not a.get("ego_profile"):
            continue
        topic = a.get("topic") or "entertain"
        out.append({"name": a["name"], "label": names.get(a["blog_id"]) or a["name"], "blog_id": a["blog_id"], "profile": a["ego_profile"],
                    "topic": topic, "topic_label": TOPIC_LABEL.get(topic, topic)})
    return out


# ---------- 블로그 이름 ----------
# 보고에는 계정 별명(publish_accounts.yaml name, 예: issuekok·test1) 대신 실제 블로그 이름(예: 이슈콕·컷라인)을 쓴다
# (2026-12-31 사용자). 이름은 블로그 공개 RSS의 첫 <title>에서 읽어 data/blog_stats/blog_names.json에 둔다.

NAMES_FILE = STATS_DIR / "blog_names.json"


def load_blog_names(path: Path | None = None) -> dict[str, str]:
    path = path or NAMES_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def parse_rss_title(xml: str) -> str | None:
    m = re.search(r"<title>\s*(?:<!\[CDATA\[(.*?)\]\]>|([^<]*))\s*</title>", xml, re.S)
    name = (m.group(1) or m.group(2) or "").strip() if m else ""
    return name or None


def fetch_blog_title(blog_id: str) -> str | None:
    req = urllib.request.Request(f"https://rss.blog.naver.com/{blog_id}.xml", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return parse_rss_title(r.read().decode("utf-8", "replace"))
    except OSError:
        return None


def update_blog_names(accounts: list[dict[str, Any]]) -> None:
    names = load_blog_names()
    for a in accounts:
        title = fetch_blog_title(a["blog_id"])
        if title:
            names[a["blog_id"]] = title
            a["label"] = title
    NAMES_FILE.parent.mkdir(parents=True, exist_ok=True)
    NAMES_FILE.write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------- 네이버 응답 풀기 ----------

def rows(stat: dict[str, Any] | None) -> list[dict[str, Any]]:
    """네이버 통계의 {columnInfo: [열...], rows: {열: [값...]}}를 행 목록으로 바꾼다."""
    data = (stat or {}).get("data") or {}
    cols = data.get("columnInfo") or []
    table = data.get("rows") or {}
    lists = {c: table.get(c) or [] for c in cols}
    n = max((len(v) for v in lists.values()), default=0)
    return [{c: v[i] if i < len(v) else None for c, v in lists.items()} for i in range(n)]


def by_id(stat_list: list[dict[str, Any]], data_id: str) -> dict[str, Any] | None:
    return next((s for s in stat_list or [] if s.get("dataId") == data_id), None)


def uv_by_date(uv_responses: list[list[dict[str, Any]]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for resp in uv_responses:
        for r in rows(by_id(resp, "uv")):
            if r.get("date") and r.get("total") is not None:
                out[r["date"]] = int(r["total"])
    return out


def relation_by_date(responses: list[list[dict[str, Any]]]) -> dict[str, dict[str, int]]:
    """이웃 증감 (2026-12-31): dashboard의 dailyRelationDelta는 순증감(새 이웃 − 끊김)이라 −로 보일 수 있어 나눠서 둔다."""
    out: dict[str, dict[str, int]] = {}
    for resp in responses:
        for r in rows(by_id(resp, "relationDelta")):
            if r.get("date"):
                out[r["date"]] = {"nb_add": int(r.get("add") or 0), "nb_friend": int(r.get("friend") or 0),
                                  "nb_delete": int(r.get("delete") or 0)}
    return out


def parse_refs(stat_list: list[dict[str, Any]]) -> dict[str, Any]:
    """refererTotal(유입경로)·refererDetail(검색어) → 저장용. 글별·블로그 전체 모두 같은 모양."""
    referers = [{"name": r.get("referrerDomain"), "cv": int(r.get("cv") or 0), "search": str(r.get("referrerSearchEngine")) == "1"}
                for r in rows(by_id(stat_list, "refererTotal")) if r.get("referrerDomain") and int(r.get("cv") or 0) > 0]
    queries = [{"query": r.get("searchQuery"), "cv": int(r.get("cv") or 0)} for r in rows(by_id(stat_list, "refererDetail"))]
    return {"referers": referers, "queries": queries}


def parse_day(d: str, raw: dict[str, Any], uv: int | None) -> dict[str, Any]:
    """한 날짜의 daily/cv + rank/like 응답을 저장용 모양으로 줄인다."""
    daily = raw.get("daily") or []
    dash = ((by_id(daily, "dashboard") or {}).get("data") or {}).get("value") or {}
    posts_cv = [{"title": r.get("title"), "url": r.get("uri"), "cv": int(r.get("cv") or 0), "created": r.get("createDate")}
                for r in rows(by_id(raw.get("rank") or daily, "rankCv"))]  # rank/cvContent가 있으면 그쪽(더 많은 글)
    posts_like = [{"title": r.get("title"), "url": r.get("uri"), "like": int(r.get("event") or 0), "created": r.get("createDate")}
                  for r in rows(by_id(raw.get("like") or [], "rankLike"))]
    referers = [{"name": r.get("referrerDomain"), "cv": int(r.get("cv") or 0), "search": str(r.get("referrerSearchEngine")) == "1"}
                for r in rows(by_id(daily, "refererTotal"))]
    queries = [{"query": r.get("searchQuery"), "cv": int(r.get("cv") or 0)} for r in rows(by_id(daily, "refererDetail"))]
    post_refs = {no: parse_refs(stat_list) for no, stat_list in (raw.get("posts") or {}).items() if stat_list is not None}
    return {"v": DAY_VERSION, "post_refs": post_refs, "date": d, "uv": uv, "cv": int(dash.get("dailyCv") or 0), "like": int(dash.get("dailyLike") or 0),
            "comment": int(dash.get("dailyComment") or 0), "neighbor": int(dash.get("dailyRelationDelta") or 0),
            "posts_cv": posts_cv, "posts_like": posts_like, "referers": referers, "queries": queries}


# ---------- 받을 날짜 ----------

def today_kst() -> date:
    return datetime.now(KST).date()


def is_final(d: str, today: date) -> bool:
    """그저께 이전 날짜는 숫자가 다 굳었다고 본다."""
    return date.fromisoformat(d) < today - timedelta(days=1)


def dates_to_fetch(blog_dir: Path, days: int, today: date) -> list[str]:
    """어제부터 days일. 오늘은 숫자가 아직 쌓이는 중이고 방문자수도 안 와서 받지 않는다 (2026-12-31 사용자: 전날 기준)."""
    want = [(today - timedelta(days=i)).isoformat() for i in range(1, days + 1)]
    todo = []
    for d in want:
        f = blog_dir / f"{d}.json"
        if f.is_file() and is_final(d, today):
            try:
                old = json.loads(f.read_text(encoding="utf-8"))
                if old.get("final") and int(old.get("v") or 1) >= DAY_VERSION:
                    continue
            except (OSError, ValueError):
                pass
        todo.append(d)
    return todo


def uv_starts(dates: list[str]) -> list[str]:
    """visit/uv는 시작일부터 15일 전까지 오므로, 가장 늦은 날부터 15일씩 거슬러 부른다."""
    if not dates:
        return []
    lo, s = date.fromisoformat(min(dates)), date.fromisoformat(max(dates))
    out = []
    while s >= lo:
        out.append(s.isoformat())
        s -= timedelta(days=UV_SPAN)
    return out


# ---------- 받기 ----------

def run_fetch(acc: dict[str, Any], dates: list[str], work: Path) -> dict[str, Any]:
    ego = shutil.which("ego-browser")
    if not ego:
        return {"status": "error", "error": "ego-browser 없음"}
    stamp = datetime.now(KST).strftime("%Y%m%d-%H%M%S")
    result_path = work / f"{acc['name']}_result.json"
    job = {"space": f"blog-stats-{acc['name']}-{stamp}", "profileId": acc["profile"], "blogId": acc["blog_id"],
           "dates": dates, "uvStarts": uv_starts(dates), "resultPath": result_path.as_posix()}
    runner = work / f"{acc['name']}_runner.mjs"
    runner.write_text(f"globalThis.JOB = {json.dumps(job, ensure_ascii=False)};\nawait import('file:///{FETCH_JS.as_posix()}');\n",
                      encoding="utf-8")
    with runner.open("rb") as f:
        proc = subprocess.run([ego, "nodejs"], stdin=f, capture_output=True, timeout=900)
    (work / f"{acc['name']}_ego.log").write_text(proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace"),
                                                encoding="utf-8")
    if not result_path.is_file():
        return {"status": "error", "error": proc.stderr.decode("utf-8", "replace")[-400:] or "결과 파일 없음"}
    return json.loads(result_path.read_text(encoding="utf-8"))


def save_days(acc: dict[str, Any], res: dict[str, Any], today: date, stats_dir: Path = STATS_DIR) -> int:
    blog_dir = stats_dir / acc["blog_id"]
    blog_dir.mkdir(parents=True, exist_ok=True)
    uv = uv_by_date(res.get("uv") or [])
    rel = relation_by_date(res.get("relation") or [])
    now = datetime.now(KST).isoformat(timespec="seconds")
    for d, raw in (res.get("days") or {}).items():
        day = parse_day(d, raw, uv.get(d))
        day.update(rel.get(d) or {"nb_add": 0, "nb_friend": 0, "nb_delete": 0})
        day.update({"blog_id": acc["blog_id"], "name": acc["name"], "topic": acc["topic"],
                    "fetched_at": now, "final": is_final(d, today)})
        (blog_dir / f"{d}.json").write_text(json.dumps(day, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(res.get("days") or {})


def collect(accounts: list[dict[str, Any]], days: int) -> list[str]:
    """계정마다 받아 저장한다. 로그인 풀린 계정 이름 목록을 돌려준다."""
    today = today_kst()
    work = OUT_DIR / "work"
    work.mkdir(parents=True, exist_ok=True)
    need_login = []
    for acc in accounts:
        dates = dates_to_fetch(STATS_DIR / acc["blog_id"], days, today)
        if not dates:
            print(f"[blog_stats] {acc['name']}({acc['blog_id']}): 받을 날짜 없음")
            continue
        print(f"[blog_stats] {acc['name']}({acc['blog_id']}): {len(dates)}일 받는 중…", flush=True)
        res = run_fetch(acc, dates, work)
        if res.get("status") == "ok":
            print(f"[blog_stats]   저장 {save_days(acc, res, today)}일")
        elif res.get("status") == "login_required":
            need_login.append(acc["name"])
            print(f"[blog_stats]   로그인 필요: ego lite {acc['profile']}에서 네이버에 로그인해 주세요", file=sys.stderr)
        else:
            print(f"[blog_stats]   실패: {res.get('error')}", file=sys.stderr)
    return need_login


# ---------- 모으기 (집계) ----------

PERIODS = [("yesterday", "어제", 1), ("d7", "최근 7일", 7), ("d30", "최근 30일", 30)]


def load_days(accounts: list[dict[str, Any]], stats_dir: Path = STATS_DIR) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for a in accounts:
        files = sorted((stats_dir / a["blog_id"]).glob("????-??-??.json"))  # 날짜 파일만
        out[a["blog_id"]] = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    return out


def pct(part: float, whole: float) -> float:
    return round(part * 100 / whole, 1) if whole else 0.0


SUM_KEYS = ("uv", "cv", "like", "comment", "neighbor", "nb_add", "nb_friend", "nb_delete")


def aggregate(accounts: list[dict[str, Any]], days_by_blog: dict[str, list[dict[str, Any]]],
              start: str, end: str, top: int = 20) -> dict[str, Any]:
    """start~end(둘 다 포함) 기간을 블로그 전체로 모은다."""
    blogs, posts, referers, queries = [], {}, {}, {}
    for a in accounts:
        ds = [d for d in days_by_blog.get(a["blog_id"], []) if start <= d["date"] <= end]
        s = {k: sum(int(d.get(k) or 0) for d in ds) for k in SUM_KEYS}
        blogs.append({"name": a["label"], "account": a["name"], "blog_id": a["blog_id"], "topic": a["topic_label"], "days": len(ds), **s})

        def post(p: dict[str, Any], a: dict[str, Any] = a) -> dict[str, Any]:
            e = posts.setdefault(p["url"], {"title": "", "url": p["url"], "blog": a["label"], "topic": a["topic_label"],
                                            "created": p.get("created"), "cv": 0, "like": 0})
            if not e["title"] and p.get("title"):
                e["title"] = p["title"]
            return e
        for d in ds:
            for p in d.get("posts_cv") or []:
                post(p)["cv"] += p["cv"]
            for p in d.get("posts_like") or []:
                post(p)["like"] += p["like"]
            for r in d.get("referers") or []:
                referers[r["name"]] = referers.get(r["name"], 0) + r["cv"]
            for q in d.get("queries") or []:
                e = queries.setdefault(q["query"], {"query": q["query"], "cv": 0, "blogs": set()})
                e["cv"] += q["cv"]
                e["blogs"].add(a["label"])
    total = {k: sum(b[k] for b in blogs) for k in SUM_KEYS}
    for b in blogs:
        b["uv_share"] = pct(b["uv"], total["uv"])
        b["cv_share"] = pct(b["cv"], total["cv"])
    topics = {}
    for b in blogs:
        t = topics.setdefault(b["topic"], {"topic": b["topic"], "uv": 0, "cv": 0, "like": 0, "blogs": 0})
        t["uv"] += b["uv"]; t["cv"] += b["cv"]; t["like"] += b["like"]; t["blogs"] += 1
    for t in topics.values():
        t["uv_share"] = pct(t["uv"], total["uv"])
        t["cv_share"] = pct(t["cv"], total["cv"])
    ref_total = sum(referers.values())
    # 제목이 비어 오는 글 = 지웠거나 비공개로 돌린 글. 순위에서 뺀다 (2026-12-31 사용자). 합계(방문자·조회수)는 네이버 숫자 그대로
    plist = [e for e in posts.values() if e["title"]]
    return {
        "start": start, "end": end, "total": total,
        "blogs": sorted(blogs, key=lambda b: (-b["uv"], -b["cv"])),
        "topics": sorted(topics.values(), key=lambda t: (-t["uv"], -t["cv"])),
        "posts_cv": sorted([p for p in plist if p["cv"]], key=lambda p: (-p["cv"], -p["like"]))[:top],
        "posts_like": sorted([p for p in plist if p["like"]], key=lambda p: (-p["like"], -p["cv"]))[:top],
        "referers": [{"name": n, "cv": c, "share": pct(c, ref_total)} for n, c in sorted(referers.items(), key=lambda x: -x[1])],
        "queries": [{"query": q["query"], "cv": q["cv"], "blogs": sorted(q["blogs"])}
                    for q in sorted(queries.values(), key=lambda q: -q["cv"])[:top]],
    }


def build(accounts: list[dict[str, Any]], days_by_blog: dict[str, list[dict[str, Any]]], today: date,
          meta: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    end = today - timedelta(days=1)
    meta = meta or {}
    periods = {}
    for key, label, n in PERIODS:
        start = (end - timedelta(days=n - 1)).isoformat()
        periods[key] = {"label": label, **aggregate(accounts, days_by_blog, start, end.isoformat()),
                        "analysis": analyze.analyze(accounts, days_by_blog, start, end.isoformat(), meta),
                        "published": analyze.published_posts(accounts, days_by_blog, start, end.isoformat(), meta)}
    dates = [(end - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    series = []
    for a in accounts:
        by = {d["date"]: d for d in days_by_blog.get(a["blog_id"], [])}
        series.append({"name": a["label"], "account": a["name"], "blog_id": a["blog_id"], "topic": a["topic_label"],
                       "uv": [int((by.get(d) or {}).get("uv") or 0) for d in dates],
                       "cv": [int((by.get(d) or {}).get("cv") or 0) for d in dates]})
    return {"mode": "daily", "made_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "end": end.isoformat(),
            "today": today.isoformat(), "periods": periods, "dates": dates, "series": series}


# ---------- 오늘 현황 (Step 12) ----------
# 어제 최종본(매일 아침 자동)과 따로, 보고 싶을 때 그 시각까지 쌓인 오늘 숫자를 본다 (2026-12-31 사용자).
# 오늘 방문자수는 네이버가 다음 날 주므로 오늘 현황은 조회수 기준이다.

TODAY_FILE = "today.json"


def collect_today(accounts: list[dict[str, Any]]) -> list[str]:
    today = today_kst().isoformat()
    work = OUT_DIR / "work_today"
    work.mkdir(parents=True, exist_ok=True)
    need_login = []
    for acc in accounts:
        print(f"[blog_stats] {acc['name']}({acc['blog_id']}): 오늘 숫자 받는 중…", flush=True)
        res = run_fetch(acc, [today], work)
        if res.get("status") == "ok":
            raw = (res.get("days") or {}).get(today) or {}
            day = parse_day(today, raw, None)
            day.update(relation_by_date(res.get("relation") or []).get(today) or {"nb_add": 0, "nb_friend": 0, "nb_delete": 0})
            day.update({"blog_id": acc["blog_id"], "name": acc["name"], "topic": acc["topic"],
                        "fetched_at": datetime.now(KST).isoformat(timespec="seconds"), "final": False})
            d = STATS_DIR / acc["blog_id"]
            d.mkdir(parents=True, exist_ok=True)
            (d / TODAY_FILE).write_text(json.dumps(day, ensure_ascii=False, indent=1), encoding="utf-8")
        elif res.get("status") == "login_required":
            need_login.append(acc["name"])
            print(f"[blog_stats]   로그인 필요: ego lite {acc['profile']}에서 네이버에 로그인해 주세요", file=sys.stderr)
        else:
            print(f"[blog_stats]   실패: {res.get('error')}", file=sys.stderr)
    return need_login


def load_today(accounts: list[dict[str, Any]], today: date, stats_dir: Path = STATS_DIR) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for a in accounts:
        try:
            d = json.loads((stats_dir / a["blog_id"] / TODAY_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = None
        out[a["blog_id"]] = [d] if d and d.get("date") == today.isoformat() else []  # 다른 날 받은 것은 버림
    return out


def build_today(accounts: list[dict[str, Any]], days_by_blog: dict[str, list[dict[str, Any]]],
                today_days: dict[str, list[dict[str, Any]]], today: date, meta: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    data = build(accounts, days_by_blog, today, meta)  # 30일 흐름 그래프는 어제까지 그대로
    meta = meta or {}
    t = today.isoformat()
    fetched = max((d[0]["fetched_at"] for d in today_days.values() if d), default=None)
    at = fetched[11:16] if fetched else datetime.now(KST).strftime("%H:%M")
    data["periods"] = {"today": {"label": f"오늘 {at} 기준", "no_uv": True, **aggregate(accounts, today_days, t, t),
                                 "analysis": analyze.analyze(accounts, today_days, t, t, meta),
                                 "published": analyze.published_posts(accounts, today_days, t, t, meta)}}
    data["mode"] = "today"
    data["end"] = t
    return data


# ---------- 글 요약 (터미널·채팅용) ----------

def short(s: str, n: int = 34) -> str:
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"


def summary_text(data: dict[str, Any], keys: tuple[str, ...] = ("yesterday", "d7")) -> str:
    out = []
    for k in keys:
        p = data["periods"][k]
        t = p["total"]
        span = p["end"] if p["start"] == p["end"] else f"{p['start']} ~ {p['end']}"
        out.append(f"■ {p['label']} ({span})")
        out.append((f"  (방문자수는 내일 나옴) " if p.get("no_uv") else f"  방문자 {t['uv']:,}명 · ") + f"조회 {t['cv']:,}회 · 공감 {t['like']:,}개 · "
                   f"이웃 새로 {t['nb_add']:,} · 서로이웃 {t['nb_friend']:,} · 끊김 {t['nb_delete']:,}")
        if p.get("no_uv"):
            out.append("  블로그별 조회: " + " / ".join(f"{b['name']}({b['topic']}) {b['cv']:,}회 {b['cv_share']}%" for b in p["blogs"]))
            out.append("  주제별: " + " / ".join(f"{x['topic']} {x['cv']:,}회 {x['cv_share']}%" for x in p["topics"]))
        else:
            out.append("  블로그별 방문자: " + " / ".join(f"{b['name']}({b['topic']}) {b['uv']:,}명 {b['uv_share']}%" for b in p["blogs"]))
            out.append("  주제별: " + " / ".join(f"{x['topic']} {x['uv']:,}명 {x['uv_share']}%" for x in p["topics"]))
        out.append("  조회 많은 글: " + " | ".join(f"{short(x['title'])} {x['cv']:,} ({x['blog']})" for x in p["posts_cv"][:5]))
        out.append("  공감 많은 글: " + " | ".join(f"{short(x['title'])} {x['like']:,} ({x['blog']})" for x in p["posts_like"][:5]))
        out.append("  유입경로: " + " / ".join(f"{x['name']} {x['share']}%" for x in p["referers"][:5]))
        an = (p.get("analysis") or {}).get("ours")  # 글 쓸 근거는 우리가 발행한 글 기준
        if an:
            h, sr = an["home"], an["search"]
            out.append(f"  홈판으로 들어온 글 {h['home']['count']}편, 홈판 조회 {h['total']:,}회: "
                       + " | ".join(f"{short(x['title'])} {x['channels']['홈판']:,} ({x['blog']})" for x in h["posts"][:3]))
            out.append(f"  검색으로 들어온 조회 {sr['total']:,}회 · 검색어 단어가 제목에 있던 비율 {sr['word_in_title']}%"
                       + (" · 제목·태그에 없던 검색 단어: " + ", ".join(w for w, _ in sr["missing_words"][:6]) if sr["missing_words"] else ""))
        out.append("")
    return "\n".join(out).rstrip()


# ---------- 대시보드 HTML ----------

def render_html(data: dict[str, Any]) -> str:
    tpl = (HERE / "dashboard.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return tpl.replace("/*__DATA__*/null", payload)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="blog_stats", description="내 블로그 통계 모으기 + 대시보드")
    p.add_argument("--days", type=int, default=30, help="받을 날 수 (어제부터, 기본 30)")
    p.add_argument("--offline", action="store_true", help="받지 않고 모아 둔 것만으로 만들기")
    p.add_argument("--only", help="이 계정 이름(또는 블로그 아이디)만 받기")
    p.add_argument("--wait-lock", type=int, default=0, metavar="분",
                   help="발행 회차가 도는 중이면 끝날 때까지 이만큼(분) 기다렸다가 받기 (아침 루틴용). 0이면 바로 종료 코드 3")
    p.add_argument("--today", action="store_true", help="오늘 현황: 지금까지 쌓인 오늘 숫자로 out/blog_stats/today.html 만들기")
    args = p.parse_args(argv)

    accounts = load_accounts()
    if args.only:
        accounts = [a for a in accounts if args.only in (a["name"], a["blog_id"])]
    code = 0
    if not args.offline:
        busy = [l.name for l in LOCKS if l.exists()]
        waited, deadline = 0, time.monotonic() + args.wait_lock * 60
        while busy and time.monotonic() < deadline:
            if not waited:
                print(f"[blog_stats] 발행 회차가 도는 중({', '.join(busy)}) — 끝날 때까지 최대 {args.wait_lock}분 기다림", flush=True)
            time.sleep(60)
            waited += 1
            busy = [l.name for l in LOCKS if l.exists()]
        if waited and not busy:
            print(f"[blog_stats] 발행 회차가 끝남 ({waited}분 기다림)", flush=True)
        if busy:
            print(f"[blog_stats] 발행 회차가 도는 중이라 받지 않음 ({', '.join(busy)}). 끝난 뒤 다시 돌리세요.", file=sys.stderr)
            return 3
        update_blog_names(accounts)
        if (collect_today(accounts) if args.today else collect(accounts, args.days)):
            code = 4
    accs, today = load_accounts(), today_kst()
    meta = analyze.load_publish_meta(ROOT)
    if args.today:
        data = build_today(accs, load_days(accs), load_today(accs, today), today, meta)
        name, keys = "today", ("today",)
    else:
        data = build(accs, load_days(accs), today, meta)
        name, keys = "dashboard", ("yesterday", "d7")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / ("today.json" if args.today else "summary.json")).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    html_path = OUT_DIR / f"{name}.html"
    html_path.write_text(render_html(data), encoding="utf-8")
    print()
    print(summary_text(data, keys))
    print(f"\n[blog_stats] 대시보드: {html_path}")
    return code


if __name__ == "__main__":
    sys.exit(main())
