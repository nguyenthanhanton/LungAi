"""Read-only preliminary plausibility checks for MONAI 3D box coordinates.

Does NOT validate the coordinate convention of the MONAI bundle, orientation,
postprocessing or correctness of candidate detections. Never use this to
automatically overlay results on patient CTs.
"""
import argparse
import itertools
import json
import math
from pathlib import Path

import SimpleITK as sitk


def inspect(output):
    root = Path(output).expanduser().resolve()
    image_path = root / "input" / "volume.mha"
    preds_path = root / "predictions" / "detections.json"
    if not image_path.is_file() or not preds_path.is_file():
        raise FileNotFoundError("Expected input/volume.mha and predictions/detections.json inside output directory")
    image = sitk.ReadImage(str(image_path))
    if image.GetDimension() != 3:
        raise ValueError("Image is not 3D")
    raw = json.loads(preds_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or len(raw) != 1 or not isinstance(raw[0], dict):
        raise ValueError("Expect one MONAI prediction object")
    item = raw[0]
    boxes = item.get("box", [])
    scores = item.get("label_scores", [])
    if not isinstance(boxes, list) or not isinstance(scores, list) or len(boxes) != len(scores):
        raise ValueError("Invalid MONAI prediction boxes/scores")
    size = image.GetSize()

    def candidate(center, dims):
        index = image.TransformPhysicalPointToContinuousIndex(tuple(center))
        # Test candidate center and all 8 axis-aligned world-space corners.
        corners = itertools.product((-0.5, 0.5), repeat=3)
        corner_indices = [
            image.TransformPhysicalPointToContinuousIndex(
                tuple(center[i] + offsets[i] * dims[i] for i in range(3))
            )
            for offsets in corners
        ]
        in_bounds = lambda xyz: all(0 <= xyz[i] <= size[i] - 1 for i in range(3))
        return {
            "center_index_xyz": [round(float(v), 3) for v in index],
            "estimated_slice_index_0_based": int(round(index[2])),
            "center_inside_volume": in_bounds(index),
            "all_box_corners_inside_volume": all(in_bounds(q) for q in corner_indices),
        }

    rows = []
    for number, (box, score) in enumerate(zip(boxes, scores), start=1):
        if len(box) != 6 or not all(math.isfinite(float(x)) for x in box):
            raise ValueError("Malformed world box")
        center = [float(x) for x in box[:3]]
        dims = [float(x) for x in box[3:]]
        if any(d <= 0 for d in dims):
            raise ValueError("Nonpositive box dimensions")
        rows.append({
            "candidate": number,
            "detector_score": round(float(score), 6),
            "box_world_center_as_reported": center,
            "box_world_size_as_reported": dims,
            "hypothesis_LPS": candidate(center, dims),
            "hypothesis_RAS_converted_to_LPS": candidate([-center[0], -center[1], center[2]], dims),
        })
    return {
        "image_size_xyz": list(size),
        "spacing_mm_xyz": list(image.GetSpacing()),
        "origin_mm_xyz": list(image.GetOrigin()),
        "direction": list(image.GetDirection()),
        "candidate_count": len(rows),
        "candidates": rows,
        "coordinate_status": "UNVALIDATED",
        "warning": "This is only an in-volume plausibility check; in-bounds does NOT prove LPS/RAS interpretation, orientation, box shape or lesion identity. No overlay has been produced.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, help="Existing completed MONAI run directory")
    args = parser.parse_args()
    print(json.dumps(inspect(args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
