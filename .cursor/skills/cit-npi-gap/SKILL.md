---
name: cit-npi-gap
description: |
  CIT NPI N8：从禅道 Bug（如缺少某测项）解析缺失测项并入项目 NPI 补全。
  入口：/citfix npi <alias> --from-bug <id>。触发：cit-npi-gap、98133、缺少测试项。
---

# cit-npi-gap — 禅道缺失测项补全（N8）

## 目标

仅凭禅道 Bug ID 分析「缺少某某测试」类问题，生成 `gap_item.json` 并进入 N2/N3 映射链，适配现有 citfix 流程。

## 入口

```text
/citfix npi srm6690d --from-bug 98133
/citfix npi slm927d --from-bug 98133 --dry-run
```

示例 Bug #98133：标题「【CIT】缺少USB3.0测试」→ 提出 `USB3.0测试` 并映射 `Usb3Test` 配置。

## 流程

```text
zentao_get_bug(id)
  → citfix/npi/gap_from_bug.py 确定性提取测项名
  → gap_item.json (NPI_GAP_FROM_BUG)
  → selected_items + mapping_draft
  → cit-npi-map 补证据 → cit-npi-approve → plan_bank/npi
  → 实现修复仍走 /citfix <bug_id> 07–14（若已有缺陷修复）
```

## 边界

- 不替代单 Bug debug 主链；缺口测项入库后，代码修复用 `/citfix {id}`
- 提取失败 → CHECKPOINT，人工补 `missing_item_name` 后 `--resume`
