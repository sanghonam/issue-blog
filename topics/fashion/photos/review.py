# -*- coding: utf-8 -*-
"""패션 사진 검수 (2026-12-30 사용자 결정, topics/fashion/README.md §9).

순서 (한 장씩 빠지는 이유를 reject에 남긴다):
  0. 크기·비율 (연예 Stage 6 ratio_ok, 짧은 변 400px), 같은 파일·거의 같은 사진(dHash), 우리 사진 이력과 겹침
  1. 분류 (Haiku): 스타 / 상품컷 / 블로거 개인 / 기타 + 착장 일치·AI 생성·글자 많은 캡처·상품컷의 모델·같은 제품
     → 남기는 것: 그 스타 사진(착장 맞음), 정보형의 브랜드 상품컷. 블로거 본인 착샷·실물 사진·일상 사진은 뺀다
  2. 워터마크·얹은 문구·콜라주 (연예 Stage 6 WM_SYSTEM 그대로). **있으면 버린다 — 잘라 내지 않는다**
     (언론사 워터마크는 출처 표시라 지우고 쓰지 않는다. 연예 Stage 6은 가장자리면 자르지만 패션은 버림)
  3. 같은 사람·같은 장면 (연예 Stage 6 ref_check): 여러 블로그가 같이 올린 스타 사진을 기준으로, 다른 옷·다른 사람이면 뺀다
  4. 같은 원본 (연예 Stage 6 same_original): 여러 블로그에 똑같이 올라간 사진은 한 장만
  5. 대표 사진 1:1 (연예 Stage 6 square_main). 쓸 사진이 2장보다 적으면 그 글감은 바꾼다
"""
from __future__ import annotations

import hashlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from stages.stage06_images import review as R6  # 읽어 쓰기만 (공통 코드는 고치지 않음)
from stages.stage06_images.pick_main import square_main
from stages.stage06_images.run import image_size
from stages.stage06_images.search import DUP_MAX, dhash

MIN_OK = 2
MIN_SIDE = 400
KINDS = ["스타", "상품컷", "블로거 개인", "기타"]

CLASSIFY_SYS = """너는 스타 패션 블로그 사진 검수자다. 사진 1장과, 이 글감의 스타·착장 설명, 사진이 실린 곳(블로그 글/쇼핑 검색)과 사진 설명을 받는다.
얼굴로 누구인지 판별하지 말고, 옷·장면·사진 성격으로 판단한다.
kind (하나):
- 스타: 연예인이 나온 사진 — 행사·포토월·공항 사진, 기사 사진, 연예인 본인 SNS 사진, 방송·영상 캡처
- 상품컷: 브랜드·쇼핑몰의 공식 상품 사진 — 흰/단색 배경 상품만 찍은 컷, 브랜드 화보·룩북(모델이 입은 것 포함)
- 블로거 개인: 블로그 글쓴이가 직접 찍은 사진 — 거울 셀카·본인 착샷(얼굴 가림 포함), 집·방·매장 바닥에 놓인 실물,
  언박싱·택배 상자·쇼핑백, 매장에서 찍은 사진, 글쓴이의 음식·풍경·일상 사진
- 기타: 위에 해당하지 않음 (글자만 있는 이미지, 지도, 아이콘, 다른 주제 사진 등)
outfit_match: 사진 속 사람이 설명한 착장(아이템·색·장면)을 입고 있으면 맞음, 다른 옷이면 아님, 사람이 없거나 알 수 없으면 판단불가
ai_generated: AI로 만든 이미지로 보이면 예 — 지나치게 매끈한 피부·손가락·글자 뭉개짐, 같은 배경에 비슷한 얼굴이 여러 포즈로 반복, 실제 촬영이 아닌 그림 같은 질감
text_heavy: 사진 위에 글자가 많으면 예 — 유튜브 자막, 블로거가 넣은 글자·말풍선·화살표·테두리·가격표, 캡처 화면 UI. 작은 방송사 로고 하나는 아니오
model_person: 상품컷에 사람(모델)이 입고 있으면 예, 상품만 있으면 아니오, 상품컷이 아니면 아니오
product_match: 상품컷이면 설명한 제품과 같은 제품(같은 모델·색만 다를 수 있음)이면 맞음, 다른 제품이면 아님, 알 수 없으면 판단불가. 상품컷이 아니면 판단불가
reason: 근거 한 줄"""
CLASSIFY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"kind": {"type": "string", "enum": KINDS},
                   "outfit_match": {"type": "string", "enum": ["맞음", "아님", "판단불가"]},
                   "ai_generated": {"type": "string", "enum": ["예", "아니오"]},
                   "text_heavy": {"type": "string", "enum": ["예", "아니오"]},
                   "model_person": {"type": "string", "enum": ["예", "아니오"]},
                   "product_match": {"type": "string", "enum": ["맞음", "아님", "판단불가"]},
                   "reason": {"type": "string"}},
    "required": ["kind", "outfit_match", "ai_generated", "text_heavy", "model_person", "product_match", "reason"],
    "additionalProperties": False,
}


# ------------------------------------------------------------------ 순수 판정
def classify_reject(r: dict[str, Any], info: bool) -> str | None:
    """분류 결과 → 뺄 이유 (None이면 다음 검사로). info: 정보형 글감인가."""
    if not r.get("ok", True):
        return "분류 실패"
    if r.get("ai_generated") == "예":
        return "AI 생성 이미지"
    if r.get("text_heavy") == "예":
        return "글자 많은 캡처"
    k = r.get("kind")
    if k == "블로거 개인":
        return "블로거 개인 사진"
    if k == "기타":
        return "기타 사진"
    if k == "스타":
        return None if r.get("outfit_match") == "맞음" else ("다른 착장" if r.get("outfit_match") == "아님" else "착장 확인 안 됨")
    if k == "상품컷":
        if not info:
            return "상품컷 (장면형이라 안 씀)"
        return None if r.get("product_match") == "맞음" else "다른 제품"
    return "분류 실패"


def use_of(r: dict[str, Any]) -> str:
    """남긴 사진의 쓰임: 스타 사진 / 상품 사진 / 상품 확인용(다른 모델이 입은 화보 — 스타 사진처럼 쓰지 않음)."""
    if r.get("kind") == "상품컷":
        return "상품 확인용 (모델 화보)" if r.get("model_person") == "예" else "상품 사진"
    return "스타 사진"


def wm_reject(r: dict[str, Any]) -> str | None:
    if not r.get("ok"):
        return "워터마크 검사 실패"
    if r.get("found") == "있음":
        return "워터마크 (자르지 않고 버림)"
    if r.get("overlay") == "있음":
        return "얹은 문구"
    if (r.get("panels") or 1) >= R6.COLLAGE_PANELS:
        return "콜라주"
    return None


def near_dups(items: list[dict[str, Any]]) -> list[tuple[int, int]]:
    """dHash 거리가 DUP_MAX 이하인 쌍 (i, j) — 크기·압축만 다른 같은 사진."""
    hs = [dhash(x["file"]) for x in items]
    return [(i, j) for i in range(len(items)) for j in range(i + 1, len(items))
            if hs[i] is not None and hs[j] is not None and bin(hs[i] ^ hs[j]).count("1") <= DUP_MAX]


def sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------ 검수
class Reviewer:
    def __init__(self, call_fn: Callable[..., Any], model: str = "claude-haiku-5-5", workers: int = 6,
                 history: Any = None, log: Callable[[str], None] = print) -> None:
        self.call, self.model, self.workers, self.history, self.log = call_fn, model, workers, history, log
        self.cost = 0.0
        self.calls = 0

    def pmap(self, fn, items):
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            return list(ex.map(fn, items))

    def _ask(self, system: str, user: str, schema: dict[str, Any], images: list[str]) -> dict[str, Any]:
        res = self.call(system=system, user=user, schema=schema, model=self.model, effort="low", images=images)
        self.cost += getattr(res, "cost_usd", 0.0) or 0.0
        self.calls += 1
        if not getattr(res, "ok", False) or not isinstance(res.data, dict):
            return {"ok": False, "error": getattr(res, "error", None)}
        return {"ok": True, **res.data}

    def _track(self, r: dict[str, Any]) -> dict[str, Any]:
        self.cost += r.get("cost_usd") or 0.0
        self.calls += 1
        return r

    def review(self, c: dict[str, Any], photos: list[dict[str, Any]], work: Path) -> dict[str, Any]:
        info = c.get("type") == "정보형"
        b = (c.get("m1") or {}).get("brand") or {}
        target = (f"스타: {c['person']}\n착장: {c['item']}\n장면: {c.get('scene_used') or c.get('scene')}\n"
                  + (f"제품: {b.get('brand')} {b.get('brand_en') or ''} {b.get('product') or ''}\n" if info else ""))
        # 0. 크기·비율·같은 파일·거의 같은 사진·이력
        seen_sha: dict[str, int] = {}
        for k, p in enumerate(photos, 1):
            p["n"] = k
            w, h = image_size(p["file"])
            p["width"], p["height"] = w or p.get("width"), h or p.get("height")
            if not w or min(w, h) < MIN_SIDE:
                p["reject"] = "작은 사진"
                continue
            if not R6.ratio_ok(p):
                p["reject"] = "이어 붙인 긴 이미지"
                continue
            p["sha256"] = sha256(p["file"])
            if p["sha256"] in seen_sha:
                p["reject"] = f"같은 사진 (#{seen_sha[p['sha256']]})"
                continue
            seen_sha[p["sha256"]] = k
            if self.history is not None and p["sha256"] in getattr(self.history, "images", {}) and self.history.use_count(p["sha256"]) > 0:
                p["reject"] = "우리 사진 이력과 겹침"
        live = [p for p in photos if not p.get("reject")]
        for i, j in near_dups(live):
            a, bb = live[i], live[j]
            if a.get("reject") or bb.get("reject"):
                continue
            small = a if (a["width"] or 0) * (a["height"] or 0) < (bb["width"] or 0) * (bb["height"] or 0) else bb
            small["reject"] = f"같은 사진 (#{(bb if small is a else a)['n']})"
        # 1. 분류
        live = [p for p in photos if not p.get("reject")]

        def cls(p):
            user = target + f"\n사진이 실린 곳: {'쇼핑 검색' if p['origin'] == 'shop' else '블로그 글 ' + p['blog']}\n사진 설명: {p.get('caption') or '(없음)'}"
            return self._ask(CLASSIFY_SYS, user, CLASSIFY_SCHEMA, [p["file"]])
        for p, r in zip(live, self.pmap(cls, live)):
            p["classify"] = r
            p["kind"] = r.get("kind") or "분류 실패"
            p["reject"] = classify_reject(r, info)
        # 2. 워터마크 (Stage 6 검사 그대로, 자르지 않음)
        live = [p for p in photos if not p.get("reject")]
        for p, r in zip(live, self.pmap(lambda p: self._track(R6._wm_once(p["file"], self.call, self.model)), live)):
            p["watermark"] = {k: r.get(k) for k in ("found", "overlay", "where", "text", "panels")}
            p["reject"] = wm_reject(r)
        # 3. 같은 장면 (스타 사진만): 기준 = 여러 블로그에서 나온 스타 사진 중 블로그가 다른 앞쪽 3장
        stars = [p for p in photos if not p.get("reject") and p["kind"] == "스타"]
        refs, used_blogs = [], set()
        for p in stars:
            if p["blog"] not in used_blogs:
                refs.append(p)
                used_blogs.add(p["blog"])
            if len(refs) >= R6.MAX_REFS:
                break
        if len(refs) >= 2:
            def chk(p):
                others = [r for r in refs if r is not p][:R6.MAX_REFS]
                return self._track(R6.ref_check(p, others, self.call, self.model))
            for p, r in zip(stars, self.pmap(chk, stars)):
                p["same_scene"] = {k: r.get(k) for k in ("same_scene", "reason")}
                if r.get("ok") and r.get("same_scene") == "다름":
                    p["reject"] = "다른 사람·다른 장면 (기준 사진과 옷·머리·배경이 다름)"
        # 4. 같은 원본 (남은 사진끼리, dHash가 못 잡는 다른 자르기)
        live = [p for p in photos if not p.get("reject")]
        if len(live) >= 2:
            d = self._track(R6.duplicate_groups(live, self.call, self.model))
            for g in d.get("groups") or []:
                group = [live[k - 1] for k in g]
                keep = max(group, key=lambda x: (x["kind"] == "스타", (x["width"] or 0) * (x["height"] or 0)))
                for x in group:
                    if x is not keep:
                        x["reject"] = f"같은 원본 (#{keep['n']})"
        kept = [p for p in photos if not p.get("reject")]
        for p in kept:
            p["use"] = use_of(p.get("classify") or {})
        # 5. 대표 1:1 — 스타 사진 우선, 큰 순
        main = None
        star_kept = sorted([p for p in kept if p["use"] == "스타 사진"], key=lambda x: -(x["width"] or 0) * (x["height"] or 0))
        order = star_kept + [p for p in kept if p["use"] == "상품 사진"]
        usable = [p for p in kept if p["use"] != "상품 확인용 (모델 화보)"]
        if order:
            mi = {"n": order[0]["n"], "alternatives": [p["n"] for p in order[1:4]]}
            sq = square_main(mi, order, self.call, self.model, work, c["id"])
            self.cost += sq.get("cost_usd") or 0.0
            self.calls += len(sq.get("tried") or [])
            main = {k: sq.get(k) for k in ("ok", "n", "file", "tried")}
        return {
            "id": c["id"], "person": c["person"], "item": c["item"], "type": c.get("type"),
            "total": len(photos), "kept": len(usable), "enough": len(usable) >= MIN_OK,
            "decision": "사용" if len(usable) >= MIN_OK else "글감 바꿈 (쓸 사진 2장 미만)",
            "by_kind": dict(Counter(p.get("kind") or "검수 전 탈락" for p in photos)),
            "kept_by_use": dict(Counter(p["use"] for p in kept)),
            "rejects": dict(Counter(p["reject"].split(" (#")[0] for p in photos if p.get("reject"))),
            "main": main, "photos": photos,
        }
