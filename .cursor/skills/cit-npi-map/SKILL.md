---
name: cit-npi-map
description: |
  CIT NPI N3：将 selected_items 映射到一个或多个 CIT XML/YAML 配置，产出 mapping_draft。
  触发：cit-npi-map、n3_map、NPI_MAPPING_DRAFT。
---

# cit-npi-map — 测项 ↔ 配置映射（N3）

## 目标

每个测项绑定 **1..N** 个配置文件（cit3 XML 或 cit4 YAML），结合 `plan_bank` 软硬件环境补全 `impl_classes` / keys / evidence。

## 前置

- 正式：`n2_select/output/selected_items.json`
- 引擎已写：`n3_map/output/mapping_draft.json`（词表草案）+ `intermediate/AGENT_BRIEF.md`
- `project_info.cit_lineage`：**默认 cit3**；仅当无法覆盖或需定制 APK 时改 cit4

## 工具流程

```text
Read AGENT_BRIEF.md + mapping_draft.json + plan_bank/.../project_info.json
  → set_workspace(code_root / cit_source_root)
  → search_code_tool / locate_files_tool（类名、xml key、yaml test）
  → 更新 mapping_draft 或另写 mapping_enriched.json
  → 人工项只写 intermediate/human_case_proposal.json（禁止直写 registry 终值）
```

## 输出契约

| 字段 | 要求 |
|------|------|
| `marker` | `NPI_MAPPING_DRAFT` |
| `items[].config_file_bindings[]` | path + keys + action |
| `items[].confidence` | 0..1 |
| `items[].needs_human_design` | 低置信或未命中词表 |

## 与相邻

下：`cit-npi-approve`（N4）。禁止在本阶段开启全自动 CIT Runner。
