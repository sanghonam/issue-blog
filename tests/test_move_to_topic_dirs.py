# -*- coding: utf-8 -*-
"""tools/move_to_topic_dirs.py — 예전 위치 → 주제 폴더 옮기기 (DESIGN §9.7)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("_move_tool", ROOT / "tools" / "move_to_topic_dirs.py")
mv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mv)


def _old_tree(root: Path) -> None:
    for d in ("out/2026-12-29/publish", "out/2026-12-30/runs", "data/cache/extract", "data/cache/news/2026-12-30",
              "data/cache/raw/2026-12-30", "data/images", "topics/entertain", "topics/fashion"):
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / "out/2026-12-30/runs/120000.json").write_text("{}", encoding="utf-8")
    (root / "data/cache/extract/a.json").write_text("{}", encoding="utf-8")


def test_preview_moves_nothing(tmp_path):
    _old_tree(tmp_path)
    assert mv.main(["--root", str(tmp_path)]) == 0
    assert (tmp_path / "out/2026-12-30/runs/120000.json").is_file()
    assert not (tmp_path / "out/entertain").exists()


def test_apply_moves_dates_and_cache(tmp_path):
    _old_tree(tmp_path)
    assert mv.main(["--root", str(tmp_path), "--apply"]) == 0
    assert (tmp_path / "out/entertain/2026-12-30/runs/120000.json").is_file()
    assert (tmp_path / "out/entertain/2026-12-29/publish").is_dir()
    assert (tmp_path / "data/cache/entertain/extract/a.json").is_file()
    assert (tmp_path / "data/cache/entertain/news/2026-12-30").is_dir()
    assert not (tmp_path / "out/2026-12-30").exists()
    assert (tmp_path / "data/images").is_dir()  # 사진 저장소는 그대로
    assert mv.main(["--root", str(tmp_path), "--apply"]) == 0  # 두 번 돌려도 괜찮음
    assert mv.plan_moves(tmp_path) == []


def test_refuses_while_running(tmp_path):
    _old_tree(tmp_path)
    (tmp_path / "data/run_once.lock").write_text("x", encoding="utf-8")
    assert mv.main(["--root", str(tmp_path), "--apply"]) == 3
    assert (tmp_path / "out/2026-12-30").is_dir()


def test_refuses_to_overwrite(tmp_path):
    _old_tree(tmp_path)
    (tmp_path / "out/entertain/2026-12-30").mkdir(parents=True)
    assert mv.main(["--root", str(tmp_path), "--apply"]) == 2
    assert (tmp_path / "out/2026-12-30/runs/120000.json").is_file()  # 하나도 안 옮김
