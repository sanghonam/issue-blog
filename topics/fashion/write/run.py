# -*- coding: utf-8 -*-
"""스타 패션 글쓰기 실행기 (F1~F3 → 사진 → 글). 발행은 하지 않는다.

    python -X utf8 topics/fashion/write/run.py --date 2026-12-30 \
        --candidates out/fashion/2026-12-30/select_f2set/candidates.json \
        --photos out/fashion/2026-12-30/photos/photos.json --ids f01,f04
결과: out/fashion/{date}/write/{id}.json · {id}.md(초안, 출처 포함) · preview.html(사진과 같이 보기)
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from topics.fashion.write import checks as K
from topics.fashion.write import qa as QA  # noqa: E402
from topics.fashion.write import title_qa as TQ  # noqa: E402
from topics.fashion.write.prompt import PROMPT_VERSION, WRITER_SCHEMA, build_system_prompt, build_user_message, target_length  # noqa: E402

MAX_FIX = 3  # 검사·사실 검수에서 errors가 나오면 이유를 붙여 다시 쓰게 한다 (2026-12-30 2 → 3: 길이를 채우면 사실 검수에 새로 걸려 2번으로 모자람)


def build_material(c: dict[str, Any], ph: dict[str, Any], today: date,
                   excerpts: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """F2 후보 + 사진 결과 → 글쓰기 재료. 사진 번호 1 = 대표(1:1)."""
    from topics.fashion.select.run import shop_price
    m1 = c.get("m1") or {}
    kept = [p for p in ph["photos"] if not p.get("reject") and p.get("use") != "상품 확인용 (모델 화보)"]
    kept.sort(key=lambda p: (p.get("pick") or {}).get("rank", 99))   # 사진 고르기 순서대로 (없으면 원래 순서)
    main_n = (ph.get("main") or {}).get("n")
    main = next((p for p in kept if p["n"] == main_n), None)
    order = ([main] if main else []) + [p for p in kept if p is not main]
    order = [p for p in order if p.get("use") != "보탬 사진"] + [p for p in order if p.get("use") == "보탬 사진"]  # 보태는 사진은 맨 뒤 번호
    photos = []
    for k, p in enumerate(order, 1):
        cl = p.get("classify") or {}
        photos.append({"no": k, "use": p["use"], "desc": (cl.get("reason") or "")[:160], "file": p["file"],
                       "main_file": (ph.get("main") or {}).get("file") if k == 1 else None,
                       "src": p.get("src"), "blog": p.get("blog"), "origin": p.get("origin"), "post_url": p.get("post_url"),
                       **({"event": p["extra"]["event"], "outfit": p["extra"].get("outfit")} if p.get("use") == "보탬 사진" else {})})
    price = c.get("price") or {}
    if c.get("type") == "정보형" and c.get("m2") and not price.get("status"):
        price = shop_price(c["m2"], m1, today)  # 판매 상태가 생기기 전 후보
    return {"id": c["id"], "type": c.get("type"), "person": c["person"], "item": c["item"],
            "scene": re.sub(r"\s*\([^)]*B\d[^)]*\)", "", c.get("scene_used") or c.get("scene") or ""), "scene_date": m1.get("scene_date"),
            "brand": m1.get("brand") if c.get("type") == "정보형" else None, "brands_seen": m1.get("brands_seen") or [],
            "price": price if c.get("type") == "정보형" else {}, "photos": photos, "excerpts": excerpts or []}


def blog_excerpts(c: dict[str, Any], posts_dir: Path, limit: int = 3, chars: int = 1200) -> list[dict[str, Any]]:
    """같은 장면이라고 확인한 블로그 글 본문 앞부분 (캐시에서만 읽음)."""
    from topics.fashion.photos.collect import scene_sources
    from topics.fashion.select.run import post_text
    out = []
    for s in scene_sources(c):
        bid, log_no = s["url"].rstrip("/").rsplit("/", 2)[-2:]
        f = posts_dir / f"{bid}_{log_no}.html"
        if f.exists():
            txt, _ = post_text(f.read_text(encoding="utf-8", errors="ignore"))
            if txt.strip():
                out.append({"블로그": bid, "본문": txt[:chars]})
        if len(out) >= limit:
            break
    return out


def write_one(mat: dict[str, Any], llm: Callable[..., Any], model: str, rng: random.Random | None = None, effort: str = "low",
              log: Callable[[str], None] = print, qa_model: str | None = QA.QA_MODEL) -> dict[str, Any]:
    """쓰기 → 코드 검사 → (통과하면) 사실 검수. 어디서든 걸리면 이유를 붙여 다시 쓴다 (합쳐서 MAX_FIX번).
    qa_model=None이면 사실 검수를 건너뛴다."""
    system, user = build_system_prompt(), build_user_message(mat, rng)
    tries, cost = [], 0.0
    for k in range(MAX_FIX + 1):
        res = llm(system=system, user=user, schema=WRITER_SCHEMA, model=model, effort=effort, timeout=600)
        cost += getattr(res, "cost_usd", 0.0) or 0.0
        if not res.ok:
            return {"ok": False, "error": res.error, "cost_usd": cost}
        d = res.data
        blocks = K.assemble(d, mat)
        body = "\n".join(K.body_lines(blocks))
        best, rows = K.pick_title(d["title_candidates"], mat, body)
        tqa = None
        if qa_model:  # 제목 읽어 보기: 어색하면 탈락, 누르고 싶은 정도를 점수에 더함 (2027-01-01 사용자)
            tqa = TQ.review(rows, mat, llm)
            cost += tqa["cost_usd"]
            best = K.best_of(rows, mat)
        chk = K.body_check(d, blocks, mat)
        if best is None:
            chk["errors"].append("제목 후보가 모두 탈락")
        elif k < MAX_FIX and (best.get("read") or {}).get("click", 5) <= 3:
            # 2027-01-01 사용자 "후킹이 부족해": 가장 나은 후보도 누르고 싶은 정도가 3 이하면 제목을 다시 쓰게 한다 (마지막 시도에서는 그대로 받음)
            chk["errors"].append(f"제목 후킹 부족: 가장 나은 후보 '{best['text']}'도 {best['read']['click_why']}. "
                                 + ("TITLE_RULES §1대로 가격 반전·비교·판매 상황·브랜드 단서 중 재료에 있는 것으로 제목 후보 3개를 새로 써라"
                                    if mat.get("type") == "정보형" else
                                    "TITLE_RULES §1대로 사진·재료에서 가장 눈길 가는 점(숨은 디테일·비교·반전)으로 제목 후보 3개를 새로 써라. 지난 후보와 다른 꼴로"))
        qa = None
        if not chk["errors"] and qa_model:
            qa = QA.fact_qa(blocks, mat, llm, qa_model)
            cost += qa["cost_usd"]
            chk["errors"] += QA.as_errors(qa)
        tries.append({"errors": chk["errors"]})
        if not chk["errors"] or k == MAX_FIX:
            break
        log(f"  {mat['id']}: 검사 {len(chk['errors'])}건 → 고쳐 쓰게 함" + (f" (사실 {len(qa['issues'])}건)" if qa and qa["issues"] else ""))
        # 지난 답을 같이 주고 고칠 곳만 고치게 한다 (처음부터 다시 쓰게 하면 매번 비슷하게 짧았다, 2026-12-30)
        fix = chk["errors"] + [f"제목 '{r['text']}': {', '.join(r['fail'])}" for r in rows if r["fail"]]
        lo = target_length(len(mat["photos"]))[0]
        if any("짧음" in e for e in chk["errors"]):
            fix.append(f"길이: 지금 {chk['chars'][0]}자라 최소 {lo - chk['chars'][0] + 30}자를 더 써야 한다. 지난 답의 문단은 살리고, "
                       "사진 블록마다 1~2줄씩 더해 채워라 (그 사진의 색·소재·실루엣, 머리·액세서리, 장면). 사진 없는 글은 붙이지 않는다. 재료에 없는 사실은 쓰지 않는다")
        user = (build_user_message(mat, rng) + "\n\n<지난 답>\n" + json.dumps(d, ensure_ascii=False)
                + "\n</지난 답>\n\n지난 답에서 아래가 규칙에 어긋났다. 지난 답을 바탕으로 이것만 고쳐서 전체를 다시 내라:\n- " + "\n- ".join(fix))
    return {"ok": True, "prompt_version": PROMPT_VERSION, "model": model, "cost_usd": round(cost, 4), "tries": tries,
            "title": best["text"] if best else d["title_candidates"][0]["text"], "title_rows": rows, "data": d,
            "blocks": blocks, "check": chk, "qa": qa, "title_qa": tqa}


# ------------------------------------------------------------------ 보여 주기
def _thumb(path: str, side: int = 560) -> str:
    from PIL import Image
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((side, side * 2))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=78)
        return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
    except Exception:
        return ""


def _mark(line: str, d: dict[str, Any]) -> str:
    """발행 코드(stage07 mark_lines)처럼 글 전체에서 처음 한 번만 칠한다. d["_used"]에 칠한 구절을 모은다."""
    used = d.setdefault("_used", set())
    s = html.escape(line)
    for tag, phrases in (("mark", d.get("_hl") or d.get("highlights") or []), ("b", d.get("bolds") or [])):
        for h in phrases:
            if (tag, h) in used or html.escape(h) not in s:
                continue
            s = s.replace(html.escape(h), f"<{tag}>{html.escape(h)}</{tag}>", 1)
            used.add((tag, h))
    return s


def to_markdown(mat: dict[str, Any], w: dict[str, Any]) -> str:
    d = w["data"]
    L = [f"# {w['title']}", "", f"- 글감 {mat['id']} · {mat['type']} · {mat['person']} {mat['item']} · 장면: {mat['scene']}",
         f"- 모델 {w['model']} · {w['prompt_version']} · ${w['cost_usd']} · 고쳐 쓰기 {len(w['tries']) - 1}번", "",
         "## 제목 후보", "", "| 타입 | 후보 | 점수 | 탈락 이유 |", "|---|---|---|---|"]
    for r in w["title_rows"]:
        L.append(f"| {r['type']} | {r['text']} | {r['total']} {r['score']} | {', '.join(r['fail'])} |")
    L += ["", "## 본문", ""]
    for b in w["blocks"]:
        if b["kind"] == "photo":
            p = mat["photos"][b["no"] - 1] if 0 < b["no"] <= len(mat["photos"]) else {}
            L.append(f"[사진 {b['no']}: {p.get('use', '?')}]")
        elif b["kind"] == "heading":
            L.append(f"> {b['text']}")
        else:
            L += [ln for ln in b["lines"]]
        L.append("")
    L += ["태그: " + " ".join("#" + t for t in d["tags"]), "", "## 검사",
          *[f"- ❌ {e}" for e in w["check"]["errors"]], *[f"- ⚠️ {x}" for x in w["check"]["warnings"]],
          "", "## 사진 출처 (초안에만, 발행 글에는 넣지 않음)", ""]
    L += [f"- {p['no']}. {p['use']} · {p.get('origin')} {p.get('blog')} {p.get('post_url') or p.get('src') or ''}" for p in mat["photos"]]
    return "\n".join(L) + "\n"


def to_html(items: list[tuple[dict[str, Any], dict[str, Any]]]) -> str:
    css = """body{font-family:'Malgun Gothic',sans-serif;background:#f3f3f3;margin:0;padding:20px;color:#222}
.wrap{display:flex;gap:24px;flex-wrap:wrap;justify-content:center}.post{background:#fff;width:440px;padding:22px 18px;border-radius:10px;box-shadow:0 1px 4px #0002}
.meta{width:440px;font-size:13px;background:#fff;border-radius:10px;padding:14px 16px;box-shadow:0 1px 4px #0002;align-self:flex-start}
h1{font-size:20px;line-height:1.4;margin:4px 0 14px}.post img{width:100%;border-radius:4px;margin:6px 0}.sq{aspect-ratio:1/1;object-fit:cover}
p{text-align:center;margin:0 0 26px;line-height:2.0;font-size:16px}.q{border-left:3px solid #999;margin:18px 10px;padding:6px 12px;color:#333;text-align:center;font-weight:bold}
.info{background:#fafafa;border:1px solid #e3e3e3;border-radius:6px;padding:10px 14px;margin:14px 0;font-size:14px;line-height:1.8}
mark{background:#fff8b2}.tags{color:#0a6ebd;font-size:13px;margin-top:16px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:4px;font-size:12px;vertical-align:top}
.fail{color:#a33}.best{background:#e8f6ea}"""
    H = [f'<!DOCTYPE html><html lang="ko"><meta charset="utf-8"><title>패션 시험 글</title><style>{css}</style><body>']
    for mat, w in items:
        d = {**w["data"], "_hl": K.product_highlight(mat, w["data"])}
        H.append('<div class="wrap"><div class="post">' + f"<h1>{html.escape(w['title'])}</h1>")
        for b in w["blocks"]:
            if b["kind"] == "photo":
                if 0 < b["no"] <= len(mat["photos"]):
                    p = mat["photos"][b["no"] - 1]
                    src = _thumb(p.get("main_file") or p["file"])
                    H.append(f'<img src="{src}"' + (' class="sq"' if b["no"] == 1 else "") + ">")
            elif b["kind"] == "heading":
                H.append(f'<div class="q">{html.escape(b["text"])}</div>')
            elif b["kind"] == "info":
                H.append('<div class="info">' + "<br>".join(_mark(x, d) for x in b["lines"]) + "</div>")
            else:  # 문단마다 <p>, 문단 사이·블록 사이 빈 줄 (실제 블로그처럼)
                H.append("".join("<p>" + "<br>".join(_mark(x, d) for x in para) + "</p>" for para in K.paragraphs(b["lines"])))
        H.append('<div class="tags">' + " ".join("#" + html.escape(t) for t in d["tags"]) + "</div></div>")
        H.append(f'<div class="meta"><b>{mat["id"]} · {mat["type"]}</b> · {html.escape(mat["person"])} {html.escape(mat["item"])}<br>'
                 f'장면: {html.escape(mat["scene"] or "")}<br>본문 {w["check"]["chars"][0]}자 · 사진 {len(mat["photos"])}장 · ${w["cost_usd"]}'
                 '<h3>제목 후보</h3><table><tr><th>타입</th><th>후보</th><th>점수</th></tr>')
        for r in w["title_rows"]:
            cls = "best" if r["text"] == w["title"] else ""
            H.append(f'<tr class="{cls}"><td>{r["type"]}</td><td>{html.escape(r["text"])}</td><td>{r["total"]}'
                     + (f'<div class="fail">탈락: {html.escape(", ".join(r["fail"]))}</div>' if r["fail"] else
                        f'<div>{html.escape(str(r["score"]))}</div>') + "</td></tr>")
        qa = w.get("qa") or {}
        qa_line = (f"<div>사실 검수 ({qa.get('model')}): 마지막 판에서 {len(qa.get('issues') or [])}건 · 다시 쓴 횟수 {len(w.get('tries') or []) - 1}</div>"
                   if qa else "<div>사실 검수 안 함</div>")
        H.append("</table><h3>검사</h3>" + qa_line + ("".join(f'<div class="fail">❌ {html.escape(e)}</div>' for e in w["check"]["errors"]) or "<div>오류 없음</div>")
                 + "".join(f"<div>⚠️ {html.escape(x)}</div>" for x in w["check"]["warnings"]) + "</div></div><hr>")
    return "\n".join(H) + "</body></html>"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--photos", required=True)
    ap.add_argument("--ids", required=True)
    ap.add_argument("--parallel", type=int, default=3, help="같이 쓸 글 수")
    ap.add_argument("--effort", default="low", help="글쓰기 생각 깊이 (low | medium). 비교 시험용, 기본 low")
    ap.add_argument("--out", default=None)
    ap.add_argument("--model", default="claude-opus-5-6")  # 2026-12-31 사용자 "Opus 5.6으로 픽스": 5.5·Sonnet 5.6과 같은 글감으로 비교한 뒤 정함 (STEP 35)
    a = ap.parse_args(argv)
    from common.llm import call_claude
    from common.topic import cache_root, out_root
    today = date.fromisoformat(a.date)
    out = Path(a.out) if a.out else out_root("fashion") / a.date / "write"
    out.mkdir(parents=True, exist_ok=True)
    cands = {c["id"]: c for c in json.loads(Path(a.candidates).read_text(encoding="utf-8"))}
    f2 = Path(a.candidates).with_name("candidates_f2.json")  # m2(쇼핑 판정)가 따로 남은 경우
    if f2.exists():
        for c in json.loads(f2.read_text(encoding="utf-8")):
            if c["id"] in cands:
                cands[c["id"]].setdefault("m2", c.get("m2"))
                cands[c["id"]].setdefault("claims", c.get("claims"))
    photos = {r["id"]: r for r in json.loads(Path(a.photos).read_text(encoding="utf-8"))["items"]}
    from topics.fashion.photos.run import fill_read
    ids = [x.strip() for x in a.ids.split(",") if x.strip()]

    def one(i: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        c = cands[i]
        fill_read(c, Path(a.candidates).parent / "browser_blogsearch_by_url.json")
        mat = build_material(c, photos[i], today, blog_excerpts(c, cache_root("fashion") / "select" / "posts"))
        print(f"{i} {c['person']} {c['item']} ({mat['type']}): 사진 {len(mat['photos'])}장, 발췌 {len(mat['excerpts'])}개", flush=True)
        t0 = time.time()
        w = write_one(mat, call_claude, a.model, random.Random(i), effort=a.effort)
        if not w["ok"]:
            print(f"  {i} 실패: {w['error']}", flush=True)
            return None
        (out / f"{i}.json").write_text(json.dumps({"material": mat, "write": w}, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / f"{i}.md").write_text(to_markdown(mat, w), encoding="utf-8")
        print(f"  {i} 제목: {w['title']}  (본문 {w['check']['chars'][0]}자, 오류 {len(w['check']['errors'])}, ${w['cost_usd']},"
              f" {round(time.time() - t0)}초)", flush=True)
        return mat, w

    # 글감끼리 서로 상관없어 같이 쓴다 (2026-12-30 사용자 "동시에 처리 가능한 것들을 묶어서 시간 단축하자"). 순서는 ids 그대로
    with ThreadPoolExecutor(max_workers=max(1, min(a.parallel, len(ids) or 1))) as ex:
        items = [x for x in ex.map(one, ids) if x]
    (out / "preview.html").write_text(to_html(items), encoding="utf-8")
    print(out / "preview.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
