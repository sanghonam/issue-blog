# -*- coding: utf-8 -*-
"""구조 개편 비교용 골든 파일 만들기 (docs/archive/REFACTOR_ACCEPTANCE.md §0).

    python -X utf8 tests/refactor/make_golden.py

**구조를 바꾸기 전 코드에서만** 돌린다(시작 기준 커밋 2d5b147).
다시 만들어도 되는 경우는 stage03-cluster에서 동작을 일부러 바꾼 커밋을 합쳤을 때뿐이다(근거를 docs/archive/REFACTOR_STEP.md에).
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness as h  # noqa: E402
from _pytest.monkeypatch import MonkeyPatch  # noqa: E402


def save(name: str, data) -> None:
    p = h.GOLDEN / h.GOLDEN_FILES[name]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"  {p.relative_to(h.ROOT).as_posix()}")


def main() -> int:
    if (h.ROOT / "topics").exists():
        print("topics/가 이미 있음 — 구조를 바꾼 뒤에는 골든을 만들지 않는다", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        save("collect", h.run_collect(t / "collect"))
        save("cluster", h.run_cluster(t / "cluster"))
        merge = h.run_merge(t / "merge")
        save("merge", merge)
        issues_doc = merge["issues"]
        save("pick_rules", h.pick_rules(issues_doc))
        save("dedup", h.dedup(issues_doc))
        save("prompts_extract", h.prompts_extract())
        save("prompts_merge", h.prompts_merge(merge))
        save("writer_prompts", h.writer_prompts())
        assembled = h.drafts_assembled()
        save("assembled", assembled)
        save("review", h.review_and_checks(assembled))
        save("images", h.images(t / "images", issues_doc))
        save("actions", h.publish_actions(t / "actions", assembled))
        save("config", h.config_now())
        runs = {}
        for name, argv in h.RUN_ONCE_VARIANTS.items():
            with MonkeyPatch.context() as mp:
                runs[name] = h.run_once_calls(t / f"run_once_{name}", argv, mp, issues_doc, assembled)["result"]
        save("run_once", runs)
        save("help", {s: h.help_text(s) for s in h.HELP_SCRIPTS})
        save("render_files", h.render_files(t / "render", issues_doc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
