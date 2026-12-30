# -*- coding: utf-8 -*-
"""C19 지킬 것: 기존 테스트·골든·공통 계산을 고치지 않는다 (git으로 확인)."""
import shutil
import subprocess

import pytest

import harness as h

pytestmark = pytest.mark.skipif(shutil.which("git") is None or not (h.ROOT / ".git").exists(), reason="git 없음")


def git(*args):
    return subprocess.run(["git", *args], cwd=h.ROOT, capture_output=True, text=True, encoding="utf-8")


def test_existing_tests_unchanged():
    """기존 테스트가 실제 발행 중인 브랜치(stage03-cluster)와 같다. 새 테스트 추가는 괜찮다."""
    if git("rev-parse", "--verify", "--quiet", "stage03-cluster").returncode != 0:
        pytest.skip("stage03-cluster 브랜치 없음")
    p = git("diff", "--name-only", "--diff-filter=DMR", "stage03-cluster", "--",
            ":(glob)stages/*/tests/**", "tests/test_common.py", "tests/test_llm.py")
    assert p.returncode == 0, p.stderr
    assert p.stdout.strip() == "", f"기존 테스트가 바뀜:\n{p.stdout}"


def test_golden_and_harness_unchanged():
    """골든·입력 픽스처·공통 계산(harness.py)이 BASELINE 커밋과 같다 (작업 중 수정분 포함)."""
    base = (h.FIX / "BASELINE").read_text(encoding="utf-8").split()[0]
    p = git("diff", "--name-only", base, "--", "tests/fixtures/refactor", "tests/refactor/harness.py")
    assert p.returncode == 0, p.stderr
    changed = [x for x in p.stdout.splitlines() if x.strip() and not x.endswith("BASELINE")]
    assert not changed, f"골든·비교 계산이 바뀜:\n" + "\n".join(changed)
