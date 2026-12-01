"""CT import/viewer tests using generated, non-patient DICOM images."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pydicom
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, CTImageStorage, generate_uid

from desktop import db, dicom_store

def make_ct(path, study_uid, series_uid, instance):
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = CTImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.ImplementationClassUID = generate_uid()
    ds = FileDataset(str(path), {}, file_meta=meta, preamble=b"\0" * 128)
    ds.SOPClassUID = CTImageStorage
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = study_uid
    ds.SeriesInstanceUID = series_uid
    ds.Modality = "CT"
    ds.StudyDate = "20261201"
    ds.SeriesDescription = "Synthetic research test"
    ds.InstanceNumber = instance
    ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
    ds.ImagePositionPatient = [0, 0, instance * 2]
    ds.Rows = 4
    ds.Columns = 4
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 1
    ds.RescaleSlope = 1
    ds.RescaleIntercept = -1024
    ds.PixelData = (np.ones((4, 4), dtype=np.int16) * instance).tobytes()
    ds.save_as(str(path), enforce_file_format=True)

class CTTests(unittest.TestCase):
    def test_ct_scan_import_and_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                db.initialize()
                patient_id = db.save_patient({"code": "SYN001", "full_name": "Synthetic"})
                doctor_id = db.save_doctor({"code": "BS_CT", "full_name": "Bac si mau"})
                db.add_visit(patient_id, "2026-12-01", "Test", doctor_id, "")
                visit_id = db.visits_for(patient_id)[0]["id"]
                source = Path(folder) / "source"
                source.mkdir()
                study_uid = generate_uid()
                series_uid = generate_uid()
                for i in (3, 1, 2):
                    make_ct(source / f"slice_{i}.dcm", study_uid, series_uid, i)
                candidates = dicom_store.scan_ct_folder(source)
                self.assertEqual(len(candidates), 1)
                self.assertEqual(candidates[0].slice_count, 3)
                self.assertEqual([p.stem for p in candidates[0].files],
                                 ["slice_1", "slice_2", "slice_3"])
                series_id = dicom_store.import_series(candidates[0], patient_id, visit_id)
                records = db.list_ct_series(patient_id)
                self.assertEqual(records[0]["id"], series_id)
                self.assertEqual(records[0]["visit_id"], visit_id)
                self.assertEqual(records[0]["slice_count"], 3)
                files = dicom_store.stored_files(records[0])
                self.assertEqual(len(files), 3)
                image = dicom_store.render_slice(files[0])
                self.assertEqual(image.shape, (4, 4))
                self.assertEqual(image.dtype, np.uint8)
                db.initialize()
                self.assertEqual(len(db.list_ct_series(patient_id)), 1)
                with self.assertRaises(Exception):
                    dicom_store.import_series(candidates[0], patient_id, visit_id)

if __name__ == "__main__":
    unittest.main()
