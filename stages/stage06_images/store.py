# -*- coding: utf-8 -*-
"""Stage 06 저장소 — 공식 계정 목록(official_accounts.yaml) + 이미지 이력(JSONL).

설계: docs/DESIGN.md §5 Stage 6 (2026-12-29 변경)

- data/images/index.jsonl : 사진 1장 = 1줄 (sha256 기준 중복 없음)
- data/images/uses.jsonl  : 어느 날짜·글·자리에 썼는지
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import yaml

ROOT = Path(__file__).resolve().parents[2]
PLATFORMS = ("instagram", "x", "youtube", "weverse", "site")
ACCOUNT_TYPES = ("person", "group", "program", "agency")
STATUSES = ("candidate", "approved", "rejected")


# ---------------------------------------------------------------------------
# 공식 계정 목록
# ---------------------------------------------------------------------------


def norm_handle(handle: str) -> str:
    return str(handle or "").strip().lstrip("@").rstrip("/").lower()


def norm_name(name: str) -> str:
    return "".join(str(name or "").split()).lower()


class Accounts:
    """이름(별칭 포함) → 계정, (플랫폼, 핸들) → 계정 이름."""

    def __init__(self, accounts: Iterable[dict[str, Any]]):
        self.items: list[dict[str, Any]] = []
        self._by_name: dict[str, dict[str, Any]] = {}
        self._by_handle: dict[tuple[str, str], str] = {}
        for raw in accounts or []:
            if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
                continue
            acc = {"name": str(raw["name"]).strip(), "type": raw.get("type") if raw.get("type") in ACCOUNT_TYPES else "person",
                   "aliases": [str(a) for a in raw.get("aliases") or []]}
            for p in PLATFORMS:
                vals = raw.get(p) or []
                vals = [vals] if isinstance(vals, str) else vals
                acc[p] = [str(v).strip() for v in vals if str(v).strip()]
                for v in acc[p]:
                    self._by_handle[(p, v.lower() if p == "site" else norm_handle(v))] = acc["name"]
            self.items.append(acc)
            for n in [acc["name"], *acc["aliases"]]:
                self._by_name[norm_name(n)] = acc

    def get(self, name: str) -> dict[str, Any] | None:
        return self._by_name.get(norm_name(name))

    def owner(self, platform: str, handle: str) -> str | None:
        """공식 계정이면 그 계정의 이름, 아니면 None."""
        if platform == "site":
            h = str(handle or "").strip().lower()
            return next((n for (p, v), n in self._by_handle.items() if p == "site" and h.startswith(v)), None)
        return self._by_handle.get((platform, norm_handle(handle)))

    def is_official(self, platform: str, handle: str) -> bool:
        return self.owner(platform, handle) is not None


def load_accounts(path: str | Path | None = None) -> Accounts:
    p = Path(path) if path else ROOT / "official_accounts.yaml"
    if not p.is_file():
        return Accounts([])
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return Accounts(data.get("accounts") or [])


# ---------------------------------------------------------------------------
# 이미지 이력
# ---------------------------------------------------------------------------


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue  # 깨진 줄은 건너뜀
    return rows


REPLACE_TRIES = 8


def _replace_with_retry(tmp: Path, target: Path, *, tries: int = REPLACE_TRIES, wait: float = 0.25) -> None:
    """임시 파일을 목록 파일로 바꾼다. 윈도우에서 다른 프로그램(원드라이브 동기화·백신)이
    목록 파일을 잠깐 잡고 있으면 PermissionError가 나므로 조금 쉬고 다시 한다 (2026-12-31 14:10 회차 실패)."""
    for n in range(1, tries + 1):
        try:
            tmp.replace(target)
            return
        except PermissionError:
            if n == tries:
                raise
            time.sleep(wait * n)


class ImageStore:
    def __init__(self, directory: str | Path | None = None):
        self.dir = Path(directory) if directory else ROOT / "data" / "images"
        self.index_path = self.dir / "index.jsonl"
        self.uses_path = self.dir / "uses.jsonl"
        self.images: dict[str, dict[str, Any]] = {r["sha256"]: r for r in _read(self.index_path) if r.get("sha256")}
        self.uses: list[dict[str, Any]] = _read(self.uses_path)
        self.lock = threading.RLock()  # 이슈별 동시 사진 모으기(2026-12-29)에서 목록 파일을 하나씩 쓰게

    # --- 저장 ---
    def _save_index(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.index_path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self.images.values()), encoding="utf-8")
        _replace_with_retry(tmp, self.index_path)

    def add_candidate(self, record: dict[str, Any], *, now: datetime | None = None) -> tuple[dict[str, Any], bool]:
        """후보 추가. (기록, 새로 추가됐는지). 같은 sha256이면 기존 기록을 돌려주고 추가하지 않는다."""
        with self.lock:
            return self._add_candidate(record, now=now)

    def _add_candidate(self, record: dict[str, Any], *, now: datetime | None = None) -> tuple[dict[str, Any], bool]:
        sha = record.get("sha256") or (file_sha256(record["file"]) if record.get("file") else None)
        if not sha:
            raise ValueError("sha256 또는 file이 필요합니다")
        if sha in self.images:
            return self.images[sha], False
        row = {
            "sha256": sha, "file": record.get("file"), "source_url": record.get("source_url"),
            "post_url": record.get("post_url"), "platform": record.get("platform"), "handle": record.get("handle"),
            "official": bool(record.get("official")), "subjects": list(record.get("subjects") or []),
            "program": record.get("program"), "credit": record.get("credit"),
            "width": record.get("width"), "height": record.get("height"), "status": "candidate",
            "found_at": (now or datetime.now()).isoformat(timespec="seconds"),
        }
        self.images[sha] = row
        self._save_index()
        return row, True

    def set_status(self, sha: str, status: str) -> dict[str, Any]:
        if status not in STATUSES:
            raise ValueError(f"알 수 없는 상태: {status}")
        with self.lock:
            row = self.images[sha]
            row["status"] = status
            self._save_index()
            return row

    def record_use(self, sha: str, *, date: str, issue_id: str, slot: int, crop: str | None = None,
                   file: str | None = None) -> bool:
        """사용 기록. 같은 글(date, issue_id)에 이미 쓴 사진이면 False(기록 안 함)."""
        with self.lock:
            if sha not in self.images:
                raise KeyError(sha)
            if sha in self.used_in(date, issue_id):
                return False
            row = {"sha256": sha, "date": date, "issue_id": issue_id, "slot": slot, "crop": crop, "file": file}
            self.dir.mkdir(parents=True, exist_ok=True)
            with self.uses_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.uses.append(row)
            return True

    # --- 조회 ---
    def used_in(self, date: str, issue_id: str) -> set[str]:
        return {u["sha256"] for u in self.uses if u.get("date") == date and u.get("issue_id") == issue_id}

    def use_count(self, sha: str) -> int:
        return sum(1 for u in self.uses if u.get("sha256") == sha)

    def approved_for(self, subject: str) -> list[dict[str, Any]]:
        """이 인물·프로그램이 들어간 승인 사진. 덜 쓴 사진, 최근에 찾은 사진 순."""
        key = norm_name(subject)
        rows = [r for r in self.images.values() if r.get("status") == "approved"
                and (key in {norm_name(s) for s in r.get("subjects") or []} or norm_name(r.get("program") or "") == key)]
        rows.sort(key=lambda r: r.get("found_at") or "", reverse=True)
        rows.sort(key=lambda r: self.use_count(r["sha256"]))
        return rows
