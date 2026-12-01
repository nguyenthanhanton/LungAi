"""Read-only RED-CNN checkpoint preflight (never runs CT inference).

Only inspect checkpoints from a trusted source. Requires PyTorch with support
for torch.load(weights_only=True); otherwise refuses untrusted deserialization.
"""
import argparse
import hashlib
import json
from pathlib import Path


def inspect_checkpoint(path):
    import torch
    from desktop.redcnn_worker import architecture

    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Checkpoint missing: {path}")
    try:
        loaded = torch.load(str(path), map_location="cpu", weights_only=True)
    except TypeError as exc:
        raise RuntimeError(
            "Your PyTorch does not support safe weights_only loading. "
            "Upgrade PyTorch in lungai-redcnn; do not disable the safety check."
        ) from exc
    if not isinstance(loaded, dict):
        raise ValueError("Not a RED-CNN state_dict dictionary.")
    state = loaded.get("state_dict", loaded)
    if not isinstance(state, dict):
        raise ValueError("state_dict must be a dictionary.")
    state = {key.removeprefix("module."): value for key, value in state.items()}
    expected = architecture(torch)().state_dict()
    missing = sorted(set(expected) - set(state))
    unexpected = sorted(set(state) - set(expected))
    shape_mismatch = {
        name: {"expected": list(expected[name].shape), "actual": list(state[name].shape)}
        for name in expected.keys() & state.keys()
        if not hasattr(state[name], "shape") or tuple(state[name].shape) != tuple(expected[name].shape)
    }
    passed = not (missing or unexpected or shape_mismatch)
    return {
        "checkpoint": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "torch_version": torch.__version__,
        "architecture": "SSinyu RED-CNN, out_ch=96",
        "compatible_state_dict": passed,
        "parameter_keys": len(state),
        "missing": missing,
        "unexpected": unexpected,
        "shape_mismatch": shape_mismatch,
        "note": "Architecture compatibility does not prove training quality, HU normalization, or clinical validity.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    args = parser.parse_args()
    report = inspect_checkpoint(args.checkpoint)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not report["compatible_state_dict"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
