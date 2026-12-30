# Glossary

Terms used across the WhisperTrad docs and design notes.

- **Bubble**: the always-on-top, borderless, rounded floating status pill
  (`Bubble` class in `whispertrad.py`). Shows recording / processing / locked /
  error / done / text states purely via colour + animation (Wispr-Flow style).
- **BODY**: side length of the bubble's icon-box square, px.
- **ICON**: draw size of the centred glyph (mic / check / bolt), px.
- **SHADOW**: soft drop shadow padding around the body, px.
- **ring_off**: per-frame offset (px) at which the pulsing halo is drawn around
  the body in recording / processing / locked states.

## Control loop & Hotkey handling

- **Dictation controller (聽寫控制器)**: the deep module (`DictationController` in
  `controller.py`) owning modifier state, hotkey matching rules, tap vs hold
  timing, and double-tap locked mode. The single seam between low-level OS key
  events (`handle_event`) and the dictation session orchestration.
- **Control loop (控制迴圈)**: the stateful pipeline that translates raw
  virtual-key down/up events into session actions (start recording, release-stop
  delivery, double-tap lock, tap discard, busy swallow).
- **Press (一次按壓)**: one Ctrl+Win press, from the hook's keydown to its
  visible outcome. Every press (locked-mode ones included) closes with one
  `T press …` line in `app.log`, carrying each capture segment (`timing.py`).
- **Opening (開啟中)**: the session state between the press and the mic being
  ready (`IDLE | OPENING | RECORDING`). Shown as the 「開啟咪高峰…」 text pill
  once the press has cleared the hold gate.
- **Hold gate (300 ms gate)**: the threshold a press must clear before the
  yellow recording bubble may appear; below it the press is a stray tap and
  must not flash a mic (ADR-0007).
- **Learned entry (學識嘅開法)**: the cached `{index, rate}` that an
  `open_capture` ladder learned for a device, so the next dictation opens the
  stream once instead of re-running the ladder (ADR-0006).

## GUI modernisation (ADR-0002 / ADR-0003)

- **Settings GUI**: the PySide6 settings window (`settings_gui.py`), now the
  Variant-B **control centre**: a plain `QWidget` with a top bar (brand + four
  pill tabs 聽寫 / 錄音 / 模型 / 外觀), a scrollable 2-column tile grid per
  tab, and one window-level footer (dirty status, 還原變更, 儲存變更 →;
  Ctrl+S; close prompt). Theme and accent preview live across the whole
  window; colours come from the `_PALETTE` tokens. No sidebar or
  `FluentWindow` navigation; qfluentwidgets controls remain (ADR-0002).
- **Control-centre tabs**: 聽寫 (dashboard: hotkey, mic, language, 簡體 → 香港
  繁體, output mode, current model), 錄音 (recording device, test mic), 模型
  (current model, model choice + compute, model library), 外觀 (theme, accent,
  start at login). They replace the old six sidebar pages (一般 / 錄音 / 熱鍵 /
  語言 / 模型 / 外觀); the historical page handles (`general_page`,
  `hotkey_page`, `language_page`) remain only as thin controllers for `save()`
  and tests.
- **Tile**: one setting in the control centre — caption, hero value, helper
  line and an inline accent action (`更改 →`, `試咪 →`), laid out in a
  2-column grid with 14px gaps (`_Tile` / `_SettingTile` / `_ChoiceTile` /
  `_CaptionTile` in `settings_gui.py`).
- **Theme**: the settings GUI's `light` / `dark` / `system` (AUTO) appearance,
  from the `ui.theme` key. Default follows the OS; changing it previews live on
  every tab and is persisted by the window footer.
- **Accent**: the user-pickable UI accent colour, from the `ui.accent` key.
  Default #22D2FF, the bubble's existing brand colour (ADR-0002).
- **Start at login**: the 開機自啟動 switch on the 外觀 tab (controller handle
  `general_page.autostart`) that registers/unregisters the app with Windows
  startup via the HKCU Run key, so the app (with no console) launches at logon.
- **Test mic**: the 試咪 button on the 錄音 tab (also the 麥克風 tile's 試咪 →
  on the 聽寫 dashboard) that records ~3s through the chosen device, shows a
  live level metre, and plays the take back through the system default output.
- **Tray menu**: the pystray right-click menu. Actions: Settings, 暫停錄音
  (pause/resume the hotkey), 開啟 Debug Log (open the debug log viewer),
  咪高峰診斷 (one-shot host-API open-time measurement), 退出 (quit).
- **Mic diagnostic (咪高峰診斷)**: the tray action that opens the configured
  device once per host API (MME / DirectSound / WASAPI / WDM-KS) and logs each
  open + `stream.start()` time. One-shot by design: it never runs on the
  dictation path, and it does not feed the learn-once cache.
- **Pause**: the tray toggle that lets the hotkey stop triggering recording
  without quitting the app.
- **Debug log**: `app.log`, the single sink for every diagnostic — `log()`
  lines, redirected stdout/stderr (catches third-party library warnings), and
  unhandled-exception tracebacks via `excepthook`/`threading.excepthook`. The
  windowed build sets `console=False` (PyInstaller) and redirects
  stdout/stderr to it, so no console pops at startup and nothing `print()`s
  into the void. It rotates at 2 MB into `app.log.1` (exactly one previous
  file kept), so a latency report is not buried under several builds' lines.
- **Debug log viewer**: the Qt window opened from the tray's 開啟 Debug Log
  action. Loads the full `app.log` history on open, then live-tails new lines
  (auto-scroll follows unless the user scrolls up); copy + follow-the-tail
  toggle. Runs on the settings-GUI thread.
- **退出 (Quit)**: the tray action that posts `WM_QUIT` to the main message
  loop and stops the tray icon, so the process exits cleanly (unhooks the
  keyboard hook).

## 模型管理 (Model manager)

- **Model resolution (模型解析)**: the deep module (`model_resolution.py`) that
  owns "which model runs" — resolving preset ids and installed registry entries
  into engine, source path, device/compute types, display labels, and local
  checkpoint detection. Decoupled from configuration schema and persistence in
  `settings.py`.
- **模型管理 (Model manager)**: the 模型庫 tile on the 模型 tab (handle
  `win.models_page`) where the user searches the model catalog, downloads
  models with live progress, and deletes installed ones. Distinct from the
  模型選擇 tile on the same tab, which only selects the active model.
- **模型目錄 (Model catalog)**: the bundled, curated list of installable
  models — each entry carries an id, engine family (whisper | funasr),
  Hugging Face repo, supported languages, size, and a description. The
  manager's search filters this list.
- **已安裝模型 (Installed model)**: a model checkpoint registered in
  `settings.json` under `model.installed`, resolving to a local directory.
  Bundled models are adopted into the registry on first run; newly downloaded
  models land in the writable models directory. _Avoid_: model file, weights
  (too narrow — the unit of management is the whole registered checkpoint).
- **語言→模型推薦表 (Language model shortlist)**: the curated per-language
  recommendation table behind the manager's language search; each language
  maps to a small set of suitable models with quality/speed/size trade-offs.
- **Preset**: a named selection in `model_resolution.PRESETS` / `settings.json`
  (`model.preset`) mapping an engine (`funasr` | `whisper` | `auto`) to a model
  source. Distinct from an installed model (the on-disk checkpoint): a preset
  may reference a bundled or an installed model. _Avoid_: model (ambiguous
  between preset and checkpoint).
- **可寫模型目錄 (Writable models dir)**: where downloaded checkpoints live —
  dev `.models/`, frozen build the `models/` folder next to the exe. Bundled
  models stay in the immutable bundle root and are only *adopted* into the
  registry, never copied.
- **自訂 repo 安裝 (Custom repo install)**: pasting a Hugging Face repo id in
  the 模型庫 tile's custom-repo row (bottom of the 模型 tab) to install any
  Whisper-architecture model; runs snapshot → in-app CT2 conversion → registry
  registration.
- **In-app CT2 conversion**: bundled `transformers` + ctranslate2's
  `TransformersConverter` turn a HF-format Whisper checkpoint into a local
  CTranslate2 directory. This is what makes "re-download = identical model"
  possible for the bundled Cantonese fine-tunes.
- **模型刪除規則 (Model deletion rules)**: a user may delete any model,
  bundled included (the bundle is just pre-seeded state); the currently
  active preset and the very last remaining model are protected from
  deletion.
- **Floating status bubble (`bubble.py`)**: the always-on-top rounded indicator
  rendered at the screen bottom via a Win32 layered window (`WS_EX_LAYERED`),
  per-pixel alpha blending (`UpdateLayeredWindow`), 32bpp premultiplied BGRA DIB
  rasterization, and thread-safe snapshot rendering (`_BubbleSnap`).
- **Text shaping (`converter.py`)**: the unified text post-processing seam
  encapsulating language gating (`should_convert`), OpenCC `s2hk` conversion,
  and Cantonese colloquial phrase corrections (`POST_FIX`) behind a single
  `shape(text, language, cfg)` interface.

## GPU 分析與模型建議 (GPU analysis & model recommendation)

- **GPU 分析 (GPU analysis)**: 設定視窗「模型」分頁入面嘅一次快照 — 顯卡名、
  總 VRAM、可用 VRAM、CUDA 狀態。入「模型」分頁時刷新一次，亦可撳
  「重新檢查」。只讀 app 用嗰張 GPU（CUDA device 0）。_Avoid_: GPU 監控、跑分
  （唔係持續監測，亦唔係 benchmark）。
- **VRAM 需求 (VRAM requirement)**: 每款模型目錄條目喺一個指定 compute
  type 下嘅顯存估算，分兩級 —「最低」係量度工具實測嘅峰值（載入 + 一次聽寫），
  「建議」係最低 + 1 GB。只覆蓋有實測數據嘅 compute type（float16、
  int8_float16；SenseVoice 只量 float16，因為 loader 寫死咗）；冇數據就係
  「未評估」。_Avoid_: VRAM 用量（用量係實際用咗幾多）。
- **實測峰值 (measured peak)**: `tools/measure_vram.py` 喺 RTX 3080 10 GB 上，
  由載入模型到跑完一段聽寫期間，用 nvidia-smi 抽樣度到嘅最高 VRAM 用量
  （減去載入前 baseline）。最低 VRAM 就係呢個數；UI 仍然標明「估算」，因為
  實際用量會跟 driver、beam size 同錄音長度變。
- **VRAM 適合度 (fit)**: 用 GPU 總 VRAM 對比模型嘅最低／建議，得出三級 —
  「夠」（≥ 建議）、「勉強」（≥ 最低但 < 建議）、「唔夠」（< 最低）。
  可用 VRAM 低過最低只係另一個提醒，唔改級別。_Avoid_: 相容（唔止講 VRAM）。
- **模型建議 (model recommendation)**: 跟「語言→模型推薦表」次序，揀第一個
  總 VRAM ≥ 最低嘅目錄項目。GPU 只係門檻，唔改語言排序；「勉強」都照建議
  並標明。語言設定係 `auto` 時當廣東話（yue）計。建議唔會自動套用 — 要用戶
  撳「用呢個」或「安裝並使用」。_Avoid_: 自動選擇。
- **未評估 (unassessed)**: 自訂 repo 安裝、冇策展 VRAM 需求嘅項目嘅狀態；
  唔顯示 VRAM 數字，亦唔顯示「夠／勉強／唔夠」適合度標記。

## 首次啟動與新手導覽 (First-run onboarding)

- **新手導覽 (Onboarding wizard)**: 首次啟動時自動打開嘅獨立步驟式設定精靈
  （4 步：歡迎＋環境檢查 → 下載模型（完整模型目錄＋必須裝完先可按下一步）
  → 設定快捷鍵＋試咪 → 操作教學＋試講＋開機自啟動）。重用現有 GPU 分析、
  模型庫（含搜尋同自訂 repo）、`HotkeyCapture` 與試咪元件；與常規
  `SettingsWindow` 控制中心分開，專注帶新用戶完成最低可用閉環。完成、略過
  或關閉後唔再設 Tray／頁腳重開入口，日後改設定統一經「設定」控制中心。
- **導覽完成旗標 (`general.onboarding_completed`)**: `settings.json` 入面控制
  「新手導覽」係咪於啟動時自動彈出嘅布林旗標（預設 `false`，唔做從
  `model.installed` 推斷嘅隱性遷移）。特意同「有冇本地模型
  （`has_local_model`）」分開：免安裝包預先附帶 `settings.json`（唔可以用
  檔案唔存在判斷），而已完成／略過導覽但無模型嘅用戶亦唔應該每次啟動被強制
  彈精靈（只出 Bubble 提示）。

## 發佈與執行環境 (Distribution & Runtime)

- **Slim 啟動包 (Slim launcher)**: `WhisperTrad-v1.0.0-win64-slim.zip`（低於
  GitHub Release 2 GB 上限），只包輕量 `WhisperTrad.exe`（純 PySide6 啟動器）、
  `uv.exe`、`app/` Python 源碼、`runtime-requirements.txt`、`build.json` 同
  預設 `settings.json`；**唔預載 PyTorch、CUDA DLL 或模型**。
- **按需執行環境 (`runtime/`)**: 首次啟動時由 `Slim 啟動包` 透過內置 `uv.exe`
  喺 exe 隔離建立嘅自給自足環境（`runtime/python/`、`runtime/venv/`、
  `runtime/cache/`、`runtime/runtime-ready.json`），直接從官方 PyTorch／PyPI
  CDN 安裝鎖定版本嘅依賴，唔依賴系統 Python。
- **執行期 Profile (`runtime profile`)**: 將 `runtime/` 依賴按用途拆成 **7 組**
  鎖定清單（`core`、`whisper-cuda`、`whisper-cpu`、`funasr-cuda`、
  `funasr-cpu`、`torch-cpu`、`convert`）。首次起動只裝 `core`；揀模型下載時
  再按該模型嘅引擎、係咪需要 CT2 轉換同 GPU 狀態補裝缺少嘅 profile。
  `torch-cpu` 用於進行 HF→CT2 轉換且未安裝 `funasr-*` 時自動補裝，提供轉換
  所需嘅 PyTorch CPU；若已有 `torch+cu121`（`funasr-cuda`）就唔會補裝，
  以免降級 CUDA。
