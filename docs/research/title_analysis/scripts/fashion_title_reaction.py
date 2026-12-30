"""홈판 스타 패션 글 제목 36개: 제목 모양·타입별 반응(공감·댓글·노출 횟수) 비교. 2026-12-30.
원자료: data/homefeed (Stage 8 수집). 공감 수가 수집되지 않은 글(None)은 공감 계산에서 뺀다.
python -X utf8 docs/research/title_analysis/scripts/fashion_title_reaction.py
"""
import json,re,sys,statistics as S
sys.path.insert(0,'.')
from pathlib import Path
from stages.stage08_homefeed import fashion as F
d=Path("C:/Users/biosi/OneDrive/바탕 화면/issue_blog/data/homefeed")
data=F.load(d); labels=json.loads((d/"title_labels.json").read_text(encoding="utf-8"))
recs=F.select(F.build_records(data)["recs"], labels)["SF_HF"]
seen={}
for r in recs: seen.setdefault(r["title"], r)
rs=list(seen.values())
END=r"(룩|패션|코디|패딩|자켓|재킷|가방|코트|니트|운동화|후리스|비니|벨트|샷|에르메스|입어요|바라클라바|트리밍버드|따라입기|코디법|셋업|슈즈|플리스 자켓)[?!.;]*$"
def shape(r):
    t=r["title"]; names=[n for n in (r.get("names") or []) if n in t]
    idx=min([t.index(n) for n in names], default=-1)
    if idx<0: return "인물 없음/모름"
    if idx<=1: return "인물 맨 앞"
    pre=t[:idx]
    if ".." in pre or "…" in pre: return "훅.. 인물"
    if "?" in pre or "!" in pre: return "훅? 인물"
    return "꾸밈말 인물"
rows=[]
for r in rs:
    sub=(r.get("blog") or {}).get("subscribers") or 1
    rows.append(dict(t=r["title"],blog=r["blog_id"],like=r.get("like"),cmt=r.get("comment_n") or 0,exp=(r.get("hf") or {}).get("exposures") or 0,
        sub=sub,lk=(1000*r["like"]/sub) if r.get("like") is not None else None,shape=shape(r),endi=bool(re.search(END,r["title"].strip())),
        price=bool(re.search(r"가격|만원|만 원|얼마|원짜리",r["title"])),q=("?" in r["title"]),dots=(".." in r["title"] or "…" in r["title"])))
med=lambda xs: (round(S.median([x for x in xs if x is not None]),1) if [x for x in xs if x is not None] else "-")
def grp(name,key):
    print(f"\n## {name}")
    ks=sorted({key(x) for x in rows},key=str)
    for k in ks:
        g=[x for x in rows if key(x)==k]
        print(f"{str(k):14} n={len(g):2} (공감 있음 {sum(1 for x in g if x['like'] is not None):2})  공감 {med([x['like'] for x in g]):>6}  댓글 {med([x['cmt'] for x in g]):>5}  노출 {med([x['exp'] for x in g]):>4}  구독1천당공감 {med([x['lk'] for x in g]):>5}")
grp("전체",lambda x:"전체")
grp("모양",lambda x:x["shape"])
grp("아이템으로 끝남",lambda x:x["endi"])
grp("가격 단어",lambda x:x["price"])
grp("물음표",lambda x:x["q"])
grp("말줄임",lambda x:x["dots"])
grp("길이",lambda x:"~29" if len(x['t'])<30 else ("30~38" if len(x['t'])<=38 else "39~"))
print("\n## 공감 상위 12")
for x in sorted([x for x in rows if x["like"] is not None],key=lambda x:-x["like"])[:12]:
    print(f"{x['like']:4} 댓{x['cmt']:3} 노출{x['exp']:2} 구독{x['sub']:6} [{x['shape']}] {x['t']}")
print("\n## 구독 1천명당 공감 상위 10")
for x in sorted([x for x in rows if x["lk"] is not None],key=lambda x:-x["lk"])[:10]:
    print(f"{x['lk']:6.1f} 공감{x['like']:4} [{x['shape']}] {x['t']}")
print("\n## 노출 횟수 상위 10")
for x in sorted(rows,key=lambda x:(-x["exp"],-(x['like'] or 0)))[:10]:
    print(f"노출{x['exp']:2} 공감{str(x['like']):>4} [{x['shape']}] {x['t']}")
def kind(t):
    if re.search(r"따라|코디법|처럼 입|입어요",t): return "P6 따라입기"
    if re.search(r"얼마|브랜드|어디 거|정보|배송|품절|받는다",t): return "P2/P3 브랜드·가격·판매 궁금증"
    if re.search(r"가격|만원|만 원|원짜리|비싼",t): return "P1 가격 비교"
    if re.search(r"공항|시상식|유튜브|인스타|데이트|하객|생일|스키장|여행|파티|핑계고|도시여자",t): return "P5 장면"
    return "P4 스타일 감탄 등"
print()
grp("타입(제목 낱말로 나눔)",lambda x:kind(x["t"]))
for k in sorted({kind(x['t']) for x in rows}):
    print("\n#",k)
    for x in sorted([x for x in rows if kind(x['t'])==k],key=lambda x:-(x['like'] if x['like'] is not None else -1)): print(f"  {str(x['like']):>4} 댓{x['cmt']:3} 노출{x['exp']:2} {x['t']}")
