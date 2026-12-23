# -*- coding: utf-8 -*-
"""JSONL 읽기/쓰기 (UTF-8, 원자적 저장)."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable


def write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> Path:
    """rows를 UTF-8 JSONL로 저장. 임시 파일에 쓴 뒤 os.replace로 원자적 교체."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="\n",
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_path = Path(f.name)
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False))
                f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return target


def write_json(path: str | Path, data: Any) -> Path:
    """dict/list 등을 UTF-8 JSON(들여쓰기 2, ensure_ascii=False)으로 원자적 저장."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_path = Path(f.name)
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return target


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """JSONL을 읽어 dict 리스트로 반환. 빈 줄은 건너뜀."""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"JSONL 파일이 없습니다: {source}")
    rows: list[dict[str, Any]] = []
    with source.open("r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"{source}:{lineno} JSON 파싱 실패: {e}") from e
            if not isinstance(row, dict):
                raise ValueError(f"{source}:{lineno} JSON 객체(dict)가 아닙니다")
            rows.append(row)
    return rows
