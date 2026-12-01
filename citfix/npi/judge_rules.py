"""Deterministic judge_mode / required parsing for CIT NPI Excel rows.

Same inputs always yield the same outputs (no LLM, no wall-clock, no RNG).
"""

from __future__ import annotations

import hashlib
import re
from typing import Literal

JudgeLabel = Literal["软件自动判断", "人工"]
RequiredLabel = Literal["是", "否"]
JudgeMode = Literal["auto_judge", "human", "unknown"]
RequiredMode = Literal["yes", "no", "pending", "invalid"]

# Normalized display labels written into generated Excel / JSON.
JUDGE_AUTO = "软件自动判断"
JUDGE_HUMAN = "人工"

# Accepted raw spellings → canonical judge label (before mode enum).
_JUDGE_ALIASES: dict[str, JudgeLabel] = {
    "软件自动判断": JUDGE_AUTO,
    "软件自動判斷": JUDGE_AUTO,
    "自动判断": JUDGE_AUTO,
    "自動判斷": JUDGE_AUTO,
    "auto": JUDGE_AUTO,
    "automatic": JUDGE_AUTO,
    "人工": JUDGE_HUMAN,
    "人工判断": JUDGE_HUMAN,
    "人工判斷": JUDGE_HUMAN,
    "人工操作": JUDGE_HUMAN,
    "人工操作，软件自动判断": JUDGE_HUMAN,
    "人工操作,软件自动判断": JUDGE_HUMAN,
    "人工操作，软件自動判斷": JUDGE_HUMAN,
    "human": JUDGE_HUMAN,
    "manual": JUDGE_HUMAN,
}

_HUMAN_MARKERS: tuple[str, ...] = (
    "观察",
    "觀察",
    "点击测试通过",
    "点击成功",
    "点击失败",
    "點擊",
    "人工",
    "预览",
    "預覽",
    "图像清晰",
    "圖像清晰",
    "指示灯",
    "指示燈",
    "背光",
    "依次点击",
    "依次點擊",
    "符合要求",
    "点：测试通过",
    "點：測試通過",
    "摄像区域",
    "攝像區域",
    "菜单键",
    "菜單鍵",
    "返回键",
    "觸碰",
    "触碰",
    "闪光灯",
    "閃光燈",
    "马达间歇",
    "馬達間歇",
    "亮度显示",
    "亮度顯示",
    "红」「绿",
    "「红」",
    "「紅」",
)

_AUTO_MARKERS: tuple[str, ...] = (
    "软件自动判断",
    "軟件自動判斷",
    "检测到",
    "檢測到",
    "自动测试通过",
    "自動測試通過",
    "自动通过",
    "自動通過",
    "数值有变化",
    "數值有變化",
    "自动检测",
    "自動檢測",
    "识别到",
    "識別到",
    "读取到",
    "讀取到",
    "软件自动读取",
    "軟件自動讀取",
    "自动打开",
    "自動打開",
    "枚举",
    "列舉",
    "搜索到",
    "搜索到WIFI",
    "收到3颗",
    "收到3顆",
    "PIN列举",
    "PIN列舉",
)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").strip())


def canonicalize_judge_label(raw: str | None) -> JudgeLabel | None:
    """Map Excel 判断方式 cell to canonical label, or None if empty/unknown."""
    s = _compact(str(raw or ""))
    if not s:
        return None
    if s in _JUDGE_ALIASES:
        return _JUDGE_ALIASES[s]
    low = s.lower()
    if low in _JUDGE_ALIASES:
        return _JUDGE_ALIASES[low]
    # Fuzzy: contains both human-op and auto → human (operator required).
    if "人工" in s and ("自动" in s or "自動" in s):
        return JUDGE_HUMAN
    if s in (JUDGE_AUTO, JUDGE_HUMAN):
        return s  # type: ignore[return-value]
    return None


def judge_label_to_mode(label: JudgeLabel | None) -> JudgeMode:
    if label == JUDGE_AUTO:
        return "auto_judge"
    if label == JUDGE_HUMAN:
        return "human"
    return "unknown"


def score_criteria_for_judge(criteria: str) -> tuple[JudgeLabel, dict[str, int]]:
    """Pure function: criteria text → judge label + marker counts.

    Tie-break order (stable):
    1. Higher marker score wins.
    2. Equal scores → if criteria starts with 软件自动判断 → auto.
    3. Else if any human marker → human.
    4. Else → auto (default for factory continuous lines).
    """
    text = str(criteria or "")
    human = sum(1 for m in _HUMAN_MARKERS if m in text)
    auto = sum(1 for m in _AUTO_MARKERS if m in text)
    scores = {"human_markers": human, "auto_markers": auto}
    if auto > human:
        return JUDGE_AUTO, scores
    if human > auto:
        return JUDGE_HUMAN, scores
    stripped = text.lstrip()
    if stripped.startswith("软件自动判断") or stripped.startswith("軟件自動判斷"):
        return JUDGE_AUTO, scores
    if human > 0:
        return JUDGE_HUMAN, scores
    return JUDGE_AUTO, scores


def derive_judge_from_criteria(criteria: str) -> tuple[JudgeLabel, JudgeMode, dict[str, int]]:
    label, scores = score_criteria_for_judge(criteria)
    return label, judge_label_to_mode(label), scores


def parse_required_cell(raw: str | None) -> tuple[RequiredMode, RequiredLabel | None]:
    """Parse 是否需要测试. Ambiguous / empty → pending or invalid (never guess yes)."""
    s = str(raw or "").strip()
    if not s:
        return "pending", None
    compact = _compact(s)
    # Template radio residue: "o是  o否" / "○是  ○否" without exclusive mark.
    has_yes = bool(re.search(r"[○〇Oo0]?\s*是", s))
    has_no = bool(re.search(r"[○〇Oo0]?\s*否", s))
    # Exclusive filled forms
    if compact in ("是", "Y", "y", "YES", "yes", "需要", "要"):
        return "yes", "是"
    if compact in ("否", "N", "n", "NO", "no", "不需要", "不要"):
        return "no", "否"
    # "是" only (circle left on 是) vs both circles present as template
    yes_marked = bool(re.search(r"[●◆■√☑]\s*是|是\s*[●◆■√☑]", s))
    no_marked = bool(re.search(r"[●◆■√☑]\s*否|否\s*[●◆■√☑]", s))
    if yes_marked and not no_marked:
        return "yes", "是"
    if no_marked and not yes_marked:
        return "no", "否"
    # Plain "是" / "否" as sole meaningful token after stripping circles
    tokens = re.findall(r"是|否", s)
    if tokens == ["是"]:
        return "yes", "是"
    if tokens == ["否"]:
        return "no", "否"
    if has_yes and has_no and not yes_marked and not no_marked:
        # Unfilled template radio
        return "pending", None
    if has_yes and not has_no:
        return "yes", "是"
    if has_no and not has_yes:
        return "no", "否"
    return "invalid", None


def required_yes_deterministic(item_key: str, *, yes_ratio_percent: int = 95) -> bool:
    """Stable ~yes_ratio% yes using sha256(item_key); no RNG."""
    ratio = max(0, min(100, int(yes_ratio_percent)))
    digest = hashlib.sha256(item_key.encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) % 100
    return bucket < ratio


def note_suggests_skip(note: str | None) -> bool:
    """Deterministic skip hint from 备注 (does not override an explicit 是)."""
    n = str(note or "")
    markers = ("不加", "不测", "不測", "不支持", "暂不加", "暫不加", "目前不加")
    return any(m in n for m in markers)
