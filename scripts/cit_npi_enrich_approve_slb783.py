#!/usr/bin/env python3
"""Enrich SLB783 NPI mapping_draft with real cit3 XML + Java evidence, then approve."""

from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from citfix.npi.batch import apply_approved_plan  # noqa: E402
from citfix.paths import load_pipeline_config  # noqa: E402

FIXTURE = REPO / "fixtures" / "npi" / "slb783"
CONFIG_DIR = "vendor/meig/apps/cit/etc"
CIT_SRC = "/home2/wanglingqi/Workspace/MeiGLink/cit3.0"
JAVA_PREFIX = "com.cit.activitiy"  # upstream typo in package name


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def _strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def load_xml_index() -> dict[str, list[dict]]:
    """class_name -> [{path, section, cmd_id?}]"""
    idx: dict[str, list[dict]] = {}

    auto = FIXTURE / "cit_pcba_auto_test_config.xml"
    root = ET.fromstring(auto.read_text(encoding="utf-8"))
    for line in root.findall("test_line"):
        cls = (line.findtext("item_class") or "").strip()
        cmd = (line.findtext("item_cmd_id") or "").strip()
        if not cls:
            continue
        idx.setdefault(cls, []).append(
            {
                "path": f"{CONFIG_DIR}/cit_pcba_auto_test_config.xml",
                "section": "pcba_auto_test_config",
                "cmd_id": cmd,
                "keys": [cls],
                "action": "ensure_enabled",
            }
        )

    cfg = FIXTURE / "cit_config.xml"
    text = _strip_comments(cfg.read_text(encoding="utf-8"))
    root = ET.fromstring(text)
    for child in list(root):
        section = child.tag
        raw = child.text or ""
        classes = [c.strip().rstrip(",") for c in raw.replace("\n", ",").split(",") if c.strip()]
        for cls in classes:
            if not cls or cls.startswith("<"):
                continue
            idx.setdefault(cls, []).append(
                {
                    "path": f"{CONFIG_DIR}/cit_config.xml",
                    "section": section,
                    "cmd_id": "",
                    "keys": [cls],
                    "action": "ensure_enabled",
                }
            )
    return idx


def parse_class_from_note(note: str | None) -> str:
    n = (note or "").strip()
    if not n:
        return ""
    # "SoftwareVersionActivity cmd=2"
    m = re.match(r"^([A-Za-z0-9_]+)", n)
    return m.group(1) if m else ""


def guess_java(cls: str) -> list[str]:
    # Common locations in cit3.0
    bases = [
        f"{JAVA_PREFIX}.base.{cls}",
        f"{JAVA_PREFIX}.pcba.{cls}",
        f"{JAVA_PREFIX}.sensor.{cls}",
        f"{JAVA_PREFIX}.camera.{cls}",
        f"{JAVA_PREFIX}.{cls}",
        f"com.cit.activitiy.base.{cls}",
    ]
    # dedupe
    out: list[str] = []
    for b in bases:
        if b not in out:
            out.append(b)
    return out


def enrich_batch(batch_dir: Path) -> tuple[dict, dict]:
    selected = json.loads(
        (batch_dir / "n2_select" / "output" / "selected_items.json").read_text(encoding="utf-8")
    )
    draft = json.loads(
        (batch_dir / "n3_map" / "output" / "mapping_draft.json").read_text(encoding="utf-8")
    )
    xml_idx = load_xml_index()

    by_id = {str(i.get("item_id")): i for i in (draft.get("items") or [])}
    enriched_items: list[dict] = []
    deferred: list[dict] = []
    human_proposals: list[dict] = []

    for sel in selected.get("selected") or []:
        item_id = str(sel.get("item_id"))
        base = dict(by_id.get(item_id) or {})
        cls = parse_class_from_note(sel.get("note")) or ""
        # also try from note in draft
        if not cls:
            cls = parse_class_from_note(base.get("note"))
        bindings = list(xml_idx.get(cls) or [])
        verify_mode = str(sel.get("verify_mode_candidate") or base.get("verify_mode_candidate") or "human")
        flag = "manual" if verify_mode == "human" else "auto"

        evidence = [
            {"type": "excel_note", "class": cls},
            {"type": "plan_bank", "cit_lineage": "cit3", "config_dir": CONFIG_DIR},
        ]
        for b in bindings:
            evidence.append(
                {
                    "type": "xml_config",
                    "path": b["path"],
                    "section": b.get("section"),
                    "cmd_id": b.get("cmd_id") or None,
                    "server": "110",
                }
            )

        java_cands = guess_java(cls) if cls else []
        if java_cands:
            evidence.append(
                {
                    "type": "java_candidates",
                    "cit_source_root": CIT_SRC,
                    "classes": java_cands[:3],
                    "note": "package uses upstream spelling activitiy",
                }
            )

        found = bool(bindings) and bool(cls)
        confidence = 0.92 if found else (0.55 if cls else 0.2)
        needs = not found

        entry = {
            "item_id": item_id,
            "name": sel.get("name"),
            "seq": sel.get("seq"),
            "station": sel.get("station") or "PCBA",
            "cit_lineage": "cit3",
            "impl_classes": java_cands[:1] if java_cands else [],
            "activity_class": cls or None,
            "xml_keys": [cls] if cls else [],
            "config_paths": sorted({b["path"] for b in bindings})
            or [f"{CONFIG_DIR}/cit_pcba_auto_test_config.xml", f"{CONFIG_DIR}/cit_config.xml"],
            "config_file_bindings": bindings
            or [
                {
                    "path": f"{CONFIG_DIR}/cit_config.xml",
                    "section": "pcba_config",
                    "keys": [cls] if cls else [],
                    "action": "needs_add",
                }
            ],
            "flag": flag,
            "verify_mode_candidate": verify_mode,
            "cit_flag_candidate": flag,
            "confidence": confidence,
            "needs_human_design": needs,
            "evidence": evidence,
            "reason": "xml_evidence" if found else "class_not_in_slb783_xml",
            "required": sel.get("required"),
            "criteria": sel.get("criteria"),
            "note": sel.get("note"),
        }
        enriched_items.append(entry)
        if needs:
            deferred.append(
                {
                    "item_id": item_id,
                    "name": sel.get("name"),
                    "activity_class": cls,
                    "reason": entry["reason"],
                }
            )
        if verify_mode == "human":
            human_proposals.append(
                {
                    "case_id": cls or item_id,
                    "match": {"title_regex": re.escape(str(sel.get("name") or "")), "class": cls},
                    "execution": "human",
                    "reason": "npi_enriched_human",
                    "item_id": item_id,
                }
            )

    enriched = {
        "schema_version": "1.0",
        "marker": "NPI_MAPPING_DRAFT",
        "enriched": True,
        "enriched_at": _now(),
        "project_alias": draft.get("project_alias"),
        "product_name": draft.get("product_name") or "SLB783 - Android14",
        "cit_lineage": "cit3",
        "stats": {
            "selected": len(enriched_items),
            "xml_hits": sum(1 for i in enriched_items if i["reason"] == "xml_evidence"),
            "needs_human_design": sum(1 for i in enriched_items if i["needs_human_design"]),
            "deferred": len(deferred),
        },
        "items": enriched_items,
        "deferred_preview": deferred,
        "human_case_proposals": human_proposals,
        "evidence_roots": {
            "server": "110",
            "code_root": "/home2/wanglingqi/Workspace/SLB783/LA.UM.12.2.1/",
            "cit_source_root": CIT_SRC,
            "config_dir": CONFIG_DIR,
            "fixtures": str(FIXTURE.relative_to(REPO)).replace("\\", "/"),
        },
    }

    approved_items = [i for i in enriched_items if not i["needs_human_design"]]
    approved = {
        "schema_version": "1.0",
        "marker": "NPI_PLAN_APPROVED",
        "status": "approved",
        "approved_at": _now(),
        "approved_by": "cit-npi-approve/agent",
        "project_alias": enriched["project_alias"],
        "product_name": enriched["product_name"],
        "cit_lineage": "cit3",
        "source_batch": batch_dir.name,
        "items": approved_items,
        "deferred": deferred,
        "stats": {
            "approved": len(approved_items),
            "deferred": len(deferred),
        },
        "gates": {
            "auto_test_allowed": False,
            "note": "N4 定型不自动打开全自动测试门禁",
        },
        "plan_bank": {
            "project_info": "plan_bank/SLB783 - Android14/project_info.json",
            "npi_index": "plan_bank/SLB783 - Android14/npi/index.json",
        },
    }
    return enriched, approved


def main() -> int:
    batch = REPO / "runs" / "SLB783 - Android14" / "CIT-NPI-20260907-SLB783"
    if not batch.is_dir():
        print(f"batch not found: {batch}", file=sys.stderr)
        return 1

    enriched, approved = enrich_batch(batch)
    n3 = batch / "n3_map"
    (n3 / "output").mkdir(parents=True, exist_ok=True)
    (n3 / "intermediate").mkdir(parents=True, exist_ok=True)
    (n3 / "output" / "mapping_enriched.json").write_text(
        json.dumps(enriched, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # refresh draft marker file to enriched content for resume readers
    (n3 / "output" / "mapping_draft.json").write_text(
        json.dumps(enriched, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (n3 / "intermediate" / "human_case_proposal.json").write_text(
        json.dumps(
            {"schema_version": "1.0", "proposals": enriched["human_case_proposals"]},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    paths, _ = load_pipeline_config()
    out = apply_approved_plan(batch, approved, paths=paths)
    # update batch_state
    state_path = batch / "batch_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    state["batch_status"] = "approved"
    state["updated_at"] = _now()
    state.setdefault("stages", {})
    state["stages"]["n3_map"] = {"status": "completed", "enriched": True}
    state["stages"]["n4_approve"] = {"status": "completed", "output": str(out)}
    state["gates"] = approved.get("gates")
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (batch / "workflow_state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(
        json.dumps(
            {
                "batch": str(batch),
                "enriched_stats": enriched["stats"],
                "approved_stats": approved["stats"],
                "approved_plan": str(out),
                "plan_bank_npi": "plan_bank/SLB783 - Android14/npi/index.json",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
