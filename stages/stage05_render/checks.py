"""Stage 05 — 제목·본문 코드 검사 (REVIEW_RULES §2·§3-1).

등급: F(탈락: 고쳐야 내보냄) / W(경고: 사람이 판단) / P(통과).
결과 모양: {"grade": "F|W|P", "items": [{"id": "B-1", "grade": "F", "reason": "...", "block": 블록 번호 또는 None}]}
통과한 항목은 items에 넣지 않는다 (미리보기에 걸린 것만 보이게).
"""

from __future__ import annotations

import re
from typing import Any

from stages.stage05_render.material import norm_quote, source_text

ORDER = {"P": 0, "W": 1, "F": 2}

# B-2 길이 (공백 제외)
LEN_OK = (1000, 1400)
LEN_WARN_MIN = 800
LEN_SHORT_OK = 600       # 재료가 원문 2건 이하면 짧은 글 허용 (REVIEW_RULES §6-2)
# B-3 줄 길이
LINE_OK, LINE_WARN = 20, 22
# B-6c 가독성 (코드로 볼 수 있는 부분)
SENT_MAX_LINES = 5
CONNECT_MAX = 2          # 한 문장 안에서 ~고/~며/~는데로 끝나는 줄이 3개 이상이면 경고

_Q_OPEN_CLOSE = '"“”'
_QUOTE_SPAN = re.compile(r'"([^"]+)"|“([^”]+)”')
_TAIL = re.compile(r"[\s.!~…🥲😂😭🤣😅🙂😊😢💄✨]+$")
_SENT_END = re.compile(r"(다|요|죠|까|ㅋ)$")
_FIRST_PERSON = re.compile(r"(네요|더랬죠|군요|텐데요|나 봅니다|나봅니다|겠죠|ㅋㅋ|🥲|😂|😭|🤣)[\s.!~]*$")
_PLAIN_END = re.compile(r"(?<!니)다$|(함|임|음)$")  # ~다(~니다 제외)·음슴체로 끝나는 문장
_CONNECT = re.compile(r"(고|며|는데|지만|면서)$")
_BANNED = re.compile(r"안녕하세요|여러분|이웃\s*추가|서로이웃|구독|좋아요|공감\s*(꾹|부탁|눌러)|댓글\s*(남겨|부탁|달아)|"
                     r"오늘은\s.*(소개|알아보)|블로그\s*(주인|운영)")


def _item(id_: str, grade: str, reason: str, block: int | None = None) -> dict[str, Any]:
    return {"id": id_, "grade": grade, "reason": reason, "block": block}


def _worst(items: list[dict[str, Any]]) -> str:
    return max((i["grade"] for i in items), key=ORDER.get, default="P")


def paragraphs(draft: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    return [(k, b) for k, b in enumerate(draft.get("blocks") or []) if b.get("type") == "paragraph"]


def sentences(lines: list[str]) -> list[list[str]]:
    """문단 줄 → 문장(줄 묶음). 따옴표가 열려 있으면 문장이 끝나지 않은 것으로 본다."""
    out, cur, open_q = [], [], False
    for ln in lines:
        cur.append(ln)
        open_q ^= (sum(ln.count(c) for c in _Q_OPEN_CLOSE) % 2 == 1)
        tail = _TAIL.sub("", ln.strip())
        if not open_q and (_SENT_END.search(tail) or ln.rstrip().endswith("..") or tail != ln.strip()):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def _outside_quotes(text: str) -> str:
    return _QUOTE_SPAN.sub(" ", text)


def body_check(draft: dict[str, Any], material: dict[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    paras = paragraphs(draft)
    src = norm_quote(source_text(material))
    names = [n for n in (material.get("headline_people") or [])[:1]]
    works = list(material.get("works") or [])

    # B-1 지어낸 발언: 따옴표 안 문장이 원문 발췌에 그대로 있어야 한다 (원문의 간접 인용을 직접 인용으로 바꾼 것도 여기서 걸린다)
    for k, b in paras:
        text = " ".join(b.get("lines") or [])
        for m in _QUOTE_SPAN.finditer(text):
            q = (m.group(1) or m.group(2) or "").strip()
            key = norm_quote(q)
            if len(key) >= 4 and key not in src:
                items.append(_item("B-1", "F", f"원문에 없는 따옴표 발언: \"{q}\"", k))

    # B-2 길이
    chars = sum(len(ln.replace(" ", "")) for _, b in paras for ln in b.get("lines") or [])
    n_src = len(material.get("excerpts") or [])
    lo, hi = LEN_OK
    if chars > hi:
        items.append(_item("B-2", "F", f"{chars}자 — {hi}자 초과"))
    elif chars < lo:
        if n_src <= 2 and chars >= LEN_SHORT_OK:
            items.append(_item("B-2", "W", f"{chars}자 — 재료 부족(원문 {n_src}건)이라 짧은 글로 허용"))
        elif chars >= LEN_WARN_MIN:
            items.append(_item("B-2", "W", f"{chars}자 — {lo}자 미만"))
        else:
            items.append(_item("B-2", "F", f"{chars}자 — {LEN_WARN_MIN}자 미만(재료 보강 필요)"))

    # B-3 줄 길이
    for k, b in paras:
        for ln in b.get("lines") or []:
            n = len(ln)
            if n > LINE_WARN:
                items.append(_item("B-3", "F", f"{n}자 줄: {ln}", k))
            elif n > LINE_OK:
                items.append(_item("B-3", "W", f"{n}자 줄: {ln}", k))

    # B-4 머리 인용구: 대표 이미지 바로 다음
    blocks = draft.get("blocks") or []
    if len(blocks) < 2 or blocks[1].get("type") != "quote" or " : " not in (blocks[1].get("text") or ""):
        items.append(_item("B-4", "F", "대표 이미지 다음에 '{프로그램} : {인물} 편' 머리 인용구가 없음", 1))

    # B-6 1인칭 한마디: 2~4번 (+ 공감 문단 몫, 약 400자당 1개)
    fp = sum(1 for _, b in paras for s in sentences(b.get("lines") or []) if _FIRST_PERSON.search(s[-1].strip()))
    fp_max = 4 + chars // 400
    if fp < 2 or fp > fp_max:
        items.append(_item("B-6", "W", f"1인칭 한마디 {fp}번 (기준 2~{fp_max}번)"))

    # B-6c 가독성(코드): 긴 문장, 연결어미 이어 붙이기, 같은 끝맺음 연속
    prev_end = None
    for k, b in paras:
        for s in sentences(b.get("lines") or []):
            if len(s) > SENT_MAX_LINES:
                items.append(_item("B-6c", "W", f"한 문장이 {len(s)}줄: {' '.join(s)[:40]}…", k))
            connects = sum(1 for ln in s[:-1] if _CONNECT.search(_TAIL.sub("", _outside_quotes(ln).strip())))
            if connects > CONNECT_MAX:
                items.append(_item("B-6c", "W", f"~고/~며로 {connects}번 이어 붙인 문장: {' '.join(s)[:40]}…", k))
            words = _TAIL.sub("", s[-1].strip()).split()
            end = words[-1] if words else ""
            if end and end == prev_end and len(end) >= 3:
                items.append(_item("B-6c", "W", f"같은 끝맺음 연속: '{end}'", k))
            prev_end = end

    # B-7 말투: 따옴표 밖 문장이 음슴체·반말로 끝나지 않는다
    for k, b in paras:
        for s in sentences(b.get("lines") or []):
            tail = _TAIL.sub("", _outside_quotes(" ".join(s)).strip())
            if tail and _PLAIN_END.search(tail):
                items.append(_item("B-7", "F", f"음슴체·반말 끝맺음: {' '.join(s)[-30:]}", k))

    # B-8 금지 문구
    for k, b in paras:
        text = " ".join(b.get("lines") or [])
        m = _BANNED.search(_outside_quotes(text))
        if m:
            items.append(_item("B-8", "F", f"금지 문구 '{m.group(0)}'", k))

    # B-9 되풀이: 같은 줄이 두 번
    seen: dict[str, int] = {}
    for k, b in paras:
        for ln in b.get("lines") or []:
            key = norm_quote(ln)
            if len(key) >= 8:
                if key in seen:
                    items.append(_item("B-9", "W", f"같은 줄 반복: {ln}", k))
                seen.setdefault(key, k)

    # B-10 태그
    tags = [norm_quote(t) for t in draft.get("tags") or []]
    if not 2 <= len(tags) <= 5:
        items.append(_item("B-10", "F", f"태그 {len(tags)}개 (2~5개)"))
    for need in names + works[:1]:
        if need and not any(norm_quote(need) in t for t in tags):
            items.append(_item("B-10", "F", f"태그에 '{need}' 없음"))

    # B-11 사진 배치 (조립 때 기록한 문제)
    for msg in (draft.get("photos") or {}).get("issues") or []:
        items.append(_item("B-11", "F", msg))

    # B-13 출처: 뉴스 1~3건, 블로그 0~2건
    refs = material.get("references") or {}
    n_news, n_blog = len(refs.get("news") or []), len(refs.get("blogs") or [])
    if not 1 <= n_news <= 3 or n_blog > 2:
        items.append(_item("B-13", "F", f"출처 뉴스 {n_news}건·블로그 {n_blog}건 (뉴스 1~3, 블로그 0~2)"))

    return {"grade": _worst(items), "items": items, "chars": chars, "first_person": fp}
