import unittest
from decimal import Decimal

from services.calculations.calculator import calculate_margin, rate_breakdown_by_vat


class CalculatorTests(unittest.TestCase):
    def test_rate_breakdown(self):
        result = rate_breakdown_by_vat(Decimal("200000"), False, 2201)
        self.assertEqual(result["with_vat"], Decimal("244000.00"))
        self.assertEqual(result["with_vat_per_km"], Decimal("110.9"))

    def test_agent_margin(self):
        result = calculate_margin(
            "usn_6_agent", Decimal("200000"), Decimal("150000")
        )
        self.assertEqual(result.net_profit, Decimal("47000.00"))
        self.assertEqual(result.stop_price, Decimal("150000.00"))

    def test_invalid_rates_are_rejected(self):
        with self.assertRaises(ValueError):
            calculate_margin("usn_6", Decimal("0"), Decimal("100"))

    def test_all_tax_modes_calculate(self):
        expected = {
            "osno_22": Decimal("10450.82"),
            "usn_5_nds": Decimal("29047.62"),
            "usn_7_nds": Decimal("25700.93"),
            "usn_22_nds": Decimal("4098.36"),
            "usn_6": Decimal("4098.36"),
            "usn_6_agent": Decimal("41524.59"),
            "usn_15": Decimal("11844.26"),
        }
        for mode, profit in expected.items():
            with self.subTest(mode=mode):
                result = calculate_margin(
                    mode,
                    Decimal("200000"),
                    Decimal("150000"),
                    client_vat=True,
                    carrier_vat=False,
                    weight_t=Decimal("20"),
                    deadhead_km=Decimal("40"),
                    route_km=2201,
                )
                self.assertEqual(result.net_profit, profit)
                self.assertEqual(result.platon_hint, Decimal("8723.09"))


if __name__ == "__main__":
    unittest.main()
