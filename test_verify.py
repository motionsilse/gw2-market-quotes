import hashlib
import unittest

from verify import matches_publication


class PublicationTest(unittest.TestCase):
    def setUp(self):
        self.body = b'{"19699":[65,75,12,34]}'
        self.meta = dict(schema=1, rows=1, at="2026-12-04T12:00:00+00:00",
                         bytes=len(self.body), sha256=hashlib.sha256(self.body).hexdigest())

    def test_requires_this_observation_even_if_prices_are_unchanged(self):
        self.assertTrue(matches_publication(self.meta, self.meta, self.body))
        stale = dict(self.meta, at="2026-12-04T11:45:00+00:00")
        self.assertFalse(matches_publication(self.meta, stale, self.body))

    def test_rejects_a_mixed_or_partial_deployment(self):
        self.assertFalse(matches_publication(self.meta, self.meta, self.body.replace(b'75', b'70')))
        self.assertFalse(matches_publication(self.meta, self.meta, self.body[:-1]))
        self.assertFalse(matches_publication(self.meta, dict(self.meta, rows=2), self.body))
