"""
Independent reference implementation (the differential-testing oracle).

Written in a deliberately different style from calc.py — it expands each shift into an
array of worked minutes rather than splitting into segments. If two implementations built
from different mental models agree on every boundary case, the calculation is very likely
correct. That is the whole point of this repo.

Spec (same as calc.py):
  - Break deduction: >= 6h => 45 min, > 8h => 60 min (the >= boundary is intentional).
  - Breaks are pro-rated across the whole shift (matches the production spec).
  - Night window: 22:00-05:00 at +0.25x.
  - Overtime: > 8h/day OR > 40h/week at +0.25x (<= 60h/month), > 60h/month at +0.5x.
  - Overtime and night premiums stack.
  - Fixed-salary staff: monthly amount as-is.

Hourly formula:
  base     = net_hours (after break) * wage
  overtime = (min(ot, 60) * 0.25 + max(0, ot - 60) * 0.5) * wage
  night    = night_hours (pro-rated, after break) * 0.25 * wage
  monthly  = base + overtime + night
"""

from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from typing import List, Optional, Tuple, Dict


DEFAULT_BREAKS = {6: 45, 8: 60}
PAY_TYPE_FIXED = "fixed"
PAY_TYPE_HOURLY = "hourly"

NIGHT_INTERVALS = [(0, 5), (22, 24)]  # 深夜割増対象（時単位）


def is_night_hour(hour: int) -> bool:
    """指定時刻（時、0-23）が深夜帯か判定。"""
    return (0 <= hour < 5) or (22 <= hour < 24)


def compute_break_minutes_independent(duration_minutes: int, breaks: Dict[int, int] = None) -> int:
    """休憩控除を独立計算（分単位）。"""
    if breaks is None:
        breaks = DEFAULT_BREAKS
    duration_hours = duration_minutes / 60.0
    thresholds_sorted = sorted(breaks.keys())
    applied = 0
    for th in thresholds_sorted:
        if duration_hours >= th:
            applied = int(breaks[th])
    return applied


def expand_shift_to_minutes(start: float, end: float) -> List[int]:
    """シフトを「絶対時刻（分、0=月初0時相当の連続時刻）」のリストに展開。
    0跨ぎは end+24 として連続させる。
    Returns: 勤務している絶対時刻（分）のリスト。
    """
    start_min = int(round(start * 60))
    end_min = int(round(end * 60))
    if end_min <= start_min:
        end_min += 24 * 60
    return list(range(start_min, end_min))


def absolute_minute_to_hour_of_day(abs_min: int) -> int:
    """絶対分（0=その日の0時）を 0-23 の時に変換（24h繰り返し）。"""
    h = (abs_min // 60) % 24
    return h


@dataclass
class DayMetrics:
    """1日分のシフトから抽出した指標（休憩控除前の生時間）。"""
    raw_duration_min: int
    night_min: int


def compute_day_metrics(start: float, end: float) -> DayMetrics:
    """1日分のシフトから 生勤務分・生深夜分 を計算（休憩控除前）。"""
    minutes = expand_shift_to_minutes(start, end)
    night_count = sum(1 for m in minutes if is_night_hour(absolute_minute_to_hour_of_day(m)))
    return DayMetrics(
        raw_duration_min=len(minutes),
        night_min=night_count,
    )


@dataclass
class IndependentSummary:
    total_net_hours: float
    night_hours: float
    daily_net_hours: List[float]


def build_independent_summary(
    shift_cells: List[str],
    breaks: Dict[int, int] = None,
) -> IndependentSummary:
    """1ヶ月のシフトから独立計算で MonthSummary 相当を構築。
    休憩は raw_duration に対する按分で deduct する（the reference implementation 仕様に合わせる）。
    """
    days_in_month = len(shift_cells)
    daily_net = [0.0] * days_in_month
    daily_night_net = [0.0] * days_in_month

    from labor_cost.calc import parse_shift_value  # 同じパーサーを使う（パース差分は別問題）

    for day_index, cell in enumerate(shift_cells):
        parsed = parse_shift_value(cell)
        if parsed is None:
            continue
        start, end = parsed
        m = compute_day_metrics(start, end)
        if m.raw_duration_min <= 0:
            continue
        break_min = compute_break_minutes_independent(m.raw_duration_min, breaks)
        net_min = m.raw_duration_min - break_min
        if net_min < 0:
            net_min = 0
        # 深夜分も同じ比率で按分
        night_ratio = m.night_min / m.raw_duration_min if m.raw_duration_min > 0 else 0.0
        net_night_min = net_min * night_ratio

        # 集計は「シフト開始日」に積む（日跨ぎ翌日分も開始日にまとめる: the reference implementation 仕様）
        daily_net[day_index] += net_min / 60.0
        daily_night_net[day_index] += net_night_min / 60.0

    return IndependentSummary(
        total_net_hours=sum(daily_net),
        night_hours=sum(daily_night_net),
        daily_net_hours=daily_net,
    )


def get_week_index_indep(year: int, month_zero_based: int, day: int) -> int:
    """週インデックス計算（独立実装・JS getDay 互換）。"""
    first = date(year, month_zero_based + 1, 1)
    offset_js = (first.weekday() + 1) % 7  # JS: 日=0, 月=1...
    return (day - 1 + offset_js) // 7


def calc_overtime_hours(daily_hours: List[float], year: int, month_zero_based: int) -> float:
    """残業時間（月合計）を独立計算。
    - 日次: 8h超分
    - 週次: 40h超分のうち、日次でカウント済みでないもの
    """
    daily_overtime = [max(0.0, h - 8.0) for h in daily_hours]
    daily_total = sum(daily_overtime)

    # 週別集計
    weekly: Dict[int, List[int]] = {}  # week_index -> list of day_index
    for day_index in range(len(daily_hours)):
        wk = get_week_index_indep(year, month_zero_based, day_index + 1)
        weekly.setdefault(wk, []).append(day_index)

    weekly_extra = 0.0
    for wk, days in weekly.items():
        week_hours = sum(daily_hours[d] for d in days)
        week_over = max(0.0, week_hours - 40.0)
        daily_in_week = sum(daily_overtime[d] for d in days)
        weekly_extra += max(0.0, week_over - daily_in_week)

    return daily_total + weekly_extra


def get_wage_for_month_indep(wage: float, wage_history: list, year: int, month_zero_based: int) -> float:
    """月別時給を独立計算（独立検算向け）。"""
    if not wage_history:
        return wage
    target_key = f"{year}-{month_zero_based + 1:02d}"
    sorted_history = sorted(wage_history, key=lambda x: x.get('from', ''))
    applied = None
    for entry in sorted_history:
        if str(entry.get('from', '')) <= target_key:
            try:
                applied = float(entry.get('wage'))
            except (TypeError, ValueError):
                continue
    return applied if applied is not None else wage


def calc_independent_monthly_cost(
    shift_cells: List[str],
    wage: float,
    year: int,
    month_zero_based: int,
    pay_type: str = PAY_TYPE_HOURLY,
    fixed_pay: float = 0.0,
    breaks: Dict[int, int] = None,
    wage_history: list = None,
) -> int:
    """独立検算による月次人件費。"""
    if pay_type == PAY_TYPE_FIXED:
        return round(fixed_pay)

    effective_wage = get_wage_for_month_indep(wage, wage_history or [], year, month_zero_based)
    summary = build_independent_summary(shift_cells, breaks)
    overtime_hours = calc_overtime_hours(summary.daily_net_hours, year, month_zero_based)
    overtime25 = min(overtime_hours, 60.0)
    overtime50 = max(0.0, overtime_hours - 60.0)

    base_pay = summary.total_net_hours * effective_wage
    overtime_pay = effective_wage * (overtime25 * 0.25 + overtime50 * 0.5)
    night_pay = effective_wage * summary.night_hours * 0.25

    total = base_pay + overtime_pay + night_pay
    return round(total)
