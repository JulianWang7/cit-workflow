#!/usr/bin/env python3
"""Generate a usable CIT NPI req xlsx from the SRM6690D template.

Writes Desktop/SRM6690D-CIT功能测试需求项列表-可用版.xlsx by default.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from citfix.npi.judge_rules import (  # noqa: E402
    JUDGE_AUTO,
    JUDGE_HUMAN,
    derive_judge_from_criteria,
)


def _desktop() -> Path:
    return Path.home() / "Desktop"


def generate(
    template: Path,
    output: Path,
    *,
    product_alias: str = "SRM6690D",
    yes_ratio_percent: int = 95,
) -> Path:
    from openpyxl import load_workbook

    if not template.is_file():
        raise FileNotFoundError(template)
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template, output)

    wb = load_workbook(output)
    if "PCBA CIT TEST" not in wb.sheetnames:
        raise ValueError("template missing sheet PCBA CIT TEST")
    ws = wb["PCBA CIT TEST"]

    headers = {str(c.value).strip(): idx for idx, c in enumerate(ws[3], start=1) if c.value}
    col_name = headers.get("测试项名称")
    col_judge = headers.get("判断方式")
    col_criteria = headers.get("测试方法及判定标准")
    col_req = headers.get("是否需要测试")
    col_seq = headers.get("顺序")
    if not all([col_name, col_judge, col_criteria, col_req, col_seq]):
        raise ValueError(f"missing columns in template: {headers}")

    data_rows: list[int] = []
    for r in range(4, ws.max_row + 1):
        name = ws.cell(r, col_name).value
        seq = ws.cell(r, col_seq).value
        if name is None and seq is None:
            val0 = ws.cell(r, 1).value
            if val0 and any(x in str(val0) for x in ("评审", "会签")):
                break
            continue
        if name is None:
            continue
        data_rows.append(r)

    # Deterministic ~yes_ratio%: sort by sha256(item_key), mark lowest fraction as 否.
    scored: list[tuple[str, int]] = []
    for r in data_rows:
        name = str(ws.cell(r, col_name).value).strip()
        seq = int(float(ws.cell(r, col_seq).value))
        item_key = f"{product_alias}:PCBA:{seq:03d}:{name}"
        digest = hashlib.sha256(item_key.encode("utf-8")).hexdigest()
        scored.append((digest, r))
    scored.sort(key=lambda x: x[0])
    n = len(scored)
    no_count = max(1, (n * (100 - int(yes_ratio_percent)) + 99) // 100) if n else 0
    no_rows = {r for _, r in scored[:no_count]}

    for r in data_rows:
        criteria = str(ws.cell(r, col_criteria).value or "")
        label, _mode, _scores = derive_judge_from_criteria(criteria)
        ws.cell(r, col_judge).value = label if label in (JUDGE_AUTO, JUDGE_HUMAN) else JUDGE_AUTO
        ws.cell(r, col_req).value = "否" if r in no_rows else "是"

    wb.save(output)
    wb.close()
    return output


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--template",
        default=str(_desktop() / "SRM6690D-CIT功能测试需求项列表.xlsx"),
    )
    p.add_argument(
        "--output",
        default=str(_desktop() / "SRM6690D-CIT功能测试需求项列表-可用版.xlsx"),
    )
    p.add_argument("--yes-ratio", type=int, default=95)
    args = p.parse_args(argv)
    out = generate(Path(args.template), Path(args.output), yes_ratio_percent=args.yes_ratio)
    print(f"Wrote: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
