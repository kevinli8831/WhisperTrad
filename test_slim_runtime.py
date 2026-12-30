"""Tests for the Slim uv runtime launcher and bundle builder.

Everything is mocked: no network, no real uv, no PyInstaller, no Qt rendering,
and no real icacls call.
"""
import contextlib
import hashlib
import importlib.util
import inspect
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from types import SimpleNamespace
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

_SPEC = importlib.util.spec_from_file_location(
    "slim_runtime", os.path.join(_HERE, "packaging", "slim_runtime.py"))
slim_runtime = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(slim_runtime)
sys.modules.setdefault("slim_runtime", slim_runtime)

import runtime_deps  # noqa: E402

_SPEC = importlib.util.spec_from_file_location(
    "build_slim", os.path.join(_HERE, "packaging", "build_slim.py"))
build_slim = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(build_slim)

_SPEC = importlib.util.spec_from_file_location(
    "slim_launcher", os.path.join(_HERE, "packaging", "slim_launcher.py"))
slim_launcher = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(slim_launcher)


class FakeProcess:
    def __init__(self, lines, returncode=0):
        self.stdout = list(lines)
        self.returncode = returncode
        self.terminated = False
        self.killed = False
        self.wait_timeouts = []

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        self.wait_timeouts.append(timeout)
        if self.terminated or self.killed:
            return -1
        return self.returncode


class FakePopen:
    def __init__(self, rcs=None, lines=None, default_lines=("ok\n",)):
        self.rcs = list(rcs) if rcs is not None else []
        self.lines_list = list(lines) if lines is not None else []
        self.default_lines = list(default_lines)
        self.calls = []
        self.procs = []

    def __call__(self, cmd, **kwargs):
        idx = len(self.calls)
        self.calls.append((list(cmd), kwargs))
        rc = self.rcs[idx] if idx < len(self.rcs) else 0
        lines = (self.lines_list[idx]
                 if idx < len(self.lines_list) else self.default_lines)
        proc = FakeProcess(lines, rc)
        self.procs.append(proc)
        return proc


class RuntimePathsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def test_delegates_to_runtime_deps(self):
        self.assertIs(slim_runtime.runtime_paths, runtime_deps.runtime_paths)
        self.assertIs(slim_runtime.uv_env, runtime_deps.uv_env)
        self.assertIs(slim_runtime.launch_app, runtime_deps.launch_app)
        self.assertEqual(slim_runtime.SCHEMA_VERSION, 2)
        self.assertEqual(slim_runtime.SCHEMA_VERSION,
                         runtime_deps.SCHEMA_VERSION)
        self.assertEqual(slim_runtime.CREATE_NO_WINDOW,
                         runtime_deps.CREATE_NO_WINDOW)

    def test_runtime_paths_layout(self):
        exe_dir = os.path.join(self.tmp, "bundle")
        paths = slim_runtime.runtime_paths(exe_dir)
        self.assertIsInstance(paths, SimpleNamespace)
        self.assertEqual(paths.exe_dir, os.path.abspath(exe_dir))
        self.assertEqual(paths.uv_exe, os.path.join(exe_dir, "uv.exe"))
        self.assertEqual(paths.app_dir, os.path.join(exe_dir, "app"))
        self.assertEqual(paths.req_dir,
                         os.path.join(exe_dir, "requirements"))
        self.assertEqual(
            runtime_deps.profile_file(paths, "core"),
            os.path.join(exe_dir, "requirements", "requirements-core.txt"))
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


class RuntimeReadyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def _make_bundle(self, name="bundle", core_content=b"numpy==1.0\n"):
        exe_dir = os.path.join(self.tmp, name)
        paths = slim_runtime.runtime_paths(exe_dir)
        os.makedirs(paths.req_dir, exist_ok=True)
        for profile in runtime_deps.PROFILES:
            content = (core_content if profile == "core"
                       else ("# %s\n" % profile).encode("utf-8"))
            with open(runtime_deps.profile_file(paths, profile), "wb") as f:
                f.write(content)
        os.makedirs(os.path.dirname(paths.venv_python), exist_ok=True)
        with open(paths.venv_python, "wb") as f:
            f.write(b"python")
        with open(paths.venv_pythonw, "wb") as f:
            f.write(b"pythonw")
        return paths

    def _core_sha(self, paths):
        return slim_runtime.requirements_sha256(
            runtime_deps.profile_file(paths, "core"))

    def _write_ready_marker(self, paths, profiles=None):
        if profiles is None:
            profiles = {"core": self._core_sha(paths)}
        return runtime_deps.write_marker(paths, profiles)

    def _write_raw_marker(self, paths, data):
        os.makedirs(paths.runtime_dir, exist_ok=True)
        with open(paths.marker_file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_requirements_sha256_matches_bytes(self):
        path = os.path.join(self.tmp, "req.txt")
        with open(path, "wb") as f:
            f.write(b"hello\nworld\n")
        expected = hashlib.sha256(b"hello\nworld\n").hexdigest()
        self.assertEqual(slim_runtime.requirements_sha256(path), expected)
        self.assertEqual(slim_runtime.requirements_sha256(path),
                         runtime_deps.profile_sha256(path))

    def test_ready_with_schema_2_and_matching_core_sha(self):
        paths = self._make_bundle()
        marker = self._write_ready_marker(paths)
        self.assertEqual(marker["schema"], 2)
        self.assertTrue(slim_runtime.is_runtime_ready(paths))

    def test_old_schema_1_marker_is_not_ready(self):
        paths = self._make_bundle()
        self._write_raw_marker(paths, {
            "schema": 1,
            "requirements_sha256": self._core_sha(paths),
            "python": "3.10",
        })
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_old_python_version_marker_is_not_ready(self):
        paths = self._make_bundle()
        self._write_raw_marker(paths, {
            "schema": 2,
            "python": "3.10",
            "profiles": {"core": self._core_sha(paths)},
        })
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_stale_core_sha_is_not_ready(self):
        paths = self._make_bundle()
        self._write_ready_marker(paths, profiles={"core": "0" * 64})
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_marker_without_core_profile_is_not_ready(self):
        paths = self._make_bundle()
        other_sha = runtime_deps.profile_sha256(
            runtime_deps.profile_file(paths, "whisper-cpu"))
        self._write_ready_marker(paths, profiles={"whisper-cpu": other_sha})
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_extra_profiles_still_ready_when_core_matches(self):
        paths = self._make_bundle()
        other_sha = runtime_deps.profile_sha256(
            runtime_deps.profile_file(paths, "whisper-cpu"))
        self._write_ready_marker(
            paths, profiles={"core": self._core_sha(paths),
                             "whisper-cpu": other_sha})
        self.assertTrue(slim_runtime.is_runtime_ready(paths))

    def test_missing_venv_python_is_not_ready(self):
        paths = self._make_bundle()
        self._write_ready_marker(paths)
        os.remove(paths.venv_python)
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_missing_venv_pythonw_is_not_ready(self):
        paths = self._make_bundle()
        self._write_ready_marker(paths)
        os.remove(paths.venv_pythonw)
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_missing_marker_is_not_ready(self):
        paths = self._make_bundle()
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_corrupt_json_is_not_ready(self):
        paths = self._make_bundle()
        with open(paths.marker_file, "w", encoding="utf-8") as f:
            f.write("{not valid json")
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_non_dict_marker_is_not_ready(self):
        paths = self._make_bundle()
        with open(paths.marker_file, "w", encoding="utf-8") as f:
            f.write("[]")
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_wrong_schema_is_not_ready(self):
        paths = self._make_bundle()
        self._write_raw_marker(paths, {
            "schema": slim_runtime.SCHEMA_VERSION + 1,
            "profiles": {"core": self._core_sha(paths)},
        })
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_changed_core_requirements_file_invalidates_marker(self):
        paths = self._make_bundle()
        self._write_ready_marker(paths)
        self.assertTrue(slim_runtime.is_runtime_ready(paths))
        with open(runtime_deps.profile_file(paths, "core"), "wb") as f:
            f.write(b"numpy==2.0\n")
        self.assertFalse(slim_runtime.is_runtime_ready(paths))

    def test_missing_core_requirements_file_is_not_ready(self):
        paths = self._make_bundle()
        self._write_ready_marker(paths)
        os.remove(runtime_deps.profile_file(paths, "core"))
        self.assertFalse(slim_runtime.is_runtime_ready(paths))


class EnvironmentAndStepsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.paths = slim_runtime.runtime_paths(self._tmp.name)

    def test_uv_env_locks_runtime_dirs(self):
        base = {"KEEP_ME": "1", "UV_CACHE_DIR": "old", "PYTHONUTF8": "0"}
        env = slim_runtime.uv_env(self.paths, base_env=base)
        self.assertEqual(env["KEEP_ME"], "1")
        self.assertEqual(env["UV_PYTHON_INSTALL_DIR"], self.paths.python_dir)
        self.assertEqual(env["UV_CACHE_DIR"], self.paths.cache_dir)
        self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(env["UV_NO_PROGRESS"], "1")
        self.assertEqual(base["UV_CACHE_DIR"], "old")
        self.assertEqual(base["PYTHONUTF8"], "0")

    def test_uv_env_defaults_to_os_environ(self):
        with mock.patch.dict(os.environ, {"SLIM_TEST_MARKER": "yes"}):
            env = slim_runtime.uv_env(self.paths)
        self.assertEqual(env["SLIM_TEST_MARKER"], "yes")
        self.assertEqual(env["UV_PYTHON_INSTALL_DIR"], self.paths.python_dir)

    def test_build_core_steps_has_four_ordered_steps(self):
        steps = slim_runtime.build_core_steps(self.paths)
        self.assertEqual(len(steps), 4)
        self.assertEqual([label for label, _ in steps], [
            "下載 Python 3.12 執行環境…",
            "建立本地獨立環境…",
            "安裝 輕量核心環境…",
            "驗證 輕量核心環境…",
        ])
        self.assertEqual(steps[0][1], [
            self.paths.uv_exe, "python", "install", "3.12"])
        self.assertEqual(steps[1][1], [
            self.paths.uv_exe, "venv", self.paths.venv_dir,
            "--python", "3.12", "--clear"])
        core_req = runtime_deps.profile_file(self.paths, "core")
        self.assertEqual(
            core_req,
            os.path.join(self.paths.req_dir, "requirements-core.txt"))
        self.assertEqual(steps[2][1], [
            self.paths.uv_exe, "pip", "install", "--python",
            self.paths.venv_python, "-r", core_req])
        self.assertEqual(steps[3][1], [
            self.paths.venv_python, "-c",
            runtime_deps.PROFILE_VERIFY_CODE["core"]])
        verify_code = runtime_deps.PROFILE_VERIFY_CODE["core"]
        for module in ("PySide6", "qfluentwidgets", "pystray",
                       "sounddevice", "numpy", "opencc",
                       "huggingface_hub"):
            self.assertIn(module, verify_code)

    def test_build_core_steps_only_installs_core(self):
        steps = slim_runtime.build_core_steps(self.paths)
        joined = " ".join(" ".join(cmd) for _, cmd in steps).lower()
        self.assertIn("requirements-core.txt", joined)
        for token in ("torch", "nvidia", "funasr", "cu128", "cu121",
                      "faster_whisper", "ctranslate2", "transformers",
                      "whisper", "sensevoice", "convert",
                      "requirements-whisper", "requirements-funasr"):
            self.assertNotIn(token, joined)


class InstallRuntimeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name
        self.paths = slim_runtime.runtime_paths(self.tmp)
        with open(self.paths.uv_exe, "wb") as f:
            f.write(b"fake uv")
        os.makedirs(self.paths.req_dir, exist_ok=True)
        for profile in runtime_deps.PROFILES:
            content = (b"numpy==1.0\n" if profile == "core"
                       else ("# %s\n" % profile).encode("utf-8"))
            with open(runtime_deps.profile_file(self.paths, profile),
                      "wb") as f:
                f.write(content)

    def _create_fake_venv(self):
        os.makedirs(os.path.dirname(self.paths.venv_python), exist_ok=True)
        with open(self.paths.venv_python, "wb") as f:
            f.write(b"python")
        with open(self.paths.venv_pythonw, "wb") as f:
            f.write(b"pythonw")

    def test_delegates_to_runtime_deps_install_profiles(self):
        sentinel = object()
        cancel_event = threading.Event()
        fake = FakePopen()
        with mock.patch.object(
                slim_runtime.runtime_deps, "install_profiles",
                return_value=sentinel) as mocked:
            result = slim_runtime.install_runtime(
                self.paths,
                on_stage=mock.sentinel.on_stage,
                on_log=mock.sentinel.on_log,
                cancel_event=cancel_event,
                popen=fake,
            )
        self.assertIs(result, sentinel)
        mocked.assert_called_once_with(
            self.paths, ("core",), ensure_venv=True,
            on_stage=mock.sentinel.on_stage,
            on_log=mock.sentinel.on_log,
            cancel_event=cancel_event,
            popen=fake)

    def test_success_runs_four_steps_logs_and_writes_marker(self):
        self._create_fake_venv()
        stages = []
        logs = []
        lines = [
            ["downloading python\n"],
            ["creating venv\n"],
            ["installing core\n", "done\n"],
            ["verify ok\n"],
        ]
        fake = FakePopen(rcs=[0, 0, 0, 0], lines=lines)
        slim_runtime.install_runtime(
            self.paths,
            on_stage=lambda *args: stages.append(args),
            on_log=logs.append,
            popen=fake,
        )

        self.assertEqual(len(fake.calls), 4)
        expected_steps = slim_runtime.build_core_steps(self.paths)
        for i, (cmd, kwargs) in enumerate(fake.calls):
            self.assertEqual(cmd, expected_steps[i][1])
            self.assertEqual(kwargs["creationflags"],
                             slim_runtime.CREATE_NO_WINDOW)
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

        self.assertEqual(stages, [
            (i + 1, 4, expected_steps[i][0]) for i in range(4)])
        self.assertEqual(logs, [
            "downloading python", "creating venv", "installing core",
            "done", "verify ok"])

        self.assertTrue(os.path.isfile(self.paths.log_file))
        with open(self.paths.log_file, "r", encoding="utf-8") as f:
            log_text = f.read()
        self.assertRegex(
            log_text, re.compile(r"\[\d{4}-\d{2}-\d{2} "
                                 r"\d{2}:\d{2}:\d{2}\]"))
        for label, _ in expected_steps:
            self.assertIn(label, log_text)
        for line in logs:
            self.assertIn(line, log_text)

        self.assertTrue(os.path.isfile(self.paths.marker_file))
        with open(self.paths.marker_file, "r", encoding="utf-8") as f:
            marker = json.load(f)
        self.assertEqual(marker, {
            "schema": 2,
            "python": "3.12",
            "profiles": {
                "core": slim_runtime.requirements_sha256(
                    runtime_deps.profile_file(self.paths, "core")),
            },
        })
        leftovers = [name for name in os.listdir(self.paths.runtime_dir)
                     if name.startswith(".runtime-ready-")]
        self.assertEqual(leftovers, [])
        self.assertTrue(slim_runtime.is_runtime_ready(self.paths))

    def test_failed_step_raises_and_does_not_write_marker(self):
        fake = FakePopen(rcs=[0, 1])
        with self.assertRaises(RuntimeError) as raised:
            slim_runtime.install_runtime(self.paths, popen=fake)
        message = str(raised.exception)
        self.assertIn("建立本地獨立環境…", message)
        self.assertIn("exit=1", message)
        self.assertEqual(len(fake.calls), 2)
        self.assertFalse(os.path.exists(self.paths.marker_file))
        self.assertTrue(os.path.isfile(self.paths.log_file))

    def test_cancel_terminates_process_and_does_not_write_marker(self):
        cancel_event = threading.Event()

        def on_log(line):
            if line == "starting":
                cancel_event.set()

        fake = FakePopen(lines=[["starting\n", "never\n"]])
        with self.assertRaises(RuntimeError) as raised:
            slim_runtime.install_runtime(
                self.paths, on_log=on_log, cancel_event=cancel_event,
                popen=fake)
        self.assertEqual(str(raised.exception), "已取消安裝")
        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(fake.procs[0].terminated)
        self.assertIn(3, fake.procs[0].wait_timeouts)
        self.assertFalse(os.path.exists(self.paths.marker_file))

    def test_cancel_before_start_raises_without_writing_marker(self):
        cancel_event = threading.Event()
        cancel_event.set()
        fake = FakePopen()
        with self.assertRaises(RuntimeError) as raised:
            slim_runtime.install_runtime(
                self.paths, cancel_event=cancel_event, popen=fake)
        self.assertEqual(str(raised.exception), "已取消安裝")
        self.assertEqual(fake.calls, [])
        self.assertFalse(os.path.exists(self.paths.marker_file))

    def test_missing_uv_raises_without_marker(self):
        os.remove(self.paths.uv_exe)
        with self.assertRaises(RuntimeError) as raised:
            slim_runtime.install_runtime(self.paths)
        self.assertIn("uv.exe", str(raised.exception))
        self.assertFalse(os.path.exists(self.paths.marker_file))

    def test_missing_core_requirements_raises_without_marker(self):
        os.remove(runtime_deps.profile_file(self.paths, "core"))
        fake = FakePopen()
        with self.assertRaises((FileNotFoundError, RuntimeError)):
            slim_runtime.install_runtime(self.paths, popen=fake)
        self.assertFalse(os.path.exists(self.paths.marker_file))


class LaunchAppTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.paths = slim_runtime.runtime_paths(self._tmp.name)

    def test_launch_app_env_and_flags(self):
        calls = []
        sentinel = object()

        def fake_popen(cmd, **kwargs):
            calls.append((list(cmd), kwargs))
            return sentinel

        launcher = os.path.join(self._tmp.name, "sub", "..", "WhisperTrad.exe")
        with mock.patch.dict(os.environ, {
                "WHISPERTRAD_USER_ROOT": "old-root",
                "WHISPERTRAD_LAUNCHER_EXE": "old-launcher",
                "PYTHONUTF8": "0"}):
            result = slim_runtime.launch_app(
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
        self.assertTrue(flags & slim_runtime.CREATE_NO_WINDOW)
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
            slim_runtime.launch_app(self.paths, popen=fake_popen)
        env = calls[0][1]["env"]
        self.assertEqual(
            env["WHISPERTRAD_LAUNCHER_EXE"],
            os.path.abspath(os.path.join(self.paths.exe_dir,
                                         "WhisperTrad.exe")))

    def test_launch_app_default_launcher_frozen(self):
        calls = []

        def fake_popen(cmd, **kwargs):
            calls.append((list(cmd), kwargs))

        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable",
                                  os.path.join(self._tmp.name, "WhisperTrad.exe")):
            slim_runtime.launch_app(self.paths, popen=fake_popen)
        env = calls[0][1]["env"]
        self.assertEqual(
            env["WHISPERTRAD_LAUNCHER_EXE"],
            os.path.abspath(os.path.join(self._tmp.name, "WhisperTrad.exe")))


class SlimLauncherTest(unittest.TestCase):
    def test_constants_and_description(self):
        self.assertEqual(slim_launcher.MIN_FREE_GB, 2.0)
        text = slim_launcher.DESCRIPTION_TEXT
        self.assertIn("輕量核心環境", text)
        self.assertIn("150 MB", text)
        self.assertIn("毋須預裝 Python", text)
        self.assertIn("新手導覽", text)
        for word in ("Whisper", "SenseVoice", "CPU"):
            self.assertIn(word, text)

    def test_fast_path_launches_without_bootstrap(self):
        paths = SimpleNamespace()
        with mock.patch.object(
                slim_launcher.slim_runtime, "runtime_paths",
                return_value=paths), \
                mock.patch.object(
                    slim_launcher.slim_runtime, "is_runtime_ready",
                    return_value=True) as ready, \
                mock.patch.object(
                    slim_launcher.slim_runtime, "launch_app") as launch, \
                mock.patch.object(
                    slim_launcher, "_run_bootstrap",
                    side_effect=AssertionError("bootstrap must not run")):
            rc = slim_launcher.main([])
        self.assertEqual(rc, 0)
        ready.assert_called_once_with(paths)
        launch.assert_called_once_with(paths)


class DiskSpaceCheckTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def test_default_threshold_is_two_gb(self):
        default = inspect.signature(
            slim_runtime.disk_space_check).parameters["min_gb"].default
        self.assertEqual(default, 2.0)
        under = SimpleNamespace(free=int(1.9 * 1024 ** 3))
        with mock.patch.object(slim_runtime.shutil, "disk_usage",
                               return_value=under):
            ok, free_gb = slim_runtime.disk_space_check(self.tmp)
        self.assertFalse(ok)
        self.assertAlmostEqual(free_gb, 1.9, places=3)
        enough = SimpleNamespace(free=int(2.1 * 1024 ** 3))
        with mock.patch.object(slim_runtime.shutil, "disk_usage",
                               return_value=enough):
            ok, free_gb = slim_runtime.disk_space_check(self.tmp)
        self.assertTrue(ok)
        self.assertAlmostEqual(free_gb, 2.1, places=3)

    def test_enough_space(self):
        usage = SimpleNamespace(free=int(9 * 1024 ** 3))
        with mock.patch.object(slim_runtime.shutil, "disk_usage",
                               return_value=usage):
            ok, free_gb = slim_runtime.disk_space_check(self.tmp, min_gb=8.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(free_gb, 9.0, places=3)

    def test_not_enough_space(self):
        usage = SimpleNamespace(free=int(4 * 1024 ** 3))
        with mock.patch.object(slim_runtime.shutil, "disk_usage",
                               return_value=usage):
            ok, free_gb = slim_runtime.disk_space_check(self.tmp, min_gb=8.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(free_gb, 4.0, places=3)

    def test_missing_dir_uses_existing_parent(self):
        missing = os.path.join(self.tmp, "not", "yet", "created")
        usage = SimpleNamespace(free=int(10 * 1024 ** 3))
        with mock.patch.object(slim_runtime.shutil, "disk_usage",
                               return_value=usage) as mocked:
            ok, free_gb = slim_runtime.disk_space_check(missing)
        mocked.assert_called_once_with(os.path.abspath(self.tmp))
        self.assertTrue(ok)
        self.assertAlmostEqual(free_gb, 10.0, places=3)

    def test_error_returns_false(self):
        with mock.patch.object(slim_runtime.shutil, "disk_usage",
                               side_effect=OSError("boom")):
            self.assertEqual(
                slim_runtime.disk_space_check(self.tmp), (False, 0.0))


class VerifySlimBundleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name
        patcher = mock.patch.object(
            build_slim.verify_bundle, "check_integrity_label",
            return_value=(True, "integrity OK"))
        self.integrity = patcher.start()
        self.addCleanup(patcher.stop)

    def _make_bundle(self, name="slim"):
        out = os.path.join(self.tmp, name)
        for rel in build_slim.REQUIRED_FILES:
            full = os.path.join(out, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(b"x")
        internal = os.path.join(out, "_internal")
        os.makedirs(os.path.join(internal, "PySide6"), exist_ok=True)
        with open(os.path.join(internal, "PySide6", "QtWidgets.pyd"),
                  "wb") as f:
            f.write(b"pyd")
        return out

    def test_required_files_cover_all_profiles_and_runtime_deps(self):
        for profile in runtime_deps.PROFILES:
            self.assertIn(
                os.path.join("requirements",
                             "requirements-%s.txt" % profile),
                build_slim.REQUIRED_FILES)
        self.assertIn(os.path.join("app", "runtime_deps.py"),
                      build_slim.REQUIRED_FILES)
        self.assertNotIn("runtime-requirements.txt",
                         build_slim.REQUIRED_FILES)

    def test_clean_bundle_with_all_six_profiles_passes(self):
        out = self._make_bundle()
        self.assertTrue(build_slim.verify_slim_bundle(out))
        self.integrity.assert_called_once_with(
            os.path.join(out, "WhisperTrad.exe"))

    def test_missing_any_profile_file_fails(self):
        for profile in runtime_deps.PROFILES:
            with self.subTest(profile=profile):
                out = self._make_bundle("missing-%s" % profile)
                os.remove(os.path.join(
                    out, "requirements", "requirements-%s.txt" % profile))
                with self.assertRaises((AssertionError, RuntimeError)):
                    build_slim.verify_slim_bundle(out)

    def test_missing_funasr_cpu_profile_file_fails(self):
        out = self._make_bundle()
        os.remove(os.path.join(
            out, "requirements", "requirements-funasr-cpu.txt"))
        with self.assertRaises((AssertionError, RuntimeError)):
            build_slim.verify_slim_bundle(out)

    def test_internal_torch_dir_fails(self):
        out = self._make_bundle()
        os.makedirs(os.path.join(out, "_internal", "torch"))
        with self.assertRaises((AssertionError, RuntimeError)):
            build_slim.verify_slim_bundle(out)

    def test_internal_forbidden_dir_is_case_insensitive(self):
        out = self._make_bundle()
        os.makedirs(os.path.join(out, "_internal", "NVIDIA"))
        with self.assertRaises((AssertionError, RuntimeError)):
            build_slim.verify_slim_bundle(out)

    def test_internal_nested_forbidden_dir_fails(self):
        out = self._make_bundle()
        os.makedirs(os.path.join(out, "_internal", "nested", "model"))
        with self.assertRaises((AssertionError, RuntimeError)):
            build_slim.verify_slim_bundle(out)

    def test_app_test_file_fails(self):
        out = self._make_bundle()
        with open(os.path.join(out, "app", "test_foo.py"), "w",
                  encoding="utf-8") as f:
            f.write("# test\n")
        with self.assertRaises((AssertionError, RuntimeError)):
            build_slim.verify_slim_bundle(out)

    def test_app_settings_json_fails(self):
        out = self._make_bundle()
        with open(os.path.join(out, "app", "settings.json"), "w",
                  encoding="utf-8") as f:
            f.write("{}")
        with self.assertRaises((AssertionError, RuntimeError)):
            build_slim.verify_slim_bundle(out)

    def test_missing_uv_exe_fails(self):
        out = self._make_bundle()
        os.remove(os.path.join(out, "uv.exe"))
        with self.assertRaises((AssertionError, RuntimeError)):
            build_slim.verify_slim_bundle(out)

    def test_integrity_failure_fails(self):
        out = self._make_bundle()
        self.integrity.return_value = (False, "LOW INTEGRITY")
        with self.assertRaises((AssertionError, RuntimeError)):
            build_slim.verify_slim_bundle(out)

    def test_zip_requires_every_required_file(self):
        out = self._make_bundle("zip-missing")
        os.remove(os.path.join(
            out, "requirements", "requirements-funasr-cpu.txt"))
        zip_path = os.path.join(self.tmp, "broken.zip")
        with self.assertRaises(SystemExit):
            build_slim.zip_slim_bundle(out, zip_path)
        self.assertFalse(os.path.exists(zip_path))

    def test_main_builds_clean_layout_and_zip(self):
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, "packaging"))
        os.makedirs(os.path.join(repo, "assets"))
        profile_contents = {}
        for profile in runtime_deps.PROFILES:
            content = ("numpy==1.0\n" if profile == "core"
                       else "# %s\n" % profile)
            profile_contents[profile] = content
            with open(os.path.join(
                    repo, "packaging", "requirements-%s.txt" % profile),
                    "w", encoding="utf-8") as f:
                f.write(content)
        with open(os.path.join(repo, "assets", "whispertrad.ico"), "wb") as f:
            f.write(b"ico")
        for name in ("whispertrad.py", "settings_gui.py", "runtime_deps.py",
                     "helper.py", "test_ignore.py"):
            with open(os.path.join(repo, name), "w", encoding="utf-8") as f:
                f.write("# %s\n" % name)
        uv = os.path.join(self.tmp, "tools", "uv.exe")
        os.makedirs(os.path.dirname(uv))
        with open(uv, "wb") as f:
            f.write(b"uv")
        dist = os.path.join(self.tmp, "dist")
        os.makedirs(os.path.join(dist, "WhisperTrad", "old"))
        sibling = os.path.join(dist, "keep.txt")
        with open(sibling, "w", encoding="utf-8") as f:
            f.write("keep")
        workpath = os.path.join(self.tmp, "work")
        zip_path = os.path.join(self.tmp, "WhisperTrad-slim.zip")
        calls = []

        def fake_runner(cmd, **kwargs):
            calls.append((list(cmd), kwargs))
            out = os.path.join(cmd[cmd.index("--distpath") + 1],
                               "WhisperTrad")
            os.makedirs(os.path.join(out, "_internal", "PySide6"),
                        exist_ok=True)
            with open(os.path.join(out, "WhisperTrad.exe"), "wb") as f:
                f.write(b"MZ")

        def fake_write_stamp(path, *args, **kwargs):
            stamp_path = (os.path.join(path, "build.json")
                          if os.path.isdir(path) else path)
            with open(stamp_path, "w", encoding="utf-8") as f:
                json.dump({"commit": "fake"}, f)
            return {"commit": "fake"}

        with mock.patch.object(build_slim, "REPO", repo), \
                mock.patch.object(build_slim.build_stamp, "write_stamp",
                                  side_effect=fake_write_stamp), \
                contextlib.redirect_stdout(io.StringIO()):
            build_slim.main(
                ["--distpath", dist, "--workpath", workpath,
                 "--uv-exe", uv, "--zip", zip_path],
                runner=fake_runner)

        self.assertEqual(len(calls), 1)
        cmd, kwargs = calls[0]
        self.assertIn("packaging/WhisperTradSlim.spec", cmd)
        self.assertEqual(cmd[cmd.index("--distpath") + 1], dist)
        self.assertEqual(cmd[cmd.index("--workpath") + 1], workpath)
        self.assertEqual(kwargs["creationflags"], build_slim.CREATE_NO_WINDOW)
        self.assertTrue(kwargs["check"])
        self.assertEqual(kwargs["cwd"], repo)
        self.assertTrue(os.path.isfile(sibling))

        out = os.path.join(dist, "WhisperTrad")
        self.assertFalse(os.path.exists(os.path.join(out, "old")))
        self.assertTrue(os.path.isfile(os.path.join(out, "uv.exe")))
        self.assertFalse(os.path.exists(
            os.path.join(out, "runtime-requirements.txt")))
        for profile in runtime_deps.PROFILES:
            dst = os.path.join(
                out, "requirements", "requirements-%s.txt" % profile)
            self.assertTrue(os.path.isfile(dst), dst)
            with open(dst, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), profile_contents[profile])
        self.assertTrue(os.path.isfile(
            os.path.join(out, "app", "whispertrad.py")))
        self.assertTrue(os.path.isfile(
            os.path.join(out, "app", "settings_gui.py")))
        self.assertTrue(os.path.isfile(
            os.path.join(out, "app", "helper.py")))
        runtime_deps_dst = os.path.join(out, "app", "runtime_deps.py")
        self.assertTrue(os.path.isfile(runtime_deps_dst))
        with open(runtime_deps_dst, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "# runtime_deps.py\n")
        self.assertFalse(os.path.exists(
            os.path.join(out, "app", "test_ignore.py")))
        self.assertTrue(os.path.isfile(
            os.path.join(out, "app", "assets", "whispertrad.ico")))
        with open(os.path.join(out, "settings.json"), "r",
                  encoding="utf-8") as f:
            settings = json.load(f)
        self.assertEqual(settings, build_slim.SETTINGS)
        self.assertFalse(settings["general"]["onboarding_completed"])
        self.assertTrue(os.path.isfile(os.path.join(out, "build.json")))

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = set(zf.namelist())
        self.assertIn("WhisperTrad/WhisperTrad.exe", names)
        self.assertIn("WhisperTrad/uv.exe", names)
        self.assertIn("WhisperTrad/app/whispertrad.py", names)
        self.assertIn("WhisperTrad/app/runtime_deps.py", names)
        for profile in runtime_deps.PROFILES:
            self.assertIn(
                "WhisperTrad/requirements/requirements-%s.txt" % profile,
                names)
        self.assertFalse(any("test_ignore.py" in name for name in names))

    def test_main_rejects_missing_profile_file(self):
        repo = os.path.join(self.tmp, "repo-missing-profile")
        os.makedirs(os.path.join(repo, "packaging"))
        for profile in runtime_deps.PROFILES:
            if profile == "funasr-cpu":
                continue
            with open(os.path.join(
                    repo, "packaging", "requirements-%s.txt" % profile),
                    "w", encoding="utf-8") as f:
                f.write("x\n")
        uv = os.path.join(self.tmp, "tools", "uv.exe")
        os.makedirs(os.path.dirname(uv), exist_ok=True)
        with open(uv, "wb") as f:
            f.write(b"uv")
        runner = mock.Mock(side_effect=AssertionError("runner must not run"))
        with mock.patch.object(build_slim, "REPO", repo):
            with self.assertRaises(SystemExit) as raised:
                build_slim.main(["--uv-exe", uv], runner=runner)
        self.assertIn("requirements-funasr-cpu.txt", str(raised.exception))
        runner.assert_not_called()

    def test_main_rejects_missing_uv(self):
        with self.assertRaises(SystemExit):
            build_slim.main(
                ["--uv-exe", os.path.join(self.tmp, "missing-uv.exe")])


if __name__ == "__main__":
    unittest.main()
