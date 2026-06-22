"""
Primary monthly labour-cost calculator.

A faithful Python port of a production JavaScript implementation (segment-split style).
This is the "implementation under test"; reference.py re-derives the same numbers in a
deliberately different style (minute arrays), and the differential tests assert they agree.

Spec it implements (Japanese labour-law style):
  - Break deduction: >= 6h => 45 min, > 8h => 60 min (the >= boundary is intentional).
  - Night premium: 22:00-05:00 at +0.25x.
  - Overtime: > 8h/day OR > 40h/week at +0.25x (first 60h/month), > 60h/month at +0.5x.
  - Overtime and night premiums stack (1.5x / 1.75x effective).
  - Fixed-salary staff: monthly amount as-is, regardless of days worked.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date
from typing import List, Dict, Optional


DEFAULT_BREAKS = {6: 45, 8: 60}  # the reference implementation getBreaksForStoreKey のデフォルト
STAFF_PAY_TYPE_FIXED = "fixed"
STAFF_PAY_TYPE_HOURLY = "hourly"


def calc_break_minutes(duration_hours: float, breaks: Dict[int, int] = None) -> int:
    """the reference implementation calcBreakMinutes(duration, options) の移植。
    duration_hours >= threshold の閾値を順に適用し、最後の値を返す。
    """
    if breaks is None:
        breaks = DEFAULT_BREAKS
    thresholds = sorted(breaks.keys())
    applied = 0
    for threshold in thresholds:
        if duration_hours >= threshold:
            applied = int(breaks[threshold])
    return applied


def calc_net_hours(start: float, end: float, breaks: Dict[int, int] = None) -> float:
    """the reference implementation calcNetHours の移植。0跨ぎは +24。"""
    duration = end - start
    if duration <= 0:
        duration = end + 24 - start
    if duration <= 0:
        return 0.0
    break_minutes = calc_break_minutes(duration, breaks)
    net = duration - break_minutes / 60.0
    return net if net > 0 else 0.0


def get_night_hours(start: float, end: float) -> float:
    """the reference implementation getNightHours の移植。end <= start なら 0 を返す (0跨ぎは split で処理前提)。
    深夜帯: 0-5時、22-24時。
    """
    if end <= start:
        return 0.0
    night1_start, night1_end = 0, 5
    night2_start, night2_end = 22, 24

    def overlap(a_start, a_end, b_start, b_end):
        return max(0.0, min(a_end, b_end) - max(a_start, b_start))

    total = overlap(start, end, night1_start, night1_end)
    total += overlap(start, end, night2_start, night2_end)
    return total


@dataclass
class ShiftSegment:
    day_offset: int  # 0=当日, 1=翌日
    start: float
    end: float
    net_hours: float
    night_hours: float
    raw_hours: float
    break_minutes: float


def split_shift_with_breaks(start: float, end: float, breaks: Dict[int, int] = None) -> List[ShiftSegment]:
    """the reference implementation splitShiftWithBreaks の移植。
    0跨ぎは 2 セグメントに分割し、各セグメントで net/night を比例配分。
    """
    segments: List[ShiftSegment] = []
    duration = end - start
    if duration <= 0:
        duration = end + 24 - start
    if duration <= 0:
        return segments

    break_minutes_total = calc_break_minutes(duration, breaks)
    net_total = duration - break_minutes_total / 60.0
    if net_total < 0:
        net_total = 0.0

    def add_segment(day_offset: int, seg_start: float, seg_end: float):
        seg_duration = seg_end - seg_start
        if seg_duration <= 0:
            return
        ratio = seg_duration / duration
        net_hours = net_total * ratio
        night_raw = get_night_hours(seg_start, seg_end)
        night_hours = net_hours * (night_raw / seg_duration) if seg_duration > 0 else 0.0
        segments.append(
            ShiftSegment(
                day_offset=day_offset,
                start=seg_start,
                end=seg_end,
                net_hours=net_hours,
                night_hours=night_hours,
                raw_hours=seg_duration,
                break_minutes=break_minutes_total * ratio,
            )
        )

    if end >= start:
        add_segment(0, start, end)
    else:
        add_segment(0, start, 24)
        add_segment(1, 0, end)
    return segments


def get_week_index(year: int, month_zero_based: int, day: int) -> int:
    """the reference implementation getWeekIndex の移植。月の1日の曜日オフセットを使って週インデックスを計算。
    month_zero_based: 1月=0、12月=11 (JS Date 互換)
    """
    # JS Date.getDay(): 日=0, 月=1, ...
    first = date(year, month_zero_based + 1, 1)
    # python date.weekday(): 月=0, 日=6 → JS互換に変換
    offset = (first.weekday() + 1) % 7
    return (day - 1 + offset) // 7


@dataclass
class StaffInfo:
    wage: float  # 現在時給 (fallback)
    fixed: float = 0.0  # 月額固定給
    pay_type: str = STAFF_PAY_TYPE_HOURLY  # "hourly" or "fixed"
    wage_history: List[Dict] = field(default_factory=list)  # [{from: "YYYY-MM", wage: number}]


def format_month_key(year: int, month_zero_based: int) -> str:
    return f"{year}-{month_zero_based + 1:02d}"


def get_wage_for_month(staff: "StaffInfo", year: int, month_zero_based: int) -> float:
    """対象月に適用される時給を返す。the reference implementation getWageForMonth の Python 移植。"""
    history = staff.wage_history or []
    if not history:
        return staff.wage
    target_key = format_month_key(year, month_zero_based)
    sorted_history = sorted(history, key=lambda x: x.get('from', ''))
    applied = None
    for entry in sorted_history:
        from_key = str(entry.get('from', ''))
        if from_key <= target_key:
            try:
                applied = float(entry.get('wage'))
            except (TypeError, ValueError):
                continue
    return applied if applied is not None else staff.wage


@dataclass
class MonthSummary:
    """月次集計入力。各日の労働時間と深夜時間を保持。"""
    total_hours: float
    night_hours: float
    daily_hours: List[float]  # length = days_in_month


def calc_monthly_cost(summary: MonthSummary, staff: StaffInfo, year: int, month_zero_based: int) -> int:
    """the reference implementation calcMonthlyCostFromSummaryEntry の移植。
    返り値は Math.round 相当の整数（円）。
    """
    daily_hours = summary.daily_hours
    daily_overtime = [max(0.0, h - 8.0) for h in daily_hours]
    daily_overtime_total = sum(daily_overtime)

    weekly_totals: Dict[int, float] = {}
    for index, hours in enumerate(daily_hours):
        wk = get_week_index(year, month_zero_based, index + 1)
        weekly_totals[wk] = weekly_totals.get(wk, 0.0) + hours

    weekly_overtime_extra = 0.0
    # 2026-05-26 修正版: getWeekIndex に基づいて同じ週の日次残業を合計する
    # (旧実装は配列インデックス7日ずつスライスしていたため、月初が日曜以外の月で誤計算)
    for wk in sorted(weekly_totals.keys()):
        week_hours = weekly_totals[wk]
        week_over = max(0.0, week_hours - 40.0)
        daily_in_week = 0.0
        for day_idx, hours in enumerate(daily_hours):
            if get_week_index(year, month_zero_based, day_idx + 1) == wk:
                daily_in_week += daily_overtime[day_idx]
        weekly_overtime_extra += max(0.0, week_over - daily_in_week)

    overtime_hours = daily_overtime_total + weekly_overtime_extra
    overtime25 = min(overtime_hours, 60.0)
    overtime50 = max(0.0, overtime_hours - 60.0)

    wage = get_wage_for_month(staff, year, month_zero_based)
    fixed_pay = staff.fixed
    pay_type = staff.pay_type
    total_hours = summary.total_hours
    night_hours = summary.night_hours

    if pay_type == STAFF_PAY_TYPE_FIXED:
        monthly_cost = fixed_pay
    else:
        monthly_cost = (
            total_hours * wage
            + wage * (overtime25 * 0.25 + overtime50 * 0.5)
            + wage * (night_hours * 0.25)
        )

    return round(monthly_cost)


# === シフト文字列パース ===

SPECIAL_VALUES = {
    "V": None,       # 希望休 (0時間)
    "／": None,      # 公休 (0時間、全角スラッシュ)
    "/": None,       # 公休 (0時間、半角スラッシュ)
    "希望休": None,
    "公休": None,
    "": None,        # 空欄
}

SPECIAL_TIME_MAPPING = {
    "C": (23, 5),    # 深夜固定シフト
}


def parse_shift_value(value: str) -> Optional[tuple]:
    """シフトセルの値をパース。
    Returns: (start, end) or None (休み)
    """
    v = str(value).strip()
    if v in SPECIAL_VALUES:
        return None
    if v in SPECIAL_TIME_MAPPING:
        return SPECIAL_TIME_MAPPING[v]
    # "22-8" や "9-17" など
    if "-" in v:
        parts = v.split("-")
        if len(parts) == 2:
            try:
                start = float(parts[0])
                end = float(parts[1])
                return (start, end)
            except ValueError:
                return None
    return None


def build_month_summary(
    shift_cells: List[str],
    year: int,
    month_zero_based: int,
    breaks: Dict[int, int] = None,
) -> MonthSummary:
    """1ヶ月分のシフトセルから MonthSummary を構築。
    日跨ぎは「シフトの開始日」に集計する（the reference implementation の方針に合わせる）。
    """
    days_in_month = len(shift_cells)
    daily_hours = [0.0] * days_in_month
    daily_night = [0.0] * days_in_month

    for day_index, cell in enumerate(shift_cells):
        parsed = parse_shift_value(cell)
        if parsed is None:
            continue
        start, end = parsed
        segments = split_shift_with_breaks(start, end, breaks)
        for seg in segments:
            # シフトの開始日に集計（the reference implementation: 月次集計は当該日の dailyHours に積む）
            daily_hours[day_index] += seg.net_hours
            daily_night[day_index] += seg.night_hours

    return MonthSummary(
        total_hours=sum(daily_hours),
        night_hours=sum(daily_night),
        daily_hours=daily_hours,
    )
