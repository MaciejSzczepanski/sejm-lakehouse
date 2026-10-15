import logging
import os
from typing import Self

import httpx
from ratelimit import limits, sleep_and_retry
from tenacity import (
    RetryCallState,
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.sejm.gov.pl/sejm"

PROXY_URL_ENV_VAR = "PROXY_URL"


def proxies_from_env() -> dict[str, str] | None:
    """Single proxy URL for both schemes, read from `PROXY_URL`.

    Kept separate from the standard `HTTP_PROXY`/`HTTPS_PROXY` vars (which httpx
    already honors via `trust_env`) so a proxy can be scoped to just this client.
    """
    proxy_url = os.environ.get(PROXY_URL_ENV_VAR)
    if not proxy_url:
        return None
    return {"http://": proxy_url, "https://": proxy_url}


class SejmApiWrongCall(Exception):
    def __init__(self, url: str):
        self.url = url
        super().__init__(f"SejmApiWrongCall on {url}")


def is_api_retryable(exc: BaseException) -> bool:
    """Which exceptions should be retried for API calls"""
    if isinstance(exc, SejmApiWrongCall):
        return False
    return isinstance(exc, httpx.HTTPError)


def api_wait_strategy(retry_state: RetryCallState) -> float:
    """
    Strategy for determining the wait time between retries for API requests.

    - Respects 'Retry-After' header on 429 (Too Many Requests) errors.
    - Uses exponential backoff (3^attempt) for proxy or connection errors, capped at 60s.
    - Defaults to a 10-second wait for other retryable exceptions.
    """
    if retry_state.outcome is None:
        return 10.0
    exc = retry_state.outcome.exception()
    attempt = retry_state.attempt_number

    if (
        isinstance(exc, httpx.HTTPStatusError)
        and exc.response.status_code == 429
    ):
        retry_after = exc.response.headers.get("Retry-After")
        return float(retry_after) if retry_after else 60.0

    if isinstance(exc, (httpx.ProxyError, httpx.RequestError)):
        return min(3**attempt, 60)
    return 10.0


class SejmApiClient:
    """Thin, rate-limited, retrying HTTP client for the Sejm API.

    Consolidates the two overlapping upstream clients (a backoff-based one used for
    deputies/sittings/statements/voting, a tenacity-based one used for inquiries) into one.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        proxies: dict | None = None,
        timeout: float = 30.0,
    ):
        if proxies is None:
            proxies = proxies_from_env()
        mounts = None
        if proxies:
            mounts = {
                (
                    scheme if scheme.endswith("://") else f"{scheme}://"
                ): httpx.HTTPTransport(proxy=url)
                for scheme, url in proxies.items()
            }
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout, mounts=mounts)

    @staticmethod
    def _build_url(base_url: str, endpoint: str, term: int | str | None) -> str:
        term_prefix = f"term{term}/" if term else ""
        return f"{base_url}/{term_prefix}{endpoint.lstrip('/')}"

    @retry(
        stop=stop_after_attempt(3),
        wait=api_wait_strategy,
        retry=retry_if_exception(is_api_retryable),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    @sleep_and_retry
    @limits(calls=1, period=1)
    def _get(self, url: str, **kwargs) -> httpx.Response:
        response = self._client.get(url, **kwargs)
        response.raise_for_status()
        if "request reject" in response.text:
            raise SejmApiWrongCall(url)
        return response

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self._get(url, **kwargs)

    def get_json(self, url: str, **kwargs) -> dict:
        return self.get(url, **kwargs).json()

    def fetch_data(
        self, endpoint: str, term: int | str | None = None, **kwargs
    ) -> httpx.Response:
        """Fetch a Sejm API endpoint, optionally scoped to a term (e.g. 'term10/proceedings').

        `endpoint` may also be a full relative path (e.g. an already term-prefixed
        transcript link) - passing term=None leaves it untouched.
        """
        return self.get(
            self._build_url(self.base_url, endpoint, term), **kwargs
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
