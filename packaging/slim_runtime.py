"""Slim WhisperTrad runtime bootstrap (stdlib only).

Thin launcher-facing facade over :mod:`runtime_deps`. First-run bootstrap
installs only the lightweight ``core`` profile (schema 2) into ``runtime/``;
per-engine profiles (Whisper / SenseVoice / convert) are installed later from
the onboarding flow. The launcher imports this module before PySide6 so a
ready runtime starts the app without loading any GUI framework.
"""
import os
import shutil
import sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import runtime_deps  # noqa: E402

SCHEMA_VERSION = runtime_deps.SCHEMA_VERSION
CREATE_NO_WINDOW = runtime_deps.CREATE_NO_WINDOW

runtime_paths = runtime_deps.runtime_paths
uv_env = runtime_deps.uv_env
launch_app = runtime_deps.launch_app


def requirements_sha256(req_file):
    """SHA-256 hex digest of the requirements file bytes."""
    return runtime_deps.profile_sha256(req_file)


def is_runtime_ready(paths):
    """True only when the venv exists and the ``core`` profile is ready.

    Old ``schema: 1`` markers, stale SHA-256 fingerprints, missing venv
    interpreters and corrupt JSON all collapse to False.
    """
    return runtime_deps.is_profile_ready(paths, "core")


def disk_space_check(exe_dir, min_gb=2.0):
    """Return ``(enough, free_gb)`` using the nearest existing parent folder."""
    path = os.path.abspath(exe_dir)
    while not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            return (False, 0.0)
        path = parent
    try:
        usage = shutil.disk_usage(path)
    except Exception:
        return (False, 0.0)
    free_gb = usage.free / (1024.0 ** 3)
    return (free_gb >= min_gb, free_gb)


def build_core_steps(paths):
    """The four ordered core-only ``(label, command)`` install steps."""
    return [
        (
            "下載 Python %s 執行環境…" % runtime_deps.PYTHON_VERSION,
            [paths.uv_exe, "python", "install",
             runtime_deps.PYTHON_VERSION],
        ),
        (
            "建立本地獨立環境…",
            [paths.uv_exe, "venv", paths.venv_dir, "--python",
             runtime_deps.PYTHON_VERSION,
             "--clear"],
        ),
        (
            "安裝 %s…" % runtime_deps.PROFILE_LABELS["core"],
            [paths.uv_exe, "pip", "install", "--python", paths.venv_python,
             "-r", runtime_deps.profile_file(paths, "core")],
        ),
        (
            "驗證 %s…" % runtime_deps.PROFILE_LABELS["core"],
            [paths.venv_python, "-c",
             runtime_deps.PROFILE_VERIFY_CODE["core"]],
        ),
    ]


def install_runtime(paths, on_stage=None, on_log=None, cancel_event=None,
                    popen=None):
    """Install the core-only runtime and write the schema-2 marker on success."""
    return runtime_deps.install_profiles(
        paths,
        ("core",),
        ensure_venv=True,
        on_stage=on_stage,
        on_log=on_log,
        cancel_event=cancel_event,
        popen=popen,
    )
