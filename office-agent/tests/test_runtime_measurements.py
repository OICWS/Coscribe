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
