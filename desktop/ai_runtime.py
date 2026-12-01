"""Conda environment discovery and persistent, local AI run diagnostics.

Never log DICOM pixel data, credentials, or patient names. Log paths can still
contain identifying information; share only after reviewing/redacting them.
"""
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from desktop import db

def possible_python_paths(env_name, *, current_prefix=None, environ=None):
    """Enumerate Windows Conda env Python interpreters without relying on PATH."""
    env = environ if environ is not None else os.environ
    prefix = Path(current_prefix or sys.prefix)
    bases = [prefix.parent, prefix.parent / "envs"]
    for key in ("CONDA_ENVS_PATH",):
        if env.get(key):
            bases.extend(Path(p) for p in env[key].split(os.pathsep) if p)
    conda_prefix = env.get("CONDA_PREFIX")
    if conda_prefix:
        p = Path(conda_prefix)
        bases.extend([p.parent, p.parent / "envs"])
    conda_exe = env.get("CONDA_EXE")
    if conda_exe:
        exe = Path(conda_exe)
        bases.append(exe.parent.parent / "envs")
    seen = set()
    for base in bases:
        candidate = base / env_name / ("python.exe" if os.name == "nt" else "bin/python")
        text = str(candidate)
        if text.lower() not in seen:
            seen.add(text.lower())
            yield candidate

def resolve_python(env_name):
    for candidate in possible_python_paths(env_name):
        if candidate.is_file():
            return candidate.resolve()
    checked = "\n".join("  " + str(path) for path in possible_python_paths(env_name))
    raise FileNotFoundError(
        f"Không tìm thấy Python của môi trường {env_name}. "
        f"Tạo bằng: conda env create -f environments/{env_name.removeprefix('lungai-')}.yml\n"
        f"Đã kiểm tra:\n{checked}\n"
        "Trong Anaconda Prompt chạy: conda env list"
    )

def logs_directory():
    folder = db.database_path().parent / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder

def log_path(run_id):
    return logs_directory() / f"ai_run_{int(run_id)}.log"

def append_log(run_id, message, *, stream="INFO"):
    """Append UTF-8 text; full logs remain on the user's local machine."""
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    with log_path(run_id).open("a", encoding="utf-8") as f:
        for line in str(message).splitlines() or [""]:
            f.write(f"[{stamp}] [{stream}] {line}\n")

def diagnostic_summary():
    return "\n".join([
        "LungAI AI runtime diagnostic",
        f"Current Python: {sys.executable}",
        f"Conda app prefix: {sys.prefix}",
        f"CONDA_PREFIX: {os.environ.get('CONDA_PREFIX', '<not set>')}",
        f"CONDA_EXE: {os.environ.get('CONDA_EXE', '<not set>')}",
        f"PATH conda: {shutil.which('conda') or '<not found>'}",
        *[
            f"{name}: " +
            (str(resolve_python(name)) if any(
                p.is_file() for p in possible_python_paths(name)
            ) else "NOT FOUND")
            for name in ("lungai-redcnn", "lungai-sybil", "lungai-detector")
        ],
    ])
