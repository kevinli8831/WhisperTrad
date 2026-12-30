# Changelog

本檔案記錄 WhisperTrad 嘅重要變更。

本格式遵循 [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/)，
版本編號遵循 [Semantic Versioning](https://semver.org/lang/zh-TW/)。

## [Unreleased]

### Added

- 新增開源授權、第三方聲明、CI workflow、Dependabot 設定、Issue／PR 模板及社群文件（`LICENSE`、`THIRD_PARTY_NOTICES.md`、`CONTRIBUTING.md`、`SECURITY.md`、`CODE_OF_CONDUCT.md`、`CHANGELOG.md`、`assets/social-preview.png`、`.github/`），並擴充 `README.md`（英文摘要、點解存在、Demo 拍攝指引、Benchmark 測量框架、已知限制與 Roadmap）。

## [1.1.0] - 2026-12-29

### Added

- 發佈 `WhisperTrad-v1.1.0-win64-slim.zip`（64.1 MB，196 個檔，`67,210,706 bytes`）及 `SHA256SUMS.txt`（SHA-256：`23468df34bc4bfcc9b58558c4f4dca4e74d0bb54798d7afe6df405c252240e28`）。
- ADR-0011 兩階段按需安裝：首次啟動只裝輕量 `core` 核心環境（約 150 MB，硬碟門檻降為 2 GB），其後按所選模型、引擎、CT2 轉換需要與 `nvidia-smi` GPU 狀態補裝對應 profile（`whisper-cuda` / `whisper-cpu` / `funasr-cuda` / `funasr-cpu` / `torch-cpu` / `convert`）；冇 NVIDIA GPU 自動安裝 CPU 輕量版。
- 由 `v1.0.0`（`schema: 1`）升級嘅用戶，首次啟動會自動升級為 `schema: 2`。

### Changed

- 當 repo 已有 `model.safetensors`，會自動跳過 `pytorch_model*.bin`（例如 `whisper-large-v2-cantonese` 省約 6.17 GB 重複權重下載）。

### Fixed

- 修復大 repo 進度條 32-bit overflow（`759400%`）：改用 `Signal(object, object, str)`；未知 total 時用 indeterminate 進度條；`QProgressBar` 超過 2 GiB 自動縮放至 0..100%。
- 修復 HF → CT2 轉換缺 `torch` 導致 `NameError`：新增獨立 `torch-cpu` profile；如已安裝 `funasr-cuda`（`torch+cu121`），自動跳過 `torch-cpu` 以避免降級 CUDA。
- 修復「`VRAM 未評估`」舊快照問題（安裝完成或失敗後自動重新 probe GPU）與安裝錯誤無 traceback（異常 traceback 寫入 `app.log`）。

驗證狀態（當時 Release 紀錄）：`tools/check.py` 靜態檢查通過；835 個單元測試全過；`verify_slim_bundle` 通過（含齊 7 個 profile）。

## [1.0.0] - 2026-12-29

### Added

- 發佈 `WhisperTrad-v1.0.0-win64-slim.zip`（64.08 MB，189 個檔，build `357b715`）及 `SHA256SUMS.txt`（SHA-256：`d8a478d88d7bfab655f943d82ff09a835f2909bb7080940a817c60768c28a3f7`）。
- 改用 Slim `uv` 啟動包（ADR-0010）：因原本 PyInstaller 全包版（零模型）實測達 3.75 GB，超出 GitHub Release 單檔 2 GB 上限；改用內置 `uv.exe` 按需從官方 PyTorch / PyPI CDN 安裝執行環境至 `runtime/`（113 個鎖定套件），下載體積縮減約 60× 至 64 MB。
- 兩階段首次啟動體驗：階段一安裝獨立 Python 3.10 + PyTorch CUDA / FunASR / Faster-Whisper 至 `runtime/`；階段二為 4 步新手導覽（歡迎＋GPU 檢查 → 下載模型推薦 `sensevoice` ~940 MB → 設定快捷鍵＋試咪 → 操作教學＋試講＋開機自啟動，預設關）。
- 日常使用：預設熱鍵 `Ctrl + Win`（按住聽寫、放開貼上；雙擊鎖定模式）；系統匣 Tray 提供設定／暫停／Debug Log／退出。
- 系統需求：Windows 11 64-bit、NVIDIA GPU＋CUDA 相容驅動、最少 8 GB 可用硬碟空間。

驗證狀態（當時 Release 紀錄）：`tools/check.py` 靜態檢查＋712 個單元測試通過；`verify_slim_bundle` 通過。

[Unreleased]: https://github.com/kevinli8831/WhisperTrad/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/kevinli8831/WhisperTrad/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/kevinli8831/WhisperTrad/releases/tag/v1.0.0
