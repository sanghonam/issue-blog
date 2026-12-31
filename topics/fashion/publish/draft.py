# -*- coding: utf-8 -*-
"""패션 글(write/run.py 결과) → Stage 7 발행 초안 모양 (drafts/{NN}_{id}.json).

Stage 7(`stages/stage07_publish/run.py`)은 연예 초안 모양만 읽는다: {title, tags, highlights, bolds, blocks, label, review}.
- blocks: heading{text} · paragraph{lines} · image_slot{file}. 발행 코드가 paragraph 안을 읽기 단위로 나누고
  paragraph 사이에 빈 줄을 넣는다. 패션 글 문단(빈 줄로 나뉜 2~3줄)은 paragraph 하나씩으로 넘긴다.
- 사진 1번(대표)은 1:1로 자른 파일(main_file)을 쓴다.
- 마무리 앞 구분선은 패션 본문 규칙(§5 구분선 없음)이라 넣지 않는다 (role을 outro로 두지 않음).
- 사실 검수가 남긴 문장이 있으면 review에 B-14 F로 적어, Stage 7이 그 초안을 발행하지 않게 한다 (BLOCK_F).
"""
from __future__ import annotations

from typing import Any

from topics.fashion.write import checks as K


def photo_file(mat: dict[str, Any], no: int) -> str | None:
    if not 0 < no <= len(mat["photos"]):
        return None
    p = mat["photos"][no - 1]
    return (p.get("main_file") if no == 1 else None) or p["file"]


def to_draft(mat: dict[str, Any], w: dict[str, Any]) -> dict[str, Any]:
    d = w["data"]
    blocks: list[dict[str, Any]] = []
    for b in w["blocks"]:
        if b["kind"] == "photo":
            f = photo_file(mat, b["no"])
            if f:
                blocks.append({"type": "image_slot", "file": f})
        elif b["kind"] == "heading":
            # 소제목은 인용구 '버티컬 라인'(왼쪽 세로 막대) 모양 (2027-01-01 사용자 "왼쪽 세로 막대 적용해".
            # 근거: 홈판에 뜬 연예인 패션 글 인용구 74개 중 49개가 이 모양, docs/research/FASHION_AB_COMPARE.md)
            blocks.append({"type": "heading", "text": b["text"], "style": "quote_line"})
        elif b["kind"] in ("text", "info"):
            for para in K.paragraphs(b["lines"]):
                blocks.append({"type": "paragraph", "lines": para, **({"role": "info"} if b["kind"] == "info" else {})})
    qa = w.get("qa") or {}
    left = [e for e in w["check"]["errors"]]
    items = [{"id": "B-14", "grade": "F", "reason": e} for e in left if e.startswith(("없는 사실", "사진과 다름"))]
    items += [{"id": "CHK", "grade": "W", "reason": e} for e in left if not e.startswith(("없는 사실", "사진과 다름"))]
    return {"id": mat["id"], "topic": "fashion", "title": w["title"], "tags": d.get("tags") or [],
            "highlights": K.product_highlight(mat, d), "bolds": d.get("bolds") or [],
            "label": f"{mat['person']} {mat['item']}", "type": mat["type"], "blocks": blocks,
            "review": {"items": items, "qa_model": qa.get("model"), "qa_version": qa.get("prompt_version")},
            "prompt_version": w.get("prompt_version"), "cost_usd": w.get("cost_usd")}
