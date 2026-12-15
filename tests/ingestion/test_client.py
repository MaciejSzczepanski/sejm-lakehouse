from dataclasses import replace

import httpx
import pytest

from sejm.ingestion.client import (
    APP_NAME_ENV_VAR,
    APP_URL_ENV_VAR,
    CONTACT_EMAIL_ENV_VAR,
    DEFAULT_BASE_URL,
    MAX_RETRY_AFTER,
    PROXY_URL_ENV_VAR,
    SejmApiClient,
    SejmApiNotFound,
    SejmApiRejected,
    parse_retry_after,
    proxy_url_from_env,
    requested_wait,
    user_agent_from_env,
)
from tests.ingestion.fakes import Answer, FakeApi, VirtualClock

WAF_PAGE = "<html><head><title>Request Rejected</title></head></html>"


# --- Retry-After -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("120", 120),
        (" 7 ", 7),
        ("0", 0),
        (None, None),
        ("", None),
        ("soon", None),
        ("-5", None),
    ],
)
def test_parse_retry_after(value, seconds):
    assert parse_retry_after(value) == seconds


@pytest.mark.usefixtures("clock")
@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        pytest.param("Thu, 01 Jan 2026 12:01:30 GMT", 90, id="current format"),
        pytest.param("Thursday, 01-Jan-26 12:01:30 GMT", 90, id="obsolete RFC 850"),
        pytest.param("Thu Jan  1 12:01:30 2026", 90, id="obsolete asctime, no zone"),
        pytest.param("Thu, 01 Jan 2026 11:00:00 GMT", 0, id="in the past"),
    ],
)
def test_parse_retry_after_http_date(value, seconds):
    # The virtual clock starts on 2026-01-01 at 12:00 UTC.
    assert parse_retry_after(value) == seconds


@pytest.mark.parametrize(
    ("status", "retry_after", "seconds"),
    [
        (429, "7", 7),
        (429, "3600", MAX_RETRY_AFTER),
        (429, None, 60),
        (429, "soon", 60),
        (503, "7", 7),
        (503, "3600", MAX_RETRY_AFTER),
        (503, None, None),
        (200, "7", None),
        (404, "7", None),
    ],
)
def test_requested_wait(status, retry_after, seconds):
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    assert requested_wait(httpx.Response(status, headers=headers)) == seconds


# --- Single requests -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("endpoint", "term", "url"),
    [
        ("MP", 10, "https://api.test/sejm/term10/MP"),
        ("/MP", "9", "https://api.test/sejm/term9/MP"),
        ("term10/proceedings", None, "https://api.test/sejm/term10/proceedings"),
    ],
)
def test_fetch_data_builds_url(
    client: SejmApiClient, api: FakeApi, endpoint, term, url
):
    client.fetch_data(endpoint, term=term)
    assert api.urls == [url]


def test_base_url_trailing_slash_is_dropped(api: FakeApi):
    with SejmApiClient(base_url=f"{DEFAULT_BASE_URL}/") as client:
        client.fetch_data("MP", term=10)
    assert api.urls == [f"{DEFAULT_BASE_URL}/term10/MP"]


def test_fetch_data_passes_query_params(client: SejmApiClient, api: FakeApi):
    client.fetch_data("bills", term=10, params={"offset": 500, "limit": 50})
    assert api.urls == ["https://api.test/sejm/term10/bills?offset=500&limit=50"]


def test_get_json(client: SejmApiClient, api: FakeApi):
    api.on("/sejm/MP", Answer(text='{"id": 1}'))
    assert client.get_json("https://api.test/sejm/MP") == {"id": 1}


def test_requests_start_at_most_once_a_second(client: SejmApiClient, api: FakeApi):
    for _ in range(4):
        client.fetch_data("MP")
    assert api.times() == pytest.approx([0, 1, 2, 3])


def test_not_found_is_not_retried(client: SejmApiClient, api: FakeApi):
    api.on("/sejm/MP/999", Answer(404))
    with pytest.raises(SejmApiNotFound) as caught:
        client.fetch_data("MP/999")
    assert caught.value.url == "https://api.test/sejm/MP/999"
    assert len(api.requests) == 1


def test_client_error_is_not_retried(client: SejmApiClient, api: FakeApi):
    api.on("/sejm/MP", Answer(400))
    with pytest.raises(httpx.HTTPStatusError):
        client.fetch_data("MP")
    assert len(api.requests) == 1


def test_waf_rejection_is_an_error_despite_status_200(
    client: SejmApiClient, api: FakeApi
):
    api.on("/sejm/MP", Answer(text=WAF_PAGE))
    with pytest.raises(SejmApiRejected) as caught:
        client.fetch_data("MP", params={"limit": 50})
    assert caught.value.url == "https://api.test/sejm/MP?limit=50"
    assert len(api.requests) == 1


@pytest.mark.parametrize(
    ("answer", "wait"),
    [
        pytest.param(Answer(429, retry_after="30"), 30, id="429 with seconds"),
        pytest.param(
            Answer(429, retry_after="Thu, 01 Jan 2026 12:01:30 GMT"),
            90,
            id="429 with date",
        ),
        pytest.param(Answer(429, retry_after="3600"), MAX_RETRY_AFTER, id="429 capped"),
        pytest.param(Answer(429), 60, id="429 without header"),
        pytest.param(Answer(503, retry_after="30"), 30, id="503 with seconds"),
        pytest.param(Answer(500), 10, id="500 without header"),
        pytest.param(Answer(error=httpx.ConnectError), 3, id="connection error"),
        pytest.param(Answer(error=httpx.ReadTimeout), 3, id="timeout"),
    ],
)
def test_retry_waits(client: SejmApiClient, api: FakeApi, answer, wait):
    api.on("/sejm/MP", answer)
    assert client.fetch_data("MP").status_code == 200
    assert api.times() == pytest.approx([0, wait])


def test_connection_errors_back_off(client: SejmApiClient, api: FakeApi):
    api.on("/sejm/MP", *[Answer(error=httpx.ConnectError)] * 2)
    client.fetch_data("MP")
    assert api.times() == pytest.approx([0, 3, 3 + 9])


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        pytest.param(Answer(429, retry_after="5"), httpx.HTTPStatusError, id="429"),
        pytest.param(Answer(500), httpx.HTTPStatusError, id="500"),
        pytest.param(
            Answer(error=httpx.ConnectError), httpx.ConnectError, id="connection error"
        ),
    ],
)
def test_gives_up_after_three_attempts(
    client: SejmApiClient, api: FakeApi, answer, error
):
    api.on("/sejm/MP", *[answer] * 3)
    with pytest.raises(error):
        client.fetch_data("MP")
    assert len(api.requests) == 3


# --- Batches ---------------------------------------------------------------------------


def test_batch_keeps_order_of_urls(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    # The first answer arrives last.
    api.on("/sejm/term10/a", Answer(text="a", latency=9))
    api.on("/sejm/term10/b", Answer(text="b", latency=4))
    api.on("/sejm/term10/c", Answer(text="c"))
    responses = clock.run(client.afetch_data(["a", "b", "c"], term=10))
    assert [r.text for r in responses if r is not None] == ["a", "b", "c"]


def test_batch_passes_query_params(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    clock.run(client.afetch_data(["a"], params={"limit": 50}))
    assert api.urls == ["https://api.test/sejm/a?limit=50"]


def test_empty_batch_sends_nothing(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    assert clock.run(client.afetch_data([])) == []
    assert api.requests == []


def test_batch_size_must_be_positive(client: SejmApiClient, clock: VirtualClock):
    with pytest.raises(ValueError, match="batch_size"):
        clock.run(client.afetch_data(["a"], batch_size=0))


def test_batch_size_limits_requests_in_flight(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    endpoints = [f"e{i}" for i in range(10)]
    for endpoint in endpoints:
        api.on(f"/sejm/{endpoint}", Answer(latency=5))
    clock.run(client.afetch_data(endpoints, batch_size=3, min_interval=0))
    assert api.max_in_flight == 3


def test_batch_keeps_to_60_requests_a_minute_by_default(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    clock.run(client.afetch_data([f"e{i}" for i in range(150)]))
    sent = api.times()
    assert len(sent) == 150
    # Every 61st request comes at least a minute after the first of its window.
    assert all(
        later - earlier >= 60 - 1e-6
        for earlier, later in zip(sent, sent[60:], strict=False)
    )


def test_batch_reports_progress(client: SejmApiClient, clock: VirtualClock):
    progress = []
    clock.run(
        client.afetch_data(
            ["a", "b", "c"],
            on_progress=lambda done, total: progress.append((done, total)),
        )
    )
    assert progress == [(1, 3), (2, 3), (3, 3)]


def test_batch_not_found_raises(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    api.on("/sejm/b", Answer(404))
    with pytest.raises(SejmApiNotFound):
        clock.run(client.afetch_data(["a", "b", "c"]))


def test_batch_not_found_can_be_ignored(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    api.on("/sejm/b", Answer(404))
    responses = clock.run(client.afetch_data(["a", "b", "c"], ignore_not_found=True))
    assert [r is None for r in responses] == [False, True, False]
    assert len(api.requests) == 3


@pytest.mark.parametrize(
    ("answer", "wait"),
    [
        pytest.param(Answer(429, retry_after="30"), 30, id="429 with seconds"),
        pytest.param(Answer(429), 60, id="429 without header"),
        pytest.param(Answer(503, retry_after="30"), 30, id="503 with seconds"),
    ],
)
@pytest.mark.parametrize("min_interval", [0, 0.2, 1])
def test_rate_limited_request_holds_off_whole_batch(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock, answer, wait, min_interval
):
    endpoints = [f"e{i}" for i in range(20)]
    for endpoint in endpoints:
        api.on(
            f"/sejm/{endpoint}",
            replace(answer if endpoint == "e2" else Answer(), latency=0.1),
        )
    responses = clock.run(
        client.afetch_data(endpoints, batch_size=3, min_interval=min_interval)
    )
    assert all(r is not None and r.status_code == 200 for r in responses)
    limited_at = api.times("/sejm/e2")[0] + 0.1
    resumed_at = limited_at + wait
    later = [t for t in api.times() if t > limited_at + 1e-6]
    assert len(later) >= 10
    assert min(later) == pytest.approx(resumed_at)


def test_hold_off_reaches_request_already_waiting_its_turn(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    # The 429 for `a` arrives at 0.5 s, while `b` sleeps until its turn at 1 s.
    api.on("/sejm/a", Answer(429, retry_after="30", latency=0.5))
    clock.run(client.afetch_data(["a", "b"], min_interval=1))
    assert sorted(api.times()) == pytest.approx([0, 30.5, 31.5])


def test_shorter_retry_after_does_not_cut_hold_off_short(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    # Both are in flight when the first 429 arrives; the second one asks for less.
    api.on("/sejm/a", Answer(429, retry_after="30", latency=2))
    api.on("/sejm/b", Answer(429, retry_after="5", latency=2))
    clock.run(client.afetch_data(["a", "b", "c"], batch_size=2, min_interval=1))
    assert sorted(api.times())[:3] == pytest.approx([0, 1, 32])


def test_server_error_without_retry_after_delays_only_its_request(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    api.on("/sejm/a", Answer(500))
    clock.run(client.afetch_data(["a", "b", "c"], min_interval=1))
    assert api.times("/sejm/a") == pytest.approx([0, 10])
    assert api.times("/sejm/b") + api.times("/sejm/c") == pytest.approx([1, 2])


def test_batch_gives_up_after_three_attempts(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    api.on("/sejm/a", *[Answer(429, retry_after="5")] * 3)
    with pytest.raises(httpx.HTTPStatusError):
        clock.run(client.afetch_data(["a"]))
    assert api.times() == pytest.approx([0, 5, 10])


# --- Configuration and lifecycle -------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "url"),
    [
        ("", None),
        ("proxy.test:8080", "http://proxy.test:8080"),
        ("https://proxy.test:8080", "https://proxy.test:8080"),
    ],
)
def test_proxy_url_from_env(monkeypatch: pytest.MonkeyPatch, value, url):
    monkeypatch.setenv(PROXY_URL_ENV_VAR, value)
    assert proxy_url_from_env() == url


def test_proxy_url_from_env_unset():
    assert proxy_url_from_env() is None


APP_ENV = {
    APP_NAME_ENV_VAR: "TestApp/1.2.0",
    APP_URL_ENV_VAR: "https://app.test",
    CONTACT_EMAIL_ENV_VAR: "admin@app.test",
}
APP_USER_AGENT = "TestApp/1.2.0 (https://app.test; admin@app.test)"


@pytest.fixture
def app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var, value in APP_ENV.items():
        monkeypatch.setenv(var, value)


@pytest.mark.usefixtures("app_env")
def test_user_agent_from_env():
    assert user_agent_from_env() == APP_USER_AGENT


@pytest.mark.usefixtures("app_env")
@pytest.mark.parametrize("missing", APP_ENV)
def test_incomplete_user_agent_is_left_out_with_a_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, missing
):
    monkeypatch.setenv(missing, "")
    assert user_agent_from_env() is None
    assert missing in caplog.text


def test_no_user_agent_settings_is_not_worth_a_warning(
    caplog: pytest.LogCaptureFixture,
):
    assert user_agent_from_env() is None
    assert not caplog.records


@pytest.mark.usefixtures("app_env")
def test_user_agent_is_sent_with_every_request(api: FakeApi, clock: VirtualClock):
    with SejmApiClient() as client:
        client.fetch_data("MP")
        clock.run(client.afetch_data(["MP", "clubs"]))
    assert api.user_agents == [APP_USER_AGENT] * 3


def test_default_user_agent_is_httpx(
    client: SejmApiClient, api: FakeApi, clock: VirtualClock
):
    client.fetch_data("MP")
    clock.run(client.afetch_data(["MP"]))
    assert api.user_agents == [f"python-httpx/{httpx.__version__}"] * 2


def test_context_manager_closes_connections():
    with SejmApiClient() as client:
        client.fetch_data("MP")
    with pytest.raises(RuntimeError, match="closed"):
        client.fetch_data("MP")
