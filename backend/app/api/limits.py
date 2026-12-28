"""In-process request-size, login, and question limits for a single API worker.

Counters live in memory: they reset on restart and are not shared between workers.
"""

import json
import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

from fastapi import HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings

# Fits a 2,000-character question even when every character is a 12-byte JSON escape.
MAX_JSON_BODY_BYTES = 32 * 1024
# /ingest authenticates first and then enforces its own file-size limit.
_UPLOAD_PATH = "/ingest"

LOGIN_WINDOW_SECONDS = 15 * 60
_DAY_SECONDS = 24 * 60 * 60
_MAX_TRACKED_KEYS = 10_000


class BodySizeLimitMiddleware:
    """Reject oversized bodies before FastAPI buffers, parses, or authenticates them."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_JSON_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == _UPLOAD_PATH:
            await self.app(scope, receive, send)
            return

        for name, value in scope["headers"]:
            if name == b"content-length" and value.isdigit() and int(value) > self.max_bytes:
                await self._reject(scope, receive, send)
                return

        # Count received bytes too: chunked requests carry no Content-Length.
        buffered: deque[Message] = deque()
        total = 0
        while True:
            message = await receive()
            buffered.append(message)
            if message["type"] != "http.request":
                break
            total += len(message.get("body", b""))
            if total > self.max_bytes:
                await self._reject(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        async def replay() -> Message:
            return buffered.popleft() if buffered else await receive()

        await self.app(scope, replay, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = Response(
            json.dumps({"detail": f"Request body exceeds {self.max_bytes // 1024} KB."}),
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            media_type="application/json",
            headers={"Connection": "close"},
        )
        await response(scope, receive, send)


async def validation_error_response(_request: Request, exc: Exception) -> Response:
    """Describe invalid input without echoing it back or failing on unencodable text."""
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    detail = [{key: error[key] for key in ("type", "loc", "msg")} for error in errors]
    return Response(
        json.dumps({"detail": detail}),  # ASCII escapes keep lone surrogates encodable.
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        media_type="application/json",
    )


@dataclass(frozen=True)
class Rule:
    """Allow at most `limit` events per `window` seconds for one key."""

    key: str
    limit: int
    window: float


@dataclass
class _Events:
    window: float
    times: deque[float] = field(default_factory=deque)


class SlidingWindowLimiter:
    """Thread-safe sliding-window counters with a bounded number of keys."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = _MAX_TRACKED_KEYS,
    ) -> None:
        self._clock = clock
        self._max_keys = max_keys
        self._lock = threading.Lock()
        self._events: OrderedDict[str, _Events] = OrderedDict()

    def acquire(self, rules: Sequence[Rule]) -> int | None:
        """Count one event against every rule, or return seconds to wait and count none."""
        with self._lock:
            now = self._clock()
            waits: list[float] = []
            for rule in rules:
                events = self._events.get(rule.key)
                if events is None:
                    continue
                while events.times and events.times[0] <= now - rule.window:
                    events.times.popleft()
                if len(events.times) >= rule.limit:
                    waits.append(events.times[-rule.limit] + rule.window - now)
            if waits:
                return max(1, math.ceil(max(waits)))
            for rule in rules:
                self._events.setdefault(rule.key, _Events(rule.window)).times.append(now)
                self._events.move_to_end(rule.key)
            while len(self._events) > self._max_keys:
                self._events.popitem(last=False)
            return None

    def release(self, rules: Sequence[Rule]) -> None:
        """Undo one counted event, for example after a successful login."""
        with self._lock:
            for rule in rules:
                events = self._events.get(rule.key)
                if events is not None and events.times:
                    events.times.pop()
                    if not events.times:
                        del self._events[rule.key]

    def reset(self) -> None:
        """Forget every counter."""
        with self._lock:
            self._events.clear()


login_limiter = SlidingWindowLimiter()
ask_limiter = SlidingWindowLimiter()
_active_asks = 0
_active_asks_lock = threading.Lock()


def client_ip(request: Request, settings: Settings) -> str | None:
    """Return the caller's address, or None when it cannot be trusted.

    Behind a proxy every caller shares the proxy's address, so limiting on it would let
    one attacker lock out everyone. A header is used only when explicitly configured.
    """
    if settings.client_ip_header is not None:
        return request.headers.get(settings.client_ip_header, "").strip()[:64] or None
    if "x-forwarded-for" in request.headers or request.client is None:
        return None
    return request.client.host


def start_login_attempt(request: Request, username: str, settings: Settings) -> list[Rule]:
    """Count a login attempt or raise 429; release the returned rules on success."""
    name = username.strip().casefold()
    rules = [Rule(f"user:{name}", settings.login_max_failures_per_user, LOGIN_WINDOW_SECONDS)]
    address = client_ip(request, settings)
    if address is not None:
        rules.append(
            Rule(f"ip:{address}", settings.login_max_failures_per_ip, LOGIN_WINDOW_SECONDS)
        )
    retry_after = login_limiter.acquire(rules)
    if retry_after is not None:
        raise _too_many("Too many failed sign-in attempts. Please try again later.", retry_after)
    return rules


@contextmanager
def question_slot(username: str, settings: Settings) -> Iterator[None]:
    """Hold one concurrent question slot and count it against the user's quotas."""
    global _active_asks
    with _active_asks_lock:
        if _active_asks >= settings.ask_max_concurrent:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The assistant is busy. Please try again in a few seconds.",
                headers={"Retry-After": "5"},
            )
        _active_asks += 1
    try:
        minute = Rule(f"minute:{username}", settings.ask_max_per_minute, 60)
        day = Rule(f"day:{username}", settings.ask_max_per_day, _DAY_SECONDS)
        retry_after = ask_limiter.acquire([minute, day])
        if retry_after is not None:
            message = (
                "The daily question limit for this account has been reached."
                if retry_after > minute.window
                else "Too many questions in a short time. Please wait a minute and try again."
            )
            raise _too_many(message, retry_after)
        yield
    finally:
        with _active_asks_lock:
            _active_asks -= 1


def _too_many(message: str, retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=message,
        headers={"Retry-After": str(retry_after)},
    )
