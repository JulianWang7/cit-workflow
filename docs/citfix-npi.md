# CIT NPI 需求表接入（实现摘要）

## 入口

```text
/citfix npi <alias> <xlsx_path> [--dry-run] [--resume] [--new]
/citfix npi <alias> --from-bug <bug_id>
/citfix npi <alias> --continue-build [--enable-auto-test] [--new] [--device SN]
```

废弃：`--excel`。

## NPI → 共享 09–12（ISS-001）

N4 `approved_plan.json` 定型后：

1. `/citfix npi <alias> --continue-build`  
   - 写 `n5_build_handoff/output/build_handoff.json`  
   - 新建子 run `CIT-NPI-BUILD-<day>-<ALIAS>`（合成 `bug_id=7xxxxx`）  
   - 预置 `06_context_snapshot` + 配置类 `08_changes/change_*.json` + `npi_build/output/test_plan.json`  
   - **`auto_test_allowed` 仍为 false**（仅接线，不开测）
2. `/citfix npi <alias> --continue-build --enable-auto-test`  
   - 打开门禁，以 `entry_mode=citfix_npi_build` 进入共享 `09–12`（跳过 01–08）  
   - Agent 段卡点后：`/citfix <synthetic_bug_id> --resume`

契约：`contracts/citfix_npi_pipeline.json`（n5）+ `contracts/citfix_pipeline.json`（`citfix_npi_build`）。

## 搁置能力

**多设备多开 cursor-cli 并行解 Bug**（含 NPI 批后并行修多项）已搁置：见 `docs/citfix-batch-api.md` §0 与知识库 EXP-CIT-019 ISS-003。现行仅串行 `/citfix project` / 单 bug。

## verification 双词汇（勿混用）

| 字段 | 合法值 | 权威 | 用途 |
|------|--------|------|------|
| `verify_mode` / `verify_mode_candidate` | `auto` \| `human` \| `hybrid` | `citfix/human_cases.py` `VERIFY_MODES`；`docs/citfix-stage-gates.md` | citfix 流水线门禁 / 13 Human Gate |
| `flag` / `cit_flag_candidate` | `auto` \| `manual` \| … | CIT APK 配置（cit3 XML / cit4 YAML，见 EXP-CIT-001） | 测项在 APK 内的执行形态 |

**人工检测项在流水线字段上必须是 `human`，不是 `manual`。**  
`manual` 只出现在 CIT 配置 `flag`（以及 N3 `mapping_draft.items[].flag`）。

NPI 归一化同时写出两字段，避免再混淆。

## 门禁（CIT Runner / 全自动测试）

设计意图（已实现为 batch `gates`）：

1. **在步骤⑤全自动测试之前**，必须先完成 **N1/N2 结构化证据**（`npi_items.json` / `selected_items.json`）与判断方式、是否测试的确定性门禁。
2. 未定型（N4）前 `auto_test_allowed=false`，**不得随意进入全自动测试**。
3. N4 之后须显式 `--continue-build --enable-auto-test` 才打开门禁进入 09–12。
4. 这与「CIT Runner CLI 尚未落地」一致：缺 Runner 时更要用结构化产物卡死乱跳测。

## cit3 / cit4

- 大部分项目：`cit_lineage=cit3`（`plan_bank/.../project_info.json`）。
- 标准测项无法覆盖、需定制 APK：再升 `cit4`。

## 模块

| 路径 | 职责 |
|------|------|
| `citfix/npi/excel_normalize.py` | 确定性 Excel→JSON |
| `citfix/npi/judge_rules.py` | 判断方式/是否测试解析与派生 |
| `citfix/npi/name_map.py` | 测项→XML/YAML 词表草案 |
| `citfix/npi/batch.py` | NPI batch 编排 |
| `citfix/npi/handoff_build.py` | N4→09–12 handoff（ISS-001） |
| `citfix/npi/gap_from_bug.py` | N8 禅道缺失项 |
| `scripts/cit_npi_generate_excel.py` | 从模板生成可用表 |

## 生成可用 Excel

```powershell
.\.venv\Scripts\python.exe scripts\cit_npi_generate_excel.py
```

默认写出桌面：`SRM6690D-CIT功能测试需求项列表-可用版.xlsx`。
