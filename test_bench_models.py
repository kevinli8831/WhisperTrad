"""tools/bench_models.py 嘅 VRAM 量度單元測試（完全離線，唔需要 GPU）。

用假 sampler / 假 nvidia-smi 回報覆蓋正向、邊界同無 GPU 情況，
另外用 mock Transcriber 驗證 main 輸出 row 用新嘅 format_vram_mb。
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import types
import unittest
import wave
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
_SPEC = importlib.util.spec_from_file_location(
    "tools_bench_models", os.path.join(_HERE, "tools", "bench_models.py"))
bench_models = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bench_models)


class FakeSampler:
    """假 sampler：記錄 start/stop 次序，並喺 start 時提供預設樣本。"""

    def __init__(self, samples=None, events=None):
        self.samples = []
        self._samples = list(samples or [])
        self.events = events if events is not None else []
        self.started = False
        self.stop_calls = 0

    def start(self):
        self.started = True
        self.events.append("start")
        self.samples.extend(self._samples)

    def stop(self):
        self.stop_calls += 1
        self.events.append("stop")


class MeasureVramDeltaTest(unittest.TestCase):
    def test_peak_above_baseline_is_delta(self):
        events = []
        sampler = FakeSampler(samples=[1000, 1450, 2300, 1800],
                              events=events)

        def run_fn():
            events.append("run")

        delta = bench_models._measure_vram_delta(
            run_fn, sample_fn=lambda: 1000, sampler_cls=lambda: sampler)

        self.assertEqual(delta, 1300)
        self.assertEqual(bench_models.format_vram_mb(delta), "1300MB")
        self.assertEqual(events, ["start", "run", "stop"])
        self.assertTrue(sampler.started)
        self.assertEqual(sampler.stop_calls, 1)

    def test_peak_not_above_baseline_clamps_to_zero(self):
        sampler = FakeSampler(samples=[1000, 950])
        delta = bench_models._measure_vram_delta(
            lambda: None, sample_fn=lambda: 1000,
            sampler_cls=lambda: sampler)

        self.assertEqual(delta, 0)
        self.assertEqual(bench_models.format_vram_mb(delta), "0MB")

    def test_run_fn_exception_still_stops_sampler_and_propagates(self):
        events = []
        sampler = FakeSampler(samples=[1000, 1200], events=events)

        def run_fn():
            events.append("run")
            raise ValueError("boom")

        with self.assertRaisesRegex(ValueError, "boom"):
            bench_models._measure_vram_delta(
                run_fn, sample_fn=lambda: 1000,
                sampler_cls=lambda: sampler)

        self.assertEqual(events, ["start", "run", "stop"])
        self.assertEqual(sampler.stop_calls, 1)

    def _assert_unavailable(self, exc):
        calls = []
        sampler_factory = mock.Mock(
            side_effect=AssertionError("baseline 失敗時唔應該開 sampler"))

        def run_fn():
            calls.append("run")

        delta = bench_models._measure_vram_delta(
            run_fn, sample_fn=mock.Mock(side_effect=exc),
            sampler_cls=sampler_factory)

        self.assertIsNone(delta)
        self.assertEqual(bench_models.format_vram_mb(delta), "N/A")
        self.assertEqual(calls, ["run"])
        sampler_factory.assert_not_called()

    def test_missing_nvidia_smi_returns_none_and_formats_na(self):
        self._assert_unavailable(FileNotFoundError("nvidia-smi"))

    def test_nvidia_smi_error_returns_none_and_formats_na(self):
        self._assert_unavailable(RuntimeError("nvidia-smi failed"))

    def test_empty_samples_returns_none_and_formats_na(self):
        sampler = FakeSampler(samples=[])
        calls = []
        delta = bench_models._measure_vram_delta(
            lambda: calls.append("run"), sample_fn=lambda: 1000,
            sampler_cls=lambda: sampler)

        self.assertIsNone(delta)
        self.assertEqual(bench_models.format_vram_mb(delta), "N/A")
        self.assertEqual(calls, ["run"])
        self.assertEqual(sampler.stop_calls, 1)

    def test_default_seam_reuses_measure_vram_helpers(self):
        sampler = FakeSampler(samples=[1000, 1450])
        with mock.patch.object(
                bench_models.measure_vram, "_memory_used_mib",
                return_value=1000), \
                mock.patch.object(
                    bench_models.measure_vram, "_Sampler",
                    return_value=sampler):
            delta = bench_models._measure_vram_delta(lambda: None)

        self.assertEqual(delta, 450)


class MainVramOutputTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.addCleanup(self._tmp.cleanup)
        clip = os.path.join(self.tmp, "clip.wav")
        with wave.open(clip, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x00" * 1600)
        self.clip = clip

    def _run_main(self, vram_delta):
        transcript = types.SimpleNamespace(text="hello")
        fake_transcriber = mock.MagicMock()
        fake_transcriber.return_value.transcribe.return_value = transcript
        out_path = os.path.join(self.tmp, "results.txt")
        argv = ["bench_models.py", "--clips", self.tmp,
                "--presets", "whisper-small", "--out", out_path]
        stdout = io.StringIO()

        def fake_measure(run_fn, *args, **kwargs):
            run_fn()
            return vram_delta

        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(
                    bench_models, "_normalize_audio",
                    side_effect=lambda p: p), \
                mock.patch.object(
                    bench_models, "_audio_seconds", return_value=2.0), \
                mock.patch.object(
                    bench_models, "Transcriber", fake_transcriber), \
                mock.patch.object(
                    bench_models, "_measure_vram_delta",
                    side_effect=fake_measure) as measure, \
                mock.patch.object(
                    bench_models, "format_vram_mb",
                    wraps=bench_models.format_vram_mb) as fmt, \
                contextlib.redirect_stdout(stdout):
            rc = bench_models.main()
        return rc, stdout.getvalue(), out_path, measure, fmt

    def test_main_row_uses_format_vram_mb(self):
        rc, stdout, out_path, measure, fmt = self._run_main(1234)

        self.assertEqual(rc, 0)
        self.assertIn("vram=1234MB", stdout)
        self.assertIn("hello", stdout)
        with open(out_path, encoding="utf-8") as f:
            table = f.read()
        self.assertIn("vram=1234MB", table)
        measure.assert_called_once()
        fmt.assert_any_call(1234)

    def test_main_row_formats_na_when_vram_unavailable(self):
        rc, stdout, out_path, _measure, _fmt = self._run_main(None)

        self.assertEqual(rc, 0)
        self.assertIn("vram=N/A", stdout)
        self.assertNotIn("vram=0MB", stdout)
        with open(out_path, encoding="utf-8") as f:
            table = f.read()
        self.assertIn("vram=N/A", table)


class NoLegacyTorchVramTest(unittest.TestCase):
    def test_bench_models_no_longer_calls_torch_cuda_max_memory_allocated(self):
        path = os.path.join(_HERE, "tools", "bench_models.py")
        with open(path, encoding="utf-8") as f:
            source = f.read()

        self.assertNotIn("max_memory_allocated", source)
        self.assertNotIn("torch.cuda", source)
        self.assertIn("format_vram_mb", source)


if __name__ == "__main__":
    unittest.main()
