"""Deterministic CIT NPI Excel → npi_items.json normalizer.

Reproducibility contract:
- Same xlsx bytes → same canonical JSON (stable key order, sorted rows by seq).
- No LLM / time / RNG / locale-dependent floats in output values.
- Empty or ambiguous 判断方式 / 是否需要测试 → flagged; never silently guessed
  into final required/judge fields (derive_* only as advisory side channel).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from citfix.npi.judge_rules import (
    JUDGE_AUTO,
    JUDGE_HUMAN,
    canonicalize_judge_label,
    derive_judge_from_criteria,
    judge_label_to_mode,
    note_suggests_skip,
    parse_required_cell,
)

SCHEMA_VERSION = "1.0"
MARKER = "NPI_ITEMS_READY"

# Columns we care about (header aliases → canonical key).
_HEADER_ALIASES: dict[str, str] = {
    "归类": "category",
    "分類": "category",
    "分类": "category",
    "顺序": "seq",
    "順序": "seq",
    "序号": "seq",
    "序號": "seq",
    "测试项名称": "name",
    "測試項名稱": "name",
    "测试项目": "name",
    "测试项": "name",
    "判断方式": "judge_raw",
    "判斷方式": "judge_raw",
    "测试方法及判定标准": "criteria",
    "測試方法及判定標準": "criteria",
    "测试方法": "criteria",
    "判定标准": "criteria",
    "备注": "note",
    "備註": "note",
    "是否需要测试": "required_raw",
    "是否需要測試": "required_raw",
    "是否测试": "required_raw",
}

_STATION_SHEET_HINTS: tuple[tuple[str, str], ...] = (
    ("PCBA", "PCBA"),
    ("PRE-FUNCTION", "PreFunction"),
    ("PREFUNCTION", "PreFunction"),
    ("MMI", "MMI"),
    ("FUNCTION", "Function"),
    ("RUN-IN", "RunIn"),
    ("RUNIN", "RunIn"),
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _norm_header(cell: Any) -> str:
    return re.sub(r"\s+", "", str(cell or "").strip())


def _cell_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def _detect_station(sheet_name: str) -> str:
    up = sheet_name.upper().replace(" ", "")
    for needle, station in _STATION_SHEET_HINTS:
        if needle in up:
            return station
    return sheet_name.strip() or "UNKNOWN"


def _find_header_row(rows: list[tuple[Any, ...]]) -> tuple[int, dict[str, int]] | None:
    """Return (row_index_0based, {canonical_key: col_index})."""
    for idx, row in enumerate(rows):
        mapping: dict[str, int] = {}
        for col, cell in enumerate(row):
            key = _HEADER_ALIASES.get(_norm_header(cell))
            if key and key not in mapping:
                mapping[key] = col
        # Prefer rows that include the focus columns.
        needed = {"name", "judge_raw", "criteria", "required_raw"}
        if needed.issubset(mapping.keys()) and "seq" in mapping:
            return idx, mapping
    return None


def _item_id(product: str, station: str, seq: int, name: str) -> str:
    """Stable id: product:station:NNN (seq padded); name hash suffix only on collision risk."""
    safe_prod = re.sub(r"\s+", "", product.strip()) or "UNKNOWN"
    safe_station = re.sub(r"\s+", "", station.strip()) or "UNKNOWN"
    return f"{safe_prod}:{safe_station}:{seq:03d}"


def _verify_mode_candidate(judge_mode: str) -> str:
    """Map judge_mode → citfix routing.verify_mode candidate.

    Authority: ``VERIFY_MODES = {auto, human, hybrid}`` in ``citfix/human_cases.py``
    and ``docs/citfix-stage-gates.md``.

    Do **not** use CIT APK ``flag=manual`` here — that is a different vocabulary
    (cit3/cit4 config). Pipeline field must stay ``human``.
    """
    if judge_mode == "auto_judge":
        return "auto"
    if judge_mode == "human":
        return "human"
    return "human"  # unknown → force human path; never silent auto


def _cit_flag_candidate(judge_mode: str) -> str:
    """CIT APK config flag (cit3/cit4): auto | manual — not verify_mode."""
    if judge_mode == "auto_judge":
        return "auto"
    return "manual"

def _load_sheet_matrix(xlsx_path: Path) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    sheets_out: list[dict[str, Any]] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
            sheets_out.append({"name": sheet_name, "rows": rows})
    finally:
        wb.close()
    return sheets_out


def normalize_cit_req_xlsx(
    xlsx_path: str | Path,
    *,
    project_alias: str,
    product_name: str | None = None,
) -> dict[str, Any]:
    """Parse NPI CIT req xlsx into canonical document.

    Raises:
        FileNotFoundError, ValueError on structural failure.
    """
    path = Path(xlsx_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Excel not found: {path}")
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ValueError(f"Expected .xlsx, got: {path.suffix}")

    product = (product_name or project_alias or "").strip() or "UNKNOWN"
    source_sha = _sha256_file(path)
    sheets = _load_sheet_matrix(path)

    items: list[dict[str, Any]] = []
    parse_issues: list[dict[str, Any]] = []
    sheets_parsed: list[dict[str, Any]] = []

    for sheet in sheets:
        sheet_name = str(sheet["name"])
        rows: list[tuple[Any, ...]] = sheet["rows"]
        found = _find_header_row(rows)
        if not found:
            continue
        header_idx, colmap = found
        station = _detect_station(sheet_name)
        sheet_item_count = 0

        for ridx in range(header_idx + 1, len(rows)):
            row = rows[ridx]
            if not row or not any(c is not None and str(c).strip() for c in row):
                continue

            def col(key: str) -> str:
                i = colmap.get(key)
                if i is None or i >= len(row):
                    return ""
                return _cell_str(row[i])

            name = col("name")
            seq_raw = col("seq")
            # Stop at signature / non-data blocks
            if not name and not seq_raw:
                # likely footer (评审会签)
                footer = _cell_str(row[0]) if row else ""
                if footer and any(x in footer for x in ("评审", "会签", "會簽", "产品经理")):
                    break
                continue
            if not name:
                parse_issues.append(
                    {
                        "sheet": sheet_name,
                        "row": ridx + 1,
                        "code": "missing_name",
                        "message": "row has seq/other cells but empty 测试项名称",
                    }
                )
                continue
            try:
                seq = int(float(seq_raw)) if seq_raw else 0
            except ValueError:
                parse_issues.append(
                    {
                        "sheet": sheet_name,
                        "row": ridx + 1,
                        "code": "bad_seq",
                        "message": f"invalid 顺序: {seq_raw!r}",
                    }
                )
                continue
            if seq <= 0:
                parse_issues.append(
                    {
                        "sheet": sheet_name,
                        "row": ridx + 1,
                        "code": "bad_seq",
                        "message": f"非正顺序: {seq_raw!r}",
                    }
                )
                continue

            criteria = col("criteria")
            note = col("note")
            judge_raw = col("judge_raw")
            required_raw = col("required_raw")
            category = col("category")

            judge_label = canonicalize_judge_label(judge_raw)
            judge_mode = judge_label_to_mode(judge_label)
            derived_label, derived_mode, derived_scores = derive_judge_from_criteria(criteria)
            required_mode, required_label = parse_required_cell(required_raw)

            if judge_label is None:
                parse_issues.append(
                    {
                        "sheet": sheet_name,
                        "row": ridx + 1,
                        "seq": seq,
                        "name": name,
                        "code": "judge_unset_or_unknown",
                        "message": f"判断方式未确定: {judge_raw!r}",
                        "derived_judge_label": derived_label,
                    }
                )
            if required_mode in ("pending", "invalid"):
                parse_issues.append(
                    {
                        "sheet": sheet_name,
                        "row": ridx + 1,
                        "seq": seq,
                        "name": name,
                        "code": f"required_{required_mode}",
                        "message": f"是否需要测试未确定: {required_raw!r}",
                    }
                )

            item_id = _item_id(product, station, seq, name)
            item = {
                "item_id": item_id,
                "seq": seq,
                "name": name,
                "station": station,
                "sheet": sheet_name,
                "category": category or None,
                "judge_raw": judge_raw,
                "judge_label": judge_label,
                "judge_mode": judge_mode,
                "judge_derived_label": derived_label,
                "judge_derived_mode": derived_mode,
                "judge_derived_scores": derived_scores,
                "judge_source": "excel" if judge_label else "unset",
                "criteria": criteria,
                "note": note or None,
                "required_raw": required_raw,
                "required_label": required_label,
                "required": required_mode,
                "note_suggests_skip": note_suggests_skip(note),
                "verify_mode_candidate": _verify_mode_candidate(judge_mode),
                "cit_flag_candidate": _cit_flag_candidate(judge_mode),
                "excel_row": ridx + 1,
            }
            items.append(item)
            sheet_item_count += 1

        sheets_parsed.append(
            {
                "sheet": sheet_name,
                "station": station,
                "header_row": header_idx + 1,
                "columns": {k: v + 1 for k, v in sorted(colmap.items())},
                "item_count": sheet_item_count,
            }
        )

    if not items:
        raise ValueError(
            "No CIT test-item rows found. Need a sheet with headers: "
            "顺序, 测试项名称, 判断方式, 测试方法及判定标准, 是否需要测试"
        )

    # Stable order: station, seq, item_id
    items.sort(key=lambda x: (str(x["station"]), int(x["seq"]), str(x["item_id"])))

    blocking = [
        i
        for i in parse_issues
        if i.get("code")
        in (
            "judge_unset_or_unknown",
            "required_pending",
            "required_invalid",
            "missing_name",
            "bad_seq",
        )
    ]
    stats = {
        "item_count": len(items),
        "required_yes": sum(1 for x in items if x["required"] == "yes"),
        "required_no": sum(1 for x in items if x["required"] == "no"),
        "required_pending": sum(1 for x in items if x["required"] == "pending"),
        "required_invalid": sum(1 for x in items if x["required"] == "invalid"),
        "judge_auto": sum(1 for x in items if x["judge_mode"] == "auto_judge"),
        "judge_human": sum(1 for x in items if x["judge_mode"] == "human"),
        "judge_unknown": sum(1 for x in items if x["judge_mode"] == "unknown"),
        "issue_count": len(parse_issues),
        "blocking_issue_count": len(blocking),
    }

    doc = {
        "schema_version": SCHEMA_VERSION,
        "marker": MARKER,
        "project_alias": project_alias,
        "product_name": product,
        "source": {
            "path": str(path),
            "filename": path.name,
            "sha256": source_sha,
        },
        "sheets": sheets_parsed,
        "stats": stats,
        "gate": {
            "ready_for_select": len(blocking) == 0,
            "blocking_codes": sorted({str(i.get("code")) for i in blocking}),
            "policy": (
                "判断方式与是否需要测试必须在启动 NPI 任务前确定；"
                "执行阶段禁止临场猜测填入终值。"
            ),
        },
        "issues": parse_issues,
        "items": items,
    }
    # Canonicalize via round-trip for stable serialization helpers
    return json.loads(json.dumps(doc, ensure_ascii=False, sort_keys=True))


def dumps_canonical(doc: dict[str, Any]) -> str:
    """Canonical JSON text for hashing / golden tests."""
    return json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def document_content_sha256(doc: dict[str, Any]) -> str:
    """Hash of canonical JSON excluding absolute source.path (keep filename+sha256)."""
    clone = json.loads(json.dumps(doc, ensure_ascii=False, sort_keys=True))
    src = clone.get("source") or {}
    if isinstance(src, dict):
        src.pop("path", None)
        clone["source"] = src
    payload = json.dumps(clone, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
