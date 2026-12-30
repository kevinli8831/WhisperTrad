# Third-Party Notices

本文件列出 WhisperTrad 原始碼倉庫、Slim 免安裝 Release ZIP、按需安裝嘅執行期依賴，以及語音模型嘅第三方元件與授權資訊。WhisperTrad 自身源碼採用 [MIT License](LICENSE)。

> 本文件整理自 repo 內 `packaging/requirements-*.txt`、`packaging/build_slim.py`、`packaging/build.py`、`packaging/WhisperTradSlim.spec`、`runtime_deps.py`、`model_manager.py`、`model_hub.py`、`docs/adr/0005-bundle-ships-no-models.md`、`docs/adr/0010-slim-uv-launcher-distribution.md`、`docs/adr/0011-per-engine-runtime-profiles.md`，以及以 `.venv\Scripts\python.exe` 查詢 `importlib.metadata` 同 dist-info 內 LICENSE 檔所得嘅資料。授權資料以 lock 檔版本為準；如 `.venv` 安裝版本同 lock 唔一致，表內會註明「授權資料核對自 `.venv` 安裝版本 `<ver>`」。本文件唔構成法律意見；分發前請按實際套件版本、wheel 內容與適用法律自行覆核。

---

## 1. Git repo 內容

Git repo 只包含 WhisperTrad 源碼、測試、打包設定與文件（包括小型 app icon 與 `bench/bench-results.txt` 文字紀錄；`*.wav` 音檔已喺 `.gitignore` 排除），**唔包含**以下內容：

- 模型權重（例如 SenseVoice、Faster-Whisper checkpoints）
- CUDA DLL（cuBLAS、cuDNN、NVRTC 等）
- PyTorch
- `uv.exe`

`packaging/inputs/` 與 `.models/` 均喺 `.gitignore`；repo 內亦唔會提交 build 出嚟嘅 `build/`、`dist/` 或本機 runtime。

WhisperTrad 自身源碼版權與授權見 [LICENSE](LICENSE)（MIT）。第三方名稱與商標屬各自擁有人所有。

---

## 2. Slim 免安裝 Release ZIP（`WhisperTrad-v1.1.0-win64-slim.zip`）

Slim ZIP 只包含輕量啟動器、`uv.exe`、app 源碼與 locked requirements 清單；**唔包含**任何 AI 引擎套件、CUDA DLL 或模型權重。主要內容：

- `WhisperTrad.exe`：PyInstaller `--onedir` 啟動器，內含 PySide6 Core / Gui / Widgets 子集（用於首次執行環境安裝視窗）；由 `packaging/WhisperTradSlim.spec` 建置，排除 torch、nvidia、funasr、faster-whisper、ctranslate2、transformers 等重套件。
- `uv.exe`：`astral-sh/uv` 官方執行檔，雙授權 `MIT OR Apache-2.0`，出處：https://github.com/astral-sh/uv
- `app/*.py`：WhisperTrad 非測試 Python 源碼（包括 `runtime_deps.py`）；另有 `app/assets/whispertrad.ico`。
- `requirements/requirements-*.txt`：7 個 locked runtime profile 清單。
- 其他啟動所需檔案：`settings.json`、`build.json`、`_internal/`（PyInstaller 啟動器 runtime）。

> `packaging/build_slim.py` 嘅 `verify_slim_bundle()` 會拒絕 `_internal` 內出現 `torch`、`nvidia`、`funasr`、`faster_whisper`、`ctranslate2`、`transformers`、`scipy`、`llvmlite`、`model` 等目錄，亦禁止 `app/` 出現 `.models`；ZIP 打包時會跳過 `runtime/`、`models/`、`.models/`。

| 元件 | 授權 | 出處 | 備註 |
| --- | --- | --- | --- |
| `WhisperTrad.exe`（PyInstaller bootloader） | GPL-2.0-or-later with bootloader exception | [PyInstaller](https://github.com/pyinstaller/pyinstaller) | Bootloader exception 允許嵌入編譯後 bootloader；詳見 PyInstaller `COPYING.txt` |
| `WhisperTrad.exe` 內 PySide6 Core / Gui / Widgets 子集 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | [PySide6](https://github.com/pyside/pyside-setup) | 分發時須遵守所選授權或 Qt 商業授權條款 |
| `uv.exe` | MIT OR Apache-2.0 | [astral-sh/uv](https://github.com/astral-sh/uv) | 由用戶首次啟動時用嚟下載 Python 3.12 同 locked profiles |
| `app/*.py`（WhisperTrad 自身源碼） | MIT | [LICENSE](LICENSE) | 依賴嘅第三方套件喺執行期按需安裝，見第 3 層 |

---

## 3. 按需安裝嘅執行期依賴（7 個 locked profiles）

Slim 版首次啟動只會透過內置 `uv.exe` 安裝輕量 `core` 核心環境（約 150 MB）到 `runtime/venv/`；之後用戶喺新手導覽或「設定 → 模型」揀模型時，程式先按引擎、係咪需要 CT2 轉換，以及有冇 NVIDIA GPU，補裝對應缺失 profile。套件由用戶本機透過 `uv.exe` 從 PyPI / PyTorch 官方索引下載，**唔會**隨 Git repo 或 Slim ZIP 再分發。

### 3.1 七個 locked profiles

| Profile（`packaging/requirements-*.txt`） | 用途 | 主要內容 |
| --- | --- | --- |
| `core` | 首次啟動必裝；UI、Tray、音訊、OpenCC、HF Hub | PySide6、PySide6-Fluent-Widgets、pystray、sounddevice、OpenCC、huggingface-hub、numpy、pillow、pywin32、tqdm、PyYAML 等 |
| `whisper-cuda` | Faster-Whisper GPU 引擎 | faster-whisper、ctranslate2、av、onnxruntime、tokenizers、nvidia-cublas-cu12、nvidia-cuda-nvrtc-cu12、nvidia-cudnn-cu12 等 |
| `whisper-cpu` | Faster-Whisper CPU 引擎 | faster-whisper、ctranslate2、av、onnxruntime、tokenizers 等（無 CUDA） |
| `funasr-cuda` | SenseVoice / FunASR GPU 引擎 | torch+cu128、torchaudio+cu128、funasr、transformers、modelscope、librosa、scipy、kaldiio 等 |
| `funasr-cpu` | SenseVoice / FunASR CPU 引擎 | torch+cpu、torchaudio+cpu、funasr、transformers、modelscope、librosa、scipy、kaldiio 等 |
| `torch-cpu` | 無 CUDA 時供 HF→CT2 轉換用嘅 PyTorch CPU | torch+cpu、sympy、networkx、jinja2 等 |
| `convert` | 轉換非 CT2 嘅 HF Whisper fine-tune | transformers、tokenizers、safetensors、huggingface-hub、pydantic 等 |

PyTorch 索引：`https://download.pytorch.org/whl/cu128`（`funasr-cuda`）與 `https://download.pytorch.org/whl/cpu`（`funasr-cpu`、`torch-cpu`）；其餘套件由 PyPI 取得。

### 3.2 主要依賴（lock 版本、授權、官方出處）

| 套件 | Lock 版本 | 授權 | 官方出處 | 備註 |
| --- | --- | --- | --- | --- |
| `faster-whisper` | `1.2.1` | MIT | [GitHub](https://github.com/SYSTRAN/faster-whisper) | 安裝後內置 Silero VAD ONNX 模型（MIT，https://github.com/snakers4/silero-vad） |
| `ctranslate2` | `4.9.5` | MIT | [GitHub](https://github.com/OpenNMT/CTranslate2) | Faster-Whisper 推論引擎 |
| `opencc` | `1.4.2` | Apache-2.0 | [GitHub](https://github.com/BYVoid/OpenCC) | 使用 `s2hk` 簡轉香港繁體 |
| `funasr` | `1.4.1` | MIT | [GitHub](https://github.com/modelscope/FunASR) | 程式碼 MIT；SenseVoice 模型權重另有 `MODEL_LICENSE`，見第 4 層 |
| `torch` | `2.11.0+cpu`（funasr-cpu、torch-cpu）；`2.11.0+cu128`（funasr-cuda） | BSD-3-Clause | [GitHub](https://github.com/pytorch/pytorch) | PyTorch |
| `torchaudio` | `2.11.0+cpu`（funasr-cpu）；`2.11.0+cu128`（funasr-cuda） | BSD-2-Clause | [GitHub](https://github.com/pytorch/audio) | PyTorch audio |
| `transformers` | `5.27.1`（convert、funasr-cpu、funasr-cuda） | Apache-2.0 | [GitHub](https://github.com/huggingface/transformers) | Hugging Face Transformers |
| `tokenizers` | `0.23.3`（convert、funasr-cpu、funasr-cuda、whisper-cpu、whisper-cuda） | Apache-2.0 | [GitHub](https://github.com/huggingface/tokenizers) | Hugging Face Tokenizers |
| `safetensors` | `0.8.0` | Apache-2.0 | [GitHub](https://github.com/huggingface/safetensors) | 安全權重格式 |
| `huggingface-hub` | `2.9.0` | Apache-2.0 | [GitHub](https://github.com/huggingface/huggingface_hub) | 下載 Hugging Face 模型 |
| `hf-xet` | `1.8.2` | Apache-2.0 | [GitHub](https://github.com/huggingface/xet-core) | Hugging Face Xet 儲存後端 |
| `modelscope` | `1.40.3` | Apache-2.0 | [GitHub](https://github.com/modelscope/modelscope) | ModelScope 客戶端 |
| `modelscope-hub` | `0.7.3` | Apache-2.0 | [PyPI](https://pypi.org/project/modelscope-hub/) | ModelScope Hub |
| `PySide6`、`PySide6-Addons`、`PySide6-Essentials`、`PySide6-PDF`、`PySide6-WebEngine`、`shiboken6` | `6.12.1`（PDF / WebEngine 為 `6.12.1.140`） | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | [GitHub](https://github.com/pyside/pyside-setup) | Qt for Python；另有商業授權選項 |
| `PySide6-Fluent-Widgets` | `1.11.3` | GPLv3（非商業開源）／商業授權雙軌 | [GitHub](https://github.com/zhiyiYo/PyQt-Fluent-Widgets) | **特別授權提示，見 3.4** |
| `PySideSix-Frameless-Window` | `0.8.2` | LGPLv3 | [GitHub](https://github.com/zhiyiYo/PyQt-Frameless-Window/tree/PySide6) | 無邊框視窗 |
| `darkdetect` | `0.8.0` | BSD-3-Clause | [GitHub](https://github.com/albertosottile/darkdetect) | 深色模式偵測 |
| `pystray` | `0.19.5` | LGPLv3 | [GitHub](https://github.com/moses-palmer/pystray) | 系統匣圖示 |
| `pillow` | `13.0.0` | MIT-CMU | [GitHub](https://github.com/python-pillow/Pillow) | 圖像處理 |
| `sounddevice` | `0.5.6` | MIT | [GitHub](https://github.com/spatialaudio/python-sounddevice) | 錄音 |
| `soundfile` | `0.14.0` | BSD-3-Clause | [GitHub](https://github.com/bastibe/python-soundfile) | wheel 內嵌 libsndfile 等媒體庫（LGPL/BSD 混合） |
| `librosa` | `1.0.1` | ISC | [GitHub](https://github.com/librosa/librosa) | 音訊分析 |
| `onnxruntime` | `1.32.0` | MIT | [GitHub](https://github.com/microsoft/onnxruntime) | ONNX 推論；另附 ThirdPartyNotices.txt |
| `pywin32` | `312` | PSF | [GitHub](https://github.com/mhammond/pywin32) | Windows API；套件內另有 BSD/LGPL 元件 |
| `numpy` | `2.5.5` | BSD-3-Clause | [GitHub](https://github.com/numpy/numpy) | 數值運算 |
| `scipy` | `1.18.1` | BSD-3-Clause | [GitHub](https://github.com/scipy/scipy) | 科學運算 |
| `av` | `19.1.0` | BSD-3-Clause | [GitHub](https://github.com/PyAV-Org/PyAV) | **wheel 內嵌 FFmpeg，見 3.4** |
| `nvidia-cublas-cu12` | `12.9.2.10` | LicenseRef-NVIDIA-Proprietary | [NVIDIA](https://developer.nvidia.com/cuda-zone) | **NVIDIA CUDA EULA，見 3.4** |
| `nvidia-cuda-nvrtc-cu12` | `12.9.86` | LicenseRef-NVIDIA-Proprietary | [NVIDIA](https://developer.nvidia.com/cuda-zone) | **NVIDIA CUDA EULA，見 3.4** |
| `nvidia-cudnn-cu12` | `9.29.0.40` | LicenseRef-NVIDIA-Proprietary | [NVIDIA](https://developer.nvidia.com/cuda-zone) | **NVIDIA CUDA EULA，見 3.4** |
| `tqdm` | `4.70.2` | MPL-2.0 AND MIT | [GitHub](https://github.com/tqdm/tqdm) | 進度條 |
| `pyyaml` | `6.0.5` | MIT | [GitHub](https://github.com/yaml/pyyaml) | YAML 解析 |
| `httpx2` | `2.18.4` | BSD-3-Clause AND MIT | [GitHub](https://github.com/pydantic/httpx2) | HTTP 客戶端（huggingface-hub 2.x 使用） |
| `httpcore2` | `2.18.4` | BSD-3-Clause | [GitHub](https://github.com/pydantic/httpx2) | HTTP 核心層 |
| `requests` | `2.34.2` | Apache-2.0 | [GitHub](https://github.com/psf/requests) | HTTP 客戶端 |
| `soxr` | `1.2.0` | LGPL-2.1-or-later | [GitHub](https://github.com/dofuuz/python-soxr) | **LGPL-2.1-or-later，見 3.4** |
| `kaldiio` | `2.18.1` | NTT SOFTWARE LICENSE AGREEMENT FOR EVALUATION（專有評估授權，非 OSI 開源） | [GitHub](https://github.com/nttcslab-sp/kaldiio) | **funasr 傳遞依賴，見 3.4** |

### 3.3 建置工具

| 工具 | 版本／說明 | 授權 | 官方出處 |
| --- | --- | --- | --- |
| PyInstaller | `.venv` 安裝版本 `6.22.0`；用於建置 `WhisperTrad.exe`（非 runtime profile） | GPL-2.0-or-later with bootloader exception | https://github.com/pyinstaller/pyinstaller |
| `uv.exe` | 內置於 Slim ZIP；實際版本以 Release 內嘅 `uv.exe` 為準（非 runtime profile） | MIT OR Apache-2.0 | https://github.com/astral-sh/uv |

### 3.4 特別授權提示（務必留意）

- **`PySide6-Fluent-Widgets`：GPLv3（非商業開源）／商業授權雙軌**（https://github.com/zhiyiYo/PyQt-Fluent-Widgets）。WhisperTrad 自身源碼採用 MIT（與 GPLv3 兼容），但若將兩者組合作發佈／分發，整體分發需遵守 GPLv3 條款，或向原作者購買商業授權。
- **`PySide6` / `PySide6-PDF` / `PySide6-WebEngine` / `shiboken6`：`LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`**。Slim ZIP 內嘅 `WhisperTrad.exe` 亦包含 PySide6 Core / Gui / Widgets 子集；分發時須遵守所選授權（LGPL/GPL）或 Qt 商業授權條款。
- **`pystray` / `PySideSix-Frameless-Window`：`LGPLv3`**。如分發包含呢啲套件嘅組合，須遵守 LGPLv3 條款。
- **`soxr`：`LGPL-2.1-or-later`**。如分發包含 `soxr` 嘅組合，須遵守 LGPL-2.1-or-later 條款。
- **`nvidia-cublas-cu12` / `nvidia-cuda-nvrtc-cu12` / `nvidia-cudnn-cu12`：`LicenseRef-NVIDIA-Proprietary`**。受 NVIDIA CUDA EULA 約束，**唔係開源授權**；Slim 版唔會隨 ZIP 再分發，而係由用戶喺執行期安裝。
- **`kaldiio`（`funasr` 傳遞依賴）**：`.venv` dist-info `LICENSE` 為 NTT `SOFTWARE LICENSE AGREEMENT FOR EVALUATION`（專有評估授權，非 OSI 開源授權）。Slim 版唔會隨 ZIP 再分發；由用戶安裝 FunASR profile 時自行從 PyPI 取得。
- **`av`（PyAV）**：源碼為 BSD-3-Clause；預編譯 wheel 內嵌 FFmpeg，須視乎編譯配置留意 LGPL/GPL 條款。
- **`faster-whisper`**：MIT；安裝後內置 Silero VAD ONNX 模型，該模型為 MIT（https://github.com/snakers4/silero-vad）。

其他留意：`soundfile` wheel 內嵌 libsndfile 等媒體庫（LGPL/BSD 混合）；`onnxruntime` 另附 `ThirdPartyNotices.txt`；`numpy`、`scipy`、`pywin32`、`llvmlite` 等套件內含額外第三方元件或授權，詳見各套件 dist-info。

### 3.5 完整傳遞依賴授權索引表（113 個唯一套件）

以下索引表涵蓋 `packaging/requirements-*.txt` 全部 **113 個唯一套件**（包括上面主要依賴）。版本以 lock 檔為準；同一套件喺唔同 profile 有唔同版本時會並列標示。本次已用 `uv pip compile --python-version 3.12 --python-platform x86_64-pc-windows-msvc` 重新鎖定全部 7 個 profile（`core` 先行，其餘 profile 加 `--constraint packaging/requirements-core.txt`；`funasr-cuda` 用 `cu128` index，`funasr-cpu` / `torch-cpu` 用 `cpu` index）。重鎖移除咗 `audioread`、`coloredlogs`、`exceptiongroup`、`httpcore`、`httpx`、`humanfriendly`、`pyreadline3`、`tomli`，並新增 `httpcore2`、`httpx2`、`kernels`、`narwhals`、`pyside6-pdf`、`pyside6-webengine`、`tomlkit`、`truststore`。`.venv` 未安裝嘅 13 個套件（`annotated-types`、`cloudpickle`、`httpcore2`、`httpx2`、`kernels`、`narwhals`、`pydantic`、`pydantic-core`、`pyside6-pdf`、`pyside6-webengine`、`tomlkit`、`truststore`、`typing-inspection`）授權核對自 PyPI 官方 metadata；另外 69 個套件嘅 `.venv` 安裝版本同 lock 有差異，表內逐項註明「授權資料核對自 `.venv` 安裝版本 `<ver>`」。`setuptools`（`.venv` `84.0.0`，lock `81.0.0`）已按 `.venv` 安裝版本核對。

| 套件 | Lock 版本 | 授權 | 官方出處 | 備註 |
| --- | --- | --- | --- | --- |
| `aliyun-python-sdk-core` | `2.16.1` | Apache-2.0 | [GitHub](https://github.com/aliyun/aliyun-openapi-python-sdk) | 授權資料核對自 `.venv` 安裝版本 `2.16.0` |
| `aliyun-python-sdk-kms` | `2.16.5` | Apache-2.0 | [develop.aliyun.com](http://develop.aliyun.com/sdk/python) | — |
| `annotated-doc` | `0.0.7` | MIT | [GitHub](https://github.com/fastapi/annotated-doc) | 授權資料核對自 `.venv` 安裝版本 `0.0.5` |
| `annotated-types` | `0.9.0` | MIT | [GitHub](https://github.com/annotated-types/annotated-types) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `antlr4-python3-runtime` | `4.9.3` | BSD-3-Clause | [ANTLR](https://www.antlr.org/) | — |
| `anyio` | `4.17.0` | MIT | [GitHub](https://github.com/agronholm/anyio) | 授權資料核對自 `.venv` 安裝版本 `4.14.2` |
| `av` | `19.1.0` | BSD-3-Clause | [GitHub](https://github.com/PyAV-Org/PyAV) | wheel 內嵌 FFmpeg；預編譯 wheel 須留意 LGPL/GPL 條款；授權資料核對自 `.venv` 安裝版本 `17.1.0` |
| `certifi` | `2026.11.20` | MPL-2.0 | [GitHub](https://github.com/certifi/python-certifi) | 授權資料核對自 `.venv` 安裝版本 `2026.7.22` |
| `cffi` | `2.1.1` | MIT-0 | [GitHub](https://github.com/python-cffi/cffi) | — |
| `charset-normalizer` | `3.5.3` | MIT | [GitHub](https://github.com/jawah/charset_normalizer) | 授權資料核對自 `.venv` 安裝版本 `3.4.9` |
| `click` | `8.5.1` | BSD-3-Clause | [GitHub](https://github.com/pallets/click) | 授權資料核對自 `.venv` 安裝版本 `8.4.2` |
| `cloudpickle` | `3.1.3` | BSD-3-Clause | [GitHub](https://github.com/cloudpipe/cloudpickle) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `colorama` | `0.4.6` | BSD-3-Clause | [GitHub](https://github.com/tartley/colorama) | 授權資料核對自 `.venv` 安裝版本 `0.4.4` |
| `crcmod` | `1.7` | MIT | [crcmod.sourceforge.net](http://crcmod.sourceforge.net/) | — |
| `cryptography` | `51.0.1` | Apache-2.0 OR BSD-3-Clause | [GitHub](https://github.com/pyca/cryptography) | 授權資料核對自 `.venv` 安裝版本 `50.0.0` |
| `ctranslate2` | `4.9.5` | MIT | [GitHub](https://github.com/OpenNMT/CTranslate2) | 授權資料核對自 `.venv` 安裝版本 `4.8.1` |
| `darkdetect` | `0.8.0` | BSD-3-Clause | [GitHub](https://github.com/albertosottile/darkdetect) | — |
| `decorator` | `5.3.2` | BSD-2-Clause | [GitHub](https://github.com/micheles/decorator) | 授權資料核對自 `.venv` 安裝版本 `5.1.1` |
| `faster-whisper` | `1.2.1` | MIT | [GitHub](https://github.com/SYSTRAN/faster-whisper) | 安裝後內置 Silero VAD ONNX 模型（MIT，https://github.com/snakers4/silero-vad） |
| `filelock` | `4.7.0` | MIT | [GitHub](https://github.com/tox-dev/py-filelock) | 授權資料核對自 `.venv` 安裝版本 `3.32.2` |
| `flatbuffers` | `26.12.11` | Apache-2.0 | [GitHub](https://github.com/google/flatbuffers) | 授權資料核對自 `.venv` 安裝版本 `25.12.19` |
| `fsspec` | `2026.9.0` | BSD-3-Clause | [GitHub](https://github.com/fsspec/filesystem_spec) | 授權資料核對自 `.venv` 安裝版本 `2026.7.0` |
| `funasr` | `1.4.1` | MIT | [GitHub](https://github.com/modelscope/FunASR) | 程式碼 MIT；模型權重另有 FunASR MODEL_LICENSE，見第 4 層 |
| `h11` | `0.16.0` | MIT | [GitHub](https://github.com/python-hyper/h11) | — |
| `hf-xet` | `1.8.2` | Apache-2.0 | [GitHub](https://github.com/huggingface/xet-core) | 授權資料核對自 `.venv` 安裝版本 `1.6.0` |
| `httpcore2` | `2.18.4` | BSD-3-Clause | [GitHub](https://github.com/pydantic/httpx2) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `httpx2` | `2.18.4` | BSD-3-Clause AND MIT | [GitHub](https://github.com/pydantic/httpx2) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `huggingface-hub` | `2.9.0` | Apache-2.0 | [GitHub](https://github.com/huggingface/huggingface_hub) | 授權資料核對自 `.venv` 安裝版本 `1.27.0` |
| `hydra-core` | `1.3.8` | MIT | [GitHub](https://github.com/facebookresearch/hydra) | 授權資料核對自 `.venv` 安裝版本 `1.3.5` |
| `idna` | `3.22` | BSD-3-Clause | [GitHub](https://github.com/kjd/idna) | 授權資料核對自 `.venv` 安裝版本 `3.18` |
| `jaconv` | `0.5.0` | MIT | [GitHub](https://github.com/ikegami-yukino/jaconv) | — |
| `jamo` | `0.4.1` | Apache-2.0 | [GitHub](https://github.com/jdongian/python-jamo) | — |
| `jieba` | `0.42.1` | MIT | [GitHub](https://github.com/fxsjy/jieba) | — |
| `jinja2` | `3.1.6` | BSD-3-Clause | [GitHub](https://github.com/pallets/jinja) | — |
| `jmespath` | `1.1.0` | MIT | [GitHub](https://github.com/jmespath/jmespath.py) | 授權資料核對自 `.venv` 安裝版本 `0.10.0` |
| `joblib` | `1.6.0` | BSD-3-Clause | [GitHub](https://github.com/joblib/joblib) | 授權資料核對自 `.venv` 安裝版本 `1.5.3` |
| `kaldiio` | `2.18.1` | NTT SOFTWARE LICENSE AGREEMENT FOR EVALUATION（專有評估授權，非 OSI 開源） | [GitHub](https://github.com/nttcslab-sp/kaldiio) | funasr 傳遞依賴；Slim ZIP 唔隨包分發，由用戶安裝 FunASR profile 時從 PyPI 取得 |
| `kernels` | `0.19.3` | Apache-2.0 | [GitHub](https://github.com/huggingface/kernels) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `lazy-loader` | `0.6` | BSD-3-Clause | [GitHub](https://github.com/scientific-python/lazy-loader) | 授權資料核對自 `.venv` 安裝版本 `0.5` |
| `librosa` | `1.0.1` | ISC | [GitHub](https://github.com/librosa/librosa) | 授權資料核對自 `.venv` 安裝版本 `0.11.0` |
| `llvmlite` | `0.50.0` | BSD-2-Clause（另含 LLVM Apache-2.0 with LLVM Exceptions） | [GitHub](https://github.com/numba/llvmlite) | 授權資料核對自 `.venv` 安裝版本 `0.48.0` |
| `markdown-it-py` | `4.4.0` | MIT | [GitHub](https://github.com/executablebooks/markdown-it-py) | 授權資料核對自 `.venv` 安裝版本 `4.2.0` |
| `markupsafe` | `3.0.4` | BSD-3-Clause | [GitHub](https://github.com/pallets/markupsafe) | 授權資料核對自 `.venv` 安裝版本 `3.0.3` |
| `mdurl` | `0.1.2` | MIT | [GitHub](https://github.com/executablebooks/mdurl) | — |
| `modelscope` | `1.40.3` | Apache-2.0 | [GitHub](https://github.com/modelscope/modelscope) | 授權資料核對自 `.venv` 安裝版本 `1.39.1` |
| `modelscope-hub` | `0.7.3` | Apache-2.0 | [PyPI](https://pypi.org/project/modelscope-hub/) | PyPI metadata 未列首頁；授權為套件 metadata 所示 Apache-2.0；授權資料核對自 `.venv` 安裝版本 `0.2.0` |
| `mpmath` | `1.3.0` | BSD-3-Clause | [GitHub](https://github.com/fredrik-johansson/mpmath) | — |
| `msgpack` | `1.2.4` | Apache-2.0 | [GitHub](https://github.com/msgpack/msgpack-python) | 授權資料核對自 `.venv` 安裝版本 `1.2.1` |
| `narwhals` | `2.31.0` | MIT | [GitHub](https://github.com/narwhals-dev/narwhals) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `networkx` | `3.7` | BSD-3-Clause | [GitHub](https://github.com/networkx/networkx) | 授權資料核對自 `.venv` 安裝版本 `3.4.2` |
| `numba` | `0.68.1` | BSD-2-Clause | [GitHub](https://github.com/numba/numba) | 授權資料核對自 `.venv` 安裝版本 `0.66.0` |
| `numpy` | `2.5.5` | BSD-3-Clause | [GitHub](https://github.com/numpy/numpy) | 套件內部分元件另有額外授權，見 dist-info LICENSE；授權資料核對自 `.venv` 安裝版本 `2.2.6` |
| `nvidia-cublas-cu12` | `12.9.2.10` | LicenseRef-NVIDIA-Proprietary | [NVIDIA](https://developer.nvidia.com/cuda-zone) | 受 NVIDIA CUDA EULA 約束，非開源授權；Slim ZIP 唔隨包分發，由用戶執行期安裝 |
| `nvidia-cuda-nvrtc-cu12` | `12.9.86` | LicenseRef-NVIDIA-Proprietary | [NVIDIA](https://developer.nvidia.com/cuda-zone) | 受 NVIDIA CUDA EULA 約束，非開源授權；Slim ZIP 唔隨包分發，由用戶執行期安裝 |
| `nvidia-cudnn-cu12` | `9.29.0.40` | LicenseRef-NVIDIA-Proprietary | [NVIDIA](https://developer.nvidia.com/cuda-zone) | 受 NVIDIA CUDA EULA 約束，非開源授權；Slim ZIP 唔隨包分發，由用戶執行期安裝；授權資料核對自 `.venv` 安裝版本 `9.24.0.43` |
| `omegaconf` | `2.3.1` | BSD-3-Clause | [GitHub](https://github.com/omry/omegaconf) | — |
| `onnxruntime` | `1.32.0` | MIT | [GitHub](https://github.com/microsoft/onnxruntime) | 另附 ThirdPartyNotices.txt，見 dist-info；授權資料核對自 `.venv` 安裝版本 `1.23.2` |
| `opencc` | `1.4.2` | Apache-2.0 | [GitHub](https://github.com/BYVoid/OpenCC) | 授權資料核對自 `.venv` 安裝版本 `1.4.1` |
| `oss2` | `2.19.1` | MIT | [GitHub](https://github.com/aliyun/aliyun-oss-python-sdk) | — |
| `packaging` | `26.4` | Apache-2.0 OR BSD-2-Clause | [GitHub](https://github.com/pypa/packaging) | 授權資料核對自 `.venv` 安裝版本 `26.3` |
| `pillow` | `13.0.0` | MIT-CMU | [GitHub](https://github.com/python-pillow/Pillow) | 授權資料核對自 `.venv` 安裝版本 `12.3.0` |
| `platformdirs` | `4.16.0` | MIT | [GitHub](https://github.com/tox-dev/platformdirs) | 授權資料核對自 `.venv` 安裝版本 `4.11.0` |
| `pooch` | `1.9.0` | BSD-3-Clause | [GitHub](https://github.com/fatiando/pooch) | — |
| `protobuf` | `7.37.1` | BSD-3-Clause | [GitHub](https://github.com/protocolbuffers/protobuf) | 授權資料核對自 `.venv` 安裝版本 `7.35.1` |
| `pycparser` | `3.12` | BSD-3-Clause | [GitHub](https://github.com/eliben/pycparser) | 授權資料核對自 `.venv` 安裝版本 `3.0` |
| `pycryptodome` | `4.8.1` | BSD-2-Clause / Public Domain（依檔案） | [GitHub](https://github.com/Legrandin/pycryptodome) | 授權資料核對自 `.venv` 安裝版本 `3.23.0` |
| `pydantic` | `2.14.4` | MIT | [GitHub](https://github.com/pydantic/pydantic) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `pydantic-core` | `2.50.5` | MIT | [GitHub](https://github.com/pydantic/pydantic-core) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `pygments` | `2.21.1` | BSD-2-Clause | [GitHub](https://github.com/pygments/pygments) | 授權資料核對自 `.venv` 安裝版本 `2.20.0` |
| `pynndescent` | `0.8.2` | BSD-2-Clause | [GitHub](https://github.com/lmcinnes/pynndescent) | 授權資料核對自 `.venv` 安裝版本 `0.6.0` |
| `pyside6` | `6.12.1` | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | [GitHub](https://github.com/pyside/pyside-setup) | 另有商業授權選項，見 https://www.qt.io/terms-conditions；授權資料核對自 `.venv` 安裝版本 `6.11.1` |
| `pyside6-addons` | `6.12.1` | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | [GitHub](https://github.com/pyside/pyside-setup) | 授權資料核對自 `.venv` 安裝版本 `6.11.1` |
| `pyside6-essentials` | `6.12.1` | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | [GitHub](https://github.com/pyside/pyside-setup) | 授權資料核對自 `.venv` 安裝版本 `6.11.1` |
| `pyside6-fluent-widgets` | `1.11.3` | GPLv3（非商業開源）／商業授權雙軌 | [GitHub](https://github.com/zhiyiYo/PyQt-Fluent-Widgets) | 特別授權提示：GPLv3 或向原作者購買商業授權；見下文 |
| `pyside6-pdf` | `6.12.1.140` | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | [GitHub](https://github.com/pyside/pyside-setup) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `pyside6-webengine` | `6.12.1.140` | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | [GitHub](https://github.com/pyside/pyside-setup) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `pysidesix-frameless-window` | `0.8.2` | LGPLv3 | [GitHub](https://github.com/zhiyiYo/PyQt-Frameless-Window/tree/PySide6) | — |
| `pystray` | `0.19.5` | LGPLv3 | [GitHub](https://github.com/moses-palmer/pystray) | — |
| `pywin32` | `312` | PSF（套件內另有 BSD/LGPL 元件，見 dist-info） | [GitHub](https://github.com/mhammond/pywin32) | 授權資料核對自 `.venv` 安裝版本 `304` |
| `pyyaml` | `6.0.5` | MIT | [GitHub](https://github.com/yaml/pyyaml) | 授權資料核對自 `.venv` 安裝版本 `6.0.3` |
| `rapidfuzz` | `4.0.1` | MIT | [GitHub](https://github.com/rapidfuzz/RapidFuzz) | 授權資料核對自 `.venv` 安裝版本 `3.14.5` |
| `regex` | `2026.12.32` | Apache-2.0 AND CNRI-Python | [GitHub](https://github.com/mrabarnett/mrab-regex) | 授權資料核對自 `.venv` 安裝版本 `2026.7.19` |
| `requests` | `2.34.2` | Apache-2.0 | [GitHub](https://github.com/psf/requests) | — |
| `rich` | `15.0.0` | MIT | [GitHub](https://github.com/Textualize/rich) | — |
| `safetensors` | `0.8.0` | Apache-2.0 | [GitHub](https://github.com/huggingface/safetensors) | — |
| `scikit-learn` | `1.10.0` | BSD-3-Clause | [GitHub](https://github.com/scikit-learn/scikit-learn) | 授權資料核對自 `.venv` 安裝版本 `1.7.2` |
| `scipy` | `1.18.1` | BSD-3-Clause | [GitHub](https://github.com/scipy/scipy) | 套件內部分元件另有額外授權，見 dist-info LICENSE.txt；授權資料核對自 `.venv` 安裝版本 `1.15.3` |
| `sentencepiece` | `0.2.3` | Apache-2.0 | [GitHub](https://github.com/google/sentencepiece) | 授權資料核對自 `.venv` 安裝版本 `0.2.2` |
| `setuptools` | `81.0.0` | MIT | [GitHub](https://github.com/pypa/setuptools) | 授權資料核對自 `.venv` 安裝版本 `84.0.0` |
| `shellingham` | `1.5.4` | ISC | [GitHub](https://github.com/sarugaku/shellingham) | — |
| `shiboken6` | `6.12.1` | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | [GitHub](https://github.com/pyside/pyside-setup) | 授權資料核對自 `.venv` 安裝版本 `6.11.1` |
| `six` | `1.17.0` | MIT | [GitHub](https://github.com/benjaminp/six) | 授權資料核對自 `.venv` 安裝版本 `1.16.0` |
| `sounddevice` | `0.5.6` | MIT | [GitHub](https://github.com/spatialaudio/python-sounddevice) | 授權資料核對自 `.venv` 安裝版本 `0.5.5` |
| `soundfile` | `0.14.0` | BSD-3-Clause | [GitHub](https://github.com/bastibe/python-soundfile) | wheel 內嵌 libsndfile 等媒體庫（LGPL/BSD 混合，見 dist-info license_notes.md） |
| `soxr` | `1.2.0` | LGPL-2.1-or-later | [GitHub](https://github.com/dofuuz/python-soxr) | LGPL-2.1-or-later；見特別授權提示；授權資料核對自 `.venv` 安裝版本 `1.1.0` |
| `sympy` | `1.14.0` | BSD-3-Clause | [GitHub](https://github.com/sympy/sympy) | 授權資料核對自 `.venv` 安裝版本 `1.13.1` |
| `tensorboardx` | `2.6.5` | MIT | [GitHub](https://github.com/lanpa/tensorboardX) | — |
| `threadpoolctl` | `3.8.0` | BSD-3-Clause | [GitHub](https://github.com/joblib/threadpoolctl) | 授權資料核對自 `.venv` 安裝版本 `3.6.0` |
| `tiktoken` | `0.14.0` | MIT | [GitHub](https://github.com/openai/tiktoken) | 授權資料核對自 `.venv` 安裝版本 `0.13.0` |
| `tokenizers` | `0.23.3` | Apache-2.0 | [GitHub](https://github.com/huggingface/tokenizers) | 授權資料核對自 `.venv` 安裝版本 `0.22.2` |
| `tomlkit` | `0.15.3` | MIT | [GitHub](https://github.com/python-poetry/tomlkit) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `torch` | `2.11.0+cpu`（funasr-cpu、torch-cpu）；`2.11.0+cu128`（funasr-cuda） | BSD-3-Clause | [GitHub](https://github.com/pytorch/pytorch) | 授權資料核對自 `.venv` 安裝版本 `2.5.1+cu121` |
| `torch-complex` | `0.4.4` | Apache-2.0 | [GitHub](https://github.com/kamo-naoyuki/pytorch_complex) | 上游 repo 現址為 kamo-naoyuki/pytorch_complex，LICENSE 為 Apache-2.0 |
| `torchaudio` | `2.11.0+cpu`（funasr-cpu）；`2.11.0+cu128`（funasr-cuda） | BSD-2-Clause | [GitHub](https://github.com/pytorch/audio) | 授權資料核對自 `.venv` 安裝版本 `2.5.1+cu121` |
| `tqdm` | `4.70.2` | MPL-2.0 AND MIT | [GitHub](https://github.com/tqdm/tqdm) | 授權資料核對自 `.venv` 安裝版本 `4.70.0` |
| `transformers` | `5.27.1` | Apache-2.0 | [GitHub](https://github.com/huggingface/transformers) | 授權資料核對自 `.venv` 安裝版本 `5.14.1` |
| `truststore` | `0.10.5` | MIT | [GitHub](https://github.com/sethmlarson/truststore) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `typer` | `0.33.0` | MIT | [GitHub](https://github.com/fastapi/typer) | 授權資料核對自 `.venv` 安裝版本 `0.27.1` |
| `typing-extensions` | `4.16.0` | PSF-2.0 | [GitHub](https://github.com/python/typing_extensions) | — |
| `typing-inspection` | `0.4.5` | MIT | [GitHub](https://github.com/pydantic/typing-inspection) | `.venv` 未安裝；授權核對自 PyPI 官方 metadata |
| `umap-learn` | `0.6.1` | BSD-3-Clause | [GitHub](https://github.com/lmcinnes/umap) | 授權資料核對自 `.venv` 安裝版本 `0.5.12` |
| `urllib3` | `2.8.1` | MIT | [GitHub](https://github.com/urllib3/urllib3) | 授權資料核對自 `.venv` 安裝版本 `2.7.0` |
| `websockets` | `17.4` | BSD-3-Clause | [GitHub](https://github.com/python-websockets/websockets) | 授權資料核對自 `.venv` 安裝版本 `16.1.1` |

---

## 4. 語音模型（`model_manager.py` `CATALOG` 全數 9 款）

**模型權重由用戶自行經 app 內「模型管理」／新手導覽從 Hugging Face 下載，唔會隨 Git repo 或 Release ZIP 再分發。** 自 ADR-0005 起，舊版 `packaging/build.py` 亦同樣唔會捆綁任何模型 checkpoint；`packaging/verify_bundle.py` 會檢查 `_internal/model` 唔存在或為空。

`model_manager.py` 嘅 `CATALOG` 共有 9 款模型：

| Catalog ID | Hugging Face repo | 授權 | 出處／備註 |
| --- | --- | --- | --- |
| `sensevoice` | `FunAudioLLM/SenseVoiceSmall` | FunASR `MODEL_LICENSE`（**非 MIT**） | https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE ；https://huggingface.co/FunAudioLLM/SenseVoiceSmall 。FunASR 程式碼係 MIT，但模型權重係獨立 `MODEL_LICENSE`，要求署名並聲明僅供參考及學習用途；Hugging Face 上標示為 `other` |
| `whisper-tiny` | `Systran/faster-whisper-tiny` | MIT | https://huggingface.co/Systran/faster-whisper-tiny |
| `whisper-base` | `Systran/faster-whisper-base` | MIT | https://huggingface.co/Systran/faster-whisper-base |
| `whisper-small` | `Systran/faster-whisper-small` | MIT | https://huggingface.co/Systran/faster-whisper-small |
| `whisper-medium` | `Systran/faster-whisper-medium` | MIT | https://huggingface.co/Systran/faster-whisper-medium |
| `whisper-large-v3` | `Systran/faster-whisper-large-v3` | MIT | https://huggingface.co/Systran/faster-whisper-large-v3 |
| `whisper-large-v3-turbo` | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | MIT | https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo |
| `whisper-small-cantonese` | `alvanlii/whisper-small-cantonese` | Apache-2.0 | https://huggingface.co/alvanlii/whisper-small-cantonese |
| `whisper-large-v2-cantonese` | `simonl0909/whisper-large-v2-cantonese` | Apache-2.0 | https://huggingface.co/simonl0909/whisper-large-v2-cantonese |

### 自訂 Hugging Face repo 安裝

WhisperTrad 亦支援用戶自行輸入 `owner/name` 安裝自訂 Hugging Face repo（`model_manager.spec_from_repo`）。呢類模型由用戶自行選擇，須遵守該 repo 各自授權；WhisperTrad 唔會代用戶判斷或重新授權該等模型權重。

---

*本文件如有更新，以 repo 內最新版本為準。*
