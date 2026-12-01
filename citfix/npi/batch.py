"""NPI batch orchestration: Excel path or --from-bug → stage artifacts."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from citfix.npi.excel_normalize import (
    document_content_sha256,
    dumps_canonical,
    normalize_cit_req_xlsx,
)
from citfix.npi.gap_from_bug import analyze_missing_item_from_bug, merge_gap_into_items
from citfix.npi.name_map import build_mapping_draft
from citfix.paths import (
    PipelinePaths,
    load_pipeline_config,
    sanitize_product_dirname,
    to_repo_relative,
)
from citfix.stages.util_io import _write_json


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def _day_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_project_info(repo: Path, product: str) -> dict[str, Any]:
    p = repo / "plan_bank" / sanitize_product_dirname(product) / "project_info.json"
    if p.is_file():
        return _read_json(p)
    # try alias-like folders
    root = repo / "plan_bank"
    if root.is_dir():
        alias = product.lower().replace(" ", "")
        for child in root.iterdir():
            if child.is_dir() and alias in child.name.lower().replace(" ", ""):
                pi = child / "project_info.json"
                if pi.is_file():
                    return _read_json(pi)
    return {}


def _resolve_product(alias: str, project_info: dict[str, Any]) -> str:
    return str(project_info.get("project_name") or alias).strip() or alias


def _cit_lineage(project_info: dict[str, Any]) -> str:
    return str(project_info.get("cit_lineage") or "cit3").strip() or "cit3"


def _mirror(formal: Path, mid: Path) -> None:
    if mid.resolve() == formal.resolve():
        return
    if mid.exists():
        shutil.rmtree(mid)
    shutil.copytree(formal, mid)


def _find_latest_npi_batch(paths: PipelinePaths, product: str, alias: str) -> Path | None:
    formal_root = paths.runs_root / sanitize_product_dirname(product)
    if not formal_root.is_dir():
        return None
    prefix = f"CIT-NPI-"
    alias_u = alias.upper().replace(" ", "")
    cands = [
        p
        for p in formal_root.iterdir()
        if p.is_dir() and p.name.startswith(prefix) and alias_u in p.name.upper().replace(" ", "")
    ]
    if not cands:
        cands = [p for p in formal_root.iterdir() if p.is_dir() and p.name.startswith(prefix)]
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0]


def _write_checkpoint(mid: Path, stage: str, reason: str, next_actions: list[str]) -> None:
    text = (
        f"# CHECKPOINT\n\n"
        f"- stage: `{stage}`\n"
        f"- reason: {reason}\n\n"
        f"## next actions\n"
        + "\n".join(f"- {a}" for a in next_actions)
        + "\n"
    )
    (mid / "CHECKPOINT.md").write_text(text, encoding="utf-8")


def run_npi_batch(
    *,
    project_alias: str,
    excel_path: str | Path | None = None,
    from_bug_id: str | None = None,
    resume: bool = False,
    dry_run: bool = False,
    new: bool = False,
    bug_payload: dict[str, Any] | None = None,
    paths: PipelinePaths | None = None,
) -> dict[str, Any]:
    """Run NPI intake stages. Returns summary dict (also written to batch_state)."""
    if paths is None:
        paths, _ = load_pipeline_config()
    repo = paths.repo_root
    alias = (project_alias or "").strip()
    if not alias:
        raise ValueError("project_alias required")

    project_info = _load_project_info(repo, alias)
    product = _resolve_product(alias, project_info)
    lineage = _cit_lineage(project_info)

    if resume and not new:
        batch_dir = _find_latest_npi_batch(paths, product, alias)
        if batch_dir is None:
            raise FileNotFoundError(f"No NPI batch to resume for alias={alias}")
        batch_id = batch_dir.name
    else:
        if from_bug_id and not excel_path:
            batch_id = f"CIT-NPI-{_day_stamp()}-{alias.upper()}-GAP-{from_bug_id}"
        else:
            batch_id = f"CIT-NPI-{_day_stamp()}-{alias.upper()}"
        batch_dir = paths.formal_run_dir(batch_id, product)

    mid_dir = paths.intermediate_run_dir(batch_id, product)
    batch_dir.mkdir(parents=True, exist_ok=True)

    state: dict[str, Any] = {
        "schema_version": "1.0",
        "entry": "citfix_npi",
        "batch_id": batch_id,
        "project_alias": alias,
        "product_name": product,
        "cit_lineage": lineage,
        "excel_path": str(excel_path) if excel_path else None,
        "from_bug_id": str(from_bug_id) if from_bug_id else None,
        "dry_run": dry_run,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "stages": {},
        "batch_status": "running",
        "formal_run_dir": to_repo_relative(repo, batch_dir),
        "gates": {
            "structured_evidence_required_before_auto_test": True,
            "auto_test_allowed": False,
            "policy": (
                "CIT Runner 全自动测试前，须完成 N1/N2 结构化证据与门禁；"
                "不得跳过归一化/筛选直接进入全自动测试。"
            ),
        },
    }

    # ── N8-only path: from bug without excel ─────────────────────────
    if from_bug_id and not excel_path:
        gap_root = batch_dir / "n8_gap_from_bug"
        (gap_root / "input").mkdir(parents=True, exist_ok=True)
        (gap_root / "output").mkdir(parents=True, exist_ok=True)
        gap_doc = analyze_missing_item_from_bug(
            bug_id=str(from_bug_id),
            project_alias=alias,
            product_name=product,
            bug_payload=bug_payload,
            cit_lineage=lineage,
        )
        _write_json(gap_root / "output" / "gap_item.json", gap_doc)
        # Minimal selected list for mapping
        selected = {
            "schema_version": "1.0",
            "marker": "NPI_SELECTED",
            "project_alias": alias,
            "product_name": product,
            "selected": gap_doc.get("proposed_items") or [],
            "skipped": [],
            "source": "zentao_bug",
            "bug_id": str(from_bug_id),
        }
        sel_root = batch_dir / "n2_select"
        (sel_root / "output").mkdir(parents=True, exist_ok=True)
        _write_json(sel_root / "output" / "selected_items.json", selected)
        draft = build_mapping_draft(
            selected["selected"],
            cit_lineage=lineage,
            project_alias=alias,
            product_name=product,
            config_paths_override=project_info.get("cit_config_paths"),
        )
        map_root = batch_dir / "n3_map"
        (map_root / "output").mkdir(parents=True, exist_ok=True)
        (map_root / "intermediate").mkdir(parents=True, exist_ok=True)
        _write_json(map_root / "output" / "mapping_draft.json", draft)
        _write_json(
            map_root / "intermediate" / "human_case_proposal.json",
            {"proposals": draft.get("human_case_proposals") or []},
        )
        state["stages"]["n8_gap_from_bug"] = {"status": "completed"}
        state["stages"]["n2_select"] = {"status": "completed"}
        state["stages"]["n3_map"] = {"status": "completed"}
        state["batch_status"] = "dry_run_done" if dry_run else "awaiting_agent_map"
        state["updated_at"] = _now_iso()
        _write_json(batch_dir / "batch_state.json", state)
        _write_json(batch_dir / "workflow_state.json", state)
        _mirror(batch_dir, mid_dir)
        _write_checkpoint(
            mid_dir,
            "n3_map",
            "Gap item drafted from ZenTao bug; enrich mapping via cit-npi-map, then approve (N4).",
            [
                f"Read {map_root / 'output' / 'mapping_draft.json'}",
                "Load skill .cursor/skills/cit-npi-map/SKILL.md",
                f"/citfix npi {alias} --resume",
            ],
        )
        return state

    if not excel_path:
        raise ValueError("Usage: /citfix npi <alias> <xlsx_path> | /citfix npi <alias> --from-bug <id>")

    # ── N1 normalize ─────────────────────────────────────────────────
    n1 = batch_dir / "n1_ingest"
    (n1 / "input").mkdir(parents=True, exist_ok=True)
    (n1 / "output").mkdir(parents=True, exist_ok=True)
    (n1 / "intermediate").mkdir(parents=True, exist_ok=True)

    src = Path(excel_path).expanduser().resolve()
    staged = n1 / "input" / src.name
    if src.resolve() != staged.resolve():
        shutil.copy2(src, staged)

    doc = normalize_cit_req_xlsx(staged, project_alias=alias, product_name=product)
    doc["content_sha256"] = document_content_sha256(doc)
    out_items = n1 / "output" / "npi_items.json"
    out_items.write_text(dumps_canonical(doc), encoding="utf-8")
    _write_json(
        n1 / "intermediate" / "parse_report.json",
        {
            "stats": doc.get("stats"),
            "gate": doc.get("gate"),
            "issues": doc.get("issues"),
            "content_sha256": doc["content_sha256"],
        },
    )
    state["stages"]["n1_ingest"] = {
        "status": "completed" if doc["gate"]["ready_for_select"] else "blocked",
        "content_sha256": doc["content_sha256"],
    }

    if not doc["gate"]["ready_for_select"]:
        state["batch_status"] = "blocked"
        state["updated_at"] = _now_iso()
        _write_json(batch_dir / "batch_state.json", state)
        _write_json(batch_dir / "workflow_state.json", state)
        _mirror(batch_dir, mid_dir)
        _write_checkpoint(
            mid_dir,
            "n1_ingest",
            "Excel 存在未确定的「判断方式」或「是否需要测试」，禁止进入执行猜测。",
            [
                "在 Excel 中填妥「判断方式」「是否需要测试」后重跑",
                f"/citfix npi {alias} \"{src}\" --new",
            ],
        )
        return state

    # ── N2 select ────────────────────────────────────────────────────
    n2 = batch_dir / "n2_select"
    (n2 / "output").mkdir(parents=True, exist_ok=True)
    selected_rows = []
    skipped_rows = []
    for it in doc.get("items") or []:
        if it.get("required") == "yes":
            selected_rows.append(it)
        else:
            skipped_rows.append(
                {
                    "item_id": it.get("item_id"),
                    "name": it.get("name"),
                    "required": it.get("required"),
                    "note_suggests_skip": it.get("note_suggests_skip"),
                    "reason": "required_not_yes",
                }
            )
    selected_doc = {
        "schema_version": "1.0",
        "marker": "NPI_SELECTED",
        "project_alias": alias,
        "product_name": product,
        "source_sha256": (doc.get("source") or {}).get("sha256"),
        "selected": selected_rows,
        "skipped": skipped_rows,
        "stats": {"selected": len(selected_rows), "skipped": len(skipped_rows)},
    }
    _write_json(n2 / "output" / "selected_items.json", selected_doc)
    state["stages"]["n2_select"] = {"status": "completed"}

    # ── N3 map (deterministic lexicon draft) ─────────────────────────
    n3 = batch_dir / "n3_map"
    (n3 / "output").mkdir(parents=True, exist_ok=True)
    (n3 / "intermediate").mkdir(parents=True, exist_ok=True)
    draft = build_mapping_draft(
        selected_rows,
        cit_lineage=lineage,
        project_alias=alias,
        product_name=product,
        config_paths_override=list(project_info.get("cit_config_paths") or []) or None,
    )
    _write_json(n3 / "output" / "mapping_draft.json", draft)
    _write_json(
        n3 / "intermediate" / "human_case_proposal.json",
        {"schema_version": "1.0", "proposals": draft.get("human_case_proposals") or []},
    )
    brief = (
        f"# AGENT_BRIEF — NPI map ({batch_id})\n\n"
        f"- alias: `{alias}`\n"
        f"- product: `{product}`\n"
        f"- cit_lineage: `{lineage}`（默认 cit3；无法覆盖时再 cit4 定制）\n"
        f"- selected: {len(selected_rows)}\n"
        f"- unmapped: {draft['stats']['unmapped']}\n\n"
        f"Load `.cursor/skills/cit-npi-map/SKILL.md`. "
        f"Enrich `mapping_draft.json` with real XML/YAML paths from CIT tree. "
        f"Each item may bind one or more config files.\n"
    )
    (n3 / "intermediate" / "AGENT_BRIEF.md").write_text(brief, encoding="utf-8")
    state["stages"]["n3_map"] = {"status": "completed"}

    # ── N4 approve stub (agent / human) ──────────────────────────────
    n4 = batch_dir / "n4_approve"
    (n4 / "output").mkdir(parents=True, exist_ok=True)
    (n4 / "intermediate").mkdir(parents=True, exist_ok=True)
    approve_stub = {
        "schema_version": "1.0",
        "marker": "NPI_PLAN_PENDING",
        "status": "pending_human",
        "message": "定型须人工/Agent 确认 mapping；通过后写 approved_plan.json (marker=NPI_PLAN_APPROVED)",
        "skill": "cit-npi-approve",
    }
    _write_json(n4 / "intermediate" / "approve_pending.json", approve_stub)
    state["stages"]["n4_approve"] = {"status": "blocked" if not dry_run else "skipped_dry_run"}

    state["batch_status"] = "dry_run_done" if dry_run else "awaiting_approve"
    state["gates"]["auto_test_allowed"] = False
    state["updated_at"] = _now_iso()
    _write_json(batch_dir / "batch_state.json", state)
    _write_json(batch_dir / "workflow_state.json", state)
    _mirror(batch_dir, mid_dir)
    _write_checkpoint(
        mid_dir,
        "n4_approve" if not dry_run else "n3_map",
        "N1–N3 结构化产物已就绪；全自动测试门禁未开。"
        + ("（dry-run 结束）" if dry_run else "等待 cit-npi-map / cit-npi-approve。"),
        [
            f"Formal: {batch_dir}",
            "Skill: .cursor/skills/cit-npi-map/SKILL.md",
            "Skill: .cursor/skills/cit-npi-approve/SKILL.md",
            f"/citfix npi {alias} --resume",
        ],
    )
    return state


def apply_approved_plan(
    batch_dir: Path,
    approved: dict[str, Any],
    *,
    paths: PipelinePaths | None = None,
) -> Path:
    """Write N4 approved_plan and plan_bank npi index (no device flash)."""
    if paths is None:
        paths, _ = load_pipeline_config()
    batch_dir = Path(batch_dir)
    out = batch_dir / "n4_approve" / "output" / "approved_plan.json"
    if approved.get("marker") != "NPI_PLAN_APPROVED":
        raise ValueError("approved_plan marker must be NPI_PLAN_APPROVED")
    _write_json(out, approved)

    product = str(approved.get("product_name") or "UNKNOWN")
    pb = paths.repo_root / "plan_bank" / sanitize_product_dirname(product) / "npi"
    (pb / "items").mkdir(parents=True, exist_ok=True)
    index = {"schema_version": "1.0", "items": []}
    for it in approved.get("items") or []:
        iid = str(it.get("item_id") or "")
        if not iid:
            continue
        _write_json(pb / "items" / f"{iid.replace(':', '_')}.json", it)
        index["items"].append(
            {
                "item_id": iid,
                "name": it.get("name"),
                "station": it.get("station"),
                "status": "approved",
                "path": f"items/{iid.replace(':', '_')}.json",
            }
        )
    _write_json(pb / "index.json", index)
    return out
