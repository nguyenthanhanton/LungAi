"""Official Sybil inference adapter on original or RED-CNN-derived CT DICOM.

Run inside a dedicated Conda environment with Sybil and PyTorch installed.
Sybil checkpoint download may happen on first use per official library.
"""
import argparse
import json
from pathlib import Path

def infer(directory, model_name="sybil_ensemble", input_variant="original"):
    if input_variant not in ("original", "v1", "v2"):
        raise ValueError("Unsupported Sybil input variant")
    from sybil import Serie, Sybil
    files = sorted(Path(directory).glob("*.dcm"))
    if len(files) < 2:
        raise ValueError("Sybil cần series CT gồm nhiều lát DICOM.")
    # Serie sorts DICOM by anatomical position according to official Sybil docs.
    serie = Serie([str(p) for p in files])
    model = Sybil(model_name)
    prediction = model.predict([serie])
    if len(prediction.scores) != 1 or len(prediction.scores[0]) != 6:
        raise ValueError("Đầu ra Sybil không chứa đúng 6 mốc nguy cơ.")
    risks = [float(x) for x in prediction.scores[0]]
    if any(x < 0 or x > 1 for x in risks):
        raise ValueError("Đầu ra Sybil nằm ngoài [0,1].")
    return {
        "model": model_name,
        "input": "original DICOM (no RED-CNN)" if input_variant == "original" else f"RED-CNN {input_variant} derived DICOM",
        "input_variant": input_variant,
        "risk_1_to_6_years": risks,
        "units": "probability",
        "slice_count": len(files),
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--model", default="sybil_ensemble")
    parser.add_argument("--input-variant", default="original", choices=["original", "v1", "v2"])
    args = parser.parse_args()
    print(json.dumps(infer(args.input, args.model, args.input_variant), ensure_ascii=False))

if __name__ == "__main__":
    main()
