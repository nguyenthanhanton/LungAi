"""Diagnose OpenMP runtime collisions in a Windows Conda environment.

Read-only: does not rename or delete DLLs, install packages, or bypass
Intel's duplicate runtime protection. Run within lungai-sybil.
"""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import textwrap

LIB_NAMES = {"libiomp5md.dll", "libomp.dll", "libomp140.x86_64.dll", "vcomp140.dll"}

def candidates():
    prefix = Path(sys.prefix)
    roots = [
        prefix / "Library" / "bin",
        prefix / "Lib" / "site-packages" / "torch" / "lib",
        prefix / "Lib" / "site-packages" / "numpy" / ".libs",
        prefix / "Lib" / "site-packages" / "numpy.libs",
        prefix / "Lib" / "site-packages" / "cv2",
        prefix / "Lib" / "site-packages" / "sklearn",
        prefix / "Lib" / "site-packages" / "scipy",
    ]
    found = []
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*.dll"):
            if path.name.lower() in LIB_NAMES:
                found.append(path)
    return sorted(set(found))

def probe(imports):
    snippet = (
        "import importlib; "
        + "; ".join(f"importlib.import_module({name!r})" for name in imports)
        + "; print('IMPORTS_OK', flush=True)"
    )
    child_env = os.environ.copy()
    child_env.pop("KMP_DUPLICATE_LIB_OK", None)
    try:
        result = subprocess.run(
            [sys.executable, "-c", snippet],
            text=True, encoding="utf-8", errors="replace", capture_output=True,
            env=child_env, timeout=90,
        )
        return result.returncode, (result.stdout + "\n" + result.stderr)[-1200:]
    except subprocess.TimeoutExpired:
        return "TIMEOUT", "Probe exceeded 90 seconds."

def compute_probe(label, program):
    """Use a separate subprocess: an OpenMP abort cannot terminate the app."""
    env = os.environ.copy()
    env.pop("KMP_DUPLICATE_LIB_OK", None)
    env["PYTHONUNBUFFERED"] = "1"
    try:
        result = subprocess.run(
            [sys.executable, "-c", program], capture_output=True, text=True,
            encoding="utf-8", errors="replace", env=env, timeout=180,
        )
        print(f"\\nCompute probe: {label} | exit={result.returncode}", flush=True)
        print((result.stdout + "\\n" + result.stderr)[-2400:], flush=True)
    except subprocess.TimeoutExpired:
        print(f"\\nCompute probe: {label} | timeout=180s", flush=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="Only locate DLL files")
    parser.add_argument("--compute", action="store_true", help="Run small math operations in isolated child processes")
    args = parser.parse_args()
    print("Sybil OpenMP diagnostics (read-only)", flush=True)
    print("Python:", sys.executable, flush=True)
    print("Environment:", sys.prefix, flush=True)
    print("KMP_DUPLICATE_LIB_OK:", os.environ.get("KMP_DUPLICATE_LIB_OK", "<unset>"), flush=True)
    print("OpenMP libraries within this environment:", flush=True)
    items = candidates()
    for item in items:
        digest = hashlib.sha256(item.read_bytes()).hexdigest()[:16]
        print(f"   {item} | bytes={item.stat().st_size} | sha256_prefix={digest}", flush=True)
    if not items:
        print("  No candidates found in common paths", flush=True)
    if args.quick:
        return
    tests = [
        ("torch",),
        ("numpy",),
        ("cv2",),
        ("torch", "numpy", "cv2"),
        ("numpy", "cv2", "torch"),
        ("sybil",),
        ("sybil", "numpy", "torch"),
    ]
    for test in tests:
        code, result = probe(test)
        print("\nProbe:", " -> ".join(test), "exit=", code, flush=True)
        print(result, flush=True)
    if args.compute:
        programs = [
            ("NumPy BLAS", """
import numpy as np
print("NumPy", np.__version__, flush=True)
x = np.ones((512, 512), dtype=np.float32)
print("dot =", float((x @ x)[0, 0]), flush=True)
"""),
            ("PyTorch CPU", """
import torch
torch.set_num_threads(2)
x = torch.ones((512, 512))
print("torch CPU =", float((x @ x)[0, 0]), flush=True)
"""),
            ("PyTorch then NumPy math", """
import torch
import numpy as np
torch.set_num_threads(2)
x = torch.ones((512, 512))
print("torch =", float((x @ x)[0, 0]), flush=True)
y = np.ones((512, 512), dtype=np.float32)
print("numpy =", float((y @ y)[0, 0]), flush=True)
"""),
            ("NumPy then PyTorch math", """
import numpy as np
import torch
y = np.ones((512, 512), dtype=np.float32)
print("numpy =", float((y @ y)[0, 0]), flush=True)
torch.set_num_threads(2)
x = torch.ones((512, 512))
print("torch =", float((x @ x)[0, 0]), flush=True)
"""),
            ("Sybil import then NumPy/PyTorch math", """
from sybil import Serie, Sybil
import numpy as np
import torch
x = np.ones((512, 512), dtype=np.float32)
print("numpy =", float((x @ x)[0, 0]), flush=True)
torch.set_num_threads(2)
y = torch.ones((512, 512))
print("torch =", float((y @ y)[0, 0]), flush=True)
"""),
        ]
        for label, program in programs:
            compute_probe(label, program)
    print("\nDo not delete DLLs or enable KMP_DUPLICATE_LIB_OK.", flush=True)

if __name__ == "__main__":
    main()
