"""Deterministic name → CIT config mapping lexicon (cit3 / cit4).

Produces draft mapping only; Agent skill may enrich with SSH evidence.
Does not invent project-specific paths beyond lineage defaults.
"""

from __future__ import annotations

import re
from typing import Any

# Chinese name (normalized compact) → mapping draft seed
_NAME_MAP: dict[str, dict[str, Any]] = {
    "系统信息测试": {
        "token": "system_info",
        "cit3_classes": ["com.cit.modules.systeminfo.SystemInfoTest"],
        "cit3_xml_keys": ["SystemInfo", "VersionInfo"],
        "cit4_tests": ["com.cit.modules.system.SystemInfoTest"],
    },
    "按键测试": {
        "token": "keypad",
        "cit3_classes": ["com.cit.modules.key.KeyTest"],
        "cit3_xml_keys": ["KeyTest", "Key"],
        "cit4_tests": ["com.cit.modules.key.KeyTest"],
        "default_flag": "manual",
    },
    "闪光灯测试": {
        "token": "flashlight",
        "cit3_classes": ["com.cit.modules.camera.FlashLightTest"],
        "cit3_xml_keys": ["FlashLight", "Flash"],
        "cit4_tests": ["com.cit.modules.camera.FlashLightTest"],
        "default_flag": "manual",
    },
    "多点触控测试": {
        "token": "multitouch",
        "cit3_classes": ["com.cit.modules.touch.MultiTouchTest"],
        "cit3_xml_keys": ["MultiTouch", "Touch"],
        "cit4_tests": ["com.cit.modules.touch.MultiTouchTest"],
        "default_flag": "manual",
    },
    "led测试": {
        "token": "led",
        "cit3_classes": ["com.cit.modules.led.LedTest"],
        "cit3_xml_keys": ["LED", "LedTest"],
        "cit4_tests": ["com.cit.modules.led.LedTest"],
        "default_flag": "manual",
    },
    "背光测试": {
        "token": "backlight",
        "cit3_classes": ["com.cit.modules.lcd.BackLightTest"],
        "cit3_xml_keys": ["BackLight", "Brightness"],
        "cit4_tests": ["com.cit.modules.lcd.BackLightTest"],
        "default_flag": "manual",
    },
    "lcm测试": {
        "token": "lcm",
        "cit3_classes": ["com.cit.modules.lcd.LcmTest"],
        "cit3_xml_keys": ["LCM", "LcdTest"],
        "cit4_tests": ["com.cit.modules.lcd.LcmTest"],
        "default_flag": "manual",
    },
    "马达测试": {
        "token": "vibrator",
        "cit3_classes": ["com.cit.modules.vibrator.VibratorTest"],
        "cit3_xml_keys": ["Vibrator", "Motor"],
        "cit4_tests": ["com.cit.modules.vibrator.VibratorTest"],
        "default_flag": "manual",
    },
    "前摄像头1测试": {
        "token": "camera_front_1",
        "cit3_classes": ["com.cit.modules.camera.FrontCameraTest"],
        "cit3_xml_keys": ["FrontCamera", "CameraFront"],
        "cit4_tests": ["com.cit.modules.camera.FrontCameraTest"],
        "default_flag": "manual",
    },
    "后摄像头1测试": {
        "token": "camera_rear_1",
        "cit3_classes": ["com.cit.modules.camera.BackCameraTest"],
        "cit3_xml_keys": ["BackCamera", "RearCamera"],
        "cit4_tests": ["com.cit.modules.camera.BackCameraTest"],
        "default_flag": "manual",
    },
    "后摄像头2测试": {
        "token": "camera_rear_2",
        "cit3_classes": ["com.cit.modules.camera.BackCamera2Test"],
        "cit3_xml_keys": ["BackCamera2"],
        "cit4_tests": ["com.cit.modules.camera.BackCamera2Test"],
        "default_flag": "manual",
    },
    "后摄像头3测试": {
        "token": "camera_rear_3",
        "cit3_classes": ["com.cit.modules.camera.BackCamera3Test"],
        "cit3_xml_keys": ["BackCamera3"],
        "cit4_tests": ["com.cit.modules.camera.BackCamera3Test"],
        "default_flag": "manual",
    },
    "充电测试": {
        "token": "charge",
        "cit3_classes": ["com.cit.modules.battery.ChargeTest"],
        "cit3_xml_keys": ["Charge", "BatteryCharge"],
        "cit4_tests": ["com.cit.modules.battery.ChargeTest"],
        "default_flag": "manual",
    },
    "usbhub测试": {
        "token": "usb_hub",
        "cit3_classes": ["com.cit.modules.usb.UsbHubTest"],
        "cit3_xml_keys": ["UsbHub", "USBHUB"],
        "cit4_tests": ["com.cit.modules.usb.UsbHubTest"],
    },
    "usb3.0otg测试": {
        "token": "usb3_otg",
        "cit3_classes": ["com.cit.modules.usb.Usb3Test", "com.cit.modules.usb.OtgTest"],
        "cit3_xml_keys": ["Usb3", "USB3", "OTG"],
        "cit4_tests": ["com.cit.modules.usb.Usb3Test"],
    },
    "usb3.0测试": {
        "token": "usb3",
        "cit3_classes": ["com.cit.modules.usb.Usb3Test"],
        "cit3_xml_keys": ["Usb3", "USB3"],
        "cit4_tests": ["com.cit.modules.usb.Usb3Test"],
    },
    "重力传感器测试": {
        "token": "gsensor",
        "cit3_classes": ["com.cit.modules.sensor.GSensorTest"],
        "cit3_xml_keys": ["GSensor", "Accelerometer"],
        "cit4_tests": ["com.cit.modules.sensor.GSensorTest"],
    },
    "指南针测试": {
        "token": "compass",
        "cit3_classes": ["com.cit.modules.sensor.CompassTest"],
        "cit3_xml_keys": ["Compass", "Magnetic"],
        "cit4_tests": ["com.cit.modules.sensor.CompassTest"],
    },
    "光感测试": {
        "token": "light_sensor",
        "cit3_classes": ["com.cit.modules.sensor.LightSensorTest"],
        "cit3_xml_keys": ["LightSensor", "ALS"],
        "cit4_tests": ["com.cit.modules.sensor.LightSensorTest"],
    },
    "近距离传感器测试": {
        "token": "proximity",
        "cit3_classes": ["com.cit.modules.sensor.ProximityTest"],
        "cit3_xml_keys": ["Proximity", "PS"],
        "cit4_tests": ["com.cit.modules.sensor.ProximityTest"],
    },
    "陀螺仪测试": {
        "token": "gyro",
        "cit3_classes": ["com.cit.modules.sensor.GyroTest"],
        "cit3_xml_keys": ["Gyro", "Gyroscope"],
        "cit4_tests": ["com.cit.modules.sensor.GyroTest"],
    },
    "sim卡1热插拔测试": {
        "token": "sim1_hotplug",
        "cit3_classes": ["com.cit.modules.sim.Sim1Test"],
        "cit3_xml_keys": ["SIM1", "SimCard1"],
        "cit4_tests": ["com.cit.modules.sim.Sim1Test"],
    },
    "sim卡2热插拔测试": {
        "token": "sim2_hotplug",
        "cit3_classes": ["com.cit.modules.sim.Sim2Test"],
        "cit3_xml_keys": ["SIM2", "SimCard2"],
        "cit4_tests": ["com.cit.modules.sim.Sim2Test"],
    },
    "t卡热插拔测试": {
        "token": "sdcard_hotplug",
        "cit3_classes": ["com.cit.modules.storage.SdCardTest"],
        "cit3_xml_keys": ["TFCard", "SDCard", "TCard"],
        "cit4_tests": ["com.cit.modules.storage.SdCardTest"],
    },
    "rj45测试": {
        "token": "rj45",
        "cit3_classes": ["com.cit.modules.ethernet.Rj45Test"],
        "cit3_xml_keys": ["RJ45", "Ethernet"],
        "cit4_tests": ["com.cit.modules.ethernet.Rj45Test"],
    },
    "wifi测试": {
        "token": "wifi",
        "cit3_classes": ["com.cit.modules.wifi.WifiTest"],
        "cit3_xml_keys": ["WIFI", "WiFi"],
        "cit4_tests": ["com.cit.modules.wifi.WifiTest"],
    },
    "蓝牙测试": {
        "token": "bluetooth",
        "cit3_classes": ["com.cit.modules.bt.BluetoothTest"],
        "cit3_xml_keys": ["BT", "Bluetooth"],
        "cit4_tests": ["com.cit.modules.bt.BluetoothTest"],
    },
    "gps测试": {
        "token": "gps",
        "cit3_classes": ["com.cit.modules.gps.GpsTest"],
        "cit3_xml_keys": ["GPS", "GNSS"],
        "cit4_tests": ["com.cit.modules.gps.GpsTest"],
    },
    "gpio测试": {
        "token": "gpio",
        "cit3_classes": ["com.cit.modules.gpio.GpioTest"],
        "cit3_xml_keys": ["GPIO"],
        "cit4_tests": ["com.cit.modules.gpio.GpioTest"],
    },
}


def _compact_name(name: str) -> str:
    s = re.sub(r"\s+", "", (name or "").strip()).lower()
    # unify full-width digits / dots already ascii in most sheets
    return s


def lookup_name(name: str) -> dict[str, Any] | None:
    key = _compact_name(name)
    # exact
    for k, v in _NAME_MAP.items():
        if _compact_name(k) == key:
            return dict(v)
    # contains
    for k, v in _NAME_MAP.items():
        ck = _compact_name(k)
        if ck in key or key in ck:
            return dict(v)
    return None


def default_config_paths(cit_lineage: str) -> list[str]:
    lineage = (cit_lineage or "cit3").strip().lower()
    if lineage.startswith("cit4"):
        return [
            "vendor/meig/etc/meig/config.yaml",
            "system/etc/meig/config.yaml",
        ]
    return [
        "vendor/meig/apps/cit/etc/cit_pcba_auto_test_config.xml",
        "vendor/meig/apps/cit/etc/cit_config.xml",
        "system/etc/meig/cit_pcba_auto_test_config.xml",
    ]


def build_mapping_draft(
    selected_items: list[dict[str, Any]],
    *,
    cit_lineage: str = "cit3",
    project_alias: str = "",
    product_name: str = "",
    config_paths_override: list[str] | None = None,
) -> dict[str, Any]:
    lineage = (cit_lineage or "cit3").strip().lower()
    base_paths = config_paths_override or default_config_paths(lineage)
    mapped: list[dict[str, Any]] = []
    unmapped: list[dict[str, Any]] = []
    human_proposals: list[dict[str, Any]] = []

    for it in selected_items:
        name = str(it.get("name") or "")
        seed = lookup_name(name)
        judge_mode = str(it.get("judge_mode") or "unknown")
        verify_mode = str(it.get("verify_mode_candidate") or "human")
        if judge_mode == "human":
            flag = "manual"
        elif judge_mode == "auto_judge":
            flag = "auto"
        else:
            flag = "manual"

        if seed and seed.get("default_flag") == "manual":
            flag = "manual"
            verify_mode = "human"

        if not seed:
            entry = {
                "item_id": it.get("item_id"),
                "name": name,
                "seq": it.get("seq"),
                "station": it.get("station"),
                "needs_human_design": True,
                "confidence": 0.0,
                "cit_lineage": lineage,
                "config_paths": list(base_paths),
                "impl_classes": [],
                "xml_keys": [],
                "yaml_tests": [],
                "flag": flag,
                "verify_mode_candidate": verify_mode,
                "evidence": [],
                "reason": "name_not_in_lexicon",
            }
            unmapped.append(entry)
            mapped.append(entry)
            continue

        impl = list(seed.get("cit4_tests") if lineage.startswith("cit4") else seed.get("cit3_classes") or [])
        xml_keys = list(seed.get("cit3_xml_keys") or [])
        conf = 0.72 if impl else 0.4
        entry = {
            "item_id": it.get("item_id"),
            "name": name,
            "seq": it.get("seq"),
            "station": it.get("station"),
            "token": seed.get("token"),
            "needs_human_design": conf < 0.6,
            "confidence": conf,
            "cit_lineage": lineage,
            "config_paths": list(base_paths),
            "impl_classes": impl,
            "xml_keys": xml_keys if not lineage.startswith("cit4") else [],
            "yaml_tests": list(seed.get("cit4_tests") or []) if lineage.startswith("cit4") else [],
            "flag": flag,
            "verify_mode_candidate": verify_mode,
            "evidence": [{"type": "lexicon", "token": seed.get("token")}],
            "reason": "lexicon_hit",
        }
        # One item may map to multiple config files (same keys in pcba + cit_config).
        entry["config_file_bindings"] = [
            {"path": p, "keys": xml_keys or impl, "action": "ensure_enabled"} for p in base_paths
        ]
        mapped.append(entry)
        if verify_mode == "human" or flag == "manual":
            human_proposals.append(
                {
                    "case_id": str(seed.get("token") or it.get("item_id")),
                    "match": {"title_regex": re.escape(name), "class": (impl[0] if impl else "")},
                    "execution": "human",
                    "reason": "npi_judge_or_flag_manual",
                    "item_id": it.get("item_id"),
                }
            )

    return {
        "schema_version": "1.0",
        "marker": "NPI_MAPPING_DRAFT",
        "project_alias": project_alias,
        "product_name": product_name,
        "cit_lineage": lineage,
        "cit_lineage_policy": (
            "默认 cit3；仅当标准测项无法覆盖或需定制 APK 行为时升级 cit4。"
        ),
        "stats": {
            "selected": len(selected_items),
            "lexicon_hits": sum(1 for x in mapped if x.get("reason") == "lexicon_hit"),
            "unmapped": len(unmapped),
            "needs_human_design": sum(1 for x in mapped if x.get("needs_human_design")),
        },
        "items": mapped,
        "unmapped": unmapped,
        "human_case_proposals": human_proposals,
        "agent_next": {
            "skill": "cit-npi-map",
            "instruction": (
                "结合 project_info 的 code_root/cit_source_root，用 SSH 搜码确认 "
                "impl_classes 与 XML/YAML 实路径；每测项可绑定一个或多个配置文件；"
                "补全 evidence 后写回 mapping_draft 或 mapping_enriched.json。"
            ),
        },
    }
