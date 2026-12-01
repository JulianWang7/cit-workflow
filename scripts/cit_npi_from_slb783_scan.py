#!/usr/bin/env python3
"""Scan SLB783 cit3 XML configs → generate NPI CIT req xlsx + self-test.

Sources (110 server, mirrored under fixtures/npi/slb783/):
  - vendor/meig/apps/cit/etc/cit_pcba_auto_test_config.xml
  - vendor/meig/apps/cit/etc/cit_config.xml  (<pcba_config>)

verify_mode_candidate uses citfix VERIFY_MODES: auto|human|hybrid
cit_flag_candidate uses CIT APK flag vocabulary: auto|manual
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from citfix.npi.excel_normalize import (  # noqa: E402
    document_content_sha256,
    normalize_cit_req_xlsx,
)
from citfix.npi.judge_rules import JUDGE_AUTO, JUDGE_HUMAN  # noqa: E402

# Activity / class → Chinese display name (SLB783 cit3)
_CLASS_CN: dict[str, str] = {
    "SoftwareVersionActivity": "系统信息测试",
    "SoftwareVersionActivity2": "系统信息测试",
    "Sim1CardActivity": "SIM卡1测试",
    "EsimCardActivity": "eSIM卡测试",
    "SIMActivity": "SIM卡测试",
    "StorageCardActivity": "T卡热插拔测试",
    "BluetoothActivity": "蓝牙测试",
    "WifiActivity": "WiFi测试",
    "MT596GpsActivity": "GPS测试",
    "GpsActivity": "GPS测试",
    "MCU1TestActivity": "MCU1测试",
    "PPSActivity": "PPS测试",
    "IMUActivity": "IMU测试",
    "ACCActivity": "加速度计测试",
    "XVSActivity": "XVS测试",
    "McuVersionActivity": "MCU版本测试",
    "RecordActivity": "录音测试",
    "SpeakerActivity": "喇叭测试",
    "KeyboardActivity": "按键测试",
    "UartActivity": "UART测试",
    "FanTestActivity": "风扇测试",
    "USB3TestActivity": "USB3.0测试",
    "FrontCameraVersionActivity": "前摄像头版本测试",
    "RearCameraVersionActivity": "后摄像头版本测试",
    "FrontCameraSNActivity": "前摄像头SN测试",
    "Camera1ScanActivity": "摄像头1扫码测试",
    "Camera2ScanActivity": "摄像头2扫码测试",
    "LEDActivity": "LED测试",
    "NTCTemperatureActivity": "NTC温度测试",
    "UsbOtgActivity": "USB OTG测试",
    "NetworkTestActivity": "网络测试",
    "SignalActivity": "信号测试",
    "GSensorActivity": "重力传感器测试",
    "GSensorActivity2": "重力传感器2测试",
    "EComPassActivity": "指南针测试",
    "LSensorActivity": "光感测试",
    "PSensorActivity": "近距离传感器测试",
    "GyroMeterActivity": "陀螺仪测试",
    "PCABReceiverActivity": "听筒测试",
    "SecondPhoneLoopBackTestActivity": "主副MIC回环测试",
    "LCDBrightnessActivity": "背光测试",
    "LCDRGBActivity": "LCM测试",
    "LEDBatterySwitchActivity": "电池指示灯测试",
    "LEDRGB1Activity": "RGB灯1测试",
    "LEDRGB2Activity": "RGB灯2测试",
    "LEDKeyBacklightActivity": "按键背光测试",
    "ButtonLightActivity": "按键灯测试",
    "FlashLight_NewActivity": "闪光灯测试",
    "RearCameraAutoActivity": "后摄像头测试",
    "VibratorActivity": "马达测试",
    "NFCActivity": "NFC测试",
    "EarPhoneMicActivity": "耳机MIC测试",
    "UHFTestActivity": "UHF测试",
    "BatteryChargePCBAActivity": "充电测试",
    "SecondaryBatteryActivity": "备份电池测试",
    "CradleChargeActivity": "底座充电测试",
    "CradleChargeOtgActivity": "底座充电OTG测试",
    "ReaderConfigScanActivity": "扫码配置测试",
    "TouchTestActivity": "触控测试",
    "MutiTouchTestActivity": "多点触控测试",
    "RtcActivity": "RTC测试",
    "PSAMActivity": "PSAM测试",
}

# Classes that typically need human observation / click on PCBA continuous or MMI
_HUMAN_CLASSES: frozenset[str] = frozenset(
    {
        "KeyboardActivity",
        "SpeakerActivity",
        "RecordActivity",
        "PCABReceiverActivity",
        "SecondPhoneLoopBackTestActivity",
        "EarPhoneMicActivity",
        "LCDBrightnessActivity",
        "LCDRGBActivity",
        "LEDActivity",
        "LEDBatterySwitchActivity",
        "LEDRGB1Activity",
        "LEDRGB2Activity",
        "LEDKeyBacklightActivity",
        "ButtonLightActivity",
        "FlashLight_NewActivity",
        "RearCameraAutoActivity",
        "FrontCameraVersionActivity",
        "RearCameraVersionActivity",
        "FrontCameraSNActivity",
        "Camera1ScanActivity",
        "Camera2ScanActivity",
        "VibratorActivity",
        "TouchTestActivity",
        "MutiTouchTestActivity",
        "UHFTestActivity",
        "NFCActivity",
        "ReaderConfigScanActivity",
    }
)


def _strip_comments(xml_text: str) -> str:
    return re.sub(r"<!--.*?-->", "", xml_text, flags=re.S)


def parse_pcba_auto(path: Path) -> list[dict]:
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    items: list[dict] = []
    for line in root.findall("test_line"):
        cls = (line.findtext("item_class") or "").strip()
        cmd = (line.findtext("item_cmd_id") or "").strip()
        if not cls:
            continue
        items.append(
            {
                "class": cls,
                "cmd_id": cmd,
                "source_xml": "cit_pcba_auto_test_config.xml",
                "station_hint": "PCBA_AUTO",
                "in_auto_line": True,
            }
        )
    return items


def parse_pcba_config_section(path: Path, section: str = "pcba_config") -> list[dict]:
    text = _strip_comments(path.read_text(encoding="utf-8"))
    root = ET.fromstring(text)
    node = root.find(section)
    if node is None or not (node.text or "").strip():
        return []
    raw = node.text or ""
    classes = [c.strip().rstrip(",") for c in raw.replace("\n", ",").split(",") if c.strip()]
    # ElementTree may leave only text; also handle children if any
    items: list[dict] = []
    for cls in classes:
        if not cls or cls.startswith("<"):
            continue
        items.append(
            {
                "class": cls,
                "cmd_id": "",
                "source_xml": f"cit_config.xml#{section}",
                "station_hint": "PCBA",
                "in_auto_line": False,
            }
        )
    return items


def _cn_name(cls: str) -> str:
    if cls in _CLASS_CN:
        return _CLASS_CN[cls]
    # Fallback: strip Activity suffix
    base = re.sub(r"Activity\d*$", "", cls)
    base = re.sub(r"([a-z])([A-Z])", r"\1 \2", base)
    return f"{base}测试"


def _judge_for(cls: str, in_auto_line: bool) -> tuple[str, str, str]:
    """Return (judge_label, verify_mode_candidate, cit_flag_candidate)."""
    if cls in _HUMAN_CLASSES:
        return JUDGE_HUMAN, "human", "manual"
    if in_auto_line:
        return JUDGE_AUTO, "auto", "auto"
    # pcba_config default: sensors/network often auto
    autoish = (
        "Sensor",
        "Wifi",
        "Bluetooth",
        "Gps",
        "Storage",
        "SIM",
        "Esim",
        "USB",
        "Usb",
        "Charge",
        "Battery",
        "SoftwareVersion",
        "Network",
        "Signal",
        "MCU",
        "PPS",
        "IMU",
        "ACC",
        "XVS",
        "Uart",
        "Fan",
        "NTC",
        "Rtc",
        "GSensor",
        "Gyro",
        "LSensor",
        "PSensor",
        "EComPass",
    )
    if any(k in cls for k in autoish):
        return JUDGE_AUTO, "auto", "auto"
    return JUDGE_HUMAN, "human", "manual"


def merge_unique(auto_items: list[dict], pcba_items: list[dict]) -> list[dict]:
    """Prefer auto-line metadata when class appears in both."""
    by_cls: dict[str, dict] = {}
    for it in pcba_items + auto_items:  # auto last wins
        by_cls[it["class"]] = it
    # stable order: auto line order first, then remaining pcba
    ordered: list[dict] = []
    seen: set[str] = set()
    for it in auto_items:
        ordered.append(by_cls[it["class"]])
        seen.add(it["class"])
    for it in pcba_items:
        if it["class"] not in seen:
            ordered.append(by_cls[it["class"]])
            seen.add(it["class"])
    return ordered


def criteria_for(cls: str, verify_mode: str, source: str) -> str:
    if verify_mode == "auto":
        return (
            f"软件自动判断；CIT3 类 {cls}（来源 {source}）"
            f"检测到有效结果则自动通过，否则需人工点失败继续。"
        )
    return (
        f"人工操作，观察界面与外设反馈；CIT3 类 {cls}（来源 {source}）"
        f"符合要求点击测试通过，否则点击失败按钮继续下一项。"
    )


def build_rows(merged: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for i, it in enumerate(merged, start=1):
        cls = it["class"]
        judge, vmode, flag = _judge_for(cls, bool(it.get("in_auto_line")))
        # Re-apply with class from merged (auto flag)
        if it.get("in_auto_line") and cls not in _HUMAN_CLASSES:
            judge, vmode, flag = JUDGE_AUTO, "auto", "auto"
        name = _cn_name(cls)
        rows.append(
            {
                "seq": i,
                "name": name,
                "judge_label": judge,
                "verify_mode_candidate": vmode,
                "cit_flag_candidate": flag,
                "criteria": criteria_for(cls, vmode, it["source_xml"]),
                "note": f"{cls}" + (f" cmd={it['cmd_id']}" if it.get("cmd_id") else ""),
                "required": "是",
                "class": cls,
                "source_xml": it["source_xml"],
                "in_auto_line": bool(it.get("in_auto_line")),
            }
        )
    # Deterministic ~5% 否
    scored = sorted(
        (
            (
                hashlib.sha256(f"SLB783:PCBA:{r['seq']:03d}:{r['name']}".encode()).hexdigest(),
                r["seq"],
            )
            for r in rows
        ),
        key=lambda x: x[0],
    )
    no_count = max(1, (len(rows) * 5 + 99) // 100)
    no_seqs = {seq for _, seq in scored[:no_count]}
    for r in rows:
        if r["seq"] in no_seqs:
            r["required"] = "否"
    return rows


def write_xlsx(rows: list[dict], template: Path, output: Path) -> Path:
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font

    output.parent.mkdir(parents=True, exist_ok=True)
    if template.is_file():
        import shutil

        shutil.copy2(template, output)
        wb = load_workbook(output)
        # Replace PCBA sheet content under header
        if "PCBA CIT TEST" in wb.sheetnames:
            ws = wb["PCBA CIT TEST"]
        else:
            ws = wb.create_sheet("PCBA CIT TEST")
        # Clear old data rows (keep title/rules/header rows 1-3)
        if ws.max_row >= 4:
            ws.delete_rows(4, ws.max_row - 3)
        # Ensure header
        ws["A1"] = "CIT测试用例集成"
        ws["A2"] = (
            "1.所有测试项未测试状态为灰色字体、已测试PASS项为绿色字体、测试失败项为红色字体；\n"
            "2.所有测试项的失败按钮都应该是弹起可操作状态；\n"
            "3.自动判断测试项成功后应该自动进入下一个测试项目；"
        )
        headers = ["归类", "顺序", "测试项名称", "判断方式", "测试方法及判定标准", "备注", "是否需要测试"]
        for col, h in enumerate(headers, start=1):
            ws.cell(3, col).value = h
        start_row = 4
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "PCBA CIT TEST"
        ws["A1"] = "CIT测试用例集成 — SLB783"
        headers = ["归类", "顺序", "测试项名称", "判断方式", "测试方法及判定标准", "备注", "是否需要测试"]
        for col, h in enumerate(headers, start=1):
            ws.cell(3, col).value = h
        start_row = 4

    # Cover / integration sheets if missing
    if "封面" not in wb.sheetnames:
        cover = wb.create_sheet("封面", 0)
        cover["A1"] = "美格智能技术股份有限公司"
        cover["A3"] = "功能CIT测试需求项列表规范\n阶段:NPI\n项目:SLB783"
    if "软件集成需求" not in wb.sheetnames:
        integ = wb.create_sheet("软件集成需求", 1)
        integ["A1"] = "生产软件版本测试需求表"
        integ["A2"] = "序号"
        integ["B2"] = "软件版本生产测试需求："
        integ["A3"] = 1
        integ["B3"] = "主板生产测试需要有SMT连续测试项；"
        integ["C3"] = "Function Test"

    for i, r in enumerate(rows):
        row = start_row + i
        ws.cell(row, 1).value = None
        ws.cell(row, 2).value = r["seq"]
        ws.cell(row, 3).value = r["name"]
        ws.cell(row, 4).value = r["judge_label"]
        ws.cell(row, 5).value = r["criteria"]
        ws.cell(row, 6).value = r["note"]
        ws.cell(row, 7).value = r["required"]
        ws.cell(row, 5).alignment = Alignment(wrap_text=True)

    # Signature block
    sig = start_row + len(rows)
    ws.cell(sig, 1).value = "评审会签"
    ws.cell(sig + 1, 1).value = "会签日期："
    ws.cell(sig + 2, 1).value = "产品经理："
    ws.cell(sig + 3, 1).value = "软件部："

    # Scan meta sheet
    if "扫描来源" in wb.sheetnames:
        del wb["扫描来源"]
    meta = wb.create_sheet("扫描来源")
    meta["A1"] = "project"
    meta["B1"] = "SLB783"
    meta["A2"] = "server"
    meta["B2"] = "110"
    meta["A3"] = "cit_lineage"
    meta["B3"] = "cit3"
    meta["A4"] = "config_dir"
    meta["B4"] = "vendor/meig/apps/cit/etc/"
    meta["A5"] = "verify_mode_vocab"
    meta["B5"] = "auto|human|hybrid (NOT manual)"
    meta["A6"] = "cit_flag_vocab"
    meta["B6"] = "auto|manual"
    meta["A8"] = "seq"
    meta["B8"] = "class"
    meta["C8"] = "verify_mode_candidate"
    meta["D8"] = "cit_flag_candidate"
    meta["E8"] = "source_xml"
    for i, r in enumerate(rows):
        meta.cell(9 + i, 1).value = r["seq"]
        meta.cell(9 + i, 2).value = r["class"]
        meta.cell(9 + i, 3).value = r["verify_mode_candidate"]
        meta.cell(9 + i, 4).value = r["cit_flag_candidate"]
        meta.cell(9 + i, 5).value = r["source_xml"]

    wb.save(output)
    wb.close()
    return output


def self_test(xlsx: Path) -> dict:
    doc = normalize_cit_req_xlsx(xlsx, project_alias="slb783", product_name="SLB783")
    assert doc["gate"]["ready_for_select"], doc.get("issues")
    assert doc["stats"]["item_count"] > 0
    # dual field check
    for it in doc["items"]:
        vm = it["verify_mode_candidate"]
        assert vm in ("auto", "human", "hybrid"), vm
        assert it.get("cit_flag_candidate") in ("auto", "manual"), it
        if vm == "auto":
            assert it["cit_flag_candidate"] == "auto"
        if vm == "human":
            assert it["cit_flag_candidate"] == "manual"
        # never use manual as verify_mode
        assert vm != "manual"
    sha1 = document_content_sha256(doc)
    doc2 = normalize_cit_req_xlsx(xlsx, project_alias="slb783", product_name="SLB783")
    assert document_content_sha256(doc2) == sha1
    return {
        "ok": True,
        "stats": doc["stats"],
        "content_sha256": sha1,
        "sample": [
            {
                "name": x["name"],
                "verify_mode_candidate": x["verify_mode_candidate"],
                "cit_flag_candidate": x["cit_flag_candidate"],
                "judge_label": x["judge_label"],
                "required": x["required"],
            }
            for x in doc["items"][:5]
        ],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--fixture-dir",
        default=str(REPO / "fixtures" / "npi" / "slb783"),
    )
    p.add_argument(
        "--template",
        default=str(Path.home() / "Desktop" / "SRM6690D-CIT功能测试需求项列表.xlsx"),
    )
    p.add_argument(
        "--output",
        default=str(Path.home() / "Desktop" / "SLB783-CIT功能测试需求项列表.xlsx"),
    )
    p.add_argument("--skip-self-test", action="store_true")
    args = p.parse_args(argv)

    fixture = Path(args.fixture_dir)
    auto_xml = fixture / "cit_pcba_auto_test_config.xml"
    cfg_xml = fixture / "cit_config.xml"
    if not auto_xml.is_file() or not cfg_xml.is_file():
        print(f"Missing fixtures under {fixture}", file=sys.stderr)
        return 1

    auto_items = parse_pcba_auto(auto_xml)
    pcba_items = parse_pcba_config_section(cfg_xml, "pcba_config")
    merged = merge_unique(auto_items, pcba_items)
    rows = build_rows(merged)
    out = write_xlsx(rows, Path(args.template), Path(args.output))
    print(f"Wrote: {out}")
    print(f"items: {len(rows)}  auto_line={sum(1 for r in rows if r['in_auto_line'])}  "
          f"human={sum(1 for r in rows if r['verify_mode_candidate']=='human')}  "
          f"auto={sum(1 for r in rows if r['verify_mode_candidate']=='auto')}")

    scan_json = fixture / "scan_summary.json"
    import json

    scan_json.write_text(
        json.dumps(
            {
                "project": "SLB783",
                "server": "110",
                "cit_lineage": "cit3",
                "sources": [auto_xml.name, cfg_xml.name],
                "item_count": len(rows),
                "items": rows,
                "vocab": {
                    "verify_mode_candidate": ["auto", "human", "hybrid"],
                    "cit_flag_candidate": ["auto", "manual"],
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Scan summary: {scan_json}")

    if not args.skip_self_test:
        result = self_test(out)
        print("SELFTEST OK", json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
