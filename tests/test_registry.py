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
            doctor_id = db.save_doctor({
                "code": "BS001", "full_name": "Bac si mau",
                "specialty": "Ho hap", "phone": "0912345678",
            })
            db.add_visit(patient_id, "2026-12-01", "Kiem tra", doctor_id, "")
            self.assertEqual(len(db.visits_for(patient_id)), 1)
            self.assertEqual(db.visits_for(patient_id)[0]["doctor_id"], doctor_id)
            self.assertEqual(db.visits_for(patient_id)[0]["clinician"], "Bac si mau")
            self.assertEqual(len(db.list_doctors(active_only=True)), 1)
            with self.assertRaises(ValueError):
                db.add_visit(patient_id, "2026-12-01", "Kiem tra", 999999, "")
            from desktop.validators import normalize_vn_mobile
            self.assertEqual(normalize_vn_mobile("+84912345678"), "0912345678")
            self.assertEqual(normalize_vn_mobile("098 123 4567"), "0981234567")
            with self.assertRaises(ValueError):
                normalize_vn_mobile("123123123123")
            db.save_patient({
                "code": "TEST001", "full_name": "Da cap nhat",
                "birth_date": "1970-08-15", "smoking_status": "Đang hút",
                "smoking_years": "20", "smoking_frequency": "Hằng ngày",
                "cigarettes_per_day": "10",
            }, patient_id)
            updated = db.list_patients("TEST")[0]
            self.assertEqual(updated["birth_date"], "1970-08-15")
            self.assertEqual(updated["smoking_years"], "20")
            self.assertEqual(updated["smoking_frequency"], "Hằng ngày")
            # Reopening/migrating should not erase existing patient rows.
            db.initialize()
            self.assertEqual(db.list_patients("TEST")[0]["smoking_status"], "Đang hút")
            with self.assertRaises(ValueError):
                db.save_patient({"code": "", "full_name": ""})

if __name__ == "__main__":
    unittest.main()
