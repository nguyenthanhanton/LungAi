"""Validate RED-CNN derived CT before reusing it as Sybil input.

Read-only. Does not require torch, access the database, or mutate patient data.
Checks correspondence of NPY float32 HU and DICOM int16 representations,
slice count, UIDs and basic geometry. This is a technical QA, not a clinical
image-quality assessment.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pydicom


def validate(folder, expected_count=None):
    root = Path(folder).expanduser().resolve()
    derived = root / "derived_dicom"
    arrays = sorted(root.glob("*.npy"))
    dicoms = sorted(derived.glob("*.dcm"))
    problems = []
    if not arrays or len(arrays) != len(dicoms):
        problems.append(f"Counts mismatch: npy={len(arrays)}, dicom={len(dicoms)}")
    if expected_count is not None and len(arrays) != expected_count:
        problems.append(f"Expected {expected_count} slices but found {len(arrays)}")
    series_uids = set()
    sop_uids = set()
    shapes = set()
    spacing = set()
    orientations = set()
    nonfinite = 0
    clipped = 0
    total_pixels = 0
    max_roundtrip_error = 0.0
    hu_min = float("inf")
    hu_max = float("-inf")
    changed_pixels = 0
    for i, (npypath, dcmpath) in enumerate(zip(arrays, dicoms)):
        if npypath.stem != dcmpath.stem:
            problems.append(f"Slice {i}: filename mismatch {npypath.name} / {dcmpath.name}")
        hu = np.load(npypath, allow_pickle=False)
        ds = pydicom.dcmread(dcmpath)
        raw = ds.pixel_array
        if hu.ndim != 2 or raw.shape != hu.shape:
            problems.append(f"Slice {i}: invalid shape {hu.shape}/{raw.shape}")
            continue
        if not np.issubdtype(hu.dtype, np.floating):
            problems.append(f"Slice {i}: NPY is not floating-point HU")
        shapes.add(hu.shape)
        series_uids.add(str(getattr(ds, "SeriesInstanceUID", "")))
        uid = str(getattr(ds, "SOPInstanceUID", ""))
        if not uid or uid in sop_uids:
            problems.append(f"Slice {i}: missing or duplicate SOPInstanceUID")
        sop_uids.add(uid)
        if getattr(ds, "file_meta", None) is not None:
            meta_uid = str(getattr(ds.file_meta, "MediaStorageSOPInstanceUID", ""))
            if meta_uid != uid:
                problems.append(f"Slice {i}: file_meta SOP UID differs")
        position = getattr(ds, "ImagePositionPatient", None)
        orientation = getattr(ds, "ImageOrientationPatient", None)
        if position is None or orientation is None:
            problems.append(f"Slice {i}: missing spatial DICOM orientation/position")
        else:
            orientations.add(tuple(round(float(v), 5) for v in orientation))
        pxsp = getattr(ds, "PixelSpacing", None)
        if pxsp is None:
            problems.append(f"Slice {i}: missing PixelSpacing")
        else:
            spacing.add(tuple(round(float(v), 5) for v in pxsp))
        if float(getattr(ds, "RescaleSlope", 0)) != 1 or float(getattr(ds, "RescaleIntercept", 9999)) != 0:
            problems.append(f"Slice {i}: unexpected derived RescaleSlope/Intercept")
        finite = np.isfinite(hu)
        nonfinite += int((~finite).sum())
        total_pixels += hu.size
        if not finite.all():
            problems.append(f"Slice {i}: NaN/Inf values")
            continue
        hu_min = min(hu_min, float(hu.min()))
        hu_max = max(hu_max, float(hu.max()))
        clipped += int(((hu < -32768) | (hu > 32767)).sum())
        expected_raw = np.rint(np.clip(hu, -32768, 32767)).astype(np.int16)
        delta = np.abs(raw.astype(np.int32) - expected_raw.astype(np.int32))
        max_roundtrip_error = max(max_roundtrip_error, float(delta.max()))
        changed_pixels += int(np.count_nonzero(delta))
        if np.any(delta):
            problems.append(f"Slice {i}: DICOM pixels differ from NPY HU quantization")
        if not (getattr(ds, "ImageType", None) and "DERIVED" in ds.ImageType):
            problems.append(f"Slice {i}: DICOM not marked DERIVED")
    if len(series_uids) != 1 or "" in series_uids:
        problems.append("Derived slices do not share one nonempty SeriesInstanceUID")
    if len(shapes) != 1:
        problems.append("Derived slices have inconsistent shapes")
    if len(spacing) != 1:
        problems.append("Derived slices have inconsistent pixel spacing")
    if len(orientations) != 1:
        problems.append("Derived slices have inconsistent orientation")
    if clipped:
        problems.append(f"Output range overflow would clip {clipped} pixels in DICOM int16")
    return {
        "output_directory": str(root),
        "npy_count": len(arrays),
        "derived_dicom_count": len(dicoms),
        "image_shapes": [list(x) for x in sorted(shapes)],
        "hu_range_npy": [hu_min, hu_max] if total_pixels else None,
        "pixels_total": total_pixels,
        "nonfinite_pixels": nonfinite,
        "dicom_int16_clipped_pixels": clipped,
        "npy_vs_dicom_pixel_mismatches": changed_pixels,
        "max_roundtrip_pixel_error": max_roundtrip_error,
        "technical_checks_pass": not problems,
        "problems": problems[:30],
        "warning": (
            "Technical consistency only. Does not verify original CT geometry, "
            "ordering, preprocessing compatibility or denoising accuracy. "
            "Do not use for clinical diagnosis."
        ),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--expected-count", type=int, default=None)
    opts = parser.parse_args()
    result = validate(opts.output, opts.expected_count)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    if not result["technical_checks_pass"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
