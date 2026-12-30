# -*- coding: utf-8 -*-
"""Stage 05 writer — 재료(material) 1개 → 포스트 초안 1편 (③ Writer, claude -p 1회).

설계: docs/DESIGN.md §5 Stage 5 · 제목 topics/entertain/write/TITLE_RULES.md · 본문 …/BODY_RULES.md

- 시스템 프롬프트: 고정 지시 + TITLE_RULES.md·BODY_RULES.md 전문 (파일에서 읽음 → 규칙 문서가 곧 프롬프트)
- user 메시지: 재료 JSON (이슈 정보·원문 발췌·따옴표 발언·key_facts) + 확보한 사진 목록(Stage 6, 2026-12-29 이미지 먼저)
  → Writer는 블록마다 사진 번호를 고르고 그 사진에 맞는 문단을 쓴다. 1번 = 대표 사진(고정)
- LLM 출력(스키마 강제) → 코드가 블록 순서대로 조립 → 미리보기 .md 렌더
"""
from __future__ import annotations

import json
import os
import random
import re
from pathlib import Path
from typing import Any, Callable

# 프롬프트·스키마·이모지 후보·태그 수 같은 글쓰기 값은 주제 몫 (DESIGN §9.3) — 여기서는 다시 내보내기만
from topics.entertain.write.prompt import (  # noqa: E402,F401
    BASE_INSTRUCTIONS,
    BOLD_MAX,
    EMOJI_PLACES,
    EMOJI_POOL,
    HIGHLIGHT_MAX,
    LINES,
    MAX_BODY_PHOTOS,
    MOODS,
    PROMPT_VERSION,
    ROOT,
    RULE_FILES,
    TAG_MAX,
    TITLE_TYPES,
    WRITER_SCHEMA,
    build_system_prompt,
)


def emoji_plan(tone: Any, rng: random.Random | None = None) -> dict[str, Any] | None:
    """글마다 이모지 개수·자리·후보 순서를 무작위로 (2026-12-30 사용자: 자리가 늘 같고 마지막은 늘 👏).
    LLM에 맡기면 도입 끝·마무리 👏로 굳어서 코드가 정해 준다. heavy면 None(이모지 없음)."""
    if tone == "heavy":
        return None
    rng = rng or random.Random()
    n = rng.choice([1, 2])  # 2026-12-30: 1~2개 (다른 연예 글 이모지 중앙값 0개, 우리는 3개)
    places = sorted(rng.sample(range(len(EMOJI_PLACES)), n))
    pool = EMOJI_POOL[:]
    rng.shuffle(pool)
    return {"개수": n, "자리": [EMOJI_PLACES[k] for k in places], "후보(앞쪽 우선)": pool[:6]}


def build_user_message(material: dict[str, Any], post_date: str, rng: random.Random | None = None) -> str:
    payload = {
        "포스트 작성일": post_date,
        "이슈": {k: material.get(k) for k in ("title", "summary", "key_points", "status", "tone", "event_type",
                                              "headline_people", "people", "groups", "works", "time_range")},
        "핵심 사실": material.get("key_facts") or [],
        "따옴표 발언": [q["text"] for q in material.get("quotes") or []],
        "사진 목록": [
            {"번호": p["no"], "종류": p.get("kind"), "용도": "인물 사진(이번 장면 아님)" if p.get("use") == "인물" else "이번 장면",
             "설명": p.get("desc"), "사진 속 글자": p.get("visible_text") or "",
             "기사 사진 설명": p.get("caption") or "", **({"대표": True} if p["no"] == 1 else {}),
             **({"사진 속 인물": p["related"]} if p.get("related") else {})}  # 관련 인물 사진 → 그 사람 문단 옆에
            for p in material.get("photos") or []
        ],
        "원문 발췌": [
            {"번호": e["n"], "종류": "뉴스" if e["type"] == "news" else "블로그", "출처": e["source"],
             "제목": e["title"], "시각": e["published_at"], "본문": e["text"]}
            for e in material.get("excerpts") or []
        ],
        "이번 글 이모지": emoji_plan(material.get("tone"), rng) or "없음(무거운 이슈)",
    }
    return "아래 재료로 포스트 1편을 써라.\n\n" + json.dumps(payload, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
# 조립
# ---------------------------------------------------------------------------


def _clean_note(note: Any) -> str:
    """LLM이 '[이미지: …]' 형식까지 써 오는 경우 껍데기를 벗긴다."""
    text = " ".join(str(note or "").split())
    while True:
        m = re.fullmatch(r"\[\s*이미지\s*:\s*(.*)\]", text)
        if not m:
            return text
        text = m.group(1).strip()


def _line_pieces(h: str, lines: list[str]) -> list[str]:
    """구절이 두·세 줄에 걸쳐 있으면 줄마다 나눈 조각들(예: '이제 함께 축하해 줄' / '2명이 있다').
    편집기는 줄을 넘겨 칠하면 다음 줄로 번져서, 줄마다 따로 칠해 발언 전체가 칠해져 보이게 한다 (2026-12-30 사용자)."""
    for span in (2, 3):
        for k in range(len(lines) - span + 1):
            joined = " ".join(lines[k:k + span])
            if h not in joined:
                continue
            start, end = joined.index(h), joined.index(h) + len(h)
            pieces, pos = [], 0
            for ln in lines[k:k + span]:
                a, b = max(start, pos), min(end, pos + len(ln))
                if b > a and joined[a:b].strip():
                    pieces.append(joined[a:b].strip())
                pos += len(ln) + 1
            return [p for p in pieces if len(p) >= 2]
    return []


def _highlights(raw: Any, blocks: list[dict[str, Any]], limit: int = 4) -> list[str]:
    """형광펜·굵게 구절: 본문 한 줄 안에 글자 그대로 있는 것만(두 줄에 걸치면 긴 쪽 조각), 중복 없이 최대 limit개."""
    lines = [ln for b in blocks if b.get("type") == "paragraph" for ln in b.get("lines") or []]
    out: list[str] = []
    groups = 0
    for h in raw or []:
        if groups >= limit:
            break
        h = " ".join(strip_marks(str(h)).split()) if isinstance(h, str) else ""
        if h and not any(h in ln for ln in lines):
            pieces = [p for p in _line_pieces(h, lines) if p not in out] if len(h) <= 40 else []
            if pieces:
                out.extend(pieces)
                groups += 1
            continue
        if 2 <= len(h) <= 20 and h not in out and any(h in ln for ln in lines):
            out.append(h)
            groups += 1
    return out


_QUOTE_CH = re.compile(r'["“”]')


def _complete_sentences(hl: list[str], blocks: list[dict[str, Any]], max_lines: int = 3) -> list[str]:
    """형광펜이 문장 중간 줄에서 끝나면 그 문장 끝 줄까지 늘린다 (2026-12-30 사용자: '평소 좋아하는 최민수를'만
    칠해지고 다음 줄 '따라 해 본 것이라고 밝혔는데요'가 빠져 어중간함). 문장이 max_lines줄을 넘거나
    문장에 따옴표가 있으면 늘리지 않는다."""
    from stages.stage05_render.checks import sentences
    out = list(hl)
    for b in blocks:
        if b.get("type") != "paragraph":
            continue
        for sent in sentences([ln for ln in b.get("lines") or [] if str(ln).strip()]):
            if len(sent) > max_lines:
                continue
            hit = [i for i, ln in enumerate(sent) if any(h in ln for h in hl)]
            if not hit:
                continue
            extra = sent[hit[-1] + 1:]
            if extra and not any(_QUOTE_CH.search(ln) for ln in sent):  # 따옴표 발언 문장은 늘리지 않음
                out.extend(ln.strip() for ln in extra if ln.strip() not in out)
    return out


def _similar_lines(lost: str, lines: list[str], min_ratio: float = 0.5, margin: float = 0.1) -> list[str]:
    """고치기로 문장이 바뀌어 사라진 형광펜 구절과 가장 비슷한 한두 줄. 따옴표가 든 줄은 뺀다.
    가장 비슷한 것이 min_ratio 이상이고, 겹치지 않는 다음 후보보다 margin 이상 앞설 때만 (2026-12-30 사용자:
    '못 견디고 먼저 귀가했지만' → '버티지 못하고 / 먼저 집에 갔는데요'로 바뀌자 엉뚱한 발언 조각이 칠해짐)."""
    import difflib
    cands = []
    for k in range(len(lines)):
        for span in (1, 2):
            win = lines[k:k + span]
            if len(win) < span or any(_QUOTE_CH.search(ln) for ln in win):
                continue
            r = difflib.SequenceMatcher(None, lost, " ".join(win)).ratio()
            cands.append((r, k, span))
    if not cands:
        return []
    cands.sort(reverse=True)
    best, k0, s0 = cands[0]
    rest = [r for r, k, s in cands[1:] if k + s <= k0 or k >= k0 + s0]  # 겹치지 않는 후보
    if best < min_ratio or (rest and best - rest[0] < margin):
        return []
    return [ln for ln in lines[k0:k0 + s0] if 2 <= len(ln) <= 20]


def recheck_marks(draft: dict[str, Any]) -> None:
    """검수·고치기 뒤 형광펜·굵게 구절을 본문과 다시 맞춘다. 고치기가 문장을 바꿔 구절이 사라지면 뺀다.
    형광펜이 하나도 안 남으면 사라진 구절과 가장 비슷한 한두 줄을 칠하고, 그런 줄이 없으면 칠하지 않는다.
    따옴표 발언 조각은 칠하지 않는다 (BODY_RULES '따옴표 발언은 칠하지 않는다', 2026-12-30 사용자.
    이전: 첫 따옴표 발언의 한 줄 조각을 칠함 → 줄 끝에서 잘린 반쪽 발언이 칠해짐)."""
    blocks = draft.get("blocks") or []
    hl = _highlights(draft.get("highlights"), blocks, limit=HIGHLIGHT_MAX)
    draft["bolds"] = [b for b in _highlights(draft.get("bolds"), blocks, limit=BOLD_MAX + len(hl)) if b not in hl][:BOLD_MAX]
    if not hl:
        lines = [ln for b in blocks if b.get("type") == "paragraph" for ln in b.get("lines") or []]
        for lost in draft.get("highlights") or []:
            lost = " ".join(strip_marks(str(lost)).split())
            got = [x for x in _similar_lines(lost, lines) if not any(x in b or b in x for b in draft["bolds"])]
            if got:
                hl = got
                break
    draft["highlights"] = _complete_sentences(hl, blocks)


def _mark(line: str, highlights: list[str], bolds: list[str] = ()) -> str:
    for h in highlights:
        if h in line:
            line = line.replace(h, f"=={h}==", 1)
    for b in bolds:
        if b in line:
            line = line.replace(b, f"**{b}**", 1)
    return line


_MD_MARK = re.compile(r"\*\*|==|__")  # 모델이 본문에 쓴 마크다운 굵게·형광펜 표시 (2026-12-30 시험: '**18년 만**'이 글자 그대로 저장됨)


def strip_marks(text: str) -> str:
    return _MD_MARK.sub("", text)


def _clean_lines(lines: Any) -> list[str]:
    return [" ".join(strip_marks(str(x)).split()) for x in (lines or []) if isinstance(x, str) and strip_marks(x).strip()]


def photo_fields(p: dict[str, Any]) -> dict[str, Any]:
    return {"photo_no": p["no"], "photo_n": p.get("n"), "file": p.get("file"), "credit": p.get("credit"),
            "sha256": p.get("sha256"), "desc": p.get("desc")}


def photos_from_extract(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Stage 6 `{issue}_photos.json` → Writer 사진 목록. 1번 = 대표 사진, 나머지는 통과 사진(후보 번호 순)."""
    passed = [c for c in doc.get("candidates") or [] if (c.get("review") or {}).get("grade") == "P"]
    main_n = (doc.get("main") or {}).get("n")
    passed.sort(key=lambda c: c.get("n") != main_n)
    square = ((doc.get("main") or {}).get("square") or {}).get("file")  # 대표는 1:1로 자른 파일 (2026-12-29)
    out = []
    for k, c in enumerate(passed, start=1):
        rv = c.get("review") or {}
        file = square if (c.get("n") == main_n and square and Path(square).is_file()) else c.get("file")
        out.append({"no": k, "n": c.get("n"), "sha256": c.get("sha256"), "file": file,
                    "credit": (c.get("credit") or f"사진={c.get('site')}") + (" (자료 사진)" if rv.get("use") == "인물" else ""),
                    "use": rv.get("use") or "장면", "kind": rv.get("kind"), "desc": rv.get("desc"),
                    "visible_text": rv.get("visible_text"), "caption": c.get("caption"),
                    **({"related": rv["related"]} if rv.get("related") else {})})
    return out


def assemble_draft(data: dict[str, Any], material: dict[str, Any], *, date: str, model: str | None) -> dict[str, Any]:
    """LLM 출력 → 블록 목록 (대표 이미지 → 인용구 → 도입 → [이미지+문단]×N → 마무리 → 출처 → 태그).

    사진 목록이 있으면 image_slot에 사진(file·credit)을 채운다. 없는 번호·중복·대표 재사용은 사진 없이 두고 photo_issues에 남긴다.
    """
    photos = {p["no"]: p for p in material.get("photos") or []}
    used: set[int] = set()
    issues: list[str] = []
    candidates = [
        {"text": " ".join(str(c.get("text", "")).split()), "type": c.get("type"), "hidden_answer": c.get("hidden_answer") or "",
         "score": None, "rejected": None}
        for c in (data.get("title_candidates") or []) if isinstance(c, dict) and str(c.get("text", "")).strip()
    ]
    label = " ".join(str(data.get("label") or "").split())
    blocks: list[dict[str, Any]] = [{"type": "image_slot", "note": _clean_note(data.get("main_image_note")) or "대표 이미지", "main": True}]
    if 1 in photos:
        blocks[0].update(photo_fields(photos[1]))
        used.add(1)
    if label:
        blocks.append({"type": "quote", "text": label})
    intro = _clean_lines(data.get("intro_lines"))
    if intro:
        blocks.append({"type": "paragraph", "role": "intro", "lines": intro})
    mood = data.get("mood") if data.get("mood") in MOODS else None
    sticker = None  # 스티커는 넣지 않음 (2026-12-30 사용자: 다른 연예 글은 21%만 씀, 우리는 80%)
    n_sec = 0
    for sec in data.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        heading = " ".join(str(sec.get("heading") or "").split()).rstrip(".")
        if heading:
            blocks.append({"type": "heading", "text": heading})
        slot = {"type": "image_slot", "note": _clean_note(sec.get("image_note"))}
        no = sec.get("photo_no")
        if photos:
            if isinstance(no, int) and no in photos and no not in used:
                slot.update(photo_fields(photos[no]))
                used.add(no)
            else:
                if isinstance(no, int) and no != 0:
                    issues.append(f"사진 {no}번: " + ("이미 씀" if no in used else "목록에 없음"))
                slot = None  # 사진 없는 블록은 글만
        if slot:
            blocks.append(slot)
        lines = _clean_lines(sec.get("lines"))
        if lines:
            blocks.append({"type": "paragraph", "role": "body", "lines": lines})
        n_sec += 1
        if sticker and data.get("sticker_after") == n_sec:
            blocks.append({"type": "sticker", "mood": sticker})
            sticker = None
    outro = _clean_lines(data.get("outro_lines"))
    if outro:
        blocks.append({"type": "paragraph", "role": "outro", "lines": outro})
    if sticker:  # sticker_after가 0이거나 범위 밖이면 마무리 뒤
        blocks.append({"type": "sticker", "mood": sticker})
    refs = material.get("references") or {}
    items = [{"text": f"{r['source']} 기사", "url": r.get("url")} for r in refs.get("news") or []] + \
            [{"text": f"{r['source']} 글", "url": r.get("url")} for r in refs.get("blogs") or []]
    if items:
        blocks.append({"type": "sources", "items": items})
    tags = [t.strip().lstrip("#").replace(" ", "") for t in (data.get("tags") or []) if isinstance(t, str) and t.strip()]
    tags = list(dict.fromkeys(t for t in tags if t))  # 같은 태그 두 번 빼기
    return {
        "date": date,
        "issue_id": material.get("issue_id"),
        "post_order": material.get("post_order"),
        "title": candidates[0]["text"] if candidates else "",
        "title_status": "unchecked",  # Step 3 title_check 전: 1번 후보를 임시 제목으로
        "title_candidates": candidates,
        "label": label,
        "blocks": blocks,
        "highlights": (hl := _complete_sentences(_highlights(data.get("highlights"), blocks, limit=HIGHLIGHT_MAX), blocks)),
        "bolds": [x for x in _highlights(data.get("bolds"), blocks, limit=BOLD_MAX + len(hl))
                  if x not in hl and not re.search(r"(니다|[았었였했쳤졌렸켰웠왔겼]다|이다)$", x)][:BOLD_MAX],  # 어미까지 굵게 한 구절은 뺌 (2026-12-30 시험)
        "mood": mood,
        "tags": tags[:TAG_MAX],
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "photos": {"given": len(photos), "used": sorted(used), "unused": sorted(set(photos) - used), "issues": issues}
        if photos else None,
    }


def body_stats(draft: dict[str, Any]) -> dict[str, Any]:
    lines = [ln for b in draft["blocks"] if b["type"] == "paragraph" for ln in b["lines"]]
    chars = sum(len(ln.replace(" ", "")) for ln in lines)
    quote_lines = sum(1 for ln in lines if any(q in ln for q in ('"', "“", "”")))
    return {
        "chars_no_space": chars,
        "lines": len(lines),
        "max_line": max((len(ln) for ln in lines), default=0),
        "image_slots": sum(1 for b in draft["blocks"] if b["type"] == "image_slot"),
        "sections": sum(1 for b in draft["blocks"] if b["type"] == "paragraph" and b.get("role") == "body"),
        "quote_line_ratio": round(quote_lines / len(lines), 2) if lines else 0.0,
        "tags": len(draft.get("tags") or []),
    }


def render_markdown(draft: dict[str, Any], base_dir: str | Path | None = None) -> str:
    """base_dir: 미리보기 .md가 놓일 폴더 — 사진 경로를 그 기준 상대 경로로."""
    out = [f"# {draft['title']}", ""]
    ts = {"unchecked": "제목 검사 전(임시 제목 = 1번 후보)", "checked": "제목 검사 통과 최고점", "fallback": "⚠ 제목 폴백"}
    out.append(f"> 초안 · {draft['date']} · {draft['issue_id']} · 모델 {draft.get('model')} · {ts.get(draft.get('title_status'), '')}")
    st = draft.get("stats") or body_stats(draft)
    out.append(f"> 글자 {st['chars_no_space']}자(공백 제외) · 줄 {st['lines']} · 최대 줄 {st['max_line']}자 · "
               f"이미지 자리 {st['image_slots']} · 전개 {st['sections']}블록 · 따옴표 줄 {int(st['quote_line_ratio'] * 100)}%")
    ph = draft.get("photos")
    if ph:
        out.append(f"> 사진 {len(ph['used'])}/{ph['given']}장 사용" + (f" · 안 쓴 사진 {ph['unused']}" if ph["unused"] else "")
                   + (f" · ⚠ {'; '.join(ph['issues'])}" if ph["issues"] else ""))
    rv = draft.get("review")
    if rv:  # 검수 결과 맨 위 (REVIEW_RULES §6-4)
        n_f = sum(1 for i in rv["items"] if i["grade"] == "F")
        n_w = sum(1 for i in rv["items"] if i["grade"] == "W")
        head = {"P": "통과", "W": "경고", "F": "실패(발행 보류)"}[rv["grade"]]
        out.append(f"> **검수: {head}** · 실패 {n_f} · 경고 {n_w}")
        for i in rv["items"]:
            out.append(f"> - {'❌' if i['grade'] == 'F' else '⚠'} {i['id']} {i['reason']}")
    sd = (draft.get("checks") or {}).get("source_distance")
    if sd:  # 원문 거리(B-17)
        b, f = sd["before"], sd["after"]
        out.append(f"> 원문 거리 {f['grade']} · 원문 그대로 {f['copied_chars']}/{f['narrative_chars']}자"
                   + (f" (다시 쓰기 전 {b['copied_chars']}자, 문단 {len(sd['rewritten'])}개 다시 씀)" if sd["rewritten"] else "")
                   + (f" · 남은 구절: {' / '.join(r for x in f['flagged'] for r in x['runs'])}" if f["flagged"] else ""))
    out += ["", "**제목 후보**", ""]
    for k, c in enumerate(draft["title_candidates"], start=1):
        extra = f" — 숨긴 답: {c['hidden_answer']}" if c.get("hidden_answer") else ""
        mark = "✅ " if c["text"] == draft["title"] and draft.get("title_status") == "checked" else ""
        score = f" · {c['score']}점" if c.get("score") is not None else ""
        why = f" · 탈락: {'; '.join(c['rejected'])}" if c.get("rejected") else ""
        out.append(f"{k}. {mark}[{c['type']}] {c['text']} ({len(c['text'])}자{score}){why}{extra}")
    out += ["", "---", ""]
    for b in draft["blocks"]:
        if b["type"] == "image_slot" and b.get("file"):
            rel = Path(os.path.relpath(b["file"], base_dir)).as_posix() if base_dir else b["file"]
            out.append(f"![{b['note']}]({rel.replace(' ', '%20')})")
            out.append(f"*{b.get('credit')} · 사진 {b.get('photo_no')}*" + (" ← 대표" if b.get("main") else ""))
        elif b["type"] == "image_slot":
            out.append(f"[이미지: {b['note']}]" + (" ← 대표" if b.get("main") else ""))
        elif b["type"] == "quote":
            out.append(f"> {b['text']}")
        elif b["type"] == "sticker":
            out.append(f"[스티커: {b['mood']}]")
        elif b["type"] == "heading":
            out.append(f"### {b['text']}")
        elif b["type"] == "paragraph":
            out.append("  \n".join(_mark(ln, draft.get("highlights") or [], draft.get("bolds") or []) for ln in b["lines"]))
        elif b["type"] == "sources":
            out.append("참고: " + ", ".join(f"[{i['text']}]({i['url']})" for i in b["items"]))
        out.append("")
    out.append(" ".join(f"#{t}" for t in draft.get("tags") or []))
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------
# 호출
# ---------------------------------------------------------------------------


def write_post(
    material: dict[str, Any],
    call_fn: Callable[..., Any],
    *,
    model: str,
    effort: str | None,
    date: str,
    system_prompt: str | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """재료 1개 → (초안 또는 None, 호출 정보). 실패해도 예외 없이 None."""
    user = build_user_message(material, date)
    res = call_fn(system=system_prompt or build_system_prompt(), user=user, schema=WRITER_SCHEMA, model=model, effort=effort)
    info = {"ok": bool(res.ok and isinstance(res.data, dict)), "error": res.error, "cost_usd": res.cost_usd or 0.0,
            "duration_ms": res.duration_ms or 0, "usage": res.usage or {}, "user": user, "response": res.data}
    if not info["ok"]:
        return None, info
    draft = assemble_draft(res.data, material, date=date, model=model)
    draft["stats"] = body_stats(draft)
    return draft, info
