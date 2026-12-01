"""Experimental MONAI bundle adapter for 3D pulmonary nodule detection.

Requires downloaded MONAI/lung_nodule_ct_detection bundle, original CT
geometry and package dependencies. The emitted world-coordinate boxes MUST
be validated against annotated CTs before overlay on patient slices.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import SimpleITK as sitk
import pydicom

def infer(input_dir, bundle_dir, output_dir, prepare_only=False, low_memory=False):
    files = sorted(Path(input_dir).glob("*.dcm"))
    if len(files) < 2:
        raise ValueError("MONAI cần thể tích CT có nhiều lát cắt DICOM.")
    ordered = []
    normal_reference = None
    for path in files:
        ds = pydicom.dcmread(str(path), stop_before_pixels=True)
        if not hasattr(ds, "ImagePositionPatient") or not hasattr(ds, "ImageOrientationPatient"):
            raise ValueError("Missing DICOM orientation or position")
        o = [float(v) for v in ds.ImageOrientationPatient]
        normal = (o[1]*o[5]-o[2]*o[4], o[2]*o[3]-o[0]*o[5], o[0]*o[4]-o[1]*o[3])
        if normal_reference is None:
            normal_reference = normal
        elif max(abs(a-b) for a,b in zip(normal,normal_reference)) > 1e-5:
            raise ValueError("Mixed DICOM orientations")
        pos = [float(v) for v in ds.ImagePositionPatient]
        ordered.append((sum(a*b for a,b in zip(pos,normal_reference)),path))
    ordered.sort(key=lambda item: item[0])
    if any(b[0] <= a[0] for a,b in zip(ordered, ordered[1:])):
        raise ValueError("Duplicate/non-monotonic anatomical positions")
    files = [item[1] for item in ordered]
    bundle = Path(bundle_dir).resolve()
    config = bundle / "configs" / "inference.json"
    weights = bundle / "models" / "model.pt"
    if not config.is_file() or not weights.is_file():
        raise FileNotFoundError(
            "MONAI bundle chưa đầy đủ: cần configs/inference.json và models/model.pt"
        )
    dest = Path(output_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    # ImageSeriesReader derives spacing, direction and origin from DICOM.
    reader = sitk.ImageSeriesReader()
    reader.SetFileNames([str(p) for p in files])
    volume = reader.Execute()
    if volume.GetDimension() != 3 or volume.GetDepth() != len(files):
        raise ValueError("Không tạo được thể tích 3D tương ứng với số lát CT.")
    if min(volume.GetSpacing()) <= 0:
        raise ValueError("Voxel spacing DICOM không hợp lệ.")
    if volume.GetDepth() < 16:
        raise ValueError("CT quá ít lát để đánh giá detector 3D một cách có ý nghĩa.")
    mha_dir = dest / "input"
    mha_dir.mkdir(exist_ok=True)
    mha_path = mha_dir / "volume.mha"
    sitk.WriteImage(volume, str(mha_path), useCompression=True)
    dataset_path = dest / "single_series.json"
    dataset_path.write_text(json.dumps({
        "validation": [{"image": mha_path.name}]
    }), encoding="utf-8")
    if prepare_only:
        import torch
        config_obj = json.loads(config.read_text(encoding="utf-8"))
        return {
            "status": "prepared_no_inference",
            "slice_count": len(files),
            "volume_size_xyz": list(volume.GetSize()),
            "spacing_mm_xyz": list(volume.GetSpacing()),
            "mha_path": str(mha_path),
            "datalist_path": str(dataset_path),
            "checkpoint_bytes": weights.stat().st_size,
            "torch_version": torch.__version__,
            "cuda_available": torch.cuda.is_available(),
            "bundle_device_setting": str(config_obj.get("device")),
            "warning": "No inference run. Review memory and bundle configuration before proceeding."
        }
    pred_dir = dest / "predictions"
    pred_dir.mkdir(exist_ok=True)
    pred_name = "detections.json"
    command = [
        sys.executable, "-m", "monai.bundle", "run",
        "--config_file", str(config),
        "--bundle_root", str(bundle),
        "--data_list_file_path", str(dataset_path),
        "--dataset_dir", str(mha_dir),
        "--output_dir", str(pred_dir),
        "--output_filename", pred_name,
        "--whether_raw_luna16", "true",
    ]
    if low_memory:
        # Experimental CPU-friendly settings, not validated for detection accuracy.
        # MONAI bundle supports nested config override keys using '#'.
        command.extend([
            "--force_sliding_window", "true",
            "--infer_patch_size", "[128, 128, 64]",
            "--amp", "false",
            "--dataloader#num_workers", "0",
        ])
        (dest / "trial_configuration.json").write_text(
            json.dumps({"force_sliding_window": True, "infer_patch_size": [128,128,64],
                        "amp": False, "dataloader#num_workers": 0,
                        "warning": "Experimental memory-reduced inference; results not validated."},
                       indent=2), encoding="utf-8")
    # Official MONAI checkpoint was serialized with CUDA tensor storages.
    # When using CPU-only PyTorch, map these storages to CPU without
    # modifying checkpoint weights, network, patch size or other defaults.
    import torch
    if not torch.cuda.is_available():
        command.extend(["--checkpointloader#map_location", "cpu"])
    result = subprocess.run(
        command, cwd=str(bundle), text=True, capture_output=True,
        timeout=60 * 60, check=False,
    )
    (dest / "monai_stdout.log").write_text(result.stdout or "", encoding="utf-8", errors="replace")
    (dest / "monai_stderr.log").write_text(result.stderr or "", encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(
            "MONAI bundle inference failed: " +
            (result.stderr or result.stdout)[-1400:]
        )
    predictions = pred_dir / pred_name
    if not predictions.is_file():
        raise FileNotFoundError("MONAI không tạo file dự đoán JSON.")
    payload = json.loads(predictions.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or len(payload) != 1:
        raise ValueError("Cấu trúc JSON MONAI không phù hợp một CT series.")
    item = payload[0]
    boxes = item.get("box")
    scores = item.get("label_scores")
    labels = item.get("label")
    if not isinstance(boxes, list) or not isinstance(scores, list) or len(boxes) != len(scores):
        raise ValueError("MONAI không trả về boxes/scores hợp lệ.")
    if not isinstance(labels, list) or len(labels) != len(boxes):
        raise ValueError("MONAI không trả về nhãn tương ứng.")
    nodules = []
    for box, score, label in zip(boxes, scores, labels):
        if len(box) != 6 or not 0 <= float(score) <= 1:
            raise ValueError("Box 3D hoặc điểm tin cậy không hợp lệ.")
        nodules.append({
            "box_world_cccwhd": [float(value) for value in box],
            "score": float(score),
            "class_label": int(label),
        })
    return {
        "model": "MONAI lung_nodule_ct_detection",
        "checkpoint_path": str(weights),
        "input": "DICOM original CT via SimpleITK 3D MHA",
        "world_boxes": nodules,
        "nodule_count": len(nodules),
        "coordinate_status": "UNVALIDATED: do not overlay on source DICOM",
        "slice_count": len(files),
        "source_spacing_mm": list(volume.GetSpacing()),
        "inference_json": str(predictions),
    }

def main():
    parser = argparse.ArgumentParser()
    input_opts = parser.add_mutually_exclusive_group(required=True)
    input_opts.add_argument("--input")
    input_opts.add_argument("--series-id", type=int)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--low-memory", action="store_true", help="Experimental sliding window [128,128,64], AMP off, DataLoader workers 0")
    options = parser.parse_args()
    input_dir = options.input
    if options.series_id is not None:
        from desktop import db, dicom_store
        series = next((row for row in db.list_ct_series() if row["id"] == options.series_id), None)
        if series is None:
            raise ValueError(f"No stored CT series with id={options.series_id}")
        input_dir = str(dicom_store.stored_files(series)[0].parent)
    print(json.dumps(infer(input_dir, options.bundle, options.output, options.prepare_only, options.low_memory),
                     ensure_ascii=False))

if __name__ == "__main__":
    main()
