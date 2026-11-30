"""Local relay that replays gateway-transient failures before codex sees them.

Some compatible gateways return transient HTTP failures or rate-limit
errors inside HTTP 200 Responses streams. The relay retries failures before
forwarding a response, then streams successful SSE bytes unchanged. Entities
and credentials are never logged; only content-free attempt records are written.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit
from uuid import uuid4

import requests
from requests.utils import get_environ_proxies
from urllib3.exceptions import HTTPError

from .usage_proxy import _UsageParser

RETRYABLE_STATUSES = frozenset({408, 425, 429, 502, 503, 504})
TRANSIENT_ERROR_CODE = "bad_response_status_code"
RATE_LIMIT_ERROR_CODE = "rate_limit_exceeded"
KNOWN_ERROR_CODES = frozenset(
    {
        TRANSIENT_ERROR_CODE,
        RATE_LIMIT_ERROR_CODE,
        "invalid_request_error",
        "server_error",
        "overloaded_error",
        "authentication_error",
        "permission_error",
        "context_length_exceeded",
        "invalid_encrypted_content",
    }
)
UPSTREAM_TIMEOUT_S = (30.0, 360.0)  # connect, read idle
RESPONSE_TIMEOUT_MARGIN_S = 30.0
EXCLUDED_REQUEST_HEADERS = frozenset({"host", "content-length", "transfer-encoding"})
EXCLUDED_RESPONSE_HEADERS = frozenset(
    {"connection", "keep-alive", "transfer-encoding", "proxy-connection"}
)


class _StreamParser(_UsageParser):
    def __init__(self, content_type, encoding):
        super().__init__(content_type, encoding)
        self.events_seen = 0
        self.first_error = None

    def _event(self):
        super()._event()
        if any(line.startswith(b"data:") for line in self.event_lines):
            self.events_seen += 1
            if self.events_seen == 1:
                error = (self.response or {}).get("error")
                if isinstance(error, dict):
                    self.first_error = error.get("code") or error.get("type")


class RetryForwarder:
    """Own a 127.0.0.1 relay in front of an HTTP(S) origin."""

    def __init__(
        self,
        origin_url: str,
        attempts: int = 4,
        backoff_s: float = 45.0,
        log_path: Path | None = None,
        upstream_headers: dict[str, str] | None = None,
        record_callback=None,
        read_timeout_s: float = UPSTREAM_TIMEOUT_S[1],
    ):
        upstream = urlsplit(origin_url)
        if (
            upstream.scheme not in ("http", "https")
            or not upstream.netloc
            or upstream.query
            or upstream.fragment
        ):
            raise ValueError("Origin must be an HTTP(S) URL without query/fragment")
        if attempts < 1 or backoff_s < 0:
            raise ValueError("attempts must be >= 1 and backoff_s nonnegative")
        self.origin = upstream.scheme + "://" + upstream.netloc
        self.upstream_headers = upstream_headers or {}
        self.attempts, self.backoff_s = attempts, backoff_s
        self.timeout = (UPSTREAM_TIMEOUT_S[0], read_timeout_s)
        # Idle-timeout envelope for downstream readers, not a hard total deadline:
        # upstream SSE progress can keep an individual attempt alive longer.
        self.response_timeout_s = (
            attempts * sum(self.timeout)
            + (attempts - 1) * backoff_s
            + RESPONSE_TIMEOUT_MARGIN_S
        )
        self.log_path = Path(log_path) if log_path else None
        self.record_callback = record_callback
        self.lock = threading.Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _RelayHandler)
        self.server.daemon_threads = False
        self.server.relay = self
        self.url = f"http://127.0.0.1:{self.server.server_port}" + upstream.path.rstrip("/")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> Self:
        self.thread.start()
        return self

    def close(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def record(self, entry: dict) -> None:
        """Persist timing and error metadata without request or response bodies."""
        if self.record_callback is not None:
            self.record_callback(entry)
            return
        if self.log_path is None:
            return
        with self.lock, self.log_path.open("a") as stream:
            stream.write(json.dumps(entry) + "\n")


class _RelayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, message_format, *args) -> None:
        """Keep request lines out of console logs."""

    def _read_stream(self, response, first, parser, started, entry):
        chunks = [first] if first else []
        last_chunk_at = time.monotonic() if first else None
        parser.feed(first)
        while chunk := response.raw.read1(65536, decode_content=False):
            now = time.monotonic()
            if parser.sse and last_chunk_at is not None:
                gap = now - last_chunk_at
                previous_gap = entry["max_stream_chunk_gap_s"]
                entry["max_stream_chunk_gap_s"] = (
                    gap if previous_gap is None else max(previous_gap, gap)
                )
            last_chunk_at = now
            chunks.append(chunk)
            parser.feed(chunk)
            if parser.content_seen and entry["first_content_elapsed_s"] is None:
                entry["first_content_elapsed_s"] = now - started
        return b"".join(chunks)

    def _send_headers(self, response):
        self.send_response_only(response.status_code)
        for key, value in response.headers.items():
            if key.lower() not in EXCLUDED_RESPONSE_HEADERS:
                self.send_header(key, value)
        self.send_header("Connection", "close")
        self.end_headers()

    def _stream_sse(self, response, first, parser, started, entry):
        buffered = bytearray(first)
        parser.feed(first)
        last_chunk_at = time.monotonic() if first else None
        sent = False
        for chunk in iter(lambda: response.raw.read1(65536, decode_content=False), b""):
            now = time.monotonic()
            if last_chunk_at is not None:
                gap = now - last_chunk_at
                previous = entry["max_stream_chunk_gap_s"]
                entry["max_stream_chunk_gap_s"] = gap if previous is None else max(previous, gap)
            last_chunk_at = now
            parser.feed(chunk)
            if parser.content_seen and entry["first_content_elapsed_s"] is None:
                entry["first_content_elapsed_s"] = now - started
            if sent:
                self.wfile.write(chunk)
                self.wfile.flush()
                entry["response_body_bytes"] += len(chunk)
                continue
            buffered.extend(chunk)
            if parser.events_seen:
                if parser.first_error == RATE_LIMIT_ERROR_CODE:
                    buffered.extend(response.raw.read(decode_content=False))
                    return bytes(buffered), False
                self._send_headers(response)
                entry["headers_forwarded"] = True
                self.wfile.write(buffered)
                self.wfile.flush()
                entry["response_body_bytes"] = len(buffered)
                sent = True
        if not sent:
            if (not parser.events_seen and
                    self._error_code(response, bytes(buffered)) == RATE_LIMIT_ERROR_CODE):
                return bytes(buffered), False
            self._send_headers(response)
            entry["headers_forwarded"] = True
            self.wfile.write(buffered)
            self.wfile.flush()
            entry["response_body_bytes"] = len(buffered)
        return b"", True

    def _body(self) -> bytes:
        if self.headers.get("Transfer-Encoding", "").lower() != "chunked":
            return self.rfile.read(int(self.headers.get("Content-Length", 0)))
        chunks = []
        while True:
            size = int(self.rfile.readline().split(b";", 1)[0], 16)
            if size == 0:
                while self.rfile.readline().strip():
                    pass
                return b"".join(chunks)
            chunks.append(self.rfile.read(size))
            if self.rfile.read(2) != b"\r\n":
                raise ValueError("Invalid HTTP chunk boundary")

    def _error_code(self, response: requests.Response, body: bytes) -> str | None:
        # Gateway 400 errors can be bare JSON mislabeled as event streams.
        content_type = (
            "application/json"
            if response.status_code == 400
            else response.headers.get("Content-Type", "")
        )
        parser = _UsageParser(content_type, response.headers.get("Content-Encoding", "").lower())
        for start in range(0, len(body), 65536):
            parser.feed(body[start : start + 65536])
        parser.finish()
        error = (parser.response or {}).get("error")
        if not isinstance(error, dict):
            return None
        code = error.get("code") or error.get("type")
        return (
            code
            if isinstance(code, str) and code in KNOWN_ERROR_CODES
            else "unrecognized_upstream_error"
        )

    def _transport_error(self, error: BaseException, stage: str) -> dict:
        types, errno_values, seen, cause = [], [], set(), error
        while cause is not None and id(cause) not in seen:
            seen.add(id(cause))
            types.append(type(cause).__name__)
            if isinstance(cause, OSError) and isinstance(cause.errno, int):
                errno_values.append(cause.errno)
            cause = (
                cause.__cause__
                or cause.__context__
                or getattr(cause, "reason", None)
                or next((part for part in cause.args if isinstance(part, BaseException)), None)
            )
            if not isinstance(cause, BaseException):
                break
        return {
            "outcome": "transport_error",
            "failure_stage": stage,
            "exception_type": type(error).__name__,
            "exception_types": types,
            "errno_values": errno_values,
            "retryable": True,
        }

    def _finish_response(self, response, buffered):
        if response is None:
            self.send_response(502)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        try:
            self.send_response_only(response.status_code)
            for key, value in response.headers.items():
                if key.lower() not in EXCLUDED_RESPONSE_HEADERS | {"content-length"}:
                    self.send_header(key, value)
            self.send_header("Connection", "close")
            self.send_header("Content-Length", str(len(buffered)))
            self.end_headers()
            self.wfile.write(buffered)
        finally:
            response.close()

    def _relay(self) -> None:
        relay = self.server.relay
        body = self._body()
        self.close_connection = True
        headers = {
            key: value
            for key, value in self.headers.items()
            if key.lower() not in EXCLUDED_REQUEST_HEADERS
        }
        headers.update(relay.upstream_headers)
        response, buffered = None, None
        # Keep ambient proxying for external origins but never route loopback
        # peers through it — the proxying chain sits on this same host.
        hostname = urlsplit(relay.origin).hostname
        local = hostname in ("127.0.0.1", "::1", "localhost")
        proxies = ({"http": "", "https": "", "all": ""} if local
                   else get_environ_proxies(relay.origin + self.path))
        if not proxies:
            # An empty mapping merges away against ambient proxies in newer
            # requests; explicit None entries are what actually disables them.
            proxies = {"http": None, "https": None}
        request_id = uuid4().hex
        for attempt in range(1, relay.attempts + 1):
            started = time.monotonic()
            entry = {
                "relay_request_id": request_id,
                "attempt": attempt,
                "started_at": datetime.now(UTC).isoformat(),
                "status": None,
                "headers_elapsed_s": None,
                "first_byte_elapsed_s": None,
                "first_content_elapsed_s": None,
                "max_stream_chunk_gap_s": None,
                "headers_forwarded": False,
                "response_body_bytes": 0,
                "timing_scope": "upstream_attempt_entity_bytes_and_parsed_sse_content",
                "connect_timeout_s": UPSTREAM_TIMEOUT_S[0],
                "read_idle_timeout_s": relay.timeout[1],
            }
            relay.record({"event": "attempt_started", **entry})
            stage = "connect_and_response_headers"
            try:
                response = requests.request(
                    self.command,
                    relay.origin + self.path,
                    data=body,
                    headers=headers,
                    stream=True,
                    allow_redirects=False,
                    proxies=proxies,
                    timeout=relay.timeout,
                )
                entry["status"] = response.status_code
                entry["headers_elapsed_s"] = time.monotonic() - started
                relay.record(
                    {
                        "event": "response_headers",
                        "relay_request_id": request_id,
                        "attempt": attempt,
                        "status": response.status_code,
                        "elapsed_s": entry["headers_elapsed_s"],
                        "at": datetime.now(UTC).isoformat(),
                    }
                )
                stage = "response_first_byte"
                # A gateway can return rate-limit errors inside a 200 SSE body.
                # Inspect a copy before exposing it, retaining compressed bytes
                # so Content-Encoding and the surviving entity stay unchanged.
                first = response.raw.read(1, decode_content=False)
                parser = _StreamParser(response.headers.get("Content-Type", ""),
                                       response.headers.get("Content-Encoding", "").lower())
                if first:
                    entry["first_byte_elapsed_s"] = time.monotonic() - started
                    relay.record(
                        {
                            "event": "response_first_byte",
                            "relay_request_id": request_id,
                            "attempt": attempt,
                            "elapsed_s": entry["first_byte_elapsed_s"],
                            "at": datetime.now(UTC).isoformat(),
                        }
                    )
                stage = "response_body"
                if response.status_code == 200 and parser.sse:
                    buffered, streamed = self._stream_sse(response, first, parser, started, entry)
                    if streamed:
                        error = (parser.response or {}).get("error")
                        code = (error.get("code") or error.get("type")
                                if isinstance(error, dict) else None)
                        if code and (not isinstance(code, str) or code not in KNOWN_ERROR_CODES):
                            code = "unrecognized_upstream_error"
                        outcome = "upstream_error_response" if error else "response_received"
                        entry.update(error_code=code, retryable=False, outcome=outcome)
                        response.close()
                        return
                else:
                    buffered = self._read_stream(response, first, parser, started, entry)
                error_code = self._error_code(response, buffered)
                status = response.status_code
                retryable = (
                    status in RETRYABLE_STATUSES
                    or status == 400
                    and error_code in {TRANSIENT_ERROR_CODE, "invalid_encrypted_content"}
                    or status == 200
                    and error_code == RATE_LIMIT_ERROR_CODE
                )
                outcome = (
                    "retryable_response"
                    if retryable
                    else "upstream_error_response"
                    if status >= 400 or error_code
                    else "response_received"
                )
                entry.update(
                    error_code=error_code,
                    response_body_bytes=len(buffered),
                    retryable=retryable,
                    outcome=outcome,
                )
                if not retryable:
                    break
                response.close()
                response, buffered = None, None
            except (requests.RequestException, HTTPError, OSError) as error:
                if response is not None:
                    response.close()
                entry.update(self._transport_error(error, stage))
                if entry["headers_forwarded"]:
                    entry["retryable"] = False
                    return
                response, buffered = None, None
            finally:
                entry.update(
                    event="attempt_finished",
                    ended_at=datetime.now(UTC).isoformat(),
                    elapsed_s=time.monotonic() - started,
                )
                relay.record(entry)
            if attempt < relay.attempts:
                # The gateway rejects immediate replays of the same request;
                # one delayed by roughly a minute is what historically lands.
                time.sleep(relay.backoff_s)
        self._finish_response(response, buffered)

    do_GET = _relay
    do_POST = _relay
    do_PUT = _relay
    do_PATCH = _relay
    do_DELETE = _relay
    do_OPTIONS = _relay
    do_HEAD = _relay
