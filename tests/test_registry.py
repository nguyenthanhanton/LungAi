"""Run using: python -m unittest discover -s tests -v"""
import os
import tempfile
import unittest
from unittest.mock import patch

class RegistryTests(unittest.TestCase):
    def test_patient_and_visit(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"LOCALAPPDATA": folder}):
            from desktop import db
            db.initialize()
            patient_id = db.save_patient({"code": "TEST001", "full_name": "Benh nhan mau"})
            self.assertEqual(len(db.list_patients("TEST")), 1)
            db.save_patient({"code": "TEST001", "full_name": "Da cap nhat"}, patient_id)
            self.assertEqual(db.list_patients("TEST")[0]["full_name"], "Da cap nhat")
            db.add_visit(patient_id, "2026-12-01", "Kiem tra", "Bac si mau", "")
            self.assertEqual(len(db.visits_for(patient_id)), 1)
            with self.assertRaises(ValueError):
                db.save_patient({"code": "", "full_name": ""})

if __name__ == "__main__":
    unittest.main()
