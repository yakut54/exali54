import unittest
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from bot import handlers
from services import users
from services.calculations.calc_parse import max_carrier_breakeven
from services.calculations.calculator import calculate_margin

MODES = ["osno_22", "usn_5_nds", "usn_7_nds", "usn_22_nds", "usn_6", "usn_6_agent", "usn_15"]
CENT = Decimal("0.05")  # допуск на округление до копеек


class StopPriceTests(unittest.TestCase):
    def test_profit_at_stop_price_is_zero_for_every_mode_and_vat(self):
        carrier = Decimal("150000")
        for mode in MODES:
            for client_vat in (False, True):
                with self.subTest(mode=mode, client_vat=client_vat):
                    first = calculate_margin(mode, Decimal("200000"), carrier, client_vat=client_vat)
                    at_stop = calculate_margin(mode, first.stop_price, carrier, client_vat=client_vat)
                    self.assertLessEqual(abs(at_stop.net_profit), Decimal("1"))

    def test_stop_price_is_the_minimum(self):
        carrier = Decimal("150000")
        for mode in MODES:
            for client_vat in (False, True):
                with self.subTest(mode=mode, client_vat=client_vat):
                    stop = calculate_margin(mode, Decimal("200000"), carrier, client_vat=client_vat).stop_price
                    below = calculate_margin(mode, stop - Decimal("100"), carrier, client_vat=client_vat)
                    self.assertLess(below.net_profit, 0)

    def test_carrier_breakeven_gives_zero_profit(self):
        client = Decimal("200000")
        for mode in ("usn_6", "usn_6_agent", "usn_15", "usn_5_nds", "usn_7_nds", "usn_22_nds"):
            for client_vat in (False, True):
                with self.subTest(mode=mode, client_vat=client_vat):
                    limit, _ = max_carrier_breakeven(mode, client, client_vat)
                    res = calculate_margin(mode, client, limit, client_vat=client_vat)
                    self.assertLessEqual(abs(res.net_profit), Decimal("1"))


class InnLimitTests(unittest.IsolatedAsyncioTestCase):
    def _pool(self, beta_value: str, update_row):
        conn = MagicMock()
        conn.fetchval = AsyncMock(return_value=beta_value)
        conn.fetchrow = AsyncMock(return_value=update_row)
        pool = MagicMock()
        pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
        pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
        return pool

    async def test_paid_mode_blocks_when_trial_exhausted(self):
        with patch.object(users, "get_db_pool", return_value=self._pool("false", None)):
            msg = await users.check_and_inc_inn_limit(42)
        self.assertIsNotNone(msg)
        self.assertIn("🔒", msg)

    async def test_paid_mode_allows_when_trial_or_subscription_ok(self):
        with patch.object(users, "get_db_pool", return_value=self._pool("false", {"user_id": 42})):
            self.assertIsNone(await users.check_and_inc_inn_limit(42))


class CallbackRoutingTests(unittest.TestCase):
    def test_exact_and_prefix_routes(self):
        self.assertIs(handlers._resolve_callback("screen:inn"), handlers._cb_inn_screen)
        self.assertIs(handlers._resolve_callback("tax:usn_6"), handlers._cb_tax_set)
        self.assertIs(handlers._resolve_callback("calc:recalc:5"), handlers._cb_recalc)
        self.assertIs(handlers._resolve_callback("admin:stats"), handlers._cb_admin)

    def test_unknown_payload_is_ignored(self):
        self.assertIsNone(handlers._resolve_callback("nonsense"))


if __name__ == "__main__":
    unittest.main()
