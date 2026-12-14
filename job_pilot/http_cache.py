"""SQLite TTL HTTP response cache with startup expiry pruning, persistent httpx pooling, per-host rate limiting, and retries."""

from __future__ import annotations

import sqlite3
import threading
import time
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

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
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
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM http_cache WHERE fetched_at < ?", (cutoff,))
            return int(cur.rowcount or 0)

    def get(self, url: str, now: float | None = None) -> HttpResult | None:
        if self.ttl_seconds <= 0:
            return None
        ts = time.time() if now is None else now
        with self._lock, self._connect() as conn:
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
        with self._lock, self._connect() as conn:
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
        with self._lock, self._connect() as conn:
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
        with self._host_lock:
            last = self._last_request_by_host.get(host, 0.0)
            wait = self.rate_limit_seconds - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
            self._last_request_by_host[host] = time.monotonic()

    def get(self, url: str, bypass_cache: bool = False) -> HttpResult:
        if self.cache is not None and not bypass_cache:
            cached = self.cache.get(url)
            if cached is not None:
                return cached

        last_err = ""
        last_status = 0
        client = self._get_client()
        for attempt in range(self.retries + 1):
            self._throttle(url)
            try:
                resp = client.get(url)
                last_status = resp.status_code
                if resp.status_code == 200:
                    if self.cache is not None:
                        self.cache.set(url, resp.status_code, resp.text)
                    return HttpResult(status_code=200, text=resp.text, from_cache=False)

                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    delay = self.backoff_base * (2**attempt)
                    self._logger.warning(
                        "HTTP %s on %s (attempt %d/%d); retrying in %.2fs",
                        resp.status_code,
                        url,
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
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt < self.retries:
                    delay = self.backoff_base * (2**attempt)
                    self._logger.warning("Network error on %s (%s); retrying in %.2fs", url, last_err, delay)
                    if delay > 0:
                        time.sleep(delay)
                    continue
                self._logger.error("Request failed for %s: %s", url, last_err)
                return HttpResult(status_code=last_status, text="", error=last_err)

        return HttpResult(status_code=last_status, text="", error=last_err or "Request failed")
