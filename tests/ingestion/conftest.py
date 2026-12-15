import time
from collections.abc import Iterator
from types import SimpleNamespace

import httpx
import pytest

from sejm.ingestion import client as client_module
from sejm.ingestion.client import SejmApiClient
from tests.ingestion.fakes import FakeApi, VirtualClock


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's own settings out of the tests."""
    for var in (
        client_module.PROXY_URL_ENV_VAR,
        client_module.APP_NAME_ENV_VAR,
        client_module.APP_URL_ENV_VAR,
        client_module.CONTACT_EMAIL_ENV_VAR,
    ):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> VirtualClock:
    """Virtual time for the client, its retries (tenacity) and its rate limit (ratelimit)."""
    clock = VirtualClock()
    monkeypatch.setattr(
        client_module, "time", SimpleNamespace(monotonic=clock.monotonic)
    )
    monkeypatch.setattr(client_module, "datetime", SimpleNamespace(now=clock.now))
    monkeypatch.setattr(time, "sleep", clock.sleep)
    # The limiter outlives a test: start each one with nothing used up.
    limiter = client_module._sync_rate_limit
    monkeypatch.setattr(limiter, "clock", clock.monotonic)
    monkeypatch.setattr(limiter, "last_reset", float("-inf"))
    monkeypatch.setattr(limiter, "num_calls", 0)
    return clock


@pytest.fixture(autouse=True)
def api(monkeypatch: pytest.MonkeyPatch, clock: VirtualClock) -> FakeApi:
    """The fake Sejm API. Autouse: no test here can reach the real one through httpx."""
    api = FakeApi(clock)

    def handle(
        _transport: httpx.HTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        return api.handle(request)

    async def ahandle(
        _transport: httpx.AsyncHTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        return await api.ahandle(request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", ahandle)
    return api


@pytest.fixture
def client() -> Iterator[SejmApiClient]:
    with SejmApiClient(base_url="https://api.test/sejm") as client:
        yield client
