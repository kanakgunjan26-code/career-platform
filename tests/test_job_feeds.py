from __future__ import annotations

import unittest
from unittest.mock import Mock

from bot.job_feeds import JobFeedAutomation


class TestJobFeedAutomation(unittest.TestCase):
    def test_tick_runs_immediately_then_waits_for_interval(self):
        clock = Mock(return_value=1_000_000)
        automation = JobFeedAutomation(env={}, clock=clock, interval=600)
        automation.run_once = Mock(return_value={"status": "ok"})
        automation.tick()
        automation.tick()
        self.assertEqual(automation.run_once.call_count, 1)
        clock.return_value += 599
        automation.tick()
        self.assertEqual(automation.run_once.call_count, 1)
        clock.return_value += 1
        automation.tick()
        self.assertEqual(automation.run_once.call_count, 2)

    def test_minimum_interval_is_five_minutes(self):
        automation = JobFeedAutomation(env={}, interval=1)
        self.assertEqual(automation.interval, 300)


if __name__ == "__main__":
    unittest.main()
