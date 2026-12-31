# -*- coding: utf-8 -*-
"""Stage 06 Step 3b — 사진 검수 (인물은 설명 글로, 장면은 모델로).

설계: stages/stage06_images/STEP.md Step 3b (2026-12-29 사용자 결정: 제목·본문·사진 모두 검수)

- 인물: 모델은 얼굴로 누구인지 판별하지 않는다 → 사진 alt·캡션에 주인공 이름이 있으면 통과,
  설명 글이 있는데 주인공 이름이 없으면 탈락(다른 인물 사진), 설명 글이 없으면 '확인 안 됨'(장면 검사로 넘김).
  포스터는 쓰지 않는다(사용자 결정 2026-12-29: 인물이 없거나 다른 출연자 포스터라 불필요).
- 장면: Haiku에 사진 + 이미지 자리 메모를 주고 종류·사람 수·메모와 맞는지 판정 → 카드뉴스·콜라주·'아님'은 탈락.

사용법:
    python stages/stage06_images/review.py --date 2026-12-29 --only i04
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage06_images.store import Accounts, ImageStore, load_accounts, norm_name  # noqa: E402
from common.topic import cache_rel, current_topic, out_rel  # noqa: E402,F401  주제별 위치 (DESIGN §9.7)

PROMPT_VERSION = "image-review-v13"  # v11: 장면 판정 다수결 / v12: 본인 스토리 글자는 문구·워터마크 아님 / v13: 사람별 성별(sexes)
KINDS = ["방송화면", "현장사진", "포스터", "잡지표지", "화보", "셀카", "카드뉴스", "콜라주", "기타"]
SCENE = ["맞음", "일부", "아님", "판단불가"]
REJECT_KINDS = {"카드뉴스", "콜라주", "포스터", "잡지표지"}  # 잡지표지: 제호·표지 문구가 사진 위에 인쇄됨 (2026-12-29 사용자)
PERSON_KINDS = {"방송화면", "현장사진", "셀카", "화보", "기타"}  # 기타: i02 둘이 찍은 사진이 기타로 나옴 (2026-12-29)  # 인물 사진으로 쓸 수 있는 종류. 화보도 괜찮고, 잡지 표지·포스터만 뜬금없어 뺀다 (2026-12-29 사용자)
WATERMARKS = ["없음", "구석로고", "워터마크"]  # 다른 언론사 워터마크가 겹친 사진은 탈락 (사용자 결정 2026-12-29)
SYSTEM = """너는 연예 블로그 사진 검수자다. 사진 1장과 그 사진을 넣을 자리의 메모, 사진이 실린 글의 제목·설명을 받는다.
사진 속 인물이 누구인지 이름으로 판별하지 않는다(얼굴로 신원을 추정하지 않는다). 보이는 것만 판단한다.
- kind: 방송화면(방송 화면 캡처. 같은 방송의 2컷을 나란히 둔 분할 화면도 방송화면) / 현장사진(무대·행사 사진) / 포스터 / 잡지표지(잡지 제호·표지 문구가 사진 위에 인쇄된 표지) / 화보(잡지·광고용 연출 사진, 표지 글씨 없음) / 셀카
  / 카드뉴스(큰 제목 글씨가 화면의 1/4 이상을 덮은 썸네일·요약 이미지, 재생 버튼이 얹힌 영상 썸네일) / 콜라주(서로 다른 사진 3장 이상을 붙임) / 기타
- people: 보이는 사람 수(대략)
- scene_match: 이 이슈(메모의 제목·요약)와 관련된 사진인가. 맞음(이슈의 장면) / 일부(같은 프로그램·같은 시기의 다른 장면) / 아님(다른 프로그램·다른 일) / 판단불가
- visible_text: 사진 안에 보이는 글자(자막·로고·이름표·잡지 문구)를 그대로 옮겨 적는다. 없으면 빈 문자열
- watermark: 사진 위에 얹힌 표시. 없음 / 구석로고(방송사·채널 로고가 화면 구석에 작게, 예: 모서리의 'coupang play')
  / 워터마크(언론사·사이트 이름이나 로고가 사진 가운데·인물 위에 반투명하게 겹쳐 찍힘. 작아도 사진 본문 위에 겹치면 워터마크)
- desc: 사진 설명 한 줄(인물 이름 없이, 예: "마이크를 든 여성이 눈물을 닦는 방송 화면")
- sexes: 보이는 사람마다 겉모습의 성별을 왼쪽부터 "남"/"여"/"모름"으로. 사람이 없으면 빈 목록
- title_subject: 글 제목·설명이 주로 누구에 대한 것인지(그 글의 주인공) 이름 하나. 사진이 아니라 글을 읽고 정한다.
  예: "이효리의 두 얼굴 그려낸 최민석…'저스트 메이크업2' 정상에" → 최민석 (이효리는 꾸밈말) / "수지가 말하는 선배 송혜교" → 수지
  / "이효리, 손톱 사고 고백에 눈물" → 이효리. 주인공이 여럿이 똑같이 나오거나 알 수 없으면 빈 문자열"""
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": KINDS},
        "people": {"type": "integer"},
        "scene_match": {"type": "string", "enum": SCENE},
        "visible_text": {"type": "string"},
        "watermark": {"type": "string", "enum": WATERMARKS},
        "desc": {"type": "string"},
        "sexes": {"type": "array", "items": {"type": "string", "enum": ["남", "여", "모름"]}},
        "title_subject": {"type": "string"},
    },
    "required": ["kind", "people", "scene_match", "visible_text", "watermark", "desc", "sexes", "title_subject"],
    "additionalProperties": False,
}
# 출처 표기뿐인 설명 글(인물 정보 없음): "사진=쿠팡플레이", "쿠팡플레이 공식 계정 캡처", "방송 화면 캡처" 등
CREDIT_WORDS = re.compile(r"사진|출처|제공|캡처|캡쳐|화면|공식|계정|방송|유튜브|인스타그램|SNS|=|/|\.|ⓒ|©")
# 설명 글이 다른 사람을 가리키는 말 (이게 있고 주인공 이름이 없으면 다른 인물 사진)
OTHER_ROLE = re.compile(r"진행자|MC|출연자|심사위원|게스트|배우|가수|모델|아티스트|참가자|멤버|감독|PD")


def is_credit_only(cap: str) -> bool:
    if len(cap) > 40:
        return False
    rest = CREDIT_WORDS.sub(" ", cap)
    return len("".join(rest.split())) <= 8 and not OTHER_ROLE.search(cap)


def names_of(name: str, accounts: Accounts) -> list[str]:
    acc = accounts.get(name)
    return [n for n in [name, *((acc or {}).get("aliases") or [])] if len(norm_name(n)) >= 2]


def related_names(candidate: dict[str, Any], main: str, issue_names: list[str] | None, accounts: Accounts,
                  visible: str = "") -> list[str]:
    """설명 글·사진 속 글자에 이름이 있는, 주인공 말고 이슈에 나오는 인물."""
    text = " ".join([str(candidate.get("caption") or ""), visible or ""])
    return [n for n in (issue_names or []) if n and n != main and text_has_name(text, n, accounts)]


def person_check(candidate: dict[str, Any], main: str, accounts: Accounts,
                 issue_names: list[str] | None = None) -> tuple[str, str]:
    """('pass'|'fail'|'unknown'|'skip', 사유). issue_names: 이슈에 나오는 인물들 — 설명 글이 그중 한 명을 가리키면
    '다른 인물'로 떨어뜨리지 않고 unknown으로 넘긴다(관련 인물 사진, review_candidates에서 처리)."""
    if candidate.get("slot") == "program":
        return "skip", "프로그램 사진(인물 확인 생략)"
    if candidate.get("other_article"):  # 기사 페이지 안 관련 기사·사이드바 사진 (page_check, 2026-12-30 사용자: 절대 쓰지 않음)
        return "fail", "기사 본문 사진이 아니라 페이지 안 다른 기사(관련 기사·사이드바)의 사진"
    if other_post_thumb(candidate):
        return "fail", "기사 본문 사진이 아니라 다른 기사의 썸네일(사진 주소의 게시글 번호가 다름)"
    cap = " ".join(str(candidate.get("caption") or "").split())
    if any(norm_name(n) in norm_name(cap) for n in names_of(main, accounts)):
        return "caption", f"설명 글에 '{main}' 있음"
    if OTHER_ROLE.search(cap) and not related_names(candidate, main, issue_names, accounts):
        return "fail", f"설명 글이 다른 인물을 가리킴: {cap[:50]}"
    # 출처 표기뿐이거나 인물 정보가 없는 설명 글 → 기준 사진 비교로 넘김 (2026-12-29: "OSEN DB" 캡션 이효리 사진이 탈락했었다)
    return "unknown", "설명 글에 인물 정보 없음" if cap else "설명 글 없음(인물 확인 안 됨)"


def slot_notes(draft: dict[str, Any]) -> list[str]:
    return [b.get("note") or "" for b in draft.get("blocks") or [] if b.get("type") == "image_slot"]


def note_for(candidate: dict[str, Any], notes: list[str], main: str, program: str | None,
             issue: dict[str, Any] | None = None) -> str:
    # 이미지 먼저 방식: 검색어별 메모가 아니라 이슈 전체와 관련 있는지 본다
    # (2026-12-29: 검색어 메모와 안 맞는다고 이효리 결승 화보가 탈락했었다)
    if candidate.get("note") is not None and issue:
        return f"제목: {issue.get('title')} / 요약: {issue.get('summary')}"
    slot = candidate.get("slot")
    if slot == "program":
        return f"'{program or '프로그램'}'의 포스터·로고 등 프로그램 대표 이미지"
    if slot == "article":
        return "원문 기사에 실린 사진"
    if slot == 0:
        return f"대표 이미지: {main}이(가) 잘 보이는 사진(1~2명)"
    try:
        return notes[int(slot)] or "본문 이미지"
    except (ValueError, IndexError, TypeError):
        return "본문 이미지"


def scene_check(candidate: dict[str, Any], note: str, call_fn: Callable[..., Any], model: str) -> dict[str, Any]:
    cap = " ".join(str(candidate.get("caption") or "").split())[:200]
    res = call_fn(system=SYSTEM, user=f"이미지 자리 메모: {note}\n사진이 실린 글의 제목·설명: {cap or '(없음)'}", schema=SCHEMA,
                  model=model, effort="low", images=[candidate["file"]])
    if not res.ok or not isinstance(res.data, dict):
        return {"ok": False, "error": res.error, "cost_usd": res.cost_usd or 0.0}
    return {"ok": True, **{k: res.data.get(k) for k in ("kind", "people", "scene_match", "visible_text", "watermark", "desc",
                                                        "sexes", "title_subject")},
            "cost_usd": res.cost_usd or 0.0}


SCENE_VOTES = 3  # 장면 판정을 여러 번 물어 다수결 (2026-12-29: 같은 사진 3번 물으면 50장 중 25장이 종류·장면 판정이 갈렸다)


def _majority(values: list[Any], tie: Any) -> Any:
    from collections import Counter

    top = Counter(values).most_common()
    return top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else tie


def scene_vote(candidate: dict[str, Any], note: str, call_fn: Callable[..., Any], model: str,
               votes: int = SCENE_VOTES) -> dict[str, Any]:
    """장면 판정 다수결. 먼저 2번 묻고 종류·장면 판정이 같으면 끝, 다르면 3번째로 가른다(votes=1이면 한 번만).
    셋 다 다르면 장면은 '판단불가', 종류는 첫 판정. 결과는 다수 판정과 같은 응답의 설명(desc 등)을 쓴다."""
    if votes <= 1:
        return scene_check(candidate, note, call_fn, model)
    runs = _parallel(lambda _: scene_check(candidate, note, call_fn, model), [0, 1], 2)  # 처음 두 번은 동시에
    if not runs[0].get("ok") and runs[1].get("ok"):
        runs.reverse()
    if not runs[0].get("ok"):
        return dict(runs[0], cost_usd=sum(r.get("cost_usd") or 0.0 for r in runs))
    same = lambda a, b: (a.get("kind"), a.get("scene_match")) == (b.get("kind"), b.get("scene_match"))  # noqa: E731
    if not (runs[1].get("ok") and same(runs[0], runs[1])) and votes >= 3:
        runs.append(scene_check(candidate, note, call_fn, model))
    ok = [r for r in runs if r.get("ok")]
    kind = _majority([r.get("kind") for r in ok], ok[0].get("kind"))
    match = _majority([r.get("scene_match") for r in ok], "판단불가")
    pick = next((r for r in ok if r.get("kind") == kind and r.get("scene_match") == match), None) \
        or next((r for r in ok if r.get("scene_match") == match), ok[0])
    out = dict(pick, kind=kind, scene_match=match, cost_usd=sum(r.get("cost_usd") or 0.0 for r in runs))
    if len(ok) > 1:
        out["votes"] = [(r.get("kind"), r.get("scene_match")) for r in ok]
    return out


def text_has_name(text: str, main: str, accounts: Accounts) -> bool:
    t = norm_name(text or "")
    return bool(t) and any(norm_name(n) in t for n in names_of(main, accounts))


REF_SYSTEM = """너는 연예 블로그 사진 검수자다. 첫 사진은 확인할 후보, 나머지는 같은 인물이라고 확인된 기준 사진이다.
얼굴로 같은 사람인지 판별하지 않는다. 대신 **같은 장면(같은 방송 녹화·같은 촬영)인지**만 본다:
같은 옷·액세서리, 같은 머리 모양, 같은 세트·배경·조명, 같은 자막 글씨체·로고 위치.
- same_scene: 같음(기준 사진 중 **하나라도** 옷·머리·배경이 일치) / 다름(모든 기준 사진과 옷이나 머리가 분명히 다름) / 판단불가
- target: 같음이면 후보 사진에서 기준 사진과 같은 차림의 사람이 몇 번째인지(왼쪽부터 1), 아니면 0
- reason: 근거 한 줄(예: "흰 재킷·웨이브 머리·어두운 세트 동일")"""
REF_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"same_scene": {"type": "string", "enum": ["같음", "다름", "판단불가"]},
                   "target": {"type": "integer"}, "reason": {"type": "string"}},
    "required": ["same_scene", "target", "reason"],
    "additionalProperties": False,
}
MAX_REFS = 3
MAX_RATIO = 2.0  # 세로/가로 또는 가로/세로가 이보다 크면 여러 컷을 이어 붙인 이미지 (블로그 한 칸에 못 씀)


def ratio_ok(c: dict[str, Any]) -> bool:
    w, h = c.get("width") or 0, c.get("height") or 0
    return not (w and h) or max(w / h, h / w) <= MAX_RATIO


def ref_check(candidate: dict[str, Any], refs: list[dict[str, Any]], call_fn: Callable[..., Any], model: str) -> dict[str, Any]:
    """후보 1장 + 기준 사진(설명 글로 주인공이 확인된 사진) 최대 3장 → 같은 장면인가."""
    res = call_fn(system=REF_SYSTEM, user=f"첫 사진이 후보, 뒤의 {len(refs)}장이 기준 사진이다.", schema=REF_SCHEMA,
                  model=model, effort="low", images=[candidate["file"], *[r["file"] for r in refs]])
    if not res.ok or not isinstance(res.data, dict):
        return {"ok": False, "error": res.error, "cost_usd": res.cost_usd or 0.0}
    return {"ok": True, **res.data, "cost_usd": res.cost_usd or 0.0}


def pick_refs(reviewed: list[dict[str, Any]], cand: dict[str, Any]) -> list[dict[str, Any]]:
    """기준 사진: 설명 글·사진 속 글자로 주인공이 확인된 사진. 원문 기사 사진을 먼저, 같은 검색어 결과를 다음으로."""
    ok = [c for c in reviewed if c["review"]["person"] in ("pass", "caption") and c["review"]["grade"] == "P"
          and c is not cand and c["review"].get("scene_match") != "아님" and c["review"].get("kind") != "화보"
          and not c["review"].get("related")]  # 관련 인물 사진은 주인공 기준이 될 수 없다
    # 이번 장면이 아닌 사진·연출 화보는 기준으로 쓰지 않음 (2026-12-29: i04 옛 화보가 기준이 됨)
    ok.sort(key=lambda c: (c.get("origin") != "article", c.get("query") != cand.get("query")))
    return ok[:MAX_REFS]


def is_person_photo(person: tuple[str, str], scene: dict[str, Any], named: int = 1) -> bool:
    """인물 사진(I-3b, 2026-12-29 사용자 결정): 장면은 이번 이슈와 다르지만, 주인공 이름이 설명 글·사진 속 글자로 확인되고
    주인공 혼자 나온 사진. 글을 이해하는 데 방해되지 않으면 인물 소개·근황 문단에 쓴다."""
    subject_ok = person[0] == "pass" or person[1].startswith("설명 글의 주인공이")  # 제목 주인공이 확인된 경우만 (2026-12-29)
    # 여러 명이면 사진 속 사람 수만큼 이슈 인물 이름이 설명 글에 있어야 (2026-12-29: i02 "수지 송혜교 / 사진=송혜교 인스타그램")
    people = scene.get("people") or 0
    return (subject_ok and person[0] in ("pass", "caption") and scene.get("scene_match") == "아님" and 1 <= people <= max(1, named)
            and scene.get("kind") in PERSON_KINDS)


EMPTY_SUBJECT = {"", '""', "''", "빈 문자열", "없음", "알 수 없음", "불명", "none", "null"}


def subject_check(person: tuple[str, str], subject: str, names: list[str], accounts: Accounts) -> tuple[str, str]:
    """설명 글(기사 제목)의 주인공이 다른 사람이면 탈락. 예: "이효리의 두 얼굴 그려낸 최민석…" → 최민석 기사 → 이효리 편에 안 씀.
    (2026-12-29 사용자 결정: 주인공이 다르면 쓰지 않는다. 이름이 들어 있다는 이유만으로 최민석 사진이 통과했었다)
    (이슈에 나오는 인물이면 괜찮다 — 송혜교 편의 수지, 공효진 편의 김고은. 2026-12-29 수정)"""
    if subject.strip().strip("()").lower() in EMPTY_SUBJECT:
        return person
    for name in names:
        if any(norm_name(n) in norm_name(subject) or norm_name(subject) in norm_name(n) for n in names_of(name, accounts) if n):
            return ("caption", f"설명 글의 주인공이 '{name}'")
    return ("fail", f"설명 글의 주인공이 '{subject}'(다른 사람)라 쓰지 않음")


SEX_MIN = 3  # 주인공 성별을 정하려면 성별이 한쪽뿐인 확인 사진이 이만큼 있어야
SEX_SHARE = 0.6  # 그중 이 비율 이상이 같은 성별일 때만 정한다 (의심 사진 자신도 한 표라 너무 높이면 못 정함)


def one_sex(sexes: list[str] | None) -> str | None:
    """보이는 사람이 모두 같은 성별(남/여)이면 그 성별."""
    s = set(sexes or [])
    return next(iter(s)) if len(s) == 1 and s <= {"남", "여"} else None


def main_sex(reviewed: list[dict[str, Any]]) -> str | None:
    """주인공 성별: 설명 글·사진 속 글자로 주인공이 확인된 통과 사진 중, 보이는 사람이 모두 같은 성별인 사진들의 다수. 애매하면 None.
    (얼굴로 누구인지 판별하지 않는다. 겉모습 성별만 본다)"""
    from collections import Counter

    votes = Counter(one_sex(rv.get("sexes")) for rv in (c["review"] for c in reviewed)
                    if rv.get("grade") == "P" and rv.get("person") in ("pass", "caption") and one_sex(rv.get("sexes")))
    total = sum(votes.values())
    if total < SEX_MIN:
        return None
    sex, n = votes.most_common(1)[0]
    return sex if n / total >= SEX_SHARE else None


def sex_mismatch(reviewed: list[dict[str, Any]], main: str, issue_names: list[str] | None = None,
                 accounts: Accounts | None = None) -> None:
    """설명 글로만 인물이 확인된 통과 사진인데, 보이는 사람 중 주인공 성별이 아무도 없으면:
    설명 글·사진 속 글자에 이슈의 다른 인물 이름이 있으면 그 인물 사진으로 통과(review.related에 이름), 없으면 탈락.
    (2026-12-30 21:20 회차 전소미 편: 누군지 확인 안 된 남자 사진이 기사 제목의 '전소미'로 통과했다.
    사용자: "주인공과 같이 찍거나 관련있는 사람이면 ㅇㅋ인데.." → 주인공과 함께 찍은 사진·이슈 관련 인물 사진은 통과)"""
    sex = main_sex(reviewed)
    if not sex:
        return
    others = [n for n in (issue_names or []) if n and n != main]
    for c in reviewed:
        rv = c["review"]
        known = [x for x in (rv.get("sexes") or []) if x in ("남", "여")]
        if not (rv.get("grade") == "P" and rv.get("person") == "caption" and c.get("slot") != "program"
                and known and len(known) == len(rv.get("sexes") or []) and sex not in known):
            continue
        text = " ".join([str(c.get("caption") or ""), str(rv.get("visible_text") or "")])
        related = [n for n in others if text_has_name(text, n, accounts or {})]
        if related:
            rv["related"] = related
            rv["reasons"].append(f"주인공 {main}({sex})은 없지만 이슈 인물 {', '.join(related)}의 사진으로 봄")
        else:
            rv["grade"], rv["pass"] = "F", False
            rv["reasons"].append(f"사진 속 사람({', '.join(known)})이 주인공 {main}({sex})도 아니고 이슈 인물로도 확인 안 됨")


POST_ID = re.compile(r"(?:posts?|articles?|news|view|idxno=|no=|aid=)[/=_-]?(\d{5,})", re.I)


def other_post_thumb(c: dict[str, Any]) -> bool:
    """사진 주소의 게시글 번호가 기사 주소의 번호와 다르면 같은 페이지의 다른 기사 썸네일(관련 기사·사이드바).
    (2026-12-30 전소미 편 cashfeed: 기사 posts/16614313 인데 사진은 post/16613924/thumbnail — 기사 본문에 없는 사진.
    사용자: "기사 본분에 없는데 그런사진")"""
    src, page = str(c.get("source_url") or c.get("src") or ""), str(c.get("page_url") or c.get("post_url") or "")
    ids = [i for i in POST_ID.findall(src) if not re.fullmatch(r"20\d{4}(\d{2})?", i)]  # 202612·20261230은 날짜 폴더
    page_nums = set(re.findall(r"\d{5,}", page))
    return bool(ids and page_nums) and not any(n in src for n in page_nums)


def decide(person: tuple[str, str], scene: dict[str, Any], slot: Any, person_photos: bool = False,
           named: int = 1) -> tuple[str, list[str]]:
    """등급 'P'(통과) / 'W'(사람 확인 필요: 주인공인지 글로 확인 안 됨) / 'F'(탈락).
    person_photos: 장면이 달라도 인물 사진이면 통과 (is_person_photo)."""
    reasons = [person[1]]
    if not scene.get("ok"):
        reasons.append(f"장면 검사 실패: {scene.get('error')}")
        return "F", reasons
    grade = {"pass": "P", "caption": "P", "skip": "P", "unknown": "W", "fail": "F"}[person[0]]
    kind, match, people = scene.get("kind"), scene.get("scene_match"), scene.get("people") or 0
    reasons.append(f"{kind}, {people}명, 메모와 {match}: {scene.get('desc')}")
    if kind in REJECT_KINDS:
        grade = "F"
        reasons.append(f"{kind}는 쓰지 않음")
    if scene.get("watermark") == "워터마크":  # 바로 버리지 않고 3차(워터마크 전용 검사)에서 잘라 쓸 수 있는지 본다 (I-5d)
        reasons.append("워터마크 의심 → 워터마크 검사에서 잘라 쓸 수 있는지 확인")
    if match == "아님":
        if person_photos and is_person_photo(person, scene, named):
            reasons.append("장면은 다르지만 설명 글로 인물이 확인된 자료 사진 → 인물 소개·근황 문단용")
        else:
            grade = "F"
    if slot != "program" and people == 0:
        grade = "F"
        reasons.append("사람이 없음")
    return grade, reasons


WORKERS = 16  # 모델 동시 호출 수 (2026-12-29 실측 i04 65장 검수: 4→8 109초, 16 66초, 24 61초 → 16)


WM_SYSTEM = """너는 사진 재가공 검사자다. 원본 방송 화면·사진이 아니라 누군가 손을 댄 흔적 두 가지만 본다.
1) found(워터마크): 사진 가운데나 인물 몸·배경 위에 흐릿하게(반투명, 연한 색, 비스듬히) 겹쳐 찍힌 언론사·사이트 이름이나 로고. 아주 흐려도 찾는다.
   화면 구석의 작은 방송사 로고(예: 오른쪽 위 'coupang play')는 워터마크가 아니다.
   사진 가장자리에 잘려 일부만 남은 언론사 로고·글자 조각(예: 오른쪽 끝에 '뉴'만 보임)도 있음으로 본다.
2) overlay(썸네일 문구): 올린 사람(유튜버·인스타 계정·매체 SNS)이 직접 얹은 제목 글씨.
   - 썸네일 문구: 요약·낚시성 문장("~한 이유", "~의 정체", "~가 꺼낸 속마음"), 아주 크고 굵은 글씨, 노랑·흰색 강조,
     화면 밖 검은 여백이나 위·아래 띠에 따로 붙거나 화면의 큰 부분을 덮음. 크기가 1/5 정도여도 이런 문구면 있음.
   - 방송 자막은 아니다: 출연자가 한 말·상황 설명을 영상 화면 안 아래쪽에 작게, 프로그램 글꼴로 넣은 것.
   - 연예인 본인 SNS 스토리 글자도 아니다: 스토리 화면에 작게 적힌 짧은 말·계정 태그(@아이디)·이모지(예: "아름다운 @skuukzky 🫶").
     이건 found(워터마크)도 아니다. 사진 출처가 본인 계정이라 그대로 쓴다 (2026-12-29 사용자 결정)
found/overlay: 있음/없음, where: 위치, text: 읽히는 글자(못 읽으면 빈 문자열)
edge: 워터마크·문구가 모두 한쪽 가장자리 띠(사진 폭·높이의 1/5 안)에만 있으면 그 방향 — 위/아래/왼쪽/오른쪽/왼쪽위/오른쪽위/왼쪽아래/오른쪽아래.
  가운데·인물 위에 있거나 여러 곳에 흩어져 있으면 가운데. 둘 다 없으면 없음
face_ok: 사진 속 주인공 얼굴이 가장자리에 잘리지 않고 온전히 보이면 예, 얼굴이 잘렸거나 사람이 없으면 아니오
panels: 한 이미지 안에 이어 붙인 서로 다른 화면·사진 칸의 수. 한 장이면 1, 좌우 두 컷이면 2, 격자(2x2, 3x3)나 세로로 길게 이어 붙였으면 그 칸 수"""
WM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"found": {"type": "string", "enum": ["있음", "없음"]}, "overlay": {"type": "string", "enum": ["있음", "없음"]},
                   "where": {"type": "string"}, "text": {"type": "string"},
                   "edge": {"type": "string", "enum": ["위", "아래", "왼쪽", "오른쪽", "왼쪽위", "오른쪽위", "왼쪽아래", "오른쪽아래",
                                                        "가운데", "없음"]},
                   "face_ok": {"type": "string", "enum": ["예", "아니오"]}, "panels": {"type": "integer"}},
    "required": ["found", "overlay", "where", "text", "edge", "face_ok", "panels"],
    "additionalProperties": False,
}


DUP_SYSTEM = """너는 사진 중복 검사자다. 번호 순서대로 사진 여러 장을 받는다.
같은 원본 사진을 자르기·크기·여백만 다르게 한 것끼리 묶는다. 두 컷을 붙인 사진은 한쪽 컷이 다른 사진과 같아도 같은 원본으로 본다.
같은 행사·같은 사람이어도 순간(자세·표정·구도)이 다른 사진은 다른 사진이다. 사람이 누구인지는 판단하지 않는다.
groups: 2장 이상 묶인 것만 [번호, 번호, ...] 목록. 중복이 없으면 빈 목록"""
DUP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"groups": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}}},
    "required": ["groups"],
    "additionalProperties": False,
}
DUP_MAX_IMAGES = 20
PAIR_SYSTEM = """너는 사진 중복 검사자다. 사진 두 장을 받는다.
same: 두 사진이 같은 원본 사진(같은 순간·같은 프레임)을 자르기·크기·여백·글자만 다르게 한 것이면 같음.
두 컷을 붙인 사진이면, 한쪽 컷이 다른 사진과 같은 프레임일 때도 같음.
같은 방송·같은 옷·같은 사람이어도 순간(표정·손 위치·자세·구도)이 다르면 다름. 손 클로즈업과 얼굴 장면처럼 찍힌 대상이 다르면 다름.
사람이 누구인지는 판단하지 않는다."""
PAIR_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"same": {"type": "string", "enum": ["같음", "다름"]}, "reason": {"type": "string"}},
    "required": ["same", "reason"],
    "additionalProperties": False,
}


def same_original(a: dict[str, Any], b: dict[str, Any], call_fn: Callable[..., Any], model: str) -> dict[str, Any]:
    """묶음 후보 한 쌍을 따로 확인 (2026-12-29: 여러 장을 한 번에 묶게 하면 같은 방송·같은 옷이면 다른 순간도 묶었다 — i04 손톱 클로즈업이 우는 장면과 묶임)."""
    res = call_fn(system=PAIR_SYSTEM, user="두 사진이 같은 원본 사진인가?", schema=PAIR_SCHEMA, model=model, effort="low",
                  images=[a["file"], b["file"]])
    if not res.ok or not isinstance(res.data, dict):
        return {"ok": False, "same": "다름", "cost_usd": res.cost_usd or 0.0}
    return {"ok": True, **res.data, "cost_usd": res.cost_usd or 0.0}


def keep_key(c: dict[str, Any]) -> tuple[int, int, int, int]:
    """같은 원본 묶음에서 남길 사본 (2026-12-29: 가장 큰 것만 남겼더니 i02에서 사람 없는 시사회 화면 쪽이 남았다).
    주인공이 보이고(사람 수 ≥1) · 이번 장면에 맞고 · 구석 로고도 없는 사본 → 그다음 크기. 통과 사진끼리라 큰 워터마크는 이미 없다."""
    rv = c.get("review") or {}
    people = 1 if (rv.get("people") or 0) >= 1 else 0
    match = {"맞음": 2, "일부": 1}.get(rv.get("scene_match") or "", 0)
    clean = 1 if (rv.get("watermark") or "없음") == "없음" else 0
    return (people, match, clean, (c.get("width") or 0) * (c.get("height") or 0))


def duplicate_groups(cands: list[dict[str, Any]], call_fn: Callable[..., Any], model: str) -> dict[str, Any]:
    """I-3: 같은 원본을 다르게 자른 사진 묶음 (2026-12-29: i02 시사회 인스타 스토리 사진이 여러 번 나왔다. dHash는 자르기가 다르면 못 잡음)."""
    files = [c["file"] for c in cands[:DUP_MAX_IMAGES]]
    res = call_fn(system=DUP_SYSTEM, user=f"사진 {len(files)}장 (1번부터 순서대로). 같은 원본끼리 묶어라.", schema=DUP_SCHEMA,
                  model=model, effort="low", images=files)
    if not res.ok or not isinstance(res.data, dict):
        return {"ok": False, "error": res.error, "groups": [], "cost_usd": res.cost_usd or 0.0}
    groups = [set(k for k in g if isinstance(k, int) and 1 <= k <= len(files)) for g in res.data.get("groups") or []]
    merged: list[set[int]] = []  # 겹치는 묶음은 합친다 ([1,33,34]와 [29,33] → 한 묶음: 33에 두 장면이 다 있음)
    for g in groups:
        for m in [m for m in merged if m & g]:
            g |= m
            merged.remove(m)
        merged.append(g)
    return {"ok": True, "groups": [sorted(g) for g in merged if len(g) >= 2], "cost_usd": res.cost_usd or 0.0}


CROP_BAND = 0.2   # 가장자리 워터마크를 잘라 낼 띠 (폭·높이의 비율)
CROP_TRIES = 2
COLLAGE_PANELS = 3    # 이 칸 수 이상이면 콜라주 (REVIEW_RULES I-5: 서로 다른 사진 3장 이상)
MIN_WIDTH = 500       # 잘라 낸 사본의 최소 폭 (2026-12-29: 두 번 잘라 480x231이 된 사진은 못 쓴다)
MIN_AREA_RATIO = 0.6  # 원본 넓이 대비 최소 비율


def crop_edge(path: str, edge: str, out_path: str, orig_area: int = 0) -> tuple[int, int] | None:
    """가장자리 띠를 잘라 낸 사본 (자르기만, REVIEW_RULES I-5d). 너무 작아지면 None.
    구석이면 사진이 긴 쪽 방향의 띠를 자른다(가로 사진 → 왼쪽·오른쪽, 세로 사진 → 위·아래)."""
    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        w, h = im.size
        if len(edge) > 2:  # 구석
            edge = ("왼쪽" if "왼쪽" in edge else "오른쪽") if w >= h else ("위" if "위" in edge else "아래")
        dx, dy = int(w * CROP_BAND), int(h * CROP_BAND)
        box = {"위": (0, dy, w, h), "아래": (0, 0, w, h - dy), "왼쪽": (dx, 0, w, h), "오른쪽": (0, 0, w - dx, h)}.get(edge)
        if box is None:
            return None
        out = im.crop(box)
        if out.width < MIN_WIDTH or out.width * out.height < MIN_AREA_RATIO * orig_area:
            return None
        out.save(out_path, quality=92)
        return out.size


def watermark_check(candidate: dict[str, Any], call_fn: Callable[..., Any], model: str) -> dict[str, Any]:
    """다른 매체 워터마크·얹은 문구 전용 검사 (I-5b). 가장자리에만 있으면 잘라 내고 다시 검사 (I-5d, 2026-12-29 사용자 결정:
    잘라서 쓸 수 있으면 자르고, 잘라도 못 쓰면 버린다). 잘라서 깨끗해지면 crop_file·crop_size를 돌려준다."""
    r = _wm_once(candidate["file"], call_fn, model)
    file, cost, crops = candidate["file"], r.get("cost_usd") or 0.0, []
    from PIL import Image

    try:
        with Image.open(file) as im0:
            orig_area = im0.width * im0.height
    except OSError:
        orig_area = 0
    while r.get("ok") and "있음" in (r.get("found"), r.get("overlay")) and len(crops) < CROP_TRIES:
        edge = r.get("edge") or "가운데"
        if edge in ("가운데", "없음"):
            break
        out = str(Path(candidate["file"]).with_name(f"{Path(candidate['file']).stem}_crop{len(crops) + 1}.jpg"))
        size = crop_edge(file, edge, out, orig_area=orig_area)
        if size is None:
            break
        crops.append({"edge": edge, "size": size})
        file = out
        r = _wm_once(file, call_fn, model)
        cost += r.get("cost_usd") or 0.0
        if r.get("ok") and r.get("face_ok") == "아니오":  # 자르다 얼굴이 잘렸으면 못 쓴다
            r = dict(r, found="있음", edge="가운데", where=f"잘라 내면 얼굴이 잘림 ({edge})")
            break
    out = dict(r, cost_usd=cost, crops=crops)
    if crops and r.get("ok") and r.get("found") == "없음" and r.get("overlay") == "없음":
        out.update(crop_file=file.replace("\\", "/"), crop_size=crops[-1]["size"])
    return out


def _wm_once(file: str, call_fn: Callable[..., Any], model: str) -> dict[str, Any]:
    res = call_fn(system=WM_SYSTEM, user="이 사진에 워터마크나 썸네일 문구가 있는가?", schema=WM_SCHEMA, model=model, effort="low",
                  images=[file])
    if not res.ok or not isinstance(res.data, dict):
        return {"ok": False, "error": res.error, "cost_usd": res.cost_usd or 0.0}
    return {"ok": True, **res.data, "cost_usd": res.cost_usd or 0.0}


def _parallel(fn: Callable[[Any], Any], items: list[Any], workers: int) -> list[Any]:
    if workers <= 1 or len(items) <= 1:
        return [fn(x) for x in items]
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(fn, items))


def review_candidates(cands: list[dict[str, Any]], draft: dict[str, Any], issue: dict[str, Any], accounts: Accounts,
                      call_fn: Callable[..., Any], model: str, cache: dict[str, Any] | None = None,
                      workers: int = WORKERS, person_photos: bool = False,
                      votes: int | None = None) -> tuple[list[dict[str, Any]], float]:
    """cache: 같은 사진·같은 질문의 모델 판정을 다시 부르지 않도록 (추가 검색 회차마다 전체 재검수할 때).
    workers: 모델을 동시에 부르는 수. votes: 장면 판정 다수결 횟수(기본 SCENE_VOTES)."""
    votes = SCENE_VOTES if votes is None else votes
    main = (issue.get("headline_people") or issue.get("people") or [""])[0]
    issue_names = list(dict.fromkeys([*(issue.get("headline_people") or []), *(issue.get("people") or [])])) or [main]
    program = (issue.get("works") or [None])[0]
    notes = slot_notes(draft)
    cache = {} if cache is None else cache
    cost = 0.0
    out = []
    # 1차 장면 판정을 미리 한꺼번에(동시 호출, 캐시 재사용)
    todo = []
    for c in cands:
        key = f"scene|{model}|{PROMPT_VERSION}|{c.get('sha256') or c['file']}|{note_for(c, notes, main, program, issue)}"
        if ratio_ok(c) and person_check(c, main, accounts, issue_names)[0] != "fail" and key not in cache:
            todo.append((key, c))

    def run_scene(item: tuple[str, dict[str, Any]]) -> tuple[str, dict[str, Any]]:
        key, c = item
        return key, scene_vote(c, note_for(c, notes, main, program, issue), call_fn, model, votes)

    for key, res in _parallel(run_scene, todo, workers):
        cost += res.get("cost_usd") or 0.0
        cache[key] = dict(res, cost_usd=0.0) if res.get("ok") else res  # 실패는 다음 회차에 다시
    for c in cands:
        person = person_check(c, main, accounts, issue_names)
        related: list[str] = []
        note = note_for(c, notes, main, program, issue)
        if not ratio_ok(c):  # 모델을 부르지 않고 탈락
            out.append(dict(c, review={"grade": "F", "pass": False, "person": person[0], "note": note,
                                       "reasons": [f"비율 {c['width']}x{c['height']}: 여러 컷을 이어 붙인 긴 이미지"]}))
            continue
        if person[0] == "fail":  # 인물이 틀리면 모델을 부르지 않는다
            grade, reasons, scene = "F", [person[1]], {}
        else:
            key = f"scene|{model}|{PROMPT_VERSION}|{c.get('sha256') or c['file']}|{note}"
            scene = cache.get(key) or scene_vote(c, note, call_fn, model, votes)
            if not scene.get("ok"):
                cache.pop(key, None)
            if person[0] == "unknown" and text_has_name(scene.get("visible_text") or "", main, accounts):
                person = ("pass", f"사진 속 글자에 '{main}' 있음")
            elif person[0] == "unknown":
                # 주인공 이름은 없지만 이슈에 나오는 다른 인물 이름이 있으면 그 인물 사진으로 본다
                # (2026-12-30 SBS 연예대상 편: 문근영·주우재 수상 사진 19장이 '주인공 이서진과 다른 장면'으로 다 떨어져
                #  글 뒤쪽 25줄에 사진이 없었다. 사용자: "관련있는 사람이면 ㅇㅋ", "사진과 사진 사이에 글이 길어")
                related = related_names(c, main, issue_names, accounts, scene.get("visible_text") or "")
                if related:
                    person = subject_check(("caption", f"설명 글에 이슈 인물 '{related[0]}' 있음"),
                                           scene.get("title_subject") or "", issue_names, accounts)
            elif person[0] == "caption":  # 제목에 이름이 '들어 있는지'가 아니라 제목의 '주인공'이 누구인지 (2026-12-29)
                person = subject_check(person, scene.get("title_subject") or "", issue_names, accounts)
            named = sum(1 for nm in issue_names if nm and nm in (c.get("caption") or "") + " " + (scene.get("visible_text") or ""))
            grade, reasons = decide(person, scene, c.get("slot"), person_photos, named)
            if related and grade == "P" and scene.get("scene_match") not in ("맞음", "일부"):
                grade = "W"  # 관련 인물 사진은 이번 이슈 장면일 때만 (주인공 기준 사진과 비교할 수 없으므로)
                reasons.append("관련 인물 사진인데 이번 이슈 장면인지 확인 안 됨")
        use = "인물" if grade == "P" and scene.get("scene_match") == "아님" else "장면"
        out.append(dict(c, review={"grade": grade, "pass": grade == "P", "person": person[0], "note": note,
                                   "reasons": reasons, "use": use, **({"related": related} if related and grade == "P" else {}),
                                   **{k: scene.get(k) for k in ("kind", "people", "scene_match", "visible_text", "watermark", "desc", "sexes", "title_subject")}}))
    sex_mismatch(out, main, issue_names, accounts)
    # 2차: 기준 사진과 같은 장면인지 비교
    #  - 설명 글에 인물 정보 없음(W) → 같음 통과 / 다름 탈락
    #  - 구글 결과 중 기사 설명 글로만 확인된 사진(P) → 다름이면 '확인 필요'로 내림
    #    (2026-12-29: 기사 공통 캡션에 '이효리'가 있어 다른 출연자 분할 사진이 통과했었다)
    def ref_for(c: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        refs = pick_refs(out, c)
        if not refs:
            return {}, refs
        key = f"ref|{model}|{PROMPT_VERSION}|{c.get('sha256') or c['file']}|" + ",".join(r.get("sha256") or r["file"] for r in refs)
        if key in cache:
            return cache[key], refs
        r = ref_check(c, refs, call_fn, model)
        if r.get("ok"):
            cache[key] = dict(r, cost_usd=0.0)
        return r, refs

    # (a) 기사 설명 글로만 확인된 구글 사진 → 다름이면 '확인 필요'
    group_a = [c for c in out if c["review"]["grade"] == "P" and c["review"]["person"] == "caption"
               and c.get("origin") != "article" and c["review"].get("use") != "인물"  # 인물 사진은 장면이 원래 다르다
               and not c["review"].get("related")]  # 관련 인물은 주인공 기준 사진과 다른 게 당연
    for c, (r, refs) in zip(group_a, _parallel(ref_for, group_a, workers)):
        rv = c["review"]
        if not refs:
            continue
        cost += r.get("cost_usd") or 0.0
        rv["ref"] = {"refs": [x["n"] for x in refs], **{k: r.get(k) for k in ("same_scene", "target", "reason", "error")}}
        if r.get("ok") and r.get("same_scene") == "다름":
            rv["grade"] = "W"
            rv["reasons"].append(f"설명 글엔 '{main}'이 있지만 기준 사진 {rv['ref']['refs']}와 다른 장면(사람 확인): {r.get('reason')}")
        rv["pass"] = rv["grade"] == "P"
    # (b) 설명 글에 인물 정보 없음(W) → 같음 통과 / 다름 탈락 (기준 사진은 (a) 반영 뒤)
    group_b = [c for c in out if c["review"]["grade"] == "W" and c["review"]["person"] == "unknown"]
    for c, (r, refs) in zip(group_b, _parallel(ref_for, group_b, workers)):
        rv = c["review"]
        if not refs:
            rv["reasons"].append("기준 사진 없음(사람 확인)")
            continue
        cost += r.get("cost_usd") or 0.0
        rv["ref"] = {"refs": [x["n"] for x in refs], **{k: r.get(k) for k in ("same_scene", "target", "reason", "error")}}
        if not r.get("ok"):
            rv["reasons"].append(f"기준 사진 비교 실패: {r.get('error')}")
        elif r.get("same_scene") == "같음":
            rv.update(grade="P", person="ref")
            rv["reasons"].append(f"기준 사진 {rv['ref']['refs']}와 같은 장면: {r.get('reason')}")
        elif r.get("same_scene") == "다름":
            rv["grade"] = "F"
            rv["reasons"].append(f"기준 사진 {rv['ref']['refs']}와 다른 장면(주인공 아님 가능성): {r.get('reason')}")
        else:
            rv["reasons"].append(f"기준 사진과 비교 판단불가: {r.get('reason')}")
        rv["pass"] = rv["grade"] == "P"
    # (c) 이번 장면인지 '판단불가'인 연출 화보(기사 사진 포함) → 기준 사진과 같은 장면이어야 통과 (2026-12-29:
    #     기사가 삽화로 넣은 옛 화보가 통과했다. 모든 '판단불가'에 걸면 i02 본인 SNS 사진까지 다 떨어져 화보만)
    checked = {id(c) for c in group_a}
    group_c = [c for c in out if c["review"]["grade"] == "P" and c["review"].get("scene_match") == "판단불가"
               and c["review"].get("kind") == "화보" and c["review"].get("use") != "인물" and id(c) not in checked]
    for c, (r, refs) in zip(group_c, _parallel(ref_for, group_c, workers)):
        rv = c["review"]
        cost += r.get("cost_usd") or 0.0
        if refs:
            rv["ref"] = {"refs": [x["n"] for x in refs], **{k: r.get(k) for k in ("same_scene", "target", "reason", "error")}}
        if refs and r.get("ok") and r.get("same_scene") == "같음":
            rv["reasons"].append(f"이번 장면 판단불가였지만 기준 사진 {rv['ref']['refs']}와 같은 장면: {r.get('reason')}")
        else:
            rv["grade"] = "W"
            rv["reasons"].append("이번 장면인지 확인 안 됨(기준 사진과 같은 장면 아님) → 쓰지 않음")
        rv["pass"] = rv["grade"] == "P"
    # 3차: 통과 사진만 재가공 전용 검사(워터마크·썸네일 문구) (1차 판정에 섞어 물으면 흐린 워터마크를 놓쳤다, 2026-12-29)
    def wm_for(c: dict[str, Any]) -> dict[str, Any]:
        key = f"wm|{model}|{PROMPT_VERSION}|{c.get('sha256') or c['file']}"
        if cache is not None and key in cache:
            return cache[key]
        r = watermark_check(c, call_fn, model)
        if cache is not None and r.get("ok"):
            cache[key] = dict(r, cost_usd=0.0)
        return r
    passed = [c for c in out if c["review"]["grade"] == "P"]
    for c, r in zip(passed, _parallel(wm_for, passed, workers)):
        rv = c["review"]
        cost += r.get("cost_usd") or 0.0
        rv["watermark_check"] = {k: r.get(k) for k in ("found", "overlay", "where", "text", "edge", "panels", "crops", "error")}
        if r.get("ok") and (r.get("panels") or 1) >= COLLAGE_PANELS:  # 1차가 '방송화면'으로 놓친 콜라주 (2026-12-29: i04 9컷 모음 통과)
            rv["grade"] = "F"
            rv["reasons"].append(f"{r.get('panels')}컷을 이어 붙인 콜라주라 쓰지 않음(한 컷이 너무 작음)")
        if r.get("crop_file"):  # 가장자리 워터마크·문구를 잘라 낸 사본으로 쓴다
            c.setdefault("orig_file", c["file"])
            c["file"], (c["width"], c["height"]) = r["crop_file"], r["crop_size"]
            rv["reasons"].append(f"가장자리 워터마크·문구를 잘라 내고 씀: {', '.join(x['edge'] for x in r['crops'])}")
        if r.get("ok") and r.get("found") == "있음":
            rv["grade"] = "F"
            rv["reasons"].append(f"다른 매체 워터마크가 사진 위에 겹쳐 있어 쓰지 않음: {r.get('where')}")
        if r.get("ok") and r.get("overlay") == "있음":  # 사용자 결정 2026-12-29: 재가공 이미지는 쓰지 않음
            rv["grade"] = "F"
            rv["reasons"].append(f"올린 사람이 얹은 썸네일 문구가 있는 재가공 이미지라 쓰지 않음: {r.get('text')}")
        rv["pass"] = rv["grade"] == "P"
    # 4차: 통과 사진끼리 같은 원본 묶기 → 묶음마다 가장 큰 사진 하나만 남김 (I-3)
    passed = [c for c in out if c["review"]["grade"] == "P"]
    if len(passed) >= 2:
        key = "dup|" + model + "|" + PROMPT_VERSION + "|" + ",".join(c.get("sha256") or c["file"] for c in passed[:DUP_MAX_IMAGES])
        r = (cache or {}).get(key) or duplicate_groups(passed, call_fn, model)
        cost += r.get("cost_usd") or 0.0
        if cache is not None and r.get("ok"):
            cache[key] = dict(r, cost_usd=0.0)
        for g in r.get("groups") or []:
            members = [passed[k - 1] for k in g]
            keep = max(members, key=keep_key)
            others = [c for c in members if c is not keep]

            def pair_for(c: dict[str, Any], keep: dict[str, Any] = keep) -> dict[str, Any]:
                pk = f"pair|{model}|{PROMPT_VERSION}|{keep.get('sha256') or keep['file']}|{c.get('sha256') or c['file']}"
                if cache is not None and pk in cache:
                    return cache[pk]
                pr = same_original(keep, c, call_fn, model)
                if cache is not None and pr.get("ok"):
                    cache[pk] = dict(pr, cost_usd=0.0)
                return pr
            verdicts = _parallel(pair_for, others, workers)
            for c, pr in zip(others, verdicts):
                cost += pr.get("cost_usd") or 0.0
                c["review"].setdefault("dup_check", []).append({"with": keep["n"], "same": pr.get("same"), "reason": pr.get("reason")})
            for c, pr in zip(others, verdicts):
                if pr.get("same") == "같음":
                    c["review"].update(grade="F", pass_=False)
                    c["review"]["pass"] = c["review"].pop("pass_")
                    c["review"]["reasons"].append(f"{keep['n']}번과 같은 원본 사진(자르기만 다름)이라 하나만 씀")
    return out, cost


def main(argv: list[str] | None = None, *, call_fn: Callable[..., Any] | None = None) -> int:
    from common.config import load_config, resolve_date
    from common.jsonl import write_json
    from common.llm import call_claude
    from stages.stage06_images.search import contact_sheet

    ap = argparse.ArgumentParser(prog="stage06_review", description="이미지 후보 검수")
    ap.add_argument("--date", default="today")
    ap.add_argument("--only", action="append", required=True)
    ap.add_argument("--model", default=None, help="기본: settings.llm.qa_model")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--accounts", default=None)
    ap.add_argument("--images-dir", default=None)
    args = ap.parse_args(argv)
    date_iso = resolve_date(args.date).iso_date
    out_dir = (Path(args.out_dir) if args.out_dir else ROOT / out_rel(current_topic())) / date_iso
    try:
        llm_cfg = load_config().settings.get("llm") or {}
        model = args.model or llm_cfg.get("image_model") or llm_cfg.get("qa_model") or "claude-haiku-5-5"
    except Exception:  # noqa: BLE001
        model = args.model or "claude-haiku-5-5"
    issues = {i["id"]: i for i in json.loads((out_dir / "issues.json").read_text(encoding="utf-8")).get("issues") or []}
    accounts = load_accounts(args.accounts)
    store = ImageStore(args.images_dir) if args.images_dir else ImageStore()
    code = 0
    for iid in args.only:
        path = out_dir / "images" / f"{iid}_search.json"
        drafts = sorted((out_dir / "drafts").glob(f"*_{iid}.json"))
        if not path.is_file() or not drafts or iid not in issues:
            print(f"{iid}: 검색 결과·초안·이슈 중 없는 것이 있음", file=sys.stderr)
            code = 2
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        draft = json.loads(drafts[0].read_text(encoding="utf-8"))
        reviewed, cost = review_candidates(doc["candidates"], draft, issues[iid], accounts, call_fn or call_claude, model)
        for c in reviewed:
            if c["review"]["grade"] == "F" and c["sha256"] in store.images:
                store.set_status(c["sha256"], "rejected")
        doc.update(candidates=reviewed, review={"model": model, "prompt_version": PROMPT_VERSION, "cost_usd": round(cost, 6)})
        write_json(path, doc)
        contact_sheet(reviewed, out_dir / "images" / f"{iid}_sheet.jpg")
        n = {g: sum(c["review"]["grade"] == g for c in reviewed) for g in "PWF"}
        print(f"{iid}: 통과 {n['P']} / 확인 필요 {n['W']} / 탈락 {n['F']} (${cost:.4f})")
        for c in reviewed:
            mark = {"P": "통과", "W": "확인", "F": "탈락"}[c["review"]["grade"]]
            print(f"  {c['n']:>2}. {mark} {c['site']} — " + " / ".join(c["review"]["reasons"]))
    return code


if __name__ == "__main__":
    sys.exit(main())
