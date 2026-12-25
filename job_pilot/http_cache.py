"""SQLite TTL HTTP response cache with zlib compression, WAL mode, persistent httpx pooling, per-host rate limiting, cancellation, and retries."""

from __future__ import annotations

import sqlite3
import threading
import time
import zlib
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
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
    """Thread-safe SQLite response cache with transparent zlib compression, TTL expiry, and bounded size."""

    def __init__(
        self,
        db_path: Path,
        ttl_seconds: int = 1800,
        max_entries: int = 400,
        negative_ttl_seconds: int = 1800,
    ) -> None:
        self.db_path = db_path
        self.ttl_seconds = max(0, int(ttl_seconds))
        self.negative_ttl_seconds = max(0, int(negative_ttl_seconds))
        self.max_entries = max(20, int(max_entries))
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self.prune_expired()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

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
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA auto_vacuum = INCREMENTAL")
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

    @staticmethod
    def _encode_body(body: str) -> bytes:
        return zlib.compress(body.encode("utf-8", errors="replace"), level=6)

    @staticmethod
    def _decode_body(raw: object) -> str:
        if isinstance(raw, (bytes, bytearray, memoryview)):
            try:
                return zlib.decompress(bytes(raw)).decode("utf-8", errors="replace")
            except zlib.error:
                return bytes(raw).decode("utf-8", errors="replace")
        return str(raw)

    def prune_expired(self, now: float | None = None) -> int:
        """Delete all expired rows from http_cache so the database stays bounded."""
        if self.ttl_seconds <= 0:
            return 0
        ts = time.time() if now is None else now
        cutoff = ts - self.ttl_seconds
        with self._lock:
            with self._connection() as conn:
                cur = conn.execute("DELETE FROM http_cache WHERE fetched_at < ?", (cutoff,))
                removed = int(cur.rowcount or 0)
            if removed > 0:
                try:
                    with closing(self._connect()) as conn:
                        conn.execute("PRAGMA incremental_vacuum")
                except Exception:
                    pass
            return removed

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
            code = int(status_code)
            effective_ttl = (
                min(self.ttl_seconds, self.negative_ttl_seconds) if code == 404 else self.ttl_seconds
            )
            if effective_ttl <= 0 or (ts - float(fetched_at)) > effective_ttl:
                conn.execute("DELETE FROM http_cache WHERE url = ?", (url,))
                return None
            err = f"HTTP {code}" if code != 200 else ""
            return HttpResult(status_code=code, text=self._decode_body(body), from_cache=True, error=err)

    def set(self, url: str, status_code: int, body: str, now: float | None = None) -> None:
        if self.ttl_seconds <= 0:
            return
        if status_code == 404:
            if self.negative_ttl_seconds <= 0:
                return
            body = ""
        elif status_code != 200:
            return
        ts = time.time() if now is None else now
        encoded = self._encode_body(body)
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
                (url, int(status_code), encoded, ts),
            )
            conn.execute(
                """
                DELETE FROM http_cache
                WHERE url IN (
                    SELECT url FROM http_cache
                    ORDER BY fetched_at DESC
                    LIMIT -1 OFFSET ?
                )
                """,
                (self.max_entries,),
            )

    def stats(self) -> dict[str, int]:
        """Return entry count and total on-disk bytes for UI diagnostics."""
        with self._lock, self._connection() as conn:
            row = conn.execute("SELECT COUNT(*) FROM http_cache").fetchone()
            entries = int(row[0]) if row else 0
        size_bytes = 0
        for suffix in ("", "-wal", "-shm"):
            fp = Path(f"{self.db_path}{suffix}")
            if fp.exists():
                try:
                    size_bytes += fp.stat().st_size
                except OSError:
                    pass
        return {"entries": entries, "size_bytes": size_bytes}

    def clear(self) -> None:
        with self._lock:
            with self._connection() as conn:
                conn.execute("DELETE FROM http_cache")
            try:
                with closing(self._connect()) as conn:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    conn.execute("VACUUM")
            except Exception:
                pass


class CachedHttpClient:
    """Rate-limited, cancellable, retrying httpx client with persistent pooling backed by SQLiteHttpCache."""

    def __init__(
        self,
        cache: SQLiteHttpCache | None = None,
        retries: int = 2,
        timeout: float = 11.0,
        rate_limit_seconds: float = 0.3,
        backoff_base: float = 0.5,
        transport: httpx.BaseTransport | None = None,
        host_rate_limits: dict[str, float] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.cache = cache
        self.retries = max(0, int(retries))
        self.timeout = timeout
        self.rate_limit_seconds = max(0.0, float(rate_limit_seconds))
        self.backoff_base = max(0.0, float(backoff_base))
        self.transport = transport
        self.host_rate_limits: dict[str, float] = {
            k.lower(): max(0.0, float(v)) for k, v in (host_rate_limits or {}).items()
        }
        self._cancel_event: threading.Event | None = cancel_event
        self._logger = get_logger("job_pilot.http")
        self._host_lock = threading.Lock()
        self._client_lock = threading.Lock()
        self._last_request_by_host: dict[str, float] = {}
        self._client: httpx.Client | None = None

    def set_cancel_event(self, event: threading.Event | None) -> None:
        self._cancel_event = event

    def is_cancelled(self) -> bool:
        return bool(self._cancel_event is not None and self._cancel_event.is_set())

    def sleep(self, seconds: float) -> bool:
        """Sleep up to `seconds`, returning False early if cancelled."""
        if seconds <= 0:
            return not self.is_cancelled()
        ev = self._cancel_event
        if ev is not None:
            return not ev.wait(seconds)
        time.sleep(seconds)
        return True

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

    def _throttle(self, url: str) -> bool:
        if self.rate_limit_seconds <= 0 and not self.host_rate_limits:
            return not self.is_cancelled()
        host = urlparse(url).netloc.lower()
        gap = self.host_rate_limits.get(host, self.rate_limit_seconds)
        if gap <= 0:
            return not self.is_cancelled()
        now = time.monotonic()
        with self._host_lock:
            last = self._last_request_by_host.get(host)
            if last is None or now - last >= gap:
                wait = 0.0
                self._last_request_by_host[host] = now
            else:
                wait = gap - (now - last)
                # Reserve the next slot under the lock, then sleep after releasing it so
                # other hosts are not blocked behind this one.
                self._last_request_by_host[host] = now + wait
        if wait > 0:
            return self.sleep(wait)
        return not self.is_cancelled()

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
    def _redact(text: str, secret: str | Iterable[str]) -> str:
        if not secret:
            return text
        if isinstance(secret, str):
            return text.replace(secret, "***")
        out = text
        for item in secret:
            if item:
                out = out.replace(str(item), "***")
        return out

    def get(
        self,
        url: str,
        bypass_cache: bool = False,
        *,
        cache_key: str | None = None,
        redact: str | Iterable[str] = "",
    ) -> HttpResult:
        return self._request(
            "GET",
            url,
            cache_key=url if cache_key is None else cache_key,
            bypass_cache=bypass_cache,
            redact=redact,
        )

    def post(
        self,
        url: str,
        body: bytes | str | None = None,
        headers: dict[str, str] | None = None,
        cache_key: str | None = None,
        bypass_cache: bool = False,
        redact: str | Iterable[str] = "",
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
        redact: str | Iterable[str] = "",
    ) -> HttpResult:
        if self.is_cancelled():
            return HttpResult(status_code=0, text="", error="Cancelled")
        if self.cache is not None and cache_key and not bypass_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached

        safe_url = self._redact(url, redact)
        last_err = ""
        last_status = 0
        client = self._get_client()
        for attempt in range(self.retries + 1):
            if not self._throttle(url):
                return HttpResult(status_code=0, text="", error="Cancelled")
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

                if resp.status_code == 404:
                    if self.cache is not None and cache_key:
                        self.cache.set(cache_key, 404, "")
                    return HttpResult(status_code=404, text=resp.text, error="HTTP 404")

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
                    if delay > 0 and not self.sleep(delay):
                        return HttpResult(status_code=0, text="", error="Cancelled")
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
                    if delay > 0 and not self.sleep(delay):
                        return HttpResult(status_code=0, text="", error="Cancelled")
                    continue
                self._logger.error("Request failed for %s: %s", safe_url, last_err)
                return HttpResult(status_code=last_status, text="", error=last_err)

        return HttpResult(status_code=last_status, text="", error=last_err or "Request failed")
