"""Smoke tests for Conda resolution and persistent AI logs."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop import ai_runtime, db


class RuntimeTests(unittest.TestCase):
    def test_log_saved_on_disk(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ, {"LOCALAPPDATA": temp}):
                ai_runtime.append_log(314, "Process failed to start", stream="ERROR")
                text = ai_runtime.log_path(314).read_text(encoding="utf-8")
                self.assertIn("Process failed to start", text)
                self.assertIn("[ERROR]", text)

    def test_env_candidates_and_missing_env(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            candidates = list(ai_runtime.possible_python_paths(
                "lungai-sybil",
                current_prefix=str(base / "envs" / "lungai-app"),
                environ={},
            ))
            suffix = "python.exe" if os.name == "nt" else "bin/python"
            expected = base / "envs" / "lungai-sybil" / suffix
            self.assertIn(expected, candidates)

    def test_stale_run_recovery_preserves_history(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ, {"LOCALAPPDATA": temp}):
                db.initialize()
                patient_id = db.save_patient({"code": "PT01", "full_name": "Synthetic"})
                with db.connect() as conn:
                    conn.execute(
                        """INSERT INTO ct_series(
                           patient_id,study_uid,series_uid,description,slice_count,storage_key)
                           VALUES (?,?,?,?,?,?)""",
                        (patient_id, "1.5.1", "1.5.2", "synthetic", 2, "synthetic"),
                    )
                sid = db.list_ct_series(patient_id)[0]["id"]
                run_id = db.create_ai_run(sid, "Sybil", "original")
                db.finish_ai_run(run_id, "running")
                self.assertTrue(db.mark_interrupted_ai_run(run_id))
                self.assertFalse(db.mark_interrupted_ai_run(run_id))
                record = db.list_ai_runs(sid)[0]
                self.assertEqual(record["status"], "failed")
                self.assertTrue(record["error"])


if __name__ == "__main__":
    unittest.main()
