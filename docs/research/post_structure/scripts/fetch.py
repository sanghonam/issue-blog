"""표본 선정 + 글 본문 HTML 수집 (이미지 파일은 받지 않는다. HTML만 저장).

사용: python fetch.py <title_analysis posts.json> <출력 폴더>
  → <출력 폴더>/samples.json (표본 목록), <출력 폴더>/html/{blogId}_{logNo}.html

표본 규칙 (반응 점수 = 공감 + 댓글×3, 동점은 logNo 내림차순):
- dearwinterrain(연예): 글을 '회차 리뷰'(제목에 N화/N회/리뷰/결말/회차/예고)와 '인물 이슈'로 나눈다.
  상위 = 이슈 상위 7 + 리뷰 상위 3, 중간 = 전체 중앙값 근처의 이슈 2 + 리뷰 2, 하위 = 이슈 하위 3 + 리뷰 하위 3 → 20개
- simusimuchig11(경제): 이슈 뉴스 카테고리 '주린이 경제뉴스'만 쓴다.
  상위 10 + 중간(중앙값 근처) 4 + 하위 6 → 20개
"""
import json, os, re, sys, time, urllib.request

SRC, OUT = sys.argv[1], sys.argv[2]
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"
REVIEW = re.compile(r"\d+\s*[화회]|리뷰|결말|회차|예고")


def score(p):
    return p["like"] + 3 * p["comment"]


def ranked(items):
    return sorted(items, key=lambda p: (-score(p), -p["logNo"]))


def middle(items, n, exclude):
    """전체 중앙값 점수에 가까운 순서로 n개."""
    allr = ranked(items)
    med = score(allr[len(allr) // 2])
    cand = [p for p in sorted(items, key=lambda p: (abs(score(p) - med), -p["logNo"])) if p["logNo"] not in exclude]
    return cand[:n]


def pick(blog, items):
    out = []
    def add(lst, group):
        for p in lst:
            out.append(dict(p, blogId=blog, group=group, score=score(p),
                            kind=("review" if REVIEW.search(p["title"]) else "issue") if blog == "dearwinterrain" else "econ"))
    if blog == "dearwinterrain":
        iss = ranked([p for p in items if not REVIEW.search(p["title"])])
        rev = ranked([p for p in items if REVIEW.search(p["title"])])
        add(iss[:7] + rev[:3], "top")
        add(iss[-3:] + rev[-3:], "bottom")
        used = {p["logNo"] for p in out}
        add(middle(iss, 2, used) + middle(rev, 2, used), "middle")
    else:
        econ = ranked([p for p in items if p["category"] == "주린이 경제뉴스"])
        add(econ[:10], "top")
        add(econ[-6:], "bottom")
        used = {p["logNo"] for p in out}
        add(middle(econ, 4, used), "middle")
    return out


posts = json.load(open(SRC, encoding="utf-8"))
samples = []
for blog in ["dearwinterrain", "simusimuchig11"]:
    samples += pick(blog, posts[blog])
os.makedirs(os.path.join(OUT, "html"), exist_ok=True)
json.dump(samples, open(os.path.join(OUT, "samples.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

for s in samples:
    path = os.path.join(OUT, "html", f"{s['blogId']}_{s['logNo']}.html")
    if os.path.exists(path):
        continue
    url = f"https://m.blog.naver.com/PostView.naver?blogId={s['blogId']}&logNo={s['logNo']}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    body = urllib.request.urlopen(req, timeout=20).read()
    open(path, "wb").write(body)
    print("fetched", s["blogId"], s["logNo"], len(body))
    time.sleep(1.0)
print("samples", len(samples))
