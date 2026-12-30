# 貢獻指南 (Contributing to WhisperTrad)

**English summary:** WhisperTrad is a Windows-only offline dictation app (Python 3.12). Contributions are welcome via focused branches, small commits, and passing checks (`tools/check.py` and `unittest`).
This is a personal hobby project maintained on a best-effort basis; expect an initial response within 3–7 business days.
By participating you agree to follow `CODE_OF_CONDUCT.md`; please report security issues privately as described in `SECURITY.md`.

多謝你考慮貢獻 WhisperTrad！呢份文件講清楚本機環境、測試指令、分支／Commit 慣例同回覆期望。

## 環境設定

- **系統**：Windows 11 64-bit（WhisperTrad 係 Windows 專屬應用，依賴 Win32 DLL）。
- **Python**：3.12（與 `packaging/requirements-*.txt` 鎖定版本一致）。
- **建立虛擬環境**（喺 repo 根目錄執行）：

  ```powershell
  py -3.12 -m venv .venv
  .venv\Scripts\python.exe -m pip install --upgrade pip
  .venv\Scripts\python.exe -m pip install -r packaging\requirements-core.txt
  ```

  `packaging/requirements-core.txt` 係 `uv pip compile` 鎖定嘅 `core` profile（UI、Tray、音訊、OpenCC、Hugging Face Hub 等），已足夠跑大部分單元測試同靜態檢查。

### 可選：安裝引擎 runtime profile

如需實際跑 Whisper（Faster-Whisper / CTranslate2）或 SenseVoice（FunASR）引擎，或做 Hugging Face → CTranslate2 轉換，可另外安裝對應 profile。Slim 執行期會由 `runtime_deps.py` 用內置 `uv.exe` 以 `uv pip install --python <venv_python> -r <profile 檔>` 安裝；本機開發如已安裝 `uv`，可直接用相同參數：

| Profile | 用途 | 額外索引參數（見 `runtime_deps.py`） |
| --- | --- | --- |
| `whisper-cuda` / `whisper-cpu` | Faster-Whisper + CTranslate2 | 無 |
| `funasr-cuda` | PyTorch 2.11.0+cu128 + FunASR（NVIDIA GPU） | `--extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match` |
| `funasr-cpu` | PyTorch CPU + FunASR | `--extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match` |
| `torch-cpu` | Hugging Face → CT2 轉換用 PyTorch CPU | `--extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match` |
| `convert` | Transformers / tokenizers / safetensors | 無 |

- 例如（`funasr-cuda`）：

  ```powershell
  uv pip install --python .venv\Scripts\python.exe -r packaging\requirements-funasr-cuda.txt --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
  ```

- `--index-strategy unsafe-best-match` 係 `uv` 參數；如果改用 `pip`，請自行加 `--extra-index-url` 並確認解析到正確嘅 PyTorch 版本。
- 做 HF → CT2 轉換時，如果未裝任何 `funasr-*` profile，亦需要 `torch-cpu`（`runtime_deps.required_profiles()` 會自動補齊）；如已裝 `funasr-cuda`（`torch+cu128`），會跳過 `torch-cpu` 以免降級 CUDA。
- 完整 profile 清單為 `core`、`whisper-cuda`、`whisper-cpu`、`funasr-cuda`、`funasr-cpu`、`torch-cpu`、`convert`，共 7 個；背景見 `docs/adr/0010-slim-uv-launcher-distribution.md` 同 `docs/adr/0011-per-engine-runtime-profiles.md`。

## 常用檢查與測試指令

```powershell
# 完整單元測試套件
.venv\Scripts\python.exe -m unittest discover -p "test_*.py"

# 靜態檢查 + 完整單元測試
.venv\Scripts\python.exe tools/check.py

# 只跑靜態 guardrails（較快）
.venv\Scripts\python.exe tools/check.py --fast

# 將 --fast 寫入 .git/hooks/pre-commit（可選）
.venv\Scripts\python.exe tools/check.py --install-hook
```

`tools/check.py --fast` 會檢查：

- 根目錄 `test_*.py` 唔可以有虛假 `"Z:"` 路徑；
- 非測試 root `*.py` 同 `packaging/*.py` 用 `subprocess.run()` 時必須有 `CREATE_NO_WINDOW`；
- 根目錄 `*.py` 唔可以再出現舊術語 `推介表`（應用「語言→模型推薦表」）。

提交 PR 前請至少跑一次 `tools/check.py`（即靜態檢查 + 完整測試）。

## 分支、Commit 與 PR 流程

- 由 `main` 開新 branch 工作，**唔好直接 push `main`**。
- Commit 細而頻密：一個邏輯改動一個 commit，唔好留大量未提交改動過夜。
- 動工前可先睇 `docs/adr/`（架構決策）同 `docs/glossary.md`（領域術語）；亦可參考 `docs/agents/issue-tracker.md`（如有）入面嘅 issue／spec 慣例。`.scratch/` 係本機設計筆記區（spec、issue、討論紀錄），部分內容可能未追蹤，提交前請只加入相關檔案。
- PR 請盡量細而聚焦，填寫 `.github/pull_request_template.md`，列明改動摘要、相關 Issue、改動類型、驗證結果同風險。
- 如有架構或術語變動，請同時更新 `docs/adr/` 或 `docs/glossary.md`；如有用戶可見行為改動，請補充測試（包括邊界／負面案例）。
- 唔好將本機／執行期檔案加入 commit（例如 `settings.json`、`app.log`、`.models/`、`*.wav`、`.venv/` 等）。

## 回覆時間期望

WhisperTrad 係個人業餘維護項目，唔係商業支援服務。我會盡力喺 **3–7 個工作天**內初步回覆 Issue / PR；非緊急功能建議或較大改動，會視乎維護者時間安排。多謝體諒。

## 行為準則與授權

- 參與本專案（包括 Issue、PR、討論）即表示你同意遵守 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。
- 安全漏洞請勿開公開 Issue，請按 [`SECURITY.md`](SECURITY.md) 私下回報。
- 本專案授權條款見 [`LICENSE`](LICENSE)；第三方元件與模型嘅授權聲明見 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。提交貢獻前請確認你嘅改動符合相關條款。
