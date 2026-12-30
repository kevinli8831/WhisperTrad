# Tests for the transcriber module. Routing/fallback/label logic is exercised
# through the module's public interface with fake engine adapters — no GPU,
# no mic, no faster-whisper/funasr import.
import copy
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

import model_resolution as mr
import settings as settings_mod
from transcriber import Transcriber, nvidia_bin_dirs


def make_cfg(preset, language="auto"):
    cfg = copy.deepcopy(settings_mod.DEFAULTS)
    cfg["model"]["preset"] = preset
    cfg["language"] = language
    return cfg


@contextmanager
def isolated_models_dir(with_cantonese=True):
    """Patch paths.models_dir to a fresh temp dir, off the real `.models/`.

    Yields the expected local whisper-small-cantonese path. With
    with_cantonese=False the temp models dir stays empty, matching a clean CI
    checkout with no local checkpoint.
    """
    with tempfile.TemporaryDirectory() as d:
        local = os.path.join(d, "whisper-small-cantonese")
        if with_cantonese:
            os.makedirs(local)
        with mock.patch.object(mr.paths, "models_dir", return_value=d):
            yield local


class FakeWhisper:
    """Stand-in for a faster-whisper model."""
    def __init__(self, text="whisper text", language="en", raise_once=None):
        self.text = text
        self.language = language
        self.calls = []
        self.raise_once = raise_once

    def transcribe(self, path, vad_filter=True, language=None,
                   initial_prompt=None, hotwords=None,
                   beam_size=None, temperature=None):
        self.calls.append({
            "path": path,
            "language": language,
            "initial_prompt": initial_prompt,
            "hotwords": hotwords,
            "beam_size": beam_size,
            "temperature": temperature,
        })
        if self.raise_once is not None and len(self.calls) <= self.raise_once:
            raise IndexError("no language tokens")
        segs = [SimpleNamespace(text=self.text)]
        return segs, SimpleNamespace(language=self.language)


class FakeSense:
    """Stand-in for a funasr SenseVoice model."""
    def __init__(self, raw):
        self.raw = raw
        self.calls = []

    def generate(self, input=None, language="auto", use_itn=True):
        self.calls.append({"input": input, "language": language})
        if isinstance(self.raw, Exception):
            raise self.raw
        return [{"text": self.raw}]


def make_transcriber(sense=None, whisper=None):
    loaded = []
    if whisper is None:
        whisper = FakeWhisper()

    def whisper_loader(source, device, compute_type):
        loaded.append((source, device, compute_type))
        return whisper

    sense_loader = (lambda: sense) if sense is not None else (lambda: FakeSense(""))
    tr = Transcriber(mr,
                     whisper_loader=whisper_loader,
                     sensevoice_loader=sense_loader)
    return tr, loaded, whisper


class WhisperEngineTest(unittest.TestCase):
    def test_whisper_preset_returns_text_language_and_label(self):
        tr, loaded, whisper = make_transcriber()
        t = tr.transcribe("x.wav", make_cfg("whisper-small"))
        self.assertEqual(t.text, "whisper text")
        self.assertEqual(t.language, "en")
        self.assertEqual(t.backend_label, "Whisper small")
        self.assertEqual(t.backend_key, "whisper")
        self.assertEqual(loaded, [("small", "cuda", "auto")])

    def test_whisper_turbo_label_carries_size(self):
        tr, _, _ = make_transcriber()
        t = tr.transcribe("x.wav", make_cfg("whisper-turbo"))
        self.assertEqual(t.backend_label, "Whisper large-v3-turbo")

    def test_whisper_accepts_numpy_array(self):
        import numpy as np
        fake_audio = np.array([0.1, 0.2], dtype=np.float32)
        tr, _, whisper = make_transcriber()
        t = tr.transcribe(fake_audio, make_cfg("whisper-small"))
        self.assertEqual(t.text, "whisper text")
        self.assertIs(whisper.calls[0]["path"], fake_audio)


    def test_whisper_index_error_retries_with_zh(self):
        whisper = FakeWhisper(text="文", language="zh", raise_once=1)
        tr, _, _ = make_transcriber(whisper=whisper)
        t = tr.transcribe("x.wav", make_cfg("whisper-small"))
        self.assertEqual(t.text, "文")
        self.assertIsNone(whisper.calls[0]["language"])
        self.assertEqual(whisper.calls[1]["language"], "zh")

    def test_whisper_remembers_no_lang_detect_and_skips_auto_retry(self):
        whisper = FakeWhisper(text="文", language="zh", raise_once=1)
        tr, _, _ = make_transcriber(whisper=whisper)
        tr.transcribe("a.wav", make_cfg("whisper-small"))
        tr.transcribe("b.wav", make_cfg("whisper-small"))
        self.assertEqual([c["language"] for c in whisper.calls],
                         [None, "zh", "zh"])

    def test_whisper_honours_configured_language(self):
        whisper = FakeWhisper(text="hello", language="en")
        tr, _, _ = make_transcriber(whisper=whisper)
        tr.transcribe("a.wav", make_cfg("whisper-small", language="en"))
        tr.transcribe("b.wav", make_cfg("whisper-small", language="zh-TW"))
        tr.transcribe("c.wav", make_cfg("whisper-small", language="yue"))
        self.assertEqual([c["language"] for c in whisper.calls],
                         ["en", "zh", "yue"])

    def test_whisper_forwards_prompt_and_hotwords_when_non_empty(self):
        whisper = FakeWhisper(text="語音 model", language="zh")
        tr, _, _ = make_transcriber(whisper=whisper)
        cfg = make_cfg("whisper-small")
        cfg["model"]["initial_prompt"] = "  廣東話混英文：model, bug  "
        cfg["model"]["hotwords"] = "  model build  "
        tr.transcribe("a.wav", cfg)
        self.assertEqual(whisper.calls[0]["initial_prompt"],
                         "廣東話混英文：model, bug")
        self.assertEqual(whisper.calls[0]["hotwords"], "model build")

    def test_whisper_omits_blank_prompt_and_hotwords(self):
        whisper = FakeWhisper(text="ok", language="en")
        tr, _, _ = make_transcriber(whisper=whisper)
        cfg = make_cfg("whisper-small")
        cfg["model"]["initial_prompt"] = "   "
        cfg["model"]["hotwords"] = ""
        tr.transcribe("a.wav", cfg)
        self.assertIsNone(whisper.calls[0]["initial_prompt"])
        self.assertIsNone(whisper.calls[0]["hotwords"])

    def test_model_pool_caches_the_whisper_model(self):
        tr, loaded, _ = make_transcriber()
        tr.transcribe("a.wav", make_cfg("whisper-small"))
        tr.transcribe("b.wav", make_cfg("whisper-small"))
        self.assertEqual(loaded, [("small", "cuda", "auto")])


class SenseVoiceEngineTest(unittest.TestCase):
    def test_sensevoice_strips_tags_and_bom(self):
        sense = FakeSense("<|zh|><|NEUTRAL|><|Speech|><|woitn|>\uFEFF佢好 好")
        tr, _, _ = make_transcriber(sense=sense)
        t = tr.transcribe("x.wav", make_cfg("sensevoice"))
        self.assertEqual(t.text, "佢好 好")
        self.assertEqual(t.language, "zh-CN")
        self.assertEqual(t.backend_label, "SenseVoice")
        self.assertEqual(t.backend_key, "sensevoice")

    def test_sensevoice_without_tag_uses_requested_language(self):
        sense = FakeSense("你好")
        tr, _, _ = make_transcriber(sense=sense)
        t = tr.transcribe("x.wav", make_cfg("sensevoice", language="yue"))
        self.assertEqual(t.language, "yue")

    def test_sensevoice_empty_output_yields_empty_text(self):
        sense = FakeSense("")
        tr, _, _ = make_transcriber(sense=sense)
        t = tr.transcribe("x.wav", make_cfg("sensevoice"))
        self.assertEqual(t.text, "")
        self.assertEqual(t.language, "")

    def test_sensevoice_accepts_numpy_array(self):
        import numpy as np
        fake_audio = np.array([0.1, 0.2], dtype=np.float32)
        sense = FakeSense("<|yue|>早晨")
        tr, _, _ = make_transcriber(sense=sense)
        t = tr.transcribe(fake_audio, make_cfg("sensevoice"))
        self.assertEqual(t.text, "早晨")
        self.assertIs(sense.calls[0]["input"], fake_audio)


    def test_default_loader_raises_when_frozen_and_snapshot_missing(self):
        tr = Transcriber(mr)
        with mock.patch("sys.frozen", True, create=True), \
                mock.patch.object(tr, "_sensevoice_dir", return_value=""), \
                mock.patch.dict("sys.modules", {"funasr": mock.MagicMock()}), \
                self.assertRaises(FileNotFoundError):
            tr._get_sensevoice()

    def test_default_loader_uses_local_snapshot_when_frozen(self):
        tr = Transcriber(mr)
        loaded = {}
        with mock.patch("sys.frozen", True, create=True), \
                mock.patch.object(tr, "_sensevoice_dir", return_value="C:\\sv"), \
                mock.patch.dict("sys.modules", {
                    "funasr": mock.MagicMock(
                        AutoModel=lambda **kw: loaded.update(kw) or object())}):
            tr._get_sensevoice()
        self.assertEqual(loaded["model"], "C:\\sv")
        self.assertNotIn("trust_remote_code", loaded)


class AutoRoutingTest(unittest.TestCase):
    def test_auto_english_routes_to_whisper(self):
        sense = FakeSense("<|en|>good morning")
        whisper = FakeWhisper(text="good morning", language="en")
        tr, loaded, _ = make_transcriber(sense=sense, whisper=whisper)
        with isolated_models_dir() as expected_local:
            t = tr.transcribe("x.wav", make_cfg("auto"))
        self.assertEqual(t.text, "good morning")
        self.assertEqual(t.backend_label, "Whisper small (Cantonese)")
        self.assertEqual(loaded, [(expected_local, "cuda", "auto")])

    def test_auto_non_english_stays_on_sensevoice(self):
        sense = FakeSense("<|yue|>佢好")
        tr, loaded, _ = make_transcriber(sense=sense)
        t = tr.transcribe("x.wav", make_cfg("auto"))
        self.assertEqual(t.text, "佢好")
        self.assertEqual(t.backend_label, "SenseVoice")
        self.assertEqual(loaded, [])


class FallbackTest(unittest.TestCase):
    def test_funasr_failure_falls_back_to_bundled_whisper(self):
        sense = FakeSense(OSError("boom"))
        whisper = FakeWhisper(text="fallback", language="en")
        tr, loaded, _ = make_transcriber(sense=sense, whisper=whisper)
        with isolated_models_dir() as expected_local:
            t = tr.transcribe("x.wav", make_cfg("sensevoice"))
        self.assertEqual(t.text, "fallback")
        self.assertEqual(t.backend_label, "Whisper small (Cantonese)")
        self.assertEqual(loaded, [(expected_local, "cuda", "auto")])

    def test_auto_failure_falls_back_to_bundled_whisper(self):
        sense = FakeSense(OSError("boom"))
        whisper = FakeWhisper(text="fallback", language="en")
        tr, loaded, _ = make_transcriber(sense=sense, whisper=whisper)
        with isolated_models_dir() as expected_local:
            t = tr.transcribe("x.wav", make_cfg("auto"))
        self.assertEqual(t.text, "fallback")
        self.assertEqual(t.backend_label, "Whisper small (Cantonese)")
        self.assertEqual(loaded, [(expected_local, "cuda", "auto")])

    def test_funasr_failure_without_local_model_falls_back_to_hf_small(self):
        """Clean CI checkout (no .models/): FunASR failure falls back to the
        HF `small` size instead of a local Cantonese checkpoint."""
        sense = FakeSense(OSError("boom"))
        whisper = FakeWhisper(text="fallback", language="en")
        tr, loaded, _ = make_transcriber(sense=sense, whisper=whisper)
        with isolated_models_dir(with_cantonese=False) as local:
            self.assertFalse(os.path.isdir(local))
            self.assertEqual(mr.engine_fallback_source(), "small")
            t = tr.transcribe("x.wav", make_cfg("sensevoice"))
        self.assertEqual(t.text, "fallback")
        self.assertEqual(t.backend_label, "Whisper small")
        self.assertEqual(loaded, [("small", "cuda", "auto")])

    def test_missing_whisper_dir_routes_to_sensevoice(self):
        """A whisper source whose local dir is gone (deleted out-of-band)
        routes the dictation to bundled SenseVoice instead of dying."""
        sense = FakeSense("<|yue|>\uFEFF佢好")
        tr, loaded, _ = make_transcriber(sense=sense, whisper=FakeWhisper())
        cfg = make_cfg("whisper-large-v2-cantonese")
        with tempfile.TemporaryDirectory() as d:
            missing = os.path.join(d, "gone", "checkpoint")
            with mock.patch.object(
                    mr, "resolve_whisper_source", return_value=missing), \
                    mock.patch.object(tr, "_whisper_models", {}):
                t = tr.transcribe("x.wav", cfg)
        self.assertEqual(t.text, "佢好")
        self.assertEqual(t.backend_label, "SenseVoice")
        self.assertEqual(loaded, [])


class WarmupTest(unittest.TestCase):
    def test_warmup_funasr_loads_sensevoice_only(self):
        sense = FakeSense("")
        tr, loaded, _ = make_transcriber(sense=sense)
        tr.warmup(make_cfg("sensevoice"))
        self.assertEqual(len(sense.calls), 0)  # model built, not yet generated
        self.assertEqual(loaded, [])

    def test_warmup_whisper_loads_the_preset_source(self):
        tr, loaded, _ = make_transcriber()
        tr.warmup(make_cfg("whisper-turbo"))
        self.assertEqual(loaded, [("large-v3-turbo", "cuda", "auto")])

    def test_warmup_auto_loads_both(self):
        sense = FakeSense("")
        tr, loaded, _ = make_transcriber(sense=sense)
        with isolated_models_dir() as expected_local:
            tr.warmup(make_cfg("auto"))
        self.assertEqual(loaded, [(expected_local, "cuda", "auto")])


class WarmupDictationRaceTest(unittest.TestCase):
    """Startup warms the model on a background thread; a dictation landing
    mid-load must share that load, not start a second one (double CUDA load,
    double VRAM). One blocking loader call pins it: the second caller waits
    for the pool lock and then hits the cache."""

    def test_warmup_and_transcribe_load_the_model_once(self):
        import threading
        import time
        calls = []
        entered = threading.Event()
        release = threading.Event()

        def slow_whisper_loader(source, device, compute_type):
            calls.append((source, device, compute_type))
            entered.set()
            release.wait(5)
            return FakeWhisper()

        tr = Transcriber(mr,
                         whisper_loader=slow_whisper_loader,
                         sensevoice_loader=lambda: FakeSense(""))

        errors = []

        def run(fn):
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - surfaced below
                errors.append(e)

        warm = threading.Thread(
            target=run, args=(lambda: tr.warmup(make_cfg("whisper-small")),))
        warm.start()
        self.assertTrue(entered.wait(5), "warmup never reached the loader")

        dictate = threading.Thread(
            target=run,
            args=(lambda: tr.transcribe("x.wav", make_cfg("whisper-small")),))
        dictate.start()
        time.sleep(0.2)  # let the dictation thread reach the pool mid-load
        release.set()
        warm.join(10)
        dictate.join(10)

        self.assertEqual(errors, [])
        self.assertEqual(calls, [("small", "cuda", "auto")])

    def test_warming_up_flag_tracks_warmup_lifecycle(self):
        import threading
        entered = threading.Event()
        release = threading.Event()

        def slow_loader(source, device, compute_type):
            entered.set()
            release.wait(5)
            return FakeWhisper()

        tr = Transcriber(mr, whisper_loader=slow_loader,
                         sensevoice_loader=lambda: FakeSense(""))
        self.assertFalse(tr.warming_up)
        t = threading.Thread(
            target=lambda: tr.warmup(make_cfg("whisper-small")))
        t.start()
        try:
            self.assertTrue(entered.wait(5))
            self.assertTrue(tr.warming_up)
        finally:
            release.set()
            t.join(5)
        self.assertFalse(tr.warming_up)


class TranscribePreviewTest(unittest.TestCase):
    def test_preview_returns_none_when_model_not_cached(self):
        whisper = FakeWhisper(text="should not run", language="zh")
        tr, loaded, _ = make_transcriber(whisper=whisper)
        self.assertIsNone(tr.transcribe_preview("x.wav", make_cfg("whisper-small")))
        self.assertEqual(loaded, [])

    def test_preview_returns_none_while_warming_up(self):
        tr, _, whisper = make_transcriber()
        tr.transcribe("x.wav", make_cfg("whisper-small"))
        tr._warming_count = 1
        self.assertIsNone(tr.transcribe_preview("x.wav", make_cfg("whisper-small")))
        self.assertEqual(len(whisper.calls), 1)

    def test_preview_returns_none_when_infer_lock_busy(self):
        tr, _, whisper = make_transcriber()
        tr.transcribe("x.wav", make_cfg("whisper-small"))
        with tr._infer_lock:
            self.assertIsNone(tr.transcribe_preview("x.wav", make_cfg("whisper-small")))
        self.assertEqual(len(whisper.calls), 1)

    def test_preview_runs_using_cached_model_when_idle(self):
        whisper = FakeWhisper(text="語音 model", language="zh")
        tr, _, _ = make_transcriber(whisper=whisper)
        tr.transcribe("a.wav", make_cfg("whisper-small"))
        t = tr.transcribe_preview("b.wav", make_cfg("whisper-small"))
        self.assertIsNotNone(t)
        self.assertEqual(t.text, "語音 model")
        self.assertEqual(len(whisper.calls), 2)
        self.assertIsNone(whisper.calls[0]["beam_size"])
        self.assertEqual(whisper.calls[1]["beam_size"], 1)
        self.assertEqual(whisper.calls[1]["temperature"], 0.0)


class NvidiaBinDirsTest(unittest.TestCase):
    def test_dev_points_at_site_packages_nvidia(self):
        """Non-venv dev DLL dirs live under sys.prefix/site-packages/nvidia."""
        site = os.path.join("C:", os.sep, "Python310", "Lib", "site-packages")
        with mock.patch.object(sys, "frozen", False, create=True), \
                mock.patch.object(sys, "prefix", r"C:\Python310"), \
                mock.patch.object(sys, "base_prefix", r"C:\Python310"):
            dirs = nvidia_bin_dirs()
        self.assertEqual(dirs, [
            os.path.join(site, "nvidia", "cublas", "bin"),
            os.path.join(site, "nvidia", "cudnn", "bin"),
            os.path.join(site, "nvidia", "cuda_nvrtc", "bin"),
        ])

    def test_venv_prefers_sys_prefix_nvidia_dirs(self):
        """In a venv with nvidia packages, use sys.prefix/site-packages."""
        venv = os.path.join("C:", os.sep, "app", "runtime", "venv")
        base = os.path.join("C:", os.sep, "Python310")
        site = os.path.join(venv, "Lib", "site-packages")
        existing = {
            os.path.join(site, "nvidia", "cublas", "bin"),
            os.path.join(site, "nvidia", "cudnn", "bin"),
            os.path.join(site, "nvidia", "cuda_nvrtc", "bin"),
        }
        with mock.patch.object(sys, "frozen", False, create=True), \
                mock.patch.object(sys, "prefix", venv), \
                mock.patch.object(sys, "base_prefix", base), \
                mock.patch.object(os.path, "isdir",
                                  side_effect=lambda p: p in existing):
            dirs = nvidia_bin_dirs()
        self.assertEqual(dirs, [
            os.path.join(site, "nvidia", "cublas", "bin"),
            os.path.join(site, "nvidia", "cudnn", "bin"),
            os.path.join(site, "nvidia", "cuda_nvrtc", "bin"),
        ])

    def test_venv_falls_back_to_base_prefix_when_prefix_has_no_nvidia(self):
        """A venv without nvidia dirs falls back to sys.base_prefix."""
        venv = os.path.join("C:", os.sep, "app", "runtime", "venv")
        base = os.path.join("C:", os.sep, "Python310")
        base_site = os.path.join(base, "Lib", "site-packages")
        existing = {
            os.path.join(base_site, "nvidia", "cublas", "bin"),
            os.path.join(base_site, "nvidia", "cudnn", "bin"),
            os.path.join(base_site, "nvidia", "cuda_nvrtc", "bin"),
        }
        with mock.patch.object(sys, "frozen", False, create=True), \
                mock.patch.object(sys, "prefix", venv), \
                mock.patch.object(sys, "base_prefix", base), \
                mock.patch.object(os.path, "isdir",
                                  side_effect=lambda p: p in existing):
            dirs = nvidia_bin_dirs()
        self.assertEqual(dirs, [
            os.path.join(base_site, "nvidia", "cublas", "bin"),
            os.path.join(base_site, "nvidia", "cudnn", "bin"),
            os.path.join(base_site, "nvidia", "cuda_nvrtc", "bin"),
        ])

    def test_frozen_points_at_bundle_nvidia(self):
        """A frozen build points at the _internal nvidia DLL dirs, not site-packages."""
        meipass = os.path.join("C:", os.sep, "pkg", "_internal")
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", meipass, create=True):
            dirs = nvidia_bin_dirs()
        site = os.path.join(sys.base_prefix, "Lib", "site-packages")
        self.assertNotIn(os.path.join(site, "nvidia", "cublas", "bin"), dirs)
        self.assertEqual(dirs, [
            os.path.join(meipass, "nvidia", "cublas", "bin"),
            os.path.join(meipass, "nvidia", "cudnn", "bin"),
            os.path.join(meipass, "nvidia", "cuda_nvrtc", "bin"),
        ])


class ComputeTypeFallbackTest(unittest.TestCase):
    def test_keeps_supported_cuda_compute_type(self):
        from transcriber import resolve_compute_type
        got = resolve_compute_type(
            "cuda", "int8_float16",
            supported_getter=lambda dev: {"int8_float16", "float16", "int8"})
        self.assertEqual(got, "int8_float16")

    def test_falls_back_when_cuda_rejects_int8_float16(self):
        from transcriber import resolve_compute_type
        logs = []
        # Pascal-style set (no float16 / int8_float16)
        got = resolve_compute_type(
            "cuda", "int8_float16",
            supported_getter=lambda dev: {"int8_float32", "int8", "float32"},
            log=logs.append)
        self.assertEqual(got, "int8_float32")
        self.assertTrue(any("falling back" in m for m in logs))

    def test_cpu_skips_cuda_query(self):
        from transcriber import resolve_compute_type
        called = []
        got = resolve_compute_type(
            "cpu", "int8", supported_getter=lambda dev: called.append(dev))
        self.assertEqual(got, "int8")
        self.assertEqual(called, [])

    def test_query_error_keeps_requested_type(self):
        from transcriber import resolve_compute_type

        def boom(dev):
            raise RuntimeError("no cuda")

        self.assertEqual(
            resolve_compute_type("cuda", "int8_float16", supported_getter=boom),
            "int8_float16")

    def test_auto_prefers_int8_float16_on_cuda(self):
        from transcriber import resolve_compute_type
        logs = []
        got = resolve_compute_type(
            "cuda", "auto",
            supported_getter=lambda dev: {"float16", "int8_float16", "int8"},
            log=logs.append)
        self.assertEqual(got, "int8_float16")
        self.assertTrue(any("auto -> 'int8_float16'" in m for m in logs))

    def test_auto_falls_back_on_pascal_cuda(self):
        from transcriber import resolve_compute_type
        got = resolve_compute_type(
            "cuda", "auto",
            supported_getter=lambda dev: {"int8_float32", "int8", "float32"})
        self.assertEqual(got, "int8_float32")

    def test_auto_cuda_query_error_or_empty_falls_back_to_float16(self):
        from transcriber import resolve_compute_type

        def boom(dev):
            raise RuntimeError("no cuda")

        self.assertEqual(
            resolve_compute_type("cuda", "auto", supported_getter=boom),
            "float16")
        self.assertEqual(
            resolve_compute_type("cuda", "auto", supported_getter=lambda dev: set()),
            "float16")

    def test_auto_on_cpu_returns_int8(self):
        from transcriber import resolve_compute_type
        called = []
        self.assertEqual(
            resolve_compute_type("cpu", "auto", supported_getter=lambda dev: called.append(dev)),
            "int8")
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
