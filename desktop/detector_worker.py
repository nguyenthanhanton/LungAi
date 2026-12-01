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

def infer(input_dir, bundle_dir, output_dir):
    files = sorted(Path(input_dir).glob("*.dcm"))
    if len(files) < 2:
        raise ValueError("MONAI cần thể tích CT có nhiều lát cắt DICOM.")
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
    result = subprocess.run(
        command, cwd=str(bundle), text=True, capture_output=True,
        timeout=60 * 60, check=False,
    )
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
    parser.add_argument("--input", required=True)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--output", required=True)
    options = parser.parse_args()
    print(json.dumps(infer(options.input, options.bundle, options.output),
                     ensure_ascii=False))

if __name__ == "__main__":
    main()
