# WhisperTrad — 離線語音聽寫 + 香港繁體口語轉換

Windows 11 用嘅離線語音輸入工具，支援 **粵語 / 普通話 / 英文 / 日文 / 韓文**，
預設用 **Ctrl + Win** 做熱鍵：講完自動辨識、轉做香港繁體口語並貼入目前打字焦點視窗，
並附帶浮動狀態泡泡（Bubble）顯示錄音／轉錄／完成狀態。

[![CI](https://github.com/kevinli8831/WhisperTrad/actions/workflows/ci.yml/badge.svg)](https://github.com/kevinli8831/WhisperTrad/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**WhisperTrad is an offline-first Windows 11 voice dictation app for Cantonese, Mandarin, English, Japanese, and Korean, outputting Hong Kong Traditional Chinese.**

### English Summary

- **What it is:** A local Windows 11 dictation tool with a `Ctrl + Win` hotkey and a floating status bubble. Speech is transcribed locally, shaped into Hong Kong Traditional Chinese, and pasted into the focused window.
- **Languages:** Cantonese / Mandarin / English / Japanese / Korean → Hong Kong Traditional Chinese (OpenCC `s2hk` plus Cantonese colloquial post-fixes).
- **Core stack:** faster-whisper (CTranslate2), SenseVoice/FunASR, OpenCC `s2hk`, PySide6, and a Slim `uv` launcher.
- **Privacy / offline design:** The first launch needs internet to download the locked `core` runtime profile; choosing a model downloads the required engine profile and model. After that, dictation runs offline. Zero models are bundled.
- **Requirements:** Windows 11 64-bit; optional NVIDIA GPU with automatic CPU fallback.
- **License:** WhisperTrad source is MIT. Runtime dependencies include GPLv3 `PySide6-Fluent-Widgets` and other third-party components; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

## 點解存在（Why WhisperTrad Exists）

WhisperTrad 針對三個核心痛點：

1. **離線／私隱**：音訊喺本機辨識，唔會上傳雲端；只有首次安裝依賴同下載模型需要聯網。完成後，日常聽寫可以完全離線。
2. **粵語口語轉香港繁體**：用 OpenCC `s2hk` 簡轉繁，再配合 `converter.py` 嘅口語 `POST_FIX` 修正（例如「唔系 → 唔係」），輸出香港繁體口語，而唔係一般書面語或台灣繁體。
3. **唔使訂閱／開源免費**：WhisperTrad 源碼採用 MIT，冇月費、冇錄音時數限制；第三方元件授權見 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

### 同類工具客觀比較

| 特性 | WhisperTrad | Windows 內建語音輸入 | 一般雲端聽寫服務 |
| --- | --- | --- | --- |
| 離線程度 | 首次安裝／下載模型後，聽寫可完全本機離線 | 由 Windows 提供；實際離線支援視版本及語言設定 | 通常需要網絡連線，音訊傳至雲端（視服務而定） |
| 粵語口語香港繁體輸出 | 支援 OpenCC `s2hk` 及口語 `POST_FIX` 修正（可選） | 視版本及語言包；唔以粵語口語香港繁體修正為主要功能 | 視服務設定；部分支援繁體中文，但未必針對粵語口語香港繁體修正 |
| 訂閱費用 | 開源免費，冇月費或錄音時數限制 | 隨 Windows 提供，通常唔另收訂閱費 | 通常有免費額度或訂閱制，視服務而定 |
| 自選模型與硬體 | 可選多款 Whisper / SenseVoice 模型，支援 NVIDIA GPU 或 CPU | 模型與硬體加速由系統管理，一般唔可自選模型 | 模型由服務商管理，運算在雲端，本機硬體影響較小 |

> 以上只列客觀設計差異；實際功能、語言支援與收費以各產品最新版本為準。

---

## 快速開始（Slim 免安裝版，一般用戶推薦）

### 1. 系統需求
- **Windows 11 64-bit**
- **NVIDIA GPU（可選）**＋最新 CUDA 相容驅動；冇 NVIDIA GPU 會自動安裝 CPU 輕量版引擎
- **硬碟空間**：首次起動最少 **2 GB**（只裝輕量 `core` 核心環境，約 150 MB）；之後揀模型時會按引擎同 GPU 狀態補裝對應依賴（CUDA 引擎約 2–4 GB、CPU 引擎約 0.2–0.5 GB，另加模型大小，建議整體預留 6–8 GB）
- 首次設定需要上網（完成後即可離線聽寫）

### 2. 下載與解壓（64.1 MB）
1. 前往 [GitHub Releases](https://github.com/kevinli8831/WhisperTrad/releases) 下載 `WhisperTrad-v1.1.0-win64-slim.zip`（可同時下載 `SHA256SUMS.txt` 校驗檔案完整性）。
2. 將整個 `WhisperTrad/` 資料夾解壓到**可寫目錄**（例如 `D:\Apps\WhisperTrad\` 或桌面）。
   - **唔好放喺 `Program Files`**：程式會將 `runtime/`、`settings.json`、`models/` 同 `app.log` 放喺 `WhisperTrad.exe` 隔離。
3. 雙擊 `WhisperTrad.exe` 啟動。
   - **SmartScreen 提示**：目前未附帶商業 Code Signing 證書，首次執行 Windows 可能彈出「Windows 已保護您的電腦」提示；確認檔案來自官方 Release 且 SHA-256 吻合後，可按「更多資訊 → 仍要執行」。

### 3. 首次啟動：ADR-0011 兩階段按需安裝＋新手導覽（毋須預裝 Python）
1. **階段一（首次起動）：只安裝輕量 `core` 核心環境（約 150 MB）**：
   - `WhisperTrad.exe` 內置官方 `uv.exe`，會打開安裝視窗，顯示磁碟檢查（門檻已降為 **2 GB**）、即時進度同日誌。
   - 按「開始安裝環境」後，會自動喺 `runtime/` 之內：下載獨立 Python 3.12 → 建立獨立環境 → 只安裝 `core` 核心環境（UI、Tray、音訊、OpenCC、Hugging Face Hub 等）→ 驗證關鍵模組。
   - 唔會再一次過下載 5.6 GB 嘅引擎依賴，好快就可以開到「新手導覽」；完成後會自動啟動 WhisperTrad，以後日常雙擊啟動會**即刻跳過**安裝視窗。
   - **由舊版升級**：由 `v1.0.0`（`schema: 1`）升級會自動補跑 `core` 驗證並將 `runtime/runtime-ready.json` 升級到 `schema: 2`；由 `v1.1.0`（記錄 `"python": "3.10"`）升級亦會自動下載 Python 3.12 並用 `uv venv --clear` 重建 `runtime/venv`，唔會殘留舊 3.10 環境。
2. **階段二（揀模型下載）：按需補裝缺失引擎 profile**：
   - 喺「新手導覽」或「設定 → 模型」撳安裝模型時，程式會先按你所揀模型嘅引擎、係咪要 CT2 轉換，以及有冇 NVIDIA GPU（以 `nvidia-smi` 判斷）自動補裝缺失嘅 profile。Slim 版共有 **7 個 locked profile**：`core`（首次起動必裝）、`whisper-cuda` / `whisper-cpu` / `funasr-cuda` / `funasr-cpu` / `torch-cpu` / `convert`（按所選模型補裝；`v1.1.0` Release notes 亦已列明 `torch-cpu`）。
   - **冇 NVIDIA GPU 會自動裝 CPU 輕量版**（`whisper-cpu` 或 `funasr-cpu`）；同一引擎只需補裝一次，日後切換去另一引擎先會再補裝對應缺失 profile。
   - 補裝成功先會下載模型；取消或失敗會即刻中止，唔會繼續下載模型 checkpoint。
3. **4 步新手導覽精靈**：
   - **歡迎＋環境檢查**：自動檢查顯卡名稱、VRAM 同 CUDA 狀態。
   - **下載模型**：顯示 GPU 建議與完整模型目錄（推薦 `sensevoice`，約 940 MB，覆蓋粵／普／英／日／韓；亦支援搜尋、進度／取消、刪除及自訂 Hugging Face repo）。下載前會自動補裝對應引擎組件；裝完會自動設為目前模型並喺背景預載；如暫時離線，可按「稍後再設定（略過導覽）」先離開。
   - **設定快捷鍵＋麥克風**：預設 `Ctrl + Win`，可即場改鍵、揀錄音裝置並按「試咪」睇音量表同回播；撳「下一步」即刻儲存。
   - **操作教學＋試講＋開機自啟動**：顯示你所設熱鍵嘅操作方式、提供「喺度試講」文字框同「開機自啟動」開關（預設關）。撳「完成」就正式就緒。

> 完成、略過或關閉導覽後唔會再自動彈出；日後要改任何設定，請由右下角系統匣（Tray）打開「設定」。

---

## 日常使用

- **按住聽寫**：按住 **Ctrl + Win** 講嘢 → 放開自動辨識並貼入目前游標視窗（預設貼上，可喺設定改為逐字打字）。
- **鎖定聽寫**：雙擊 **Ctrl + Win** 鎖定模式（免按住），講完再撳一下停止。
- **系統匣（Tray）選單**：設定、暫停／恢復錄音、開啟 Debug Log、咪高峰診斷、退出。
- **設定控制中心**：包含 **聽寫**、**錄音**、**模型**（GPU 分析、模型建議、模型管理）、**外觀**（主題、accent 色、開機自啟動）四個分頁。

## Demo 示範

![WhisperTrad Demo — offline Cantonese dictation to Hong Kong Traditional Chinese](assets/demo.gif)

> **示範說明（無聲 GIF，21 秒／0.27 MB）**：由真實 `WhisperTrad` 元件（Win32 浮動狀態泡泡 `bubble.py`、`transcriber.py` 載入本地 `whisper-large-v2-cantonese` GPU `int8_float16` 推論、`converter.shape()` 及 `delivery.py` 自動貼上）以本機測試音檔（13.8 秒純粵語，推論約 5.4 秒，預載時間唔計入 GIF）實機擷取。**冇音軌、冇改動辨識結果**；為避免還原個人分頁與洩漏桌面資訊，畫面只裁切乾淨空白示範編輯器同底部真實浮動泡泡。

### 如需重錄有聲示範（可選，15–30 秒）

1. 打開一個空白文字視窗（例如 Notepad），準備好一段可公開展示嘅內容。
2. 撳 `Ctrl + Win`，講一段粵語（可以夾英文），畫面同時影到浮動泡泡由錄音 → 處理 → 完成嘅狀態變化。
3. 放開熱鍵後，展示香港繁體口語文字自動貼入視窗；輸出 GIF 或 MP4（H.264，< 10 MB），並先遮蓋私人視窗、通知與任何敏感資料。

## Benchmark（測量框架）

以下表格用嚟記錄可重現嘅量測結果；目前所有實測欄一律標示 `TODO`，未有任何已驗證數字。標稱下載大小對照 `model_manager.py` `CATALOG` 嘅 `size_bytes`，只係約數，實際下載大小視 repo 檔案同版本而定。

| 模型（Catalog ID） | 引擎 | 標稱下載大小（約數） | 粵語準確率（CER / WER） | 推論延遲（RTF） | GPU 峰值 VRAM | 測試環境（GPU / CPU / Driver） |
| --- | --- | --- | --- | --- | --- | --- |
| `sensevoice` | SenseVoice / FunASR | ~940 MB | TODO | TODO | TODO | TODO |
| `whisper-tiny` | faster-whisper / CTranslate2 | ~75 MB | TODO | TODO | TODO | TODO |
| `whisper-base` | faster-whisper / CTranslate2 | ~145 MB | TODO | TODO | TODO | TODO |
| `whisper-small` | faster-whisper / CTranslate2 | ~480 MB | TODO | TODO | TODO | TODO |
| `whisper-medium` | faster-whisper / CTranslate2 | ~1.5 GB | TODO | TODO | TODO | TODO |
| `whisper-large-v3` | faster-whisper / CTranslate2 | ~2.9 GB | TODO | TODO | TODO | TODO |
| `whisper-large-v3-turbo` | faster-whisper / CTranslate2 | ~1.62 GB | TODO | TODO | TODO | TODO |
| `whisper-small-cantonese` | faster-whisper / CTranslate2（需轉換） | ~480 MB | TODO | TODO | TODO | TODO |
| `whisper-large-v2-cantonese` | faster-whisper / CTranslate2（需轉換） | ~1.49 GB | TODO | TODO | TODO | TODO |

### 可重現測量方法

- **粵語準確率（CER / WER）**：準備固定、可公開或自錄嘅粵語音檔集同標準參考文本；音檔同參考文本要版本控制或附 SHA-256。CER 以字元為單位計算 `(S + D + I) / N`，WER 以詞為單位；建議同時報告音檔數、總時長、前處理（16 kHz mono）同是否套用 `converter.py` 嘅香港繁體轉換。
- **推論延遲（RTF）**：用 `tools/bench_models.py` 對同一批音檔逐個 preset 量度；RTF = 推論秒數 / 音檔秒數。量度時要固定音檔、模型、compute type、device 同背景負載。
- **GPU 峰值 VRAM**：`tools/bench_models.py` 嘅 `_vram_mb()` 只統計 PyTorch allocator（`torch.cuda.max_memory_allocated()`），所以 CTranslate2 模型會出現偏低或誤報數字；CTranslate2 / Faster-Whisper 模型嘅峰值 VRAM 應改用 `tools/measure_vram.py`（以 `nvidia-smi` 取 peak minus baseline，逐個 model × compute type 用獨立 subprocess）或直接以 `nvidia-smi` 量度。
- **現有數據說明**：`bench/bench-results.txt` 係舊有本機測試紀錄，冇標準參考文本，而且 CTranslate2 模型嘅 VRAM 顯示為 `8MB`，所以唔會當作正式 benchmark 數據抄入上表；表中所有實測欄維持 `TODO`，待有可重現量測後再補。`model_manager.py` 嘅 `VRAM_PEAKS_MIB` 係開發機 GPU 分析用嘅單機量測（註解載明 RTX 3080 10 GB），唔係跨機可重現 benchmark，因此本表仍留 `TODO`。

## 已知限制（Known Limitations）

- **平台限制**：只支援 Windows 11 64-bit；熱鍵、系統匣（Tray）同浮動泡泡依賴 Win32 API。
- **未附商業 Code Signing 證書**：Windows SmartScreen 可能彈出攔截提醒；請核對官方 Release 同 SHA-256。
- **首次啟動必須聯網**：首次要下載 `core`（約 150 MB）、所選引擎 profile 同語音模型；完成後先可以完全離線使用。
- **浮動泡泡仍係 Win32 GDI 手繪視窗**：暫未支援拖動、點擊或套用 `ui.accent`（見 [ADR-0003](docs/adr/0003-bubble-qt-migration-deferred.md)）。
- **部分 USB 咪高峰閒置喚醒延遲**：ADR-0008 嘅條件性待命模式設計尚未實作，部分裝置閒置後首次開啟可能較慢。
- **`SenseVoice` 目前 loader 寫死 `float16`**：粵語口語同中英夾雜仍可能出現同音錯字，需要人手覆核。
- **第三方授權提醒**：執行期依賴包含 GPLv3 嘅 `PySide6-Fluent-Widgets` 及其他第三方元件；詳見 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## Roadmap

以下係真實、尚未完成嘅改進方向（冇承諾交期）：

- 將浮動泡泡遷移至 Qt，支援拖動／點擊並跟隨 `ui.accent`（對應 ADR-0003）。
- 整理可重現 Benchmark 音檔與自動報告，並修正 `tools/bench_models.py` 對 CTranslate2 模型嘅 VRAM 量度（改用 `nvidia-smi` / `tools/measure_vram.py` 方法）。
- 擴充粵語口語 `POST_FIX` 詞庫與測試（`converter.py`），改善口語及中英夾雜輸出。
- 改善 CI 覆蓋與發布自動化，評估商業 Code Signing。
- 改善 CPU／跨裝置體驗與文件翻譯。

---

## 開發者：由源碼執行、測試與打包

### 執行測試與靜態檢查
```powershell
.venv\Scripts\python.exe -m unittest discover -p "test_*.py"
.venv\Scripts\python.exe tools/check.py
```

### 打包 Slim 啟動包（對外 Release 用，64.1 MB）
建議喺 **repo 外部** build，避免繼承 sandbox `Low Mandatory Level` ACL 觸發 Windows UIPI 攔截 Tray／熱鍵：

```powershell
py -3.12 packaging/build_slim.py `
  --distpath D:\build\WhisperTrad-slim-out `
  --workpath D:\build\WhisperTrad-slim-work `
  --zip D:\build\WhisperTrad-v1.1.0-win64-slim.zip `
  --compresslevel 6
```

- （註：舊有 `packaging/build.py` 全包離線版約 3.75 GB ZIP，保留作本機離線測試參考；詳見 [ADR-0010](docs/adr/0010-slim-uv-launcher-distribution.md)、[ADR-0011](docs/adr/0011-per-engine-runtime-profiles.md) 與 [packaging/README.md](packaging/README.md)。）
- `WisprTrad.cs`、`PressCtrlWin.cs`、`SendUnicode.cs` 為歷史／測試輔助工具，唔會打包入發佈包。

---

## 文件導覽
- 授權：[LICENSE](LICENSE)
- 第三方元件與模型授權：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- 變更紀錄：[CHANGELOG.md](CHANGELOG.md)
- 貢獻指南：[CONTRIBUTING.md](CONTRIBUTING.md)
- 安全政策：[SECURITY.md](SECURITY.md)
- 行為準則：[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 術語表：[docs/glossary.md](docs/glossary.md)
- 架構決策紀錄：[docs/adr/](docs/adr/)
- 打包細節：[packaging/README.md](packaging/README.md)
