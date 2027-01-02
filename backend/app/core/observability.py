"""Watching the service run: a line in the log for every request, and counters that a
monitoring system can read.

Neither holds anything a person typed: no query strings, no bodies, no names. A request
is known by its method, the route it matched (with `{id}` placeholders, not the ids), its
status and how long it took.
"""

import hmac
import json
import logging
import re
import threading
import time
import uuid
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings

log = logging.getLogger("ledgernest.access")

# Upper bounds, in seconds, of the buckets request times are counted in.
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class Metrics:
    """Counters kept in the process. With several worker processes each has its own, and
    the monitoring system adds them up.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started = time.time()
        self.in_progress = 0
        self.requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self.seconds: dict[tuple[str, str], float] = defaultdict(float)
        self.buckets: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0] * len(BUCKETS))

    def begin(self) -> None:
        with self._lock:
            self.in_progress += 1

    def end(self, method: str, route: str, status_code: int, seconds: float) -> None:
        with self._lock:
            self.in_progress -= 1
            self.requests[method, route, status_code] += 1
            self.seconds[method, route] += seconds
            counts = self.buckets[method, route]
            for index, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    counts[index] += 1

    def render(self) -> str:
        """The counters in the text format Prometheus reads."""
        with self._lock:
            requests = dict(self.requests)
            seconds = dict(self.seconds)
            buckets = {key: list(value) for key, value in self.buckets.items()}
            in_progress = self.in_progress
        lines = [
            "# HELP ledgernest_requests_total Requests answered.",
            "# TYPE ledgernest_requests_total counter",
        ]
        for (method, route, code), count in sorted(requests.items()):
            labels = f'method="{method}",route="{route}",status="{code}"'
            lines.append(f"ledgernest_requests_total{{{labels}}} {count}")
        lines += [
            "# HELP ledgernest_request_seconds Time taken to answer requests.",
            "# TYPE ledgernest_request_seconds histogram",
        ]
        for (method, route), total in sorted(seconds.items()):
            labels = f'method="{method}",route="{route}"'
            count = sum(c for (m, r, _), c in requests.items() if (m, r) == (method, route))
            for bound, within in zip(BUCKETS, buckets[method, route], strict=True):
                lines.append(f'ledgernest_request_seconds_bucket{{{labels},le="{bound}"}} {within}')
            lines.append(f'ledgernest_request_seconds_bucket{{{labels},le="+Inf"}} {count}')
            lines.append(f"ledgernest_request_seconds_sum{{{labels}}} {total:.6f}")
            lines.append(f"ledgernest_request_seconds_count{{{labels}}} {count}")
        lines += [
            "# HELP ledgernest_requests_in_progress Requests being answered now.",
            "# TYPE ledgernest_requests_in_progress gauge",
            f"ledgernest_requests_in_progress {in_progress}",
            "# HELP ledgernest_process_start_time_seconds When this process started.",
            "# TYPE ledgernest_process_start_time_seconds gauge",
            f"ledgernest_process_start_time_seconds {self.started:.0f}",
        ]
        return "\n".join(lines) + "\n"


metrics = Metrics()


def _route_of(scope: Scope) -> str:
    """The address with its ids put back as `{name}`: /api/v1/sales/invoices/{invoice_id}.

    Counting and logging by this, and not by the address itself, keeps ids out of the
    log and stops every invoice from becoming a counter of its own.
    """
    if scope.get("route") is None:
        return "unmatched"
    segments = str(scope["path"]).split("/")
    params: dict[str, Any] = scope.get("path_params") or {}
    for name, value in params.items():
        text = str(value)
        if text in segments:
            segments[segments.index(text)] = "{" + name + "}"
    return "/".join(segments)


class ObservabilityMiddleware:
    """Gives every request an id, times it, counts it and writes one log line for it."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        given = headers.get(b"x-request-id", b"").decode("latin-1")
        # An id from the caller is kept only if it looks like one: it goes into the log.
        request_id = given if _REQUEST_ID.match(given) else uuid.uuid4().hex[:16]
        status_code = 500
        started = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                message.setdefault("headers", []).append((b"x-request-id", request_id.encode()))
            await send(message)

        metrics.begin()
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            seconds = time.perf_counter() - started
            route = _route_of(scope)
            metrics.end(scope["method"], route, status_code, seconds)
            if route not in ("/api/health", "/api/metrics"):
                client = scope.get("client")
                log.info(
                    json.dumps(
                        {
                            "request_id": request_id,
                            "method": scope["method"],
                            "route": route,
                            "status": status_code,
                            "ms": round(seconds * 1000, 1),
                            "ip": headers.get(b"x-real-ip", b"").decode("latin-1")
                            or (client[0] if client else None),
                        }
                    )
                )


router = APIRouter(tags=["health"])


@router.get("/metrics", include_in_schema=False)
def read_metrics(request: Request) -> Response:
    """Counters for a monitoring system. Off unless METRICS_TOKEN is set, and then only
    for a caller that sends it.
    """
    token = get_settings().metrics_token.get_secret_value()
    sent = request.headers.get("authorization", "")
    if not token or not hmac.compare_digest(sent.encode(), f"Bearer {token}".encode()):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return Response(metrics.render(), media_type="text/plain; version=0.0.4")
