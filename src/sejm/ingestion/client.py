import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable, Sequence
from time import sleep
from typing import Self

import curl_cffi as req
import httpx
from bs4 import BeautifulSoup
from curl_cffi import ProxySpec
from curl_cffi.requests.exceptions import ProxyError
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


def proxy_url_from_env() -> str | None:
    """Single proxy URL for all schemes, read from `PROXY_URL`.

    Kept separate from the standard `HTTP_PROXY`/`HTTPS_PROXY` vars (which httpx
    already honors via `trust_env`) so a proxy can be scoped to just this client.
    A value without a scheme is treated as a plain `http://` proxy.
    """
    url = os.environ.get(PROXY_URL_ENV_VAR)
    if not url:
        return None
    return url if "://" in url else f"http://{url}"


def curl_proxies_from_env() -> ProxySpec | None:
    url = proxy_url_from_env()
    return ProxySpec(all=url) if url else None


class SejmApiRejected(Exception):
    def __init__(self, url: str):
        self.url = url
        super().__init__(f"Sejm API WAF rejected request: {url}")


class SejmApiNotFound(httpx.HTTPStatusError):
    def __init__(
        self, request: httpx.Request, response: httpx.Response, url: str
    ):
        self.url = url
        super().__init__(
            f"SejmApiNotFound on {url}", request=request, response=response
        )


def is_api_retryable(exc: BaseException) -> bool:
    """Which exceptions should be retried for API calls"""
    if isinstance(exc, SejmApiRejected):
        return False
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return status == 429 or status >= 500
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
        proxy: str | None = None,
        timeout: float = 60.0,
    ):
        if proxy is None:
            proxy = proxy_url_from_env()
        self.base_url = base_url.rstrip("/")
        self._proxy = proxy
        self._timeout = timeout
        self._client = httpx.Client(timeout=timeout, proxy=proxy)

    @staticmethod
    def _build_url(base_url: str, endpoint: str, term: int | str | None) -> str:
        term_prefix = f"term{term}/" if term else ""
        return f"{base_url}/{term_prefix}{endpoint.lstrip('/')}"

    @staticmethod
    def _validate_response(
        response: httpx.Response, url: str
    ) -> httpx.Response:
        if response.status_code == 404:
            raise SejmApiNotFound(
                url=url, response=response, request=response.request
            )
        response.raise_for_status()
        # The WAF answers 200 text/html "<title>Request Rejected</title>..." - match
        # case-insensitively, and report the full URL (query params included).
        if "request rejected" in response.text.lower():
            raise SejmApiRejected(str(response.url))
        return response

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
        return self._validate_response(response, url)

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

    @retry(
        stop=stop_after_attempt(3),
        wait=api_wait_strategy,
        retry=retry_if_exception(is_api_retryable),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def _aget_one(
        self,
        client: httpx.AsyncClient,
        url: str,
        wait_turn: Callable[[], Awaitable[None]] | None = None,
        **kwargs,
    ) -> httpx.Response:
        if wait_turn is not None:
            await wait_turn()
        response = await client.get(url, **kwargs)
        return self._validate_response(response, url)

    async def aget(
        self,
        urls: Sequence[str],
        batch_size: int = 5,
        *,
        ignore_not_found: bool = False,
        min_interval: float = 0.2,
        on_progress: Callable[[int, int], None] | None = None,
        **kwargs,
    ) -> list[httpx.Response | None]:
        """Fetch multiple URLs concurrently, keeping at most `batch_size` requests in flight.

        Preserves the order of `urls` in the returned list. When `ignore_not_found=True`,
        404 responses yield `None` in their slot instead of raising `SejmApiNotFound`.
        `min_interval` spaces out request starts (seconds) to avoid burst traffic when the
        API responds quickly.
        """
        if batch_size < 1:
            raise ValueError(f"batch_size must be >= 1, got {batch_size}")
        total = len(urls)
        if total == 0:
            return []

        sem = asyncio.Semaphore(batch_size)
        pace_lock = asyncio.Lock()
        next_allowed = 0.0
        completed = 0

        async def wait_turn() -> None:
            nonlocal next_allowed
            if min_interval <= 0:
                return
            async with pace_lock:
                wait = next_allowed - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                next_allowed = time.monotonic() + min_interval

        limits = httpx.Limits(
            max_connections=max(batch_size, 20),
            max_keepalive_connections=batch_size,
        )
        async with httpx.AsyncClient(
            timeout=self._timeout, proxy=self._proxy, limits=limits
        ) as client:

            async def fetch(url: str) -> httpx.Response | None:
                nonlocal completed
                async with sem:
                    try:
                        resp: httpx.Response | None = await self._aget_one(
                            client, url, wait_turn=wait_turn, **kwargs
                        )
                    except SejmApiNotFound:
                        if not ignore_not_found:
                            raise
                        resp = None
                completed += 1
                if on_progress is not None:
                    on_progress(completed, total)
                return resp

            return list(await asyncio.gather(*(fetch(url) for url in urls)))

    async def afetch_data(
        self,
        endpoints: Sequence[str],
        term: int | str | None = None,
        batch_size: int = 5,
        *,
        ignore_not_found: bool = False,
        min_interval: float = 0.2,
        on_progress: Callable[[int, int], None] | None = None,
        **kwargs,
    ) -> list[httpx.Response | None]:
        """Async batch counterpart of `fetch_data`."""
        urls = [
            self._build_url(self.base_url, endpoint, term)
            for endpoint in endpoints
        ]
        return await self.aget(
            urls,
            batch_size=batch_size,
            ignore_not_found=ignore_not_found,
            min_interval=min_interval,
            on_progress=on_progress,
            **kwargs,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


CaptchaCheck = Callable[[req.Response, str], None]


class CaptchaDetected(Exception):
    def __init__(self, url: str):
        self.url = url
        super().__init__(f"Captcha detected on {url}")


def check_captcha(html: req.Response, url: str) -> None:
    soup = BeautifulSoup(html.text, "html.parser")
    title = soup.select_one("title")
    if not title:
        logger.info("no title detected - Incapsula/ CaptchaDetected")
        raise CaptchaDetected(url)

    if "sejm rzeczypospolitej" not in title.text.lower():
        logger.info(title.text)
        raise CaptchaDetected(url)


def is_retryable(exc: BaseException) -> bool:
    """Which exceptions should be retried"""
    if isinstance(exc, req.exceptions.HTTPError):
        # return exc.response.status_code in {403, 429, 500, 502, 503, 504}
        return True
    if isinstance(exc, CaptchaDetected):
        return True
    if isinstance(exc, ProxyError):
        return True
    if isinstance(exc, req.exceptions.ConnectionError):
        return True
    return isinstance(exc, req.exceptions.Timeout)


def wait_strategy(retry_state: RetryCallState) -> float:
    """Strategy of waiting for retry for chosen exceptions"""
    if retry_state.outcome is None:
        return 10.0
    exc = retry_state.outcome.exception()
    attempt = retry_state.attempt_number

    if isinstance(exc, req.exceptions.HTTPError):
        response = exc.response
        if isinstance(response, req.Response):
            if response.status_code == 429:
                # if api tells how much to wait - respect it
                retry_after = response.headers.get("Retry-After")
                return float(retry_after) if retry_after else 60.0

            if response.status_code >= 500:
                # server down - exponential backoff
                return min(2**attempt, 60)

    if isinstance(exc, ProxyError):
        return min(2**attempt, 60)

    if isinstance(exc, CaptchaDetected):
        return 30 * attempt

    return 10.0


def after_sleep_renewal_session(retry_state: RetryCallState):
    # before_sleep_log(logger, logging.WARNING)(retry_state)

    if retry_state.args:
        client = retry_state.args[0]
        if hasattr(client, "new_session"):
            logger.info("Initializing new session")
            client.new_session()
            try:
                if "sejm" in retry_state.args[1]:
                    client.session.get(
                        "https://sejm.gov.pl", proxies=client.proxies
                    )
                    logger.info("Visited main home page of sejm.gov.pl")
                elif "senat" in retry_state.args[1]:
                    client.session.get(
                        "https://senat.gov.pl", proxies=client.proxies
                    )
                    logger.info("Visited home page of senat.gov.pl")
                sleep(3)

            except req.exceptions.RequestException as e:
                logger.warning(
                    f"Failed to visit main page during session renewal: {e}"
                )


class HTTPClient:
    def __init__(
        self,
        impersonate: str = "firefox147",
        proxies: ProxySpec | None = None,
    ):
        if proxies is None:
            proxies = curl_proxies_from_env()
        self.impersonate = impersonate
        self.proxies = proxies
        self.session = req.Session(impersonate=impersonate, proxies=proxies)
        self._apply_default_headers()

    def _apply_default_headers(self):
        self.session.headers.update(
            {
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "pl,en-US;q=0.9,en;q=0.8",
                "Accept-Encoding": "gzip, deflate, br, zstd",
                "Upgrade-Insecure-Requests": "1",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "same-origin",
                "Sec-Fetch-User": "?1",
                "Priority": "u=0, i",
                "Referer": "https://sejm.gov.pl/",
            }
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_strategy,
        retry=retry_if_exception(is_retryable),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        after=after_sleep_renewal_session,
        reraise=True,
    )
    def get(
        self,
        url: str,
        captcha_check: CaptchaCheck | None = check_captcha,
        is_session: bool = True,
        **kwargs,
    ) -> req.Response:
        """Helper function for making requests"""
        if is_session:
            response = self.session.get(url, **kwargs)
        else:
            response = req.get(
                url, impersonate="firefox", proxies=self.proxies, **kwargs
            )
        response.raise_for_status()
        response.close()
        if captcha_check:
            captcha_check(response, url)
        return response

    def new_session(self):
        self.session.close()
        self.session = req.Session(
            impersonate=self.impersonate, proxies=self.proxies
        )
        self._apply_default_headers()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_strategy,
        retry=retry_if_exception(is_retryable),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        after=after_sleep_renewal_session,
        reraise=True,
    )
    def post(self, url: str, data: dict, headers: dict) -> req.Response:
        return self.session.post(url, data=data, headers=headers)
