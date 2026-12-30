# -*- coding: utf-8 -*-
"""파싱·정제 유틸 (Stage 01).

- JSON-ish 응답 정규화 (네이버 블로그 목록의 비표준 이스케이프)
- 날짜 파싱 (뉴스 기사·블로그 addDate·RSS pubDate)
- 제목/본문 텍스트 정제 (HTMLParser 기반, 외부 의존성 없음)
- 뉴스 기사 HTML 메타 추출 (언론사·입력시각·본문)
"""
from __future__ import annotations

import html as html_lib
import json
import re
import string
import urllib.parse
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, Callable

from common.config import KST

# ---------------------------------------------------------------------------
# JSON-ish
# ---------------------------------------------------------------------------

_VALID_JSON_ESCAPES = set('"\\/bfnrtu')


def sanitize_jsonish(raw: str) -> str:
    """Java/JS 스타일 JSON의 비표준 이스케이프(예: \\')를 JSON 표준으로 정리.

    - 허용된 이스케이프(\\" \\\\ \\/ \\b \\f \\n \\r \\t \\uXXXX)는 그대로 유지
    - 그 외(예: \\')는 백슬래시를 제거하고 문자만 남김
    """
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        c = raw[i]
        if c == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in _VALID_JSON_ESCAPES:
                if nxt == "u":
                    hex4 = raw[i + 2 : i + 6]
                    if len(hex4) == 4 and all(ch in string.hexdigits for ch in hex4):
                        out.append(raw[i : i + 6])
                        i += 6
                        continue
                    # 잘못된 \u: 백슬래시만 제거
                    out.append("u")
                    i += 2
                    continue
                out.append(c)
                out.append(nxt)
                i += 2
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def parse_naver_json(raw: str) -> Any:
    """네이버 응답(비표준 이스케이프 포함 가능)을 JSON으로 파싱."""
    return json.loads(sanitize_jsonish(raw))


# ---------------------------------------------------------------------------
# 날짜
# ---------------------------------------------------------------------------

_DATE_RE = re.compile(r"(\d{4})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})")
_AMPM_RE = re.compile(r"(오전|오후)\s*(\d{1,2}):(\d{2})(?::(\d{2}))?")
_HHMM_RE = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})(?::(\d{2}))?")


def _kst_iso(y: int, mo: int, d: int, hh: int = 0, mm: int = 0, ss: int = 0) -> str:
    return datetime(y, mo, d, hh, mm, ss, tzinfo=KST).isoformat(timespec="seconds")


def parse_datetime_text(text: str | None) -> tuple[str | None, str | None]:
    """'2026.12.23. 오전 10:19' 같은 텍스트 → (ISO 시각, precision).

    precision: 시각이 있으면 'minute', 날짜만 있으면 'date'. 실패 시 (None, None).
    """
    if not text:
        return (None, None)
    s = str(text)
    m = _DATE_RE.search(s)
    if not m:
        return (None, None)
    try:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        date(y, mo, d)  # 유효성 검사
    except ValueError:
        return (None, None)
    rest = s[m.end() :]
    hour = minute = second = 0
    has_time = False
    m_ampm = _AMPM_RE.search(rest)
    if m_ampm:
        mer = m_ampm.group(1)
        hh = int(m_ampm.group(2))
        mm = int(m_ampm.group(3))
        ss = int(m_ampm.group(4) or 0)
        if mer == "오전":
            hour = 0 if hh == 12 else hh
        else:
            hour = 12 if hh == 12 else hh + 12
        minute, second, has_time = mm, ss, True
    else:
        m_hm = _HHMM_RE.search(rest)
        if m_hm:
            hour, minute, second = int(m_hm.group(1)), int(m_hm.group(2)), int(m_hm.group(3) or 0)
            has_time = True
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        return (None, None)
    return (_kst_iso(y, mo, d, hour, minute, second), "minute" if has_time else "date")


def parse_news_date(value: str | None) -> str | None:
    """뉴스 랭킹의 date 필드('YYYYMMDD' 또는 날짜 텍스트) → ISO 시각(+09:00)."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if re.fullmatch(r"\d{8}", s):
        try:
            d = datetime.strptime(s, "%Y%m%d").date()
        except ValueError:
            return None
        return _kst_iso(d.year, d.month, d.day)
    iso, _precision = parse_datetime_text(s)
    return iso


_REL_AGO_RE = re.compile(r"(\d+)\s*(초|분|시간|일)\s*전")


def parse_blog_add_date(
    value: str | None, now: datetime | None = None
) -> tuple[str | None, str | None]:
    """블로그 목록의 addDate → (ISO 시각, precision).

    - 상대표기: `N분 전` / `N시간 전` / `N일 전` / `방금 전` → now 기준 역산 (precision 'minute')
    - 절대표기: `2026. 12. 11.` → 날짜만이면 'date', 시각이 있으면 'minute'
    - 실패 시 (None, None). now가 naive면 KST로 간주.
    """
    if value is None:
        return (None, None)
    s = str(value).strip()
    if not s:
        return (None, None)
    if now is None:
        now = datetime.now(KST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    now = now.astimezone(KST)

    if "방금" in s:
        return (now.replace(microsecond=0).isoformat(timespec="seconds"), "minute")
    m = _REL_AGO_RE.search(s)
    if m:
        amount = int(m.group(1))
        unit = m.group(2)
        delta = {
            "초": timedelta(seconds=amount),
            "분": timedelta(minutes=amount),
            "시간": timedelta(hours=amount),
            "일": timedelta(days=amount),
        }[unit]
        return ((now - delta).replace(microsecond=0).isoformat(timespec="seconds"), "minute")
    return parse_datetime_text(s)


def parse_rss_pubdate(text: str | None) -> str | None:
    """RFC 2822 pubDate('Wed, 23 Dec 2026 20:11:06 +0900') → KST ISO 시각."""
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text.strip())
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 텍스트 정제
# ---------------------------------------------------------------------------


def normalize_text(text: Any) -> str:
    """공백 정리(한 줄). 제로폭 문자 제거 후 연속 공백을 하나로."""
    if text is None:
        return ""
    s = str(text).replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", s).strip()


def normalize_body(text: Any) -> str:
    """본문 정리: 줄 유지, 줄 내부 공백 축소, 빈 줄 제거, 양끝 공백 제거."""
    if text is None:
        return ""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\u200b", "").replace("\ufeff", "").replace("\xa0", " ")
    lines = [re.sub(r"[ \t\f\v]+", " ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def truncate_text(text: str, limit: int | None) -> str:
    """본문을 limit 글자로 자름(뒤 공백 제거). limit이 None/0 이하면 그대로."""
    if not text:
        return ""
    if limit is None or limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip()


def clean_text(text: Any) -> str:
    """HTML 엔티티 해제 + 태그 제거 + 공백 정리 (제목·요약용)."""
    if text is None:
        return ""
    s = html_lib.unescape(str(text))
    s = re.sub(r"<[^>]+>", " ", s)
    return normalize_text(s)


def decode_title(text: Any) -> str:
    """블로그 목록 API의 퍼센트 인코딩 제목(UTF-8, '+'=공백) → 정제된 제목."""
    if text is None:
        return ""
    s = urllib.parse.unquote_plus(str(text))
    return clean_text(s)


# ---------------------------------------------------------------------------
# HTML 본문 추출
# ---------------------------------------------------------------------------


class _TextCollector(HTMLParser):
    """특정 컨테이너 안의 텍스트만 모으는 HTMLParser.

    - match(tag, attrs_dict)가 True인 첫 요소부터 수집 시작
    - 요소 중첩 depth를 세어 같은 요소가 닫히면 종료
    - skip_tags/skip_classes에 해당하는 하위 요소는 통째로 무시
    - br/블록 태그는 줄바꿈으로 변환
    """

    VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    BLOCK_TAGS = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "blockquote", "pre"}

    def __init__(
        self,
        match: Callable[[str, dict[str, str]], bool],
        *,
        skip_classes: tuple[str, ...] = (),
        skip_tags: tuple[str, ...] = ("script", "style", "noscript"),
    ) -> None:
        super().__init__(convert_charrefs=True)
        self._match = match
        self._skip_classes = set(skip_classes)
        self._skip_tags = set(skip_tags)
        self.capturing = False
        self.done = False
        self.depth = 0
        self.skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.done:
            return
        a = {k: (v or "") for k, v in attrs}
        if not self.capturing:
            if self._match(tag, a):
                self.capturing = True
                self.depth = 1
            return
        if tag in self.VOID_TAGS:
            if tag == "br" and not self.skip_depth:
                self.parts.append("\n")
            return
        self.depth += 1
        classes = set(a.get("class", "").split())
        if self.skip_depth == 0 and (tag in self._skip_tags or (classes & self._skip_classes)):
            self.skip_depth = self.depth
        elif self.skip_depth == 0 and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.VOID_TAGS:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self.done or not self.capturing or tag in self.VOID_TAGS:
            return
        if self.depth <= 0:
            return
        if self.skip_depth and self.depth == self.skip_depth:
            self.skip_depth = 0
        self.depth -= 1
        if self.depth == 0:
            self.done = True
            self.capturing = False
            return
        if not self.skip_depth and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.done or not self.capturing or self.skip_depth:
            return
        self.parts.append(data)

    def text(self) -> str:
        return normalize_body("".join(self.parts))


def extract_container_text(
    html_text: str,
    match: Callable[[str, dict[str, str]], bool],
    *,
    skip_classes: tuple[str, ...] = (),
    skip_tags: tuple[str, ...] = ("script", "style", "noscript"),
) -> str:
    """match에 맞는 첫 컨테이너의 텍스트 추출(실패 시 빈 문자열)."""
    if not html_text:
        return ""
    collector = _TextCollector(match, skip_classes=skip_classes, skip_tags=skip_tags)
    try:
        collector.feed(html_text)
        collector.close()
    except Exception:
        pass
    return collector.text()


# ---------------------------------------------------------------------------
# 뉴스 기사 HTML
# ---------------------------------------------------------------------------

_PRESS_NAME_RE = re.compile(r'class="[^"]*press_name[^"]*"[^>]*>([^<]+)<')
_COPYRIGHT_RE = re.compile(r"Copyright\s*ⓒ\s*([^.<\n]{1,40})")
_HNAME_ESC_RE = re.compile(r'\\"hname\\"\s*:\s*\\"([^"\\]{1,40})\\"')
_HNAME_RE = re.compile(r'"hname"\s*:\s*"([^"]{1,40})"')
_DATE_CTX_RE = re.compile(
    r'DateInfo_article_head_date_info[\s\S]{0,1500}?<em[^>]*class="[^"]*\bdate\b[^"]*"[^>]*>([^<]+)</em>'
)
_DATE_EM_RE = re.compile(r'<em[^>]*class="[^"]*\bdate\b[^"]*"[^>]*>([^<]+)</em>')


def extract_press_name(html_text: str) -> str:
    """기사 HTML에서 언론사명 추출 (언론사 카드 → 저작권 표기 → 내부 JSON 순)."""
    s = html_text or ""
    for regex in (_PRESS_NAME_RE, _COPYRIGHT_RE, _HNAME_ESC_RE, _HNAME_RE):
        m = regex.search(s)
        if m:
            name = clean_text(m.group(1))
            if name:
                return name
    return ""


def _is_news_body_container(tag: str, a: dict[str, str]) -> bool:
    if a.get("id") == "comp_news_article" or a.get("id") == "dic_area":
        return True
    classes = set(a.get("class", "").split())
    return "_article_content" in classes or "newsct_article" in classes


def extract_news_article(html_text: str, *, body_limit: int | None = None) -> dict[str, Any]:
    """네이버 엔터/뉴스 기사 HTML → {press, published_at, published_at_precision, body_text}.

    - 본문 컨테이너: `#comp_news_article` / `._article_content` (현재 엔터 Next 페이지),
      `#dic_area` / `.newsct_article` (레거시/모바일 페이지)
    - 사진 캡션(`end_photo_org`, `img_desc`)은 본문에서 제외 (사진 미수집 원칙)
    """
    s = html_text or ""
    press = extract_press_name(s)
    published_at: str | None = None
    precision: str | None = None
    m = _DATE_CTX_RE.search(s) or _DATE_EM_RE.search(s)
    if m:
        published_at, precision = parse_datetime_text(html_lib.unescape(m.group(1)))
    body = extract_container_text(
        s,
        _is_news_body_container,
        skip_classes=("end_photo_org", "img_desc"),
    )
    if body_limit:
        body = truncate_text(body, body_limit)
    return {
        "press": press,
        "published_at": published_at,
        "published_at_precision": precision,
        "body_text": body,
    }


# ---------------------------------------------------------------------------
# 블로그 본문 HTML
# ---------------------------------------------------------------------------

_SE_HASH_TAG_RE = re.compile(
    r'<span\b[^>]*class=["\'][^"\']*(?:__se-hash-tag|se-hash-tag)[^"\']*["\'][^>]*>(.*?)</span>',
    re.I | re.S,
)
_INLINE_HASHTAG_RE = re.compile(r"(?:^|\s)#([^\s#<>]{1,30})")
_BLOG_BODY_SKIP_CLASSES = ("__se-hash-tag", "se-hash-tag")


def _is_se_main_container(tag: str, a: dict[str, str]) -> bool:
    return "se-main-container" in set(a.get("class", "").split())


def _is_post_view_area(tag: str, a: dict[str, str]) -> bool:
    return a.get("id") == "postViewArea"


def _is_post_view_class(tag: str, a: dict[str, str]) -> bool:
    return "post-view" in set(a.get("class", "").split())


def _clean_tag(token: str) -> str:
    return clean_text(token).strip().lstrip("#").strip()


def extract_blog_post(html_text: str, *, body_limit: int | None = 8000) -> dict[str, Any]:
    """네이버 블로그 본문 HTML → {"body_text", "tags"}.

    - 컨테이너 우선순위: `.se-main-container` → `#postViewArea` → `.post-view`
    - 해시태그 span(`__se-hash-tag`)은 본문에서 빼고 tags로 추출.
      span이 없으면 본문의 `#태그` 토큰에서 추출(없으면 []).
    - script/style/noscript 제외, 공백 정리, body_limit 글자 컷.
    """
    s = html_text or ""
    tags: list[str] = []
    for m in _SE_HASH_TAG_RE.finditer(s):
        t = _clean_tag(m.group(1))
        if t and t not in tags:
            tags.append(t)

    body = ""
    for matcher in (_is_se_main_container, _is_post_view_area, _is_post_view_class):
        body = extract_container_text(s, matcher, skip_classes=_BLOG_BODY_SKIP_CLASSES)
        if body:
            break

    if not tags and body:
        for m in _INLINE_HASHTAG_RE.finditer(body):
            t = m.group(1).strip().rstrip(".,!?~…")
            if len(t) < 2 or not re.search(r"[가-힣A-Za-z]", t):
                continue
            if t not in tags:
                tags.append(t)

    if body_limit:
        body = truncate_text(body, body_limit)
    return {"body_text": body, "tags": tags}
