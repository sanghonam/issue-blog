# -*- coding: utf-8 -*-
"""한 번만 쓰는 도구: 예전 위치의 연예 결과물·캐시를 주제 폴더로 옮긴다 (DESIGN §9.7, 2026-12-30).

    out/<날짜>/        → out/entertain/<날짜>/
    data/cache/<이름>/ → data/cache/entertain/<이름>/   (extract·news·raw …, 주제 이름 폴더는 그대로)

쓰는 법 (주제별 구조를 합친 직후, 회차가 안 도는 때):
    python -X utf8 tools/move_to_topic_dirs.py           # 미리보기: 무엇을 옮길지만 보여 줌
    python -X utf8 tools/move_to_topic_dirs.py --apply   # 실제로 옮김

- data/run_once.lock이 있으면(회차가 도는 중) 아무것도 안 하고 종료 코드 3.
- 옮길 곳에 같은 이름이 이미 있으면 아무것도 안 하고 종료 코드 2 (덮어쓰지 않음).
- 지우는 것은 없다. 폴더 이름만 옮긴다(같은 디스크라 금방 끝남).
- 옮긴 날짜 폴더 안 .json·.jsonl·.md에 적힌 그 폴더의 절대경로(예: 초안의 대표 사진 `…/out/<날짜>/images/…`)를
  새 위치로 고친다. 안 고치면 옛 초안을 다시 발행할 때(--from publish) 사진이 조용히 빠진다.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def plan_moves(root: Path, topic: str = "entertain") -> list[tuple[Path, Path]]:
    topics = {p.name for p in (root / "topics").iterdir() if p.is_dir()} if (root / "topics").is_dir() else set()
    topics.add(topic)
    moves: list[tuple[Path, Path]] = []
    out = root / "out"
    if out.is_dir():
        for p in sorted(out.iterdir()):
            if p.is_dir() and DATE_DIR.match(p.name):
                moves.append((p, out / topic / p.name))
    cache = root / "data" / "cache"
    if cache.is_dir():
        for p in sorted(cache.iterdir()):
            if p.name not in topics:
                moves.append((p, cache / topic / p.name))
    return moves


TEXT_SUFFIXES = (".json", ".jsonl", ".md")


def path_pairs(root: Path, date: str, topic: str) -> list[tuple[str, str]]:
    r"""옛 절대경로 → 새 절대경로 (파일에 적히는 모양 3가지: / 구분, JSON 안 \\ 구분, 그냥 \ 구분)."""
    fwd = root.as_posix().rstrip("/")
    win = str(root).replace("/", "\\").rstrip("\\")
    pairs = [(f"{fwd}/out/{date}/", f"{fwd}/out/{topic}/{date}/")]
    if "\\" in win or ":" in win:
        esc = win.replace("\\", "\\\\")
        pairs.append((f"{esc}\\\\out\\\\{date}\\\\", f"{esc}\\\\out\\\\{topic}\\\\{date}\\\\"))
        pairs.append((f"{win}\\out\\{date}\\", f"{win}\\out\\{topic}\\{date}\\"))
    return pairs


def fix_paths(day_dir: Path, root: Path, date: str, topic: str, *, write: bool) -> int:
    """옮긴 날짜 폴더 안 파일의 옛 절대경로를 고친다. 고친(고칠) 파일 수."""
    pairs = path_pairs(root, date, topic)
    n = 0
    for f in sorted(day_dir.rglob("*")):
        if not (f.is_file() and f.suffix in TEXT_SUFFIXES):
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        new = text
        for old, rep in pairs:
            new = new.replace(old, rep)
        if new != text:
            n += 1
            if write:
                f.write_text(new, encoding="utf-8")
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="예전 위치의 결과물·캐시를 주제 폴더로 옮기기 (한 번만)")
    ap.add_argument("--apply", action="store_true", help="실제로 옮김 (없으면 미리보기)")
    ap.add_argument("--root", default=str(ROOT), help="프로젝트 루트 (기본: 이 저장소)")
    ap.add_argument("--topic", default="entertain")
    args = ap.parse_args(argv)
    root = Path(args.root)

    if (root / "data" / "run_once.lock").exists():
        print("[move] data/run_once.lock이 있음: 회차가 도는 중이라 건너뜀. 끝난 뒤 다시 실행하세요.", file=sys.stderr)
        return 3
    moves = plan_moves(root, args.topic)
    if not moves:
        print("[move] 옮길 것 없음 (이미 주제 폴더 구조)")
        return 0
    clash = [dst for _, dst in moves if dst.exists()]
    if clash:
        for d in clash:
            print(f"[move] 옮길 곳에 이미 있음: {d.relative_to(root)}", file=sys.stderr)
        print("[move] 아무것도 옮기지 않음. 위 폴더를 확인한 뒤 다시 실행하세요.", file=sys.stderr)
        return 2
    days = [(src, dst) for src, dst in moves if src.parent == root / "out"]
    for src, dst in moves:
        print(f"[move] {src.relative_to(root)}  →  {dst.relative_to(root)}")
    if not args.apply:
        n = sum(fix_paths(src, root, src.name, args.topic, write=False) for src, _ in days)
        print(f"[move] 미리보기 {len(moves)}건, 안의 경로를 고칠 파일 {n}개. 실제로 옮기려면 --apply")
        return 0
    for src, dst in moves:
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
    n = sum(fix_paths(dst, root, dst.name, args.topic, write=True) for _, dst in days)
    print(f"[move] {len(moves)}건 옮김, 안의 경로를 고친 파일 {n}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
