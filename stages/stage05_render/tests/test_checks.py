"""제목·본문 코드 검사 테스트 (오프라인)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage05_render import checks as ck  # noqa: E402

SRC = ('이효리는 "예전에 좀 큰 사고로 가운데 손톱을 잃어버렸다"고 털어놨다. '
       '"팔레트 몬스터님을 만난 게 큰 선물이었다"고 고마움을 전했다. 그레이스 안을 만난 것 자체가 선물이었다는 뜻도 전했다.')
MATERIAL = {"headline_people": ["이효리"], "works": ["저스트 메이크업"],
            "excerpts": [{"n": 1, "title": "t", "text": SRC}],
            "references": {"news": [{"source": "텐아시아"}], "blogs": [{"source": "블로그"}]}}


def draft_of(*paras, tags=("이효리", "저스트메이크업2"), label="저스트 메이크업 시즌2 : 이효리 편"):
    blocks = [{"type": "image_slot", "main": True}, {"type": "quote", "text": label}]
    blocks += [{"type": "paragraph", "role": "body", "lines": list(p)} for p in paras]
    return {"blocks": blocks, "tags": list(tags), "photos": {"issues": []}}


def ids(r, grade=None):
    return [i["id"] for i in r["items"] if grade is None or i["grade"] == grade]


GOOD = ["이효리가 눈물을 보였습니다", "\"예전에 좀 큰 사고로", "가운데 손톱을 잃어버렸다\"", "라고 털어놨네요.."]


def test_quote_in_source_passes_and_invented_fails():
    r = ck.body_check(draft_of(GOOD), MATERIAL)
    assert "B-1" not in ids(r)
    bad = draft_of(["이효리는", "\"그레이스 안을 만난 게 선물이었다\"", "라고 전했습니다"])  # 원문은 간접 인용
    r = ck.body_check(bad, MATERIAL)
    assert ids(r, "F").count("B-1") == 1 and "그레이스 안을 만난 게" in r["items"][0]["reason"]


def test_length_grades():
    short = ck.body_check(draft_of(GOOD), MATERIAL)
    assert [i["grade"] for i in short["items"] if i["id"] == "B-2"] == ["F"]  # 800자 미만, 원문 1건이어도 600자 미만이면 F
    many = dict(MATERIAL, excerpts=[{"n": k, "title": "", "text": SRC} for k in range(3)])
    lines = ["이효리가 오늘 방송에서 말했습니다"] * 60
    r = ck.body_check(draft_of(lines), many)  # 15자 × 60줄 = 900자
    assert [i["grade"] for i in r["items"] if i["id"] == "B-2"] == ["W"]  # 800~999자


def test_line_length_and_label():
    r = ck.body_check(draft_of(["이효리가 저스트 메이크업 결승에서 울었습니다 정말로"], label="그냥 인용"), MATERIAL)
    assert "B-3" in ids(r, "F") and "B-4" in ids(r, "W")  # 인용구는 있지만 틀과 다름


def test_readability_long_sentence_and_connectors():
    long_sent = ["이효리는 결승에서", "모델로 나섰고", "메이크업을 받았으며", "소감을 말하다가", "눈물을 보였고",
                 "참가자들도 울었습니다"]
    r = ck.body_check(draft_of(long_sent), MATERIAL)
    reasons = [i["reason"] for i in r["items"] if i["id"] == "B-6c"]
    assert any("6줄" in x for x in reasons) and any("이어 붙인" in x for x in reasons)


def test_same_ending_in_a_row():
    r = ck.body_check(draft_of(["이효리가 울며", "사연을 털어놨습니다"], ["그레이스 안도", "마음을 털어놨습니다"]), MATERIAL)
    assert any("같은 끝맺음" in i["reason"] for i in r["items"])


def test_plain_style_and_banned_phrases():
    r = ck.body_check(draft_of(["이효리가 울었다"], ["공감 꾹 눌러주세요"]), MATERIAL)
    assert "B-7" in ids(r, "F") and "B-8" in ids(r, "F")
    # 따옴표 안 반말은 발언이라 괜찮다
    r = ck.body_check(draft_of(["이효리는", "\"예전에 좀 큰 사고로 가운데 손톱을 잃어버렸다\"", "라고 털어놨습니다"]), MATERIAL)
    assert "B-7" not in ids(r)


def test_tags_and_sources():
    r = ck.body_check(draft_of(GOOD, tags=("쿠팡플레이",)), MATERIAL)
    reasons = [i["reason"] for i in r["items"] if i["id"] == "B-10"]
    assert any("1개" in x for x in reasons) and any("이효리" in x for x in reasons)
    r = ck.body_check(draft_of(GOOD), dict(MATERIAL, references={"news": [], "blogs": []}))
    assert "B-13" in ids(r, "F")


def test_sentence_split_respects_quotes():
    s = ck.sentences(["이효리는 \"지금도", "손톱이 없다\"고", "밝혔습니다", "뭉클하네요.."])
    assert [len(x) for x in s] == [3, 1]


# ───────── 제목 ─────────
TMAT = dict(MATERIAL, event_type="방송발언", status="보도", tone="normal", title="이효리, 손톱 사고 고백에 눈물",
            summary="이효리가 반려견 싸움을 말리다 손톱을 잃은 사고를 고백했다",
            key_facts=[{"source": "s", "facts": ["가운데 손가락 손톱이 없다"]}])
TDRAFT = draft_of(["그레이스 안이 준비한", "손톱 장식에 이효리가 울컥했습니다"])


def cand(text, typ="T3", ans=""):
    return {"text": text, "type": typ, "hidden_answer": ans}


def test_bad_title_without_program_name():
    """TITLE_RULES §1-1 나쁜 예: 무슨 결승인지 모름."""
    r = ck.title_check(cand("반려견 싸움 말리다 손톱 잃은 이효리, 결승서 눈물 흘린 이유?", "T2", "그레이스 안의 손톱 장식"),
                       TMAT, TDRAFT)
    assert any(x.startswith("T-2") for x in r["rejected"]) and any(x.startswith("T-3") for x in r["rejected"])


def test_good_title_passes_with_score():
    r = ck.title_check(cand("손톱 잃은 이효리, 저스트 메이크업2 결승서 눈물 흘린 이유?", "T2", "그레이스 안이 준비한 손톱 장식"),
                       TMAT, TDRAFT)
    assert r["rejected"] == [] and r["score"] >= 6


def test_title_bans():
    cases = {
        "[12.23 연예 이슈] 이효리, 저스트 메이크업2서 손톱 고백": "T-5",
        "이효리, 저스트 메이크업2서 손톱 고백.. 다시 MC 맡을까?": "T-6",
        "이효리 저스트 메이크업2 출연 총정리, 손톱 사고부터 눈물까지": "T-12",
        "이효리, 저스트 메이크업2서 손톱 고백": "T-1",
        "이효리, 저스트 메이크업2서 손톱 고백.. 복귀 확정이라고": "T-9",
        "이효리, 저스트 메이크업2서 7번째 손톱 사고 고백한 사연": "T-8",
    }
    for text, rule in cases.items():
        r = ck.title_check(cand(text), TMAT, TDRAFT)
        assert any(x.startswith(rule) for x in r["rejected"]), (text, r)


def test_t2_hidden_answer_must_be_in_body():
    r = ck.title_check(cand("손톱 잃은 이효리, 저스트 메이크업2 결승서 눈물 흘린 이유?", "T2", "MC 자리를 내려놓았기 때문"),
                       TMAT, TDRAFT)
    assert any(x.startswith("T-7") for x in r["rejected"])


def test_heavy_only_t8_and_alias():
    heavy = dict(TMAT, tone="heavy")
    assert any(x.startswith("T-10") for x in ck.title_check(cand("이효리, 저스트 메이크업2서 손톱 사고 고백.. 지금도 없다"), heavy,
                                                           TDRAFT)["rejected"])
    alias = dict(TMAT, works=["나 혼자 산다"])
    r = ck.title_check(cand("비매너 논란 성훈, 나혼산 하차 3년 만에 드라마 복귀한다"), dict(alias, headline_people=["성훈"]), TDRAFT)
    assert not any(x.startswith(("T-2", "T-3")) for x in r["rejected"])  # 허용 줄임말이면 프로그램 이름으로 인정
    assert ck._work_in("성훈나혼산하차", ["나 혼자 산다"])


def test_pick_title_best_score_and_fallback():
    d = draft_of(["그레이스 안이 준비한", "손톱 장식에 이효리가 울컥했습니다"])
    d["title_candidates"] = [cand("이효리, 저스트 메이크업2서 손톱 사고 고백했다고 하네요 정말로", "T3"),
                             cand("손톱 잃은 이효리, 저스트 메이크업2 결승서 눈물 흘린 이유?", "T2", "그레이스 안이 준비한 손톱 장식")]
    r = ck.pick_title(d, TMAT)
    assert r["title"].startswith("손톱 잃은") and d["title_status"] == "checked"
    assert d["title_candidates"][0]["score"] <= d["title_candidates"][1]["score"]  # 동점이면 §4 1순위 타입·앞 순서
    d["title_candidates"] = [cand("짧은 제목", "T3")]
    r = ck.pick_title(d, TMAT)
    assert r["fallback"] and d["title"].startswith("이효리, 저스트 메이크업서")


def test_pronoun_and_line_period():
    d = draft_of(["방송에서 그녀는", "눈물을 보였습니다."], ["말줄임은 괜찮네요.."])
    r = ck.body_check(d, MATERIAL)
    assert "B-7b" in ids(r, "W") and "B-3b" in ids(r, "W")
    assert ck.strip_line_periods(d) == 1
    assert d["blocks"][2]["lines"] == ["방송에서 그녀는", "눈물을 보였습니다"] and d["blocks"][3]["lines"] == ["말줄임은 괜찮네요.."]
    assert "B-3b" not in ids(ck.body_check(d, MATERIAL))
    # 따옴표 안 '그는'은 발언이라 괜찮다
    assert "B-7b" not in ids(ck.body_check(draft_of(["이효리는", "\"그는 좋은 사람\"이라 했습니다"]), MATERIAL))


def test_formal_style_ratio():
    d = draft_of(["이효리가 모델이었어요"], ["결승은 최민석이 이겼어요"], ["그레이스 안은 2위였습니다"])
    r = ck.body_check(d, MATERIAL)
    reasons = [i["reason"] for i in r["items"] if i["id"] == "B-7c"]
    assert any("기준 50%" in x for x in reasons) and not any("어요체" in x for x in reasons)  # 2026-12-29: ~어요체는 반응 문장에 허용


def test_emoji_count():
    one = ck.body_check(draft_of(["이효리가 울었습니다 🥲"], ["결승이었습니다"]), MATERIAL)
    two = ck.body_check(draft_of(["이효리가 울었습니다 🥲"], ["저도 울컥했네요 🤍"]), MATERIAL)
    three = ck.body_check(draft_of(["울었습니다 🥲😢"], ["울컥했네요 🤍"]), MATERIAL)
    got = lambda r: [i["reason"] for i in r["items"] if i["id"] == "B-6d"]
    assert not got(one) and not got(two) and got(three)  # 2026-12-30: 1~2개 허용, 3개부터 경고


def test_head_quote_formats():
    for text, expect in [("솔로라서2 : 조윤희 편", None), ("송혜교, 수지 영화 VIP 시사회 응원", None), ("", "F"), ("그냥 문구", "W")]:
        d = draft_of(["본문입니다"])
        d["blocks"][1] = {"type": "quote", "text": text}
        got = [i["grade"] for i in ck.body_check(d, MATERIAL)["items"] if i["id"] == "B-4"]
        assert got == ([expect] if expect else []), (text, got)


def test_mada_boda_not_sentence_end():
    lines = ["로아가 말을 잘할 때마다", "그런 마음이 든다고 하네요", "사진 한 장이", "긴 축하 글보다", "더 많은 걸 말해 주는 것 같네요"]
    assert [len(s) for s in ck.sentences(lines)] == [2, 3]
    assert "B-7" not in ids(ck.body_check(draft_of(lines), MATERIAL))


def test_tag_count_range_2026_12_30():
    eight = ("이효리", "저스트메이크업2", "쿠팡플레이", "메이크업", "손톱", "이효리눈물", "예능", "결승")
    assert "B-10" not in ids(ck.body_check(draft_of(GOOD, tags=eight), MATERIAL))
    r = ck.body_check(draft_of(GOOD, tags=eight[:4]), MATERIAL)
    assert any("4개" in i["reason"] for i in r["items"] if i["id"] == "B-10")


def test_heading_needs_name_or_work_2026_12_30():
    def with_heading(text):
        d = draft_of(GOOD)
        d["blocks"].insert(1, {"type": "heading", "text": text})
        return d
    assert "B-9d" in ids(ck.body_check(with_heading("눈물의 고백"), MATERIAL), "W")
    assert "B-9d" not in ids(ck.body_check(with_heading("이효리의 눈물 고백"), MATERIAL))


def test_title_name_front_and_news_shape_2026_12_30():
    front = ck.title_check(cand("이효리, 저스트 메이크업2 결승서 손톱 사고 첫 고백", "T8"), TMAT, TDRAFT)
    back = ck.title_check(cand("저스트 메이크업2 결승서 손톱 사고 첫 고백한 이효리", "T8"), TMAT, TDRAFT)
    assert front["score"] == back["score"] + 2               # 이름 앞쪽 1/3 = +2
    assert any(w.startswith("T-14") for w in back["warnings"]) and not any(w.startswith("T-14") for w in front["warnings"])
    plain = ck.title_check(cand("이효리, 저스트 메이크업2 결승서 손톱 사고 이야기", "T8"), TMAT, TDRAFT)
    assert front["score"] == plain["score"] + 1               # 근황·공개형(고백) = +1


def test_title_name_inside_work_name_not_counted():
    mat = dict(TMAT, headline_people=["김연경"], works=["신인감독 김연경2"])
    a = ck.title_check(cand("신인감독 김연경2로 18년 만의 운동선수 출신 대상 김연경", "T8"), mat, TDRAFT)
    b = ck.title_check(cand("김연경, 신인감독 김연경2로 18년 만의 운동선수 출신 대상", "T8"), mat, TDRAFT)
    assert any(w.startswith("T-14") for w in a["warnings"]) and b["score"] == a["score"] + 2
