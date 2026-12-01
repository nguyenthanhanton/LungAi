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

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="Only locate DLL files")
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
    print("\nDo not delete DLLs or enable KMP_DUPLICATE_LIB_OK.", flush=True)

if __name__ == "__main__":
    main()
