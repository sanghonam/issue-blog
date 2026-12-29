"""후킹 세부 타입별 반응(공감/댓글) 비교 — TITLE_RULES.md §2 수치의 근거.

사용: python hook_subtypes.py <posts.json> [blogId]   (blogId 기본값 dearwinterrain)
"""
import json
import re
import statistics as st
import sys

SUBTYPES = {
    "답숨김 질문(끝, 의문사)": r"(어디|누구|이유|뭐|왜|몇|어떻|무슨)[^?]*\?$|길래\?",
    "반전 ~다고?/라고?": r"(다고|라고|이라니)\?$",
    "예/아니오 추측 ~까?": r"(까|나|ㄹ까|을까|일까)\?$",
    "중간 ? (질문 후 보충)": r"\?.+",
    "전언 ~라고!/~다고!/~했다": r"(라고|다고)!?$|했다$|밝혔다$",
    "인물 이름 끝맺음 도치": r"(는|한|던|은|된) [가-힣]{2,4}$",
    "대비(희비/만/vs)": r"희비|만 빠|무관|vs|반면",
    "감정 한마디 + ..": r"^[^,]{2,15}\.\.",
}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    posts = json.load(open(sys.argv[1], encoding="utf-8"))
    items = posts[sys.argv[2] if len(sys.argv) > 2 else "dearwinterrain"]
    print(f"전체 n={len(items)} 공감 {st.mean(i['like'] for i in items):.1f} 댓글 {st.mean(i['comment'] for i in items):.1f}")
    for name, pat in SUBTYPES.items():
        g = [i for i in items if re.search(pat, i["title"])]
        if not g:
            print(f"{name}: n=0")
            continue
        print(f"{name}: n={len(g)} 공감 {st.mean(i['like'] for i in g):.1f} 댓글 {st.mean(i['comment'] for i in g):.1f}")
        for i in sorted(g, key=lambda x: -x["like"] - 3 * x["comment"])[:4]:
            print(f"    {i['like']} / {i['comment']}  {i['title']}")


if __name__ == "__main__":
    main()
