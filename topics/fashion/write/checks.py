# -*- coding: utf-8 -*-
"""스타 패션 글 — 제목 검사·점수, 본문 조립·검사 (순수 함수, LLM 없음).
기준: topics/COMMON_WRITE_RULES.md, topics/fashion/write/TITLE_RULES.md §3·§5, BODY_RULES.md."""
from __future__ import annotations

import re
from typing import Any

EVENT_WORDS = r"시상식|가요대전|가요대제전|어워즈|어워드|레드카펫|포토월|행사|파티|패션쇼|페스티벌|시사회|제작발표회"
BAD_CHARS = [("[", "대괄호"), ("]", "대괄호"), ("｜", "세로줄"), ("|", "세로줄"), ("/", "빗금"), ("…", "말줄임 문자"),
             ("!!", "느낌표 두 개"), ("??", "물음표 두 개"), ("?!", "?!"), ("(+", "괄호 꼬리")]
YESNO = re.compile(r"(할까|일까|될까|과연|사실일까)\?")
PUSH = re.compile(r"지금 당장|품절 전에|무조건 사|서두르")
BG_TEXT = re.compile(r"['‘’\"“”][^'‘’\"“”]{1,12}['‘’\"“”]\s*(글자|로고|문구|간판|현수막|워터마크)|(글자|로고|문구|워터마크)[가이]\s*(걸린|적힌|찍힌|새겨진|보이는)")
PRICE_WORD = re.compile(r"얼마|만원|만 원|가격|\d원")
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2764]")
FORMAL = re.compile(r"(니다|니까)\s*$")
POLITE_ENDS = ("더라고요", "는데요", "거든요", "네요", "어요", "아요", "에요", "예요", "해요", "세요", "여요", "죠", "요")


def ending_kind(line: str) -> str:
    """문단 끝 줄의 말투: 요:<끝> / 습니다 / 명사·기타 (BODY_RULES §4)."""
    s = re.sub(r"[\s\"'”’)\]…\.!?~ㅋㅎㅠㅜ^♡♥]+$", "", EMOJI.sub("", line)).rstrip()
    if FORMAL.search(s):
        return "습니다"
    for e in POLITE_ENDS:
        if s.endswith(e):
            return "요:" + e
    return "명사·기타"


DANGLE = re.compile(r"(데|[가-힣]고|라서|해서|아서|어서|워서|져서|지만|면서|이며|까지|니까|는지|이라|보니|다가)$")
DANGLE_OK = ("가운데", "최고", "창고", "광고")
EXCLAIM = re.compile(r"(줄이야|라니|다니|네|구나|잖아|걸|[!?])$")


def _tail(line: str) -> str:
    return re.sub(r"[\s\"'”’)\]…\.~ㅋㅎㅠㅜ^♡♥]+$", "", EMOJI.sub("", line)).rstrip()


def dangling(line: str) -> bool:
    """문단 끝 줄이 이음말(~고, ~는데, ~라서, ~까지)로 끊겼는가 (BODY_RULES §4)."""
    s = _tail(line)
    return ending_kind(line) == "명사·기타" and bool(DANGLE.search(s)) and not s.endswith(DANGLE_OK)


def noun_end(line: str) -> bool:
    """문단 끝 줄이 명사로 끝났는가 (감탄·물음·이음말 빼고)."""
    return ending_kind(line) == "명사·기타" and not dangling(line) and not EXCLAIM.search(_tail(line))


def ending_mix(blocks: list[dict[str, Any]]) -> list[str]:
    """문단마다 끝 줄의 말투 (정보 줄 빼고)."""
    return [ending_kind(p[-1]) for b in blocks if b["kind"] == "text" for p in paragraphs(b["lines"])]


def first_choice(mat: dict[str, Any]) -> str:
    """TITLE_RULES §4: 글 모양별 1순위 타입."""
    if mat["type"] == "정보형":
        return "P3" if (mat.get("price") or {}).get("status") == "품절" else "P2"
    return "P5" if re.search(EVENT_WORDS, mat.get("scene") or "") else "P4"


def banned_words(mat: dict[str, Any]) -> list[str]:
    """장면형에서 쓰면 안 되는 브랜드·제품 이름 (F2에서 블로그가 말한 것 전부)."""
    out = set(mat.get("brands_seen") or [])
    b = mat.get("brand") or {}
    out |= {b.get("brand") or "", b.get("brand_en") or "", b.get("product") or ""}
    return sorted(w for w in out if w and len(w) >= 2)


def title_check(t: dict[str, Any], mat: dict[str, Any], body_text: str) -> list[str]:
    """탈락 이유 목록 (빈 목록이면 통과)."""
    s, why = t["text"].strip(), []
    if not 20 <= len(s) <= 40:
        why.append(f"길이 {len(s)}자 (20~40자)")
    why += [f"금지 문자 {name}" for ch, name in BAD_CHARS if ch in s]
    if re.search(r"\.{3,}", s):
        why.append("말줄임은 점 2개만")
    if EMOJI.search(s):
        why.append("이모지")
    if s.count("?") > 1:
        why.append("물음표 2개 이상")
    if YESNO.search(s):
        why.append("예/아니오 추측 질문")
    if PUSH.search(s):
        why.append("구매 재촉")
    if mat["person"] not in s:
        why.append("인물 이름 없음")
    if mat["type"] == "장면형":
        if t["type"] in ("P1", "P2", "P3"):
            why.append(f"장면형에 {t['type']} (브랜드·가격 타입)")
        if PRICE_WORD.search(s):
            why.append("장면형에 가격")
        why += [f"장면형에 브랜드 '{w}'" for w in banned_words(mat) if w in s]
    else:
        st = (mat.get("price") or {}).get("status")
        if t["type"] == "P3" and st not in ("품절",):
            why.append("P3인데 품절이 아님")
        if st == "검색 안 됨" and t["type"] in ("P1", "P3"):
            why.append("쇼핑 검색 안 됨이라 가격 타입 못 씀")
        if t["type"] in ("P2", "P3"):
            ans = (t.get("hidden_answer") or "").strip()
            if not ans:
                why.append("숨긴 답 없음")
            elif not any(tok in body_text for tok in re.findall(r"[0-9,]{4,}|[가-힣A-Za-z]{2,}", ans)[:3]):
                why.append(f"숨긴 답 '{ans}'이 본문에 없음")
    return why


def title_score(t: dict[str, Any], mat: dict[str, Any]) -> dict[str, int]:
    """TITLE_RULES §5. 항목별 점수."""
    s = t["text"].strip()
    sc = {}
    if t["type"] in ("P2", "P3") and s.endswith("?"):
        sc["궁금증 끝"] = 3
    if PRICE_WORD.search(s):
        sc["가격 단어"] = 1
    if ".." in s:
        sc["말줄임"] = 1
    if s.startswith(mat["person"]):
        sc["인물 맨 앞"] = 2  # 2026-12-30 사용자: 1 → 2 (홈판 노출 6.5 vs 2)
    n = len(s)
    if 24 <= n <= 36:
        sc["길이"] = 2
    elif 37 <= n <= 40:
        sc["길이"] = 1
    if t["type"] == first_choice(mat):
        sc["1순위"] = 1
    return sc


def pick_title(cands: list[dict[str, Any]], mat: dict[str, Any], body_text: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    fc = first_choice(mat)
    rows = []
    for t in cands:
        why = title_check(t, mat, body_text)
        sc = title_score(t, mat) if not why else {}
        rows.append({**t, "fail": why, "score": sc, "total": sum(sc.values())})
    ok = [r for r in rows if not r["fail"]]
    best = max(ok, key=lambda r: (r["total"], "인물 맨 앞" in r["score"], r["type"] == fc)) if ok else None
    return best, rows


# ------------------------------------------------------------------ 본문
def product_highlight(mat: dict[str, Any], d: dict[str, Any]) -> list[str]:
    """형광펜 1곳 = 옷 제품 (BODY_RULES §4, 2026-12-30 사용자 "옷 제품에 형광펜 하나는 칠해 줘도 될 듯").
    정보형은 정보 줄의 제품명(없으면 브랜드)을 코드가 넣는다 — 재료 값 그대로라 틀릴 일이 없다. 장면형은 LLM이 고른 아이템 이름 1개."""
    if mat["type"] == "정보형":
        b = mat.get("brand") or {}
        name = b.get("product") or b.get("brand")
        return [name] if name else (d.get("highlights") or [])[:1]
    # 장면형: 구체적인 이름(두 단어 이상, 예: "스트래플리스 블랙 롱드레스")일 때만. "드레스"처럼 한 단어면 칠하지 않는다
    # (2026-12-30 사용자 "명확한 제품 이름이 있으면 하고 없으면 안 해야지")
    return [h for h in (d.get("highlights") or [])[:1] if len(h.split()) >= 2]


def info_lines(mat: dict[str, Any]) -> list[str]:
    """정보 줄 — 재료 값 그대로 (BODY_RULES §2-⑤). 장면형은 빈 목록."""
    if mat["type"] != "정보형":
        return []
    b, p = mat.get("brand") or {}, mat.get("price") or {}
    out = []
    if b.get("brand"):
        en = b.get("brand_en")
        out.append(f"● 브랜드 : {b['brand']}" + (f" ({en})" if en and en != b["brand"] else ""))
    if b.get("product"):
        out.append(f"● 제품명 : {b['product']}")
    if p.get("text"):
        out.append(f"● 가격 : {p['text']}")
    if p.get("status") in ("판매 중", "품절") and p.get("status_text"):
        out.append(f"● 판매 : {p['status_text']}")
    return out


def section_blocks(d: dict[str, Any]) -> list[dict[str, Any]]:
    """모든 섹션의 사진 블록을 순서대로."""
    return [blk for sec in d.get("sections") or [] for blk in sec.get("blocks") or []]


def assemble(d: dict[str, Any], mat: dict[str, Any]) -> list[dict[str, Any]]:
    """LLM 출력 → 블록 목록 (사진·글·소제목·정보 줄). 발행 코드와 미리보기가 같은 목록을 쓴다.
    BODY_RULES §1: 도입 → 대표 사진 → 장면 → 섹션(소제목 + [사진 1~2장 + 글]…) → (정보형) 정보 섹션 → 마무리."""
    B: list[dict[str, Any]] = []
    if d.get("intro_lines"):
        B.append({"kind": "text", "lines": d["intro_lines"]})
    B += [{"kind": "photo", "no": 1}, {"kind": "text", "lines": d.get("scene_lines") or []}]
    il = info_lines(mat)
    secs = d.get("sections") or []
    at = min(max(int(d.get("info_after_section") or 1), 1), max(len(secs), 1))

    def info_part() -> None:
        if d.get("info_heading"):
            B.append({"kind": "heading", "text": d["info_heading"]})
        B.append({"kind": "info", "lines": il})
        if d.get("product_photo_no"):
            B.append({"kind": "photo", "no": d["product_photo_no"]})
        if d.get("product_lines"):
            B.append({"kind": "text", "lines": d["product_lines"]})
    for k, sec in enumerate(secs, 1):
        if sec.get("heading"):
            B.append({"kind": "heading", "text": sec["heading"]})
        for blk in sec.get("blocks") or []:
            for n in blk.get("photo_nos") or []:
                B.append({"kind": "photo", "no": n})
            if blk.get("lines"):
                B.append({"kind": "text", "lines": blk["lines"]})
        if il and k == at:
            info_part()
    if il and not secs:
        info_part()
    xb = [blk for blk in d.get("extra_blocks") or [] if blk.get("photo_nos")]
    if xb:   # 보탬 사진 섹션: 같은 스타가 다른 자리에서 입은 옷 (BODY_RULES §2-6)
        if d.get("extra_heading"):
            B.append({"kind": "heading", "text": d["extra_heading"]})
        for blk in xb:
            B += [{"kind": "photo", "no": n} for n in blk["photo_nos"]]
            if blk.get("lines"):
                B.append({"kind": "text", "lines": blk["lines"]})
    if d.get("outro_lines"):
        B.append({"kind": "text", "lines": d["outro_lines"]})
    return B


def after_last_photo(blocks: list[dict[str, Any]]) -> int:
    """마지막 사진 뒤 글자 수 (공백 제외, 정보 줄 빼고)."""
    last = max((k for k, b in enumerate(blocks) if b["kind"] == "photo"), default=-1)
    return sum(len(re.sub(r"\s", "", ln)) for b in blocks[last + 1:] if b["kind"] == "text" for ln in b["lines"])


def paragraphs(lines: list[str]) -> list[list[str]]:
    """빈 문자열 = 문단 사이 빈 줄."""
    out, cur = [], []
    for ln in lines:
        if ln.strip():
            cur.append(ln)
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def body_lines(blocks: list[dict[str, Any]], with_info: bool = True) -> list[str]:
    return [ln for b in blocks if b["kind"] == "text" or (with_info and b["kind"] == "info") for ln in b["lines"] if ln.strip()]


def body_check(d: dict[str, Any], blocks: list[dict[str, Any]], mat: dict[str, Any]) -> dict[str, list[str]]:
    """errors(고쳐야 함) / warnings(보기만)."""
    E, W = [], []
    nos = {p["no"]: p for p in mat["photos"]}
    used = [b["no"] for b in blocks if b["kind"] == "photo"]
    for n in used:
        if n not in nos:
            E.append(f"없는 사진 번호 {n}")
    dup = sorted({n for n in used if used.count(n) > 1})
    if dup:
        E.append(f"같은 사진 두 번 {dup}")
    stars = [p["no"] for p in mat["photos"] if p["use"] == "스타 사진" and p["no"] != 1]
    secs = d.get("sections") or []
    if not 1 <= len(secs) <= 3:
        W.append(f"섹션 {len(secs)}개 (1~3개)")
    for blk in section_blocks(d):
        ns = blk.get("photo_nos") or []
        if len(ns) > 2:
            E.append(f"사진 블록에 사진 {len(ns)}장 (최대 2장)")
        if not ns:
            E.append("사진 없는 글 블록 (사진마다 글을 붙인다)")
        for n in ns:
            if n == 1:
                E.append("대표 사진(1번)을 본문에 다시 씀")
            elif n in nos and nos[n]["use"] != "스타 사진":
                E.append(f"착장 블록에 스타 사진이 아닌 {n}번")
        bl = [ln for ln in blk.get("lines") or [] if ln.strip()]
        if ns and not 4 <= len(bl) <= 8:
            (E if len(bl) > 9 or not bl else W).append(f"사진 {ns} 밑 글 {len(bl)}줄 (5~7줄)")
    extras = {p["no"]: p for p in mat["photos"] if p["use"] == "보탬 사진"}
    xused = [n for blk in d.get("extra_blocks") or [] for n in blk.get("photo_nos") or []]
    for blk in d.get("extra_blocks") or []:
        ns = blk.get("photo_nos") or []
        E += [f"보탬 섹션에 보탬 사진이 아닌 {n}번" for n in ns if n not in extras]
        bl = [ln for ln in blk.get("lines") or [] if ln.strip()]
        if ns and not 2 <= len(bl) <= 5:
            (E if len(bl) > 6 or not bl else W).append(f"보탬 사진 {ns} 밑 글 {len(bl)}줄 (2~4줄)")
        ev = [extras[n].get("event") or "" for n in ns if n in extras]
        if ev and not any(e.replace(" ", "") in "".join(bl).replace(" ", "") for e in ev):
            E.append(f"보탬 사진 {ns} 밑 글에 어느 자리였는지 없음 ('{ev[0]}' 그대로 쓰기)")
    if xused and not d.get("extra_heading"):
        E.append("보탬 섹션 소제목 없음")
    if set(extras) - set(xused):
        W.append(f"안 쓴 보탬 사진 {sorted(set(extras) - set(xused))}")
    heads = [x.get("heading") for x in secs if x.get("heading")] + ([d["info_heading"]] if d.get("info_heading") and info_lines(mat) else [])
    if len(heads) > 3:
        W.append(f"소제목 {len(heads)}개 (1~3개)")
    head = "".join((d.get("intro_lines") or [])[:2]).replace(" ", "")
    if d.get("intro_lines") and mat.get("person") and mat["person"].replace(" ", "") not in head:
        E.append(f"도입 첫 두 줄에 '{mat['person']}' 이름이 없음 (누가·어디서를 먼저)")
    if not d.get("intro_lines"):
        W.append("도입(대표 사진 앞 2~3줄) 없음")
    tail = after_last_photo(blocks)
    if tail > 300:
        E.append(f"마지막 사진 뒤 글 {tail}자 (마무리는 짧게, 250자 안. 소감·팁은 사진 밑으로)")
    elif tail > 250:
        W.append(f"마지막 사진 뒤 글 {tail}자 (250자 안)")
    if set(stars) - set(used):
        W.append(f"안 쓴 스타 사진 {sorted(set(stars) - set(used))}")
    pp = d.get("product_photo_no") or 0
    if pp and (pp not in nos or nos[pp]["use"] != "상품 사진"):
        E.append(f"상품 사진 자리에 {pp}번 (상품 사진 아님)")
    lines = body_lines(blocks, with_info=False)
    text = "\n".join(lines)
    for ln in lines:
        if len(ln) > 26:
            E.append(f"긴 줄 {len(ln)}자 (15~23자로 끊기): '{ln}'")
        elif len(ln) > 23:
            W.append(f"긴 줄 {len(ln)}자: '{ln}'")
        if ln.rstrip().endswith("."):
            W.append(f"줄 끝 마침표: '{ln}'")
    cut = sum(1 for b in blocks if b["kind"] == "text" and b["lines"] and re.search(r"컷(은|인데|에서는|에서도|이에요|을 보면)", b["lines"][0]))
    if cut > 3:
        E.append(f"'~컷은·컷인데·컷에서는'으로 시작하는 블록 {cut}개 (글 전체 2번까지. 옷이나 장면으로 바로 시작하기)")
    for ln in lines:
        if BG_TEXT.search(ln):
            E.append(f"사진 배경 글자를 읽어 옮김 (행사는 장면 이름으로만): '{ln}'")
    if mat["type"] == "장면형":
        if PRICE_WORD.search(text):
            E.append("장면형 본문에 가격")
        E += [f"장면형 본문에 브랜드 '{w}'" for w in banned_words(mat) if w in text]
    from topics.fashion.write.prompt import TAG_RANGE, target_length
    lo, hi = target_length(len(mat["photos"]))
    n = len(re.sub(r"\s", "", text))
    if n < 0.6 * lo:   # 사진이 적으면 짧은 글이 맞다 (홈판 글 모양). 아주 짧을 때만 되돌린다
        E.append(f"본문 {n}자로 짧음 (목표 {lo}~{hi}자)")
    elif n < lo:
        W.append(f"본문 {n}자 (목표 {lo}~{hi}자)")
    elif n > hi + 50:
        W.append(f"본문 {n}자 (목표 {lo}~{hi}자)")
    tags = d.get("tags") or []
    if not TAG_RANGE[0] <= len(tags) <= TAG_RANGE[1]:
        W.append(f"태그 {len(tags)}개 ({TAG_RANGE[0]}~{TAG_RANGE[1]}개)")
    for blk_lines in [b["lines"] for b in blocks if b["kind"] == "text"]:
        for para in paragraphs(blk_lines):
            if len(para) > 4:
                E.append(f"문단 {len(para)}줄 (2~4줄, 넘으면 빈 줄로 나눔): '{para[0]}…'")
    if mat["type"] == "장면형":
        E += [f"장면형 태그에 브랜드 '{t}'" for t in tags if any(w.replace(" ", "") in t for w in banned_words(mat))]
    txt_lines = [ln for ln in lines if ln.strip()]
    if len(txt_lines) >= 12:
        yl = sum(ending_kind(ln).startswith("요") for ln in txt_lines) / len(txt_lines)
        if yl > 0.42:
            E.append(f"~요로 끝나는 줄 {round(yl * 100)}% (한 문장을 2~4줄에 걸쳐 쓰고 문단 끝에서만 맺기)")
        elif yl > 0.36:
            W.append(f"~요로 끝나는 줄 {round(yl * 100)}%")
    last = [p[-1] for b in blocks if b["kind"] == "text" for p in paragraphs(b["lines"])]
    E += [f"문단이 끝나지 않은 말로 끝남 (~요·~습니다로 맺기): '{ln}'" for ln in last if dangling(ln)]
    nouns = [ln for ln in last if noun_end(ln)]
    if len(nouns) > 2:
        E.append(f"명사로 끝나는 문단 {len(nouns)}개 (글 전체 2개까지. 문장으로 풀어 쓰기): '{nouns[0]}'")
    ends = ending_mix(blocks)
    if len(ends) >= 6:
        formal = sum(e == "습니다" for e in ends) / len(ends)
        yo = sum(e.startswith("요") for e in ends) / len(ends)
        if yo > 0.72:   # 2026-12-31 사용자 "요요 거리니까 AI가 쓴 거 같아": 문단 셋 중 하나는 ~요가 아닌 맺음
            E.append(f"문단 끝 ~요 {round(yo * 100)}% (문단 셋 중 하나는 ~습니다·감탄·물음으로 맺기. 사실·설명 문장을 ~습니다로)")
        streak = best = 0
        for e in ends:
            streak = streak + 1 if e.startswith("요") else 0
            best = max(best, streak)
        if best >= 5:
            E.append(f"~요로 끝나는 문단이 {best}번 이어짐 (세 번 이어지면 다음은 ~습니다·감탄·물음으로)")
        kinds = ["요" if e.startswith("요") else "습" if e == "습니다" else "-" for e in ends]
        alt = run = 1
        for x, y in zip(kinds, kinds[1:]):
            run = run + 1 if {x, y} == {"요", "습"} else 1
            alt = max(alt, run)
        if alt >= 6:   # 2026-12-31: ~습니다·~요가 번갈아 나오는 박자
            E.append(f"~습니다와 ~요가 {alt}문단째 번갈아 나옴 (같은 순서로 되풀이하지 않기. ~요를 두세 번 잇거나 ~습니다를 연달아 쓰기)")
        if formal > 0.5:
            E.append(f"문단 끝 ~습니다 {round(formal * 100)}% (느낌·반응은 ~요로. 절반까지)")
        run = [ends[k] for k in range(len(ends) - 2) if ends[k].startswith("요") and ends[k] == ends[k + 1] == ends[k + 2]]
        if run:
            W.append(f"같은 끝 '{run[0][2:]}' 세 문단 잇달아")
        top = max(set(ends), key=ends.count)
        if top.startswith("요") and ends.count(top) / len(ends) > 0.5:
            E.append(f"문단 끝 '{top[2:]}'가 {round(ends.count(top) / len(ends) * 100)}% (어요·더라고요·네요·죠·거든요·습니다를 섞기)")
    elif any(e == "습니다" for e in ends) and all(e == "습니다" for e in ends):
        E.append("문단 끝이 모두 ~습니다")
    em = len(EMOJI.findall(text))
    if em > 2:
        W.append(f"이모지 {em}개 (1~2개)")
    full = "\n".join(body_lines(blocks, with_info=True))
    if not product_highlight(mat, d):
        W.append("형광펜 없음 (옷 제품·아이템 이름 1곳)")
    for key, lim in (("bolds", 3), ("highlights", 1)):
        miss = [x for x in d.get(key) or [] if x not in (full if key == "highlights" else text)]
        if miss:
            W.append(f"{key} 본문에 없음: {miss}")
        if len(d.get(key) or []) > lim:
            W.append(f"{key} {len(d[key])}개 (최대 {lim})")
    for bad in ("공감", "댓글", "구독", "이웃 추가", "이웃추가"):
        if bad in text:
            E.append(f"쓰면 안 되는 말 '{bad}'")
    asks = [ln for b in blocks if b["kind"] == "text" for ln in b["lines"] if ln.rstrip().endswith("?")]
    if len(asks) > 2:
        W.append(f"물음 {len(asks)}번 (말 걸기는 1~2번)")
    return {"errors": E, "warnings": W, "chars": [n]}
