# -*- coding: utf-8 -*-
"""Stage 03 cluster — 규칙 기반 1차 묶기 (LLM 없음).

설계: docs/DESIGN.md §5 Stage 3

- edge_rule(): 두 추출 레코드가 같은 사건인지 규칙으로 판정 → (규칙 이름, 공유 토큰) 또는 None
- build_clusters(): 모든 쌍에 규칙 적용 → Union-Find 연결 요소 → 요약·정렬·id 부여
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from itertools import combinations
from typing import Any

# 그룹만 겹쳐도 같은 사건으로 볼 수 있는 그룹 단위 이벤트
GROUP_EVENTS = {"컴백", "신곡", "앨범", "작품출연", "예능", "행사", "수상", "광고화보"}
ETC_EVENT = "기타"
MAX_SUBJECTS = 3
SUMMARY_FIELDS = ("id", "source_type", "title", "url", "source", "published_at", "rank", "channels", "event_type", "status", "importance", "summary", "key_facts")


# ---------------------------------------------------------------------------
# 정규화
# ---------------------------------------------------------------------------


def norm_token(value: str) -> str:
    """공백 제거 + 라틴 소문자화."""
    return re.sub(r"\s+", "", value or "").lower()


def norm_tokens(values: list[str] | None) -> set[str]:
    return {t for t in (norm_token(v) for v in (values or []) if isinstance(v, str)) if t}


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 엣지 규칙
# ---------------------------------------------------------------------------


def within_window(a: dict[str, Any], b: dict[str, Any], window_hours: float) -> bool:
    """두 항목의 시간차가 창 안인지. 시각을 모르면 통과로 본다."""
    ta, tb = parse_time(a.get("published_at")), parse_time(b.get("published_at"))
    if ta is None or tb is None:
        return True
    try:
        return abs((ta - tb).total_seconds()) <= window_hours * 3600
    except TypeError:  # naive/aware 섞임
        return True


def edge_rule(a: dict[str, Any], b: dict[str, Any], window_hours: float = 72) -> tuple[str, list[str]] | None:
    """두 레코드를 이을 규칙을 찾는다. 우선순위 순으로 첫 번째로 맞는 규칙을 돌려준다."""
    if not within_window(a, b, window_hours):
        return None
    people = norm_tokens(a.get("people")) & norm_tokens(b.get("people"))
    groups = norm_tokens(a.get("groups")) & norm_tokens(b.get("groups"))
    works = norm_tokens(a.get("works")) & norm_tokens(b.get("works"))
    ea, eb = a.get("event_type"), b.get("event_type")
    same_event = ea == eb and ea is not None

    if same_event and people:
        return "same_event_person", sorted(people)
    if same_event and groups and ea in GROUP_EVENTS:
        return "same_event_group", sorted(groups)
    if len(people) >= 2:
        return "people_2plus", sorted(people)
    if people and works:
        return "person_work", sorted(people | works)
    if ETC_EVENT in (ea, eb) and len(people | groups | works) >= 2:
        return "etc_entities", sorted(people | groups | works)
    return None


# ---------------------------------------------------------------------------
# Union-Find
# ---------------------------------------------------------------------------


class UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


# ---------------------------------------------------------------------------
# 클러스터 요약
# ---------------------------------------------------------------------------


def _ranked_names(members: list[dict[str, Any]], field: str) -> list[str]:
    """빈도 높은 순(같으면 처음 나온 순)으로 표기를 하나씩 남긴다. 정규화 기준으로 중복 제거."""
    counts: Counter[str] = Counter()
    display: dict[str, str] = {}
    order: dict[str, int] = {}
    for rec in members:
        for name in rec.get(field) or []:
            key = norm_token(name)
            if not key:
                continue
            counts[key] += 1
            display.setdefault(key, name)
            order.setdefault(key, len(order))
    keys = sorted(counts, key=lambda k: (-counts[k], order[k]))
    return [display[k] for k in keys]


def summarize_cluster(members: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> dict[str, Any]:
    people = _ranked_names(members, "people")
    groups = _ranked_names(members, "groups")
    works = _ranked_names(members, "works")
    ranks = [r["rank"] for r in members if r.get("source_type") == "news" and isinstance(r.get("rank"), int)]
    times = sorted(t for t in (r.get("published_at") for r in members) if isinstance(t, str) and t)
    channels: list[str] = []
    sources: list[str] = []
    for r in members:
        for ch in r.get("channels") or []:
            if ch not in channels:
                channels.append(ch)
        src = r.get("source")
        if src and src not in sources:
            sources.append(src)
    return {
        "size": len(members),
        "news_count": sum(1 for r in members if r.get("source_type") == "news"),
        "blog_count": sum(1 for r in members if r.get("source_type") == "blog"),
        "event_types": dict(Counter(r.get("event_type") for r in members).most_common()),
        "statuses": dict(Counter(r.get("status") for r in members).most_common()),
        "subjects": (people or groups)[:MAX_SUBJECTS],
        "people": people,
        "groups": groups,
        "works": works,
        "best_rank": min(ranks) if ranks else None,
        "channels": channels,
        "max_importance": max((int(r.get("importance") or 0) for r in members), default=0),
        "item_ids": [r["id"] for r in members],
        "sources": sources,
        "time_range": [times[0], times[-1]] if times else [],
        "items": [{k: r.get(k) for k in SUMMARY_FIELDS} for r in members],
        "evidence": evidence,
    }


def _sort_key(c: dict[str, Any]) -> tuple:
    best = c["best_rank"] if c["best_rank"] is not None else 10**6
    first = c["time_range"][0] if c["time_range"] else "9999"
    return (-c["size"], best, first, c["item_ids"][0])


# ---------------------------------------------------------------------------
# 메인
# ---------------------------------------------------------------------------


def build_clusters(records: list[dict[str, Any]], window_hours: float = 72) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """추출 레코드 → (클러스터 리스트, 통계). extract_error 레코드는 제외."""
    nodes = [r for r in records if not r.get("extract_error")]
    uf = UnionFind(len(nodes))
    edges: list[tuple[int, int, str, list[str]]] = []
    for i, j in combinations(range(len(nodes)), 2):
        hit = edge_rule(nodes[i], nodes[j], window_hours)
        if hit:
            uf.union(i, j)
            edges.append((i, j, hit[0], hit[1]))

    groups: dict[int, list[int]] = {}
    for i in range(len(nodes)):
        groups.setdefault(uf.find(i), []).append(i)
    edges_by_root: dict[int, list[dict[str, Any]]] = {}
    for i, j, rule, shared in edges:
        edges_by_root.setdefault(uf.find(i), []).append({"pair": [nodes[i]["id"], nodes[j]["id"]], "rule": rule, "shared": shared})

    clusters = [summarize_cluster([nodes[i] for i in idxs], edges_by_root.get(root, [])) for root, idxs in groups.items()]
    clusters.sort(key=_sort_key)
    width = max(2, len(str(len(clusters))))
    clusters = [{"id": f"c{n:0{width}d}", **c} for n, c in enumerate(clusters, start=1)]

    stats = {
        "input": len(records),
        "excluded_errors": len(records) - len(nodes),
        "nodes": len(nodes),
        "clusters": len(clusters),
        "singletons": sum(1 for c in clusters if c["size"] == 1),
        "size_distribution": dict(sorted(Counter(c["size"] for c in clusters).items())),
        "edges_by_rule": dict(Counter(rule for _, _, rule, _ in edges).most_common()),
    }
    return clusters, stats
