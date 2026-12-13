"""Exact synthetic campaign and launcher checks; never start a real child."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from icarus_engine.umbra_lab import agent_lab as lab, campaign as camp


class PressureAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.bank, self.jobs = camp.curriculum(["Q01-T", "Q02-T"])
        ram = patch.object(lab, "available_ram", return_value=10**10)
        self.ram = ram.start()
        self.addCleanup(ram.stop)
        spawn = patch.object(lab.mp, "get_context")
        self.spawn = spawn.start()
        self.addCleanup(spawn.stop)

        def pipe(duplex):
            self.assertFalse(duplex)
            rx, tx = MagicMock(), MagicMock()
            rx.poll.return_value = True
            rx.recv_bytes.return_value = b'{"error":"fixture-worker-only"}'
            return rx, tx

        self.spawn.return_value.Pipe.side_effect = pipe
        self.spawn.return_value.Process.return_value.is_alive.return_value = False

    def wave(self):
        return lab.run_wave(self.bank, self.bank.head, self.jobs, allow_execution=True)

    def test_high_pressure_defers_before_process_context(self):
        with patch.object(lab, "_pressure_state", return_value="high", create=True), patch.object(lab, "schedule", wraps=lab.schedule) as schedule:
            result = self.wave()
        self.spawn.assert_not_called()
        schedule.assert_not_called()
        self.assertEqual(result["deferred"], ["Q01-T", "Q02-T"])
        self.assertEqual(result["pressure_events"][0]["reason"], "memory-pressure-high")
        self.assertEqual(result["failed"], [])

    def test_unavailable_pressure_caps_concurrency_and_retains_reason(self):
        with patch.object(lab, "_pressure_state", return_value="unavailable", create=True):
            result = self.wave()
        self.assertEqual(self.spawn.return_value.Process.call_count, 1)
        self.assertEqual(result["deferred"], ["Q02-T"])
        self.assertEqual(result["pressure_events"][0]["reason"], "memory-pressure-unavailable")

    def test_unavailable_pressure_does_not_override_ram(self):
        self.ram.return_value = 1
        with patch.object(lab, "_pressure_state", return_value="unavailable", create=True):
            result = self.wave()
        self.spawn.assert_not_called()
        self.assertEqual(result["deferred"], ["Q01-T", "Q02-T"])

    def test_low_pressure_preserves_two_eligible_launches(self):
        with patch.object(lab, "_pressure_state", return_value="low", create=True):
            result = self.wave()
        self.assertEqual(self.spawn.return_value.Process.call_count, 2)
        self.assertEqual(result["deferred"], [])

    def test_changed_pressure_at_launch_defers_before_process_context(self):
        with patch.object(lab, "_pressure_state", side_effect=["low", "high"], create=True):
            result = self.wave()
        self.spawn.assert_not_called()
        self.assertEqual(result["deferred"], ["Q01-T", "Q02-T"])
        self.assertEqual(result["pressure_events"][-1]["reason"], "memory-pressure-high")

    def test_campaign_returns_pressure_reason_without_recording_work(self):
        with tempfile.TemporaryDirectory() as root:
            vault = lab.Vault(Path(root) / "test.db")
            with patch.object(lab, "_pressure_state", return_value="high", create=True), patch.object(camp, "available_ram", return_value=10**10), patch.object(vault, "record", wraps=vault.record) as record:
                result = camp.advance(self.bank, self.bank.head, self.jobs, vault, {}, allow_execution=True, max_waves=2)
            record.assert_not_called()
        self.spawn.assert_not_called()
        self.assertEqual(result["heads"], {})
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["waves"], 1)
        self.assertEqual(result["pressure_events"][0]["reason"], "memory-pressure-high")

    def test_cgroup_fixture_checks_membership_and_rejects_bad_samples(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            cg_root = root / "cgroups"
            cg = cg_root / "wave"
            cg.mkdir(parents=True)
            (cg_root / "cgroup.controllers").write_text("memory\n", encoding="ascii")
            identity = root / "self-cgroup"
            identity.write_text("0::/wave\n", encoding="ascii")
            members = cg / "cgroup.procs"
            members.write_text("123\n", encoding="ascii")
            sample = cg / "memory.pressure"

            def read(expected):
                with patch.object(lab.sys, "platform", "linux"), patch.object(lab.os, "getpid", return_value=123):
                    self.assertEqual(lab._pressure_state(cg_root, identity), expected)

            full = "full avg10=0.25 avg60=0.05 avg300=0.00 total=10\n"
            low = "some avg10=2.35 avg60=0.05 avg300=0.00 total=20\n" + full
            high_some = low.replace("2.35", "10.00")
            high_full = low.replace("0.25", "1.00")
            for value, expected in [(low, "low"), (high_some, "high"), (high_full, "high"),
                                    (low.replace("2.35", "NaN"), "unavailable"),
                                    (low.replace("2.35", "100.01"), "unavailable"),
                                    (low.replace("total=20", "total=-1"), "unavailable"),
                                    (full, "unavailable"), (low + full, "unavailable")]:
                with self.subTest(expected=expected, value=value[:24]):
                    sample.write_text(value, encoding="ascii")
                    read(expected)
            sample.write_text(low, encoding="ascii")
            members.write_text("124\n", encoding="ascii")
            read("unavailable")
            members.write_text("123\n", encoding="ascii")
            identity.write_text("0::/../wave\n", encoding="ascii")
            read("unavailable")

    def test_unavailable_observation_cannot_reopen_a_second_slot(self):
        with patch.object(lab, "_pressure_state", side_effect=["unavailable", "low"], create=True):
            result = self.wave()
        self.assertEqual(self.spawn.return_value.Process.call_count, 1)
        self.assertEqual(result["deferred"], ["Q02-T"])

    def test_pressure_after_first_start_defers_remaining_jobs(self):
        with patch.object(lab, "_pressure_state", side_effect=["low", "low", "high"]):
            result = self.wave()
        self.assertEqual(self.spawn.return_value.Process.call_count, 1)
        self.assertEqual(result["deferred"], ["Q02-T"])
        self.assertEqual(result["pressure_events"], [
            {"state": "high", "reason": "memory-pressure-high",
             "max_workers": 0, "phase": "launch"},
        ])

    def test_windows_has_no_linux_pressure_source(self):
        with patch.object(lab.sys, "platform", "win32"):
            self.assertEqual(lab._pressure_state(), "unavailable")

    def _assert_windows_fallback_admission(self):
        result = self.wave()
        self.assertEqual(self.spawn.return_value.Process.call_count, 1)
        self.assertEqual(self.spawn.return_value.Process.return_value.start.call_count, 1)
        self.assertEqual(result["deferred"], ["Q02-T"])
        self.assertEqual(result["pressure_events"][0]["reason"], "memory-pressure-unavailable")

        self.spawn.reset_mock()
        self.ram.return_value = 1
        result = self.wave()
        self.spawn.assert_not_called()
        self.assertEqual(result["deferred"], ["Q01-T", "Q02-T"])
        self.assertEqual(result["pressure_events"][0]["reason"], "memory-pressure-unavailable")

    def test_simulated_windows_reader_and_launch_share_ram_gated_fallback(self):
        with patch.object(lab.sys, "platform", "win32"):
            self._assert_windows_fallback_admission()

    @unittest.skipUnless(sys.platform == "win32", "requires an actual Windows Python runner")
    def test_real_windows_reader_and_launch_share_ram_gated_fallback(self):
        # Do not patch sys.platform or the pressure reader in the native case.
        self._assert_windows_fallback_admission()
