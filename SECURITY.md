# 安全政策 (Security Policy)

**English summary:** WhisperTrad is a local, offline Windows dictation tool with no remote server or account system. Please report vulnerabilities privately via GitHub Private Vulnerability Reporting or email `kevinli8831@gmail.com`; do not disclose unfixed issues in public Issues or PRs. This is a personal project maintained on a best-effort basis (target acknowledgement within 72 hours, no commercial SLA).

## 支援版本 (Supported Versions)

| 版本 | 支援狀態 |
| --- | --- |
| `v1.1.x` | ✅ 支援 |
| `v1.0.x` | ❌ 建議升級至 `v1.1.x` |

## 回報漏洞 (Reporting a Vulnerability)

### 優先途徑：GitHub Private Vulnerability Reporting

請使用 [GitHub Private Vulnerability Reporting](https://github.com/kevinli8831/WhisperTrad/security/advisories/new) 私下回報。

> 注意：此頁面需要維護者先喺 repo Settings 開啟 Private Vulnerability Reporting。如果頁面未啟用，請改用以下電郵方式。

### 電郵聯絡

如無法使用 GitHub 私密回報，請電郵至 **kevinli8831@gmail.com**。

### 公開披露要求

- **切勿**於公開 Issue、PR 或討論中披露尚未修復嘅安全漏洞。
- 請提供足夠資料協助重現同評估影響，例如：受影響版本、Windows 版本、重現步驟、影響範圍、相關 log 或截圖（貼上 `app.log` 或 `runtime/bootstrap.log` 前，請先檢查並移除敏感路徑或個人資訊）。
- 請給予維護者合理時間修復同協調公開時機。

## 回覆期望

我會盡力喺 **72 小時**內確認收到你嘅回報，並按嚴重程度同你協調修復與公開時機。WhisperTrad 係個人維護項目，唔作 SLA 商業保證。

## 安全範圍與用戶提示

- WhisperTrad 係本機離線聽寫工具，**冇遠端伺服器或帳戶系統**；主要風險面係本機檔案、下載模型來源、執行環境安裝與第三方依賴。
- 建議只從官方 [GitHub Releases](https://github.com/kevinli8831/WhisperTrad/releases) 下載，並核對 `SHA256SUMS.txt` 嘅 SHA-256 校驗值。
- 安裝來自第三方自訂 Hugging Face repo 嘅模型有風險；請核實 repo 來源同維護者，先至安裝。
- 提交 `app.log` 或 `runtime/bootstrap.log` 前，請先檢查並移除敏感路徑或個人資訊。
- 如發現依賴套件有已知漏洞，亦歡迎按上述私密途徑通知，以便評估是否需更新鎖定版本。
