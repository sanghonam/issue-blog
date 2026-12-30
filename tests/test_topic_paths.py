# -*- coding: utf-8 -*-
"""주제별 결과물 위치 (DESIGN §9.7, 2026-12-30): --out-dir 없이 돌 때 out/<주제>/를 쓰는지."""
import copy
import dataclasses
from types import SimpleNamespace

from common.config import load_config
from stages.stage07_publish import run_once as ro


def test_config_roots_layered_and_single_file(tmp_path):
    cfg = load_config()
    assert cfg.out_root == cfg.root / "out" / "entertain"
    assert cfg.cache_root == cfg.root / "data" / "cache" / "entertain"
    f = tmp_path / "sources.yaml"
    f.write_text("blogs: []\n", encoding="utf-8")
    one = load_config(f)  # 파일 하나만 주면 예전처럼 그 옆 out/
    assert one.out_root == tmp_path / "out" and one.cache_root == tmp_path / "data" / "cache"


def test_run_once_default_out_dir_is_topic_folder(tmp_path, monkeypatch):
    real = ro.load_config
    calls = []

    def fake_run(cmd, cwd=None, capture_output=False, timeout=None, env=None, **kw):
        calls.append([str(x) for x in cmd])
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    acc = [{"name": "acc_a", "blog_id": "blog-a", "ego_profile": "P1", "posts_per_day": 9}]
    monkeypatch.setattr(ro, "ROOT", tmp_path)
    monkeypatch.setattr(ro, "load_config", lambda *a, **k: dataclasses.replace(real(*a, **k), root=tmp_path))
    monkeypatch.setattr(ro, "load_accounts", lambda *a, **k: copy.deepcopy(acc))
    monkeypatch.setattr(ro.subprocess, "run", fake_run)
    ro.main(["--date", "2026-12-30", "--until", "collect"])
    want = str(tmp_path / "out" / "entertain")
    assert calls and calls[0][calls[0].index("--out-dir") + 1] == want
    assert list((tmp_path / "out" / "entertain" / "2026-12-30" / "runs").glob("*.json"))
    assert not (tmp_path / "out" / "2026-12-30").exists()
