# -*- coding: utf-8 -*-
"""Stage 02 extract — 글별 구조화 추출 (배치 + 검증 + 캐시).

설계: docs/DESIGN.md §5 Stage 2, §4.4 (claude -p 호출)

- build_items(): news.jsonl + posts.jsonl → 공통 항목 {id, source_type, title, text, meta}
- extract_items(): 캐시 확인 → 배치 호출 → 누락 id 1회 재시도 → 정규화 → 레코드 리스트
LLM 호출 함수는 주입(call_fn)하므로 테스트는 네트워크 없이 돈다.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

# 프롬프트·사건 종류·응답 모양은 주제 몫 (DESIGN §9.3) — 여기서는 다시 내보내기만
from topics.entertain.extract_prompt import (  # noqa: E402,F401
    _EVENT_LINES,
    BATCH_SCHEMA,
    DEFAULT_EVENT,
    DEFAULT_STATUS,
    EVENT_DEFINITIONS,
    EVENT_TYPES,
    ITEM_SCHEMA,
    MAX_KEY_FACTS,
    PROMPT_VERSION,
    STATUSES,
    SYSTEM_PROMPT,
)

EXTRACT_FIELDS = ["people", "groups", "works", "event_type", "status", "summary", "key_facts", "importance"]


# ---------------------------------------------------------------------------
# 항목 구성
# ---------------------------------------------------------------------------


def _norm_title(title: str) -> str:
    return re.sub(r"\s+", " ", title or "").strip()


def build_items(
    news: list[dict[str, Any]],
    posts: list[dict[str, Any]],
    excerpt_chars: int = 2500,
) -> tuple[list[dict[str, Any]], int]:
    """뉴스·블로그를 공통 항목으로 변환. (항목 리스트, 제목 중복으로 뺀 수) 반환.

    - 뉴스 text: "[언론사] 요약\\n본문" (본문이 없으면 요약만)
    - 블로그 text: 본문 (없으면 태그)
    - 제목이 완전히 같은 항목은 먼저 나온 것만 남김 (뉴스 → 블로그 순)
    """
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    dropped = 0

    def add(rec: dict[str, Any], text: str, meta: dict[str, Any]) -> None:
        nonlocal dropped
        title = _norm_title(rec.get("title", ""))
        key = title.lower()
        if not rec.get("id") or (title and key in seen):
            dropped += 1
            return
        if title:
            seen.add(key)
        items.append({
            "id": str(rec["id"]),
            "source_type": rec.get("source_type") or meta["source_type"],
            "title": title,
            "text": text[:excerpt_chars],
            "meta": meta,
        })

    for n in news:
        parts = []
        head = f"[{n['press']}] " if n.get("press") else ""
        if n.get("summary"):
            parts.append(f"{head}{n['summary']}".strip())
        elif head:
            parts.append(head.strip())
        body = (n.get("body_text") or "").strip()
        if body:
            parts.append(body)
        add(n, "\n".join(parts), {
            "source_type": "news",
            "url": n.get("url"),
            "published_at": n.get("published_at"),
            "rank": n.get("rank"),
            "channels": list(n.get("channels") or []),
            "source": n.get("press"),
        })

    for p in posts:
        body = (p.get("body_text") or "").strip()
        if not body and p.get("tags"):
            body = "태그: " + ", ".join(p["tags"])
        add(p, body, {
            "source_type": "blog",
            "url": p.get("url"),
            "published_at": p.get("published_at"),
            "rank": None,
            "channels": [],
            "source": p.get("source_name"),
        })

    return items, dropped


# ---------------------------------------------------------------------------
# 정규화
# ---------------------------------------------------------------------------


def _clean_list(values: Any, *, strip_spaces: bool = False, limit: int | None = None) -> list[str]:
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list):
        return []
    out: list[str] = []
    for v in values:
        if not isinstance(v, str):
            continue
        s = v.strip().strip("'\"‘’“”「」『』《》<>")
        if strip_spaces:
            s = re.sub(r"\s+", "", s)
        if s and s not in out:
            out.append(s)
    return out[:limit] if limit else out


def normalize_record(raw: dict[str, Any]) -> dict[str, Any]:
    """LLM 결과 한 건을 스키마에 맞게 정리 (enum 밖 → 기본값, importance 1~5, 리스트 정리)."""
    event = raw.get("event_type")
    status = raw.get("status")
    try:
        importance = int(raw.get("importance"))
    except (TypeError, ValueError):
        importance = 3
    return {
        "people": _clean_list(raw.get("people"), strip_spaces=True),
        "groups": _clean_list(raw.get("groups"), strip_spaces=True),
        "works": _clean_list(raw.get("works")),
        "event_type": event if event in EVENT_TYPES else DEFAULT_EVENT,
        "status": status if status in STATUSES else DEFAULT_STATUS,
        "summary": str(raw.get("summary") or "").strip(),
        "key_facts": _clean_list(raw.get("key_facts"), limit=MAX_KEY_FACTS),
        "importance": min(5, max(1, importance)),
    }


def empty_extract() -> dict[str, Any]:
    return {"people": [], "groups": [], "works": [], "event_type": DEFAULT_EVENT, "status": DEFAULT_STATUS,
            "summary": "", "key_facts": [], "importance": 1}


def to_record(item: dict[str, Any], extracted: dict[str, Any], *, model: str, error: str | None = None) -> dict[str, Any]:
    meta = item["meta"]
    rec = {
        "id": item["id"],
        "source_type": item["source_type"],
        "title": item["title"],
        "url": meta.get("url"),
        "published_at": meta.get("published_at"),
        "source": meta.get("source"),
        "rank": meta.get("rank"),
        "channels": meta.get("channels") or [],
    }
    rec.update({k: extracted[k] for k in EXTRACT_FIELDS})
    rec.update({"model": model, "prompt_version": PROMPT_VERSION, "extract_error": error is not None})
    if error is not None:
        rec["error"] = error
    return rec


# ---------------------------------------------------------------------------
# 캐시
# ---------------------------------------------------------------------------


def cache_key(model: str, item: dict[str, Any]) -> str:
    h = hashlib.sha1()
    for part in (model, PROMPT_VERSION, item["title"], item["text"]):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def cache_read(cache_dir: Path | None, key: str) -> dict[str, Any] | None:
    if cache_dir is None:
        return None
    path = cache_dir / f"{key}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and all(k in data for k in EXTRACT_FIELDS) else None


def cache_write(cache_dir: Path | None, key: str, extracted: dict[str, Any]) -> None:
    if cache_dir is None:
        return
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp = cache_dir / f".{key}.tmp"
    tmp.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cache_dir / f"{key}.json")


# ---------------------------------------------------------------------------
# 배치 추출
# ---------------------------------------------------------------------------


@dataclass
class ExtractStats:
    items: int = 0
    cache_hits: int = 0
    calls: int = 0
    failed_calls: int = 0
    retried_items: int = 0
    errors: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    cost_usd: float = 0.0
    llm_ms: int = 0
    call_errors: list[str] = field(default_factory=list)
    aborted: str | None = None  # 재시도 불가 오류로 중단했으면 그 사유

    def add_usage(self, res: Any) -> None:
        u = res.usage or {}
        self.input_tokens += int(u.get("input_tokens") or 0)
        self.output_tokens += int(u.get("output_tokens") or 0)
        self.cache_read_tokens += int(u.get("cache_read_input_tokens") or 0)
        self.cache_creation_tokens += int(u.get("cache_creation_input_tokens") or 0)
        self.cost_usd += float(res.cost_usd or 0.0)
        self.llm_ms += int(res.duration_ms or 0)


def build_user_message(batch: list[dict[str, Any]]) -> str:
    payload = {"items": [{"id": it["id"], "source_type": it["source_type"], "title": it["title"], "text": it["text"]} for it in batch]}
    return json.dumps(payload, ensure_ascii=False)


CallFn = Callable[..., Any]
BatchHook = Callable[[int, list[dict[str, Any]], str, Any], None]


def _call_batch(
    batch: list[dict[str, Any]],
    *,
    call_fn: CallFn,
    model: str,
    effort: str | None,
    stats: ExtractStats,
    batch_no: int,
    on_batch: BatchHook | None,
    lock: Any = None,
) -> tuple[dict[str, dict[str, Any]], str | None, bool]:
    """배치 1회 호출 → ({id: 정규화 결과}, 오류 메시지, 재시도 불가 여부)."""
    user = build_user_message(batch)
    res = call_fn(system=SYSTEM_PROMPT, user=user, schema=BATCH_SCHEMA, model=model, effort=effort)
    with lock or nullcontext():  # 동시 호출 시 통계·기록은 하나씩
        stats.calls += 1
        stats.add_usage(res)
        if on_batch:
            on_batch(batch_no, batch, user, res)
        if not res.ok:
            stats.failed_calls += 1
            stats.call_errors.append(f"batch {batch_no}: {res.error}")
            return {}, res.error or "호출 실패", not getattr(res, "retryable", True)
        rows = res.data.get("items") if isinstance(res.data, dict) else None
        if not isinstance(rows, list):
            stats.failed_calls += 1
            stats.call_errors.append(f"batch {batch_no}: items 배열 없음")
            return {}, "응답에 items 배열이 없습니다", False
    wanted = {it["id"] for it in batch}
    got: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and str(row.get("id")) in wanted and str(row["id"]) not in got:
            got[str(row["id"])] = normalize_record(row)
    return got, None, False


def extract_items(
    items: list[dict[str, Any]],
    *,
    call_fn: CallFn,
    model: str,
    effort: str | None = None,
    batch_size: int = 8,
    cache_dir: Path | None = None,
    refresh: bool = False,
    on_batch: BatchHook | None = None,
    workers: int = 1,
) -> tuple[list[dict[str, Any]], ExtractStats]:
    """항목 리스트를 추출 레코드로 변환 (입력 순서 유지).

    - 캐시 적중 항목은 호출하지 않음 (refresh=True면 무시하고 다시 호출)
    - 배치 응답에서 빠진 항목·실패한 배치는 빠진 항목만 모아 1회 재시도
    - 재시도 후에도 없으면 extract_error=True 레코드
    - 재시도 불가 실패(인증·CLI 버전 등 4xx)가 나면 남은 호출을 하지 않고 중단 (stats.aborted)
    - workers > 1이면 배치를 동시에 호출 (2026-12-29 사용자 요청: 동시에 처리 가능한 건 동시에). 결과 순서는 입력 순서
    """
    stats = ExtractStats(items=len(items))
    results: dict[str, dict[str, Any]] = {}
    keys = {it["id"]: cache_key(model, it) for it in items}

    pending: list[dict[str, Any]] = []
    for it in items:
        cached = None if refresh else cache_read(cache_dir, keys[it["id"]])
        if cached is not None:
            results[it["id"]] = normalize_record(cached)
            stats.cache_hits += 1
        else:
            pending.append(it)

    batch_size = max(1, int(batch_size))
    batch_no = 0
    last_error: dict[str, str] = {}
    for attempt in range(2):
        if not pending or stats.aborted:
            break
        missing: list[dict[str, Any]] = []
        batches = [pending[start : start + batch_size] for start in range(0, len(pending), batch_size)]
        lock = threading.Lock()

        def call(no: int, batch: list[dict[str, Any]]) -> tuple[dict[str, Any], str | None, bool]:
            if stats.aborted:
                return {}, stats.aborted, False
            got, err, fatal = _call_batch(batch, call_fn=call_fn, model=model, effort=effort, stats=stats, batch_no=no,
                                          on_batch=on_batch, lock=lock)
            if fatal:
                with lock:
                    stats.aborted = stats.aborted or err or "재시도 불가 오류"
            return got, err, fatal

        numbered = []
        for batch in batches:
            batch_no += 1
            numbered.append((batch_no, batch))
        with ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
            outs = list(ex.map(lambda nb: call(*nb), numbered))
        for (_, batch), (got, err, fatal) in zip(numbered, outs):
            if fatal:
                stats.aborted = err or "재시도 불가 오류"
            for it in batch:
                if it["id"] in got:
                    results[it["id"]] = got[it["id"]]
                    cache_write(cache_dir, keys[it["id"]], got[it["id"]])
                else:
                    missing.append(it)
                    last_error[it["id"]] = err or "응답에 항목이 없습니다"
        if attempt == 0 and not stats.aborted:
            stats.retried_items = len(missing)
        pending = missing

    records: list[dict[str, Any]] = []
    for it in items:
        if it["id"] in results:
            records.append(to_record(it, results[it["id"]], model=model))
        else:
            stats.errors += 1
            records.append(to_record(it, empty_extract(), model=model, error=last_error.get(it["id"], "추출 실패")))
    return records, stats
