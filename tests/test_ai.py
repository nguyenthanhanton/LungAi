"""Test that AI metadata is linked to the right CT and never fabricated."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop import db

class AIRunsTests(unittest.TestCase):
    def test_ai_run_persistence(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                db.initialize()
                patient_id = db.save_patient({
                    "code": "SYN_AI", "full_name": "Synthetic only"
                })
                with db.connect() as conn:
                    conn.execute(
                        """INSERT INTO ct_series(
                           patient_id,study_uid,series_uid,description,slice_count,storage_key)
                           VALUES (?,?,?,?,?,?)""",
                        (patient_id, "1.2.3.4", "1.2.3.5", "synthetic", 2, "synthetic_key"),
                    )
                series_id = db.list_ct_series(patient_id)[0]["id"]
                run_id = db.create_ai_run(series_id, "RED-CNN", "v1", "dummy.pt")
                self.assertEqual(db.list_ai_runs(series_id)[0]["status"], "queued")
                db.finish_ai_run(run_id, "unavailable", error="Missing checkpoint")
                self.assertEqual(db.list_ai_runs(series_id)[0]["status"], "unavailable")
                self.assertIn("Missing checkpoint", db.list_ai_runs(series_id)[0]["error"])
                db.initialize()
                self.assertEqual(len(db.list_ai_runs(series_id)), 1)
                with self.assertRaises(ValueError):
                    db.create_ai_run(9999999, "Sybil")
                with self.assertRaises(ValueError):
                    db.finish_ai_run(run_id, "invented", result={"score": 0.5})

if __name__ == "__main__":
    unittest.main()
