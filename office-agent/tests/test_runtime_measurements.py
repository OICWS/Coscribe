"""The uploaded JSONL must include partial results when a trial fails."""

import io
import json
import sqlite3
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from scripts.measure_runtime_owners import Trial, record_trial


class FailedTrial(TestCase):
    def test_timeout_keeps_samples_and_fails_the_job(self) -> None:
        output = io.StringIO()
        with closing(sqlite3.connect(":memory:")) as db:
            trial = Trial(True, db, Path("sample.pdf"), 32)
            trial.delays.append(3.2)
            trial.delivery.append(6.4)
            trial.peak = 2**20
            with (
                patch.object(trial, "start"),
                patch.object(trial, "run", side_effect=TimeoutError("worker stalled")),
                patch.object(trial, "close") as close,
                redirect_stdout(output),
                self.assertRaisesRegex(TimeoutError, "worker stalled"),
            ):
                record_trial(3, trial)
        close.assert_called_once()
        row = json.loads(output.getvalue())
        self.assertEqual((row["trial"], row["owner"], row["pages"]), (3, "separate", 32))
        self.assertEqual(row["queue_ms"], [3.2])
        self.assertEqual(row["delivery_ms"], [6.4])
        self.assertEqual(row["peak_private_mib"], 1)
        self.assertIn("TimeoutError: worker stalled", row["error"])
        self.assertNotIn("checks", row)


class PairedScores(TestCase):
    @staticmethod
    def rows():
        return [
            {
                "trial": trial,
                "owner": owner,
                "pages": pages,
                "reports": 24,
                "owner_survived": True,
                "delivery_p95_ms": delay,
                "delivery_ms": [delay] * 24,
                "queue_ms": [20 if owner == "python" else 21] * 24,
                "peak_private_mib": 100 if owner == "python" else 116,
                "recovery_ms": 100 if owner == "python" else 110,
            }
            for pages in (2, 32)
            for trial in range(1, 19)
            for owner, delay in (("python", 50), ("rust", 45))
        ]

    def test_all_confirmed_limits_count_and_pairs_survive_reordering(self):
        from scripts.owner_trial import score

        rows = self.rows()
        result = score(rows[::-1])
        self.assertEqual(result["wins"], 18)
        self.assertEqual(result["interval_ms"], [5, 5])
        self.assertTrue(all(result["criteria"].values()))
        for row in rows:
            if row["owner"] == "rust":
                row["peak_private_mib"] = 117
                row["delivery_p95_ms"] = 51
                row["delivery_ms"] = [51] * 24
        failed = score(rows)["criteria"]
        for metric in ("wins", "interval", "long_ms", "long_percent", "memory"):
            self.assertFalse(failed[metric])

    def test_a_missing_or_failed_trial_cannot_be_scored(self):
        from scripts.owner_trial import score

        rows = self.rows()
        with self.assertRaises(ValueError) as failure:
            score(rows[1:])
        self.assertEqual("incomplete pairs", str(failure.exception))
        rows[0]["error"] = "timeout"
        with self.assertRaises(ValueError) as failure:
            score(rows)
        self.assertEqual("incomplete pairs", str(failure.exception))


class OwnerExit(TestCase):
    def test_windows_poll_break_only_recovers_the_injected_exit(self):
        from unittest.mock import Mock

        with closing(sqlite3.connect(":memory:")) as db:
            trial = Trial(False, db, Path("sample.pdf"), 32)
            trial.channel = Mock()
            trial.channel.poll.side_effect = BrokenPipeError("pipe ended")
            trial.process = Mock(exitcode=73)
            with (
                patch.object(trial, "close"),
                patch.object(trial, "start") as restart,
                patch("scripts.measure_runtime_owners.private_bytes", return_value=0),
            ):
                self.assertEqual(trial.burst(1, die=True), 0)
                with self.assertRaises(BrokenPipeError):
                    trial.burst(1)
                trial.process.exitcode = 1
                with self.assertRaisesRegex(RuntimeError, "unexpected owner exit"):
                    trial.burst(1, die=True)
                restart.assert_called_once()
