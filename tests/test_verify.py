"""Unit tests for pipeline/verify.py: every number in an English summary must trace back to the Korean original."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from verify import check, ko_dates, ko_numbers, unitless  # noqa: E402

# Shortened from a real DART filing format (supply contract)
KO = """단일판매ㆍ공급계약체결
1. 계약금액(원) 170,800,000,000
2. 최근 매출액(원) 2,000,000,000,000
3. 매출액 대비(%) 8.54
4. 계약기간 시작일 2026-12-14 종료일 2030-12-30
5. 계약상대방 대한민국 해군"""


def tr(summary: str, headline: str = "") -> dict:
    return {"headline": headline, "summary": summary, "full": []}


class KoreanNumberParsing(unittest.TestCase):
    def test_korean_large_units(self):
        nums = ko_numbers("투자금액 1조 2,345억원, 차입 5,000억원")
        self.assertIn(1.2345e12, nums)
        self.assertIn(5e11, nums)

    def test_korean_dates(self):
        ds = ko_dates("이사회결의일 2026년 12월 14일, 기준일 '26.12.31")
        self.assertIn("2026-12-14", ds)
        self.assertIn("2026-12-31", ds)


class TranslationCheck(unittest.TestCase):
    def test_correct_summary_passes(self):
        s = "Contract worth ₩170.8 billion, 8.54% of revenue, running from 2026-12-14 to 2030-12-30."
        self.assertEqual(check(tr(s), KO), [])

    def test_rounding_within_display_precision_passes(self):
        self.assertEqual(check(tr("A ₩171 billion navy contract."), KO), [])

    def test_wrong_amount_is_flagged(self):
        self.assertEqual(check(tr("A ₩178.0 billion navy contract."), KO), ["amount ₩178.0 billion"])

    def test_wrong_percent_is_flagged(self):
        self.assertEqual(check(tr("Equal to 8.45% of revenue."), KO), ["percent 8.45%"])

    def test_wrong_date_is_flagged(self):
        self.assertEqual(check(tr("Runs until 2031-12-30."), KO), ["date 2031-12-30"])

    def test_company_denial_must_survive_translation(self):
        title = "조회공시요구(풍문또는보도)에대한답변(부인)"
        self.assertEqual(check(tr("The company commented on a press report."), "", title), ["stance 부인"])
        self.assertEqual(check(tr("The company denied the press report."), "", title), [])


class StyleCheck(unittest.TestCase):
    def test_money_without_unit_is_flagged(self):
        self.assertEqual(unitless(["Revenue: 1,234,567"]), ["unit 1,234,567"])

    def test_money_with_currency_passes(self):
        self.assertEqual(unitless(["Revenue: ₩1,234,567"]), [])


if __name__ == "__main__":
    unittest.main()
