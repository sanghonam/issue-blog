"""후보를 뽑기 전에 뺄 장면: 최근에 발행한 인물 + 지난 회차에 탈락한 장면 (2026-12-31).

사용자: "이전에 발행했거나 제외시킨 거를 제외하고 30개 고르면 되는 거 아닌가".
전에는 상위 30개를 사실 확인한 뒤에 발행한 인물을 뺐다. 그래서 회차마다 같은 30개를 다시 확인했고,
31번째부터는 하루 내내 확인받지 못했다.

탈락 기록은 `data/cache/fashion/select/rejected.json`. 그 장면에 새 글이 올라오면 다시 본다 (사진이 더 생겼을 수 있다).
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

KEEP_DAYS = 3  # 탈락 기록을 이 날 수 동안 믿는다


def _norm(s: Any) -> str:
    return str(s).replace(" ", "").lower()


def person_names(person: str) -> set[str]:
    """'트와이스 나연' → {'트와이스나연', '트와이스', '나연'}. 그룹 이름이 붙어도 같은 인물로 잡으려고."""
    return {_norm(person)} | {_norm(t) for t in re.split(r"[\s,·]+", str(person)) if len(t) >= 2}


def key_of(c: dict[str, Any]) -> str:
    return f"{c.get('person_key')}|{c.get('kind')}"


def post_ids(c: dict[str, Any]) -> list[str]:
    return sorted(f"{p.get('blog_id')}/{p.get('log_no')}" for p in c.get("posts") or [])


def load(path: Path, today: date) -> dict[str, dict[str, Any]]:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if (today - date.fromisoformat(v["date"])).days < KEEP_DAYS}


def remember(path: Path, today: date, rows: list[tuple[dict[str, Any], str]]) -> None:
    """(후보, 이유)들을 탈락 기록에 더한다."""
    if not rows:
        return
    d = load(path, today)
    for c, why in rows:
        d[key_of(c)] = {"reason": why, "date": today.isoformat(), "person": c.get("person"), "item": c.get("item"), "posts": post_ids(c)}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def why_skip(c: dict[str, Any], persons: set[str], rejected: dict[str, dict[str, Any]]) -> str | None:
    """이 묶음을 후보에서 뺄 이유. 없으면 None."""
    if person_names(c.get("person") or "") & persons or _norm(c.get("person_key") or "") in persons:
        return "최근에 발행한 인물"
    r = rejected.get(key_of(c))
    if r and set(post_ids(c)) <= set(r.get("posts") or []):   # 새 글이 없을 때만
        return f"지난 회차 탈락: {r.get('reason')}"
    return None
