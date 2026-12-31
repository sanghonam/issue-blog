# -*- coding: utf-8 -*-
"""Stage 06 Step 3d — 대표 사진 선정: 통과 사진 중 가장 관련 있고 클릭할 만한 1장.

설계: docs/DESIGN.md Stage 6 (2026-12-29 변경)
1) 코드 점수: 주인공이 확인된 사진(설명 글·글자·기준 사진), 1~2명, 해상도, 정사각형 크롭 여유, 방송 화면·원문 사진 가점, 사용 이력 감점
2) 상위 MAX_SHOWN장을 모델(Haiku)에 한 번에 보여 주고 순위 → 1위가 대표, 2~3위는 대체 후보
3) 1:1로 자르기(2026-12-29 사용자): 순위대로 정사각형 자른 안(긴 쪽 앞·가운데·뒤)을 모델에 보여 주고,
   주인공 얼굴이 온전하고 글자만 남지 않은 안을 고른다. 쓸 만한 안이 없으면 다음 순위 사진으로 대표를 다시 고른다

사용법:
    python stages/stage06_images/pick_main.py --date 2026-12-29 --only i04
출력: out/{date}/images/{issue_id}_photos.json 의 main = {n, reason, alternatives, scores, square}
      자른 파일: out/{date}/images/{issue_id}_main_1x1.jpg (발행 때 대표 사진으로 이 파일을 올린다)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage06_images.store import ImageStore  # noqa: E402
from common.topic import cache_rel, current_topic, out_rel  # noqa: E402,F401  주제별 위치 (DESIGN §9.7)

MAX_SHOWN = 4
PROMPT_VERSION = "pick-main-v2"
SQUARE_TRIES = 4      # 1:1 자르기를 시험할 대표 후보 수 (순위 순)
SQUARE_SIDE = 1000    # 자른 사진 한 변 최대 px
SYSTEM = """너는 네이버 연예 블로그 편집자다. 글의 대표 사진(검색 결과·목록에 정사각형 썸네일로 보이는 첫 사진)을 고른다.
기준(앞쪽이 더 중요):
1. 이슈의 핵심 장면을 보여 준다(제목·요약과 직결)
2. 주인공의 얼굴·표정·감정이 잘 보여서 눌러 보고 싶다
3. 정사각형으로 가운데를 잘라도 주인공이 남는다
4. 여러 컷을 붙인 이미지, 글자가 화면을 많이 가린 이미지는 피한다
사진은 보낸 순서대로 번호 1부터다. 얼굴로 누구인지 판별하지 말고, 장면과 구도만 본다."""
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ranking": {"type": "array", "items": {"type": "integer"}},
        "reason": {"type": "string"},
    },
    "required": ["ranking", "reason"],
    "additionalProperties": False,
}


def score(c: dict[str, Any], use_count: int = 0) -> tuple[float, list[str]]:
    rv = c.get("review") or {}
    s, why = 0.0, []
    people = rv.get("people") or 0
    if rv.get("person") in ("pass", "caption", "ref"):
        s += 3
        why.append("주인공 확인 +3")
    if people == 1:
        s += 2
        why.append("1명 +2")
    elif people == 2:
        s += 1
        why.append("2명 +1")
    w, h = c.get("width") or 0, c.get("height") or 0
    if min(w, h) >= 800:
        s += 2
        why.append("짧은 변 800px↑ +2")
    elif min(w, h) >= 500:
        s += 1
        why.append("짧은 변 500px↑ +1")
    if w and h and max(w, h) / min(w, h) <= 1.6:
        s += 1
        why.append("정사각형 크롭 여유 +1")
    if rv.get("kind") == "방송화면":
        s += 1
        why.append("방송 화면 +1")
    if c.get("origin") == "article":
        s += 1
        why.append("원문 기사 사진 +1")
    if use_count:
        s -= 3 * use_count
        why.append(f"사용 {use_count}회 −{3 * use_count}")
    return s, why


def pick_main(cands: list[dict[str, Any]], issue: dict[str, Any], call_fn: Callable[..., Any], model: str,
              use_count: Callable[[str], int] = lambda sha: 0) -> dict[str, Any]:
    passed = [c for c in cands if (c.get("review") or {}).get("grade") == "P"]
    scene = [c for c in passed if (c.get("review") or {}).get("use") != "인물"]
    passed = scene or passed  # 대표 사진은 이번 장면 사진에서 먼저 고른다 (인물 사진은 장면 사진이 없을 때만)
    lead = [c for c in passed if not (c.get("review") or {}).get("related")]
    passed = lead or passed  # 대표 사진은 주인공 사진에서 (관련 인물 사진은 주인공 사진이 없을 때만, 2026-12-30)
    if not passed:
        return {"n": None, "reason": "통과 사진 없음", "alternatives": [], "scores": {}, "cost_usd": 0.0}
    scored = sorted(((score(c, use_count(c["sha256"])), c) for c in passed), key=lambda x: -x[0][0])
    top = [c for _, c in scored[:MAX_SHOWN]]
    scores = {c["n"]: {"score": sc, "why": why} for (sc, why), c in scored}
    user = (f"이슈 제목: {issue.get('title')}\n요약: {issue.get('summary')}\n주인공: "
            f"{(issue.get('headline_people') or [''])[0]}\n\n사진 {len(top)}장의 순위를 매겨라(대표로 좋은 순).\n"
            + "\n".join(f"{k}. {(c.get('review') or {}).get('desc') or ''}" for k, c in enumerate(top, start=1)))
    res = call_fn(system=SYSTEM, user=user, schema=SCHEMA, model=model, effort="low", images=[c["file"] for c in top])
    cost = res.cost_usd or 0.0
    order: list[dict[str, Any]] = []
    if res.ok and isinstance(res.data, dict):
        for k in res.data.get("ranking") or []:
            if isinstance(k, int) and 1 <= k <= len(top) and top[k - 1] not in order:
                order.append(top[k - 1])
        reason = res.data.get("reason") or ""
    else:
        reason = f"모델 판단 실패({res.error}) → 코드 점수 순"
    order += [c for c in top if c not in order]
    return {"n": order[0]["n"], "reason": reason, "alternatives": [c["n"] for c in order[1:3]],
            "shown": [c["n"] for c in top], "scores": scores, "model": model, "prompt_version": PROMPT_VERSION,
            "cost_usd": cost}


SQUARE_SYSTEM = """너는 네이버 연예 블로그 편집자다. 대표 사진을 정사각형 썸네일로 잘라 쓴다.
보낸 사진은 같은 사진을 서로 다른 위치에서 정사각형으로 자른 안들이다(번호 1부터).
쓸 만한 안: 주인공 얼굴이 잘리지 않고 온전히 보인다(이마·턱이 크게 잘리지 않음), 화면 대부분이 글자·자막이 아니다, 사람이 너무 작지 않다.
가장 좋은 안 번호를 best로. 쓸 만한 안이 하나도 없으면 best = 0. 얼굴로 누구인지 판별하지 말고 구도만 본다."""
SQUARE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"best": {"type": "integer"}, "reason": {"type": "string"}},
    "required": ["best", "reason"],
    "additionalProperties": False,
}


def square_crops(src: str, work: Path, stem: str) -> list[Path]:
    """정사각형 자른 안: 거의 정사각형이면 1개, 아니면 긴 쪽 앞·가운데·뒤 3개. 세로 사진의 '앞'은 위(얼굴이 주로 위)."""
    from PIL import Image

    work.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    with Image.open(src) as im:
        im = im.convert("RGB")
        w, h = im.size
        side = min(w, h)
        spare = max(w, h) - side
        spots = [0.5] if spare <= side * 0.05 else [0.0, 0.5, 1.0]
        if h > w and len(spots) == 3:
            spots = [0.0, 0.25, 0.5]  # 세로 사진: 아래쪽은 몸·바닥이라 위·위가운데·가운데
        for k, f in enumerate(spots, start=1):
            off = int(spare * f)
            box = (off, 0, off + side, side) if w >= h else (0, off, side, off + side)
            crop = im.crop(box)
            if side > SQUARE_SIDE:
                crop = crop.resize((SQUARE_SIDE, SQUARE_SIDE), Image.LANCZOS)
            path = work / f"{stem}_sq{k}.jpg"
            crop.save(path, "JPEG", quality=92)
            out.append(path)
    return out


def square_main(main_info: dict[str, Any], cands: list[dict[str, Any]], call_fn: Callable[..., Any], model: str,
                work: Path, iid: str) -> dict[str, Any]:
    """대표 → 1:1 자르기 검사. 대표가 안 되면 대체 후보·나머지 통과 사진 순으로 다시 고른다.

    반환: {ok, n, file, tried: [{n, best, reason}], cost_usd}. 어느 것도 쓸 만하지 않으면 ok=False, 1위 사진 가운데 자른 안."""
    by_n = {c["n"]: c for c in cands}
    order = [main_info.get("n")] + list(main_info.get("alternatives") or [])
    order += [n for n in (main_info.get("shown") or []) if n not in order]
    order = [n for n in order if n in by_n][:SQUARE_TRIES]
    tried, cost, fallback = [], 0.0, None
    for n in order:
        try:
            crops = square_crops(by_n[n]["file"], work / "square", f"{iid}_{n}")
        except Exception as e:  # noqa: BLE001 — 파일을 못 열면 다음 후보
            tried.append({"n": n, "best": 0, "reason": f"자르기 실패: {e}"})
            continue
        fallback = fallback or crops[len(crops) // 2]
        res = call_fn(system=SQUARE_SYSTEM, user=f"정사각형 안 {len(crops)}개 중 대표 썸네일로 가장 좋은 것은?",
                      schema=SQUARE_SCHEMA, model=model, effort="low", images=[str(p) for p in crops])
        cost += (res.cost_usd or 0.0) if res else 0.0
        best = res.data.get("best") if res and res.ok and isinstance(res.data, dict) else None
        reason = (res.data.get("reason") if res and res.ok and isinstance(res.data, dict) else f"검사 실패({getattr(res, 'error', None)})") or ""
        tried.append({"n": n, "best": best, "reason": reason})
        if isinstance(best, int) and 1 <= best <= len(crops):
            final = work / f"{iid}_main_1x1.jpg"
            final.write_bytes(crops[best - 1].read_bytes())
            return {"ok": True, "n": n, "file": str(final), "tried": tried, "cost_usd": cost}
    final = work / f"{iid}_main_1x1.jpg"
    if fallback:
        final.write_bytes(fallback.read_bytes())
    return {"ok": False, "n": order[0] if order else None, "file": str(final) if fallback else None,
            "tried": tried, "cost_usd": cost}


def main(argv: list[str] | None = None, *, call_fn: Callable[..., Any] | None = None) -> int:
    from common.config import load_config, resolve_date
    from common.jsonl import write_json
    from common.llm import call_claude

    ap = argparse.ArgumentParser(prog="stage06_pick_main", description="대표 사진 선정")
    ap.add_argument("--date", default="today")
    ap.add_argument("--only", action="append", help="없으면 images/selection.json의 글 쓸 이슈 전부")
    ap.add_argument("--model", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--images-dir", default=None)
    args = ap.parse_args(argv)
    date_iso = resolve_date(args.date).iso_date
    out_dir = (Path(args.out_dir) if args.out_dir else ROOT / out_rel(current_topic())) / date_iso
    try:
        llm_cfg = load_config().settings.get("llm") or {}
        model = args.model or llm_cfg.get("image_model") or llm_cfg.get("qa_model") or "claude-haiku-5-5"
    except Exception:  # noqa: BLE001
        model = args.model or "claude-haiku-5-5"
    issues = {i["id"]: i for i in json.loads((out_dir / "issues.json").read_text(encoding="utf-8")).get("issues") or []}
    store = ImageStore(args.images_dir) if args.images_dir else ImageStore()
    code = 0
    if not args.only:
        sel = out_dir / "images" / "selection.json"
        if not sel.is_file():
            print("--only가 없고 images/selection.json도 없음 (extract.py를 --only 없이 먼저)", file=sys.stderr)
            return 2
        args.only = json.loads(sel.read_text(encoding="utf-8")).get("posts") or []
    for iid in args.only:
        path = out_dir / "images" / f"{iid}_photos.json"
        if not path.is_file() or iid not in issues:
            print(f"{iid}: 사진 추출 결과 없음 (extract.py 먼저)", file=sys.stderr)
            code = 2
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        m = pick_main(doc["candidates"], issues[iid], call_fn or call_claude, model, store.use_count)
        if m.get("n") is not None:
            sq = square_main(m, doc["candidates"], call_fn or call_claude, model, out_dir / "images", iid)
            m["square"] = sq
            m["cost_usd"] = (m.get("cost_usd") or 0) + sq["cost_usd"]
            if sq["n"] != m["n"]:  # 잘랐을 때 못 쓰는 사진이라 대표를 다시 고름
                m["first_pick"] = m["n"]
                m["n"] = sq["n"]
        doc["main"] = m
        write_json(path, doc)
        note = ""
        if m.get("square"):
            note = " · 1:1 " + ("통과" if m["square"]["ok"] else "쓸 만한 안 없음(가운데 자름)")
            if m.get("first_pick") is not None:
                note += f" · 처음 고른 {m['first_pick']}번은 잘랐을 때 못 씀 → {m['n']}번으로 다시 고름"
        print(f"{iid}: 대표 {m['n']}번 (대체 {m['alternatives']}){note} — {m['reason']}")
    return code


if __name__ == "__main__":
    sys.exit(main())
