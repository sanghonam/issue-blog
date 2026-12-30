# -*- coding: utf-8 -*-
"""패션 글감 신선도 기준 재기 (이미 모은 데이터로).

1. 홈판에 뜬 스타 패션 글 36편: 옷 입은 날(글 속 날짜) → 글 올린 날 / 홈판에 처음 뜬 때, 며칠인지 분포
2. 같은 착장을 목록 블로그들이 쓰는 속도: 첫 글 뒤 6·12·24·48시간 안에 몇 곳이 썼나 (목록 글 7일치)
3. 읽는 범위(24·36·48시간)·장면 나이 상한(3·5·7일)을 바꾸면 글감이 몇 개로 줄어드나

    python topics/fashion/select/freshness.py --date 2026-12-30 --homefeed <issue_blog>/data/homefeed
결과: out/fashion/{date}/freshness/ (freshness.json, freshness.md)
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from topics.fashion.select import match as M  # noqa: E402
from topics.fashion.select import run as R  # noqa: E402

HOURS = (6, 12, 24, 48)

HF_SYS = (
    "너는 연예인 패션 블로그 글을 읽고, 글이 다루는 대표 착장의 장면과 그 장면 날짜를 뽑는다. 글마다 [P번호] (발행일)이 머리에 있다. "
    "scene=장면을 짧게. scene_date=YYYY-MM-DD, **글 속에 적힌 날짜만**('12월 25일', '지난 25일', '어제'는 발행일로 계산, "
    "연도 있는 행사 이름이면 그 행사 날짜). '최근 인스타그램'처럼 날짜가 없으면 빈 문자열. "
    "date_basis='적힌 날짜'|'상대 날짜'|'행사 이름'|'없음'. 글이 여러 착장을 다루면 제목의 착장.")
HF_SCHEMA = {"type": "object", "properties": {"posts": {"type": "array", "items": {"type": "object", "properties": {
    "p": {"type": "string"}, "scene": {"type": "string"}, "scene_date": {"type": "string"}, "date_basis": {"type": "string"}},
    "required": ["p", "scene", "scene_date", "date_basis"]}}}, "required": ["posts"]}


# ------------------------------------------------------------------ 순수 계산
def pct(vals: list[float], q: float) -> float | None:
    """q분위(0~1), 선형 보간."""
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo), 2)


def dist(vals: list[float]) -> dict[str, Any]:
    return {"n": len(vals), "median": pct(vals, 0.5), "p75": pct(vals, 0.75), "p90": pct(vals, 0.9),
            "max": max(vals) if vals else None}


def spread(times: list[tuple[str, datetime]], ops: dict[str, str], hours=HOURS) -> dict[int, int]:
    """[(블로그, 올린 시각)] → 첫 글 뒤 h시간 안에 쓴 서로 다른 운영자 수 (첫 글 포함)."""
    if not times:
        return {h: 0 for h in hours}
    t0 = min(t for _, t in times)
    return {h: len({M.operator_of(b, ops) for b, t in times if t - t0 <= timedelta(hours=h)}) for h in hours}


def groups_in_window(posts: list[dict[str, Any]], labels: list[dict[str, Any]], end: datetime, hours: int,
                     ops: dict[str, str]) -> list[dict[str, Any]]:
    """읽는 범위를 hours로 잡았을 때의 묶음 (F1과 같은 계산)."""
    keep = [i for i, p in enumerate(posts) if end - timedelta(hours=hours) <= datetime.fromisoformat(p["added_at"]) <= end]
    idx = {old: new for new, old in enumerate(keep)}
    sub = [posts[i] for i in keep]
    labs = [dict(lb, i=idx[lb["i"]]) for lb in labels if lb.get("i") in idx]
    gs = M.group_titles(labs, sub)
    for g in gs:
        g["n_ops"] = len({M.operator_of(b, ops) for b in g["blogs"]})
    return gs


# ------------------------------------------------------------------ 1. 홈판 글
def hf_pages(hf_dir: Path) -> list[dict[str, Any]]:
    from stages.stage08_homefeed import fashion as F  # 읽기만 (Stage 8 연구 코드)
    data = F.load(hf_dir)
    labels = json.loads((hf_dir / "title_labels.json").read_text(encoding="utf-8"))
    recs = F.select(F.build_records(data)["recs"], labels)["SF_HF"]
    out = []
    for r in recs:
        f = hf_dir / "html" / f"{r['blog_id']}_{r['log_no']}.html.gz"
        if not f.exists():
            continue
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            txt, _ = R.post_text(fh.read())
        hf = r.get("hf") or {}
        out.append({"blog_id": r["blog_id"], "log_no": r["log_no"], "title": r["title"], "added_at": r["added_at"],
                    "first_seen": hf.get("first_seen"), "text": txt[:2500]})
    return out


def measure_homefeed(runner: R.Runner, pages: list[dict[str, Any]], batch: int = 6) -> list[dict[str, Any]]:
    chunks = [pages[i:i + batch] for i in range(0, len(pages), batch)]

    def ask(ch: list[dict[str, Any]]) -> list[dict[str, Any]]:
        user = "\n\n".join(f"[P{k}] (발행 {p['added_at'][:10]}) 제목: {p['title']}\n{p['text']}" for k, p in enumerate(ch, 1))
        d = runner.llm("신선도 홈판 장면 날짜", HF_SYS, user, HF_SCHEMA) or {}
        got = {re.sub(r"\D", "", x.get("p") or ""): x for x in d.get("posts") or []}
        res = []
        for k, p in enumerate(ch, 1):
            x = got.get(str(k)) or {}
            sd = M.to_date(x.get("scene_date")) if (x.get("date_basis") or "") != "없음" else None
            posted = datetime.fromisoformat(p["added_at"])
            seen = datetime.fromisoformat(p["first_seen"]) if p.get("first_seen") else None
            res.append({k2: p[k2] for k2 in ("blog_id", "log_no", "title", "added_at", "first_seen")} | {
                "scene": x.get("scene"), "scene_date": sd.isoformat() if sd else None, "date_basis": x.get("date_basis"),
                "post_age_days": (posted.date() - sd).days if sd else None,
                "seen_age_days": (seen.date() - sd).days if sd and seen else None,
                "post_to_seen_hours": round((seen - posted).total_seconds() / 3600, 1) if seen else None})
        return res

    return [x for part in runner.pmap(ask, chunks) for x in part]


# ------------------------------------------------------------------ 2·3. 목록 블로그
def measure_lists(runner: R.Runner, end: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """목록 글 7일치 + 제목 판정 (F1과 같은 프롬프트)."""
    runner.s["lookback_hours"] = 24 * 7
    posts = runner.recent_posts()
    n = int(runner.s["title_batch"])
    batches = [posts[i:i + n] for i in range(0, len(posts), n)]
    from topics.fashion.select import prompts as P

    def label(kb):
        k, b = kb
        user = "\n".join(f"{k * n + j}. {p['title']}" for j, p in enumerate(b))
        return (runner.llm("신선도 제목 판정", P.TITLE_SYS, user, P.TITLE_SCHEMA) or {}).get("labels") or []
    labels = [x for part in runner.pmap(label, list(enumerate(batches))) for x in part]
    return posts, labels


def summarize(hf: list[dict[str, Any]], posts: list[dict[str, Any]], labels: list[dict[str, Any]], end: datetime,
              ops: dict[str, str], cands: list[dict[str, Any]], today) -> dict[str, Any]:
    out: dict[str, Any] = {}
    dated = [x for x in hf if x["post_age_days"] is not None]
    out["homefeed"] = {
        "posts": len(hf), "dated": len(dated),
        "post_age_days": dist([x["post_age_days"] for x in dated]),
        "seen_age_days": dist([x["seen_age_days"] for x in dated if x["seen_age_days"] is not None]),
        "post_to_seen_hours": dist([x["post_to_seen_hours"] for x in hf if x["post_to_seen_hours"] is not None]),
        # 홈판 수집은 2026-12-30 하루(9회차)뿐이라, 위 값은 '홈판에서 본 날 그 글이 며칠 묵었나'로 읽는다
        "post_age_at_seen_share": {f"{d}일": round(100 * sum(1 for x in hf if x["post_to_seen_hours"] is not None
                                                            and x["post_to_seen_hours"] <= 24 * d) / max(1, len(hf)))
                                   for d in (1, 2, 3, 7, 14)},
        "no_written_date": len(hf) - len(dated),
        "share_within": {f"{d}일": round(100 * sum(1 for x in dated if x["post_age_days"] <= d) / len(dated))
                         for d in (1, 2, 3, 5, 7)} if dated else {}}
    # 같은 착장 퍼지는 속도: 7일치 묶음 중 2곳 이상, 첫 글이 끝 시각 48시간 전보다 앞선 묶음(48시간 뒤까지 볼 수 있는 것)
    gs = groups_in_window(posts, labels, end, 24 * 7, ops)
    multi = []
    for g in gs:
        times = [(p["blog_id"], datetime.fromisoformat(p["added_at"])) for p in g["posts"]]
        sp = spread(times, ops)
        if sp[48] >= 2 and min(t for _, t in times) <= end - timedelta(hours=48):
            multi.append({"person": g["person"], "item": g["item"], "first": min(t for _, t in times).isoformat(), **{f"{h}h": sp[h] for h in HOURS}})
    out["spread"] = {"groups_2plus_full48": len(multi),
                     "share_of_48h_blogs": {f"{h}h": round(100 * sum(m[f"{h}h"] for m in multi) / max(1, sum(m["48h"] for m in multi)))
                                            for h in HOURS},
                     "median_blogs": {f"{h}h": pct([m[f"{h}h"] for m in multi], 0.5) for h in HOURS},
                     "reached_2_by": {f"{h}h": round(100 * sum(1 for m in multi if m[f"{h}h"] >= 2) / max(1, len(multi))) for h in HOURS},
                     "groups": multi}
    # 읽는 범위별 2곳 이상 묶음 수 (끝 시각 기준)
    out["window"] = {f"{h}h": sum(1 for g in groups_in_window(posts, labels, end, h, ops) if g["n_ops"] >= 2) for h in (24, 36, 48)}
    # 장면 나이 상한별 글감 수 (확정 규칙 실행의 후보로)
    caps = {}
    for cap in (3, 5, 7):
        n = {"정보형": 0, "장면형": 0}
        for c in cands:
            m1 = dict(c["m1"])
            M.refresh_scene(m1, today, cap)
            t = M.final_type(m1)
            if t:
                n[t] += 1
        caps[f"{cap}일"] = n
    out["scene_cap"] = caps
    return out


def to_markdown(s: dict[str, Any]) -> str:
    h = s["homefeed"]
    L = [f"# 패션 글감 신선도 — {s['date']}", "",
         f"## 1. 홈판 스타 패션 글 {h['posts']}편 (글 속 날짜가 있는 {h['dated']}편)", "",
         "| | 중간값 | 75% | 90% | 최대 |", "|---|---|---|---|---|"]
    for k, name in (("post_age_days", "입은 날 → 글 올린 날 (일)"), ("seen_age_days", "입은 날 → 홈판에 처음 뜬 날 (일)"),
                    ("post_to_seen_hours", "글 올린 뒤 → 홈판에서 봄 (시간, 수집은 12-30 하루)")):
        d = h[k]
        L.append(f"| {name} | {d['median']} | {d['p75']} | {d['p90']} | {d['max']} |")
    L += ["", "입은 날 → 글 올린 날이 N일 이내인 비율: " + ", ".join(f"{k} {v}%" for k, v in h["share_within"].items()),
          f"글 속에 장면 날짜가 없는 글: {h['no_written_date']}편 / {h['posts']}편",
          "홈판에서 본 날 글 나이가 N일 이내인 비율: " + ", ".join(f"{k} {v}%" for k, v in h["post_age_at_seen_share"].items()), "",
          f"## 2. 같은 착장이 퍼지는 속도 (목록 블로그, 2곳 이상 쓴 묶음 {s['spread']['groups_2plus_full48']}개)", "",
          "| 첫 글 뒤 | 6시간 | 12시간 | 24시간 | 48시간 |", "|---|---|---|---|---|",
          "| 48시간까지 쓴 곳 중 이미 쓴 비율 | " + " | ".join(f"{s['spread']['share_of_48h_blogs'][f'{x}h']}%" for x in HOURS) + " |",
          "| 2곳 이상이 된 묶음 비율 | " + " | ".join(f"{s['spread']['reached_2_by'][f'{x}h']}%" for x in HOURS) + " |",
          "| 쓴 곳 수 중간값 | " + " | ".join(str(s['spread']['median_blogs'][f'{x}h']) for x in HOURS) + " |", "",
          "## 3. 기준을 바꾸면", "", "| 읽는 범위 | 24시간 | 36시간 | 48시간 |", "|---|---|---|---|",
          "| 목록 2곳 이상 묶음 수 | " + " | ".join(str(s["window"][k]) for k in ("24h", "36h", "48h")) + " |", "",
          "| 장면 나이 상한 | 3일 | 5일 | 7일 |", "|---|---|---|---|",
          "| 정보형 / 장면형 | " + " | ".join(f"{v['정보형']} / {v['장면형']}" for v in s["scene_cap"].values()) + " |"]
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    ap.add_argument("--homefeed", required=True, help="홈판 수집 폴더 (data/homefeed)")
    ap.add_argument("--candidates", default=None, help="확정 규칙으로 돌린 candidates.json (기본 out/fashion/{date}/select/)")
    ap.add_argument("--reuse", action="store_true", help="지난 freshness.json의 입력(홈판 판정·목록 글·제목 판정)으로 표만 다시")
    a = ap.parse_args(argv)
    from common.http_client import HttpClient
    from common.topic import cache_root, out_root
    blogs, settings = R.load_topic_yaml()
    out = out_root("fashion") / a.date / "freshness"
    http = HttpClient(timeout=20, host_min_interval={"m.blog.naver.com": 1.5}, jitter=1.0, user_agent=R.MOBILE_UA)
    runner = R.Runner(a.date, out, cache_root("fashion") / "select", blogs, settings, http=http)
    end = R.window_end(a.date, runner.now)
    prev = out / "freshness.json"
    if a.reuse and prev.exists():
        old = json.loads(prev.read_text(encoding="utf-8"))
        hf, posts, labels, end = old["hf_posts"], old["list_posts"], old["title_labels"], datetime.fromisoformat(old["end"])
        http.close()
    else:
        try:
            hf = measure_homefeed(runner, hf_pages(Path(a.homefeed)))
            posts, labels = measure_lists(runner, end)
        finally:
            http.close()
    cf = Path(a.candidates) if a.candidates else out_root("fashion") / a.date / "select" / "candidates.json"
    cands = json.loads(cf.read_text(encoding="utf-8"))
    s = {"date": a.date, "end": end.isoformat(), **summarize(hf, posts, labels, end, runner.ops, cands, runner.today),
         "hf_posts": hf, "list_posts": posts, "title_labels": labels, "steps": runner.meter.dump()}
    (out / "freshness.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "freshness.md").write_text(to_markdown(s), encoding="utf-8")
    print(to_markdown(s))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
