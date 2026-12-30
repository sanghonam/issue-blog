# -*- coding: utf-8 -*-
"""2단 사진(두 장을 나란히·위아래로 붙인 사진)을 경계에서 잘라 두 장으로 쓴다.

2026-12-30 사용자 결정: "이런 2단짜리는 사진이 4개 미만이면 잘라서 써도 괜찮을 듯".
- 워터마크를 지우거나 자르는 게 아니다. 붙어 있던 두 사진을 원래대로 나눈다.
- 3칸 이상 콜라주는 여전히 버린다 (연예 Stage 6 COLLAGE_PANELS와 같음).
- 자른 반쪽도 분류·워터마크 검사를 처음부터 다시 받는다 (review.py).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

SEARCH = (0.3, 0.7)   # 경계를 찾는 범위 (가운데 쪽)
PEAK_RATIO = 4.0      # 경계 줄의 변화량이 사진 전체 중앙값의 몇 배 이상이면 경계로 본다
GAP_STD = 6.0         # 이만큼 고른(표준편차 작은) 줄은 사이 띠로 보고 잘라 낸다
HALF_MIN_SIDE = 300   # 자른 반쪽의 짧은 변 최소 (원본 사진은 400)


def _profile(g: np.ndarray, axis: int) -> tuple[np.ndarray, np.ndarray]:
    """axis=1: 세로 경계(왼쪽|오른쪽)를 찾는 열 단위 값. 이웃 줄 차이, 줄 안 표준편차."""
    if axis == 0:
        g = g.T
    diff = np.abs(np.diff(g, axis=1)).mean(axis=0)   # 열 x와 x+1의 차이
    std = g.std(axis=0)
    return diff, std


def find_split(path: str | Path) -> tuple[str, int, int] | None:
    """('v'|'h', 앞쪽 끝, 뒤쪽 시작) 또는 None. 'v' = 왼쪽·오른쪽으로 나눔."""
    g = np.asarray(Image.open(path).convert("L"), dtype=np.float32)
    best = None
    for kind, axis in (("v", 1), ("h", 0)):
        diff, std = _profile(g, axis)
        n = len(std)
        lo, hi = int(n * SEARCH[0]), int(n * SEARCH[1])
        base = float(np.median(diff)) + 1e-3
        # 사이 띠(고른 줄)가 있으면 그 띠 양 끝, 없으면 변화량이 가장 큰 곳
        gap = [x for x in range(lo, hi) if std[x] < GAP_STD]
        if gap:
            a, b = gap[0], gap[-1]
            if b - a < n * 0.08:  # 좁은 띠만
                ratio = 99.0
                cand = (kind, a, b + 1, ratio)
                if best is None or cand[3] > best[3]:
                    best = cand
                continue
        x = lo + int(np.argmax(diff[lo:hi]))
        ratio = float(diff[x]) / base
        if ratio >= PEAK_RATIO and (best is None or ratio > best[3]):
            best = (kind, x + 1, x + 1, ratio)
    return best[:3] if best else None


def split_file(path: str | Path, out_dir: Path, stem: str) -> list[Path]:
    """경계가 있으면 두 장으로 저장해 경로 목록을, 없거나 반쪽이 너무 작으면 빈 목록."""
    sp = find_split(path)
    if not sp:
        return []
    kind, a, b = sp
    im = Image.open(path).convert("RGB")
    w, h = im.size
    boxes = [(0, 0, a, h), (b, 0, w, h)] if kind == "v" else [(0, 0, w, a), (0, b, w, h)]
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for k, box in enumerate(boxes, 1):
        part = im.crop(box)
        if min(part.size) < HALF_MIN_SIDE:
            return []
        f = out_dir / f"{stem}_half{k}.jpg"
        part.save(f, "JPEG", quality=92)
        files.append(f)
    return files
