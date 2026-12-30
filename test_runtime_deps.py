"""Tests for runtime_deps.py and the locked runtime requirement profiles.

Everything is mocked: no network, no real uv, no subprocess execution.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import runtime_deps  # noqa: E402


def _read_profile_pins(profile):
    path = os.path.join(_HERE, "packaging",
                        "requirements-%s.txt" % profile)
    with open(path, "rb") as f:
        raw = f.read()
    pins = {}
    for line in raw.decode("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, version = line.split("==", 1)
        pins[name.strip().lower()] = version.strip()
    return pins, raw


def _write_profile_files(paths, profiles=None):
    os.makedirs(paths.req_dir, exist_ok=True)
    for profile in (runtime_deps.PROFILES if profiles is None else profiles):
        path = runtime_deps.profile_file(paths, profile)
        with open(path, "wb") as f:
            f.write(("runtime_deps.test.%s==1.0\n" % profile).encode("utf-8"))


def _create_fake_venv(paths):
    os.makedirs(os.path.dirname(paths.venv_python), exist_ok=True)
    with open(paths.venv_python, "wb") as f:
        f.write(b"python")
    with open(paths.venv_pythonw, "wb") as f:
        f.write(b"pythonw")


def _make_slim_bundle(exe_dir, with_uv=True, with_core=True,
                      profiles=None):
    paths = runtime_deps.runtime_paths(exe_dir)
    os.makedirs(paths.req_dir, exist_ok=True)
    if with_uv:
        with open(paths.uv_exe, "wb") as f:
            f.write(b"fake uv")
    if with_core:
        _write_profile_files(paths, profiles)
    _create_fake_venv(paths)
    return paths


class FakeProcess:
    def __init__(self, lines, returncode=0, terminate_times_out=False):
        self.stdout = list(lines)
        self.returncode = returncode
        self.terminated = False
        self.killed = False
        self.wait_timeouts = []
        self.terminate_times_out = terminate_times_out

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        self.wait_timeouts.append(timeout)
        if self.killed:
            return -9
        if self.terminated:
            if self.terminate_times_out:
                raise subprocess.TimeoutExpired(cmd="fake", timeout=timeout)
            return -1
        return self.returncode


class FakePopen:
    def __init__(self, rcs=None, lines=None, default_lines=("ok\n",),
                 terminate_times_out=False, on_call=None):
        self.rcs = list(rcs) if rcs is not None else []
        self.lines_list = list(lines) if lines is not None else []
        self.default_lines = list(default_lines)
        self.calls = []
        self.procs = []
        self.terminate_times_out = terminate_times_out
        self.on_call = on_call

    def __call__(self, cmd, **kwargs):
        idx = len(self.calls)
        if self.on_call is not None:
            self.on_call(idx, list(cmd), kwargs)
        self.calls.append((list(cmd), kwargs))
        rc = self.rcs[idx] if idx < len(self.rcs) else 0
        lines = (self.lines_list[idx]
                 if idx < len(self.lines_list) else self.default_lines)
        proc = FakeProcess(lines, rc, self.terminate_times_out)
        self.procs.append(proc)
        return proc


class RequirementsFilesTest(unittest.TestCase):
    def test_all_profiles_exist_utf8_no_bom_with_header(self):
        for profile in runtime_deps.PROFILES:
            path = os.path.join(_HERE, "packaging",
                                "requirements-%s.txt" % profile)
            self.assertTrue(os.path.isfile(path), path)
            with open(path, "rb") as f:
                raw = f.read()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), profile)
            text = raw.decode("utf-8")
            lines = text.splitlines()
            self.assertTrue(lines[0].startswith("# WhisperTrad"),
                            profile)
            pins, _ = _read_profile_pins(profile)
            self.assertTrue(pins, profile)

    def test_old_runtime_requirements_removed(self):
        self.assertFalse(os.path.exists(
            os.path.join(_HERE, "packaging",
                         "runtime-requirements.txt")))

    def test_core_pins_and_forbidden_boundaries(self):
        pins, _ = _read_profile_pins("core")
        expected = {
            "pyside6": "6.12.1",
            "pyside6-fluent-widgets": "1.11.3",
            "pystray": "0.19.5",
            "pillow": "13.0.0",
            "filelock": "4.7.0",
            "sounddevice": "0.5.6",
            "numpy": "2.5.5",
            "opencc": "1.4.2",
            "huggingface-hub": "2.9.0",
            "tqdm": "4.70.2",
            "pyyaml": "6.0.5",
            "pywin32": "312",
        }
        for name, version in expected.items():
            self.assertEqual(pins.get(name), version, name)
        self.assertGreaterEqual(
            tuple(int(part) for part in pins["pillow"].split(".")),
            (13, 0, 0))
        self.assertGreaterEqual(
            tuple(int(part) for part in pins["filelock"].split(".")),
            (4, 3, 0))
        for name in pins:
            self.assertFalse(name == "torch" or name.startswith("torch"),
                             "core 不應含 torch：%s" % name)
            self.assertFalse(name.startswith("nvidia-"),
                             "core 不應含 nvidia：%s" % name)
            for forbidden in ("funasr", "faster-whisper", "ctranslate2",
                              "transformers"):
                self.assertNotEqual(name, forbidden,
                                    "core 不應含 %s" % forbidden)

    def test_whisper_cuda_pins_and_no_heavy_frameworks(self):
        pins, _ = _read_profile_pins("whisper-cuda")
        expected = {
            "faster-whisper": "1.2.1",
            "ctranslate2": "4.9.5",
            "nvidia-cublas-cu12": "12.9.2.10",
            "nvidia-cudnn-cu12": "9.29.0.40",
            "nvidia-cuda-nvrtc-cu12": "12.9.86",
        }
        for name, version in expected.items():
            self.assertEqual(pins.get(name), version, name)
        for name in pins:
            self.assertFalse(name.startswith("torch"),
                             "whisper-cuda 不應含 torch：%s" % name)
            for forbidden in ("funasr", "transformers"):
                self.assertNotEqual(name, forbidden,
                                    "whisper-cuda 不應含 %s" % forbidden)

    def test_whisper_cpu_pins_and_no_cuda_or_torch(self):
        pins, _ = _read_profile_pins("whisper-cpu")
        self.assertEqual(pins.get("faster-whisper"), "1.2.1")
        self.assertEqual(pins.get("ctranslate2"), "4.9.5")
        for name in pins:
            self.assertFalse(name.startswith("nvidia-"),
                             "whisper-cpu 不應含 nvidia：%s" % name)
            self.assertFalse(name.startswith("torch"),
                             "whisper-cpu 不應含 torch：%s" % name)
            self.assertNotEqual(name, "funasr")

    def test_funasr_cuda_pins_and_no_ct2_nvidia_locks(self):
        pins, raw = _read_profile_pins("funasr-cuda")
        self.assertEqual(pins.get("torch"), "2.11.0+cu128")
        self.assertEqual(pins.get("torchaudio"), "2.11.0+cu128")
        self.assertEqual(pins.get("funasr"), "1.4.1")
        self.assertEqual(pins.get("transformers"), "5.27.1")
        self.assertIn(b"+cu128", raw)
        self.assertNotIn(b"cu121", raw)
        for forbidden in ("nvidia-cublas-cu12", "nvidia-cudnn-cu12",
                          "nvidia-cuda-nvrtc-cu12", "ctranslate2",
                          "faster-whisper"):
            self.assertNotIn(forbidden, pins)

    def test_funasr_cpu_pins_and_no_cuda_or_ct2(self):
        pins, raw = _read_profile_pins("funasr-cpu")
        self.assertEqual(pins.get("torch"), "2.11.0+cpu")
        self.assertEqual(pins.get("torchaudio"), "2.11.0+cpu")
        self.assertEqual(pins.get("funasr"), "1.4.1")
        self.assertEqual(pins.get("transformers"), "5.27.1")
        self.assertIn(b"+cpu", raw)
        self.assertNotIn(b"cu128", raw)
        self.assertNotIn(b"cu121", raw)
        for name in pins:
            self.assertFalse(name.startswith("nvidia-"),
                             "funasr-cpu 不應含 nvidia：%s" % name)
            self.assertNotIn(name, ("ctranslate2", "faster-whisper"))

    def test_torch_cpu_pins_and_forbidden_boundaries(self):
        pins, raw = _read_profile_pins("torch-cpu")
        self.assertEqual(pins.get("torch"), "2.11.0+cpu")
        self.assertIn(b"+cpu", raw)
        for forbidden in (b"cu128", b"cu121", b"nvidia-", b"funasr",
                          b"ctranslate2", b"faster-whisper"):
            self.assertNotIn(forbidden, raw)
        for name in pins:
            self.assertFalse(name.startswith("nvidia-"),
                             "torch-cpu 不應含 nvidia：%s" % name)
            self.assertNotIn(name, ("funasr", "ctranslate2",
                                    "faster-whisper", "torchaudio"))

    def test_convert_pins_and_no_torch_or_nvidia(self):
        pins, _ = _read_profile_pins("convert")
        self.assertEqual(pins.get("transformers"), "5.27.1")
        self.assertEqual(pins.get("tokenizers"), "0.23.3")
        self.assertEqual(pins.get("safetensors"), "0.8.0")
        for name in pins:
            self.assertFalse(name.startswith("torch"),
                             "convert 不應含 torch：%s" % name)
            self.assertFalse(name.startswith("nvidia-"),
                             "convert 不應含 nvidia：%s" % name)
            self.assertNotEqual(name, "ctranslate2")

    def test_optional_profiles_match_core_pins(self):
        core_pins, _ = _read_profile_pins("core")
        for profile in runtime_deps.PROFILES:
            if profile == "core":
                continue
            pins, _ = _read_profile_pins(profile)
            for name, version in pins.items():
                if name in core_pins:
                    self.assertEqual(
                        version, core_pins[name],
                        "%s 嘅 %s 版本同 core 唔一致" % (profile, name))


class ConstantsTest(unittest.TestCase):
    def test_profiles_and_indexes(self):
        self.assertEqual(runtime_deps.SCHEMA_VERSION, 2)
        self.assertEqual(runtime_deps.PYTHON_VERSION, "3.12")
        self.assertEqual(runtime_deps.PROFILES, (
            "core", "whisper-cuda", "whisper-cpu",
            "funasr-cuda", "funasr-cpu", "torch-cpu", "convert",
        ))
        self.assertEqual(runtime_deps.PYTORCH_CU128_INDEX,
                         "https://download.pytorch.org/whl/cu128")
        self.assertEqual(runtime_deps.PYTORCH_CPU_INDEX,
                         "https://download.pytorch.org/whl/cpu")

    def test_profile_maps_cover_all_profiles(self):
        for profile in runtime_deps.PROFILES:
            self.assertIn(profile, runtime_deps.PROFILE_INDEX_ARGS)
            self.assertIsInstance(runtime_deps.PROFILE_INDEX_ARGS[profile],
                                  list)
            self.assertIn(profile, runtime_deps.PROFILE_VERIFY_CODE)
            self.assertIn(profile, runtime_deps.PROFILE_LABELS)
            self.assertTrue(runtime_deps.PROFILE_LABELS[profile])
        self.assertEqual(runtime_deps.PROFILE_INDEX_ARGS["funasr-cuda"], [
            "--extra-index-url", runtime_deps.PYTORCH_CU128_INDEX,
            "--index-strategy", "unsafe-best-match",
        ])
        self.assertEqual(runtime_deps.PROFILE_INDEX_ARGS["funasr-cpu"], [
            "--extra-index-url", runtime_deps.PYTORCH_CPU_INDEX,
            "--index-strategy", "unsafe-best-match",
        ])
        self.assertEqual(runtime_deps.PROFILE_INDEX_ARGS["torch-cpu"], [
            "--extra-index-url", runtime_deps.PYTORCH_CPU_INDEX,
            "--index-strategy", "unsafe-best-match",
        ])
        for profile in ("core", "whisper-cuda", "whisper-cpu", "convert"):
            self.assertEqual(
                runtime_deps.PROFILE_INDEX_ARGS[profile], [])

    def test_verify_code_strings(self):
        self.assertEqual(
            runtime_deps.PROFILE_VERIFY_CODE["core"],
            "import PySide6, qfluentwidgets, pystray, sounddevice, numpy, "
            "opencc, huggingface_hub")
        self.assertEqual(
            runtime_deps.PROFILE_VERIFY_CODE["whisper-cuda"],
            "import faster_whisper, ctranslate2")
        self.assertEqual(
            runtime_deps.PROFILE_VERIFY_CODE["whisper-cpu"],
            "import faster_whisper, ctranslate2")
        self.assertEqual(
            runtime_deps.PROFILE_VERIFY_CODE["funasr-cuda"],
            "import torch, torchaudio, funasr; "
            "assert torch.__version__.startswith('2.11'), torch.__version__; "
            "assert '+cu128' in torch.__version__, torch.__version__")
        self.assertEqual(
            runtime_deps.PROFILE_VERIFY_CODE["funasr-cpu"],
            "import torch, torchaudio, funasr; "
            "assert torch.__version__.startswith('2.11'), torch.__version__")
        self.assertEqual(
            runtime_deps.PROFILE_VERIFY_CODE["torch-cpu"],
            "import torch; "
            "assert torch.__version__.startswith('2.11'), torch.__version__")
        self.assertEqual(
            runtime_deps.PROFILE_VERIFY_CODE["convert"],
            "import torch, transformers, tokenizers, safetensors")
        self.assertIn("torch", runtime_deps.PROFILE_VERIFY_CODE["convert"])

    def test_profile_labels(self):
        self.assertEqual(runtime_deps.PROFILE_LABELS, {
            "core": "輕量核心環境",
            "whisper-cuda": "Whisper GPU 引擎",
            "whisper-cpu": "Whisper CPU 引擎",
            "funasr-cuda": "SenseVoice GPU 引擎",
            "funasr-cpu": "SenseVoice CPU 引擎",
            "torch-cpu": "模型轉換用 PyTorch (CPU)",
            "convert": "模型轉換組件",
        })


class RuntimePathsTest(unittest.TestCase):
    def test_runtime_paths_layout(self):
        exe_dir = os.path.join(tempfile.gettempdir(), "wt-bundle")
        paths = runtime_deps.runtime_paths(exe_dir)
        self.assertIsInstance(paths, SimpleNamespace)
        self.assertEqual(paths.exe_dir, os.path.abspath(exe_dir))
        self.assertEqual(paths.uv_exe, os.path.join(exe_dir, "uv.exe"))
        self.assertEqual(paths.app_dir, os.path.join(exe_dir, "app"))
        self.assertEqual(paths.req_dir,
                         os.path.join(exe_dir, "requirements"))
        self.assertEqual(paths.settings_file,
                         os.path.join(exe_dir, "settings.json"))
        self.assertEqual(paths.runtime_dir,
                         os.path.join(exe_dir, "runtime"))
        self.assertEqual(paths.python_dir,
                         os.path.join(exe_dir, "runtime", "python"))
        self.assertEqual(paths.venv_dir,
                         os.path.join(exe_dir, "runtime", "venv"))
        self.assertEqual(
            paths.venv_python,
            os.path.join(exe_dir, "runtime", "venv", "Scripts",
                         "python.exe"))
        self.assertEqual(
            paths.venv_pythonw,
            os.path.join(exe_dir, "runtime", "venv", "Scripts",
                         "pythonw.exe"))
        self.assertEqual(paths.cache_dir,
                         os.path.join(exe_dir, "runtime", "cache"))
        self.assertEqual(
            paths.marker_file,
            os.path.join(exe_dir, "runtime", "runtime-ready.json"))
        self.assertEqual(paths.log_file,
                         os.path.join(exe_dir, "runtime", "bootstrap.log"))

    def test_profile_file_path_and_unknown_profile(self):
        paths = runtime_deps.runtime_paths(
            os.path.join(tempfile.gettempdir(), "wt-bundle"))
        self.assertEqual(
            runtime_deps.profile_file(paths, "core"),
            os.path.join(paths.req_dir, "requirements-core.txt"))
        self.assertEqual(
            runtime_deps.profile_file(paths, "funasr-cpu"),
            os.path.join(paths.req_dir, "requirements-funasr-cpu.txt"))
        with self.assertRaises(ValueError):
            runtime_deps.profile_file(paths, "bogus")

    def test_profile_sha256_matches_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "requirements-core.txt")
            with open(path, "wb") as f:
                f.write(b"numpy==2.2.6\n")
            self.assertEqual(
                runtime_deps.profile_sha256(path),
                hashlib.sha256(b"numpy==2.2.6\n").hexdigest())


class RequiredProfilesTest(unittest.TestCase):
    def test_whisper_combinations(self):
        self.assertEqual(
            runtime_deps.required_profiles("whisper"),
            ("whisper-cuda",))
        self.assertEqual(
            runtime_deps.required_profiles(
                "whisper", convert=True, cuda_available=True),
            ("whisper-cuda", "torch-cpu", "convert"))
        self.assertEqual(
            runtime_deps.required_profiles(
                "whisper", convert=False, cuda_available=False),
            ("whisper-cpu",))
        self.assertEqual(
            runtime_deps.required_profiles(
                "whisper", convert=True, cuda_available=False),
            ("whisper-cpu", "torch-cpu", "convert"))

    def test_whisper_convert_with_existing_torch_skips_torch_cpu(self):
        for cuda_available, whisper_profile in (
                (True, "whisper-cuda"), (False, "whisper-cpu")):
            needed = runtime_deps.required_profiles(
                "whisper", convert=True, cuda_available=cuda_available,
                has_torch=True)
            self.assertEqual(needed, (whisper_profile, "convert"))
            self.assertNotIn("torch-cpu", needed)

    def test_whisper_without_convert_never_adds_torch_cpu(self):
        for has_torch in (False, True):
            needed = runtime_deps.required_profiles(
                "whisper", convert=False, cuda_available=True,
                has_torch=has_torch)
            self.assertEqual(needed, ("whisper-cuda",))
            self.assertNotIn("torch-cpu", needed)

    def test_funasr_combinations_ignore_convert(self):
        self.assertEqual(
            runtime_deps.required_profiles("funasr"),
            ("funasr-cuda",))
        self.assertEqual(
            runtime_deps.required_profiles(
                "funasr", convert=True, cuda_available=True),
            ("funasr-cuda",))
        self.assertEqual(
            runtime_deps.required_profiles(
                "funasr", convert=False, cuda_available=False),
            ("funasr-cpu",))
        self.assertEqual(
            runtime_deps.required_profiles(
                "funasr", convert=True, cuda_available=False),
            ("funasr-cpu",))
        self.assertEqual(
            runtime_deps.required_profiles(
                "funasr", convert=True, cuda_available=True, has_torch=True),
            ("funasr-cuda",))

    def test_invalid_engine_raises(self):
        for engine in ("", "ctranslate2", "Whisper", None):
            with self.assertRaises(ValueError):
                runtime_deps.required_profiles(engine)


class SlimManagedTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def test_explicit_dir_positive(self):
        paths = _make_slim_bundle(os.path.join(self.tmp, "bundle"))
        self.assertTrue(runtime_deps.is_slim_managed(paths.exe_dir))

    def test_explicit_dir_negative_missing_uv_or_core(self):
        paths = _make_slim_bundle(os.path.join(self.tmp, "no-uv"),
                                  with_uv=False)
        self.assertFalse(runtime_deps.is_slim_managed(paths.exe_dir))
        paths = _make_slim_bundle(os.path.join(self.tmp, "no-core"),
                                  with_core=False)
        self.assertFalse(runtime_deps.is_slim_managed(paths.exe_dir))
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        self.assertFalse(runtime_deps.is_slim_managed(empty))

    def test_env_user_root_positive(self):
        paths = _make_slim_bundle(os.path.join(self.tmp, "env-bundle"))
        with mock.patch.dict(
                os.environ, {"WHISPERTRAD_USER_ROOT": paths.exe_dir}):
            self.assertTrue(runtime_deps.is_slim_managed())

    def test_env_user_root_empty_or_missing_is_false(self):
        with mock.patch.dict(os.environ, {"WHISPERTRAD_USER_ROOT": ""}):
            self.assertFalse(runtime_deps.is_slim_managed())
        with mock.patch.dict(
                os.environ, {"WHISPERTRAD_USER_ROOT": "   "}):
            self.assertFalse(runtime_deps.is_slim_managed())
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(runtime_deps.is_slim_managed())

    def test_env_non_slim_dir_is_false(self):
        empty = os.path.join(self.tmp, "not-slim")
        os.makedirs(empty)
        with mock.patch.dict(os.environ, {"WHISPERTRAD_USER_ROOT": empty}):
            self.assertFalse(runtime_deps.is_slim_managed())

    def test_explicit_dir_ignores_env(self):
        paths = _make_slim_bundle(os.path.join(self.tmp, "explicit"))
        with mock.patch.dict(
                os.environ, {"WHISPERTRAD_USER_ROOT": self.tmp}):
            self.assertTrue(runtime_deps.is_slim_managed(paths.exe_dir))


class DetectCudaTest(unittest.TestCase):
    def test_probe_true_cases(self):
        self.assertTrue(runtime_deps.detect_cuda_available(
            probe=lambda: {"ok": True, "total_mib": 8192}))
        self.assertTrue(runtime_deps.detect_cuda_available(
            probe=lambda: {"ok": True, "total_mib": 1}))

    def test_probe_false_cases(self):
        for snap in (
            {"ok": True, "total_mib": 0},
            {"ok": True, "total_mib": None},
            {"ok": False, "total_mib": 8192},
            {"ok": False},
            {},
            None,
        ):
            self.assertFalse(
                runtime_deps.detect_cuda_available(
                    probe=lambda snap=snap: snap))

    def test_probe_exception_fails_safe(self):
        def boom():
            raise RuntimeError("probe failed")

        self.assertFalse(runtime_deps.detect_cuda_available(probe=boom))
        self.assertFalse(runtime_deps.detect_cuda_available(
            probe=lambda: (_ for _ in ()).throw(OSError("boom"))))

    def test_default_uses_gpu_info_module_attribute(self):
        fake = SimpleNamespace(
            probe=lambda: {"ok": True, "total_mib": 4096})
        with mock.patch.object(runtime_deps, "gpu_info", fake):
            self.assertTrue(runtime_deps.detect_cuda_available())

    def test_default_uses_imported_gpu_info_module(self):
        fake = SimpleNamespace(
            probe=lambda: {"ok": True, "total_mib": 4096})
        with mock.patch.object(runtime_deps, "gpu_info", None), \
                mock.patch.dict(sys.modules, {"gpu_info": fake}):
            self.assertTrue(runtime_deps.detect_cuda_available())

    def test_default_import_failure_returns_false(self):
        with mock.patch.object(runtime_deps, "gpu_info", None), \
                mock.patch.dict(sys.modules, {"gpu_info": None}):
            self.assertFalse(runtime_deps.detect_cuda_available())

    def test_default_probe_exception_returns_false(self):
        fake = SimpleNamespace(
            probe=lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        with mock.patch.object(runtime_deps, "gpu_info", fake):
            self.assertFalse(runtime_deps.detect_cuda_available())


class MarkerAndReadinessTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name
        self.paths = _make_slim_bundle(os.path.join(self.tmp, "bundle"))

    def _sha(self, profile):
        return runtime_deps.profile_sha256(
            runtime_deps.profile_file(self.paths, profile))

    def _write_raw_marker(self, content):
        os.makedirs(self.paths.runtime_dir, exist_ok=True)
        with open(self.paths.marker_file, "w", encoding="utf-8") as f:
            f.write(content)

    def test_write_and_read_marker_roundtrip_atomic(self):
        profiles = {"core": self._sha("core")}
        data = runtime_deps.write_marker(self.paths, profiles)
        self.assertEqual(data, {
            "schema": 2,
            "python": "3.12",
            "profiles": profiles,
        })
        self.assertEqual(runtime_deps.read_marker(self.paths), data)
        with open(self.paths.marker_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), data)
        leftovers = [name for name in os.listdir(self.paths.runtime_dir)
                     if name.startswith(".runtime-ready-")]
        self.assertEqual(leftovers, [])

    def test_read_marker_missing_bad_json_non_dict_schema1(self):
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        self._write_raw_marker("{not valid json")
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        self._write_raw_marker("[]")
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        self._write_raw_marker(json.dumps({
            "schema": 1,
            "requirements_sha256": "0" * 64,
            "python": "3.10",
        }))
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        self._write_raw_marker(json.dumps({
            "schema": 1,
            "profiles": {"core": self._sha("core")},
        }))
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        self._write_raw_marker(json.dumps({
            "schema": 2,
            "python": "3.12",
            "profiles": [],
        }))
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        self._write_raw_marker(json.dumps({
            "schema": 3,
            "profiles": {"core": self._sha("core")},
        }))
        self.assertIsNone(runtime_deps.read_marker(self.paths))

    def test_is_profile_ready_true_only_when_all_match(self):
        runtime_deps.write_marker(
            self.paths, {"core": self._sha("core")})
        self.assertTrue(
            runtime_deps.is_profile_ready(self.paths, "core"))
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "whisper-cpu"))

    def test_is_profile_ready_rejects_old_python_version_marker(self):
        sha = self._sha("core")
        self._write_raw_marker(json.dumps({
            "schema": 2,
            "python": "3.10",
            "profiles": {"core": sha},
        }))
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))
        self.assertEqual(
            runtime_deps.missing_profiles(self.paths, ("core",)),
            ("core",))
        self._write_raw_marker(json.dumps({
            "schema": 2,
            "profiles": {"core": sha},
        }))
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))

    def test_is_profile_ready_missing_venv_files(self):
        runtime_deps.write_marker(
            self.paths, {"core": self._sha("core")})
        os.remove(self.paths.venv_python)
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))
        _create_fake_venv(self.paths)
        os.remove(self.paths.venv_pythonw)
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))

    def test_is_profile_ready_stale_sha_and_changed_file(self):
        runtime_deps.write_marker(
            self.paths, {"core": "0" * 64})
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))
        runtime_deps.write_marker(
            self.paths, {"core": self._sha("core")})
        self.assertTrue(
            runtime_deps.is_profile_ready(self.paths, "core"))
        with open(runtime_deps.profile_file(self.paths, "core"), "ab") as f:
            f.write(b"# changed\n")
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))

    def test_is_profile_ready_schema1_corrupt_and_missing_file(self):
        self._write_raw_marker(json.dumps({
            "schema": 1,
            "profiles": {"core": self._sha("core")},
        }))
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))
        self._write_raw_marker("{broken")
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))
        runtime_deps.write_marker(
            self.paths, {"core": self._sha("core")})
        os.remove(runtime_deps.profile_file(self.paths, "core"))
        self.assertFalse(
            runtime_deps.is_profile_ready(self.paths, "core"))

    def test_is_profile_ready_unknown_profile_raises(self):
        with self.assertRaises(ValueError):
            runtime_deps.is_profile_ready(self.paths, "bogus")

    def test_missing_profiles_preserves_order_and_dedupes(self):
        runtime_deps.write_marker(
            self.paths, {"core": self._sha("core")})
        missing = runtime_deps.missing_profiles(
            self.paths,
            ("core", "whisper-cpu", "core", "funasr-cpu",
             "whisper-cpu"))
        self.assertEqual(missing, ("whisper-cpu", "funasr-cpu"))
        self.assertEqual(
            runtime_deps.missing_profiles(self.paths, ()), ())

    def test_missing_profiles_empty_when_all_ready(self):
        profiles = {profile: self._sha(profile)
                    for profile in runtime_deps.PROFILES}
        runtime_deps.write_marker(self.paths, profiles)
        self.assertEqual(
            runtime_deps.missing_profiles(
                self.paths, runtime_deps.PROFILES),
            ())

    def test_missing_profiles_all_missing(self):
        self.assertEqual(
            runtime_deps.missing_profiles(
                self.paths, ("core", "convert")),
            ("core", "convert"))


class InstallProfilesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name
        self.paths = _make_slim_bundle(
            os.path.join(self.tmp, "bundle"))

    def _sha(self, profile):
        return runtime_deps.profile_sha256(
            runtime_deps.profile_file(self.paths, profile))

    def test_success_runs_pip_and_verify_and_writes_marker(self):
        stages = []
        logs = []
        fake = FakePopen(
            rcs=[0, 0],
            lines=[["installing core\n"], ["verify ok\n"]],
        )
        runtime_deps.install_profiles(
            self.paths, ("core",),
            on_stage=lambda *args: stages.append(args),
            on_log=logs.append,
            popen=fake,
        )

        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(fake.calls[0][0], [
            self.paths.uv_exe, "pip", "install", "--python",
            self.paths.venv_python, "-r",
            runtime_deps.profile_file(self.paths, "core"),
        ])
        self.assertEqual(fake.calls[1][0], [
            self.paths.venv_python, "-c",
            runtime_deps.PROFILE_VERIFY_CODE["core"],
        ])
        for _, kwargs in fake.calls:
            self.assertEqual(kwargs["creationflags"],
                             runtime_deps.CREATE_NO_WINDOW)
            self.assertEqual(kwargs["stdout"], subprocess.PIPE)
            self.assertEqual(kwargs["stderr"], subprocess.STDOUT)
            self.assertTrue(kwargs["text"])
            self.assertEqual(kwargs["encoding"], "utf-8")
            self.assertEqual(kwargs["errors"], "replace")
            self.assertEqual(kwargs["bufsize"], 1)
            env = kwargs["env"]
            self.assertEqual(env["UV_PYTHON_INSTALL_DIR"],
                             self.paths.python_dir)
            self.assertEqual(env["UV_CACHE_DIR"], self.paths.cache_dir)
            self.assertEqual(env["PYTHONUTF8"], "1")
            self.assertEqual(env["UV_NO_PROGRESS"], "1")

        self.assertEqual(len(stages), 2)
        self.assertEqual(stages[0][:2], (1, 2))
        self.assertEqual(stages[1][:2], (2, 2))
        self.assertIn("輕量核心環境", stages[0][2])
        self.assertIn("輕量核心環境", stages[1][2])
        self.assertEqual(logs, ["installing core", "verify ok"])

        marker = runtime_deps.read_marker(self.paths)
        self.assertEqual(marker, {
            "schema": 2,
            "python": "3.12",
            "profiles": {"core": self._sha("core")},
        })
        self.assertTrue(
            runtime_deps.is_profile_ready(self.paths, "core"))

        with open(self.paths.log_file, "r", encoding="utf-8") as f:
            log_text = f.read()
        self.assertRegex(
            log_text, re.compile(r"\[\d{4}-\d{2}-\d{2} "
                                 r"\d{2}:\d{2}:\d{2}\]"))
        self.assertIn("installing core", log_text)
        self.assertIn("verify ok", log_text)
        self.assertIn("輕量核心環境", log_text)
        leftovers = [name for name in os.listdir(self.paths.runtime_dir)
                     if name.startswith(".runtime-ready-")]
        self.assertEqual(leftovers, [])

    def test_all_profiles_use_correct_index_args_and_incremental_marker(self):
        stages = []
        marker_snapshots = []

        def on_stage(idx, total, label):
            stages.append((idx, total, label))
            marker = runtime_deps.read_marker(self.paths)
            marker_snapshots.append(
                None if marker is None else dict(marker["profiles"]))

        fake = FakePopen(rcs=[0] * 14)
        runtime_deps.install_profiles(
            self.paths, runtime_deps.PROFILES,
            on_stage=on_stage, popen=fake,
        )
        self.assertEqual(len(fake.calls), 14)
        self.assertEqual(len(stages), 14)

        expected_ready = set()
        for idx, profile in enumerate(runtime_deps.PROFILES):
            install_idx = idx * 2
            verify_idx = install_idx + 1
            self.assertEqual(fake.calls[install_idx][0], [
                self.paths.uv_exe, "pip", "install", "--python",
                self.paths.venv_python, "-r",
                runtime_deps.profile_file(self.paths, profile),
            ] + runtime_deps.PROFILE_INDEX_ARGS[profile])
            self.assertEqual(fake.calls[verify_idx][0], [
                self.paths.venv_python, "-c",
                runtime_deps.PROFILE_VERIFY_CODE[profile],
            ])
            for call_idx in (install_idx, verify_idx):
                self.assertEqual(
                    fake.calls[call_idx][1]["creationflags"],
                    runtime_deps.CREATE_NO_WINDOW)
            expected_snapshot = (
                {name: self._sha(name) for name in expected_ready}
                if expected_ready else None)
            self.assertEqual(
                marker_snapshots[install_idx], expected_snapshot)
            self.assertEqual(
                marker_snapshots[verify_idx], expected_snapshot)
            expected_ready.add(profile)
        self.assertEqual(
            stages[0][:2], (1, 14))
        self.assertEqual(stages[-1][:2], (14, 14))

        funasr_cuda_cmd = fake.calls[6][0]
        self.assertIn(runtime_deps.PYTORCH_CU128_INDEX, funasr_cuda_cmd)
        self.assertIn("--extra-index-url", funasr_cuda_cmd)
        self.assertIn("--index-strategy", funasr_cuda_cmd)
        self.assertIn("unsafe-best-match", funasr_cuda_cmd)
        funasr_cpu_cmd = fake.calls[8][0]
        self.assertIn(runtime_deps.PYTORCH_CPU_INDEX, funasr_cpu_cmd)
        torch_cpu_cmd = fake.calls[10][0]
        self.assertIn(runtime_deps.PYTORCH_CPU_INDEX, torch_cpu_cmd)
        self.assertIn("--extra-index-url", torch_cpu_cmd)
        self.assertIn("--index-strategy", torch_cpu_cmd)
        self.assertIn("unsafe-best-match", torch_cpu_cmd)
        for call_idx in (0, 2, 4, 12):
            self.assertNotIn("--extra-index-url", fake.calls[call_idx][0])

        marker = runtime_deps.read_marker(self.paths)
        self.assertEqual(
            marker["profiles"],
            {profile: self._sha(profile)
             for profile in runtime_deps.PROFILES})

    def test_ensure_venv_runs_python_install_and_venv_first(self):
        fake = FakePopen(rcs=[0, 0, 0, 0])
        stages = []
        runtime_deps.install_profiles(
            self.paths, ("core",), ensure_venv=True,
            on_stage=lambda *args: stages.append(args),
            popen=fake,
        )
        self.assertEqual(len(fake.calls), 4)
        self.assertEqual(fake.calls[0][0], [
            self.paths.uv_exe, "python", "install", "3.12"])
        self.assertEqual(fake.calls[1][0], [
            self.paths.uv_exe, "venv", self.paths.venv_dir,
            "--python", "3.12", "--clear"])
        self.assertEqual(fake.calls[2][0][:3], [
            self.paths.uv_exe, "pip", "install"])
        self.assertEqual(fake.calls[3][0], [
            self.paths.venv_python, "-c",
            runtime_deps.PROFILE_VERIFY_CODE["core"]])
        for _, kwargs in fake.calls:
            self.assertEqual(kwargs["creationflags"],
                             runtime_deps.CREATE_NO_WINDOW)
        self.assertEqual([s[:2] for s in stages],
                         [(1, 4), (2, 4), (3, 4), (4, 4)])

    def test_pip_failure_raises_and_does_not_write_marker(self):
        fake = FakePopen(rcs=[1])
        with self.assertRaises(RuntimeError) as raised:
            runtime_deps.install_profiles(
                self.paths, ("core",), popen=fake)
        self.assertIn("exit=1", str(raised.exception))
        self.assertEqual(len(fake.calls), 1)
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        self.assertTrue(os.path.isfile(self.paths.log_file))

    def test_verify_failure_raises_and_does_not_write_marker(self):
        fake = FakePopen(rcs=[0, 2])
        with self.assertRaises(RuntimeError) as raised:
            runtime_deps.install_profiles(
                self.paths, ("core",), popen=fake)
        message = str(raised.exception)
        self.assertIn("exit=2", message)
        self.assertIn("輕量核心環境", message)
        self.assertEqual(len(fake.calls), 2)
        self.assertIsNone(runtime_deps.read_marker(self.paths))

    def test_partial_success_keeps_first_profile_only(self):
        fake = FakePopen(rcs=[0, 0, 0, 1])
        with self.assertRaises(RuntimeError):
            runtime_deps.install_profiles(
                self.paths, ("core", "whisper-cpu"), popen=fake)
        self.assertEqual(len(fake.calls), 4)
        marker = runtime_deps.read_marker(self.paths)
        self.assertEqual(marker["profiles"], {
            "core": self._sha("core"),
        })
        self.assertNotIn("whisper-cpu", marker["profiles"])

    def test_partial_success_second_install_failure(self):
        fake = FakePopen(rcs=[0, 0, 1])
        with self.assertRaises(RuntimeError):
            runtime_deps.install_profiles(
                self.paths, ("core", "whisper-cpu"), popen=fake)
        marker = runtime_deps.read_marker(self.paths)
        self.assertEqual(marker["profiles"], {
            "core": self._sha("core"),
        })

    def test_existing_marker_entries_are_merged(self):
        existing = {"whisper-cpu": self._sha("whisper-cpu")}
        runtime_deps.write_marker(self.paths, existing)
        fake = FakePopen(rcs=[0, 0])
        runtime_deps.install_profiles(
            self.paths, ("core",), popen=fake)
        marker = runtime_deps.read_marker(self.paths)
        self.assertEqual(marker["profiles"], {
            "whisper-cpu": self._sha("whisper-cpu"),
            "core": self._sha("core"),
        })

    def test_old_schema1_marker_is_replaced_with_schema2(self):
        os.makedirs(self.paths.runtime_dir, exist_ok=True)
        with open(self.paths.marker_file, "w", encoding="utf-8") as f:
            json.dump({"schema": 1, "requirements_sha256": "0" * 64,
                       "python": "3.10"}, f)
        fake = FakePopen(rcs=[0, 0])
        runtime_deps.install_profiles(
            self.paths, ("core",), popen=fake)
        marker = runtime_deps.read_marker(self.paths)
        self.assertEqual(marker["schema"], 2)
        self.assertEqual(marker["python"], "3.12")
        self.assertEqual(marker["profiles"], {
            "core": self._sha("core"),
        })

    def test_cancel_during_install_terminates_and_no_marker(self):
        cancel_event = threading.Event()

        def on_log(line):
            if line == "starting":
                cancel_event.set()

        fake = FakePopen(lines=[["starting\n", "never\n"]])
        with self.assertRaises(RuntimeError) as raised:
            runtime_deps.install_profiles(
                self.paths, ("core",), on_log=on_log,
                cancel_event=cancel_event, popen=fake)
        self.assertEqual(str(raised.exception), "已取消安裝")
        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(fake.procs[0].terminated)
        self.assertIn(3, fake.procs[0].wait_timeouts)
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        with open(self.paths.log_file, "r", encoding="utf-8") as f:
            self.assertIn("已取消安裝", f.read())

    def test_cancel_escalates_to_kill(self):
        cancel_event = threading.Event()

        def on_log(line):
            if line == "starting":
                cancel_event.set()

        fake = FakePopen(
            lines=[["starting\n"]], terminate_times_out=True)
        with self.assertRaises(RuntimeError) as raised:
            runtime_deps.install_profiles(
                self.paths, ("core",), on_log=on_log,
                cancel_event=cancel_event, popen=fake)
        self.assertEqual(str(raised.exception), "已取消安裝")
        proc = fake.procs[0]
        self.assertTrue(proc.terminated)
        self.assertTrue(proc.killed)
        self.assertEqual(proc.wait_timeouts, [3, 3])
        self.assertIsNone(runtime_deps.read_marker(self.paths))

    def test_cancel_before_start_raises_without_calls_or_marker(self):
        cancel_event = threading.Event()
        cancel_event.set()
        fake = FakePopen()
        with self.assertRaises(RuntimeError) as raised:
            runtime_deps.install_profiles(
                self.paths, ("core",), cancel_event=cancel_event,
                popen=fake)
        self.assertEqual(str(raised.exception), "已取消安裝")
        self.assertEqual(fake.calls, [])
        self.assertIsNone(runtime_deps.read_marker(self.paths))

    def test_cancel_between_profiles_keeps_completed_profile(self):
        cancel_event = threading.Event()

        def on_stage(idx, total, label):
            if idx == 3:
                cancel_event.set()

        fake = FakePopen(rcs=[0, 0, 0, 0])
        with self.assertRaises(RuntimeError) as raised:
            runtime_deps.install_profiles(
                self.paths, ("core", "whisper-cpu"),
                on_stage=on_stage, cancel_event=cancel_event, popen=fake)
        self.assertEqual(str(raised.exception), "已取消安裝")
        self.assertEqual(len(fake.calls), 2)
        marker = runtime_deps.read_marker(self.paths)
        self.assertEqual(marker["profiles"], {
            "core": self._sha("core"),
        })

    def test_unknown_profile_raises_value_error(self):
        fake = FakePopen()
        with self.assertRaises(ValueError):
            runtime_deps.install_profiles(
                self.paths, ("bogus",), popen=fake)
        self.assertEqual(fake.calls, [])
        self.assertIsNone(runtime_deps.read_marker(self.paths))

    def test_missing_uv_with_real_popen_raises_and_logs(self):
        os.remove(self.paths.uv_exe)
        with self.assertRaises(RuntimeError):
            runtime_deps.install_profiles(self.paths, ("core",))
        self.assertIsNone(runtime_deps.read_marker(self.paths))
        self.assertTrue(os.path.isfile(self.paths.log_file))

    def test_empty_profiles_is_noop(self):
        fake = FakePopen()
        runtime_deps.install_profiles(self.paths, (), popen=fake)
        self.assertEqual(fake.calls, [])
        self.assertIsNone(runtime_deps.read_marker(self.paths))


class EnsureEngineDepsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def _bundle(self, name="bundle", ready=()):
        paths = _make_slim_bundle(os.path.join(self.tmp, name))
        if ready:
            runtime_deps.write_marker(paths, {
                profile: runtime_deps.profile_sha256(
                    runtime_deps.profile_file(paths, profile))
                for profile in ready
            })
        return paths

    def test_non_slim_environment_is_noop(self):
        root = os.path.join(self.tmp, "dev")
        os.makedirs(root)
        fake = FakePopen()
        with mock.patch.object(
                runtime_deps, "detect_cuda_available") as detect, \
                mock.patch.object(
                    runtime_deps, "install_profiles") as install:
            result = runtime_deps.ensure_engine_deps(
                {"engine": "whisper"}, user_root=root, popen=fake)
        self.assertEqual(result, [])
        detect.assert_not_called()
        install.assert_not_called()
        self.assertEqual(fake.calls, [])

    def test_no_user_root_or_env_is_noop(self):
        fake = FakePopen()
        with mock.patch.object(
                runtime_deps, "detect_cuda_available") as detect:
            with mock.patch.dict(
                    os.environ, {"WHISPERTRAD_USER_ROOT": ""}):
                self.assertEqual(
                    runtime_deps.ensure_engine_deps(
                        {"engine": "whisper"}, popen=fake),
                    [])
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(
                    runtime_deps.ensure_engine_deps(
                        {"engine": "funasr"}, popen=fake),
                    [])
        detect.assert_not_called()
        self.assertEqual(fake.calls, [])

    def test_already_ready_profiles_is_noop(self):
        paths = self._bundle(ready=("whisper-cuda", "torch-cpu", "convert"))
        fake = FakePopen()
        with mock.patch.object(
                runtime_deps, "detect_cuda_available") as detect:
            result = runtime_deps.ensure_engine_deps(
                {"engine": "whisper", "convert": True},
                user_root=paths.exe_dir,
                cuda_available=True,
                popen=fake,
            )
        self.assertEqual(result, [])
        detect.assert_not_called()
        self.assertEqual(fake.calls, [])

    def test_missing_profiles_installed_in_order(self):
        paths = self._bundle(ready=("core",))
        fake = FakePopen(rcs=[0, 0, 0, 0, 0, 0])
        result = runtime_deps.ensure_engine_deps(
            {"engine": "whisper", "convert": True},
            user_root=paths.exe_dir,
            cuda_available=False,
            popen=fake,
        )
        self.assertEqual(result, ["whisper-cpu", "torch-cpu", "convert"])
        self.assertEqual(len(fake.calls), 6)
        self.assertEqual(fake.calls[0][0], [
            paths.uv_exe, "pip", "install", "--python",
            paths.venv_python, "-r",
            runtime_deps.profile_file(paths, "whisper-cpu"),
        ])
        self.assertEqual(fake.calls[2][0], [
            paths.uv_exe, "pip", "install", "--python",
            paths.venv_python, "-r",
            runtime_deps.profile_file(paths, "torch-cpu"),
            "--extra-index-url", runtime_deps.PYTORCH_CPU_INDEX,
            "--index-strategy", "unsafe-best-match",
        ])
        self.assertEqual(fake.calls[4][0], [
            paths.uv_exe, "pip", "install", "--python",
            paths.venv_python, "-r",
            runtime_deps.profile_file(paths, "convert"),
        ])
        marker = runtime_deps.read_marker(paths)
        self.assertEqual(set(marker["profiles"]), {
            "core", "whisper-cpu", "torch-cpu", "convert"})

    def test_funasr_cuda_ready_skips_torch_cpu_for_whisper_convert(self):
        paths = self._bundle(ready=("core", "funasr-cuda"))
        fake = FakePopen(rcs=[0, 0, 0, 0])
        result = runtime_deps.ensure_engine_deps(
            {"engine": "whisper", "convert": True},
            user_root=paths.exe_dir,
            cuda_available=True,
            popen=fake,
        )
        self.assertEqual(result, ["whisper-cuda", "convert"])
        self.assertNotIn("torch-cpu", result)
        installed_files = [
            call[0][call[0].index("-r") + 1] for call in fake.calls[::2]
        ]
        self.assertEqual(installed_files, [
            runtime_deps.profile_file(paths, "whisper-cuda"),
            runtime_deps.profile_file(paths, "convert"),
        ])
        marker = runtime_deps.read_marker(paths)
        self.assertEqual(set(marker["profiles"]), {
            "core", "funasr-cuda", "whisper-cuda", "convert"})
        self.assertNotIn("torch-cpu", marker["profiles"])

    def test_funasr_cpu_ready_also_skips_torch_cpu(self):
        paths = self._bundle(ready=("core", "funasr-cpu"))
        fake = FakePopen(rcs=[0, 0, 0, 0])
        result = runtime_deps.ensure_engine_deps(
            {"engine": "whisper", "convert": True},
            user_root=paths.exe_dir,
            cuda_available=False,
            popen=fake,
        )
        self.assertEqual(result, ["whisper-cpu", "convert"])
        self.assertNotIn("torch-cpu", result)

    def test_torch_cpu_ready_skips_torch_cpu_for_whisper_convert(self):
        paths = self._bundle(ready=("core", "torch-cpu"))
        fake = FakePopen(rcs=[0, 0, 0, 0])
        result = runtime_deps.ensure_engine_deps(
            {"engine": "whisper", "convert": True},
            user_root=paths.exe_dir,
            cuda_available=True,
            popen=fake,
        )
        self.assertEqual(result, ["whisper-cuda", "convert"])
        self.assertNotIn("torch-cpu", result)

    def test_whisper_convert_without_torch_installs_torch_cpu_only_once(self):
        paths = self._bundle(ready=("core", "whisper-cuda", "convert"))
        fake = FakePopen(rcs=[0, 0])
        result = runtime_deps.ensure_engine_deps(
            {"engine": "whisper", "convert": True},
            user_root=paths.exe_dir,
            cuda_available=True,
            popen=fake,
        )
        self.assertEqual(result, ["torch-cpu"])
        self.assertEqual(len(fake.calls), 2)
        self.assertIn(runtime_deps.PYTORCH_CPU_INDEX, fake.calls[0][0])
        self.assertIn("torch-cpu",
                      runtime_deps.read_marker(paths)["profiles"])
        # Next ensure sees torch-cpu ready via marker -> no-op.
        self.assertEqual(
            runtime_deps.ensure_engine_deps(
                {"engine": "whisper", "convert": True},
                user_root=paths.exe_dir,
                cuda_available=True,
                popen=FakePopen(),
            ),
            [])

    def test_cuda_available_none_uses_detect_cuda_available(self):
        paths = self._bundle(ready=("core",))
        fake = FakePopen(rcs=[0, 0])
        with mock.patch.object(
                runtime_deps, "detect_cuda_available",
                return_value=True) as detect:
            result = runtime_deps.ensure_engine_deps(
                {"engine": "funasr"},
                user_root=paths.exe_dir,
                cuda_available=None,
                popen=fake,
            )
        detect.assert_called_once_with()
        self.assertEqual(result, ["funasr-cuda"])
        self.assertEqual(len(fake.calls), 2)
        self.assertIn(runtime_deps.PYTORCH_CU128_INDEX,
                      fake.calls[0][0])
        self.assertIn(runtime_deps.PYTORCH_CU128_INDEX,
                      fake.calls[0][0])
        self.assertIn("unsafe-best-match", fake.calls[0][0])
        self.assertEqual(
            runtime_deps.read_marker(paths)["profiles"].keys(),
            {"core", "funasr-cuda"})

    def test_cuda_available_none_false_selects_cpu_profile(self):
        paths = self._bundle(ready=("core",))
        fake = FakePopen(rcs=[0, 0])
        with mock.patch.object(
                runtime_deps, "detect_cuda_available",
                return_value=False) as detect:
            result = runtime_deps.ensure_engine_deps(
                {"engine": "funasr"},
                user_root=paths.exe_dir,
                cuda_available=None,
                popen=fake,
            )
        detect.assert_called_once_with()
        self.assertEqual(result, ["funasr-cpu"])
        self.assertIn(runtime_deps.PYTORCH_CPU_INDEX,
                      fake.calls[0][0])

    def test_explicit_cuda_available_skips_detect(self):
        paths = self._bundle(ready=("core",))
        fake = FakePopen(rcs=[0, 0])
        with mock.patch.object(
                runtime_deps, "detect_cuda_available") as detect:
            result = runtime_deps.ensure_engine_deps(
                {"engine": "whisper"},
                user_root=paths.exe_dir,
                cuda_available=True,
                popen=fake,
            )
        detect.assert_not_called()
        self.assertEqual(result, ["whisper-cuda"])

    def test_env_user_root_is_used_when_argument_omitted(self):
        paths = self._bundle(ready=("core",))
        fake = FakePopen(rcs=[0, 0])
        with mock.patch.dict(
                os.environ, {"WHISPERTRAD_USER_ROOT": paths.exe_dir}):
            result = runtime_deps.ensure_engine_deps(
                {"engine": "whisper"},
                cuda_available=True,
                popen=fake,
            )
        self.assertEqual(result, ["whisper-cuda"])
        self.assertIn("whisper-cuda",
                      runtime_deps.read_marker(paths)["profiles"])

    def test_failure_propagates_and_does_not_record_failed_profile(self):
        paths = self._bundle(ready=("core",))
        fake = FakePopen(rcs=[0, 1])
        with self.assertRaises(RuntimeError):
            runtime_deps.ensure_engine_deps(
                {"engine": "whisper"},
                user_root=paths.exe_dir,
                cuda_available=True,
                popen=fake,
            )
        marker = runtime_deps.read_marker(paths)
        self.assertEqual(set(marker["profiles"]), {"core"})

    def test_invalid_engine_raises_value_error(self):
        paths = self._bundle(ready=("core",))
        fake = FakePopen()
        with self.assertRaises(ValueError):
            runtime_deps.ensure_engine_deps(
                {"engine": "bogus"},
                user_root=paths.exe_dir,
                cuda_available=True,
                popen=fake,
            )
        self.assertEqual(fake.calls, [])


class EnvironmentAndLaunchTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.paths = runtime_deps.runtime_paths(self._tmp.name)

    def test_uv_env_locks_runtime_dirs(self):
        base = {"KEEP_ME": "1", "UV_CACHE_DIR": "old",
                "PYTHONUTF8": "0"}
        env = runtime_deps.uv_env(self.paths, base_env=base)
        self.assertEqual(env["KEEP_ME"], "1")
        self.assertEqual(env["UV_PYTHON_INSTALL_DIR"],
                         self.paths.python_dir)
        self.assertEqual(env["UV_CACHE_DIR"], self.paths.cache_dir)
        self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(env["UV_NO_PROGRESS"], "1")
        self.assertEqual(base["UV_CACHE_DIR"], "old")
        self.assertEqual(base["PYTHONUTF8"], "0")

    def test_uv_env_defaults_to_os_environ(self):
        with mock.patch.dict(os.environ, {"RUNTIME_DEPS_TEST": "yes"}):
            env = runtime_deps.uv_env(self.paths)
        self.assertEqual(env["RUNTIME_DEPS_TEST"], "yes")
        self.assertEqual(env["UV_PYTHON_INSTALL_DIR"],
                         self.paths.python_dir)

    def test_launch_app_env_and_flags(self):
        calls = []
        sentinel = object()

        def fake_popen(cmd, **kwargs):
            calls.append((list(cmd), kwargs))
            return sentinel

        launcher = os.path.join(self._tmp.name, "sub", "..",
                                "WhisperTrad.exe")
        with mock.patch.dict(os.environ, {
                "WHISPERTRAD_USER_ROOT": "old-root",
                "WHISPERTRAD_LAUNCHER_EXE": "old-launcher",
                "PYTHONUTF8": "0"}):
            result = runtime_deps.launch_app(
                self.paths, popen=fake_popen, launcher_exe=launcher)

        self.assertIs(result, sentinel)
        self.assertEqual(len(calls), 1)
        cmd, kwargs = calls[0]
        self.assertEqual(cmd, [
            self.paths.venv_pythonw,
            os.path.join(self.paths.app_dir, "whispertrad.py"),
        ])
        self.assertEqual(kwargs["cwd"], self.paths.exe_dir)
        env = kwargs["env"]
        self.assertEqual(env["WHISPERTRAD_USER_ROOT"],
                         os.path.abspath(self.paths.exe_dir))
        self.assertEqual(env["WHISPERTRAD_LAUNCHER_EXE"],
                         os.path.abspath(launcher))
        self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.assertTrue(kwargs["close_fds"])
        flags = kwargs["creationflags"]
        self.assertTrue(flags & runtime_deps.CREATE_NO_WINDOW)
        self.assertTrue(
            flags & getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        detached = getattr(subprocess, "DETACHED_PROCESS", 0)
        if detached:
            self.assertFalse(flags & detached)

    def test_launch_app_default_launcher_non_frozen(self):
        calls = []

        def fake_popen(cmd, **kwargs):
            calls.append((list(cmd), kwargs))

        with mock.patch.object(sys, "frozen", False, create=True):
            runtime_deps.launch_app(self.paths, popen=fake_popen)
        env = calls[0][1]["env"]
        self.assertEqual(
            env["WHISPERTRAD_LAUNCHER_EXE"],
            os.path.abspath(os.path.join(self.paths.exe_dir,
                                         "WhisperTrad.exe")))

    def test_launch_app_default_launcher_frozen(self):
        calls = []

        def fake_popen(cmd, **kwargs):
            calls.append((list(cmd), kwargs))

        exe = os.path.join(self._tmp.name, "WhisperTrad.exe")
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", exe):
            runtime_deps.launch_app(self.paths, popen=fake_popen)
        env = calls[0][1]["env"]
        self.assertEqual(
            env["WHISPERTRAD_LAUNCHER_EXE"], os.path.abspath(exe))


if __name__ == "__main__":
    unittest.main()
