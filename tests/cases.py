"""
人件費計算の境界条件テストケース。
各ケースで「アプリ計算 (the reference implementation移植)」と「独立検算」の結果を比較する。

カバーする論点:
  1. 通常シフト (基本給のみ)
  2. 休憩控除の境界 (5h59分、6h00分、6h01分、7h59分、8h00分、8h01分)
  3. 深夜割増 (22-24時、0-5時、両方)
  4. 0跨ぎシフト (22-8、23-5、20-3)
  5. 日次残業 (10h勤務)
  6. 週次残業 (毎日6h × 7日)
  7. 月60h超残業 (毎日10h × 22日)
  8. 残業 + 深夜 重複 (12時間勤務で深夜帯含む)
  9. 特殊値 (V, /, C, 空欄)
  10. 固定給スタッフ
  11. 短時間勤務 (3h)
  12. 1日に1シフト = 月1日勤務
  13. 月途中で時給変更 (※現状非対応・新機能要望)
"""

from dataclasses import dataclass, field
from typing import List, Dict


@dataclass
class TestCase:
    name: str
    description: str
    shift_cells: List[str]  # 31日分など、月の日数分
    wage: float = 1100.0
    pay_type: str = "hourly"
    fixed_pay: float = 0.0
    year: int = 2026
    month_zero_based: int = 4  # 2026年5月 (0-based)
    expected_note: str = ""  # 期待値の備考（事前に手計算した場合）
    wage_history: list = field(default_factory=list)  # [{"from": "YYYY-MM", "wage": number}]


def _pad_month(cells: List[str], days_in_month: int = 31) -> List[str]:
    """指定日数分まで空欄でパディング。"""
    out = list(cells)
    while len(out) < days_in_month:
        out.append("")
    return out[:days_in_month]


def get_test_cases() -> List[TestCase]:
    cases: List[TestCase] = []

    # ========== 1. 通常シフト ==========
    cells = _pad_month(["9-17"])  # 1日のみ 9-17 = 8h
    cases.append(TestCase(
        name="01_normal_8h_single_day",
        description="1日だけ9-17の通常勤務（休憩前8h、6h以上=45分控除）",
        shift_cells=cells,
        wage=1100,
        expected_note="raw 8h → 控除45分 → 正味7.25h × 1100 = 7975円。深夜0、残業0。",
    ))

    # ========== 2. 休憩控除の境界 ==========
    cases.append(TestCase(
        name="02_break_boundary_5h59",
        description="5.98h（5h59分相当）勤務：控除0分",
        shift_cells=_pad_month(["9-14.98"]),
        wage=1100,
        expected_note="5.98h × 1100 = 6578円",
    ))
    cases.append(TestCase(
        name="03_break_boundary_6h_exact",
        description="6h00分ジャスト勤務：6h≥6で45分控除（the spec）",
        shift_cells=_pad_month(["9-15"]),
        wage=1100,
        expected_note="6h - 45分 = 5.25h × 1100 = 5775円",
    ))
    cases.append(TestCase(
        name="04_break_boundary_6h01",
        description="6h01分勤務：45分控除",
        shift_cells=_pad_month(["9-15.02"]),
        wage=1100,
        expected_note="6.02h - 0.75h = 5.27h × 1100 ≈ 5797円",
    ))
    cases.append(TestCase(
        name="05_break_boundary_8h_exact",
        description="8h00分ジャスト勤務：8h≥8で60分控除",
        shift_cells=_pad_month(["9-17"]),
        wage=1100,
        expected_note="8h - 60分 = 7h × 1100 = 7700円。※01と同じシフトだが期待値は同じ（45 vs 60差は実装の通り）",
    ))
    cases.append(TestCase(
        name="06_break_boundary_8h01",
        description="8h01分勤務：60分控除",
        shift_cells=_pad_month(["9-17.02"]),
        wage=1100,
        expected_note="8.02h - 1h = 7.02h × 1100 ≈ 7722円",
    ))

    # ========== 3. 深夜割増 ==========
    cases.append(TestCase(
        name="07_night_22_24",
        description="22-24時の2時間勤務（全部深夜帯）",
        shift_cells=_pad_month(["22-24"]),
        wage=1100,
        expected_note="raw 2h → 控除0 → 正味2h × 1100 + 2h × 0.25 × 1100 = 2750円",
    ))
    cases.append(TestCase(
        name="08_night_0_5",
        description="0-5時の5時間勤務（全部深夜帯）",
        shift_cells=_pad_month(["0-5"]),
        wage=1100,
        expected_note="raw 5h → 控除0 → 正味5h × 1100 + 5h × 0.25 × 1100 = 6875円",
    ))

    # ========== 4. 0跨ぎシフト ==========
    cases.append(TestCase(
        name="09_overnight_22_8",
        description="22時-翌8時の10時間勤務（深夜7h含む）",
        shift_cells=_pad_month(["22-8"]),
        wage=1100,
        expected_note="raw 10h → 控除60分 → 正味9h。深夜raw=7h、按分後 9 × 7/10 = 6.3h。基本給9×1100=9900、深夜0.25×6.3×1100=1733、残業1×0.25×1100=275。計11908円",
    ))
    cases.append(TestCase(
        name="10_overnight_23_5_via_C",
        description="特殊値 C = 23-5 の深夜固定シフト",
        shift_cells=_pad_month(["C"]),
        wage=1100,
        expected_note="raw 6h → 控除45分（>=6h）→ 正味5.25h。全部深夜。基本5.25×1100=5775、深夜0.25×5.25×1100=1444。計7219円",
    ))

    # ========== 5. 日次残業 ==========
    cases.append(TestCase(
        name="11_daily_overtime_10h",
        description="9-20時の10時間勤務（1日のみ）：日8h超で2h残業",
        shift_cells=_pad_month(["9-20"]),
        wage=1100,
        expected_note="raw 11h → 控除60分 → 正味10h。残業=10-8=2h。基本10×1100=11000、残業0.25×2×1100=550。計11550円",
    ))

    # ========== 6. 週次残業 ==========
    cases.append(TestCase(
        name="12_weekly_overtime_6h_x7",
        description="毎日6h × 7日（同一週）で週40h超を発生させる",
        shift_cells=_pad_month(["9-15"] * 7),
        wage=1100,
        expected_note="各日 raw 6h → 控除45分 → 正味5.25h。週合計 5.25 × 7 = 36.75h。40h未満なので残業ゼロ。注：休憩控除後で40h超えるかチェック必要",
    ))

    # ========== 7. 月60h超残業 ==========
    cases.append(TestCase(
        name="13_monthly_overtime_60h_over",
        description="毎日10h × 22日。日次残業 22 × 2 = 44h。月60h以下なので全部x25%。",
        shift_cells=_pad_month(["9-20"] * 22),
        wage=1100,
        expected_note="日次残業計44h（60h以下）。月22日×10h=220h。基本220×1100=242000、残業0.25×44×1100=12100。計254100円",
    ))
    cases.append(TestCase(
        name="14_monthly_overtime_70h",
        description="毎日12h × 22日。日次残業 22 × 4 = 88h（60h超でx50%発生）",
        shift_cells=_pad_month(["9-22"] * 22),
        wage=1100,
        expected_note="raw 13h/日 → 控除60分 → 正味12h。22日で正味264h。残業=22×4=88h、25%は60h、50%は28h。",
    ))

    # ========== 8. 残業+深夜重複 ==========
    cases.append(TestCase(
        name="15_overtime_plus_night",
        description="18-6時の12h勤務（深夜帯多数+残業）",
        shift_cells=_pad_month(["18-6"]),
        wage=1100,
        expected_note="raw 12h → 控除60分 → 正味11h。深夜raw=22-6時の8h、按分後 11 × 8/12 = 7.33h。残業=11-8=3h。基本11×1100、残業0.25×3×1100、深夜0.25×7.33×1100。",
    ))

    # ========== 9. 特殊値 ==========
    cases.append(TestCase(
        name="16_special_values_mixed",
        description="V（希望休）, /（公休）, 空欄が混在",
        shift_cells=_pad_month(["V", "/", "", "9-17"]),
        wage=1100,
        expected_note="勤務日は4日目のみ。raw 8h → 控除60分 → 正味7h。基本7×1100=7700円",
    ))

    # ========== 10. 固定給 ==========
    cases.append(TestCase(
        name="17_fixed_salary",
        description="固定給スタッフ（月額25万円）。出勤日数に関わらず25万",
        shift_cells=_pad_month(["9-17"] * 20),  # 20日勤務
        wage=1100,
        pay_type="fixed",
        fixed_pay=250000,
        expected_note="固定給250000円。出勤日数20日でも月額そのまま。",
    ))
    cases.append(TestCase(
        name="18_fixed_salary_zero_shifts",
        description="固定給スタッフが1日も出勤しない月（仕様では月額そのまま）",
        shift_cells=_pad_month([]),
        wage=1100,
        pay_type="fixed",
        fixed_pay=250000,
        expected_note="固定給250000円（仕様確認済み）",
    ))

    # ========== 11. 短時間勤務 ==========
    cases.append(TestCase(
        name="19_short_3h_no_break",
        description="3h勤務（休憩控除なし）",
        shift_cells=_pad_month(["10-13"]),
        wage=1100,
        expected_note="3h × 1100 = 3300円",
    ))

    # ========== 12. 月末日跨ぎ ==========
    cases.append(TestCase(
        name="20_monthend_overnight",
        description="月末日（5/31）に22-8シフト：翌日分は当月の dailyHours に積む（the reference implementation仕様）",
        shift_cells=_pad_month(["" for _ in range(30)] + ["22-8"]),
        wage=1100,
        expected_note="raw 10h → 控除60分 → 正味9h。深夜按分6.3h。残業1h。基本9900+残業275+深夜1733=11908円",
    ))

    # ========== 13. 月別時給（新機能） ==========
    cases.append(TestCase(
        name="21_wage_change_applied_future_month",
        description="2026-06から時給1100適用の履歴を持つスタッフ。2026-05分は履歴がないので fallback=1000円で計算",
        shift_cells=_pad_month(["9-17"]),
        wage=1000,
        wage_history=[{"from": "2026-06", "wage": 1100}],
        year=2026,
        month_zero_based=4,  # 2026年5月
        expected_note="5月分は時給1000円で計算（6月から1100円適用予定だが当月は無関係）。8h-1h休憩=7h × 1000 = 7000円",
    ))
    cases.append(TestCase(
        name="22_wage_change_applied_target_month",
        description="2026-06から1100適用、対象月も6月：1100円で計算",
        shift_cells=_pad_month(["9-17"]),
        wage=1000,
        wage_history=[{"from": "2026-06", "wage": 1100}],
        year=2026,
        month_zero_based=5,  # 2026年6月
        expected_note="6月分は時給1100円で計算。7h × 1100 = 7700円",
    ))
    cases.append(TestCase(
        name="23_wage_history_multiple_entries",
        description="複数履歴：4月から900、6月から1100。対象月5月は4月の900円で計算",
        shift_cells=_pad_month(["9-17"]),
        wage=1200,
        wage_history=[
            {"from": "2026-04", "wage": 900},
            {"from": "2026-06", "wage": 1100},
        ],
        year=2026,
        month_zero_based=4,
        expected_note="5月分は4月以降の最新エントリ（4月900円）で計算。7h × 900 = 6300円",
    ))

    return cases
