"""Confirm the deployed Pages files match the completed collection."""
import hashlib
import json
import time
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

FEED = "https://motionsilse.github.io/gw2-market-quotes/"


def matches_publication(expected, actual, body):
    return (actual == expected and len(body) == expected["bytes"]
            and hashlib.sha256(body).hexdigest() == expected["sha256"])


def fetch(filename):
    with urlopen(FEED + filename, timeout=15) as response:
        return response.read()


def verify():
    expected = json.loads(Path("public/latest.json").read_bytes())
    deadline = time.monotonic() + 150
    while True:
        try:
            actual = json.loads(fetch(f"latest.json?verify={time.time_ns()}"))
            if actual == expected and matches_publication(
                    expected, actual, fetch("quotes.json?v=" + expected["sha256"])):
                print(f"Verified {expected['rows']} public quotes at {expected['at']} ({expected['sha256']})")
                return
        except (URLError, TimeoutError, ConnectionError, IncompleteRead, ValueError) as error:
            print(f"Publication check will retry: {error}")
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Public feed did not match {expected['at']}")
        time.sleep(10)


if __name__ == "__main__":
    verify()
