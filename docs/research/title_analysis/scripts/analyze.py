"""제목 길이·특수문자·후킹 타입·구조 집계 (반응 상위 20% vs 나머지).

사용: python analyze.py <posts.json> <stats.json 출력 경로>
"""
import json, re, sys, statistics as st
from collections import Counter
sys.stdout.reconfigure(encoding="utf-8")
d = json.load(open(sys.argv[1], encoding="utf-8"))
HOOKS = {
 "질문·궁금증형": lambda t: "?" in t,
 "말줄임 여운형(..)": lambda t: bool(re.search(r"\.\.|…", t)),
 "감탄·리액션형": lambda t: bool(re.search(r"대박|미쳤|충격|당황|놀|헐|역대급|폭탄|!|ㅋ|ㅠ|화가남|노잼|최고", t)),
 "숫자·구체수치형": lambda t: bool(re.search(r"\d", t)),
 "정보·정리형(설명형)": lambda t: bool(re.search(r"정리|뜻|일정|발표일|발표시간|방법|신청|대상|총정리|차이|가계도|프로필|추천|라인업|모음|전망", t)),
 "이유·원인 제시형": lambda t: "이유" in t or "왜" in t,
 "드라마 회차·결말형": lambda t: bool(re.search(r"\d+화|결말|리뷰|파트\d", t)),
 "인용·발언형": lambda t: bool(re.search(r"[\"'“”‘’]|라고|다고|라는|다는", t)),
 "비교·대조형": lambda t: bool(re.search(r"vs|VS|누구는|보다|차이|비교|닮", t)),
 "근황·공개형": lambda t: bool(re.search(r"근황|공개|결혼|이혼|재혼|열애|예비신부|아들|딸|자녀", t)),
 "1인칭·공감 화법형": lambda t: bool(re.search(r"저는|나는|솔직히|챙겨봄|당황함|줘라|하잖|네요|ㅠ|ㅋ|봄$|함$|다들|우리", t)),
}
def special(t):
    return [c for c in t if not re.match(r"[\w\s]", c)]
def ending(t):
    t=t.strip()
    if t.endswith("?"): return "물음표(?)"
    if t.endswith("!"): return "느낌표(!)"
    if re.search(r"\d+화$|결말$", t): return "회차·결말 키워드"
    if re.search(r"(다|요|네|죠|음|함|봄|임)$", t): return "서술 어미(~다/~요/~함)"
    if re.search(r"(정리|이유|방법|전망|일정|차이|비교|대상|근황|공개|추천|프로필|모음)$", t): return "명사 종결(정리/이유 등)"
    return "명사·이름 종결"
def struct(t):
    if "｜" in t or "|" in t: return "A｜B (주제｜세부정보)"
    if re.search(r"\.\.|…", t): return "A.. B (감정·떡밥.. 사실)"
    if "?" in t and t.index("?") < len(t)-1: return "A? B (질문 후 보충)"
    if "," in t: return "A, B (쉼표 2분절)"
    return "단문(1분절)"
out = {}
for bid, its in d.items():
    for i in its:
        i["eng"] = i["like"] + i["comment"]*3
    its_sorted = sorted(its, key=lambda x: -x["eng"])
    n = len(its); top = its_sorted[: max(1, n//5)]; rest = its_sorted[n//5:]
    def stats(group):
        L=[len(i["title"]) for i in group]; L2=[len(i["title"].replace(" ","")) for i in group]
        r={"n":len(group),"len_mean":round(st.mean(L),1),"len_median":st.median(L),"len_nospace_mean":round(st.mean(L2),1),
           "len_min":min(L),"len_max":max(L),"words_mean":round(st.mean(len(i["title"].split()) for i in group),1),
           "like_mean":round(st.mean(i["like"] for i in group),1),"comment_mean":round(st.mean(i["comment"] for i in group),1)}
        bins=Counter((len(i["title"])//5)*5 for i in group); r["len_bins"]=dict(sorted(bins.items()))
        sc=Counter(); 
        for i in group: sc.update(special(i["title"]))
        r["special"]=sc.most_common(12)
        r["special_per_title"]={c: round(sum(1 for i in group if c in i["title"])/len(group)*100,1) for c,_ in sc.most_common(12)}
        r["hooks"]={k: round(sum(1 for i in group if f(i["title"]))/len(group)*100,1) for k,f in HOOKS.items()}
        r["ending"]={k: round(v/len(group)*100,1) for k,v in Counter(ending(i["title"]) for i in group).most_common()}
        r["struct"]={k: round(v/len(group)*100,1) for k,v in Counter(struct(i["title"]) for i in group).most_common()}
        r["hook_count_mean"]=round(st.mean(sum(f(i["title"]) for f in HOOKS.values()) for i in group),2)
        return r
    hook_eng = {}
    for k,f in HOOKS.items():
        g=[i for i in its if f(i["title"])]; ng=[i for i in its if not f(i["title"])]
        if g and ng: hook_eng[k]={"n":len(g),"with":round(st.mean(i["like"] for i in g),1),"without":round(st.mean(i["like"] for i in ng),1),
            "cmt_with":round(st.mean(i["comment"] for i in g),1),"cmt_without":round(st.mean(i["comment"] for i in ng),1)}
    cat = {}
    for c,v in Counter(i["category"] for i in its).items():
        g=[i for i in its if i["category"]==c]
        cat[c]={"n":v,"like":round(st.mean(i["like"] for i in g),1),"cmt":round(st.mean(i["comment"] for i in g),1)}
    out[bid]={"all":stats(its),"top20":stats(top),"rest":stats(rest),"hook_eng":hook_eng,"category":cat,
              "top_titles":[(i["like"],i["comment"],i["title"]) for i in its_sorted[:30]],
              "bottom_titles":[(i["like"],i["comment"],i["title"]) for i in its_sorted[-10:]]}
json.dump(out, open(sys.argv[2],"w",encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
