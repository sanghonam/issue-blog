"""Stage 7 발행 계정 목록 읽기 + 글을 계정에 배정.

계정 목록: `publish_accounts.yaml`(커밋 안 함). 계정 하나 = ego lite 브라우저 프로필 하나.
2026-12-29 사용자 결정: 모든 계정이 연예 이슈를 쓰되, 한 번 돌 때 계정마다 서로 다른 이슈 1편씩.
(계정마다 분야를 다르게 하는 건 나중에) → 같은 이슈는 한 계정에만, 계정별 하루 편수 안에서.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = ROOT / "publish_accounts.yaml"


class AccountError(ValueError):
    pass


def load_accounts(path: Path | str | None = None, publish_cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """계정 목록. posts_per_day가 없으면 하루 실행 횟수(settings.publish.runs의 count 합)."""
    p = Path(path) if path else DEFAULT_PATH
    if not p.is_file():
        raise AccountError(f"계정 목록 없음: {p} (publish_accounts.example.yaml을 복사해 채우기)")
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    accounts = raw.get("accounts") or []
    cfg = publish_cfg or {}
    per_day = sum(int(r.get("count") or 1) for r in cfg.get("runs") or []) or 7
    out, seen = [], set()
    for a in accounts:
        name = str(a.get("name") or "").strip()
        if not name:
            raise AccountError("계정 별명(name)이 비어 있음")
        if name in seen:
            raise AccountError(f"계정 별명 중복: {name}")
        if not str(a.get("ego_profile") or "").strip():
            raise AccountError(f"{name}: ego_profile이 비어 있음")
        if not str(a.get("blog_id") or "").strip():
            raise AccountError(f"{name}: blog_id가 비어 있음")
        seen.add(name)
        out.append({**a, "name": name, "posts_per_day": int(a.get("posts_per_day") or per_day)})
    if not out:
        raise AccountError("계정이 하나도 없음")
    return out


def accounts_for_topic(accounts: list[dict[str, Any]], topic: str) -> list[dict[str, Any]]:
    """이 주제를 쓰는 계정만 (publish_accounts.yaml의 topic, 없으면 entertain — DESIGN §9.8).
    settings.publish.topic(네이버 발행 창의 '주제' 칸)과는 다른 값이다."""
    return [a for a in accounts if str(a.get("topic") or "entertain") == topic]


def assign_posts(issue_ids: list[str], accounts: list[dict[str, Any]],
                 already: dict[str, list[str]] | None = None) -> dict[str, list[str]]:
    """글(이슈 id 순서) → 계정별 목록. 목록 순서대로 돌려가며, 하루 편수 한도 안에서.
    already: 오늘 이미 배정·예약된 {계정: [이슈 id]} — 같은 이슈는 다시 배정하지 않고 한도에도 센다."""
    already = {k: list(v) for k, v in (already or {}).items()}
    done = {i for v in already.values() for i in v}
    out = {a["name"]: [] for a in accounts}
    k = 0
    for iid in issue_ids:
        if iid in done:
            continue
        for _ in range(len(accounts)):
            a = accounts[k % len(accounts)]
            k += 1
            if len(already.get(a["name"], [])) + len(out[a["name"]]) < a["posts_per_day"]:
                out[a["name"]].append(iid)
                done.add(iid)
                break
    return out
