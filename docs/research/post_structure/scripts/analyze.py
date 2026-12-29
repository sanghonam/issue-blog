"""posts_parsed.json → 글별 지표(metrics) + 블로그별·그룹별 집계(stats.json) + 화면 요약.

사용: python analyze.py <데이터 폴더>   (posts_parsed.json 을 읽고 stats.json 을 쓴다)
판정 규칙은 모두 이 파일의 정규식이 정의다 (보고서 '방법' 절 참고).
"""
import json, os, re, sys, statistics as st
from collections import Counter

D = sys.argv[1]
posts = json.load(open(os.path.join(D, "posts_parsed.json"), encoding="utf-8"))

HANGUL = re.compile(r"[가-힣]")
EMOJI = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
KAOMOJI = re.compile(r"[:;]\)|\^\^|\(\s*[´`'ㅎ^∗*].{0,6}\)")
CONNECT = ("는", "은", "고", "며", "서", "데", "면", "도", "를", "을", "가", "이", "에", "의", "와", "과", "로", "지만", "던", "한", "된", "인", "며")
OPINION = re.compile(r"저는|제가|저도|저희|나는|내가|나도|개인적으로|생각[이해하]|같아요|같네요|같더라|것 같|듯해|듯합|듯요|느낌|기대[가되돼]|궁금|아쉬|좋았|재밌|재미있|솔직히|진짜|너무|ㅋㅋ|ㅠ|ㅜ|설레|웃기|놀랐|충격|대박|싶더라|싶네|싶어|했더랬|더라고요|ㅎㅎ|!")
FACT = re.compile(r"방송된|방영된|밝혔|전했|전해졌|공개했|공개됐|공개된|보도|따르면|했다고|라고|이라고|됐다|알려졌|출연|예정|기준|발표|억 원|만 원|%")
ADDRESS = re.compile(r"여러분|보셨나요|아시나요|어떠세요|어떠신가요|어떻게 생각|궁금하시|댓글|공감|이웃|구독|하셨나요|받으셨나요|있으신가요|함께 보|같이 보|기억하시|알아볼까요|볼까요|해볼게요|드릴게요|정리해 ?봤|정리해볼")
SRC_CAP = re.compile(r"출처|사진\s*=|ⓒ|©|캡처|방송|tvN|KBS|SBS|MBC|JTBC|ENA|MBN|TV조선|채널A|넷플릭스|티빙|쿠팡|디즈니|웨이브|인스타그램|인스타|유튜브|X\(|SNS|연합뉴스|뉴스|일보|기자")


AMBIG = ("해라체(~다)", "반말(~야/~지/~네 등)", "명사·기타 종결")


def ending(line, stanza_end=True):
    """줄 끝 종결 형태. None = 문장이 이어지는 줄.
    ~다/반말/명사 종결은 연결형과 헷갈리므로 문단 마지막 줄이거나 문장부호로 끝날 때만 종결로 본다."""
    k = _ending(line)
    if k in AMBIG and not stanza_end and not re.search(r"[.!?~…]\W*$", line):
        return None
    return k


def _ending(line):
    t = re.sub(r"[\s\"'”’)\]]+$", "", line)
    q = "?" in t[-3:]
    hs = HANGUL.findall(t)
    if not hs:
        return None
    tail = re.sub(r"[^가-힣]+$", "", t)
    if not tail:
        return None
    last = tail[-1]
    two = tail[-2:]
    if two == "니다" or tail.endswith("니까"):
        kind = "합니다체"
    elif last in "요죠":
        kind = "해요체(~죠)" if last == "죠" else "해요체(~요)"
    elif last == "다":
        kind = "해라체(~다)"
    elif last in "음함임듯" or tail.endswith("것"):
        kind = "음슴체(~함/~음)"
    elif last in "야어지네래걸까니라" and len(tail) >= 2:
        kind = "반말(~야/~지/~네 등)"
    elif q:
        kind = "질문(기타)"
    else:
        kind = None if tail.endswith(CONNECT) or not re.search(r"[.!?~…]$", t) else "명사·기타 종결"
    if kind is None and q:
        kind = "질문(기타)"
    return kind


def text_lines(c):
    return [p["text"] for p in c.get("paras", [])]


def stanzas(comps):
    """빈 줄로 나뉜 문단(text 컴포넌트 안). 각 문단 = 줄 목록."""
    out = []
    for c in comps:
        if c["type"] != "text":
            continue
        cur = []
        for p in c["paras"]:
            if p["text"]:
                cur.append(p["text"])
            elif cur:
                out.append(cur); cur = []
        if cur:
            out.append(cur)
    return out


def img_kind(im):
    f = im["file"]
    if im["ext"] == "gif":
        return "GIF"
    if re.match(r"Screenshot_", f, re.I) or "스크린샷" in f or "캡처" in f:
        return "앱 화면 캡처(Screenshot_)"
    if re.match(r"\d{13}\.", f):
        return "직접 업로드(타임스탬프명)"
    if f.startswith("SE-"):
        return "에디터 업로드(SE-)"
    if "%" in f:
        return "원본 파일명(한글)"
    if re.match(r"[0-9a-f]{8}-[0-9a-f]{4}-", f):
        return "UUID명(다운로드/공유)"
    return "기타 파일명"


def aspect(im):
    if not im["w"] or not im["h"]:
        return "알수없음"
    r = im["w"] / im["h"]
    if r >= 2.0:
        return "초와이드 2:1 이상(크롭 캡처)"
    if 1.70 <= r < 2.0:
        return "16:9 근처(방송 화면형)"
    if r > 1.2:
        return "가로형(기타)"
    if r >= 0.9:
        return "정사각형"
    return "세로형"


def opener(comps):
    first = comps[0]["type"] if comps else None
    first_text = ""
    for c in comps:
        if c["type"] == "text":
            first_text = " ".join(t for t in text_lines(c) if t)[:200]
            if first_text:
                break
    if re.search(r"안녕하세요|안녕하십니까|입니다\s*:\)|입니다!", first_text[:60]):
        role = "인사·자기소개"
    elif re.search(r"\d+일\s*(방송|방영|공개)|[화회]에서는|방송된|방영된|공개된|첫 방송|OTT|넷플릭스|티빙|쿠팡", first_text):
        role = "방송·공개 정보(언제 어디서 무엇이)"
    elif re.search(r"\?", first_text[:120]):
        role = "질문·떡밥"
    else:
        role = "사건 요약"
    return first, role, first_text


def header_quote(comps):
    """사진 다음 첫 글 요소가 인용구(머리 라벨)인지. 있으면 그 문구."""
    for c in comps:
        if c.get("images"):
            continue
        if c["type"] == "quotation":
            return " / ".join(t for t in text_lines(c) if t)[:60]
        return ""
    return ""


def title_key(title, body):
    toks = {re.sub(r"[^가-힣A-Za-z0-9]", "", w) for w in re.split(r"[\s,·•.!?]+", title)}
    toks = sorted(t for t in toks if 2 <= len(t) <= 6)
    if not toks:
        return "", 0
    best = max(toks, key=lambda t: (body.count(t), len(t), t))
    return best, body.count(best)


def closing(comps):
    tail_types = [c["type"] for c in comps[-3:]]
    last_texts = []
    for c in reversed(comps):
        if c["type"] in ("text", "quotation"):
            last_texts = [t for t in text_lines(c) if t]
            if last_texts:
                break
    lt = " ".join(last_texts[-4:])
    kinds = []
    if "oglink" in tail_types:
        kinds.append("관련 글 링크카드")
    if re.search(r"권유|투자 판단|책임|바탕으로 정리|기준 시점", lt):
        kinds.append("면책·자료 출처 문구")
    if re.search(r"한편|이와 관련|또한 최근", lt):
        kinds.append("'한편' 근황·추가 소식")
    if re.search(r"다음 (주|회|화|이야기)|[0-9]+[화회]에서|기대됩니다|기대되네요|기대돼|어떻게 될지|궁금해지네요|궁금하네요|궁금합니다", lt):
        kinds.append("다음 전개 기대·예고")
    if re.search(r"\?", lt) and ADDRESS.search(lt) or re.search(r"어떻게 생각|어떠세요|어떠신가요", lt):
        kinds.append("독자 질문")
    if re.search(r"공감|댓글|이웃|구독", lt):
        kinds.append("공감·구독 유도")
    if re.search(r"방송|방영|시청|OTT|넷플릭스|티빙|쿠팡|웨이브|매주|밤 ?\d+시", lt):
        kinds.append("방송 시간·시청 정보")
    if OPINION.search(lt):
        kinds.append("1인칭 소감")
    return kinds or ["사실 문장으로 끝"], lt[:120]


def seq(comps):
    m = {"text": "T", "image": "I", "imageGroup": "G", "quotation": "Q", "horizontalLine": "-", "oglink": "L",
         "oembed": "V", "video": "V", "table": "B", "placesMap": "M", "imageStrip": "G"}
    return "".join(m.get(c["type"], "?") for c in comps if c["type"] != "documentTitle")


def metrics(p):
    comps = [c for c in p["components"] if c["type"] != "documentTitle"]
    lines = []  # (text, component index)
    for i, c in enumerate(comps):
        if c["type"] in ("text", "quotation"):
            for t in text_lines(c):
                if t:
                    lines.append((t, i, c["type"]))
    body = "\n".join(t for t, _, _ in lines)
    images = []
    for i, c in enumerate(comps):
        for im in c.get("images", []):
            images.append(dict(im, idx=i, caption=c.get("caption", ""), group=c["type"] != "image"))
    n_img = len(images)
    # 이미지 사이 텍스트 간격(글자 수, 공백 제외): 이미지 컴포넌트 사이 text/quotation 글자 합
    gaps, cur, seen_img = [], 0, False
    for c in comps:
        if c.get("images"):
            if seen_img:
                gaps.append(cur)
            seen_img, cur = True, 0
        elif c["type"] in ("text", "quotation"):
            cur += sum(len(re.sub(r"\s", "", t)) for t in text_lines(c))
    # 이미지 연속 묶음(텍스트 없이 이어진 이미지 수)
    runs, r = [], 0
    for c in comps:
        if c.get("images"):
            r += len(c["images"])
        elif c["type"] in ("text", "quotation") and any(text_lines(c)):
            if r:
                runs.append(r)
            r = 0
    if r:
        runs.append(r)
    # 문장(종결 줄)
    ends = []  # (text, comp idx, ending, 인용 발언 여부)
    for i, c in enumerate(comps):
        if c["type"] != "text":
            continue
        ps = [pp["text"] for pp in c["paras"]]
        inq = False
        for j, t in enumerate(ps):
            if not t:
                continue
            nq = len(re.findall(r'["“”]', t))
            quoted = inq or nq > 0
            if nq % 2 == 1:
                inq = not inq
            last = j + 1 >= len(ps) or not ps[j + 1]
            ends.append((t, i, ending(t, last), quoted))
    sents = [(t, i, e) for t, i, e, q in ends if e and not q]
    quoted_sents = [(t, i, e) for t, i, e, q in ends if e and q]
    n_text_lines = len(ends)
    op = [(t, i) for t, i, e in sents if OPINION.search(t)]
    fa = [(t, i) for t, i, e in sents if FACT.search(t) and not OPINION.search(t)]
    # 의견 위치(글 앞 1/3, 중간, 끝 1/3) — 컴포넌트 순서 기준
    n = max(len(comps), 1)
    pos = Counter("앞" if i < n / 3 else "중간" if i < 2 * n / 3 else "끝" for _, i in op)
    stz = stanzas(comps)
    paras_all = [pp for c in comps if c["type"] in ("text", "quotation") for pp in c["paras"] if pp["text"]]
    align = Counter(pp["align"] for pp in paras_all)
    first, role, first_text = opener(comps)
    close, close_text = closing(comps)
    tags = p["tags"]
    # 핵심어 반복: 제목 어절(2~6자) 중 본문에 가장 많이 나온 것
    key, key_cnt = title_key(p["title"], body)
    types = Counter(c["type"] for c in comps)
    styles = Counter(f"{c['type']}:{c['style']}" for c in comps if c["type"] in ("quotation", "horizontalLine", "oglink"))
    return {
        "blogId": p["blogId"], "logNo": p["logNo"], "title": p["title"], "group": p["group"], "kind": p["kind"],
        "like": p["like"], "comment": p["comment"], "score": p["score"],
        "chars": len(body), "chars_nospace": len(re.sub(r"\s", "", body)),
        "text_lines": n_text_lines, "stanzas": len(stz),
        "lines_per_stanza": round(st.mean(len(s) for s in stz), 2) if stz else 0,
        "sents": len(sents), "sents_per_stanza": round(len(sents) / len(stz), 2) if stz else 0,
        "chars_per_line": round(st.mean(len(t) for t, _, _ in lines), 1) if lines else 0,
        "endings": dict(Counter(e for _, _, e in sents)),
        "quoted_endings": dict(Counter(e for _, _, e in quoted_sents)),
        "quoted_line_ratio": round(sum(1 for e in ends if e[3]) / len(ends), 3) if ends else 0,
        "question_sents": sum(1 for t, _, _ in sents if "?" in t),
        "opinion_sents": len(op), "fact_sents": len(fa),
        "opinion_ratio": round(len(op) / len(sents), 3) if sents else 0,
        "opinion_pos": dict(pos),
        "address_lines": sum(1 for t, _, _ in lines if ADDRESS.search(t)),
        "kk": body.count("ㅋㅋ"), "tt": len(re.findall(r"ㅠ|ㅜ", body)), "hh": body.count("ㅎㅎ"),
        "emoji": len(EMOJI.findall(body)), "kaomoji": len(KAOMOJI.findall(body)),
        "excl": body.count("!"), "ellipsis": len(re.findall(r"\.\.|…", body)), "tilde": body.count("~"),
        "images": n_img, "gif": sum(1 for im in images if im["ext"] == "gif"),
        "img_kinds": dict(Counter(img_kind(im) for im in images)),
        "img_aspect": dict(Counter(aspect(im) for im in images)),
        "img_captioned": sum(1 for c in comps if c.get("images") and c.get("caption")),
        "img_comps": sum(1 for c in comps if c.get("images")),
        "img_caption_src": sum(1 for c in comps if c.get("images") and c.get("caption") and SRC_CAP.search(c["caption"])),
        "captions": [c["caption"] for c in comps if c.get("images") and c.get("caption")],
        "gap_median": st.median(gaps) if gaps else None, "gap_mean": round(st.mean(gaps), 1) if gaps else None,
        "img_run_max": max(runs) if runs else 0, "img_run_mean": round(st.mean(runs), 2) if runs else 0,
        "first_comp": first, "opener": role, "first_text": first_text, "header_quote": header_quote(comps),
        "first_img": (img_kind(images[0]) + f" {images[0]['w']}x{images[0]['h']}") if images else "",
        "closing": close, "closing_text": close_text,
        "types": dict(types), "styles": dict(styles),
        "para_align": dict(align),
        "para_bold": sum(1 for pp in paras_all if pp["bold"]), "para_n": len(paras_all),
        "para_fs": dict(Counter(f for pp in paras_all for f in pp["fs"])),
        "para_color": sum(1 for pp in paras_all if pp["color"] and pp["color"] != ["#000000"] and pp["color"] != ["#333333"]),
        "para_bg": sum(1 for pp in paras_all if pp["bg"] and pp["bg"] != ["#ffffff"]),
        "para_font": dict(Counter(f for pp in paras_all for f in pp["font"])),
        "tables": [{"rows": c["rows"], "cols": c["cols"]} for c in comps if c["type"] == "table"],
        "oglink_domains": [c["domain"] for c in comps if c["type"] == "oglink"],
        "oembed_domains": [c["domain"] for c in comps if c["type"] == "oembed"],
        "tags": len(tags), "key": key, "key_cnt": key_cnt,
        "key_per_1k": round(key_cnt / len(re.sub(r"\s", "", body)) * 1000, 2) if key and body else 0,
        "seq": seq(comps),
        "first_quote_idx": next((i for i, c in enumerate(comps) if c["type"] == "quotation"), None),
        "n_comps": len(comps),
    }


M = [metrics(p) for p in posts]


def agg(rows):
    def med(k):
        v = [r[k] for r in rows if r[k] is not None]
        return st.median(v) if v else None
    def mean(k):
        v = [r[k] for r in rows if r[k] is not None]
        return round(st.mean(v), 1) if v else None
    num = ["chars", "chars_nospace", "text_lines", "stanzas", "lines_per_stanza", "sents", "sents_per_stanza", "chars_per_line",
           "opinion_ratio", "quoted_line_ratio", "opinion_sents", "fact_sents", "question_sents", "address_lines", "kk", "tt", "hh", "emoji", "kaomoji",
           "excl", "ellipsis", "tilde", "images", "gif", "img_captioned", "img_caption_src", "gap_median", "img_run_max",
           "img_run_mean", "tags", "key_cnt", "key_per_1k", "n_comps", "score", "like", "comment"]
    out = {"n": len(rows), "median": {k: med(k) for k in num}, "mean": {k: mean(k) for k in num},
           "min": {k: min(r[k] for r in rows if r[k] is not None) for k in ["chars_nospace", "images"]},
           "max": {k: max(r[k] for r in rows if r[k] is not None) for k in ["chars_nospace", "images"]}}
    def total(k):
        c = Counter()
        for r in rows:
            c.update(r[k])
        return dict(c.most_common())
    for k in ["endings", "quoted_endings", "img_kinds", "img_aspect", "types", "styles", "para_align", "para_fs", "para_font", "opinion_pos"]:
        out[k] = total(k)
    out["posts_with"] = {t: sum(1 for r in rows if r["types"].get(t)) for t in
                         ["quotation", "horizontalLine", "oglink", "oembed", "video", "table", "placesMap", "imageGroup", "imageStrip"]}
    out["posts_with_style"] = {s: sum(1 for r in rows if r["styles"].get(s)) for s in sorted({s for r in rows for s in r["styles"]})}
    out["per_post_type"] = {t: round(sum(r["types"].get(t, 0) for r in rows) / len(rows), 2) for t in sorted({t for r in rows for t in r["types"]})}
    out["header_quote_posts"] = sum(1 for r in rows if r["header_quote"])
    out["opener"] = dict(Counter(r["opener"] for r in rows).most_common())
    out["first_comp"] = dict(Counter(r["first_comp"] for r in rows).most_common())
    out["closing"] = dict(Counter(k for r in rows for k in r["closing"]).most_common())
    pn = sum(r["para_n"] for r in rows) or 1
    out["para_rates"] = {"bold": round(sum(r["para_bold"] for r in rows) / pn, 3),
                         "color": round(sum(r["para_color"] for r in rows) / pn, 3),
                         "bg": round(sum(r["para_bg"] for r in rows) / pn, 3)}
    ic = sum(r["img_comps"] for r in rows) or 1
    out["caption_rate"] = round(sum(r["img_captioned"] for r in rows) / ic, 3)
    out["caption_src_rate"] = round(sum(r["img_caption_src"] for r in rows) / ic, 3)
    out["posts_with_gif"] = sum(1 for r in rows if r["gif"])
    out["posts_with_kk_or_tt"] = sum(1 for r in rows if r["kk"] or r["tt"])
    out["posts_with_emoji"] = sum(1 for r in rows if r["emoji"] or r["kaomoji"])
    out["posts_with_table"] = sum(1 for r in rows if r["tables"])
    return out


def spearman(xs, ys):
    def rank(v):
        s = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v); i = 0
        while i < len(s):
            j = i
            while j + 1 < len(s) and v[s[j + 1]] == v[s[i]]:
                j += 1
            for k in range(i, j + 1):
                r[s[k]] = (i + j) / 2
            i = j + 1
        return r
    rx, ry = rank(xs), rank(ys)
    mx, my = st.mean(rx), st.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return round(num / den, 2) if den else None


def ngrams(rows_posts, n=3, min_posts=4):
    c = Counter()
    for p in rows_posts:
        toks = set()
        joined = " ".join(pp["text"] for comp in p["components"] for pp in comp.get("paras", []))
        w = re.findall(r"[가-힣A-Za-z0-9]+", joined)
        for i in range(len(w) - n + 1):
            toks.add(" ".join(w[i:i + n]))
        c.update(toks)
    return [(g, k) for g, k in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:40] if k >= min_posts]


def final_words(rows_posts, min_posts=4):
    """문장 끝 어절(상투 서술어) — 몇 개 글에 나오는지."""
    c = Counter()
    for p in rows_posts:
        ws = set()
        for comp in p["components"]:
            if comp["type"] != "text":
                continue
            for pp in comp["paras"]:
                w = re.findall(r"[가-힣]+", pp["text"])
                if w and ending(pp["text"]):
                    ws.add(w[-1])
        c.update(ws)
    return [(g, k) for g, k in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:30] if k >= min_posts]


stats = {"posts": M, "blogs": {}}
for blog in ["dearwinterrain", "simusimuchig11"]:
    rows = [r for r in M if r["blogId"] == blog]
    b = {"all": agg(rows)}
    for g in ["top", "middle", "bottom"]:
        b[g] = agg([r for r in rows if r["group"] == g])
    if blog == "dearwinterrain":
        for k in ["issue", "review"]:
            b[k] = agg([r for r in rows if r["kind"] == k])
            for g in ["top", "bottom"]:
                b[f"{k}_{g}"] = agg([r for r in rows if r["kind"] == k and r["group"] == g])
    b["spearman_vs_score"] = {k: spearman([r[k] for r in rows], [r["score"] for r in rows])
                              for k in ["chars_nospace", "images", "opinion_ratio", "quoted_line_ratio", "stanzas", "address_lines", "tags", "key_per_1k", "n_comps", "gap_median"]
                              if all(r[k] is not None for r in rows)}
    b["phrases_3gram"] = ngrams([p for p in posts if p["blogId"] == blog], 3, 4)
    b["phrases_2gram"] = ngrams([p for p in posts if p["blogId"] == blog], 2, 6)
    b["final_words"] = final_words([p for p in posts if p["blogId"] == blog])
    if blog == "dearwinterrain":
        for k in ["issue", "review"]:
            b[f"phrases_3gram_{k}"] = ngrams([p for p in posts if p["blogId"] == blog and p["kind"] == k], 3, 3)
            b[f"final_words_{k}"] = final_words([p for p in posts if p["blogId"] == blog and p["kind"] == k], 3)
    stats["blogs"][blog] = b

json.dump(stats, open(os.path.join(D, "stats.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# 화면 요약
for blog, b in stats["blogs"].items():
    a = b["all"]
    print(f"== {blog} n={a['n']}")
    for k in ["chars_nospace", "chars", "images", "stanzas", "sents", "lines_per_stanza", "sents_per_stanza", "chars_per_line", "opinion_ratio", "gap_median", "tags", "key_per_1k"]:
        print(f"  {k}: median {a['median'][k]} mean {a['mean'][k]}")
    print("  header_quote_posts", a["header_quote_posts"])
    for k in ["endings", "quoted_endings", "opener", "first_comp", "closing", "img_kinds", "img_aspect", "posts_with", "posts_with_style", "per_post_type", "para_align", "para_rates", "para_fs", "para_font", "opinion_pos"]:
        print(f"  {k}: {a[k]}")
    print(f"  caption_rate {a['caption_rate']} src {a['caption_src_rate']} gif_posts {a['posts_with_gif']} kk/tt posts {a['posts_with_kk_or_tt']} emoji posts {a['posts_with_emoji']}")
    for g in ["top", "middle", "bottom"] + (["issue", "review", "issue_top", "issue_bottom", "review_top", "review_bottom"] if blog == "dearwinterrain" else []):
        m = b[g]["median"]
        print(f"  [{g} n={b[g]['n']}] score {m['score']} chars {m['chars_nospace']} img {m['images']} op {m['opinion_ratio']} stz {m['stanzas']} gap {m['gap_median']} addr {m['address_lines']} tags {m['tags']} key1k {m['key_per_1k']} comps {m['n_comps']} cap {b[g]['caption_rate']} opener {b[g]['opener']} closing {b[g]['closing']}")
    print("  spearman", b["spearman_vs_score"])
    print("  3gram", b["phrases_3gram"][:20])
    print("  2gram", b["phrases_2gram"][:20])
    print("  final_words", b["final_words"][:25])
    for k in ["issue", "review"]:
        if f"final_words_{k}" in b:
            print(f"  final_words_{k}", b[f"final_words_{k}"][:20])
            print(f"  3gram_{k}", b[f"phrases_3gram_{k}"][:15])
