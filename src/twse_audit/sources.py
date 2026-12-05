"""Fetch JSON from the exchange with retry, backoff and stable error codes."""

import json
import socket
import time
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

TIMEOUT_SECONDS = 20
REQUEST_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = (0.25, 0.75)
RETRYABLE_CODES = {
    "http_rate_limited", "http_server_error", "network_timeout",
    "network_unreachable", "network_os_error", "network_incomplete_response",
}


class FetchError(Exception):
    def __init__(self, code, reason, message):
        super().__init__(message)
        self.code = code
        self.reason = reason


def _windows_error_code(error):
    direct = getattr(error, "winerror", None)
    if isinstance(direct, int):
        return direct
    nested = getattr(getattr(error, "reason", None), "winerror", None)
    return nested if isinstance(nested, int) else None


def classify_fetch_error(error):
    """Reduce transport failures to stable local diagnostic codes."""
    if _windows_error_code(error) == 10013:
        return "network_permission_denied"
    if isinstance(error, IncompleteRead):
        return "network_incomplete_response"
    if isinstance(error, HTTPError):
        if error.code == 429:
            return "http_rate_limited"
        if 500 <= error.code < 600:
            return "http_server_error"
        return "http_client_error"
    if isinstance(error, TimeoutError):
        return "network_timeout"
    if isinstance(error, URLError):
        if isinstance(getattr(error, "reason", None), TimeoutError):
            return "network_timeout"
        return "network_unreachable"
    if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        return "invalid_json_response"
    if isinstance(error, OSError):
        return "network_os_error"
    return "source_fetch_failed"


def classify_fetch_reason_detail(error):
    """Map a transport or parser exception to a short reason label."""
    if isinstance(error, IncompleteRead):
        return "CONNECTION_FAILED"
    if isinstance(error, HTTPError):
        if error.code in {401, 403}:
            return "AUTH_FAILED"
        if error.code == 429:
            return "RATE_LIMITED"
        if 500 <= error.code < 600:
            return "HTTP_5XX"
        return "HTTP_4XX"
    if isinstance(error, TimeoutError):
        return "TIMEOUT"
    if isinstance(error, URLError):
        reason = getattr(error, "reason", None)
        if isinstance(reason, TimeoutError):
            return "TIMEOUT"
        if isinstance(reason, socket.gaierror):
            return "DNS_FAILED"
        return "CONNECTION_FAILED"
    if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        return "JSON_DECODE_FAILED"
    if isinstance(error, OSError):
        return "CONNECTION_FAILED"
    return "UNKNOWN_CAUSE"


def _is_retryable_fetch_error(error):
    return classify_fetch_error(error) in RETRYABLE_CODES


def fetch_json(url, *, user_agent, opener=None, sleep=time.sleep, timeout=TIMEOUT_SECONDS,
               attempts=REQUEST_ATTEMPTS, backoff=RETRY_BACKOFF_SECONDS):
    """GET url and parse JSON; retry transient failures, raise FetchError otherwise."""
    opener = opener or (lambda request, seconds: urlopen(request, timeout=seconds))
    request = Request(url, headers={"Accept": "application/json", "User-Agent": user_agent})
    for attempt in range(1, attempts + 1):
        try:
            response = opener(request, timeout)
            try:
                payload = response.read()
            finally:
                close = getattr(response, "close", None)
                if callable(close):
                    close()
            return json.loads(payload.decode("utf-8-sig"))
        except Exception as exc:
            if attempt < attempts and _is_retryable_fetch_error(exc):
                if backoff:
                    sleep(backoff[min(attempt - 1, len(backoff) - 1)])
                continue
            raise FetchError(
                classify_fetch_error(exc), classify_fetch_reason_detail(exc),
                f"{type(exc).__name__}: {exc}",
            ) from exc
