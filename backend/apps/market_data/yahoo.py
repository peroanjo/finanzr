from __future__ import annotations

import gzip
import http.client
import json
import ssl
import threading
import time
import zlib
from datetime import UTC, datetime
from queue import Empty, Full, LifoQueue
from typing import Any
from urllib.parse import quote, urlencode

from django.utils.translation import gettext as _

_ALLOWED_HOSTS = frozenset({"query1.finance.yahoo.com", "query2.finance.yahoo.com"})
_REQUEST_TIMEOUT_SECONDS = 10
_MAX_POOL_SIZE_PER_HOST = 8
_POOL_IDLE_TTL_SECONDS = 45.0
_MAX_RESPONSE_BYTES = 16 * 1024 * 1024
_SSL_CONTEXT = ssl.create_default_context()
_POOLS_LOCK = threading.Lock()
_HOST_POOLS: dict[str, LifoQueue[tuple[http.client.HTTPSConnection, float]]] = {}


class MarketDataError(RuntimeError):
    pass


def _pool_for(host: str) -> LifoQueue[tuple[http.client.HTTPSConnection, float]]:
    with _POOLS_LOCK:
        pool = _HOST_POOLS.get(host)
        if pool is None:
            pool = LifoQueue(maxsize=_MAX_POOL_SIZE_PER_HOST)
            _HOST_POOLS[host] = pool
        return pool


def _acquire_connection(host: str) -> tuple[http.client.HTTPSConnection, bool]:
    pool = _pool_for(host)
    now = time.monotonic()
    while True:
        try:
            conn, last_used = pool.get_nowait()
        except Empty:
            return (
                http.client.HTTPSConnection(
                    host,
                    timeout=_REQUEST_TIMEOUT_SECONDS,
                    context=_SSL_CONTEXT,
                ),
                False,
            )
        if now - last_used <= _POOL_IDLE_TTL_SECONDS and conn.sock is not None:
            return conn, True
        conn.close()


def _release_connection(host: str, conn: http.client.HTTPSConnection) -> None:
    pool = _pool_for(host)
    try:
        pool.put_nowait((conn, time.monotonic()))
    except Full:
        conn.close()


def _close_pooled_connections() -> None:
    """Close and clear all pooled HTTPS connections (used in tests/shutdown)."""
    with _POOLS_LOCK:
        pools = list(_HOST_POOLS.values())
        _HOST_POOLS.clear()
    for pool in pools:
        while True:
            try:
                conn, _ = pool.get_nowait()
            except Empty:
                break
            conn.close()


def _decompress_gzip_limited(raw_body: bytes) -> bytes:
    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
    chunks: list[bytes] = []
    total = 0
    chunk = decompressor.decompress(raw_body, _MAX_RESPONSE_BYTES + 1)
    total += len(chunk)
    if total > _MAX_RESPONSE_BYTES:
        raise MarketDataError(_("The market data provider is unavailable"))
    chunks.append(chunk)
    tail = decompressor.flush()
    total += len(tail)
    if total > _MAX_RESPONSE_BYTES or not decompressor.eof:
        raise MarketDataError(_("The market data provider is unavailable"))
    chunks.append(tail)
    return b"".join(chunks)


def _execute_get(
    conn: http.client.HTTPSConnection,
    request_target: str,
) -> tuple[bytes, bool]:
    conn.request(
        "GET",
        request_target,
        headers={
            "User-Agent": "Finanzr/0.1",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Connection": "keep-alive",
        },
    )
    response = conn.getresponse()
    raw_body = response.read(_MAX_RESPONSE_BYTES + 1)
    if len(raw_body) > _MAX_RESPONSE_BYTES:
        raise MarketDataError(_("The market data provider is unavailable"))
    status = response.status
    encoding = (response.getheader("Content-Encoding") or "").strip().lower()
    connection_header = (response.getheader("Connection") or "").strip().lower()
    reusable = status == 200 and not response.will_close and connection_header != "close"
    if status != 200:
        raise MarketDataError(_("The market data provider is unavailable"))
    if encoding in {"gzip", "x-gzip"}:
        raw_body = _decompress_gzip_limited(raw_body)
    return raw_body, reusable


def _get(host: str, path: str, params: dict[str, Any]) -> dict[str, Any]:
    if host not in _ALLOWED_HOSTS:
        raise MarketDataError(_("The market data provider is unavailable"))
    request_target = f"{path}?{urlencode(params)}"
    conn, reused = _acquire_connection(host)
    released = False
    try:
        try:
            raw_body, reusable = _execute_get(conn, request_target)
        except (http.client.HTTPException, OSError):
            conn.close()
            if not reused:
                raise
            # A pooled keep-alive socket may have been closed by the remote host;
            # retry once on a fresh connection.
            conn = http.client.HTTPSConnection(
                host,
                timeout=_REQUEST_TIMEOUT_SECONDS,
                context=_SSL_CONTEXT,
            )
            raw_body, reusable = _execute_get(conn, request_target)
        payload = json.loads(raw_body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise MarketDataError(_("The market data provider is unavailable"))
        if reusable:
            _release_connection(host, conn)
            released = True
        return payload
    except MarketDataError:
        raise
    except (
        http.client.HTTPException,
        OSError,
        TimeoutError,
        EOFError,
        zlib.error,
        gzip.BadGzipFile,
        KeyError,
        ValueError,
    ) as exc:
        raise MarketDataError(_("The market data provider is unavailable")) from exc
    finally:
        if not released:
            conn.close()


def search(isin: str) -> dict[str, str]:
    payload = _get(
        "query2.finance.yahoo.com",
        "/v1/finance/search",
        {"q": isin, "quotesCount": 3, "newsCount": 0},
    )
    quotes = payload.get("quotes", [])
    if not quotes:
        raise MarketDataError(_("Instrument not found"))
    item = next((row for row in quotes if row.get("quoteType") == "MUTUALFUND"), quotes[0])
    return {"ticker": item["symbol"], "name": item.get("longname") or item.get("shortname", "")}


def chart(
    ticker: str,
    *,
    range_name: str = "1y",
    interval: str = "1d",
    start: str | None = None,
    end: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    params: dict[str, Any] = {"interval": interval}
    if start and end:
        params["period1"] = int(datetime.fromisoformat(start).replace(tzinfo=UTC).timestamp())
        params["period2"] = int(datetime.fromisoformat(end).replace(tzinfo=UTC).timestamp()) + 86400
    else:
        params["range"] = {
            "1m": "1mo",
            "3m": "3mo",
            "6m": "6mo",
            "1y": "1y",
            "2y": "2y",
            "max": "max",
        }.get(range_name, "1y")
    payload = _get(
        "query1.finance.yahoo.com", f"/v8/finance/chart/{quote(ticker, safe='')}", params
    )
    try:
        result = payload["chart"]["result"][0]
        quote_data = result["indicators"]["quote"][0]
    except (KeyError, IndexError, TypeError) as exc:
        raise MarketDataError(_("Unrecognized market data response")) from exc
    timestamps = result.get("timestamp", [])
    points = []
    intraday = interval.endswith("m") or interval.endswith("h")
    for index, timestamp in enumerate(timestamps):
        close = quote_data.get("close", [None] * len(timestamps))[index]
        if close is None:
            continue
        timestamp_value = datetime.fromtimestamp(timestamp, UTC)
        point = {
            "fecha": (
                timestamp_value.isoformat(timespec="minutes")
                if intraday
                else timestamp_value.date().isoformat()
            ),
            "precio": float(close),
        }
        for source, target in (
            ("open", "open"),
            ("high", "high"),
            ("low", "low"),
            ("close", "close"),
        ):
            values = quote_data.get(source, [])
            point[target] = (
                float(values[index])
                if index < len(values) and values[index] is not None
                else float(close)
            )
        points.append(point)
    return result.get("meta", {}), points


def quote_price(ticker: str) -> tuple[float, str]:
    meta, points = chart(ticker, range_name="3m")
    price = meta.get("regularMarketPrice") or meta.get("previousClose")
    if price is None and points:
        price = points[-1]["close"]
    if price is None:
        raise MarketDataError(_("Price unavailable"))
    return float(price), str(meta.get("currency") or "EUR")
