# -*- coding: utf-8 -*-
"""Stage 04 merge — 클러스터 → 이슈 (LLM 1회 병합 + 코드 검증·조립).

설계: docs/DESIGN.md §5 Stage 4

- build_merge_input(): 클러스터 축약본 (본문 없음)
- validate_issues(): LLM 응답 검증·보정 (모르는 id·중복·누락·길이)
- fallback_issues(): LLM 실패 시 클러스터 = 이슈
- assemble_issue(): 소속 클러스터 항목을 합쳐 출처·카운트 계산
- merge_clusters(): 위 흐름 전체
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any, Callable

PROMPT_VERSION = "merge-v1"
ISSUE_STATUSES = ["보도", "공식입장", "루머", "의견/분석", "복합"]
HEAVY_EVENTS = {"사망", "사건사고"}
TITLE_MAX = 60
SUMMARY_MAX = 300
MAX_KEY_POINTS = 4
MAX_TITLES_IN_INPUT = 3
MAX_SUMMARIES_IN_INPUT = 2

SYSTEM_PROMPT = """너는 한국 연예 뉴스 편집자다. 입력은 오늘 수집한 기사·블로그 글을 규칙으로 1차 묶은 클러스터 목록이다.
할 일: 같은 '실제 사건'을 다룬 클러스터를 하나의 이슈로 합치고, 이슈마다 제목·요약을 쓴다.

병합 규칙
- 같은 사건이면 합친다: 같은 인물·같은 일인데 표현이나 분류만 다른 경우(예: 폭로와 그 반박, 같은 시상식 후보 소식과 수상 소식).
- 같은 인물이라도 다른 사건이면 합치지 않는다(예: 한 가수의 차트 기록과 기부 소식은 별개 이슈).
- 모든 cluster_id는 정확히 하나의 이슈에 들어가야 한다. 합칠 것이 없으면 클러스터 1개짜리 이슈로 둔다.

이슈 필드
- title: 60자 이내. 누가 무엇을 했는지 사실대로. 과장·낚시 표현 금지.
- summary: 2문장 이내. 확인된 사실과 공식 입장을 구분하고, 한쪽 주장은 '~라고 주장했다'로 쓴다.
- key_points: 핵심 사실 2~4개, 짧은 문장.
- status: 보도 / 공식입장 / 루머 / 의견/분석 / 복합(둘 이상 섞임).
- headline_people: 이슈의 주인공 1~3명(없으면 그룹이나 프로그램명).
- importance: 1~5. 대중적 파급력 기준.
입력에 없는 사실을 지어내지 않는다."""

ISSUE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "cluster_ids": {"type": "array", "items": {"type": "string"}},
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "status": {"type": "string", "enum": ISSUE_STATUSES},
        "headline_people": {"type": "array", "items": {"type": "string"}},
        "importance": {"type": "integer", "minimum": 1, "maximum": 5},
    },
    "required": ["cluster_ids", "title", "summary", "key_points", "status", "headline_people", "importance"],
    "additionalProperties": False,
}
MERGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"issues": {"type": "array", "items": ISSUE_SCHEMA}},
    "required": ["issues"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------------------
# LLM 입력
# ---------------------------------------------------------------------------


def _unique(values: list[Any]) -> list[Any]:
    out: list[Any] = []
    for v in values:
        if v and v not in out:
            out.append(v)
    return out


def build_merge_input(clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for c in clusters:
        items = c.get("items") or []
        rows.append({
            "cluster_id": c["id"],
            "size": c.get("size", len(items)),
            "event_types": c.get("event_types", {}),
            "subjects": c.get("subjects", []),
            "people": c.get("people", []),
            "groups": c.get("groups", []),
            "works": c.get("works", []),
            "titles": _unique([it.get("title") for it in items])[:MAX_TITLES_IN_INPUT],
            "summaries": _unique([it.get("summary") for it in items])[:MAX_SUMMARIES_IN_INPUT],
        })
    return rows


def build_user_message(clusters: list[dict[str, Any]]) -> str:
    payload = json.dumps(build_merge_input(clusters), ensure_ascii=False, indent=1)
    return f"클러스터 {len(clusters)}개. 모든 cluster_id를 정확히 한 번씩 이슈에 배정하라.\n\n{payload}"


# ---------------------------------------------------------------------------
# 기본 이슈(클러스터 1개 → 이슈) 와 응답 검증
# ---------------------------------------------------------------------------


def _cut(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _status_from_counts(statuses: dict[str, int]) -> str:
    kinds = [s for s in statuses if s in ISSUE_STATUSES]
    if not kinds:
        return "보도"
    return kinds[0] if len(kinds) == 1 else "복합"


def default_issue(cluster: dict[str, Any]) -> dict[str, Any]:
    items = cluster.get("items") or []
    first = items[0] if items else {}
    return {
        "cluster_ids": [cluster["id"]],
        "title": _cut(first.get("title"), TITLE_MAX),
        "summary": _cut(first.get("summary"), SUMMARY_MAX),
        "key_points": _unique([it.get("summary") for it in items])[:MAX_KEY_POINTS],
        "status": _status_from_counts(cluster.get("statuses") or {}),
        "headline_people": list(cluster.get("subjects") or [])[:3],
        "importance": min(5, max(1, int(cluster.get("max_importance") or 3))),
        "merged_by": "rule",
    }


def fallback_issues(clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [default_issue(c) for c in clusters]


def validate_issues(data: Any, clusters: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """LLM 응답 → 보정된 이슈 목록 + 보정 내역. 모든 클러스터가 정확히 한 이슈에 들어가도록 맞춘다."""
    by_id = {c["id"]: c for c in clusters}
    notes: dict[str, Any] = {"unknown_ids": [], "duplicate_ids": [], "missing_added": [], "empty_dropped": 0, "status_fixed": 0}
    raw = data.get("issues") if isinstance(data, dict) else None
    assigned: set[str] = set()
    issues: list[dict[str, Any]] = []
    for it in raw if isinstance(raw, list) else []:
        if not isinstance(it, dict):
            notes["empty_dropped"] += 1
            continue
        ids: list[str] = []
        for cid in it.get("cluster_ids") or []:
            if cid not in by_id:
                notes["unknown_ids"].append(cid)
            elif cid in assigned or cid in ids:
                notes["duplicate_ids"].append(cid)
            else:
                ids.append(cid)
        if not ids:
            notes["empty_dropped"] += 1
            continue
        assigned.update(ids)
        base = default_issue(by_id[ids[0]])
        status = it.get("status")
        if status not in ISSUE_STATUSES:
            notes["status_fixed"] += 1
            status = base["status"]
        try:
            importance = min(5, max(1, int(it.get("importance"))))
        except (TypeError, ValueError):
            importance = base["importance"]
        key_points = [_cut(p, 120) for p in (it.get("key_points") or []) if isinstance(p, str) and p.strip()]
        people = [p.strip() for p in (it.get("headline_people") or []) if isinstance(p, str) and p.strip()]
        issues.append({
            "cluster_ids": ids,
            "title": _cut(it.get("title"), TITLE_MAX) or base["title"],
            "summary": _cut(it.get("summary"), SUMMARY_MAX) or base["summary"],
            "key_points": key_points[:MAX_KEY_POINTS] or base["key_points"],
            "status": status,
            "headline_people": people[:3] or base["headline_people"],
            "importance": importance,
            "merged_by": "llm",
        })
    for c in clusters:
        if c["id"] not in assigned:
            notes["missing_added"].append(c["id"])
            issues.append(default_issue(c))
    return issues, notes


# ---------------------------------------------------------------------------
# 이슈 조립
# ---------------------------------------------------------------------------


def _counter_sum(dicts: list[dict[str, int]]) -> dict[str, int]:
    total: Counter[str] = Counter()
    for d in dicts:
        total.update(d or {})
    return dict(total.most_common())


def _ranked_union(lists: list[list[str]]) -> list[str]:
    return _unique([v for lst in lists for v in (lst or [])])


def assemble_issue(base: dict[str, Any], clusters_by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    cs = [clusters_by_id[cid] for cid in base["cluster_ids"]]
    items = [it for c in cs for it in (c.get("items") or [])]
    news = [it for it in items if it.get("source_type") == "news"]
    blogs = [it for it in items if it.get("source_type") == "blog"]
    # 채널별 최고 순위 (Stage 1은 기사당 최소 순위 하나만 저장 → 소속 채널 모두에 그 순위로 근사)
    channel_best: dict[str, int] = {}
    for it in news:
        rank = it.get("rank")
        if not isinstance(rank, int):
            continue
        for ch in it.get("channels") or []:
            channel_best[ch] = min(rank, channel_best.get(ch, rank))
    times = sorted(t for t in (it.get("published_at") for it in items) if isinstance(t, str) and t)
    event_types = _counter_sum([c.get("event_types") for c in cs])
    sources = [
        {"type": "news", "press": it.get("source"), "rank": it.get("rank"), "channels": it.get("channels") or [],
         "title": it.get("title"), "url": it.get("url"), "published_at": it.get("published_at")}
        if it.get("source_type") == "news" else
        {"type": "blog", "name": it.get("source"), "title": it.get("title"), "url": it.get("url"), "published_at": it.get("published_at")}
        for it in items
    ]
    sources.sort(key=lambda s: s.get("published_at") or "")
    return {
        **base,
        "people": _ranked_union([c.get("people") for c in cs]),
        "groups": _ranked_union([c.get("groups") for c in cs]),
        "works": _ranked_union([c.get("works") for c in cs]),
        "event_types": event_types,
        "statuses": _counter_sum([c.get("statuses") for c in cs]),
        "item_count": len(items),
        "blog_count": len({it.get("source") for it in blogs if it.get("source")}),
        "news_count": len({it.get("source") for it in news if it.get("source")}),
        "news_items": len(news),
        "blog_items": len(blogs),
        "max_news_rank": min(channel_best.values()) if channel_best else None,
        "channel_best_rank": channel_best,
        "max_key_facts": max((len(it.get("key_facts") or []) for it in items), default=0),
        "time_range": [times[0], times[-1]] if times else [],
        "item_times": times,
        "tone": "heavy" if any(e in HEAVY_EVENTS for e in event_types) else "normal",
        "sources": sources,
    }


# ---------------------------------------------------------------------------
# 메인
# ---------------------------------------------------------------------------


def merge_clusters(
    clusters: list[dict[str, Any]],
    call_fn: Callable[..., Any] | None,
    model: str | None,
    effort: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """클러스터 → 조립된 이슈 목록 + 병합 정보. call_fn이 None이면 LLM 없이 클러스터 = 이슈."""
    info: dict[str, Any] = {"model": model, "prompt_version": PROMPT_VERSION, "llm_used": False, "llm_ok": False,
                            "fallback": False, "error": None, "cost_usd": 0.0, "duration_ms": 0, "usage": {},
                            "fixes": None, "response": None, "user": None}
    if call_fn is None or len(clusters) <= 1:
        bases = fallback_issues(clusters)
    else:
        user = build_user_message(clusters)
        info.update(llm_used=True, user=user)
        res = call_fn(system=SYSTEM_PROMPT, user=user, schema=MERGE_SCHEMA, model=model, effort=effort)
        info.update(cost_usd=res.cost_usd or 0.0, duration_ms=res.duration_ms or 0, usage=res.usage or {},
                    response=res.data, error=res.error)
        if res.ok and isinstance(res.data, dict):
            bases, notes = validate_issues(res.data, clusters)
            info.update(llm_ok=True, fixes=notes)
        else:
            bases = fallback_issues(clusters)
            info["fallback"] = True
    by_id = {c["id"]: c for c in clusters}
    issues = [assemble_issue(b, by_id) for b in bases]
    info["merged_groups"] = [b["cluster_ids"] for b in bases if len(b["cluster_ids"]) > 1]
    return issues, info
