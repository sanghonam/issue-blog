# -*- coding: utf-8 -*-
"""Stage 06 Step 1 테스트: 공식 계정 목록·이미지 이력(JSONL)."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage06_images.store import ImageStore, file_sha256, load_accounts  # noqa: E402

YAML = """
accounts:
  - name: 이효리
    type: person
    instagram: ["@HyoLee_Official"]
  - name: 저스트 메이크업
    type: program
    aliases: ["저스트메이크업"]
    instagram: ["coupangplay"]
    site: ["https://www.coupangplay.com/"]
  - type: person            # 이름 없음 → 무시
"""


def test_accounts_lookup(tmp_path):
    p = tmp_path / "acc.yaml"
    p.write_text(YAML, encoding="utf-8")
    acc = load_accounts(p)
    assert len(acc.items) == 2
    assert acc.is_official("instagram", "hyolee_official/") and acc.owner("instagram", "@COUPANGPLAY") == "저스트 메이크업"
    assert not acc.is_official("instagram", "hyolee_fan") and not acc.is_official("x", "coupangplay")
    assert acc.owner("site", "https://www.coupangplay.com/titles/123") == "저스트 메이크업"
    assert acc.get("저스트메이크업")["type"] == "program" and acc.get("이 효리")["name"] == "이효리"
    assert load_accounts(tmp_path / "none.yaml").items == []


def test_repo_accounts_file_loads():
    acc = load_accounts()  # 저장소의 실제 파일이 문법 오류 없이 읽힌다
    assert all(a["name"] and a["type"] in ("person", "group", "program", "agency") for a in acc.items)


def _img(tmp_path, name, data):
    f = tmp_path / name
    f.write_bytes(data)
    return str(f)


def test_add_candidate_dedup_and_persist(tmp_path):
    store = ImageStore(tmp_path / "images")
    f1 = _img(tmp_path, "a.jpg", b"AAA")
    row, new = store.add_candidate({"file": f1, "platform": "instagram", "handle": "h", "official": True,
                                    "subjects": ["이효리"], "credit": "사진=@h (인스타그램)"})
    assert new and row["sha256"] == file_sha256(f1) and row["status"] == "candidate"
    same = _img(tmp_path, "copy.jpg", b"AAA")
    _, new2 = store.add_candidate({"file": same})
    assert not new2 and len(store.images) == 1
    reloaded = ImageStore(tmp_path / "images")
    assert list(reloaded.images) == [row["sha256"]] and reloaded.images[row["sha256"]]["credit"] == "사진=@h (인스타그램)"
    with pytest.raises(ValueError):
        store.add_candidate({})


def test_approved_for_and_use_rules(tmp_path):
    store = ImageStore(tmp_path / "images")
    a, _ = store.add_candidate({"sha256": "a", "subjects": ["이효리"]}, now=datetime(2026, 12, 1))
    b, _ = store.add_candidate({"sha256": "b", "subjects": ["이효리"]}, now=datetime(2026, 12, 20))
    c, _ = store.add_candidate({"sha256": "c", "program": "저스트 메이크업"})
    store.add_candidate({"sha256": "d", "subjects": ["이효리"]})  # 후보 상태 → 제외
    for s in "abc":
        store.set_status(s, "approved")
    assert [r["sha256"] for r in store.approved_for("이효리")] == ["b", "a"]  # 최근 것 먼저
    assert [r["sha256"] for r in store.approved_for("저스트메이크업")] == ["c"]

    assert store.record_use("b", date="2026-12-29", issue_id="i04", slot=0, crop="1:1")
    assert not store.record_use("b", date="2026-12-29", issue_id="i04", slot=3)  # 같은 글 중복 금지
    assert store.record_use("b", date="2026-12-30", issue_id="i01", slot=0)      # 다른 글은 가능
    assert [r["sha256"] for r in store.approved_for("이효리")] == ["a", "b"]  # 덜 쓴 것 먼저
    assert ImageStore(tmp_path / "images").used_in("2026-12-29", "i04") == {"b"}
    with pytest.raises(ValueError):
        store.set_status("a", "maybe")
    with pytest.raises(KeyError):
        store.record_use("zzz", date="d", issue_id="i", slot=0)


def test_index_save_retries_when_file_is_briefly_locked(tmp_path, monkeypatch):
    """목록 파일이 잠깐 잠겨 있어도(원드라이브·백신) 다시 시도해서 저장한다."""
    from pathlib import Path
    from stages.stage06_images import store as st

    monkeypatch.setattr(st.time, "sleep", lambda s: None)
    real, calls = Path.replace, []

    def flaky(self, target):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(5, "액세스가 거부되었습니다")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    s = st.ImageStore(tmp_path)
    s.add_candidate({"sha256": "a" * 64, "file": "x.jpg"})
    assert len(calls) == 3
    assert st.ImageStore(tmp_path).images["a" * 64]["file"] == "x.jpg"


def test_index_save_gives_up_after_all_tries(tmp_path, monkeypatch):
    """계속 잠겨 있으면 정해진 횟수 뒤에는 오류를 그대로 낸다."""
    import pytest
    from pathlib import Path
    from stages.stage06_images import store as st

    monkeypatch.setattr(st.time, "sleep", lambda s: None)
    calls = []

    def locked(self, target):
        calls.append(1)
        raise PermissionError(5, "액세스가 거부되었습니다")

    monkeypatch.setattr(Path, "replace", locked)
    with pytest.raises(PermissionError):
        st.ImageStore(tmp_path).add_candidate({"sha256": "b" * 64, "file": "y.jpg"})
    assert len(calls) == st.REPLACE_TRIES
