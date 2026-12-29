"""네이버 모바일 블로그 글목록 API로 제목·공감·댓글·카테고리 수집 (블로그당 최대 300개).

사용: python fetch.py <posts.json 출력 경로> [blogId ...]   (blogId 생략 시 2026-12-29 분석 대상 2곳)
조회수는 API가 주지 않는다.
"""
import json, time, urllib.request, html, sys
OUT = sys.argv[1]
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"
res = {}
BLOGS = sys.argv[2:] or ["dearwinterrain", "simusimuchig11"]
for bid in BLOGS:
    items = []
    for page in range(1, 11):
        url = f"https://m.blog.naver.com/api/blogs/{bid}/post-list?categoryNo=0&itemCount=30&page={page}"
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": f"https://m.blog.naver.com/PostList.naver?blogId={bid}"})
        d = json.load(urllib.request.urlopen(req, timeout=20))
        its = d["result"]["items"]
        if not its: break
        for it in its:
            items.append({"logNo": it["logNo"], "title": html.unescape(it["titleWithInspectMessage"]),
                "comment": it.get("commentCnt", 0), "like": it.get("sympathyCnt", 0),
                "category": it.get("categoryName"), "addDate": it.get("addDate")})
        time.sleep(0.7)
    res[bid] = items
    print(bid, len(items))
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
