"""stats.json → 보고서에 넣는 마크다운 표 (tables.md). 보고서 수치는 이 출력에서 옮긴다.

사용: python tables.py <데이터 폴더>
"""
import json, os, sys

D = sys.argv[1]
S = json.load(open(os.path.join(D, "stats.json"), encoding="utf-8"))
B = S["blogs"]
out = []
w = out.append
GK = {"top": "상위", "middle": "중간", "bottom": "하위"}
KK = {"issue": "인물 이슈", "review": "회차 리뷰", "econ": "경제 뉴스"}


def f(x, d=0):
    if x is None:
        return "-"
    return f"{x:.{d}f}" if isinstance(x, float) else str(x)


w("## 표본 목록\n")
w("| 블로그 | 그룹 | 유형 | logNo | 제목 | 공감 | 댓글 | 점수 |\n|---|---|---|---|---|---|---|---|")
order = {"top": 0, "middle": 1, "bottom": 2}
for r in sorted(S["posts"], key=lambda r: (r["blogId"], order[r["group"]], -r["score"])):
    w(f"| {r['blogId']} | {GK[r['group']]} | {KK[r['kind']]} | {r['logNo']} | {r['title'].replace('|', '｜')} | {r['like']} | {r['comment']} | {r['score']} |")

w("\n## 블로그별 기본 지표 (중앙값, 괄호는 평균)\n")
rows = [("본문 글자 수(공백 제외)", "chars_nospace", 0), ("본문 글자 수(공백 포함)", "chars", 0), ("이미지 수", "images", 1),
        ("이미지 사이 글자 수", "gap_median", 1), ("텍스트 없이 이어 붙인 이미지 수(평균 묶음)", "img_run_mean", 2),
        ("문단 수(빈 줄로 나뉜 덩어리)", "stanzas", 1), ("문단당 줄 수", "lines_per_stanza", 2), ("줄당 글자 수", "chars_per_line", 1),
        ("문장 수(종결 줄)", "sents", 1), ("1인칭 의견·감상 문장 비율", "opinion_ratio", 3), ("직접 인용 발언 줄 비율", "quoted_line_ratio", 3),
        ("태그 수", "tags", 1), ("제목 핵심어 본문 반복 횟수", "key_cnt", 1), ("핵심어 1천 자당 횟수", "key_per_1k", 2), ("컴포넌트 수", "n_comps", 1)]
cols = [("dearwinterrain", "all"), ("dearwinterrain", "issue"), ("dearwinterrain", "review"), ("simusimuchig11", "all")]
w("| 지표 | 연예 전체 (20) | 연예·인물 이슈 (12) | 연예·회차 리뷰 (8) | 경제 전체 (20) |\n|---|---|---|---|---|")
for name, k, d in rows:
    w(f"| {name} | " + " | ".join(f"{f(B[b][g]['median'][k], d)} ({f(B[b][g]['mean'][k], d)})" for b, g in cols) + " |")

w("\n## 종결어미 분포 (직접 인용 발언 제외, 문장 수와 비율)\n")
kinds = ["합니다체", "해요체(~요)", "해요체(~죠)", "음슴체(~함/~음)", "해라체(~다)", "반말(~야/~지/~네 등)", "질문(기타)", "명사·기타 종결"]
w("| 종결 | " + " | ".join(f"{b[:4]}·{g}" for b, g in cols) + " |\n|---|---|---|---|---|")
for k in kinds:
    cells = []
    for b, g in cols:
        e = B[b][g]["endings"]; tot = sum(e.values()) or 1
        cells.append(f"{e.get(k, 0)} ({e.get(k, 0) / tot * 100:.0f}%)")
    w(f"| {k} | " + " | ".join(cells) + " |")

w("\n## 말투 장치 (글당 평균 / 쓴 글 수)\n")
w("| 장치 | " + " | ".join(f"{b[:4]}·{g}" for b, g in cols) + " |\n|---|---|---|---|---|")
for name, k in [("ㅋㅋ", "kk"), ("ㅠ/ㅜ", "tt"), ("이모지", "emoji"), ("이모티콘 :) ^^", "kaomoji"), ("느낌표", "excl"), ("말줄임(.. …)", "ellipsis"), ("물결 ~", "tilde"), ("질문 문장", "question_sents"), ("독자에게 말 걸기 줄", "address_lines")]:
    w(f"| {name} | " + " | ".join(f(B[b][g]["mean"][k], 1) for b, g in cols) + " |")
w("| ㅋㅋ·ㅠㅠ 쓴 글 수 | " + " | ".join(f"{B[b][g]['posts_with_kk_or_tt']}/{B[b][g]['n']}" for b, g in cols) + " |")
w("| 이모지·이모티콘 쓴 글 수 | " + " | ".join(f"{B[b][g]['posts_with_emoji']}/{B[b][g]['n']}" for b, g in cols) + " |")
w("| 의견 문장 위치(앞/중간/끝 1/3) | " + " | ".join("/".join(str(B[b][g]['opinion_pos'].get(x, 0)) for x in ['앞', '중간', '끝']) for b, g in cols) + " |")

w("\n## 이미지\n")
w("| 항목 | " + " | ".join(f"{b[:4]}·{g}" for b, g in cols) + " |\n|---|---|---|---|---|")
w("| 글당 이미지 최소~최대 | " + " | ".join(f"{B[b][g]['min']['images']}~{B[b][g]['max']['images']}" for b, g in cols) + " |")
w("| 캡션 단 이미지 비율 | " + " | ".join(f"{B[b][g]['caption_rate'] * 100:.0f}%" for b, g in cols) + " |")
w("| 캡션에 출처·방송사 표기 | " + " | ".join(f"{B[b][g]['caption_src_rate'] * 100:.0f}%" for b, g in cols) + " |")
w("| GIF 쓴 글 | " + " | ".join(f"{B[b][g]['posts_with_gif']}/{B[b][g]['n']}" for b, g in cols) + " |")
for title, key in [("파일명 유형", "img_kinds"), ("가로세로 비", "img_aspect")]:
    allk = sorted({k for b, g in cols for k in B[b][g][key]})
    for k in allk:
        cells = []
        for b, g in cols:
            e = B[b][g][key]; tot = sum(e.values()) or 1
            cells.append(f"{e.get(k, 0)} ({e.get(k, 0) / tot * 100:.0f}%)")
        w(f"| {title}: {k} | " + " | ".join(cells) + " |")

w("\n## 에디터 도구 (글당 평균 개수 / 쓴 글 수)\n")
types = sorted({t for b, g in cols for t in B[b][g]["per_post_type"]})
w("| 컴포넌트 | " + " | ".join(f"{b[:4]}·{g}" for b, g in cols) + " |\n|---|---|---|---|---|")
for t in types:
    w(f"| {t} | " + " | ".join(f"{B[b][g]['per_post_type'].get(t, 0)} / {B[b][g]['posts_with'].get(t, '-') if t in B[b][g]['posts_with'] else sum(1 for r in S['posts'] if r['blogId']==b and (g=='all' or r['kind']==g) and r['types'].get(t))}" for b, g in cols) + " |")
styles = sorted({s for b, g in cols for s in B[b][g]["styles"]})
for s in styles:
    w(f"| 스타일 {s} | " + " | ".join(f"{B[b][g]['styles'].get(s, 0)} / {B[b][g]['posts_with_style'].get(s, 0)}" for b, g in cols) + " |")
w("| 문단 정렬 (가운데/기본·왼쪽) | " + " | ".join(f"{B[b][g]['para_align'].get('center', 0)}/{B[b][g]['para_align'].get('default', 0) + B[b][g]['para_align'].get('left', 0)}" for b, g in cols) + " |")
w("| 굵게 쓴 문단 비율 | " + " | ".join(f"{B[b][g]['para_rates']['bold'] * 100:.0f}%" for b, g in cols) + " |")
w("| 글자색 쓴 문단 비율 | " + " | ".join(f"{B[b][g]['para_rates']['color'] * 100:.0f}%" for b, g in cols) + " |")
w("| 형광펜(배경색) 문단 비율 | " + " | ".join(f"{B[b][g]['para_rates']['bg'] * 100:.0f}%" for b, g in cols) + " |")
w("| 큰 글자(se-fs) 사용 횟수 | " + " | ".join(str(B[b][g]['para_fs']) for b, g in cols) + " |")
w("| 손글씨·명조 등 글꼴 | " + " | ".join(str(B[b][g]['para_font']) for b, g in cols) + " |")

w("\n## 글 시작·마무리\n")
w("| 항목 | " + " | ".join(f"{b[:4]}·{g}" for b, g in cols) + " |\n|---|---|---|---|---|")
w("| 첫 컴포넌트 | " + " | ".join(str(B[b][g]['first_comp']) for b, g in cols) + " |")
w("| 사진 다음 머리 인용구 | " + " | ".join(f"{B[b][g]['header_quote_posts']}/{B[b][g]['n']}" for b, g in cols) + " |")
w("| 첫 글 문단의 역할 | " + " | ".join(str(B[b][g]['opener']) for b, g in cols) + " |")
w("| 마무리 방식(중복 집계) | " + " | ".join(str(B[b][g]['closing']) for b, g in cols) + " |")

w("\n## 반응 상위·중간·하위 비교 (중앙값)\n")
w("| 블로그·그룹 | n | 점수 | 글자 수 | 이미지 | 이미지 사이 글자 | 의견 비율 | ㅋㅋ(평균) | 질문 문장(평균) | 태그 | 컴포넌트 |\n|---|---|---|---|---|---|---|---|---|---|---|")
for b, gs in [("dearwinterrain", ["top", "middle", "bottom", "issue_top", "issue_bottom", "review_top", "review_bottom"]), ("simusimuchig11", ["top", "middle", "bottom"])]:
    for g in gs:
        a = B[b][g]; m = a["median"]
        w(f"| {b[:4]}·{g} | {a['n']} | {f(m['score'], 0)} | {f(m['chars_nospace'], 0)} | {f(m['images'], 0)} | {f(m['gap_median'], 0)} | {f(m['opinion_ratio'], 2)} | {f(a['mean']['kk'], 1)} | {f(a['mean']['question_sents'], 1)} | {f(m['tags'], 0)} | {f(m['n_comps'], 0)} |")
w("\n스피어만 순위상관(블로그 안 20개, 반응 점수 기준):\n")
for b in B:
    w(f"- {b}: " + ", ".join(f"{k} {v}" for k, v in B[b]["spearman_vs_score"].items()))

w("\n## 상투 문구\n")
for b in B:
    w(f"- {b} 3어절(4개 글 이상): " + ", ".join(f"'{g}' {k}" for g, k in B[b]["phrases_3gram"][:12]))
    w(f"- {b} 문장 끝 어절(4개 글 이상): " + ", ".join(f"'{g}' {k}" for g, k in B[b]["final_words"][:15]))
    for k in ["issue", "review"]:
        if f"final_words_{k}" in B[b]:
            w(f"- {b}·{k} 문장 끝 어절(3개 글 이상): " + ", ".join(f"'{g}' {c}" for g, c in B[b][f"final_words_{k}"][:12]))

w("\n## 글별 컴포넌트 순서 (I 이미지, G 이미지묶음, T 글, Q 인용구, - 구분선, L 링크카드, V 동영상, B 표, M 지도)\n")
for r in sorted(S["posts"], key=lambda r: (r["blogId"], order[r["group"]], -r["score"])):
    w(f"- {r['blogId'][:4]} {GK[r['group']]} {KK[r['kind']]} {r['logNo']}: `{r['seq']}`")
open(os.path.join(D, "tables.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")
print("tables.md", len(out), "lines")
