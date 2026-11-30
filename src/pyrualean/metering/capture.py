"""Meter Codex Responses requests with provider-specific request limits."""

from contextlib import ExitStack
from pathlib import Path

from .retrying_forwarder import RetryForwarder
from .usage_proxy import UsageProxy


class ProviderCapture:
    def __init__(self, origin: str, public: Path, upstream_headers: dict[str, str] | None = None,
                 *, retries: bool = True):
        self.stack = ExitStack()
        try:
            proxy = self.stack.enter_context(
                UsageProxy(
                    origin,
                    public / "metering",
                    request_limit=None,
                    responses_image_limit=50,
                )
            )
            relay = self.stack.enter_context(RetryForwarder(
                proxy.url, attempts=4 if retries else 1,
                read_timeout_s=proxy.read_timeout_s + 30,
                record_callback=lambda entry: proxy.entries.put(
                    (public / "relay.log", dict(entry), "a")),
                upstream_headers=upstream_headers))
            self.url = relay.url
        except BaseException:
            self.stack.close()
            raise

    def close(self) -> None:
        self.stack.close()
