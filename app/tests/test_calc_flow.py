import unittest
from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from domain.models import ParsedOrder
from services.calculations import calc_flow


@contextmanager
def calc_mocks(**overrides):
    values = {
        "get_user_state": AsyncMock(return_value=None),
        "is_calc_limit_exceeded": AsyncMock(return_value=None),
        "parse_order_text": AsyncMock(),
        "get_road_distance_km": AsyncMock(return_value=(1000, False)),
        "create_order": AsyncMock(return_value=42),
        "set_user_state": AsyncMock(),
        "clear_user_state": AsyncMock(),
        "log_parse_failure": AsyncMock(),
        "get_order": AsyncMock(return_value=None),
        "complete_order_carrier": AsyncMock(),
    }
    values.update(overrides)
    with patch.multiple(calc_flow, **values):
        yield values


class CalcFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_cities_show_distance_without_state(self):
        parsed = ParsedOrder("Санкт-Петербург", "Москва", None, None, None)
        with calc_mocks(parse_order_text=AsyncMock(return_value=parsed)) as mocks:
            text, _ = await calc_flow.build_calc_reply(1, "спб мск", "osno_22")
        self.assertIn("Расстояние по автодорогам", text)
        self.assertIn("1000 км", text)
        mocks["set_user_state"].assert_not_awaited()

    async def test_one_client_rate_shows_breakdown_and_waits_carrier(self):
        parsed = ParsedOrder("Москва", "Тольятти", Decimal("20"), Decimal("140000"), True)
        with calc_mocks(parse_order_text=AsyncMock(return_value=parsed)) as mocks:
            text, _ = await calc_flow.build_calc_reply(1, "мск тлт 140 с ндс", "osno_22")
        self.assertIn("Без НДС", text)
        self.assertIn("С НДС 22%", text)
        self.assertIn("₽/км", text)
        self.assertIn("Перевозчику без убытка до", text)
        mocks["set_user_state"].assert_awaited_once_with(1, "wait_carrier_rate", order_id=42)

    async def test_cargo_post_without_rates_waits_client_rate(self):
        parsed = ParsedOrder(
            "Омск", "Новосибирск", Decimal("20"), None, None, cargo_name="металл"
        )
        with calc_mocks(parse_order_text=AsyncMock(return_value=parsed)) as mocks:
            text, _ = await calc_flow.build_calc_reply(1, "пост без ставок", "osno_22")
        self.assertIn("Груз: металл", text)
        mocks["set_user_state"].assert_awaited_once_with(1, "wait_client_rate", order_id=42)

    async def test_two_rates_show_full_margin_card(self):
        parsed = ParsedOrder(
            "Москва", "Тольятти", Decimal("20"), Decimal("140000"), True,
            carrier_rate=Decimal("100000"), carrier_vat=False,
        )
        with calc_mocks(parse_order_text=AsyncMock(return_value=parsed)):
            text, _ = await calc_flow.build_calc_reply(1, "мск тлт 140 с ндс / 100 ип", "osno_22")
        self.assertIn("Прибыль", text)
        self.assertIn("Минимальная ставка клиента", text)
        self.assertIn("Ставка клиента: **140 000 ₽** (с НДС · 140.0 ₽/км)", text)
        self.assertIn("Ставка перевозчика: **100 000 ₽** (без НДС · 100.0 ₽/км)", text)

    async def test_two_rates_without_distance_skip_per_km(self):
        parsed = ParsedOrder(
            "Москва", "Тольятти", Decimal("20"), Decimal("140000"), True,
            carrier_rate=Decimal("100000"), carrier_vat=False,
        )
        with calc_mocks(
            parse_order_text=AsyncMock(return_value=parsed),
            get_road_distance_km=AsyncMock(return_value=None),
        ):
            text, _ = await calc_flow.build_calc_reply(1, "мск тлт 140 с ндс / 100 ип", "osno_22")
        self.assertIn("Прибыль", text)
        self.assertNotIn("₽/км", text)

    async def test_target_profit_with_carrier_vat_true_solves_carrier_rate(self):
        parsed = ParsedOrder(
            "Москва", "Тольятти", Decimal("20"), Decimal("140000"), True,
            carrier_vat=True, target_profit=Decimal("20000"),
        )
        with calc_mocks(parse_order_text=AsyncMock(return_value=parsed)):
            text, _ = await calc_flow.build_calc_reply(
                1, "мск тлт 140 с ндс хочу 20к / с ндс", "osno_22"
            )
        self.assertIn("🎯 Подобрано под желаемую прибыль: 20 000 ₽", text)
        self.assertNotIn("⚠️ 🎯", text)
        self.assertIn("Ставка перевозчика: **", text)
        self.assertIn("(с НДС", text)

    async def test_target_profit_returns_full_margin_card(self):
        parsed = ParsedOrder(
            "Москва", "Тольятти", Decimal("20"), Decimal("140000"), True,
            target_profit=Decimal("20000"),
        )
        with calc_mocks(parse_order_text=AsyncMock(return_value=parsed)):
            text, _ = await calc_flow.build_calc_reply(1, "мск тлт 140 с ндс хочу 20к", "osno_22")
        self.assertIn("Подобрано под желаемую прибыль", text)
        self.assertIn("Прибыль", text)

    async def test_recalc_uses_unified_breakeven_wording(self):
        order = {
            "route_from": "Москва", "route_to": "Тольятти",
            "client_rate": Decimal("140000"),
        }
        with calc_mocks(get_order=AsyncMock(return_value=order)) as mocks:
            text = await calc_flow.start_recalc_carrier(1, 42, "osno_22")
        self.assertIn("Перевозчику без убытка до", text)
        self.assertNotIn("Потолок в ноль", text)
        mocks["set_user_state"].assert_awaited_once_with(1, "wait_carrier_rate", order_id=42)


if __name__ == "__main__":
    unittest.main()
