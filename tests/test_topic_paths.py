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


def test_run_once_reads_publish_log_from_topic_folder_even_with_out_dir(tmp_path, monkeypatch):
    """--out-dir로 시험 폴더를 줘도 이미 쓴 이슈는 out/<주제>/{date}/publish에서 읽는다 (발행 단계가 늘 거기 씀).
    2026-12-30 합친 뒤 임시저장 시험: 시험 폴더의 빈 기록을 읽어 14시에 쓴 이슈를 다시 고름."""
    real = ro.load_config
    seen = []
    monkeypatch.setattr(ro, "ROOT", tmp_path)
    monkeypatch.setattr(ro, "load_config", lambda *a, **k: dataclasses.replace(real(*a, **k), root=tmp_path))
    monkeypatch.setattr(ro, "load_accounts", lambda *a, **k: [{"name": "acc_a", "blog_id": "b", "ego_profile": "P", "posts_per_day": 9}])
    monkeypatch.setattr(ro.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=b"", stderr=b""))
    monkeypatch.setattr(ro, "recent_posted", lambda root, day, days: seen.append(root) or [])
    (tmp_path / "scratch" / "2026-12-30").mkdir(parents=True)
    (tmp_path / "scratch" / "2026-12-30" / "issues.json").write_text('{"issues": []}', encoding="utf-8")
    ro.main(["--date", "2026-12-30", "--until", "pick", "--out-dir", str(tmp_path / "scratch")])
    assert seen and all(r == tmp_path / "out" / "entertain" for r in seen)
