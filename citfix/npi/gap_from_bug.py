"""N8: missing CIT test item discovered via ZenTao bug (e.g. 98133)."""

from __future__ import annotations

import re
from typing import Any

from citfix.npi.judge_rules import JUDGE_AUTO, JUDGE_HUMAN, derive_judge_from_criteria
from citfix.npi.name_map import lookup_name


_MISSING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"缺少\s*([^\s，。；;]+?测试)", re.I),
    re.compile(r"缺少\s*([^\s，。；;]+)", re.I),
    re.compile(r"无\s*([^\s，。；;]+?测试)", re.I),
    re.compile(r"missing\s+([a-z0-9.]+(?:\s+[a-z0-9.]+)*)\s+test", re.I),
)


def _strip_html(text: str) -> str:
    t = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    return t.replace("&nbsp;", " ").strip()


def extract_missing_item_name(title: str, description: str) -> str | None:
    """Deterministic extraction of missing test item name from bug fields."""
    title = (title or "").strip()
    desc = _strip_html(description or "")

    # Title: 【CIT】缺少USB3.0测试
    m = re.search(r"缺少\s*(.+)$", title)
    if m:
        name = m.group(1).strip()
        if name and "测试" not in name:
            name = name + "测试"
        return name

    blob = title + "\n" + desc
    for pat in _MISSING_PATTERNS:
        m = pat.search(blob)
        if m:
            name = m.group(1).strip()
            # Prefer expected-result line
            if "测试" not in name and re.search(r"测试", blob):
                m2 = re.search(r"有\s*([^\n]+?测试)", desc)
                if m2:
                    return m2.group(1).strip()
            if name and "测试" not in name:
                name = name + "测试"
            return name

    m = re.search(r"【预期结果】\s*有\s*([^\n]+)", desc)
    if m:
        return m.group(1).strip()
    return None


def analyze_missing_item_from_bug(
    *,
    bug_id: str,
    project_alias: str,
    product_name: str,
    bug_payload: dict[str, Any] | None = None,
    cit_lineage: str = "cit3",
) -> dict[str, Any]:
    """Build gap document. If bug_payload is None, only structure with needs_fetch."""
    payload = bug_payload or {}
    title = str(payload.get("title") or payload.get(" Titile") or "")
    # zentao MCP may nest fields
    if not title and isinstance(payload.get("bug"), dict):
        title = str(payload["bug"].get("title") or "")
    desc = str(payload.get("steps") or payload.get("description") or "")
    if not desc and isinstance(payload.get("bug"), dict):
        desc = str(payload["bug"].get("steps") or payload["bug"].get("description") or "")

    needs_fetch = not bool(payload)
    missing_name = extract_missing_item_name(title, desc) if payload else None
    criteria = ""
    if payload:
        criteria = f"从禅道 Bug #{bug_id} 补齐测项：{missing_name or title}"
    judge_label, judge_mode, scores = derive_judge_from_criteria(criteria or (missing_name or ""))
    # USB / sensor style names default auto unless clearly visual
    seed = lookup_name(missing_name or "")
    if seed and seed.get("default_flag") == "manual":
        judge_label, judge_mode = JUDGE_HUMAN, "human"
    elif missing_name and any(x in missing_name for x in ("USB", "WiFi", "WIFI", "蓝牙", "GPIO", "SIM")):
        judge_label, judge_mode = JUDGE_AUTO, "auto_judge"

    item_id = f"{re.sub(r'\s+', '', product_name)}:PCBA:GAP-{bug_id}"
    proposed = []
    if missing_name:
        proposed.append(
            {
                "item_id": item_id,
                "seq": 0,
                "name": missing_name,
                "station": "PCBA",
                "sheet": "gap_from_bug",
                "judge_label": judge_label,
                "judge_mode": judge_mode,
                "judge_derived_scores": scores,
                "judge_source": "gap_rules",
                "criteria": criteria,
                "note": f"sourced from ZenTao bug {bug_id}",
                "required": "yes",
                "required_label": "是",
                "verify_mode_candidate": "auto" if judge_mode == "auto_judge" else "human",
                "source_bug_id": str(bug_id),
            }
        )

    return {
        "schema_version": "1.0",
        "marker": "NPI_GAP_FROM_BUG",
        "bug_id": str(bug_id),
        "project_alias": project_alias,
        "product_name": product_name,
        "cit_lineage": cit_lineage,
        "needs_zentao_fetch": needs_fetch,
        "bug_title": title or None,
        "missing_item_name": missing_name,
        "proposed_items": proposed,
        "lexicon": seed,
        "next_actions": (
            ["Call zentao_get_bug then re-run with payload"]
            if needs_fetch
            else [
                "Merge proposed_items into project NPI selected set",
                "Run cit-npi-map to bind XML/YAML configs",
                "Approve via cit-npi-approve then plan_bank npi index",
            ]
        ),
    }


def merge_gap_into_items(
    npi_items: dict[str, Any],
    gap_doc: dict[str, Any],
) -> dict[str, Any]:
    """Append gap proposed items if name not already present (deterministic)."""
    existing_names = {
        re.sub(r"\s+", "", str(x.get("name") or "")).lower()
        for x in (npi_items.get("items") or [])
    }
    items = list(npi_items.get("items") or [])
    added = []
    for prop in gap_doc.get("proposed_items") or []:
        key = re.sub(r"\s+", "", str(prop.get("name") or "")).lower()
        if key in existing_names:
            continue
        items.append(prop)
        added.append(prop.get("item_id"))
        existing_names.add(key)
    out = dict(npi_items)
    out["items"] = items
    out["gap_merge"] = {"added": added, "bug_id": gap_doc.get("bug_id")}
    return out
