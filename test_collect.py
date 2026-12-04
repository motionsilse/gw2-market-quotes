import io
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from collect import collect


class Response(io.BytesIO):
    headers = {}


class CollectionTest(unittest.TestCase):
    def test_truncated_response_is_retried_and_the_replacement_is_validated(self):
        # A valid JSON array that is too short must still fail index validation.
        for first in (IncompleteRead(b"["), Response(b'{"unfinished":')):
            with (
                self.subTest(first=type(first).__name__),
                patch("collect.urlopen", side_effect=[first, Response(b"[1]")]) as request,
                patch("collect.time.sleep"),
            ):
                with self.assertRaisesRegex(ValueError, "Invalid tradeable item index"):
                    collect(Path("unused"))
                self.assertEqual(request.call_count, 2)

    def test_permanent_http_error_stops_and_transport_retries_are_bounded(self):
        for error, calls in [(HTTPError("test", 404, "Not found", {}, None), 1), (IncompleteRead(b"["), 4)]:
            with (
                self.subTest(error=type(error).__name__),
                patch("collect.urlopen", side_effect=error) as request,
                patch("collect.time.sleep"),
            ):
                with self.assertRaises(type(error)):
                    collect(Path("unused"))
                self.assertEqual(request.call_count, calls)
