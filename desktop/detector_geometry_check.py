"""Read-only MONAI CT geometry preflight without 3D model inference.

Runs in lungai-detector on an anonymized DICOM series directory.
Only reads DICOM metadata and checks ordered 3D geometry via SimpleITK.
No checkpoint load, no pixel array export, no patient metadata in JSON.
"""
import argparse
import json
from pathlib import Path
import sys

import pydicom
import SimpleITK as sitk


def inspect(directory):
    files = sorted(Path(directory).expanduser().resolve().glob("*.dcm"))
    if len(files) < 16:
        raise ValueError("Expected >=16 classic single-frame CT DICOM slices")
    rows = []
    for path in files:
        ds = pydicom.dcmread(path, stop_before_pixels=True)
        if not hasattr(ds, "ImagePositionPatient") or not hasattr(ds, "ImageOrientationPatient"):
            raise ValueError("Missing ImagePositionPatient / ImageOrientationPatient")
        if getattr(ds, "NumberOfFrames", 1) != 1:
            raise ValueError("Enhanced multi-frame DICOM not supported")
        position = [float(x) for x in ds.ImagePositionPatient]
        orient = [float(x) for x in ds.ImageOrientationPatient]
        normal = [
            orient[1]*orient[5] - orient[2]*orient[4],
            orient[2]*orient[3] - orient[0]*orient[5],
            orient[0]*orient[4] - orient[1]*orient[3],
        ]
        projection = sum(a*b for a,b in zip(position, normal))
        rows.append((projection, path, ds))
    rows.sort(key=lambda row: row[0])
    projections = [row[0] for row in rows]
    intervals = [b - a for a, b in zip(projections, projections[1:])]
    if any(gap <= 0 for gap in intervals):
        raise ValueError("Duplicate/non-monotonic DICOM spatial positions")
    if max(intervals) > 1.1 * min(intervals) + 0.01:
        raise ValueError("Inconsistent slice spacing or missing slices; review source series")
    ds0 = rows[0][2]
    baseline_orient = [float(x) for x in ds0.ImageOrientationPatient]
    baseline_spacing = [float(x) for x in ds0.PixelSpacing]
    for _, _, ds in rows[1:]:
        if str(ds.SeriesInstanceUID) != str(ds0.SeriesInstanceUID):
            raise ValueError("Multiple DICOM SeriesInstanceUID detected")
        if any(abs(float(a)-float(b)) > 1e-4 for a,b in zip(ds.ImageOrientationPatient, baseline_orient)):
            raise ValueError("Mixed orientations")
        if any(abs(float(a)-float(b)) > 1e-4 for a,b in zip(ds.PixelSpacing, baseline_spacing)):
            raise ValueError("Mixed pixel spacing")
        if int(ds.Rows) != int(ds0.Rows) or int(ds.Columns) != int(ds0.Columns):
            raise ValueError("Mixed slice dimensions")
    reader = sitk.ImageSeriesReader()
    reader.SetFileNames([str(row[1]) for row in rows])
    volume = reader.Execute()
    size = list(volume.GetSize())
    spacing = list(volume.GetSpacing())
    return {
        "slice_count": len(rows),
        "volume_size_xyz": size,
        "spacing_mm_xyz": spacing,
        "origin_mm_xyz": [round(float(x), 4) for x in volume.GetOrigin()],
        "direction": [round(float(x), 5) for x in volume.GetDirection()],
        "median_slice_step_mm": round(float(sorted(intervals)[len(intervals)//2]), 4),
        "volume_depth_matches": size[2] == len(rows),
        "basic_geometry_pass": size[2] == len(rows) and min(spacing) > 0,
        "warning": "Geometry consistency only; no model inference or coordinate mapping validation.",
    }


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", help="Directory containing anonymized DICOM slices")
    group.add_argument("--series-id", type=int, help="Existing CT series ID in local LungAI database")
    args = parser.parse_args()
    folder = args.input
    if args.series_id is not None:
        from desktop import db, dicom_store
        record = next((x for x in db.list_ct_series() if x["id"] == args.series_id), None)
        if record is None:
            raise ValueError("Series ID not found in local LungAI database")
        folder = str(dicom_store.stored_files(record)[0].parent)
    result = inspect(folder)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if not result["basic_geometry_pass"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
