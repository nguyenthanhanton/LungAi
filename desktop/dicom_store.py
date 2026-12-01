"""Local DICOM CT import and image helpers, for anonymized research data only."""
from dataclasses import dataclass
from pathlib import Path
import shutil
import uuid

import numpy as np
import pydicom
from pydicom.errors import InvalidDicomError

from desktop import db

MAX_FILES = 3000
MAX_FILE_BYTES = 512 * 1024 * 1024

@dataclass
class Candidate:
    study_uid: str
    series_uid: str
    description: str
    study_date: str
    files: list

    @property
    def slice_count(self):
        return len(self.files)

def storage_root():
    root = db.database_path().parent / "dicom_store"
    root.mkdir(parents=True, exist_ok=True)
    return root

def scan_ct_folder(folder):
    """Find classic single-frame CT DICOM series without decoding pixels yet.

    Enhanced multi-frame objects are deliberately not supported in this first viewer.
    """
    source = Path(folder)
    if not source.is_dir():
        raise ValueError("Chọn một thư mục DICOM hợp lệ.")
    candidates = {}
    count = 0
    for path in source.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        count += 1
        if count > MAX_FILES:
            raise ValueError(f"Thư mục vượt quá {MAX_FILES} file. Hãy chọn một series nhỏ hơn.")
        if path.stat().st_size > MAX_FILE_BYTES:
            continue
        try:
            dcm = pydicom.dcmread(str(path), stop_before_pixels=True)
        except (InvalidDicomError, OSError, ValueError):
            continue
        if str(getattr(dcm, "Modality", "")).upper() != "CT":
            continue
        if int(getattr(dcm, "NumberOfFrames", 1)) != 1:
            continue
        series_uid = str(getattr(dcm, "SeriesInstanceUID", ""))
        study_uid = str(getattr(dcm, "StudyInstanceUID", ""))
        if not series_uid or not study_uid or not getattr(dcm, "SOPInstanceUID", None):
            continue
        if not getattr(dcm, "Rows", None) or not getattr(dcm, "Columns", None):
            continue
        key = (study_uid, series_uid)
        if key not in candidates:
            candidates[key] = Candidate(
                study_uid=study_uid,
                series_uid=series_uid,
                description=str(getattr(dcm, "SeriesDescription", "")),
                study_date=str(getattr(dcm, "StudyDate", "")),
                files=[],
            )
        position = getattr(dcm, "ImagePositionPatient", None)
        orientation = getattr(dcm, "ImageOrientationPatient", None)
        try:
            if position is not None and orientation is not None:
                a = np.asarray(orientation[:3], dtype=float)
                b = np.asarray(orientation[3:6], dtype=float)
                normal = np.cross(a, b)
                sort_value = float(np.dot(normal, np.asarray(position, dtype=float)))
                sort_key = (0, sort_value)
            elif position is not None:
                sort_key = (1, float(position[2]))
            else:
                sort_key = (2, int(getattr(dcm, "InstanceNumber", 0)))
        except (ValueError, TypeError, IndexError):
            sort_key = (3, path.name)
        candidates[key].files.append((sort_key, path))
    for candidate in candidates.values():
        candidate.files.sort(key=lambda item: (item[0], item[1].name))
        candidate.files = [path for _, path in candidate.files]
    return sorted(candidates.values(), key=lambda x: (x.study_date, x.series_uid), reverse=True)

def import_series(candidate, patient_id, visit_id=None):
    """Copy one series into an application-managed folder, then commit its DB metadata."""
    if db.get_patient(patient_id) is None:
        raise ValueError("Bệnh nhân không tồn tại.")
    if not candidate.files:
        raise ValueError("Series không chứa lát cắt CT hợp lệ.")
    key = str(uuid.uuid4())
    dest = storage_root() / key
    dest.mkdir()
    try:
        for index, source in enumerate(candidate.files):
            shutil.copy2(source, dest / f"{index:05d}.dcm")
        identifier = db.add_ct_series(
            patient_id, visit_id,
            {
                "study_uid": candidate.study_uid,
                "series_uid": candidate.series_uid,
                "description": candidate.description,
                "study_date": candidate.study_date,
                "slice_count": len(candidate.files),
            },
            key,
        )
        return identifier
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise

def stored_files(series_record):
    key = str(series_record["storage_key"])
    if not key or "/" in key or "\\" in key or key in (".", ".."):
        raise ValueError("Đường dẫn lưu trữ không hợp lệ.")
    folder = storage_root() / key
    files = sorted(folder.glob("*.dcm"))
    if len(files) != series_record["slice_count"]:
        raise FileNotFoundError("Thiếu file DICOM của series đã lưu; hãy kiểm tra bản sao lưu.")
    return files

def render_slice(path, center=-600.0, width=1500.0):
    """Return an 8-bit lung-window image, with dimensions, from CT pixel data."""
    dcm = pydicom.dcmread(str(path))
    image = np.asarray(dcm.pixel_array)
    if image.ndim != 2:
        raise ValueError("Chưa hỗ trợ dữ liệu DICOM đa khung hoặc đa kênh.")
    slope = float(getattr(dcm, "RescaleSlope", 1))
    intercept = float(getattr(dcm, "RescaleIntercept", 0))
    hu = image.astype(np.float32) * slope + intercept
    width = max(1.0, float(width))
    low = float(center) - width / 2
    normalized = np.clip((hu - low) * (255.0 / width), 0, 255).astype(np.uint8)
    if str(getattr(dcm, "PhotometricInterpretation", "")) == "MONOCHROME1":
        normalized = 255 - normalized
    return np.ascontiguousarray(normalized)
