import logging
import os
from collections.abc import Callable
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
        super().__init__(f"SejmApiWrongCall on {url}")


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
        timeout: float = 30.0,
    ):
        if proxy is None:
            proxy = proxy_url_from_env()
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout, proxy=proxy)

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
        if response.status_code == 404:
            raise SejmApiNotFound(
                url=url, response=response, request=response.request
            )
        response.raise_for_status()
        if "request reject" in response.text:
            raise SejmApiRejected(url)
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
