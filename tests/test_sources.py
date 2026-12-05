"""Offline tests for the fetch layer; every opener is fake."""

import io
import json
import socket
import unittest
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError

from twse_audit.sources import (
    FetchError, classify_fetch_error, classify_fetch_reason_detail, fetch_json)

URL = "https://example.test/data"


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body


def scripted(*steps):
    calls = []

    def opener(request, timeout):
        calls.append((request, timeout))
        step = steps[min(len(calls), len(steps)) - 1]
        if isinstance(step, BaseException):
            raise step
        return FakeResponse(step)

    opener.calls = calls
    return opener


def http_error(code):
    return HTTPError(URL, code, "x", {}, io.BytesIO())


class SourcesTests(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(classify_fetch_error(http_error(429)), "http_rate_limited")
        self.assertEqual(classify_fetch_error(http_error(503)), "http_server_error")
        self.assertEqual(classify_fetch_error(http_error(404)), "http_client_error")
        self.assertEqual(classify_fetch_error(TimeoutError()), "network_timeout")
        self.assertEqual(classify_fetch_error(URLError(TimeoutError())), "network_timeout")
        self.assertEqual(classify_fetch_error(URLError("x")), "network_unreachable")
        self.assertEqual(classify_fetch_error(IncompleteRead(b"")), "network_incomplete_response")
        self.assertEqual(classify_fetch_error(json.JSONDecodeError("m", "d", 0)), "invalid_json_response")
        self.assertEqual(classify_fetch_error(OSError()), "network_os_error")
        denied = OSError()
        denied.winerror = 10013
        self.assertEqual(classify_fetch_error(denied), "network_permission_denied")
        self.assertEqual(classify_fetch_error(KeyError()), "source_fetch_failed")
        self.assertEqual(classify_fetch_reason_detail(http_error(403)), "AUTH_FAILED")
        self.assertEqual(classify_fetch_reason_detail(URLError(socket.gaierror())), "DNS_FAILED")
        self.assertEqual(classify_fetch_reason_detail(TimeoutError()), "TIMEOUT")

    def test_success_sets_headers_and_timeout(self):
        opener = scripted(b'{"a": 1}')
        self.assertEqual(fetch_json(URL, user_agent="ua/1", opener=opener), {"a": 1})
        request, timeout = opener.calls[0]
        self.assertEqual(request.get_header("User-agent"), "ua/1")
        self.assertEqual(timeout, 20)

    def test_retry_after_timeout(self):
        opener, sleeps = scripted(TimeoutError(), b"{}"), []
        self.assertEqual(fetch_json(URL, user_agent="u", opener=opener, sleep=sleeps.append), {})
        self.assertEqual((len(opener.calls), sleeps), (2, [0.25]))

    def test_gives_up_after_attempts(self):
        opener, sleeps = scripted(http_error(503)), []
        with self.assertRaises(FetchError) as caught:
            fetch_json(URL, user_agent="u", opener=opener, sleep=sleeps.append)
        self.assertEqual((caught.exception.code, caught.exception.reason), ("http_server_error", "HTTP_5XX"))
        self.assertEqual((len(opener.calls), sleeps), (3, [0.25, 0.75]))

    def test_client_error_not_retried(self):
        opener = scripted(http_error(404))
        with self.assertRaises(FetchError):
            fetch_json(URL, user_agent="u", opener=opener, sleep=lambda s: None)
        self.assertEqual(len(opener.calls), 1)

    def test_bad_json(self):
        with self.assertRaises(FetchError) as caught:
            fetch_json(URL, user_agent="u", opener=scripted(b"<html>"), sleep=lambda s: None)
        self.assertEqual(caught.exception.code, "invalid_json_response")


if __name__ == "__main__":
    unittest.main()
