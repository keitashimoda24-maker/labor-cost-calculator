"""
全テストケースで「アプリ計算移植」と「独立検算」を実行して差分を出力。
"""

from __future__ import annotations
import sys
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).parent))

from labor_cost.calc import (
    build_month_summary,
    calc_monthly_cost,
    StaffInfo,
    STAFF_PAY_TYPE_FIXED,
    STAFF_PAY_TYPE_HOURLY,
)
from labor_cost.reference import (
    calc_independent_monthly_cost,
    PAY_TYPE_FIXED,
    PAY_TYPE_HOURLY,
)
from tests.cases import get_test_cases, TestCase


def run_one(case: TestCase):
    """1ケース実行。Returns: (case, app_value, indep_value, diff, pass_flag, app_summary)"""
    # アプリ計算
    app_summary = build_month_summary(
        case.shift_cells, case.year, case.month_zero_based
    )
    staff = StaffInfo(
        wage=case.wage,
        fixed=case.fixed_pay,
        pay_type=STAFF_PAY_TYPE_FIXED if case.pay_type == "fixed" else STAFF_PAY_TYPE_HOURLY,
        wage_history=list(case.wage_history or []),
    )
    app_value = calc_monthly_cost(app_summary, staff, case.year, case.month_zero_based)

    # 独立検算
    indep_value = calc_independent_monthly_cost(
        case.shift_cells,
        case.wage,
        case.year,
        case.month_zero_based,
        pay_type=PAY_TYPE_FIXED if case.pay_type == "fixed" else PAY_TYPE_HOURLY,
        fixed_pay=case.fixed_pay,
        wage_history=list(case.wage_history or []),
    )

    diff = app_value - indep_value
    # 1円以内は丸め誤差として一致扱い
    pass_flag = abs(diff) <= 1
    return case, app_value, indep_value, diff, pass_flag, app_summary


def format_report(results) -> str:
    lines = []
    lines.append("=" * 90)
    lines.append("シフト管理アプリ 人件費計算 検算レポート")
    lines.append("=" * 90)
    lines.append("")

    pass_count = sum(1 for r in results if r[4])
    fail_count = len(results) - pass_count

    lines.append(f"総ケース数: {len(results)}")
    lines.append(f"一致: {pass_count} / 不一致: {fail_count}")
    lines.append("")
    lines.append("-" * 90)
    lines.append(f"{'ケース名':<35} {'アプリ計算':>12} {'独立検算':>12} {'差分':>10} {'判定':>6}")
    lines.append("-" * 90)

    for case, app_v, indep_v, diff, ok, _ in results:
        mark = "OK" if ok else "NG"
        lines.append(f"{case.name:<35} {app_v:>12,} {indep_v:>12,} {diff:>+10,} {mark:>6}")

    lines.append("-" * 90)
    lines.append("")

    # 不一致ケースの詳細
    fails = [r for r in results if not r[4]]
    if fails:
        lines.append("=" * 90)
        lines.append("不一致ケースの詳細")
        lines.append("=" * 90)
        for case, app_v, indep_v, diff, _, app_summary in fails:
            lines.append("")
            lines.append(f"### {case.name}")
            lines.append(f"  説明: {case.description}")
            lines.append(f"  期待値メモ: {case.expected_note}")
            lines.append(f"  アプリ計算: {app_v:,}円")
            lines.append(f"  独立検算  : {indep_v:,}円")
            lines.append(f"  差分      : {diff:+,}円")
            lines.append(f"  アプリ集計: 総時間={app_summary.total_hours:.4f}h, 深夜={app_summary.night_hours:.4f}h")
            lines.append(f"  日次時間  : {[round(h, 3) for h in app_summary.daily_hours if h > 0]}")
    else:
        lines.append("全ケース一致：アプリの計算はthe spec通りに動いています。")

    lines.append("")
    lines.append("=" * 90)
    lines.append("検算の前提（spec-confirmed）")
    lines.append("=" * 90)
    lines.append("  - 休憩控除: 6h以上=45分、8h超=60分（>=判定が意図的）")
    lines.append("  - 固定給スタッフ: 月額そのまま（出勤日数に関わらない）")
    lines.append("  - 深夜帯: 22:00-翌5:00 × +25%")
    lines.append("  - 残業: 日8h超 OR 週40h超 × +25%（月60h超分は +50%）")
    lines.append("  - 休憩は全勤務時間に按分（深夜分にも按分される）")
    lines.append("")
    lines.append("検算手法:")
    lines.append("  - app_calc_port.py: the reference implementation のロジックを Python に忠実移植（セグメント分割方式）")
    lines.append("  - independent_calc.py: 同仕様を別実装スタイル（分単位配列方式）で書いた独立計算")
    lines.append("  - 両者が一致すれば「the reference implementation は仕様通り動いている」と判断できる")
    lines.append("")
    return "\n".join(lines)


def main():
    cases = get_test_cases()
    results = [run_one(c) for c in cases]
    report = format_report(results)
    print(report)

    # ファイルにも保存
    report_path = Path(__file__).parent / "REPORT.txt"
    report_path.write_text(report, encoding="utf-8")
    print(f"\nレポート保存先: {report_path}")


if __name__ == "__main__":
    main()
