---
name: cit-npi-ingest
description: |
  CIT NPI N1：将项目 CIT 测试需求 Excel 确定性归一化为 npi_items.json。
  入口：/citfix npi <alias> <xlsx_path>；禁止 --excel。
  触发：cit-npi-ingest、n1_ingest、NPI_ITEMS_READY。
---

# cit-npi-ingest — NPI Excel 归一化（N1）

## 目标

把 NPI「CIT 功能测试需求项列表」xlsx 冻结为可复现 JSON：`npi_items.json`（`marker=NPI_ITEMS_READY`）。

## 入口

```text
/citfix npi srm6690d C:\Users\...\SRM6690D-CIT功能测试需求项列表-可用版.xlsx
/citfix npi srm6690d <xlsx> --dry-run
/citfix npi srm6690d --resume
```

底层：

```powershell
.\.venv\Scripts\python.exe scripts\citfix.py npi srm6690d "<xlsx>" --dry-run
```

## 重点列

必须存在且在**任务启动前已填妥**（执行期禁止猜测终值）：

| 列 | JSON 字段 |
|----|-----------|
| 测试项名称 | `name` |
| 判断方式 | `judge_raw` → `judge_label` / `judge_mode` |
| 测试方法及判定标准 | `criteria`（另产 `judge_derived_*` 仅作旁路） |
| 备注 | `note` |
| 是否需要测试 | `required_raw` → `required` ∈ yes\|no |

空/`○是 ○否` 未选 / 未知判断方式 → `gate.ready_for_select=false` → **blocked**。

## 确定性

同一 xlsx 字节 → 同一 `content_sha256`（实现：`citfix/npi/excel_normalize.py`）。禁止 LLM 改写 judge/required 终值。

## 产物

`runs/<PRODUCT>/CIT-NPI-*/n1_ingest/output/npi_items.json`

## 与相邻

下：N2 select → N3 `cit-npi-map` → N4 `cit-npi-approve`。  
全自动测试门禁默认关闭（见 `contracts/citfix_npi_pipeline.json`）。
