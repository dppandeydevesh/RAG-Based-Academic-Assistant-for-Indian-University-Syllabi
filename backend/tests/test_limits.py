"""Tests for request-size, sign-in, and question limits."""

import asyncio
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from app.api.deps import get_generation_service, get_settings
from app.api.limits import (
    MAX_JSON_BODY_BYTES,
    BodySizeLimitMiddleware,
    Rule,
    SlidingWindowLimiter,
)
from app.auth.deps import require_student_or_admin
from app.auth.hasher import hash_password
from app.auth.models import AuthenticatedUser, UserRole
from app.auth.store import UserStore
from app.config import Settings
from app.generation.models import AskResponse
from app.main import app
from fastapi.testclient import TestClient

PASSWORD = "correct-test-password"


class _StubService:
    """Answer immediately, or block until released."""

    def __init__(self) -> None:
        self.calls = 0
        self.started = threading.Event()
        self.release = threading.Event()
        self.release.set()

    def answer(self, **kwargs) -> AskResponse:
        self.calls += 1
        self.started.set()
        assert self.release.wait(timeout=10)
        return AskResponse(query=kwargs["query"], answer="ok")


@pytest.fixture
def service() -> _StubService:
    return _StubService()


@pytest.fixture
def configure(tmp_path: Path, service: _StubService) -> Iterator:
    """Apply settings overrides to the app and return an unauthenticated client."""
    db_path = tmp_path / "limits.sqlite3"
    store = UserStore(db_path)
    store.create_user("student1", hash_password(PASSWORD), UserRole.STUDENT)
    store.create_user("student2", hash_password(PASSWORD), UserRole.STUDENT)
    store.close()

    def apply(**overrides) -> TestClient:
        settings = Settings(
            _env_file=None, sqlite_path=db_path, jwt_secret="test-only-secret" * 3, **overrides
        )
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_generation_service] = lambda: service
        return TestClient(app)

    yield apply
    for dependency in (get_settings, get_generation_service, require_student_or_admin):
        app.dependency_overrides.pop(dependency, None)


def _sign_in_as(username: str) -> None:
    user = AuthenticatedUser(username=username, role=UserRole.STUDENT, token_version=0)
    app.dependency_overrides[require_student_or_admin] = lambda: user


def _login(client: TestClient, password: str, username: str = "student1", **headers) -> int:
    return client.post(
        "/auth/login", json={"username": username, "password": password}, headers=headers
    ).status_code


# --- Request size -----------------------------------------------------------


@pytest.mark.parametrize("path", ["/ask", "/login", "/auth/login", "/auth/token", "/unknown"])
@pytest.mark.parametrize("chunked", [False, True])
def test_oversized_body_is_rejected_before_authentication(configure, path, chunked):
    body = b"x" * (MAX_JSON_BODY_BYTES + 1)

    response = configure().post(path, content=iter([body]) if chunked else body)

    assert response.status_code == 413
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_chunked_body_is_not_read_past_the_limit():
    sent = 0

    def endless() -> Iterator[bytes]:
        nonlocal sent
        for _ in range(100):
            sent += 1
            yield b"x" * 1024

    # TestClient joins generators itself, so drive the middleware directly.
    chunks = endless()
    statuses: list[int] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": next(chunks), "more_body": True}

    async def send(message: dict) -> None:
        if message["type"] == "http.response.start":
            statuses.append(message["status"])

    async def unreachable(*_args) -> None:
        raise AssertionError("oversized body reached the application")

    scope = {"type": "http", "path": "/ask", "headers": []}
    asyncio.run(BodySizeLimitMiddleware(unreachable, max_bytes=4096)(scope, receive, send))

    assert statuses == [413]
    assert sent == 5


def test_longest_valid_question_is_accepted_even_when_escaped(configure):
    client = configure()
    _sign_in_as("student1")
    body = '{"query": "' + "\\ud83d\\ude00" * 2000 + '"}'

    response = client.post("/ask", content=body, headers={"Content-Type": "application/json"})

    assert response.status_code == 200


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/login", '{"username": "\\ud800", "password": "secret-value"}'),
        ("/login", '{"password": "secret-value"}'),
        ("/ask", '{"query": "RSA", "score_threshold": NaN}'),
        ("/ask", '{"query": "RSA", "\\ud800": 1}'),
        ("/ask", '{"query": "RSA", "top_k": 11}'),
    ],
)
def test_invalid_input_returns_422_without_echoing_it(configure, path, body):
    client = configure()
    _sign_in_as("student1")

    response = client.post(path, content=body, headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"]
    assert "secret-value" not in response.text
    assert "input" not in response.json()["detail"][0]


# --- Sign-in ----------------------------------------------------------------


def test_login_is_blocked_after_repeated_failures_even_with_the_right_password(configure):
    client = configure(login_max_failures_per_ip=3)

    assert [_login(client, "wrong") for _ in range(4)] == [401, 401, 401, 429]
    response = client.post("/login", json={"username": "student2", "password": PASSWORD})
    assert response.status_code == 429
    assert 0 < int(response.headers["Retry-After"]) <= 15 * 60


def test_successful_logins_do_not_use_up_the_limit(configure):
    client = configure(login_max_failures_per_ip=2, login_max_failures_per_user=2)

    assert [_login(client, PASSWORD) for _ in range(5)] == [200] * 5


def test_username_limit_covers_aliases_case_and_unknown_accounts(configure):
    client = configure(login_max_failures_per_user=2)

    assert _login(client, "wrong", "Student1") == 401
    assert client.post("/login", json={"username": " STUDENT1 ", "password": "x"}).status_code == (
        401
    )
    assert _login(client, "wrong") == 429
    assert _login(client, PASSWORD, "student2") == 200
    assert [_login(client, "wrong", "nobody") for _ in range(3)] == [401, 401, 429]


def test_untrusted_proxy_address_is_not_used_to_lock_out_other_users(configure):
    client = configure(login_max_failures_per_ip=1)
    proxied = {"X-Forwarded-For": "203.0.113.9"}

    assert [_login(client, "wrong", **proxied) for _ in range(3)] == [401] * 3
    assert _login(client, PASSWORD, "student2", **proxied) == 200


def test_configured_client_ip_header_separates_callers(configure):
    client = configure(login_max_failures_per_ip=1, client_ip_header="CF-Connecting-IP")

    assert _login(client, "wrong", **{"CF-Connecting-IP": "203.0.113.1"}) == 401
    assert _login(client, "wrong", **{"CF-Connecting-IP": "203.0.113.1"}) == 429
    assert _login(client, PASSWORD, **{"CF-Connecting-IP": "203.0.113.2"}) == 200


# --- Questions --------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "message"),
    [({"ask_max_per_minute": 2}, "short time"), ({"ask_max_per_day": 2}, "daily question limit")],
)
def test_question_limits_are_per_account_and_stop_the_model_call(
    configure, service, overrides, message
):
    client = configure(**overrides)
    _sign_in_as("student1")
    statuses = [client.post("/ask", json={"query": "RSA"}).status_code for _ in range(2)]
    blocked = client.post("/ask", json={"query": "RSA"})

    assert statuses == [200, 200]
    assert blocked.status_code == 429
    assert message in blocked.json()["detail"]
    assert int(blocked.headers["Retry-After"]) > 0
    assert service.calls == 2

    _sign_in_as("student2")
    assert client.post("/ask", json={"query": "RSA"}).status_code == 200


def test_concurrent_questions_are_capped_and_slots_are_returned(configure, service):
    client = configure(ask_max_concurrent=1)
    _sign_in_as("student1")
    service.release.clear()
    first: list[int] = []
    thread = threading.Thread(
        target=lambda: first.append(client.post("/ask", json={"query": "RSA"}).status_code)
    )
    thread.start()
    try:
        assert service.started.wait(timeout=10)
        busy = client.post("/ask", json={"query": "RSA"})
    finally:
        service.release.set()
        thread.join(timeout=10)

    assert busy.status_code == 503
    assert busy.headers["Retry-After"] == "5"
    assert first == [200]
    assert client.post("/ask", json={"query": "RSA"}).status_code == 200


# --- Limiter ----------------------------------------------------------------


def test_sliding_window_recovers_and_rejected_events_are_not_counted():
    now = [0.0]
    limiter = SlidingWindowLimiter(clock=lambda: now[0])
    tight, loose = Rule("tight", 1, 10), Rule("loose", 2, 100)

    assert limiter.acquire([tight, loose]) is None
    assert limiter.acquire([tight, loose]) == 10
    now[0] = 10.0
    assert limiter.acquire([tight, loose]) is None
    assert limiter.acquire([loose]) == 90


def test_limiter_memory_is_bounded():
    limiter = SlidingWindowLimiter(max_keys=3)
    for index in range(10):
        limiter.acquire([Rule(str(index), 1, 60)])

    assert len(limiter._events) == 3


def test_parallel_acquisitions_never_exceed_the_limit():
    limiter = SlidingWindowLimiter()
    allowed: list[bool] = []
    threads = [
        threading.Thread(
            target=lambda: allowed.append(limiter.acquire([Rule("key", 5, 60)]) is None)
        )
        for _ in range(40)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert allowed.count(True) == 5
