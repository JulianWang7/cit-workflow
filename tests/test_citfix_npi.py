"""Tests for CIT NPI Excel normalize, CLI, gap-from-bug, determinism."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from citfix.cli_parse import parse_citfix_text
from citfix.npi.excel_normalize import (
    document_content_sha256,
    dumps_canonical,
    normalize_cit_req_xlsx,
)
from citfix.npi.gap_from_bug import analyze_missing_item_from_bug, extract_missing_item_name
from citfix.npi.judge_rules import (
    JUDGE_AUTO,
    JUDGE_HUMAN,
    derive_judge_from_criteria,
    parse_required_cell,
    required_yes_deterministic,
)


class VerifyModeVocabTests(unittest.TestCase):
    def test_human_not_manual_for_verify_mode(self) -> None:
        """Pipeline verify_mode is human; CIT APK flag is manual."""
        from citfix.human_cases import VERIFY_MODES
        from citfix.npi.excel_normalize import _cit_flag_candidate, _verify_mode_candidate

        self.assertIn("human", VERIFY_MODES)
        self.assertNotIn("manual", VERIFY_MODES)
        self.assertEqual(_verify_mode_candidate("human"), "human")
        self.assertEqual(_cit_flag_candidate("human"), "manual")
        self.assertEqual(_verify_mode_candidate("auto_judge"), "auto")
        self.assertEqual(_cit_flag_candidate("auto_judge"), "auto")


class JudgeRulesTests(unittest.TestCase):
    def test_required_parse(self) -> None:
        self.assertEqual(parse_required_cell("是")[0], "yes")
        self.assertEqual(parse_required_cell("否")[0], "no")
        self.assertEqual(parse_required_cell("o是  o否")[0], "pending")
        self.assertEqual(parse_required_cell("")[0], "pending")

    def test_derive_stable(self) -> None:
        a1 = derive_judge_from_criteria("软件自动判断；检测到三个轴数值有变化")
        a2 = derive_judge_from_criteria("软件自动判断；检测到三个轴数值有变化")
        self.assertEqual(a1, a2)
        self.assertEqual(a1[0], JUDGE_AUTO)

        h1 = derive_judge_from_criteria("观察屏幕背光是否符合要求，点击测试通过")
        self.assertEqual(h1[0], JUDGE_HUMAN)

    def test_yes_ratio_deterministic(self) -> None:
        k = "SRM6690D:PCBA:001:系统信息测试"
        self.assertEqual(
            required_yes_deterministic(k, yes_ratio_percent=95),
            required_yes_deterministic(k, yes_ratio_percent=95),
        )


class GapBugTests(unittest.TestCase):
    def test_extract_98133_title(self) -> None:
        name = extract_missing_item_name("【CIT】缺少USB3.0测试", "【预期结果】有USB3.0测试")
        self.assertIsNotNone(name)
        assert name is not None
        self.assertIn("USB3.0", name)

    def test_analyze_payload(self) -> None:
        doc = analyze_missing_item_from_bug(
            bug_id="98133",
            project_alias="slm927d",
            product_name="SLM927D",
            bug_payload={
                "title": "【CIT】缺少USB3.0测试",
                "steps": "【预期结果】有USB3.0测试\n【实际结果】无USB3.0测试",
            },
        )
        self.assertEqual(doc["marker"], "NPI_GAP_FROM_BUG")
        self.assertEqual(doc["missing_item_name"], "USB3.0测试")
        self.assertEqual(len(doc["proposed_items"]), 1)


class CliNpiTests(unittest.TestCase):
    def test_npi_path(self) -> None:
        cmd = parse_citfix_text(
            r'/citfix npi srm6690d C:\Users\Administrator\Desktop\a.xlsx --dry-run'
        )
        self.assertEqual(cmd.kind, "npi")
        self.assertEqual(cmd.project_alias, "srm6690d")
        self.assertTrue(str(cmd.excel_path).endswith("a.xlsx"))
        self.assertTrue(cmd.dry_run)

    def test_npi_from_bug(self) -> None:
        cmd = parse_citfix_text("/citfix npi srm6690d --from-bug 98133")
        self.assertEqual(cmd.from_bug_id, "98133")
        self.assertIsNone(cmd.excel_path)

    def test_excel_flag_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_citfix_text("/citfix npi srm6690d --excel a.xlsx")

    def test_resume_without_path(self) -> None:
        cmd = parse_citfix_text("/citfix npi srm6690d --resume")
        self.assertTrue(cmd.resume)

    def test_continue_build(self) -> None:
        cmd = parse_citfix_text("/citfix npi slb783 --continue-build")
        self.assertTrue(cmd.continue_build)
        self.assertFalse(cmd.enable_auto_test)

    def test_continue_build_enable_auto(self) -> None:
        cmd = parse_citfix_text(
            "/citfix npi slb783 --continue-build --enable-auto-test"
        )
        self.assertTrue(cmd.continue_build)
        self.assertTrue(cmd.enable_auto_test)

    def test_enable_auto_without_continue_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_citfix_text("/citfix npi slb783 --enable-auto-test")


class HandoffBuildUnitTests(unittest.TestCase):
    def test_synthetic_bug_id_stable(self) -> None:
        from citfix.npi.handoff_build import synthetic_npi_bug_id

        a = synthetic_npi_bug_id("CIT-NPI-20260907-SLB783")
        b = synthetic_npi_bug_id("CIT-NPI-20260907-SLB783")
        self.assertEqual(a, b)
        self.assertTrue(a.startswith("7"))
        self.assertEqual(len(a), 6)
        self.assertTrue(a.isdigit())

    def test_verify_mode_hybrid(self) -> None:
        from citfix.npi.handoff_build import _verify_mode_for_items

        self.assertEqual(
            _verify_mode_for_items(
                [
                    {"verify_mode_candidate": "auto"},
                    {"verify_mode_candidate": "human"},
                ]
            ),
            "hybrid",
        )
        self.assertEqual(
            _verify_mode_for_items([{"verify_mode_candidate": "auto"}]),
            "auto",
        )


class NormalizeIntegrationTests(unittest.TestCase):
    def test_roundtrip_if_usable_xlsx_exists(self) -> None:
        desktop = Path.home() / "Desktop"
        usable = desktop / "SRM6690D-CIT功能测试需求项列表-可用版.xlsx"
        template = desktop / "SRM6690D-CIT功能测试需求项列表.xlsx"
        if not usable.is_file():
            if not template.is_file():
                self.skipTest("template xlsx not on Desktop")
            import importlib.util

            gen_path = Path(__file__).resolve().parents[1] / "scripts" / "cit_npi_generate_excel.py"
            spec = importlib.util.spec_from_file_location("cit_npi_generate_excel", gen_path)
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.generate(template, usable)

        d1 = normalize_cit_req_xlsx(usable, project_alias="srm6690d", product_name="SRM6690D")
        d2 = normalize_cit_req_xlsx(usable, project_alias="srm6690d", product_name="SRM6690D")
        self.assertEqual(document_content_sha256(d1), document_content_sha256(d2))
        self.assertEqual(dumps_canonical(d1), dumps_canonical(d2))
        self.assertTrue(d1["gate"]["ready_for_select"])
        self.assertGreaterEqual(d1["stats"]["item_count"], 20)
        # ~95% yes — allow loose band for small N
        ratio = d1["stats"]["required_yes"] / d1["stats"]["item_count"]
        self.assertGreaterEqual(ratio, 0.85)
        self.assertLessEqual(ratio, 1.0)


if __name__ == "__main__":
    unittest.main()
