# -*- coding: utf-8 -*-
"""Stage 07 publish 실행 진입점 — 초안 1편을 네이버 글쓰기에 한 글자씩 입력.

사용법:
    python stages/stage07_publish/run.py --date 2026-12-29 --only i04 --account main            # 설정 mode대로 발행
    python stages/stage07_publish/run.py --date 2026-12-29 --only i04 --account main --mode save  # 임시저장만(시험)
    python stages/stage07_publish/run.py --date 2026-12-29 --only i04 --account main --dry-run  # 입력 순서만 출력

흐름: drafts/{NN}_{id}.json → 입력 순서(actions) → ego/publish_naver.mjs(ego-browser) → publish/{account}.json 기록
- 계정: publish_accounts.yaml (커밋 안 함). 계정 하나 = ego lite 프로필 하나
- 같은 계정에 이미 저장·예약·발행된 이슈는 다시 하지 않음 (--force로 무시)
- 발행 방식: settings.yaml settings.publish.mode (now 즉시 / schedule 예약 / save 임시저장). --mode로 이번만 바꿈

종료 코드: 0 = 저장·예약·발행됨, 1 = 로그인 필요, 2 = 입력 없음·설정 오류·실패
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST, load_config, resolve_date  # noqa: E402
from stages.stage05_render.checks import sentences  # noqa: E402
from stages.stage07_publish.related import TITLE as RELATED_TITLE, fetch_rss, log_posts, pick_related  # noqa: E402
from stages.stage07_publish.accounts import AccountError, load_accounts  # noqa: E402
from stages.stage07_publish.schedule import MODES, ScheduleError, settings as publish_settings  # noqa: E402

PUBLISH_JS = ROOT / "ego" / "publish_naver.mjs"
DONE = {"saved", "scheduled", "published"}
# 고치기를 다 해도 이 검수 항목이 F로 남은 초안은 발행하지 않는다 (2026-12-30. 근거: 12-29·30 초안 20편 중
# 최종 F는 길이 B-2 12·태그 B-10 2·사실 B-14 3 — 길이·태그는 신뢰와 무관해 그대로 두고, 사실·발언 쪽만 막는다)
BLOCK_F = {"B-1", "B-14", "B-15", "B-16"}  # 지어낸 발언 · 사실 · 한쪽 주장 · 판단·추측


def blocked_reason(draft: dict[str, Any]) -> str:
    """발행하면 안 되는 초안이면 이유, 아니면 빈 문자열."""
    review = draft.get("review") or {}
    bad = [i for i in review.get("items") or [] if i.get("grade") == "F" and i.get("id") in BLOCK_F]
    return ", ".join(f"{i['id']} {str(i.get('reason') or '')[:60]}" for i in bad)


def load_drafts(drafts_dir: Path, skipped: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
    """drafts/{NN}_{id}.json → [{id, tags, label}] (파일 번호 순). 사실·발언 F가 남은 초안은 빼고 skipped에 적는다."""
    out = []
    for f in sorted(drafts_dir.glob("*_*.json")):
        if m := re.fullmatch(r"\d+_(\w+)", f.stem):
            d = json.loads(f.read_text(encoding="utf-8"))
            if why := blocked_reason(d):
                print(f"[stage07] {m.group(1)} 발행 안 함 (검수 F): {why}", file=sys.stderr)
                if skipped is not None:
                    skipped.append({"id": m.group(1), "reason": why})
                continue
            out.append({"id": m.group(1), "tags": d.get("tags") or [], "label": d.get("label")})
    return out


CHUNK_MIN_LINES = 2  # 이 줄 수 이상 쌓이고 문장이 끝나면 빈 줄 (2026-12-29 사용자: 다닥다닥 붙어 안 읽힘)


def chunk_lines(lines: list[str]) -> list[list[str]]:
    """문단 줄 → 읽기 단위 묶음. 문장이 끝나는 곳에서, 묶음이 2줄 이상이면 끊는다."""
    out: list[list[str]] = []
    cur: list[str] = []
    for sent in sentences(lines):
        cur.extend(sent)
        if len(cur) >= CHUNK_MIN_LINES:
            out.append(cur)
            cur = []
    if cur:
        if out and len(cur) == 1 and len(out[-1]) < 4:
            out[-1].extend(cur)  # 한 줄짜리 꼬리는 앞 묶음에 붙임
        else:
            out.append(cur)
    return out


def _segments(line: str, mask: list[bool]) -> list[list[Any]]:
    segs: list[list[Any]] = []
    for ch, m in zip(line, mask):
        if segs and segs[-1][1] == m:
            segs[-1][0] += ch
        else:
            segs.append([ch, m])
    # 칠한 구간 앞뒤 띄어쓰기는 칠하지 않음
    out: list[list[Any]] = []
    for t, m in segs:
        if m and t.strip() != t:
            lead, core = t[: len(t) - len(t.lstrip())], t.strip()
            trail = t[len(lead) + len(core):]
            out += [x for x in ([lead, False], [core, True], [trail, False]) if x[0]]
        else:
            out.append([t, m])
    merged: list[list[Any]] = []
    for t, m in out:
        if merged and merged[-1][1] == m:
            merged[-1][0] += t
        else:
            merged.append([t, m])
    return merged


BOLD = "b"  # 구간 표시: False(그냥) · True(형광펜) · "b"(굵게)


_MD_MARK = re.compile(r"\*\*|==|__")


def write_log(path: Path, data: Any) -> None:
    """발행 기록 쓰기. 반쪽 이모지(짝 없는 서로게이트)는 '?'로 바꾸고, 임시 파일에 쓴 뒤 바꿔 끼워
    쓰다 실패해도 기존 기록이 빈 파일로 남지 않게 한다 (2026-12-30 임시저장 시험에서 기록이 지워짐)."""
    raw = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8", "replace")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(raw)
    tmp.replace(path)


def mark_lines(lines: list[str], phrases: list[str], used: set[str], bolds: list[str] = ()) -> list[list[list[Any]]]:
    """문단 줄마다 [[글자, 표시], ...]. 표시는 False · True(형광펜) · "b"(굵게).
    형광펜·굵게 구절은 글 전체에서 처음 한 번만. 따옴표 발언 칠하기는 뺌 (2026-12-30, 다른 연예 글은 숫자·사실을 굵게)."""
    out = []
    for line in lines:
        mask: list[Any] = [False] * len(line)
        for phrase_list, mark in ((phrases, True), (bolds, BOLD)):
            for h in phrase_list:
                key = (mark, h)
                if key in used or h not in line:
                    continue
                i = line.index(h)
                if any(mask[i:i + len(h)]):
                    continue  # 이미 표시한 곳과 겹치면 건너뜀
                mask[i:i + len(h)] = [mark] * len(h)
                used.add(key)
        out.append(_segments(line, mask))
    return out


def build_actions(draft: dict[str, Any]) -> list[dict[str, Any]]:
    """초안 → 글쓰기 입력 순서.
    - text의 lines는 줄마다 [[글자, 표시], ...] (표시: False · True 형광펜 · "b" 굵게, 빈 줄은 [])
    - 문단 안은 읽기 단위(문장 끝, 2줄 이상)마다 빈 줄, 문단 사이도 빈 줄
    - 소제목 앞은 빈 줄(앞이 사진이면 없음), 뒤는 바로 본문. 마무리 앞 구분선 1개
    - 맨 끝 출처 링크와 사진 출처 설명은 넣지 않음(2026-12-29 사용자 결정)"""
    acts: list[dict[str, Any]] = [{"op": "title", "text": draft["title"]}]
    phrases = [h for h in draft.get("highlights") or [] if isinstance(h, str) and h.strip()]
    bolds = [h for h in draft.get("bolds") or [] if isinstance(h, str) and h.strip()]
    used: set[str] = set()
    for b in draft.get("blocks") or []:
        t = b.get("type")
        if t == "heading":
            if str(b.get("text") or "").strip():
                if acts[-1]["op"] == "text" and acts[-1]["lines"] and acts[-1]["lines"][-1] != []:
                    acts[-1]["lines"].append([])
                act = {"op": "heading", "text": _MD_MARK.sub("", b["text"]).strip(), "blank_after": False}
                if b.get("style"):
                    act["style"] = b["style"]  # 패션: quote_line = 인용구(버티컬 라인)로 넣음. 연예 초안에는 없어서 뒤에서 heading_style이 붙임
                acts.append(act)
                # 소제목 뒤 빈 줄 없이 본문 바로 시작 (2026-12-30 사용자. 근거: 다른 블로그 소제목 69%가 뒤 빈 줄 없음)
            continue
        if t == "paragraph":
            lines = [ln for ln in (b.get("lines") or []) if str(ln).strip()]
            if not lines:
                continue
            if b.get("role") == "outro":
                acts.append({"op": "divider"})  # 마무리 앞 구분선 1개 (본문 규칙 §5)
            lines = [_MD_MARK.sub("", ln) for ln in lines]  # 마지막 안전장치: 별표·== 표시가 글자로 들어가지 않게
            marked = mark_lines(lines, phrases, used, bolds)
            segs: list[Any] = []
            k = 0
            for chunk in chunk_lines(lines):
                if segs:
                    segs.append([])
                segs.extend(marked[k:k + len(chunk)])
                k += len(chunk)
            if acts[-1]["op"] == "text":
                acts[-1]["lines"].append([])
                acts[-1]["lines"].extend(segs)
            else:
                acts.append({"op": "text", "lines": segs})
        elif t == "image_slot":
            if b.get("file") and Path(b["file"]).is_file():
                # 사진 출처 설명은 넣지 않는다 (2026-12-29 사용자 결정). 출처는 초안 파일·이미지 이력에만 남음
                acts.append({"op": "image", "file": str(b["file"]).replace("\\", "/"), "caption": ""})
        elif t == "quote":
            if str(b.get("text") or "").strip():
                acts.append({"op": "quote", "text": b["text"].strip()})
        # sticker 블록은 넣지 않음 (2026-12-30 사용자: 스티커 빼기. 예전 초안에 있어도 건너뜀)
        # sources(참고 기사·블로그 링크)는 글에 넣지 않는다 (2026-12-29 사용자 결정). 초안 파일에는 기록으로 남음
        # 사진 출처는 사진 설명 칸에 따로 들어감
    return acts


def photo_gaps(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """사진 바로 앞 글 끝과 사진 바로 뒤 글 처음에 빈 줄을 하나씩 넣는다 (연예·패션 같이).

    2027-01-01 사용자 "둘다 넣어". 근거: 본문 100줄당 사진 위아래 빈 줄이 홈판에 뜬 연예 글 22개·
    검색 1~3위 연예 글 18개·홈판에 뜬 패션 글 31개인데, 우리 글은 연예 3개·패션 2개였다
    (문단 사이 빈 줄은 비슷). build_actions 결과(골든)는 그대로 두고 그 뒤에 덧붙인다."""
    for i, a in enumerate(actions):
        if a.get("op") != "text" or not a.get("lines"):
            continue
        if i + 1 < len(actions) and actions[i + 1].get("op") == "image" and a["lines"][-1] != []:
            a["lines"].append([])
        if i > 0 and actions[i - 1].get("op") == "image" and a["lines"][0] != []:
            a["lines"].insert(0, [])
    return actions


HEADING_STYLE = "quote_line"  # 소제목 기본 모양 = 인용구 버티컬 라인(왼쪽 세로 막대). 2027-01-01 사용자: 연예도 패션처럼


def heading_style(actions: list[dict[str, Any]], style: str | None) -> list[dict[str, Any]]:
    """모양이 안 정해진 소제목에 기본 모양(HEADING_STYLE, settings.publish.heading_style로 바꿈)을 붙인다.

    2027-01-01 사용자 "이슈도 패션처럼 소제목 왼쪽에 바": 연예 글 소제목도 인용구 버티컬 라인(quote_line)으로.
    패션 초안은 이미 style을 갖고 와서 그대로 둔다. style이 비면 예전처럼 굵은 19 한 줄.
    build_actions 결과(골든)는 그대로 두고 그 뒤에 덧붙인다."""
    if style:
        for a in actions:
            if a.get("op") == "heading" and not a.get("style"):
                a["style"] = style
    return actions


def absolute_files(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """사진 파일 경로를 절대 경로로 (초안에 상대 경로가 있어도 ego-browser가 찾게)."""
    for a in actions:
        if a.get("op") == "image" and a.get("file"):
            a["file"] = Path(a["file"]).resolve().as_posix()
    return actions


SQUARE_TOLERANCE = 0.02  # 가로세로 차이 2% 이내면 1:1로 본다


def ensure_square_main(actions: list[dict[str, Any]], work_dir: Path, stem: str) -> dict[str, Any] | None:
    """첫 사진(대표)이 1:1이 아니면 1:1로 잘라 바꾼다 (2026-12-30, 홈판 분석 제안 11).

    홈판은 썸네일을 1:1로 자르므로 대표가 정사각형이 아니면 네이버가 임의로 자른다. Stage 6의 1:1 자르기
    결과가 없을 때(옛 사진 파일·자르기 실패) 원본이 그대로 나가던 빈틈을 막는다. 가로는 가운데, 세로는 위쪽
    1/4 지점 기준(얼굴이 보통 위에 있음)으로 자른다. 바꿨으면 {from, to, size}를, 이미 1:1이거나 사진이 없으면 None."""
    from PIL import Image

    img = next((a for a in actions if a.get("op") == "image"), None)
    if not img or not Path(img["file"]).is_file():
        return None
    with Image.open(img["file"]) as im:
        w, h = im.size
        if abs(w - h) <= SQUARE_TOLERANCE * max(w, h):
            return None
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 4
        work_dir.mkdir(parents=True, exist_ok=True)
        out = work_dir / f"{stem}_main_square.jpg"
        im.convert("RGB").crop((left, top, left + side, top + side)).save(out, "JPEG", quality=92)
    before = img["file"]
    img["file"] = str(out).replace("\\", "/")
    return {"from": before, "to": img["file"], "size": [w, h]}


def find_draft(drafts_dir: Path, issue_id: str) -> Path | None:
    hits = sorted(drafts_dir.glob(f"*_{issue_id}.json"))
    return hits[0] if hits else None


def load_log(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"posts": {}}


def same_draft(log_entry: dict[str, Any], draft: dict[str, Any]) -> bool:
    """발행 기록의 글과 이 초안이 같은 글인지 (제목으로). 번호는 회차마다 새로 매겨져 믿을 수 없음."""
    return bool(draft.get("title")) and log_entry.get("title") == draft.get("title")


def _norm(t: Any) -> str:
    return str(t).replace(" ", "").lower()


def _label_head(e: dict[str, Any]) -> str:
    """머리말의 첫 쉼표 앞. 쉼표가 없으면 빈 문자열 (머리말 전체 비교는 위에서 따로 함)."""
    label = e.get("label") or ""
    return _norm(label.split(",")[0]) if "," in label else ""


def same_issue(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """실행마다 이슈 번호가 새로 매겨지므로 내용으로 비교: 머리말이 같거나, 주인공(첫 태그)이 같으면 같은 이슈.
    예전엔 '태그 2개 이상 겹침'이었는데, 같은 시상식(MBC방송연예대상)에 서로 이름이 나오는 다른 주인공 글
    (김연경 대상 ↔ 전현무 사과)을 같은 이슈로 봐서 02:50 회차가 아무것도 발행하지 않았다 (2026-12-30)."""
    if a.get("label") and a.get("label") == b.get("label"):
        return True
    # 머리말 쉼표 앞(주인공 부분)이 같아도 같은 이슈: "김준수·하니, 결별 10년 만의 동반 참석" ↔ "김준수·하니, KBS 연기대상
    # 동반 참석"은 태그 순서가 [하니, 김준수] ↔ [김준수, 하니]로 뒤바뀌어 01-01 01:50·04:29 회차에 두 번 발행됐다.
    ha, hb = _label_head(a), _label_head(b)
    if ha and ha == hb:
        return True
    ta, tb = a.get("tags") or [], b.get("tags") or []
    return bool(ta and tb) and _norm(ta[0]) == _norm(tb[0])


def pick_pairs(drafts: list[dict[str, Any]], accounts: list[dict[str, Any]], logs: dict[str, dict[str, Any]],
               n: int, extra: bool = False, rng: Any = None,
               history: list[dict[str, Any]] | None = None) -> list[tuple[str, str]]:
    """한 번 돌기: 계정마다 1편씩, 서로 다른 이슈, 최대 n편. 반환 [(계정, 이슈 id)].
    drafts: [{id, tags, label}] 좋은 순서(초안 파일 번호 순). 오늘 어느 계정이든 이미 쓴 이슈(내용이 같은 것 포함)는 건너뛰고,
    하루 편수를 채운 계정도 건너뛴다 (2026-12-29 사용자 결정: 계정마다 다른 주제).
    extra: 계정마다 1편씩 배정하고도 쓸 만한 글이 남으면, 남은 글을 무작위 계정에 더 배정
    (2026-12-29 사용자 결정: "이미 작성했으면 임의로 한 군데 배정해서 두 개 발행").
    history: 지난 며칠 동안 쓴 글 (같은 이슈 거르기에만 씀, 하루 편수에는 안 셈)."""
    posted = [e for lg in logs.values() for e in lg.get("posts", {}).values() if e.get("status") in DONE] + list(history or [])
    todo = [d for d in drafts if not any(same_issue(d, e) for e in posted)]
    pairs: list[tuple[str, str]] = []
    for acc in accounts:
        if len(pairs) >= n or not todo:
            break
        done_today = sum(1 for e in logs.get(acc["name"], {}).get("posts", {}).values() if e.get("status") in DONE)
        if done_today >= acc["posts_per_day"]:
            continue
        d = todo.pop(0)
        pairs.append((acc["name"], d["id"]))
        todo = [x for x in todo if not same_issue(x, d)]  # 이번 실행 안에서도 같은 이슈 두 번 안 씀
    if extra:
        import random
        rng = rng or random.Random()
        count = {a["name"]: sum(1 for e in logs.get(a["name"], {}).get("posts", {}).values() if e.get("status") in DONE)
                 + sum(1 for x, _ in pairs if x == a["name"]) for a in accounts}
        while todo:
            room = [a for a in accounts if count[a["name"]] < a["posts_per_day"]]
            if not room:
                break
            a = rng.choice(room)
            d = todo.pop(0)
            pairs.append((a["name"], d["id"]))
            count[a["name"]] += 1
            todo = [x for x in todo if not same_issue(x, d)]
    return pairs


def write_runner(job: dict[str, Any], path: Path) -> None:
    js = PUBLISH_JS.as_posix()
    path.write_text(f"globalThis.JOB = {json.dumps(job, ensure_ascii=False)};\nawait import('file:///{js}');\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="stage07_publish", description="초안 1편을 네이버 글쓰기에 입력(임시저장)")
    p.add_argument("--date", default="today")
    p.add_argument("--only", default=None, help="이슈 id (예: i04). --pick이면 생략")
    p.add_argument("--account", default=None, help="publish_accounts.yaml의 계정 별명. --pick이면 생략")
    p.add_argument("--pick", action="store_true", help="한 번 돌기: 계정마다 아직 안 쓴 서로 다른 이슈 1편씩 (posts_per_run편)")
    p.add_argument("--mode", default=None, choices=list(MODES), help="이번만 발행 방식 바꾸기 (기본: settings.publish.mode)")
    p.add_argument("--no-confirm", action="store_true", help="시험용: 발행 창을 채우고 확정은 누르지 않음")
    p.add_argument("--load-draft", default=None, help="시험용: 입력 대신 이 제목 조각의 임시저장 글을 불러와 발행")
    p.add_argument("--drafts-dir", default=None, help="기본: out/<주제>/{date}/drafts")
    p.add_argument("--out-dir", default=None)
    p.add_argument("--accounts", default=None)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--no-related", action="store_true", help="글 끝 '같이 보면 좋은 글'을 넣지 않음")
    p.add_argument("--related-url", action="append", default=None, help="시험용: 같이 보면 좋은 글 주소를 직접 지정 (여러 번)")
    args = p.parse_args(argv)

    config = load_config()
    try:
        pub = publish_settings(config.settings.get("publish"))
    except ScheduleError as e:
        print(f"[stage07] {e}", file=sys.stderr)
        return 2
    mode = args.mode or pub["mode"]
    # 소제목 모양. settings.publish.heading_style로 바꿀 수 있다 (none = 굵은 19 한 줄). 설정에 없으면 HEADING_STYLE
    head_style = (config.settings.get("publish") or {}).get("heading_style", HEADING_STYLE)
    head_style = None if head_style in (None, "", "none") else head_style
    date_iso = resolve_date(args.date).iso_date
    # 절대 경로로 고정: ego-browser nodejs는 다른 폴더에서 돌아서 상대 경로면 파일을 못 찾는다 (2027-01-01 사용자 "절대경로 사용하도록 고정해라")
    out_dir = ((Path(args.out_dir) if args.out_dir else config.out_root) / date_iso).resolve()
    drafts_dir = Path(args.drafts_dir).resolve() if args.drafts_dir else out_dir / "drafts"
    if args.accounts:
        args.accounts = str(Path(args.accounts).resolve())
    pub_dir = out_dir / "publish"

    if args.dry_run and not args.pick:
        draft_path = find_draft(drafts_dir, args.only or "")
        if not draft_path:
            print(f"[stage07] 초안 없음: {drafts_dir}/*_{args.only}.json", file=sys.stderr)
            return 2
        print(json.dumps(absolute_files(photo_gaps(heading_style(build_actions(json.loads(draft_path.read_text(encoding="utf-8"))), head_style))), ensure_ascii=False, indent=1))
        return 0
    try:
        accounts = {a["name"]: a for a in load_accounts(args.accounts, pub)}
    except AccountError as e:
        print(f"[stage07] {e}", file=sys.stderr)
        return 2

    if args.pick:
        drafts = load_drafts(drafts_dir)
        logs = {name: load_log(pub_dir / f"{name}.json") for name in accounts}
        pairs = pick_pairs(drafts, list(accounts.values()), logs, int(pub["posts_per_run"]))
        print(f"[stage07] 한 번 돌기({mode}): " + (", ".join(f"{a}←{i}" for a, i in pairs) or "쓸 이슈 없음"))
        if args.dry_run or not pairs:
            return 0
    else:
        if not (args.only and args.account):
            print("[stage07] --only와 --account를 주거나 --pick을 쓰세요", file=sys.stderr)
            return 2
        pairs = [(args.account, args.only)]

    def one(acc_name: str, issue_id: str) -> int:
        draft_path = find_draft(drafts_dir, issue_id)
        if not draft_path:
            print(f"[stage07] 초안 없음: {drafts_dir}/*_{issue_id}.json", file=sys.stderr)
            return 2
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        actions = absolute_files(photo_gaps(heading_style(build_actions(draft), head_style)))
        if args.dry_run:
            print(json.dumps(actions, ensure_ascii=False, indent=1))
            return 0

        fixed = ensure_square_main(actions, pub_dir / "square", f"{acc_name}_{issue_id}")
        if fixed:
            print(f"[stage07] 대표 사진이 1:1이 아니라({fixed['size'][0]}x{fixed['size'][1]}) 잘라서 씀: {fixed['to']}")

        acc = accounts.get(acc_name)
        if not acc:
            print(f"[stage07] 계정 없음: {acc_name} (있는 계정: {', '.join(accounts)})", file=sys.stderr)
            return 2

        related: list[dict[str, Any]] = []
        if args.related_url:
            related = [{"url": u, "title": u} for u in args.related_url]
            actions.append({"op": "related", "title": RELATED_TITLE, "urls": args.related_url})
        elif not args.no_related and acc.get("blog_id"):  # 글 끝 "같이 보면 좋은 글" 2개 (Step 5, 2026-12-29)
            try:
                related = pick_related(fetch_rss(acc["blog_id"]), log_posts(pub_dir.parent.parent, acc["name"]),
                                       title=draft.get("title") or "", tags=draft.get("tags") or [], mood=draft.get("mood"))
            except Exception as e:  # noqa: BLE001 — RSS를 못 읽으면 넣지 않고 발행은 계속
                print(f"[stage07] 같이 보면 좋은 글 건너뜀: {e}", file=sys.stderr)
            if related:
                actions.append({"op": "related", "title": RELATED_TITLE, "urls": [r["url"] for r in related],
                                "titles": [r["title"] for r in related]})
                print(f"[stage07] 같이 보면 좋은 글: {' / '.join(r['title'] for r in related)}")
            else:
                print("[stage07] 같이 보면 좋은 글: 넣을 글 2개가 없어 건너뜀")

        pub_dir.mkdir(parents=True, exist_ok=True)
        log_path = pub_dir / f"{acc['name']}.json"
        log = load_log(log_path)
        prev = log["posts"].get(issue_id)
        if prev and not same_draft(prev, draft) and not args.force:
            prev = None  # 회차마다 번호가 새로 매겨져 같은 번호도 다른 글 (2026-12-30 04:47 회차가 01:13 글로 착각해 건너뜀)
        if prev and prev.get("status") in DONE and not args.force:
            print(f"[stage07] 이미 {prev['status']}: {acc['name']} {issue_id} — 건너뜀 (--force로 다시)")
            return 0

        ego = shutil.which("ego-browser")
        if not ego:
            print("[stage07] ego-browser 없음", file=sys.stderr)
            return 2
        stamp = datetime.now(KST).strftime("%H%M%S")
        shot_dir = pub_dir / f"{acc['name']}_{issue_id}_{stamp}"
        shot_dir.mkdir(parents=True, exist_ok=True)
        result_path = shot_dir / "result.json"
        job = {"space": f"issue-blog-{acc['name']}-{date_iso}-{issue_id}-{stamp}", "profileId": acc["ego_profile"],
               "mode": mode, "actions": actions, "tags": draft.get("tags") or [],
               "leadMinutes": int(pub["lead_minutes"]), "minuteStep": int(pub["minute_step"]), "topic": pub.get("topic"), "category": acc.get("category"), "loadDraft": args.load_draft, "noConfirm": args.no_confirm,
               "resultPath": result_path.as_posix(), "shotDir": shot_dir.as_posix()}
        runner = shot_dir / "runner.mjs"
        write_runner(job, runner)
        n_chars = sum(len(a.get("text", "")) + sum(len(t) for ln in a.get("lines", []) for t, _ in ln) for a in actions)
        print(f"[stage07] {acc['name']} {issue_id} 입력 시작({mode}): 블록 {len(actions)}개, 약 {n_chars}자")
        with runner.open("rb") as f:
            proc = subprocess.run([ego, "nodejs"], stdin=f, capture_output=True, timeout=1800)
        out = proc.stdout.decode("utf-8", "replace")
        (shot_dir / "ego.log").write_text(out + proc.stderr.decode("utf-8", "replace"), encoding="utf-8")
        res = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else {"status": "error", "error": out[-500:]}
        old = log["posts"].get(issue_id)
        key = issue_id if not old or same_draft(old, draft) else f"{issue_id}@{stamp}"  # 같은 번호의 다른 글은 따로 기록
        log["posts"][key] = {"draft_dir": str(drafts_dir), "status": res.get("status"), "title": draft.get("title"), "draft": draft_path.name,
                                   "at": datetime.now(KST).isoformat(timespec="seconds"), "blog": res.get("blogUrl"),
                                   "chars": res.get("chars"), "images": res.get("images"), "check": res.get("check"),
                                   "error": res.get("error"), "dir": shot_dir.name, "mode": mode,
                                   "tags": draft.get("tags") or [], "label": draft.get("label"),
                                   "publish_at": res.get("publishAt"), "post_url": res.get("postUrl"),
                                   "mood": draft.get("mood"), "related": [r["url"] for r in related],
                                   "related_cards": (res.get("related") or {}).get("cards"),
                                   "related_ok": (res.get("related") or {}).get("ok")}
        write_log(log_path, log)
        when = f", 발행 {res['publishAt']}" if res.get("publishAt") else ""
        print(f"[stage07] 결과: {res.get('status')}{when} (글자 {res.get('chars')}, 사진 {res.get('images')}) → {log_path}")
        rel = res.get("related") or {}
        if related and not rel.get("ok"):
            print(f"[stage07] 같이 보면 좋은 글 확인 실패: 카드 {rel.get('cards')}개, 중복 지움 {rel.get('duplicatesRemoved')}, 빠짐 {rel.get('missing')}", file=sys.stderr)
        if res.get("status") == "login_required":
            print("[stage07] 이 프로필은 네이버 로그인이 필요합니다. ego lite에서 직접 로그인한 뒤 다시 실행하세요.")
            return 1
        return 0 if res.get("status") in DONE or (args.no_confirm and res.get("status") == "layer_ok") else 2


    codes = [one(a, i) for a, i in pairs]
    return 1 if 1 in codes else max(codes)

if __name__ == "__main__":
    raise SystemExit(main())
