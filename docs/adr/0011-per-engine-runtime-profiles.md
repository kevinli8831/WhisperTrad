# ADR-0011 — 按引擎與 GPU 狀態分拆 Runtime 依賴（按需安裝）

- Status: Accepted
- Date: 2026-12-29

## Context

[ADR-0010](0010-slim-uv-launcher-distribution.md) 已將對外下載體積由 3.75 GB
壓到 64 MB，但 `v1.0.0` 嘅第一階段 `uv` bootstrap 仍喺用戶揀模型之前，一次過
安裝晒兩套引擎嘅 GPU 依賴（`torch+cu128`/`funasr` + `faster-whisper`/`ctranslate2`/
`nvidia-*` 12.9 + `transformers`），合計安裝後約 **5.6 GB**：
- 只用 Faster-Whisper（CT2）嘅用戶唔需要 `torch+cu128` / `funasr`（多咗 ~3.5 GB）
- 只用 SenseVoice 嘅用戶唔需要 `nvidia-*` 12.9 / `ctranslate2`（多咗 ~2.0 GB）
- 無 NVIDIA GPU（CPU）嘅用戶完全唔需要 CUDA DLL（可縮到 ~0.2–0.5 GB）

## Decision

將 Slim runtime 依賴拆成 **6 個鎖定 profile**，改由模型安裝時按需補齊：

1. **Profiles（`packaging/requirements-*.txt`，由 `uv pip compile` 鎖定）**：
   - `core`：UI、Tray、audio、OpenCC、`huggingface_hub`、`tqdm`、`pywin32`（首次起動必裝，細包秒開 `OnboardingWizard`）
   - `whisper-cuda`：`faster-whisper`、`ctranslate2`、`nvidia-cublas-cu12`、`nvidia-cudnn-cu12`、`nvidia-cuda-nvrtc-cu12`
   - `whisper-cpu`：`faster-whisper`、`ctranslate2`（無 CUDA）
   - `funasr-cuda`：`torch+cu128`、`torchaudio+cu128`、`funasr`
   - `funasr-cpu`：`torch+cpu`、`torchaudio+cpu`、`funasr`
   - `convert`：`transformers`、`tokenizers`、`safetensors`（只喺 `convert=True` 嘅非 CT2 HF Whisper repo 安裝時先補裝）
2. **單一深模組 `runtime_deps.py`**：
   - 共用 `runtime/runtime-ready.json`（`schema: 2`，記錄每個已驗證 profile 嘅 SHA-256 指紋）。
   - `slim_launcher.py` 首次只裝 `core`（磁碟檢查門檻降為 2 GB），裝完即刻啟動 `app/whispertrad.py` 並打開 `OnboardingWizard`。
   - `_ModelInstall` 喺 `mm.install(...)` 之前呼叫 `runtime_deps.ensure_engine_deps(...)`：
     - 非 Slim 環境（無 `uv.exe` 或 `requirements/requirements-core.txt`）為 **no-op**，開發機零影響。
     - Slim 環境按 `engine`、`convert` 同 `nvidia-smi` GPU 偵測決定缺少邊幾個 profile，自動用內置 `uv.exe` 補裝並驗證，成功先寫入 `runtime-ready.json`。
     - 取消或失敗就即刻中止，唔會繼續下載模型 checkpoint。
3. **`gpu_info.probe()` 區分「有 NVIDIA GPU 但未裝引擎」**：
   - 當 `core` 啱啱裝完、未裝 `ctranslate2`/`torch` 時，只要 `nvidia-smi` 成功就唔應該誤導寫成「CUDA 用唔到」或將 GPU 判斷為 CPU；`detect_cuda_available` 以 `nvidia-smi` 結果為準（唔依賴已安裝 `torch`）。

## Considered Options

- **維持 `v1.0.0` 一次過裝齊全部依賴**（拒）：用戶揀單一引擎或用 CPU 機都要白等白佔 2–5 GB。
- **按每個具體模型逐一獨立 venv**（拒）：重複安裝相同引擎依賴，管理與磁碟開銷太大；按引擎 profile 共用單一 `runtime/venv` 最乾淨。

## Consequences

- 首次開機等待時間大幅縮短：幾十秒完成 `core` 入到 `OnboardingWizard`。
- 揀第一個模型時會自動先補裝該引擎所需依賴（支援取消與重試）；切換去另一引擎時只需補裝一次缺失 profile。
- `schema: 1`（`v1.0.0`）舊 marker 會自動被視為未就緒，啟動器只補跑 `core` 校驗/更新即升級為 `schema: 2`。
- 舊 `packaging/runtime-requirements.txt` 由 `packaging/requirements-*.txt` 取代（單一真相來源）。

## 後續補充（v1.1.0，2026-12-29）

`v1.1.0` 喺原有 6 個 profile 之外新增第 7 個 `torch-cpu`（見 `runtime_deps.py`
與 `packaging/requirements-torch-cpu.txt`）：當進行 HF→CT2 轉換而未安裝任何
`funasr-*` profile 時，自動補裝 CPU 版 PyTorch 以支援轉換；若已安裝
`funasr-cuda`（`torch+cu128`），就跳過 `torch-cpu`，以免將 CUDA 版 PyTorch
降級。

## 後續補充（Python 3.12 / PyTorch 2.11.0）

全部 7 個 profile 已用 `uv pip compile --python-version 3.12
--python-platform x86_64-pc-windows-msvc` 重鎖（`core` 先行，其餘 profile 加
`--constraint packaging/requirements-core.txt`）；`funasr-cuda` 改用
`torch+cu128` / `torchaudio+cu128`（`https://download.pytorch.org/whl/cu128`），
`funasr-cpu` / `torch-cpu` 用 `torch+cpu` / `torchaudio+cpu`。
`runtime-ready.json` 會核對 `"python": "3.12"`，所以由 `v1.1.0`
（`"python": "3.10"`）升級時舊 marker 會視為未就緒，首次啟動會自動下載
Python 3.12 並以 `uv venv --clear` 重建 `runtime/venv`。
