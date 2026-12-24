"""SQLite TTL HTTP response cache with startup expiry pruning, persistent httpx pooling, per-host rate limiting, and retries."""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from job_pilot.logging_setup import get_logger

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS = {
    "User-Agent": _USER_AGENT,
    "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
}


@dataclass
class HttpResult:
    """Normalized HTTP response returned from either SQLite cache or live httpx."""

    status_code: int
    text: str
    from_cache: bool = False
    error: str = ""


class SQLiteHttpCache:
    """Thread-safe SQLite response cache with TTL expiry and startup pruning."""

    def __init__(self, db_path: Path, ttl_seconds: int = 1800) -> None:
        self.db_path = db_path
        self.ttl_seconds = max(0, int(ttl_seconds))
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self.prune_expired()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), check_same_thread=False)

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Commit/rollback the transaction and always close the SQLite handle (important on Windows)."""
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS http_cache (
                    url TEXT PRIMARY KEY,
                    status_code INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    fetched_at REAL NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_http_cache_fetched_at ON http_cache(fetched_at)")

    def prune_expired(self, now: float | None = None) -> int:
        """Delete all expired rows from http_cache so the database stays bounded."""
        if self.ttl_seconds <= 0:
            return 0
        ts = time.time() if now is None else now
        cutoff = ts - self.ttl_seconds
        with self._lock, self._connection() as conn:
            cur = conn.execute("DELETE FROM http_cache WHERE fetched_at < ?", (cutoff,))
            return int(cur.rowcount or 0)

    def get(self, url: str, now: float | None = None) -> HttpResult | None:
        if self.ttl_seconds <= 0:
            return None
        ts = time.time() if now is None else now
        with self._lock, self._connection() as conn:
            row = conn.execute(
                "SELECT status_code, body, fetched_at FROM http_cache WHERE url = ?",
                (url,),
            ).fetchone()
            if not row:
                return None
            status_code, body, fetched_at = row
            if (ts - float(fetched_at)) > self.ttl_seconds:
                conn.execute("DELETE FROM http_cache WHERE url = ?", (url,))
                return None
            return HttpResult(status_code=int(status_code), text=str(body), from_cache=True)

    def set(self, url: str, status_code: int, body: str, now: float | None = None) -> None:
        if self.ttl_seconds <= 0 or status_code != 200:
            return
        ts = time.time() if now is None else now
        with self._lock, self._connection() as conn:
            conn.execute(
                """
                INSERT INTO http_cache (url, status_code, body, fetched_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    status_code = excluded.status_code,
                    body = excluded.body,
                    fetched_at = excluded.fetched_at
                """,
                (url, int(status_code), body, ts),
            )

    def clear(self) -> None:
        with self._lock, self._connection() as conn:
            conn.execute("DELETE FROM http_cache")


class CachedHttpClient:
    """Rate-limited, retrying httpx client with persistent connection pooling backed by SQLiteHttpCache."""

    def __init__(
        self,
        cache: SQLiteHttpCache | None = None,
        retries: int = 2,
        timeout: float = 11.0,
        rate_limit_seconds: float = 0.3,
        backoff_base: float = 0.5,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.cache = cache
        self.retries = max(0, int(retries))
        self.timeout = timeout
        self.rate_limit_seconds = max(0.0, float(rate_limit_seconds))
        self.backoff_base = max(0.0, float(backoff_base))
        self.transport = transport
        self._logger = get_logger("job_pilot.http")
        self._host_lock = threading.Lock()
        self._client_lock = threading.Lock()
        self._last_request_by_host: dict[str, float] = {}
        self._client: httpx.Client | None = None

    def _get_client(self) -> httpx.Client:
        with self._client_lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.Client(
                    timeout=self.timeout,
                    headers=DEFAULT_HEADERS,
                    follow_redirects=True,
                    transport=self.transport,
                )
            return self._client

    def close(self) -> None:
        with self._client_lock:
            if self._client is not None and not self._client.is_closed:
                self._client.close()
            self._client = None

    def _throttle(self, url: str) -> None:
        if self.rate_limit_seconds <= 0:
            return
        host = urlparse(url).netloc.lower()
        now = time.monotonic()
        with self._host_lock:
            last = self._last_request_by_host.get(host)
            if last is None or now - last >= self.rate_limit_seconds:
                wait = 0.0
                self._last_request_by_host[host] = now
            else:
                wait = self.rate_limit_seconds - (now - last)
                # Reserve the next slot under the lock, then sleep after releasing it so
                # other hosts are not blocked behind this one.
                self._last_request_by_host[host] = now + wait
        if wait > 0:
            time.sleep(wait)

    def _retry_delay(self, resp: httpx.Response | None, attempt: int) -> float:
        delay = self.backoff_base * (2**attempt)
        if resp is not None and resp.status_code == 429:
            retry_after = (resp.headers.get("retry-after") or "").strip()
            if retry_after:
                try:
                    delay = max(0.0, min(float(retry_after), 10.0))
                except ValueError:
                    pass
        return delay

    @staticmethod
    def _redact(text: str, secret: str) -> str:
        if secret:
            return text.replace(secret, "***")
        return text

    def get(self, url: str, bypass_cache: bool = False) -> HttpResult:
        return self._request("GET", url, cache_key=url, bypass_cache=bypass_cache)

    def post(
        self,
        url: str,
        body: bytes | str | None = None,
        headers: dict[str, str] | None = None,
        cache_key: str | None = None,
        bypass_cache: bool = False,
        redact: str = "",
    ) -> HttpResult:
        """POST with the same throttling, retries and optional caching keyed by cache_key."""
        return self._request(
            "POST",
            url,
            body=body,
            headers=headers,
            cache_key=cache_key,
            bypass_cache=bypass_cache,
            redact=redact,
        )

    def _request(
        self,
        method: str,
        url: str,
        *,
        body: bytes | str | None = None,
        headers: dict[str, str] | None = None,
        cache_key: str | None = None,
        bypass_cache: bool = False,
        redact: str = "",
    ) -> HttpResult:
        if self.cache is not None and cache_key and not bypass_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached

        safe_url = self._redact(url, redact)
        last_err = ""
        last_status = 0
        client = self._get_client()
        for attempt in range(self.retries + 1):
            self._throttle(url)
            try:
                if method == "POST":
                    resp = client.post(url, content=body, headers=headers)
                else:
                    resp = client.get(url)
                last_status = resp.status_code
                if resp.status_code == 200:
                    if self.cache is not None and cache_key:
                        self.cache.set(cache_key, resp.status_code, resp.text)
                    return HttpResult(status_code=200, text=resp.text, from_cache=False)

                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    delay = self._retry_delay(resp, attempt)
                    self._logger.warning(
                        "HTTP %s on %s (attempt %d/%d); retrying in %.2fs",
                        resp.status_code,
                        safe_url,
                        attempt + 1,
                        self.retries + 1,
                        delay,
                    )
                    if delay > 0:
                        time.sleep(delay)
                    continue

                last_err = f"HTTP {resp.status_code}"
                return HttpResult(status_code=resp.status_code, text=resp.text, error=last_err)
            except Exception as exc:
                last_err = self._redact(f"{type(exc).__name__}: {exc}", redact)
                if attempt < self.retries:
                    delay = self._retry_delay(None, attempt)
                    self._logger.warning(
                        "Network error on %s (%s); retrying in %.2fs", safe_url, last_err, delay
                    )
                    if delay > 0:
                        time.sleep(delay)
                    continue
                self._logger.error("Request failed for %s: %s", safe_url, last_err)
                return HttpResult(status_code=last_status, text="", error=last_err)

        return HttpResult(status_code=last_status, text="", error=last_err or "Request failed")
