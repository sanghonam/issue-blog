# -*- coding: utf-8 -*-
"""Stage 06 Step 3d — 대표 사진 선정: 통과 사진 중 가장 관련 있고 클릭할 만한 1장.

설계: docs/DESIGN.md Stage 6 (2026-12-29 변경)
1) 코드 점수: 주인공이 확인된 사진(설명 글·글자·기준 사진), 1~2명, 해상도, 정사각형 크롭 여유, 방송 화면·원문 사진 가점, 사용 이력 감점
2) 상위 MAX_SHOWN장을 모델(Haiku)에 한 번에 보여 주고 순위 → 1위가 대표, 2~3위는 대체 후보

사용법:
    python stages/stage06_images/pick_main.py --date 2026-12-29 --only i04
출력: out/{date}/images/{issue_id}_photos.json 의 main = {n, reason, alternatives, scores}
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

MAX_SHOWN = 4
PROMPT_VERSION = "pick-main-v1"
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
    out_dir = (Path(args.out_dir) if args.out_dir else ROOT / "out") / date_iso
    try:
        model = args.model or (load_config().settings.get("llm") or {}).get("qa_model") or "claude-haiku-5-5"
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
        doc["main"] = pick_main(doc["candidates"], issues[iid], call_fn or call_claude, model, store.use_count)
        write_json(path, doc)
        m = doc["main"]
        print(f"{iid}: 대표 {m['n']}번 (대체 {m['alternatives']}) — {m['reason']}")
    return code


if __name__ == "__main__":
    sys.exit(main())
