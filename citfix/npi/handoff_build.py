"""NPI approved_plan → shared Bug pipeline stages 09–12 (ISS-001).

Creates a child build run with seeded 06 context + config-only 08 change,
plus test_plan / build_handoff. Full auto-test stays gated until
``--enable-auto-test``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from citfix.engine import run_pipeline
from citfix.npi.batch import _find_latest_npi_batch, _load_project_info, _resolve_product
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


def synthetic_npi_bug_id(batch_id: str) -> str:
    """Stable 6-digit synthetic id (7xxxxx) — not a ZenTao bug."""
    digest = hashlib.sha256(batch_id.encode("utf-8")).hexdigest()
    n = int(digest[:5], 16) % 90000 + 10000
    return f"7{n}"


def _make_build_run_id(alias: str, paths: PipelinePaths, *, force_new: bool) -> str:
    day = _day_stamp()
    alias_u = alias.upper().replace(" ", "")
    base = f"CIT-NPI-BUILD-{day}-{alias_u}"

    def _exists(rid: str) -> bool:
        return (
            paths.find_formal_run_dir(rid) is not None
            or paths.find_intermediate_run_dir(rid) is not None
        )

    if not force_new and _exists(base):
        return base
    if not _exists(base):
        return base
    for i in range(2, 100):
        cand = f"{base}-{i:03d}"
        if not _exists(cand):
            return cand
    return f"{base}-{datetime.now().strftime('%H%M%S')}"


def _verify_mode_for_items(items: list[dict[str, Any]]) -> str:
    modes = {
        str(it.get("verify_mode_candidate") or "").strip().lower()
        for it in items
        if str(it.get("verify_mode_candidate") or "").strip()
    }
    modes.discard("")
    if not modes:
        return "auto"
    if modes == {"auto"}:
        return "auto"
    if modes == {"human"}:
        return "human"
    return "hybrid"


def _unique_config_paths(items: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for it in items:
        for p in it.get("config_paths") or []:
            s = str(p).strip().replace("\\", "/")
            if s and s not in seen:
                seen.append(s)
        for b in it.get("config_file_bindings") or []:
            if not isinstance(b, dict):
                continue
            s = str(b.get("path") or "").strip().replace("\\", "/")
            if s and s not in seen:
                seen.append(s)
    return seen


def _plan_content_sha256(approved: dict[str, Any]) -> str:
    body = json.dumps(approved, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _seed_context_and_change(
    *,
    formal_dir: Path,
    bug_id: str,
    run_id: str,
    product: str,
    project_info: dict[str, Any],
    approved: dict[str, Any],
    alias: str,
    batch_id: str,
) -> dict[str, Any]:
    items = list(approved.get("items") or [])
    auto_items = [
        it
        for it in items
        if str(it.get("verify_mode_candidate") or "").lower() == "auto"
    ]
    human_items = [
        it
        for it in items
        if str(it.get("verify_mode_candidate") or "").lower() == "human"
    ]
    config_paths = _unique_config_paths(items)
    verify_mode = _verify_mode_for_items(items)
    server = str(project_info.get("server") or "110")
    code_root = str(project_info.get("code_root") or "")
    cit_root = str(project_info.get("cit_source_root") or "")
    device_serial = str(project_info.get("device_serial") or "")
    branches = project_info.get("repo_branches") or []
    source_base_sha = ""
    if isinstance(branches, list):
        for br in branches:
            if isinstance(br, dict) and str(br.get("tree") or "") == "code":
                source_base_sha = str(br.get("head") or "").strip()
                break
    if not source_base_sha or len(source_base_sha) < 7:
        source_base_sha = "0" * 40

    patch_sha = _plan_content_sha256(approved)

    out06 = formal_dir / "06_context_snapshot" / "output"
    out06.mkdir(parents=True, exist_ok=True)
    task_ref = {
        "schema_version": "1.0",
        "bug_id": bug_id,
        "title": f"【CIT】NPI build handoff {batch_id}",
        "product": product,
        "status": "npi_build",
        "steps": (
            f"NPI approved_plan → shared 09–12. "
            f"auto={len(auto_items)} human={len(human_items)} total={len(items)}"
        ),
        "attachments": [],
        "cit_hint": {"title_has_cit_keyword": True, "product": product},
        "npi": {
            "source_batch": batch_id,
            "project_alias": alias,
            "synthetic_bug": True,
        },
    }
    workspace = {
        "schema_version": "1.0",
        "server": server,
        "code_root": code_root,
        "device_serial": device_serial,
        "meiglink_root": str(project_info.get("meiglink_root") or ""),
        "cit_source_path": cit_root,
        "updated_at": _now_iso(),
        "npi_source_batch": batch_id,
    }
    gates = {
        "ready_for_analyze": True,
        "ready_for_reproduce": bool(server and code_root and device_serial),
        "ready_for_flash_verify": False,
        "device_label_verified": False,
        "auto_test_allowed": False,
        "npi_config_seeded": True,
    }
    context = {
        "schema_version": "1.0",
        "run_id": run_id,
        "task_ref": "task_ref.json",
        "workspace_ref": "workspace.json",
        "source": {
            "project": product,
            "code_root": code_root,
            "cit_source_path": cit_root,
            "cit_version": str(project_info.get("cit_lineage") or "cit3"),
            "device_label_verified": False,
            "entry": "citfix_npi_build",
        },
        "evidence": {"attachments": [], "npi_batch": batch_id},
        "routing": {
            "compile_mode": "source_verified_or_module",
            "verify_mode": verify_mode,
        },
        "verification": {
            "mode": verify_mode,
            "classification_source": "npi_approved_plan",
            "force_verify_auto": False,
        },
        "gates": gates,
        "validation": {"ok": True, "errors": []},
    }
    _write_json(out06 / "task_ref.json", task_ref)
    _write_json(out06 / "workspace.json", workspace)
    _write_json(out06 / "context.json", context)

    out08 = formal_dir / "08_changes" / "output"
    out08.mkdir(parents=True, exist_ok=True)
    change = {
        "schema_version": "1.0",
        "bug_id": bug_id,
        "run_id": run_id,
        "files_changed": config_paths
        or ["vendor/meig/apps/cit/etc/cit_config.xml"],
        "patch_summary": (
            f"NPI config-only handoff from {batch_id}: "
            f"{len(items)} approved items, {len(config_paths)} config path(s). "
            "No ZenTao root_cause; ensure XML bindings per approved_plan."
        ),
        "source_base_sha": source_base_sha,
        "patch_sha256": patch_sha,
        "review_status": "pass",
        "committed": False,
        "pushed": False,
        "server": server,
        "code_root": code_root,
        "branch_local": "",
        "branch_upstream": "",
        "marker": "PATCH_DONE",
        "npi_config_only": True,
        "npi_source_batch": batch_id,
        "config_file_bindings": [
            b
            for it in items
            for b in (it.get("config_file_bindings") or [])
            if isinstance(b, dict)
        ],
    }
    _write_json(out08 / f"change_{bug_id}.json", change)

    test_plan = {
        "schema_version": "1.0",
        "marker": "NPI_TEST_PLAN",
        "source_batch": batch_id,
        "build_run_id": run_id,
        "bug_id": bug_id,
        "product_name": product,
        "project_alias": alias,
        "verify_mode": verify_mode,
        "auto_items": [
            {
                "item_id": it.get("item_id"),
                "name": it.get("name"),
                "station": it.get("station"),
                "activity_class": it.get("activity_class"),
                "xml_keys": it.get("xml_keys"),
                "config_paths": it.get("config_paths"),
                "cit_flag_candidate": it.get("cit_flag_candidate"),
            }
            for it in auto_items
        ],
        "human_items": [
            {
                "item_id": it.get("item_id"),
                "name": it.get("name"),
                "station": it.get("station"),
                "activity_class": it.get("activity_class"),
                "criteria": it.get("criteria"),
            }
            for it in human_items
        ],
        "stats": {
            "auto": len(auto_items),
            "human": len(human_items),
            "total": len(items),
        },
        "stages": ["09_jenkins_build", "10_artifacts", "11_qfil_flash", "12_cit_test"],
        "skills": ["cit-compile", "cit-artifacts", "cit-flash", "cit-reproduce", "cit-verify"],
    }
    npi_out = formal_dir / "npi_build" / "output"
    npi_out.mkdir(parents=True, exist_ok=True)
    _write_json(npi_out / "test_plan.json", test_plan)

    return {
        "auto_count": len(auto_items),
        "human_count": len(human_items),
        "config_paths": config_paths,
        "verify_mode": verify_mode,
        "test_plan_path": str(npi_out / "test_plan.json"),
    }


def _write_n5_handoff(
    batch_dir: Path,
    *,
    build_run_id: str,
    bug_id: str,
    enable_auto_test: bool,
    formal_rel: str,
    seed_meta: dict[str, Any],
) -> Path:
    n5 = batch_dir / "n5_build_handoff"
    (n5 / "output").mkdir(parents=True, exist_ok=True)
    doc = {
        "schema_version": "1.0",
        "marker": "NPI_BUILD_HANDOFF",
        "status": "auto_test_open" if enable_auto_test else "handoff_ready_gate_closed",
        "build_run_id": build_run_id,
        "synthetic_bug_id": bug_id,
        "formal_build_run": formal_rel,
        "shared_stages": [
            "09_jenkins_build",
            "10_artifacts",
            "11_qfil_flash",
            "12_cit_test",
        ],
        "entry_mode": "citfix_npi_build",
        "gates": {
            "auto_test_allowed": bool(enable_auto_test),
            "note": (
                "Opened via --enable-auto-test"
                if enable_auto_test
                else "Pass --enable-auto-test to open full auto-test / run 09+"
            ),
        },
        "stats": {
            "auto": seed_meta.get("auto_count"),
            "human": seed_meta.get("human_count"),
            "verify_mode": seed_meta.get("verify_mode"),
        },
        "created_at": _now_iso(),
    }
    path = n5 / "output" / "build_handoff.json"
    _write_json(path, doc)
    brief = (
        f"# AGENT_BRIEF — NPI → 09–12 ({build_run_id})\n\n"
        f"- synthetic_bug_id: `{bug_id}`\n"
        f"- formal: `{formal_rel}`\n"
        f"- auto_test_allowed: `{enable_auto_test}`\n"
        f"- verify_mode: `{seed_meta.get('verify_mode')}` "
        f"(auto={seed_meta.get('auto_count')} human={seed_meta.get('human_count')})\n\n"
        f"Seeded: `06_context_snapshot`, `08_changes/change_{bug_id}.json`, "
        f"`npi_build/output/test_plan.json`.\n\n"
        f"Load `.cursor/skills/cit-compile/SKILL.md` then artifacts/flash/verify.\n"
        f"Resume: `/citfix {bug_id} --resume` "
        f"(entry_mode=citfix_npi_build).\n"
    )
    (n5 / "intermediate").mkdir(parents=True, exist_ok=True)
    (n5 / "intermediate" / "AGENT_BRIEF.md").write_text(brief, encoding="utf-8")
    return path


def continue_npi_build(
    *,
    project_alias: str,
    enable_auto_test: bool = False,
    force_new: bool = False,
    resume: bool = False,
    device_serial: str | None = None,
    paths: PipelinePaths | None = None,
) -> dict[str, Any]:
    """Materialize NPI→09–12 handoff; optionally open gate and enter 09."""
    if paths is None:
        paths, _ = load_pipeline_config()
    alias = (project_alias or "").strip()
    if not alias:
        raise ValueError("project_alias required")

    # Resolve product via plan_bank alias scan (same as NPI batch)
    project_info_probe = _load_project_info(paths.repo_root, alias)
    product = _resolve_product(alias, project_info_probe)
    project_info = _load_project_info(paths.repo_root, product) or project_info_probe
    product = _resolve_product(alias, project_info)

    batch_dir = _find_latest_npi_batch(paths, product, alias)
    if batch_dir is None:
        raise FileNotFoundError(f"No NPI batch found for alias={alias!r} product={product!r}")

    approved_path = batch_dir / "n4_approve" / "output" / "approved_plan.json"
    if not approved_path.is_file():
        raise FileNotFoundError(
            f"approved_plan.json missing under {batch_dir}; finish N4 first"
        )
    approved = _read_json(approved_path)
    if approved.get("marker") != "NPI_PLAN_APPROVED":
        raise ValueError("approved_plan marker must be NPI_PLAN_APPROVED")

    batch_state_path = batch_dir / "batch_state.json"
    batch_state = _read_json(batch_state_path) if batch_state_path.is_file() else {}
    if str(batch_state.get("batch_status") or "") not in ("approved", "build_handoff", "building"):
        # Still allow if approved_plan exists (Agent may have written plan without status sync)
        if approved.get("status") != "approved":
            raise ValueError(
                f"NPI batch status={batch_state.get('batch_status')!r}; need approved"
            )

    batch_id = str(batch_state.get("batch_id") or batch_dir.name)
    bug_id = synthetic_npi_bug_id(batch_id)

    existing_build = str((batch_state.get("build") or {}).get("run_id") or "").strip()
    if resume and existing_build and not force_new:
        run_id = existing_build
    else:
        run_id = _make_build_run_id(alias, paths, force_new=force_new)

    formal_dir = paths.formal_run_dir(run_id, product)
    formal_dir.mkdir(parents=True, exist_ok=True)
    mid_dir = paths.intermediate_run_dir(run_id, product)
    mid_dir.mkdir(parents=True, exist_ok=True)

    if device_serial:
        project_info = {**project_info, "device_serial": device_serial}

    seed_meta = _seed_context_and_change(
        formal_dir=formal_dir,
        bug_id=bug_id,
        run_id=run_id,
        product=product,
        project_info=project_info,
        approved=approved,
        alias=alias,
        batch_id=batch_id,
    )
    # Mirror seed to intermediate for agent briefs
    for rel in (
        "06_context_snapshot/output",
        "08_changes/output",
        "npi_build/output",
    ):
        src = formal_dir / rel
        dst = mid_dir / rel
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)

    formal_rel = to_repo_relative(paths.repo_root, formal_dir)
    handoff_path = _write_n5_handoff(
        batch_dir,
        build_run_id=run_id,
        bug_id=bug_id,
        enable_auto_test=enable_auto_test,
        formal_rel=formal_rel,
        seed_meta=seed_meta,
    )

    # Update NPI batch + approved_plan gates
    gates = dict(batch_state.get("gates") or {})
    gates["auto_test_allowed"] = bool(enable_auto_test)
    gates["note"] = (
        "Opened via /citfix npi --continue-build --enable-auto-test"
        if enable_auto_test
        else "Handoff ready; auto-test gate still closed"
    )
    batch_state["gates"] = gates
    batch_state["build"] = {
        "run_id": run_id,
        "bug_id": bug_id,
        "entry_mode": "citfix_npi_build",
        "formal": formal_rel,
        "handoff": to_repo_relative(paths.repo_root, handoff_path),
        "enabled_at": _now_iso() if enable_auto_test else None,
    }
    batch_state["stages"] = dict(batch_state.get("stages") or {})
    batch_state["stages"]["n5_build_handoff"] = {
        "status": "completed",
        "output": str(handoff_path),
    }
    batch_state["batch_status"] = "building" if enable_auto_test else "build_handoff"
    batch_state["updated_at"] = _now_iso()
    _write_json(batch_state_path, batch_state)
    _write_json(batch_dir / "workflow_state.json", batch_state)

    approved["gates"] = {
        "auto_test_allowed": bool(enable_auto_test),
        "note": gates["note"],
    }
    _write_json(approved_path, approved)

    # Flip context gate when enabled
    ctx_path = formal_dir / "06_context_snapshot" / "output" / "context.json"
    ctx = _read_json(ctx_path)
    g = dict(ctx.get("gates") or {})
    g["auto_test_allowed"] = bool(enable_auto_test)
    ctx["gates"] = g
    _write_json(ctx_path, ctx)
    mid_ctx = mid_dir / "06_context_snapshot" / "output" / "context.json"
    if mid_ctx.parent.is_dir():
        _write_json(mid_ctx, ctx)

    summary: dict[str, Any] = {
        "schema_version": "1.0",
        "marker": "NPI_BUILD_HANDOFF",
        "batch_id": batch_id,
        "batch_dir": to_repo_relative(paths.repo_root, batch_dir),
        "product_name": product,
        "project_alias": alias,
        "build_run_id": run_id,
        "synthetic_bug_id": bug_id,
        "formal_build_run": formal_rel,
        "auto_test_allowed": bool(enable_auto_test),
        "stats": {
            "auto": seed_meta["auto_count"],
            "human": seed_meta["human_count"],
            "verify_mode": seed_meta["verify_mode"],
        },
        "handoff": to_repo_relative(paths.repo_root, handoff_path),
        "pipeline": None,
    }

    if not enable_auto_test:
        ck = mid_dir / "CHECKPOINT.md"
        ck.write_text(
            (
                f"# CHECKPOINT — NPI build handoff (gate closed)\n\n"
                f"- build_run_id: `{run_id}`\n"
                f"- synthetic_bug_id: `{bug_id}`\n"
                f"- reason: auto_test_allowed=false\n\n"
                f"## next actions\n"
                f"- Review `npi_build/output/test_plan.json` and seeded 08 change\n"
                f"- Open gate and enter 09: "
                f"`/citfix npi {alias} --continue-build --enable-auto-test`\n"
                f"- Or after enable: `/citfix {bug_id} --resume`\n"
            ),
            encoding="utf-8",
        )
        summary["workflow_status"] = "handoff_ready_gate_closed"
        return summary

    # Open path: run shared pipeline from 09 (01–08 skipped by entry_mode)
    has_wf = (mid_dir / "workflow_state.json").is_file() or (
        formal_dir / "workflow_state.json"
    ).is_file()
    wf = run_pipeline(
        bug_id,
        resume=bool((resume or has_wf) and not force_new),
        run_id=run_id,
        force_new=bool(force_new or not has_wf),
        entry_mode="citfix_npi_build",
        force_verify_auto=False,
        device_serial=device_serial or str(project_info.get("device_serial") or "") or None,
        project_alias=alias,
    )
    # Persist product hint for resolve_product on resume
    if wf.checkpoint is None:
        wf.checkpoint = {}
    cp = dict(wf.checkpoint)
    cp["product"] = product
    cp["project_alias"] = alias
    cp["npi_source_batch"] = batch_id
    cp["force_verify_auto"] = False
    wf.checkpoint = cp
    # Re-save via engine save would need import — write formal/mid state files already done
    # by run_pipeline; patch checkpoint by reloading is heavier. Write overlay:
    for state_path in (
        formal_dir / "workflow_state.json",
        mid_dir / "workflow_state.json",
    ):
        if state_path.is_file():
            st = _read_json(state_path)
            st["checkpoint"] = {**(st.get("checkpoint") or {}), **cp}
            st["entry_mode"] = "citfix_npi_build"
            _write_json(state_path, st)

    summary["pipeline"] = {
        "workflow_status": wf.workflow_status,
        "current_stage": wf.current_stage,
        "run_id": wf.run_id,
        "bug_id": wf.bug_id,
        "entry_mode": wf.entry_mode,
    }
    summary["workflow_status"] = wf.workflow_status
    return summary
