import unittest
from unittest.mock import Mock

from icarus_engine.feeds.databento import Databento


class LimitContractTests(unittest.TestCase):
    def setUp(self):
        self.transport = Mock(side_effect=AssertionError("unexpected provider subscription"))
        self.feed = Databento(api_key="offline", sdk=object(), historical=object(), live_factory=self.transport)

    def test_empty_reads_never_subscribe(self):
        for limit in (0, -1):
            with self.subTest(limit=limit):
                self.assertEqual(self.feed.trades("ES=F", limit=limit), [])
                for schema in ("mbo", "mbp-10"):
                    self.assertEqual(self.feed.depth_events("ES=F", schema=schema, limit=limit), [])
        self.transport.assert_not_called()

    def test_closed_adapter_rejects_empty_reads(self):
        self.feed.close()
        for limit in (0, -1):
            for read in (self.feed.trades, self.feed.depth_events):
                with self.subTest(limit=limit, read=read.__name__):
                    with self.assertRaisesRegex(RuntimeError, "closed"):
                        read("ES=F", limit=limit)
        self.transport.assert_not_called()

    def test_invalid_schema_still_fails(self):
        with self.assertRaises(ValueError):
            self.feed.depth_events("ES=F", schema="bad", limit=0)
        self.transport.assert_not_called()

    def test_positive_limits_reach_transport(self):
        for read in (self.feed.trades, self.feed.depth_events):
            with self.assertRaisesRegex(AssertionError, "unexpected provider subscription"):
                read("ES=F", limit=1)
        self.assertEqual(self.transport.call_count, 2)
