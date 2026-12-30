"""Slim WhisperTrad runtime profile dependencies (stdlib only).

單一深模組：管理 7 個 runtime profile 嘅鎖定 requirements、按引擎／GPU 狀態
判斷需要邊啲 profile、以內置 ``uv.exe`` 安裝並驗證，成功先原子更新
``runtime/runtime-ready.json``（schema 2）。非 Slim 環境完全 no-op。
"""
import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from types import SimpleNamespace

SCHEMA_VERSION = 2
PYTHON_VERSION = "3.12"
PROFILES = (
    "core",
    "whisper-cuda",
    "whisper-cpu",
    "funasr-cuda",
    "funasr-cpu",
    "torch-cpu",
    "convert",
)
PYTORCH_CU128_INDEX = "https://download.pytorch.org/whl/cu128"
PYTORCH_CPU_INDEX = "https://download.pytorch.org/whl/cpu"

PROFILE_INDEX_ARGS = {
    "core": [],
    "whisper-cuda": [],
    "whisper-cpu": [],
    "funasr-cuda": [
        "--extra-index-url", PYTORCH_CU128_INDEX,
        "--index-strategy", "unsafe-best-match",
    ],
    "funasr-cpu": [
        "--extra-index-url", PYTORCH_CPU_INDEX,
        "--index-strategy", "unsafe-best-match",
    ],
    "torch-cpu": [
        "--extra-index-url", PYTORCH_CPU_INDEX,
        "--index-strategy", "unsafe-best-match",
    ],
    "convert": [],
}

PROFILE_VERIFY_CODE = {
    "core": (
        "import PySide6, qfluentwidgets, pystray, sounddevice, numpy, "
        "opencc, huggingface_hub"
    ),
    "whisper-cuda": "import faster_whisper, ctranslate2",
    "whisper-cpu": "import faster_whisper, ctranslate2",
    "funasr-cuda": (
        "import torch, torchaudio, funasr; "
        "assert torch.__version__.startswith('2.11'), torch.__version__; "
        "assert '+cu128' in torch.__version__, torch.__version__"
    ),
    "funasr-cpu": (
        "import torch, torchaudio, funasr; "
        "assert torch.__version__.startswith('2.11'), torch.__version__"
    ),
    "torch-cpu": (
        "import torch; "
        "assert torch.__version__.startswith('2.11'), torch.__version__"
    ),
    "convert": "import torch, transformers, tokenizers, safetensors",
}

PROFILE_LABELS = {
    "core": "輕量核心環境",
    "whisper-cuda": "Whisper GPU 引擎",
    "whisper-cpu": "Whisper CPU 引擎",
    "funasr-cuda": "SenseVoice GPU 引擎",
    "funasr-cpu": "SenseVoice CPU 引擎",
    "torch-cpu": "模型轉換用 PyTorch (CPU)",
    "convert": "模型轉換組件",
}

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

_CANCEL_MESSAGE = "已取消安裝"

# 延遲匯入 gpu_info；保留模組屬性方便測試注入。
gpu_info = None


def runtime_paths(exe_dir):
    """Resolve every runtime path anchored at the launcher's folder."""
    exe_dir = os.path.abspath(exe_dir)
    runtime_dir = os.path.join(exe_dir, "runtime")
    venv_dir = os.path.join(runtime_dir, "venv")
    return SimpleNamespace(
        exe_dir=exe_dir,
        uv_exe=os.path.join(exe_dir, "uv.exe"),
        app_dir=os.path.join(exe_dir, "app"),
        req_dir=os.path.join(exe_dir, "requirements"),
        settings_file=os.path.join(exe_dir, "settings.json"),
        runtime_dir=runtime_dir,
        python_dir=os.path.join(runtime_dir, "python"),
        venv_dir=venv_dir,
        venv_python=os.path.join(venv_dir, "Scripts", "python.exe"),
        venv_pythonw=os.path.join(venv_dir, "Scripts", "pythonw.exe"),
        cache_dir=os.path.join(runtime_dir, "cache"),
        marker_file=os.path.join(runtime_dir, "runtime-ready.json"),
        log_file=os.path.join(runtime_dir, "bootstrap.log"),
    )


def profile_file(paths, profile):
    """Return the locked requirements path for ``profile``."""
    if profile not in PROFILES:
        raise ValueError("未知 profile：%s" % (profile,))
    return os.path.join(paths.req_dir, "requirements-%s.txt" % profile)


def profile_sha256(path):
    """SHA-256 hex digest of the profile requirements file bytes."""
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def is_slim_managed(exe_dir=None):
    """True when the folder is a Slim bundle with uv.exe and core lockfile."""
    if exe_dir is None:
        exe_dir = os.environ.get("WHISPERTRAD_USER_ROOT", "").strip()
        if not exe_dir:
            return False
    try:
        paths = runtime_paths(exe_dir)
        return (os.path.isfile(paths.uv_exe)
                and os.path.isfile(profile_file(paths, "core")))
    except Exception:
        return False


def required_profiles(engine, convert=False, cuda_available=True,
                      has_torch=False):
    """Return the ordered profile tuple needed for an engine."""
    if engine == "whisper":
        profile = "whisper-cuda" if cuda_available else "whisper-cpu"
        if convert:
            if has_torch:
                return (profile, "convert")
            return (profile, "torch-cpu", "convert")
        return (profile,)
    if engine == "funasr":
        return ("funasr-cuda" if cuda_available else "funasr-cpu",)
    raise ValueError("未知引擎：%s" % (engine,))


def detect_cuda_available(probe=None):
    """Detect an NVIDIA GPU via ``gpu_info.probe()`` without needing torch.

    Every probe failure or malformed snapshot collapses to ``False``.
    """
    if probe is None:
        module = gpu_info
        if module is None:
            try:
                import gpu_info as module
            except Exception:
                return False
        probe = module.probe
    try:
        snap = probe()
        return bool(snap.get("ok") and snap.get("total_mib"))
    except Exception:
        return False


def read_marker(paths):
    """Read the schema-2 ready marker, or ``None`` when missing/invalid."""
    try:
        with open(paths.marker_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("schema") != SCHEMA_VERSION:
        return None
    if not isinstance(data.get("profiles"), dict):
        return None
    return data


def write_marker(paths, profiles_map):
    """Atomically write ``runtime/runtime-ready.json`` (schema 2)."""
    os.makedirs(paths.runtime_dir, exist_ok=True)
    data = {
        "schema": SCHEMA_VERSION,
        "python": PYTHON_VERSION,
        "profiles": dict(profiles_map),
    }
    fd, tmp_path = tempfile.mkstemp(
        prefix=".runtime-ready-", suffix=".tmp", dir=paths.runtime_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, paths.marker_file)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return data


def is_profile_ready(paths, profile):
    """True only when venv exists, marker is schema 2, Python matches
    and SHA matches."""
    if profile not in PROFILES:
        raise ValueError("未知 profile：%s" % (profile,))
    try:
        if not os.path.isfile(paths.venv_python):
            return False
        if not os.path.isfile(paths.venv_pythonw):
            return False
        marker = read_marker(paths)
        if marker is None:
            return False
        if marker.get("python") != PYTHON_VERSION:
            return False
        profiles = marker.get("profiles")
        if not isinstance(profiles, dict):
            return False
        expected = profile_sha256(profile_file(paths, profile))
        return profiles.get(profile) == expected
    except Exception:
        return False


def missing_profiles(paths, profiles):
    """Return not-ready profiles as a deduplicated tuple, preserving order."""
    missing = []
    seen = set()
    for profile in profiles:
        if profile in seen:
            continue
        seen.add(profile)
        if not is_profile_ready(paths, profile):
            missing.append(profile)
    return tuple(missing)


def uv_env(paths, base_env=None):
    """Environment for uv with all caches/interpreters locked under runtime/."""
    env = dict(os.environ if base_env is None else base_env)
    env["UV_PYTHON_INSTALL_DIR"] = paths.python_dir
    env["UV_CACHE_DIR"] = paths.cache_dir
    env["PYTHONUTF8"] = "1"
    env["UV_NO_PROGRESS"] = "1"
    return env


def _is_cancelled(cancel_event):
    return cancel_event is not None and cancel_event.is_set()


def _timestamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _write_log(log_f, text):
    log_f.write("[%s] %s\n" % (_timestamp(), text))
    log_f.flush()


def _terminate_process(proc):
    """Terminate a child process, escalating to kill after 3 seconds."""
    try:
        proc.terminate()
    except Exception:
        pass
    try:
        proc.wait(timeout=3)
        return
    except subprocess.TimeoutExpired:
        pass
    except TypeError:
        # Test doubles may expose wait() without a timeout parameter.
        try:
            proc.wait()
        except Exception:
            pass
        return
    except Exception:
        return
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=3)
    except Exception:
        pass


def _returncode(proc):
    rc = proc.wait()
    if rc is None:
        rc = getattr(proc, "returncode", 0)
    if rc is None:
        rc = 0
    return rc


def _stream_output(proc, cancel_event, on_line):
    """Pump process stdout lines, checking cancel_event while polling."""
    lines = queue.Queue()

    def reader():
        try:
            for raw in proc.stdout:
                lines.put(("line", raw))
        except Exception as exc:  # pragma: no cover - defensive
            lines.put(("error", exc))
        finally:
            lines.put(("eof", None))

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    while True:
        if _is_cancelled(cancel_event):
            return False
        try:
            kind, payload = lines.get(timeout=0.1)
        except queue.Empty:
            continue
        if kind == "eof":
            return True
        if kind == "error":
            raise payload
        line = str(payload).rstrip("\r\n")
        on_line(line)


def _record_profile_ready(paths, profile, log_f):
    """Merge one verified profile SHA into the schema-2 marker atomically."""
    marker = read_marker(paths)
    profiles = {}
    if marker is not None and isinstance(marker.get("profiles"), dict):
        profiles = dict(marker["profiles"])
    profiles[profile] = profile_sha256(profile_file(paths, profile))
    write_marker(paths, profiles)
    _write_log(log_f, "已驗證並記錄 profile：%s" % profile)


def install_profiles(paths, profiles, ensure_venv=False, on_stage=None,
                     on_log=None, cancel_event=None, popen=None):
    """Install and verify the given profiles in order.

    Each profile's marker entry is written atomically right after its verify
    command exits 0. Cancellation or a non-zero exit raises ``RuntimeError``
    and never records the unfinished/failed profile.
    """
    profile_list = []
    seen = set()
    for profile in profiles:
        if profile not in PROFILES:
            raise ValueError("未知 profile：%s" % (profile,))
        if profile not in seen:
            seen.add(profile)
            profile_list.append(profile)

    use_real_popen = popen is None
    if popen is None:
        popen = subprocess.Popen

    actions = []
    if ensure_venv:
        actions.append((
            "venv", None, "下載 Python %s 執行環境…" % PYTHON_VERSION,
            [paths.uv_exe, "python", "install", PYTHON_VERSION],
        ))
        actions.append((
            "venv", None, "建立本地獨立環境…",
            [paths.uv_exe, "venv", paths.venv_dir, "--python",
             PYTHON_VERSION,
             "--clear"],
        ))
    for profile in profile_list:
        actions.append((
            "install", profile,
            "安裝 %s…" % PROFILE_LABELS[profile],
            [paths.uv_exe, "pip", "install", "--python", paths.venv_python,
             "-r", profile_file(paths, profile)]
            + list(PROFILE_INDEX_ARGS[profile]),
        ))
        actions.append((
            "verify", profile,
            "驗證 %s…" % PROFILE_LABELS[profile],
            [paths.venv_python, "-c", PROFILE_VERIFY_CODE[profile]],
        ))

    env = uv_env(paths)
    os.makedirs(paths.runtime_dir, exist_ok=True)
    os.makedirs(paths.python_dir, exist_ok=True)
    os.makedirs(paths.cache_dir, exist_ok=True)

    with open(paths.log_file, "a", encoding="utf-8", errors="replace") as log_f:
        try:
            if use_real_popen and not os.path.isfile(paths.uv_exe):
                message = "找不到 uv.exe：%s" % paths.uv_exe
                _write_log(log_f, message)
                raise RuntimeError(message)
            _write_log(log_f, "=== 開始安裝 profiles：%s ===" % (
                ", ".join(profile_list) or "（無）"))
            total = len(actions)
            for idx, (kind, profile, label, cmd) in enumerate(actions, 1):
                if _is_cancelled(cancel_event):
                    _write_log(log_f, _CANCEL_MESSAGE)
                    raise RuntimeError(_CANCEL_MESSAGE)
                if on_stage is not None:
                    on_stage(idx, total, label)
                if _is_cancelled(cancel_event):
                    _write_log(log_f, _CANCEL_MESSAGE)
                    raise RuntimeError(_CANCEL_MESSAGE)
                _write_log(log_f, "=== 步驟 %d/%d：%s ===" % (
                    idx, total, label))
                proc = popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=CREATE_NO_WINDOW,
                    env=env,
                )

                def on_line(line):
                    _write_log(log_f, line)
                    if on_log is not None:
                        on_log(line)

                completed = _stream_output(proc, cancel_event, on_line)
                if not completed:
                    _terminate_process(proc)
                    _write_log(log_f, _CANCEL_MESSAGE)
                    raise RuntimeError(_CANCEL_MESSAGE)

                rc = _returncode(proc)
                if rc != 0:
                    message = "步驟失敗（%s，exit=%d）" % (label, int(rc))
                    _write_log(log_f, message)
                    raise RuntimeError(message)
                if kind == "verify":
                    if _is_cancelled(cancel_event):
                        _write_log(log_f, _CANCEL_MESSAGE)
                        raise RuntimeError(_CANCEL_MESSAGE)
                    _record_profile_ready(paths, profile, log_f)
            _write_log(log_f, "全部 profile 安裝完成")
        except Exception as exc:
            try:
                _write_log(log_f, "安裝中止：%s" % exc)
            except Exception:
                pass
            raise


def ensure_engine_deps(spec, user_root=None, cuda_available=None,
                       on_stage=None, on_log=None, cancel_event=None,
                       popen=None):
    """Ensure the engine profiles required by ``spec`` are installed.

    Non-Slim environments are a no-op returning ``[]``. Otherwise returns the
    list of profiles that were missing and installed by this call.
    """
    if not is_slim_managed(user_root):
        return []
    root = user_root
    if root is None:
        root = os.environ.get("WHISPERTRAD_USER_ROOT", "").strip()
    paths = runtime_paths(root)
    engine = spec.get("engine")
    if engine not in ("whisper", "funasr"):
        raise ValueError("未知引擎：%s" % (engine,))
    if cuda_available is None:
        cuda_available = detect_cuda_available()
    has_torch = (
        is_profile_ready(paths, "funasr-cuda")
        or is_profile_ready(paths, "funasr-cpu")
        or is_profile_ready(paths, "torch-cpu")
    )
    needed = required_profiles(
        engine,
        convert=bool(spec.get("convert")),
        cuda_available=cuda_available,
        has_torch=has_torch,
    )
    missing = missing_profiles(paths, needed)
    if not missing:
        return []
    install_profiles(
        paths,
        missing,
        ensure_venv=False,
        on_stage=on_stage,
        on_log=on_log,
        cancel_event=cancel_event,
        popen=popen,
    )
    return list(missing)


def launch_app(paths, popen=None, launcher_exe=None):
    """Spawn ``app/whispertrad.py`` with the venv pythonw in the background."""
    if popen is None:
        popen = subprocess.Popen
    env = dict(os.environ)
    env["WHISPERTRAD_USER_ROOT"] = os.path.abspath(paths.exe_dir)
    if launcher_exe is None:
        if getattr(sys, "frozen", False):
            launcher_exe = sys.executable
        else:
            launcher_exe = os.path.join(paths.exe_dir, "WhisperTrad.exe")
    env["WHISPERTRAD_LAUNCHER_EXE"] = os.path.abspath(launcher_exe)
    env["PYTHONUTF8"] = "1"

    cmd = [
        paths.venv_pythonw,
        os.path.join(paths.app_dir, "whispertrad.py"),
    ]
    creationflags = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    return popen(
        cmd,
        cwd=paths.exe_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=creationflags,
    )
