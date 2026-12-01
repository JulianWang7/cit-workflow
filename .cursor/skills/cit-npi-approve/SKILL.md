---
name: cit-npi-approve
description: |
  CIT NPI N4：方案定型，写出 approved_plan.json（NPI_PLAN_APPROVED）并更新 plan_bank/npi。
  触发：cit-npi-approve、n4_approve、NPI_PLAN_APPROVED。
---

# cit-npi-approve — 方案定型（N4）

## 目标

确认 mapping（含每项 1..N 配置文件）后冻结 `approved_plan.json`，写入 `plan_bank/<PRODUCT>/npi/`。

## 规则

- `needs_human_design=true` 的项必须进 `deferred[]` 或人工补全后才能批准
- `marker` 必须为 `NPI_PLAN_APPROVED`
- 可用：

```powershell
.\.venv\Scripts\python.exe -c "from citfix.npi.batch import apply_approved_plan; ..."
```

## 门禁

定型前 `gates.auto_test_allowed=false`。批准后仍须单独打开测试门禁；**不得**因 N4 完成就进入全自动测试。
