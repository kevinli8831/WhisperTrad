## 改動摘要 (Summary)

<!-- 用一兩句講清楚呢個 PR 做咩、點解要做。 -->

## 相關 Issue (Related Issue)

<!-- 例如：Closes #123；如無相關 Issue 可寫「無」。 -->

## 改動類型 (Type of change)

- [ ] Bug 修復 (Bug fix)
- [ ] 新功能 (Feature)
- [ ] 文件 (Docs)
- [ ] CI 或工程 (CI / tooling)
- [ ] 重構 (Refactor)

## 驗證清單 (Verification)

- [ ] `.venv\Scripts\python.exe -m unittest discover -p "test_*.py"` 已通過（請喺下方貼結果摘要）
- [ ] `.venv\Scripts\python.exe tools/check.py` 已通過
- [ ] 如有行為改動，已補充對應測試（含邊界／負面案例）
- [ ] 如有架構或術語變動，已更新 `docs/adr/` 或 `docs/glossary.md`
- [ ] 未夾帶本機／執行期檔案（`settings.json`、`app.log`、`.models/`、`*.wav` 等）

### 測試結果摘要 (Test result summary)

<!-- 貼上 unittest 同 check.py 嘅通過摘要。 -->

```text
```

## 風險／注意事項 (Notes for reviewers)

<!-- 有咩位想 reviewer 特別留意？有冇已知限制或後續工作？ -->
