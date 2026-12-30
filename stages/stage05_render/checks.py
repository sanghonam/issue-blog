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
CONNECT_MAX = 2
FORMAL_MIN = 0.5         # B-7c: ~습니다 문장 비율 하한 (2026-12-29 변경: 반응 문장은 ~네요체 30~40% → 하한 50%)          # 한 문장 안에서 ~고/~며/~는데로 끝나는 줄이 3개 이상이면 경고

_Q_OPEN_CLOSE = '"“”'
_QUOTE_SPAN = re.compile(r'"([^"]+)"|“([^”]+)”')
_EMOJI = "\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D"
_TAIL = re.compile(r"[\s.!~…" + _EMOJI + "]+$")
_EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")  # 한 글자씩 셈 (변형 선택자·ZWJ 제외)
_SENT_END = re.compile(r"((?<![마보])다|요|죠|까|ㅋ)$")  # '때마다'·'글보다'는 문장 끝이 아니다 (2026-12-29 오탐)
_FIRST_PERSON = re.compile(r"(네요|더랬죠|군요|텐데요|더라고요|같아요|거예요|나 봅니다|나봅니다|겠죠|ㅋㅋ|ㅠㅠ)[\s.!~" + _EMOJI + "]*$")
_PLAIN_END = re.compile(r"(?<!니)다$|(함|임|음)$")  # ~다(~니다 제외)·음슴체로 끝나는 문장
_PRONOUN = re.compile(r"(?:^|\s)(그녀[는가의를도]?|그는|그가|그의|그를|그에게)(?=\s|$)")
_LINE_PERIOD = re.compile(r"(?<!\.)\.$")  # 줄 끝 마침표 한 개 (말줄임 '..'은 허용)
_CONNECT = re.compile(r"(고|며|는데|지만|면서)$")
_BANNED = re.compile(r"안녕하세요|여러분|이웃\s*추가|서로이웃|구독|좋아요|공감\s*(꾹|부탁|눌러)|댓글\s*(남겨|부탁|달아)|"
                     r"오늘은\s.*(소개|알아보)|블로그\s*(주인|운영)")


# 근황·공개형 (2026-12-30 홈판 분석 제안 8: 같은 블로그 안에서 뜬 연예 글 23% vs 안 뜬 글 12%)
_NEWS_SHAPE = re.compile(r"공개|근황|첫\s*심경|심경|고백|밝혔|전했|털어놨")
_LINK_START = re.compile(r"^(그런|그러|그래서|그렇게|그리고|이어|이렇게|이런|이처럼|또한?\s)")
_OPEN_END = re.compile(r"(텐데요|는데요|인데요|건데요)$")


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
    head = (blocks[1].get("text") or "").strip() if len(blocks) > 1 and blocks[1].get("type") == "quote" else ""
    if not head:
        items.append(_item("B-4", "F", "대표 이미지 다음에 머리 인용구가 없음", 1))
    elif not re.search(r" : |, |정리$|리뷰$", head):  # BODY_RULES §② 틀 3가지 (방송 · / 뉴스·SNS , / 시상식 정리)
        items.append(_item("B-4", "W", f"머리 인용구가 틀(프로그램 : 인물 편 / 인물, 사건 / ~ 정리)과 다름: {head}", 1))

    # B-6 1인칭 한마디: 2~4번 (+ 공감 문단 몫, 약 400자당 1개)
    fp = sum(1 for _, b in paras for s in sentences(b.get("lines") or []) if _FIRST_PERSON.search(s[-1].strip()))
    fp_max = 5 + chars // 300  # 2026-12-29: 반응 문장 ~네요체 허용으로 상한을 올림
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

    # B-7c 기본 말투: 따옴표 밖 문장의 약 80%가 ~습니다. ~어요·~예요는 한마디에만 (BODY_RULES §3)
    ends = []
    for k, b in paras:
        for s in sentences(b.get("lines") or []):
            tail = _TAIL.sub("", _outside_quotes(" ".join(s)).strip())
            if tail:
                ends.append((k, tail))
    formal = sum(1 for _, t in ends if re.search(r"니다$", t))
    if ends and formal / len(ends) < FORMAL_MIN:
        items.append(_item("B-7c", "W", f"~습니다 문장 {formal}/{len(ends)} ({formal * 100 // len(ends)}%, 기준 {int(FORMAL_MIN * 100)}% 이상)"))
    # (2026-12-29 사용자 결정: 반응 문장은 ~어요·~네요체 허용 → ~어요체 경고는 없앰)

    # B-6d 이모지: 0~2개, 소제목·따옴표 안에는 없음 (2026-12-30 변경, 이전 2~3개)
    n_emoji = sum(len(_EMOJI_RE.findall(_outside_quotes(" ".join(b.get("lines") or [])))) for _, b in paras)
    if n_emoji > 2:
        items.append(_item("B-6d", "W", f"이모지 {n_emoji}개 (기준 1~2개, 무거운 이슈는 0개)"))
    for b in draft.get("blocks") or []:
        if b.get("type") == "heading" and _EMOJI_RE.search(b.get("text") or ""):
            items.append(_item("B-6d", "W", f"소제목에 이모지: {b['text']}"))

    # B-7b 대명사 대신 이름 (BODY_RULES §3 인물명 반복)
    for k, b in paras:
        m = _PRONOUN.search(_outside_quotes(" ".join(b.get("lines") or [])))
        if m:
            items.append(_item("B-7b", "W", f"대명사 '{m.group(1)}' 대신 이름을 쓴다", k))

    # B-3b 줄 끝 마침표 (review_post가 코드로 먼저 지우므로, 남아 있으면 검수 없이 만든 초안)
    for k, b in paras:
        if any(_LINE_PERIOD.search(ln.rstrip()) for ln in b.get("lines") or []):
            items.append(_item("B-3b", "W", "줄 끝 마침표", k))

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

    # B-9b 표현 되풀이: 세 어절이 같은 표현이 다른 문단에 또 나옴 (따옴표 발언 밖, 2026-12-29 '돌연 눈물을 보이며' 두 번)
    first: dict[str, int] = {}
    for k, b in paras:
        words = _outside_quotes(" ".join(b.get("lines") or [])).split()
        grams = {" ".join(words[i:i + 3]) for i in range(len(words) - 2)}
        hit = next((g for g in sorted(grams) if len(g.replace(" ", "")) >= 6 and first.get(g, k) != k), None)
        if hit:
            items.append(_item("B-9b", "W", f"앞 문단과 같은 표현 반복: '{hit}'", k))
        for g in grams:
            first.setdefault(g, k)

    # B-9d 소제목 키워드: 소제목에 주인공·작품 이름이 하나도 없음 (2026-12-30, 홈판 분석 제안 7: 다른 연예 글은 소제목의 40~59%에 제목 키워드)
    keys = [norm_quote(x) for x in names + works if x]
    for k, b in enumerate(draft.get("blocks") or []):
        if b.get("type") == "heading" and keys and not any(x in norm_quote(b.get("text") or "") for x in keys):
            items.append(_item("B-9d", "W", f"소제목에 주인공·작품 이름 없음: {b.get('text')}", k))

    # B-9c 소제목 앞뒤: 소제목 뒤 첫 문단이 잇는 말로 시작하거나, 소제목 앞 문단이 여운(~텐데요)으로 끝남 (2026-12-29 사용자 지적)
    blocks = draft.get("blocks") or []
    for h, hb in enumerate(blocks):
        if hb.get("type") != "heading":
            continue
        nxt = next(((k, b) for k, b in paras if k > h), None)
        prv = next(((k, b) for k, b in reversed(paras) if k < h), None)
        if nxt and _LINK_START.match((nxt[1].get("lines") or [""])[0].strip()):
            items.append(_item("B-9c", "W", f"소제목 '{hb.get('text')}' 뒤 첫 줄이 앞 글에 기댐: {nxt[1]['lines'][0]}", nxt[0]))
        if prv and _OPEN_END.search(((prv[1].get("lines") or [""])[-1]).strip()):
            items.append(_item("B-9c", "W", f"소제목 '{hb.get('text')}' 앞 문단이 여운으로 끝남: {prv[1]['lines'][-1]}", prv[0]))

    # B-10 태그
    tags = [norm_quote(t) for t in draft.get("tags") or []]
    if not 6 <= len(tags) <= 10:  # 목표 8~10개, 6~7개 허용 (2026-12-30 홈판 분석)
        items.append(_item("B-10", "F", f"태그 {len(tags)}개 (6~10개, 목표 8~10개)"))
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


# ───────────────────────── 제목 검사 (REVIEW_RULES §2, TITLE_RULES §1-1·§3·§4·§6) ─────────────────────────

TITLE_LEN = (25, 40)
BROADCAST_EVENTS = {"예능", "방송발언", "작품출연", "작품공개", "시청률", "수상"}
HEAVY_EVENTS = {"사건사고", "사망", "건강"}
# TITLE_RULES §4: event_type → (1순위, 2순위)
TYPE_TABLE = {
    **dict.fromkeys(["열애", "결혼", "임신출산"], ("T1", "T3")),
    **dict.fromkeys(["결별", "이혼"], ("T2", "T1")),
    **dict.fromkeys(["근황", "가족", "자녀", "예능", "방송발언", "SNS"], ("T2", "T3")),
    **dict.fromkeys(["캐스팅", "작품출연"], ("T5", "T6")),
    **dict.fromkeys(["작품공개", "시청률"], ("T7", "T6")),
    **dict.fromkeys(["수상", "차트기록"], ("T6", "T4")),
    **dict.fromkeys(["컴백", "신곡", "앨범"], ("T4", "T1")),
    "기부선행": ("T1", "T4"),
    **dict.fromkeys(["사건사고", "사망", "건강"], ("T8", "T8")),
}
TYPE_BONUS = {"T2": 3, "T3": 3, "T1": 2, "T6": 2, "T4": 2, "T5": 1, "T7": 0, "T8": 0}
# 누구나 아는 장수 프로그램 줄임말만 허용 (TITLE_RULES §1-1)
WORK_ALIASES = {"슈퍼맨이돌아왔다": ["슈돌"], "나혼자산다": ["나혼산"], "미운우리새끼": ["미우새"]}

_SPECIAL = re.compile(r"[\[\]｜|/…]|!!|\?\?|\?!|\.{3,}|[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_YESNO_END = re.compile(r"(까|과연)\?*$")  # ~할까?·~일까?·~맡을까?·과연? (T2의 '이유?'·'어디길래?'는 통과)
_PLACE_ONLY = re.compile(r"(결승|무대|시상식|현장|방송)서")
_LIST_WORDS = re.compile(r"총정리|정리|라인업|일정|\d+화\s*\d+화|^\s*\[")
_SHOCK = re.compile(r"충격|경악|소름")


def _work_in(title_n: str, works: list[str]) -> bool:
    for w in works:
        wn = norm_quote(w)
        if wn and (wn in title_n or any(a in title_n for a in WORK_ALIASES.get(wn, []))):
            return True
    return False


def _body_norm(draft: dict[str, Any]) -> str:
    return norm_quote(" ".join(ln for _, b in paragraphs(draft) for ln in b.get("lines") or []))


def title_check(cand: dict[str, Any], material: dict[str, Any], draft: dict[str, Any]) -> dict[str, Any]:
    """후보 1개 → {rejected: [사유...], warnings: [...], score}. rejected가 비어야 통과."""
    text = " ".join(str(cand.get("text") or "").split())
    tn = norm_quote(text)
    typ = cand.get("type") or ""
    works = list(material.get("works") or [])
    person = (material.get("headline_people") or [""])[0]
    event = material.get("event_type") or ""
    status = material.get("status") or ""
    heavy = (material.get("tone") == "heavy") or event in HEAVY_EVENTS
    rej: list[str] = []
    warn: list[str] = []

    n = len(text)
    if not TITLE_LEN[0] <= n <= TITLE_LEN[1]:
        rej.append(f"T-1 길이 {n}자 (25~40자)")
    broadcast = event in BROADCAST_EVENTS or bool(works)
    has_work = _work_in(tn, works)
    if broadcast and works and not has_work:
        rej.append(f"T-2 프로그램·작품 이름 없음 ({', '.join(works)})")
    if _PLACE_ONLY.search(text) and not has_work:
        rej.append(f"T-3 이름 없는 장소 단어 '{_PLACE_ONLY.search(text).group(0)}'")
    if person and norm_quote(person) not in tn:
        rej.append(f"T-4 주인공 '{person}' 없음")
    m = _SPECIAL.search(text)
    if m:
        rej.append(f"T-5 특수문자 '{m.group(0)}'")
    if _YESNO_END.search(text):
        rej.append("T-6 예/아니오 질문으로 끝남")
    elif text.count("?") > 1 or ("?" in text and not text.endswith("?")):
        rej.append("T-6 '?'는 끝에 한 번만")
    if typ == "T2":
        ans = cand.get("hidden_answer") or ""
        words = [w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", ans) if len(w) >= 2]
        body = _body_norm(draft)
        hit = sum(1 for w in words if norm_quote(w[:-1] if len(w) > 2 else w) in body)  # 끝 조사 하나는 무시
        if not words or hit < max(1, len(words) // 2):
            rej.append("T-7 숨긴 답이 본문에 없음")
    src = norm_quote(source_text(material) + " " + str(material.get("summary") or ""))
    no_work = text
    for w in works:  # 프로그램 이름에 붙은 시즌 숫자(저스트 메이크업2)는 숫자 검사에서 뺀다
        no_work = re.sub(r"\s*".join(map(re.escape, w.replace(" ", ""))) + r"\s*\d*", " ", no_work)
    for num in re.findall(r"\d+", no_work):
        if num not in src:
            rej.append(f"T-8 원문에 없는 숫자 '{num}'")
    if status == "루머" and re.search(r"(했다|인정|확정)$", text):
        rej.append("T-9 루머 이슈에 단정 어미")
    elif status == "보도" and re.search(r"확정|인정", text):
        rej.append("T-9 보도 이슈에 '확정·인정'")
    if heavy and typ != "T8":
        rej.append("T-10 무거운 이슈는 T8만")
    if _SHOCK.search(text):
        (rej if heavy else warn).append(f"T-11 자극 표현 '{_SHOCK.search(text).group(0)}'")
    if _LIST_WORDS.search(text):
        rej.append(f"T-12 나열·말머리 '{_LIST_WORDS.search(text).group(0)}'")

    # 점수 (TITLE_RULES §6-4, 최고 10점)
    score = 2 if 30 <= n <= 38 else (1 if 39 <= n <= 40 else 0)
    bonus = TYPE_BONUS.get(typ, 0)
    if typ == "T2" and not text.endswith("?"):
        bonus = 0
    if typ == "T1" and ".." not in text:
        bonus = 0
    if typ == "T4" and not re.search(r"\d", text):
        bonus = 0
    score += bonus
    # 인물 이름이 앞쪽 1/3 안에 있으면 +2 (2026-12-30 제안 8, 이전: 앞 15자 +1)
    masked = tn
    for w in works:  # 프로그램 이름 안의 인물 이름(예: '신인감독 김연경2')은 세지 않음 (2026-12-30 시험)
        w = norm_quote(w)
        if w and person and norm_quote(person) in w:
            masked = masked.replace(w, "_" * len(w))
    pos = masked.find(norm_quote(person)) if person else -1
    if pos >= 0 and pos <= len(tn) / 3:
        score += 2
    elif person and pos >= 0:
        warn.append(f"T-14 인물 '{person}'이 제목 앞쪽 1/3 밖")
    if _NEWS_SHAPE.search(_outside_quotes(text)):
        score += 1
    facts = " ".join(f for kf in material.get("key_facts") or [] for f in kf.get("facts") or [])
    if any(num in facts for num in re.findall(r"\d+", text)):
        score += 1
    first = TYPE_TABLE.get(event, ("", ""))[0]
    if typ and typ == first:
        score += 1
    if not rej and score < 6:
        warn.append(f"T-13 점수 {score}점 (6점 미만)")
    return {"rejected": rej, "warnings": warn, "score": score}


def pick_title(draft: dict[str, Any], material: dict[str, Any]) -> dict[str, Any]:
    """후보 4개 검사 → 통과한 것 중 최고점(동점이면 §4 1순위 타입, 그다음 원래 순서). 전부 탈락이면 폴백 + W.
    draft의 title_candidates에 score·rejected·warnings를 채우고 title·title_status를 바꾼다."""
    first = TYPE_TABLE.get(material.get("event_type") or "", ("", ""))[0]
    passed = []
    for k, c in enumerate(draft.get("title_candidates") or []):
        r = title_check(c, material, draft)
        c.update(score=r["score"], rejected=r["rejected"] or None, warnings=r["warnings"] or None)
        if not r["rejected"]:
            passed.append((r["score"], c.get("type") == first, -k, c))
    if passed:
        best = max(passed, key=lambda x: x[:3])[3]
        draft["title"] = best["text"]
        draft["title_status"] = "checked"
        return {"grade": "W" if best.get("warnings") else "P", "title": best["text"], "fallback": False}
    person = (material.get("headline_people") or [""])[0]
    work = (material.get("works") or [""])[0]
    event = str(material.get("title") or "").split(",")[-1].strip()
    fb = f"{person}, {work}서 {event}" if work else f"{person}, {event}"
    draft["title"] = fb[:40].rstrip()
    draft["title_status"] = "fallback"
    return {"grade": "W", "title": draft["title"], "fallback": True}


def strip_line_periods(draft: dict[str, Any]) -> int:
    """코드로 고칠 수 있는 형식 문제: 줄 끝 마침표 한 개를 지운다 (REVIEW_RULES §6-2). → 고친 줄 수"""
    n = 0
    for _, b in paragraphs(draft):
        new = []
        for ln in b.get("lines") or []:
            fixed = _LINE_PERIOD.sub("", ln.rstrip())
            n += fixed != ln.rstrip()
            new.append(fixed)
        b["lines"] = new
    return n
