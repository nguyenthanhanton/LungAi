"""One-click research pipeline using existing isolated, pretrained AI workers.

The app environment launches this coordinator, which invokes each model in its
own proven Conda environment. No change to model checkpoints or inference
settings. Output is one JSON summary plus local per-step artifacts.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from desktop.ai_runtime import resolve_python


def worker(module, env_name, args, step):
    exe = resolve_python(env_name)
    root = exe.parent if sys.platform == "win32" else exe.parent.parent
    env = os.environ.copy()
    if sys.platform == "win32":
        extra = [root, root / "Scripts", root / "Library" / "bin"]
    else:
        extra = [root / "bin"]
    env["PATH"] = os.pathsep.join(map(str, extra)) + os.pathsep + env.get("PATH", "")
    env["CONDA_PREFIX"] = str(root)
    print(json.dumps({"progress": step, "environment": env_name}), flush=True)
    cmd = [str(exe), "-m", module, *map(str, args)]
    result = subprocess.run(cmd, cwd=str(Path(__file__).resolve().parents[1]),
                            capture_output=True, text=True, env=env, check=False)
    if result.returncode:
        raise RuntimeError(f"{step} thất bại (exit {result.returncode}): " +
                           (result.stderr or result.stdout)[-2400:])
    data = None
    for line in reversed(result.stdout.splitlines()):
        try:
            candidate = json.loads(line)
        except ValueError:
            continue
        if isinstance(candidate, dict):
            data = candidate
            break
    if data is None:
        raise RuntimeError(f"{step}: không có kết quả JSON")
    print(json.dumps({"completed_step": step}), flush=True)
    return data


def run(input_dir, output_dir, checkpoint, bundle, sybil_env, detector_env, redcnn_env):
    source = Path(input_dir).resolve()
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if not list(source.glob("*.dcm")):
        raise FileNotFoundError("Không tìm thấy CT DICOM.")
    if not Path(checkpoint).is_file():
        raise FileNotFoundError("Thiếu checkpoint RED-CNN v1.")
    if not (Path(bundle) / "models" / "model.pt").is_file():
        raise FileNotFoundError("Thiếu checkpoint MONAI.")
    if not (Path(bundle) / "configs" / "inference.json").is_file():
        raise FileNotFoundError("Thiếu MONAI inference.json.")

    # Save partial provenance if a later stage fails; never overwrite original CT.
    manifest = output / "pipeline_progress.json"
    results = {"pipeline": "redcnn_v1 + sybil_original + sybil_v1 + monai_original",
               "source_dicom_directory": str(source), "steps": {}}
    def save(step, value):
        results["steps"][step] = value
        manifest.write_text(json.dumps(results, ensure_ascii=False, indent=2),
                            encoding="utf-8")

    red = worker("desktop.redcnn_worker", redcnn_env,
                 ["--input", source, "--checkpoint", checkpoint,
                  "--output", output / "redcnn_v1", "--variant", "v1"],
                 "RED-CNN v1 — khử nhiễu")
    save("redcnn_v1", red)
    orig = worker("desktop.sybil_worker", sybil_env,
                  ["--input", source, "--input-variant", "original"],
                  "Sybil — CT gốc")
    save("sybil_original", orig)
    enhanced = worker("desktop.sybil_worker", sybil_env,
                      ["--input", red["derived_dicom_directory"],
                       "--input-variant", "v1"],
                      "Sybil — CT tăng cường")
    save("sybil_v1", enhanced)
    detection = worker("desktop.detector_worker", detector_env,
                       ["--input", source, "--bundle", bundle,
                        "--output", output / "monai"],
                       "MONAI — vùng ứng viên nốt phổi")
    save("monai", detection)
    results["status"] = "completed"
    results["result_version"] = 1
    results["coordinate_status"] = "UNVALIDATED: exploratory overlay only"
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--sybil-env", default=os.environ.get("LUNGAI_SYBIL_ENV", "lungai-sybil-clean"))
    parser.add_argument("--detector-env", default=os.environ.get("LUNGAI_DETECTOR_ENV", "lungai-detector-clean"))
    parser.add_argument("--redcnn-env", default="lungai-redcnn")
    args = parser.parse_args()
    print(json.dumps(run(args.input, args.output, args.checkpoint, args.bundle,
                         args.sybil_env, args.detector_env, args.redcnn_env),
                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
