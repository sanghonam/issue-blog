# -*- coding: utf-8 -*-
"""httpx 래퍼: UA·Referer, 타임아웃, 재시도, 호스트별 스로틀, 원본 파일 캐시.

- 실패해도 예외를 밖으로 던지지 않고 FetchResult(ok=False, error=...)를 반환한다.
- 캐시는 cache_path가 주어졌을 때만 사용한다(파일 있으면 읽기, 성공 응답은 저장).
"""
from __future__ import annotations

import os
import tempfile
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# 호스트별 최소 요청 간격(초). + jitter(0~jitter)
DEFAULT_HOST_MIN_INTERVAL: dict[str, float] = {
    "blog.naver.com": 1.0,
    "m.blog.naver.com": 1.0,
    "rss.blog.naver.com": 1.0,
    "n.news.naver.com": 0.5,
    "api-gw.entertain.naver.com": 0.2,
}


@dataclass
class FetchResult:
    ok: bool
    status: int | None = None
    text: str = ""
    error: str | None = None
    from_cache: bool = False
    attempts: int = 0


def is_retryable_status(status: int) -> bool:
    return status == 429 or 500 <= status <= 599


class HttpClient:
    """네이버 스크랩용 HTTP 클라이언트."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        max_retries: int = 2,
        backoff_base: float = 0.5,
        host_min_interval: dict[str, float] | None = None,
        jitter: float = 0.3,
        user_agent: str = DEFAULT_USER_AGENT,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        rng: Any | None = None,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max(0, int(max_retries))
        self.backoff_base = backoff_base
        self.host_min_interval = (
            dict(DEFAULT_HOST_MIN_INTERVAL) if host_min_interval is None else dict(host_min_interval)
        )
        self.jitter = jitter
        self._sleep = sleep
        self._monotonic = monotonic
        import random

        self._rng = rng or random.Random()
        self._last_request_at: dict[str, float] = {}
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            follow_redirects=True,
            headers={
                "User-Agent": user_agent,
                "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
            },
            transport=transport,
        )

    # -- context manager -------------------------------------------------
    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "HttpClient":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # -- throttle --------------------------------------------------------
    def _throttle(self, host: str) -> None:
        interval = self.host_min_interval.get(host, 0.0)
        if interval <= 0:
            self._last_request_at[host] = self._monotonic()
            return
        last = self._last_request_at.get(host)
        now = self._monotonic()
        if last is not None:
            extra = self._rng.uniform(0.0, self.jitter) if self.jitter > 0 else 0.0
            wait = interval + extra - (now - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request_at[host] = self._monotonic()

    # -- cache -----------------------------------------------------------
    @staticmethod
    def _read_cache(path: Path) -> str | None:
        try:
            if path.is_file():
                return path.read_text(encoding="utf-8")
        except OSError:
            return None
        return None

    @staticmethod
    def _write_cache(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                newline="",
                dir=str(path.parent),
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as f:
                tmp_path = Path(f.name)
                f.write(text)
            os.replace(tmp_path, path)
            tmp_path = None
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    # -- public ----------------------------------------------------------
    def get_text(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        cache_path: str | Path | None = None,
        refresh: bool = False,
    ) -> FetchResult:
        """GET 후 텍스트 반환. 실패 시 예외 없이 FetchResult(ok=False)."""
        try:
            cache = Path(cache_path) if cache_path is not None else None
            if cache is not None and not refresh:
                cached = self._read_cache(cache)
                if cached is not None:
                    return FetchResult(ok=True, status=200, text=cached, from_cache=True, attempts=0)

            host = urllib.parse.urlsplit(url).hostname or ""
            attempts = 0
            last_status: int | None = None
            last_error: str | None = None

            for attempt in range(self.max_retries + 1):
                attempts += 1
                try:
                    self._throttle(host)
                    resp = self._client.get(url, headers=headers, params=params)
                except Exception as e:  # 네트워크 오류·타임아웃 등
                    last_status = None
                    last_error = f"{type(e).__name__}: {e}"
                    if attempt < self.max_retries:
                        self._sleep(self.backoff_base * (2 ** attempt))
                        continue
                    return FetchResult(ok=False, status=None, error=last_error, attempts=attempts)

                status = resp.status_code
                if 200 <= status < 400:
                    text = resp.text
                    if cache is not None:
                        try:
                            self._write_cache(cache, text)
                        except OSError:
                            pass  # 캐시 저장 실패는 치명적이지 않음
                    return FetchResult(ok=True, status=status, text=text, attempts=attempts)

                last_status = status
                last_error = f"HTTP {status}"
                if is_retryable_status(status) and attempt < self.max_retries:
                    self._sleep(self.backoff_base * (2 ** attempt))
                    continue
                return FetchResult(ok=False, status=status, error=last_error, attempts=attempts)

            return FetchResult(ok=False, status=last_status, error=last_error or "unknown error", attempts=attempts)
        except Exception as e:  # 최후 방어: 어떤 경우에도 예외를 밖으로 던지지 않는다
            return FetchResult(ok=False, error=f"{type(e).__name__}: {e}")
