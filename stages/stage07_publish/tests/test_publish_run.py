from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage07_publish import run  # noqa: E402


def test_build_actions_order(tmp_path):
    img = tmp_path / "a.jpg"
    img.write_bytes(b"x")
    draft = {"title": "제목", "blocks": [
        {"type": "image_slot", "file": str(img), "credit": "사진=TV리포트", "main": True},
        {"type": "quote", "text": "인용"},
        {"type": "paragraph", "lines": ["첫 줄", "", "둘째 줄"]},
        {"type": "paragraph", "lines": ["다음 문단"]},
        {"type": "image_slot", "file": str(tmp_path / "없음.jpg"), "credit": "사진=X"},
        {"type": "sources", "items": [{"text": "기사", "url": "https://n.news.naver.com/a"}]},
    ]}
    acts = run.build_actions(draft)
    assert [a["op"] for a in acts] == ["title", "image", "quote", "text"]  # 출처 링크는 넣지 않음
    assert acts[1]["caption"] == "" and "\\" not in acts[1]["file"]  # 사진 출처 설명은 넣지 않음
    assert acts[3]["lines"] == [[["첫 줄", False]], [["둘째 줄", False]], [], [["다음 문단", False]]]  # 빈 줄 정리, 문단 사이 빈 줄 하나


def test_heading_and_highlight_once():
    draft = {"title": "t", "highlights": ["손톱", "없는 구절"], "blocks": [
        {"type": "heading", "text": "눈물의 이유"},
        {"type": "paragraph", "lines": ["지금도 손톱이 없다고", "손톱 이야기"]},
    ]}
    acts = run.build_actions(draft)
    assert acts[1] == {"op": "heading", "text": "눈물의 이유", "blank_after": False}
    assert acts[2]["lines"][0] == [["지금도 ", False], ["손톱", True], ["이 없다고", False]]
    assert acts[2]["lines"][1] == [["손톱 이야기", False]]  # 같은 구절은 한 번만


def test_runner_has_job(tmp_path):
    p = tmp_path / "r.mjs"
    run.write_runner({"space": "s", "actions": [{"op": "title", "text": "한글"}]}, p)
    s = p.read_text(encoding="utf-8")
    assert s.startswith("globalThis.JOB = {") and "한글" in s and "publish_naver.mjs" in s


def test_quotes_not_highlighted_bold_and_highlight_phrases():
    # 2026-12-30: 따옴표 발언을 통째로 칠하지 않는다. 형광펜 구절(True)·굵게 구절("b")만, 글 전체에서 한 번씩
    got = run.mark_lines(['이효리는 "예전에 큰', '사고가 있었다"고 했습니다', "시청률 12.3% 기록"],
                         ["사고가 있었다"], set(), ["12.3%", "큰"])
    assert got[0] == [['이효리는 "예전에 ', False], ["큰", "b"]]
    assert got[1] == [["사고가 있었다", True], ['"고 했습니다', False]]
    assert got[2] == [["시청률 ", False], ["12.3%", "b"], [" 기록", False]]
    # 형광펜과 겹치는 굵게 구절은 건너뜀
    got = run.mark_lines(["대상 수상 소감"], ["대상 수상"], set(), ["수상"])
    assert got[0] == [["대상 수상", True], [" 소감", False]]


def test_chunks_break_at_sentence_end():
    lines = ["결승에 오른 두 사람은", "모두 실력파였습니다", "그런데 이효리의 눈에", "눈물이 맺혔습니다", "왜였을까요"]
    assert run.chunk_lines(lines) == [lines[:2], lines[2:]]  # 한 줄 꼬리는 앞 묶음에 붙음
    draft = {"title": "t", "blocks": [{"type": "heading", "text": "소제목"}, {"type": "paragraph", "lines": lines}]}
    acts = run.build_actions(draft)
    assert [len(x) for x in acts[2]["lines"]] == [1, 1, 0, 1, 1, 1]


def test_sticker_never_added_2026_12_30():
    acts = run.build_actions({"title": "t", "blocks": [{"type": "sticker", "mood": "감동"}, {"type": "sticker", "mood": "무거움"}]})
    assert [a for a in acts if a["op"] == "sticker"] == []


def test_pick_pairs_one_per_account_different_issues():
    accs = [{"name": "a", "posts_per_day": 7}, {"name": "b", "posts_per_day": 7}, {"name": "c", "posts_per_day": 1}]
    logs = {"a": {"posts": {"i01": {"status": "published", "tags": ["이효리", "저스트메이크업2"]},
                            "i02": {"status": "error", "tags": ["송혜교", "수지"]}}},
            "c": {"posts": {"i09": {"status": "scheduled", "label": "나는솔로 : 옥순 편"}}}}
    D = lambda i, tags=(), label=None: {"id": i, "tags": list(tags), "label": label}
    drafts = [D("i01", ["이효리", "저스트메이크업2", "쿠팡플레이"]), D("i02", ["송혜교", "수지"]),
              D("i03", ["옥순"], "나는솔로 : 옥순 편"), D("i04", ["공효진", "케빈오"]), D("i05", ["공효진", "케빈오", "결혼"])]
    # 번호가 달라도 내용이 같으면 건너뜀(i01 이효리, i03 옥순), 실패한 i02는 다시 후보, 이번 실행 안의 같은 이슈(i05)도 한 번만
    assert run.pick_pairs(drafts, accs, logs, 2) == [("a", "i02"), ("b", "i04")]
    assert run.pick_pairs(drafts, accs, logs, 5) == [("a", "i02"), ("b", "i04")]  # c는 하루 한도
    assert run.pick_pairs(drafts[:1], accs, logs, 2) == []


def test_pick_pairs_extra_goes_to_random_account():
    import random
    accs = [{"name": "a", "posts_per_day": 7}, {"name": "b", "posts_per_day": 7}]
    D = lambda i, t: {"id": i, "tags": t, "label": None}
    drafts = [D("i01", ["최준희"]), D("i02", ["임옥서"]), D("i03", ["유재석"])]
    got = run.pick_pairs(drafts, accs, {}, 2, extra=True, rng=random.Random(0))
    assert got[:2] == [("a", "i01"), ("b", "i02")] and got[2][1] == "i03" and got[2][0] in ("a", "b")
    assert run.pick_pairs(drafts[:2], accs, {}, 2, extra=True) == [("a", "i01"), ("b", "i02")]  # 2편뿐이면 1편씩


def test_same_issue_ignores_shared_event_tags():
    # 2026-12-30: 같은 시상식 다른 주인공을 같은 이슈로 봐서 회차가 통째로 비었던 일
    hyunmoo = {"tags": ["전현무", "기안84", "MBC방송연예대상", "올해의예능인상"], "label": "2026 MBC 방송연예대상 : 전현무 편"}
    yeonkyung = {"tags": ["김연경", "신인감독김연경2", "MBC방송연예대상", "기안84", "전현무"], "label": "2026 MBC 방송연예대상 : 김연경 편"}
    hyunmoo2 = {"tags": ["전현무", "MBC방송연예대상", "장도연"], "label": "다른 머리말"}
    assert not run.same_issue(yeonkyung, hyunmoo)
    assert run.same_issue(hyunmoo2, hyunmoo)  # 주인공이 같으면 같은 이슈
    assert not run.same_issue({"tags": []}, {"tags": []})


def test_same_draft_by_title_not_number():
    assert run.same_draft({"title": "김민경 근황"}, {"title": "김민경 근황"})
    assert not run.same_draft({"title": "전현무 사과"}, {"title": "이민정 도쿄여행"})  # 같은 i02라도 다른 글
    assert not run.same_draft({"title": None}, {"title": None})


def test_ensure_square_main_crops_only_non_square(tmp_path):
    from PIL import Image

    from stages.stage07_publish.run import ensure_square_main

    tall = tmp_path / "tall.jpg"
    Image.new("RGB", (768, 883), "white").save(tall)
    square = tmp_path / "sq.jpg"
    Image.new("RGB", (886, 886), "white").save(square)
    acts = [{"op": "title", "text": "t"}, {"op": "image", "file": str(tall)}, {"op": "image", "file": str(square)}]
    fixed = ensure_square_main(acts, tmp_path / "out", "test1_i01")
    assert fixed and fixed["size"] == [768, 883]
    with Image.open(acts[1]["file"]) as im:
        assert im.size == (768, 768)
    assert acts[2]["file"] == str(square)  # 대표(첫 사진)만 바꾼다
    acts2 = [{"op": "image", "file": str(square)}]
    assert ensure_square_main(acts2, tmp_path / "out", "x") is None and acts2[0]["file"] == str(square)


def test_write_log_replaces_lone_surrogate(tmp_path):
    p = tmp_path / "test1.json"
    p.write_text('[{"old": 1}]', encoding="utf-8")
    run.write_log(p, [{"boldBody": ["반쪽 이모지 \ud83d"]}])
    assert "반쪽 이모지 ?" in p.read_text(encoding="utf-8") and not (tmp_path / "test1.json.tmp").exists()


def test_markdown_marks_never_typed():
    draft = {"title": "t", "bolds": ["18년 만"], "blocks": [{"type": "paragraph", "lines": ["강호동 이후 **18년 만**이라네요", "==형광=="]}]}
    acts = run.build_actions(draft)
    typed = "".join(t for a in acts if a["op"] == "text" for ln in a["lines"] for t, _ in ln)
    assert "**" not in typed and "==" not in typed and "18년 만" in typed


def test_load_drafts_skips_fact_f(tmp_path):
    """사실·발언 F가 남은 초안은 발행하지 않고, 길이·태그 F는 발행한다 (2026-12-30)."""
    import json as _json
    from stages.stage07_publish.run import load_drafts
    def put(name, items):
        (tmp_path / name).write_text(_json.dumps({"tags": ["가"], "label": "x", "review": {"grade": "F", "items": items}},
                                                 ensure_ascii=False), encoding="utf-8")
    put("01_i01.json", [{"id": "B-14", "grade": "F", "reason": "원문과 충돌"}])
    put("02_i02.json", [{"id": "B-2", "grade": "F", "reason": "724자"}, {"id": "B-14", "grade": "W", "reason": "x"}])
    put("03_i03.json", [])
    skipped = []
    got = load_drafts(tmp_path, skipped)
    assert [d["id"] for d in got] == ["i02", "i03"]
    assert skipped and skipped[0]["id"] == "i01" and "B-14" in skipped[0]["reason"]


def test_photo_gaps_blank_line_around_photos():
    """사진 바로 앞 글 끝·바로 뒤 글 처음에 빈 줄 하나. 이미 빈 줄이면 더 넣지 않는다 (2027-01-01)."""
    t = lambda *ls: {"op": "text", "lines": [[[x, False]] if x else [] for x in ls]}
    acts = [{"op": "title", "text": "제목"}, t("a", "b"), {"op": "image", "file": "1.jpg"},
            t("c"), {"op": "image", "file": "2.jpg"}, {"op": "image", "file": "3.jpg"},
            t("", "d", ""), {"op": "image", "file": "4.jpg"}, {"op": "heading", "text": "소제목"}, t("e")]
    got = run.photo_gaps(acts)
    lines = [[ (ln[0][0] if ln else "") for ln in a["lines"]] for a in got if a["op"] == "text"]
    assert lines == [["a", "b", ""], ["", "c", ""], ["", "d", ""], ["e"]]


def test_absolute_files_makes_photo_paths_absolute(tmp_path, monkeypatch):
    """상대 경로 사진도 절대 경로로 넘긴다 (ego-browser는 다른 폴더에서 돈다, 2027-01-01)."""
    monkeypatch.chdir(tmp_path)
    got = run.absolute_files([{"op": "image", "file": "a/b.jpg"}, {"op": "text", "lines": []}])
    assert Path(got[0]["file"]).is_absolute() and got[0]["file"].endswith("a/b.jpg")


def test_relative_out_dir_becomes_absolute(tmp_path, monkeypatch, capsys):
    """--out-dir·--drafts-dir를 상대 경로로 줘도 절대 경로로 바꿔 쓴다."""
    import json
    monkeypatch.chdir(tmp_path)
    d = tmp_path / "rel" / "drafts"
    d.mkdir(parents=True)
    (d / "01_i01.json").write_text(json.dumps({"title": "t", "blocks": [{"type": "image_slot", "file": "x.jpg"}]}), encoding="utf-8")
    (tmp_path / "x.jpg").write_bytes(b"1")
    assert run.main(["--date", "2027-01-01", "--only", "i01", "--dry-run", "--drafts-dir", "rel/drafts", "--out-dir", "rel"]) == 0
    acts = json.loads(capsys.readouterr().out)
    assert acts[1]["op"] == "image" and Path(acts[1]["file"]).is_absolute()


def test_heading_style_fills_only_unstyled_headings():
    """설정한 소제목 모양은 모양이 없는 소제목에만 붙는다 (패션 초안이 가져온 모양은 그대로)."""
    from stages.stage07_publish.run import heading_style
    acts = [{"op": "title", "text": "t"}, {"op": "heading", "text": "a", "blank_after": False},
            {"op": "heading", "text": "b", "blank_after": False, "style": "other"}, {"op": "text", "lines": [[["x", False]]]}]
    out = heading_style(acts, "quote_line")
    assert out[1]["style"] == "quote_line" and out[2]["style"] == "other" and "style" not in out[3]


def test_heading_style_empty_keeps_bold_line():
    """설정이 비어 있으면 예전처럼 굵은 한 줄(모양 없음)."""
    from stages.stage07_publish.run import heading_style
    acts = [{"op": "heading", "text": "a", "blank_after": False}]
    assert heading_style(acts, None) == [{"op": "heading", "text": "a", "blank_after": False}]


def test_same_issue_label_head_with_swapped_tags():
    # 01-01 01:50·04:29 회차에 두 번 나간 하니·김준수 글
    a = {"tags": ["하니", "김준수", "사랑이온다"], "label": "김준수·하니, 결별 10년 만의 동반 참석"}
    b = {"tags": ["김준수", "하니", "KBS연기대상"], "label": "김준수·하니, KBS 연기대상 동반 참석"}
    assert run.same_issue(a, b)
    # 같은 시상식의 다른 주인공 글은 여전히 다른 이슈 (쉼표 없는 머리말은 통째로만 비교)
    c = {"tags": ["유재석", "김연경"], "label": "2026 MBC 방송연예대상 : 유재석·김연경·기안84 편"}
    d = {"tags": ["김연경", "유재석"], "label": "2026 MBC 방송연예대상 : 김연경 대상 편"}
    assert not run.same_issue(c, d)
