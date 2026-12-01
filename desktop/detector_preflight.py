"""Read-only readiness report for the experimental MONAI nodule bundle."""
import argparse
import json
from pathlib import Path
import sys


def inspect_bundle(bundle):
    root = Path(bundle).expanduser().resolve()
    files = {
        "inference_config": root / "configs" / "inference.json",
        "checkpoint": root / "models" / "model.pt",
        "metadata": root / "configs" / "metadata.json",
    }
    result = {
        "bundle": str(root),
        "files": {key: {"exists": path.is_file(),
                        "bytes": path.stat().st_size if path.is_file() else None}
                  for key, path in files.items()},
        "ready_for_trial": False,
        "inference_verified": False,
        "notes": [],
    }
    if not all(path.is_file() for path in files.values()):
        result["notes"].append("Missing MONAI bundle components. Download official MONAI/lung_nodule_ct_detection release.")
    try:
        import monai
        result["monai_version"] = monai.__version__
    except ImportError as exc:
        result["notes"].append("Cannot import monai: " + str(exc))
    try:
        import SimpleITK as sitk
        result["simpleitk_version"] = sitk.Version_VersionString()
    except ImportError as exc:
        result["notes"].append("Cannot import SimpleITK: " + str(exc))
    try:
        import torch
        result["torch_version"] = torch.__version__
        result["cuda_available"] = torch.cuda.is_available()
        result["execution_device"] = "cuda" if result["cuda_available"] else "cpu"
        if not result["cuda_available"]:
            result["notes"].append("PyTorch is CPU-only (or CUDA unavailable). MONAI 3D CPU inference may be extremely slow and memory-intensive; do not assume ready_for_trial means feasible inference.")
        if result["cuda_available"]:
            result["gpu"] = torch.cuda.get_device_name(0)
            vram = torch.cuda.get_device_properties(0).total_memory / 1024**3
            result["vram_gb"] = round(vram, 2)
            if vram < 8:
                result["notes"].append("Limited VRAM: 3D inference may run out of GPU memory; no validated low-VRAM configuration.")
    except ImportError as exc:
        result["notes"].append("Cannot import torch: " + str(exc))
    if files["inference_config"].is_file():
        try:
            result["config_fields"] = sorted(json.loads(
                files["inference_config"].read_text(encoding="utf-8")
            ).keys())
        except (ValueError, UnicodeError) as exc:
            result["notes"].append("Cannot parse inference.json: " + str(exc))
    result["ready_for_trial"] = (
        all(path.is_file() for path in files.values())
        and all(key in result for key in ("monai_version", "simpleitk_version", "torch_version", "config_fields"))
    )
    result["notes"].append("ready_for_trial checks dependencies and files only; inference_verified remains false until a real CT run succeeds.")
    result["notes"].append("ITK factory version mismatch warnings should be investigated before relying on DICOM spatial orientation.")
    result["notes"].append("Preflight is not proof of accurate coordinates, full inference, or clinical performance.")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", default=str(
        Path(__file__).resolve().parent.parent / "external" / "monai_lung_nodule"
    ))
    args = parser.parse_args()
    report = inspect_bundle(args.bundle)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not report["ready_for_trial"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
