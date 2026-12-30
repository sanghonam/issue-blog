# -*- coding: utf-8 -*-
"""구조 개편 비교용 입력 픽스처 복사 (한 번만 쓰는 도구, docs/archive/REFACTOR_ACCEPTANCE.md §0).

    python -X utf8 tests/refactor/copy_inputs.py <원래 폴더의 out 경로>

실제 회차 결과 일부를 tests/fixtures/refactor/input/으로 복사한다.
- 개인 경로(C:\\Users\\…\\issue_blog)는 <ROOT>로, 내 블로그 아이디·계정 별명은 가짜 값으로 바꾼다.
- 키·쿠키·로그인 정보는 이 파일들에 원래 없다(발행 기록·LLM 기록·수집 결과만 복사).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEST = HERE.parent / "fixtures" / "refactor" / "input"
D = "2026-12-30"
PREV = "2026-12-29"
RENDER_IDS = ("i02", "i05", "i08")  # 수상·방송발언·결혼 — 서로 다른 사건 종류
DRAFTS = ("01_i06.json", "02_i08.json")
HEAD_ROWS = 6  # 추출 프롬프트 비교용 뉴스·블로그 앞부분 건수

# 바꿀 값: 개인 경로·내 블로그·계정 별명
_ROOT_RE = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\"']+[\\/]+OneDrive[\\/]+[^\\/\"']+[\\/]+issue_blog", re.IGNORECASE)
_HOME_RE = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\"']+", re.IGNORECASE)  # 그 밖의 사용자 폴더(임시 폴더 등)
_SWAP = [("happy-style", "blog-a"), ("matguide", "blog-b"), ("issuekok", "acc_a"), ("test1", "acc_b")]


def clean(s: str) -> str:
    s = _ROOT_RE.sub("<ROOT>", s)
    s = _HOME_RE.sub("<HOME>", s)
    for a, b in _SWAP:
        s = s.replace(a, b)
    return s


def scrub(v):
    if isinstance(v, str):
        return clean(v)
    if isinstance(v, list):
        return [scrub(x) for x in v]
    if isinstance(v, dict):
        return {clean(k): scrub(x) for k, x in v.items()}
    return v


def put_json(rel: str, data) -> None:
    p = DEST / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(scrub(data), ensure_ascii=False, indent=1), encoding="utf-8")


def put_jsonl(rel: str, rows) -> None:
    p = DEST / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(scrub(r), ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def read_jsonl(p: Path) -> list:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    src = Path(argv[0])
    day, prev = src / D, src / PREV
    # Stage 3·4 입력
    put_jsonl(f"out/{D}/extracted.jsonl", read_jsonl(day / "extracted.jsonl"))
    for name in ("clusters.json", "trend_keywords.json", "collect_report.json"):
        put_json(f"out/{D}/{name}", read_json(day / name))
    put_json(f"out/{PREV}/issues.json", read_json(prev / "issues.json"))
    merge = read_json(day / "llm" / "merge" / "claude-haiku-5-5.json")
    put_json("merge_llm.json", {"model": merge["model"], "user": merge["user"], "response": merge["response"]})
    # Stage 2 프롬프트 비교용 앞부분
    put_jsonl("news_head.jsonl", read_jsonl(day / "news.jsonl")[:HEAD_ROWS])
    put_jsonl("posts_head.jsonl", read_jsonl(day / "posts.jsonl")[:HEAD_ROWS])
    # 발행 기록 (최근 쓴 이슈 거르기)
    for d in (D, PREV):
        for f in sorted((src / d / "publish").glob("*.json")):
            put_json(f"out/{d}/publish/{clean(f.name)}", read_json(f))
    # Stage 5 재료 + 저장된 작성 응답
    for iid in RENDER_IDS:
        rec = read_json(day / "llm" / "render" / "claude-opus-5-5" / f"{iid}.json")
        put_json(f"render/{iid}.json", {"material": rec["material"], "response": rec["response"]})
    # Stage 7 발행 입력용 실제 초안
    for name in DRAFTS:
        put_json(f"drafts/{name}", read_json(day / "drafts" / name))
    print(f"복사 끝: {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
