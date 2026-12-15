"""Stand-ins for the clock and the Sejm API, so that tests neither wait nor use the network."""

import asyncio
import selectors
from collections import defaultdict, deque
from collections.abc import Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any

import httpx


class VirtualClock:
    """Time that passes only by sleeping, and then at once."""

    START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    def __init__(self) -> None:
        self.elapsed = 0.0

    def monotonic(self) -> float:
        return self.elapsed

    def now(self, tz: tzinfo | None = None) -> datetime:
        return (self.START + timedelta(seconds=self.elapsed)).astimezone(tz)

    def sleep(self, seconds: float) -> None:
        self.elapsed += seconds

    def run[T](self, coro: Coroutine[Any, Any, T]) -> T:
        """`asyncio.run` on this clock: concurrent sleeps overlap as they would in real time."""
        return asyncio.run(coro, loop_factory=lambda: _VirtualTimeLoop(self))


class _VirtualTimeSelector(selectors.DefaultSelector):
    """Moves the clock to the loop's next timer instead of waiting for it."""

    def __init__(self, clock: VirtualClock) -> None:
        super().__init__()
        self._clock = clock

    def select(self, timeout: float | None = None):
        if timeout is None:
            raise RuntimeError("deadlock: the event loop has nothing left to wait for")
        if timeout > 0:
            self._clock.sleep(timeout)
        return super().select(0)


class _VirtualTimeLoop(asyncio.SelectorEventLoop):
    def __init__(self, clock: VirtualClock) -> None:
        super().__init__(_VirtualTimeSelector(clock))
        self._clock = clock

    def time(self) -> float:
        return self._clock.elapsed


@dataclass(frozen=True)
class Answer:
    status: int = 200
    text: str = "{}"
    retry_after: str | None = None
    latency: float = 0.0
    error: type[httpx.TransportError] | None = None


class FakeApi:
    """Answers every httpx request. A path gives its queued answers in order, then 200s."""

    def __init__(self, clock: VirtualClock) -> None:
        self._clock = clock
        self._queued: defaultdict[str, deque[Answer]] = defaultdict(deque)
        self._in_flight = 0
        self.max_in_flight = 0
        # Every request in the order sent, with the clock's time.
        self.requests: list[tuple[float, httpx.Request]] = []

    def on(self, path: str, *answers: Answer) -> None:
        """Queue answers for `path`."""
        self._queued[path].extend(answers)

    @property
    def urls(self) -> list[str]:
        return [str(request.url) for _, request in self.requests]

    @property
    def user_agents(self) -> list[str]:
        return [request.headers["User-Agent"] for _, request in self.requests]

    def times(self, path: str | None = None) -> list[float]:
        """When requests (for `path`) were sent."""
        return [
            time for time, request in self.requests if path in (None, request.url.path)
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        answer = self._receive(request)
        self._clock.sleep(answer.latency)
        return self._respond(answer, request)

    async def ahandle(self, request: httpx.Request) -> httpx.Response:
        answer = self._receive(request)
        self._in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self._in_flight)
        try:
            await asyncio.sleep(answer.latency)
        finally:
            self._in_flight -= 1
        return self._respond(answer, request)

    def _receive(self, request: httpx.Request) -> Answer:
        self.requests.append((self._clock.elapsed, request))
        queued = self._queued[request.url.path]
        return queued.popleft() if queued else Answer()

    @staticmethod
    def _respond(answer: Answer, request: httpx.Request) -> httpx.Response:
        if answer.error is not None:
            raise answer.error("simulated failure", request=request)
        headers = {}
        if answer.retry_after is not None:
            headers["Retry-After"] = answer.retry_after
        return httpx.Response(
            answer.status, headers=headers, text=answer.text, request=request
        )
