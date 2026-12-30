# -*- coding: utf-8 -*-
"""C17 문서·루틴에 적힌 명령이 그대로 돈다 (인자 해석 수준)."""
import os
import re
import subprocess
import sys

import pytest

import harness as h

DOCS = ["AGENTS.md", "docs/SETUP.md", *sorted(p.relative_to(h.ROOT).as_posix() for p in (h.ROOT / "docs" / "routines").glob("*.md"))]
_CMD = re.compile(r"python(?:3)?(?:\s+-X\s+utf8)?\s+(stages/[\w/]+\.py)([^`\n#|]*)")


def doc_commands():
    found = []
    for rel in DOCS:
        text = (h.ROOT / rel).read_text(encoding="utf-8")
        for m in _CMD.finditer(text):
            args = m.group(2).split()
            args = [a for a in args if a not in ("&&", ";")]
            found.append((rel, m.group(1), tuple(args)))
    return sorted(set(found))


def test_doc_commands_found():
    cmds = doc_commands()
    assert cmds, "문서에서 명령을 하나도 못 찾음"
    assert any(s.endswith("run_once.py") for _, s, _ in cmds), "루틴 명령(run_once.py)이 문서에 없음"


@pytest.mark.parametrize("rel,script,args", doc_commands())
def test_doc_commands_parse(rel, script, args):
    env = dict(os.environ, COLUMNS="200")
    env.pop("ISSUE_TOPIC", None)
    p = subprocess.run([sys.executable, "-X", "utf8", script, *args, "--help"], cwd=h.ROOT, capture_output=True,
                       env=env, timeout=120)
    assert p.returncode == 0, f"{rel}: {script} {' '.join(args)} → {p.stderr.decode('utf-8', 'replace')[-500:]}"
