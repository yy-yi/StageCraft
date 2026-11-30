"""Responses/Messages API proxy with content-free usage records.

Requests within the configured image limit and upstream responses retain their entity bytes;
HTTP hop-by-hop framing is handled by the proxy. Credentials and full bodies are
never written to disk. Missing tokens remain null, including unfinished streams.
The returned url retains the upstream base path, e.g. /openai/v1.
"""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import zlib
from collections import Counter
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

import requests
import zstandard
from requests.utils import get_environ_proxies
from urllib3.exceptions import HTTPError

HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "proxy-connection",
    }
)
TERMINAL_EVENTS = frozenset({"response.completed", "response.incomplete", "response.failed"})


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _content_types(value) -> Counter:
    counts = Counter()
    if isinstance(value, dict):
        kind = value.get("type")
        if isinstance(kind, str):
            counts[kind] += 1
        items = value.values()
    elif isinstance(value, list):
        items = value
    else:
        return counts
    for item in items:
        counts.update(_content_types(item))
    return counts


def _prepare_request(body: bytes, image_limit: int | None) -> tuple[bytes, dict]:
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    reasoning = payload.get("reasoning")
    reasoning = reasoning if isinstance(reasoning, dict) else {}
    anthropic = "messages" in payload
    inputs = payload.get("messages", []) if anthropic else payload.get("input", [])
    roles = (
        Counter(
            item["role"]
            for item in inputs
            if isinstance(item, dict) and isinstance(item.get("role"), str)
        )
        if isinstance(inputs, list)
        else Counter()
    )
    tools = payload.get("tools", [])
    content_types = _content_types(inputs)
    removed = 0
    if image_limit is not None and content_types["input_image"] > image_limit:
        # Retain the most recent images across both message and tool-result items.
        # Replacing just the image part also keeps image-only tool outputs nonempty.
        for item in inputs:
            if not isinstance(item, dict):
                continue
            parts = item.get("output") if item.get("type") == "function_call_output" else item.get("content")
            if not isinstance(parts, list):
                continue
            for index, part in enumerate(parts):
                if content_types["input_image"] - removed <= image_limit:
                    break
                if isinstance(part, dict) and part.get("type") == "input_image":
                    parts[index] = {"type": "input_text", "text": "[Earlier image omitted to fit the request image limit.]"}
                    removed += 1
        if removed:
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    metadata = {
        "model": payload.get("model"),
        "reasoning_effort": reasoning.get("effort"),
        "tools_count": len(tools) if isinstance(tools, list) else None,
        "roles": dict(roles),
        "input_image_count": content_types["input_image"] + content_types["image"] - removed,
        "omitted_image_count": removed,
        "input_item_types": dict(
            Counter(item.get("type", "message") for item in inputs if isinstance(item, dict))
        )
        if isinstance(inputs, list)
        else {},
        "has_previous_response_id": bool(payload.get("previous_response_id")),
        "has_conversation": bool(payload.get("conversation")),
        "stream": payload.get("stream"),
    }
    if anthropic:
        output_config = payload.get("output_config")
        output_config = output_config if isinstance(output_config, dict) else {}
        thinking = payload.get("thinking")
        thinking = thinking if isinstance(thinking, dict) else {}
        if payload.get("system"):
            roles["system"] += 1
        metadata.update(
            protocol="anthropic_messages",
            roles=dict(roles),
            system_present=bool(payload.get("system")),
            reasoning_effort=output_config.get("effort"),
            thinking_type=thinking.get("type"),
            tool_block_types={name: content_types[name] for name in ("tool_use", "tool_result")},
        )
    return body, metadata


def _tokens(response: dict | None) -> dict:
    usage = response.get("usage") if response else None
    usage = usage if isinstance(usage, dict) else None
    details = usage or {}
    inputs = details.get("input_tokens_details") or {}
    outputs = details.get("output_tokens_details") or {}
    inputs = inputs if isinstance(inputs, dict) else {}
    outputs = outputs if isinstance(outputs, dict) else {}
    fields = {
        "input_tokens": details.get("input_tokens", details.get("prompt_tokens")),
        "output_tokens": details.get("output_tokens", details.get("completion_tokens")),
        "total_tokens": details.get("total_tokens"),
        "cached_tokens": inputs.get("cached_tokens"),
        "reasoning_tokens": outputs.get("reasoning_tokens"),
    }
    writes = inputs.get("cache_write_tokens")
    if writes is None:
        writes = details.get("cache_write_tokens")
    if writes is None:
        writes = details.get("cache_creation_input_tokens")
    fields["cache_write_tokens"] = writes
    anthropic = response is not None and response.get("type") == "message"
    if anthropic:
        fields["cached_tokens"] = details.get("cache_read_input_tokens")
        fields["cache_write_tokens"] = details.get("cache_creation_input_tokens")
    fields = {
        name: value
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0
        else None
        for name, value in fields.items()
    }
    if anthropic:
        counts = [fields[name] for name in ("input_tokens", "cached_tokens", "cache_write_tokens")]
        fields["input_tokens"] = sum(counts) if all(value is not None for value in counts) else None
        counts = [fields["input_tokens"], fields["output_tokens"]]
        fields["total_tokens"] = sum(counts) if all(value is not None for value in counts) else None
    return {
        "usage": usage,
        **fields,
        "usage_missing": any(
            fields[name] is None for name in ("input_tokens", "output_tokens", "total_tokens")
        ),
    }


class _UsageParser:
    """Inspect a separate copy while the response's original bytes are forwarded."""

    def __init__(self, content_type: str, encoding: str):
        self.sse = "text/event-stream" in content_type.lower()
        self.buffer, self.event_lines = bytearray(), []
        self.response, self.terminal_event, self.error = None, None, None
        self.content_seen = False
        self.anthropic = False
        self.decoder = None
        if encoding in ("gzip", "deflate"):
            self.decoder = zlib.decompressobj(31 if encoding == "gzip" else zlib.MAX_WBITS)
        elif encoding == "zstd":
            self.decoder = zstandard.ZstdDecompressor().decompressobj()
        elif encoding not in ("", "identity"):
            self.error = "unsupported_content_encoding"

    def feed(self, chunk: bytes) -> None:
        if self.error is not None:
            return
        if self.decoder is not None:
            try:
                chunk = self.decoder.decompress(chunk)
            except (zlib.error, zstandard.ZstdError):
                self.error = "content_decoding_error"
                return
        self.buffer.extend(chunk)
        if not self.sse:
            return
        while b"\n" in self.buffer:
            line, _, remaining = self.buffer.partition(b"\n")
            self.buffer = bytearray(remaining)
            line = line.rstrip(b"\r")
            if line:
                self.event_lines.append(bytes(line))
            else:
                self._event()
                self.event_lines.clear()

    def _event(self) -> None:
        if self.error is not None:
            return
        data = b"\n".join(
            line[5:].lstrip(b" ") for line in self.event_lines if line.startswith(b"data:")
        )
        if not data or data == b"[DONE]":
            return
        try:
            payload = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            self.error = "invalid_sse_json"
            return
        if not isinstance(payload, dict):
            return
        event = payload.get("type")
        if event is None:
            names = [
                line[6:].strip().decode("utf-8", errors="replace")
                for line in self.event_lines
                if line.startswith(b"event:")
            ]
            event = names[-1] if names else None
        if event in ("response.output_text.delta", "response.refusal.delta",
                     "response.function_call_arguments.delta", "content_block_delta"):
            delta = payload.get("delta")
            if isinstance(delta, dict):
                delta = delta.get("text") or delta.get("partial_json") or delta.get("thinking")
            self.content_seen = self.content_seen or bool(delta)
        if event in TERMINAL_EVENTS:
            response = payload.get("response")
            if isinstance(response, dict):
                self.response, self.terminal_event = response, event
        elif payload.get("object") == "chat.completion.chunk" and payload.get("usage"):
            self.response = payload
        elif event == "message_start":
            self.anthropic = True
            self.response = {**payload["message"], "status": "in_progress"}
        elif event == "message_delta" and self.response is not None:
            self.response.setdefault("usage", {}).update(payload.get("usage") or {})
            delta = payload.get("delta") or {}
            for name in ("stop_reason", "stop_sequence"):
                if name in delta:
                    self.response[name] = delta[name]
        elif event == "message_stop" and self.anthropic and self.response is not None:
            self.response["status"] = "completed"
            self.terminal_event = event
        elif event == "error":
            self.anthropic = True
            self.response = {
                **(self.response or {}),
                "status": "failed",
                "error": payload.get("error"),
            }
            self.error, self.terminal_event = "anthropic_error", event

    def finish(self) -> None:
        if self.sse:
            if self.buffer:
                self.event_lines.append(bytes(self.buffer).rstrip(b"\r"))
            if self.event_lines:
                self._event()
            return
        if self.error is not None:
            return
        try:
            response = json.loads(self.buffer)
        except (ValueError, UnicodeDecodeError):
            self.error = "invalid_response_json"
            return
        if isinstance(response, dict):
            self.response = response
            if response.get("type") == "message":
                self.anthropic = True
                self.response["status"] = "completed"
            elif response.get("type") == "error":
                self.anthropic = True
                self.response["status"] = "failed"
                self.error, self.terminal_event = "anthropic_error", "error"
        else:
            self.error = "response_not_object"


class UsageProxy:
    """Own a transparent metering proxy; None disables the optional request cap."""

    def __init__(
        self,
        upstream_base_url: str,
        output: Path,
        port: int = 0,
        request_limit: int | None = 96,
        read_timeout_s: float = 600,
        responses_image_limit: int | None = None,
    ):
        upstream = urlsplit(upstream_base_url)
        if (
            upstream.scheme not in ("http", "https")
            or not upstream.netloc
            or upstream.query
            or upstream.fragment
        ):
            raise ValueError("Upstream base must be an HTTP(S) URL without query/fragment")
        if request_limit is not None and (type(request_limit) is not int or request_limit < 0):
            raise ValueError("request_limit must be a nonnegative integer or None")
        if read_timeout_s <= 0:
            raise ValueError("read_timeout_s must be positive")
        self.responses_image_limit = responses_image_limit
        self.origin = upstream.scheme + "://" + upstream.netloc
        self.read_timeout_s = read_timeout_s
        self.output = Path(output).resolve()
        self.output.mkdir(parents=True, exist_ok=False)
        self.request_limit, self.admitted, self.sequence = request_limit, 0, 0
        self.lock = threading.Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", port), _ProxyHandler)
        self.server.daemon_threads = False
        self.server.proxy = self
        self.url = f"http://127.0.0.1:{self.server.server_port}" + upstream.path.rstrip("/")
        self.thread = None
        self.entries = queue.Queue()
        self.write_error = None
        self.writer = threading.Thread(target=self._write_entries, daemon=True)
        self.writer.start()

    def _write_entries(self) -> None:
        while True:
            entry = self.entries.get()
            if entry is None:
                return
            path, record, mode = entry
            try:
                with path.open(mode) as stream:
                    stream.write(json.dumps(record, allow_nan=False) + "\n")
            except (OSError, TypeError, ValueError) as error:
                self.write_error = error

    def _record(self, name: str, record: dict, mode: str = "a") -> None:
        self.entries.put((self.output / name, record, mode))

    def start(self) -> Self:
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def close(self) -> None:
        if self.thread is not None:
            self.server.shutdown()
            self.thread.join()
        self.server.server_close()
        self.entries.put(None)
        self.writer.join()
        if self.write_error is not None:
            raise OSError("Failed to write metering records") from self.write_error

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def _begin(self, body: bytes, image_limit: int | None = None) -> tuple[dict, bool, bytes]:
        body, metadata = _prepare_request(body, image_limit)
        with self.lock:
            self.sequence += 1
            admitted = self.request_limit is None or self.admitted < self.request_limit
            self.admitted += int(admitted)
            session_path = self.output.parent / "session/session.json"
            if session_path.exists():
                try:
                    session = json.loads(session_path.read_text())
                    phase = "action_planning" if session["ready_for_planning"] else "scene_modeling"
                except (OSError, ValueError, KeyError):
                    phase = "mixed_or_unknown"
            else:
                phase = "mixed_or_unknown"
            record = {
                "event": "request_started",
                "request_id": self.sequence,
                "usage_phase": phase,
                "usage_phase_basis": "session_state_at_request_start",
                "started_at": _utc_now(),
                "request_model": metadata["model"],
                "reasoning_effort": metadata["reasoning_effort"],
                "request_input_bytes": len(body),
                "input_image_count": metadata["input_image_count"],
                "omitted_image_count": metadata["omitted_image_count"],
                "stream_requested": metadata["stream"],
                "coverage": "requests_through_usage_proxy_only",
            }
            if "thinking_type" in metadata:
                record["thinking_type"] = metadata["thinking_type"]
            self._record("usage.jsonl", record)
            if self.sequence == 1:
                self._record("first_request_metadata.json", metadata, "w")
        return record, admitted, body

    def _finish(
        self,
        start: dict,
        admitted: bool,
        began: float,
        status: int | None,
        parser: _UsageParser | None,
        complete: bool,
        error: str | None,
        secrets: list[str],
    ) -> None:
        response = parser.response if parser is not None else None
        response = response or {}
        upstream_error = response.get("error")
        if isinstance(upstream_error, dict):
            encoded = json.dumps(
                {
                    key: upstream_error[key]
                    for key in ("message", "type", "code", "param")
                    if key in upstream_error
                },
                ensure_ascii=False,
            )
            for secret in secrets:
                encoded = encoded.replace(secret, "[REDACTED]")
                encoded = encoded.replace(json.dumps(secret)[1:-1], "[REDACTED]")
            upstream_error = json.loads(encoded)
        else:
            upstream_error = None
        record = {
            "event": "request_finished",
            "request_id": start["request_id"],
            "usage_phase": start["usage_phase"],
            "usage_phase_basis": start["usage_phase_basis"],
            "ended_at": _utc_now(),
            "latency_s": time.monotonic() - began,
            "timing_scope": "provider_attempt",
            "stream_requested": start["stream_requested"],
            "coverage": start["coverage"],
            "http_status": status,
            "upstream_attempted": admitted,
            "request_model": start["request_model"],
            "reasoning_effort": start["reasoning_effort"],
            "model": response.get("model"),
            "service_tier": response.get("service_tier"),
            "response_id": response.get("id"),
            "response_status": response.get("status"),
            "response_type": response.get("type"),
            "stop_reason": response.get("stop_reason"),
            "terminal_event": parser.terminal_event if parser else None,
            "stream_complete": complete,
            "error": error or (parser.error if parser else None),
            "upstream_error": upstream_error,
            **_tokens(response),
        }
        known = [record[name] is not None for name in ("input_tokens", "output_tokens", "total_tokens")]
        record["usage_completeness"] = "complete" if all(known) else "partial" if any(known) else "unknown"
        if parser is not None and parser.anthropic and parser.sse:
            record["stream_complete"] = complete and parser.terminal_event in (
                "message_stop",
                "error",
            )
        if "thinking_type" in start:
            record["thinking_type"] = start["thinking_type"]
        self._record("usage.jsonl", record)


class _ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, message_format: str, *args) -> None:
        """Avoid default URLs/headers in console logs."""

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

    def _forward(self) -> None:
        proxy = self.server.proxy
        body = self._body()
        image_limit = None
        if self.command == "POST" and urlsplit(self.path).path.rstrip("/").endswith("/responses"):
            image_limit = proxy.responses_image_limit
        start, admitted, body = proxy._begin(body, image_limit)
        began = time.monotonic()
        parser, status, complete, error = None, None, False, None
        self.close_connection = True
        if not admitted:
            data = b'{"error":{"type":"request_budget_exhausted","code":"request_limit"}}'
            try:
                self.send_response(429)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)
            finally:
                proxy._finish(start, False, began, 429, None, True, "request_limit", [])
            return
        excluded = HOP_HEADERS | {
            item.strip().lower() for item in self.headers.get("Connection", "").split(",")
        }
        headers = {
            key: value
            for key, value in self.headers.items()
            if key.lower() not in excluded | {"host", "content-length"}
        }
        secrets = [
            value
            for name, value in os.environ.items()
            if value and re.search(r"TOKEN|API_KEY|APP_KEY|PASSWORD|SECRET", name, re.IGNORECASE)
        ]
        for name, value in self.headers.items():
            if value and name.lower() in (
                "authorization",
                "proxy-authorization",
                "api-key",
                "x-api-key",
                "x-app-key",
                "cookie",
            ):
                secrets.extend([value, value.split()[-1]])
        sent_headers, disconnected = False, False
        try:
            hostname = urlsplit(proxy.origin).hostname
            local = hostname in ("127.0.0.1", "::1", "localhost")
            proxies = ({"http": "", "https": "", "all": ""} if local
                       else get_environ_proxies(proxy.origin + self.path))
            if not proxies:
                proxies = {"http": None, "https": None}
            with requests.request(
                self.command,
                proxy.origin + self.path,
                data=body,
                headers=headers,
                proxies=proxies,
                stream=True,
                allow_redirects=False,
                timeout=(120, proxy.read_timeout_s),
            ) as response:
                status = response.status_code
                parser = _UsageParser(
                    response.headers.get("Content-Type", ""),
                    response.headers.get("Content-Encoding", "").lower(),
                )
                self.send_response_only(status)
                excluded = HOP_HEADERS | {
                    item.strip().lower()
                    for item in response.headers.get("Connection", "").split(",")
                }
                for key, value in response.raw.headers.iteritems():
                    if key.lower() not in excluded:
                        self.send_header(key, value)
                self.send_header("Connection", "close")
                self.end_headers()
                sent_headers = True
                while chunk := response.raw.read1(65536, decode_content=False):
                    parser.feed(chunk)
                    if not disconnected:
                        try:
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        except (BrokenPipeError, ConnectionResetError):
                            disconnected = True
                parser.finish()
                complete = True
        except (requests.RequestException, HTTPError, OSError) as failure:
            error = type(failure).__name__
            exception_types = []
            cause = failure
            while cause is not None:
                exception_types.append(type(cause).__name__)
                cause = cause.__cause__ or cause.__context__
            proxy._record("transport_errors.jsonl", {
                "request_id": start["request_id"], "exception_types": exception_types,
            })
            if not sent_headers:
                self.send_response(502)
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
        finally:
            proxy._finish(start, admitted, began, status, parser, complete, error, secrets)

    do_GET = _forward
    do_POST = _forward
    do_PUT = _forward
    do_PATCH = _forward
    do_DELETE = _forward
    do_OPTIONS = _forward
    do_HEAD = _forward
