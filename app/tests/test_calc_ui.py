import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from bot import handlers
from bot.ui.help_screens import HELP_SECTIONS, help_menu_keyboard, help_text
from bot.ui.keyboards import main_menu_keyboard
from bot.ui.screens import format_calc_card, screen_text
from services.calculations.calculator import CalcResult


def _calc_result() -> CalcResult:
    return CalcResult(
        tax_mode="osno_22",
        client_rate=Decimal("750000"),
        carrier_rate=Decimal("600000"),
        vat_to_pay=Decimal("0"),
        income_tax=Decimal("0"),
        total_taxes=Decimal("0"),
        net_profit=Decimal("150000"),
        margin_pct=Decimal("20"),
        stop_price=Decimal("700000"),
        carrier_with_vat_eq=None,
        platon_hint=None,
        warning=None,
    )


class CalcUiTests(unittest.TestCase):
    def test_main_menu_has_one_calc_button(self):
        first_row = main_menu_keyboard()[0]
        self.assertEqual(first_row, [{
            "type": "callback",
            "text": "🧮 Калькулятор рейса",
            "payload": "screen:calc",
            "intent": "default",
        }])
        payloads = [button["payload"] for row in main_menu_keyboard() for button in row]
        self.assertNotIn("screen:dist", payloads)

    def test_calc_screen_has_three_examples(self):
        text = screen_text("calc")
        self.assertIn("🧮 Калькулятор рейса", text)
        self.assertIn("нск омск 20т 140 с ндс / 100 ип", text)
        self.assertIn("Уссурийск Москва 750 тыс нал", text)
        self.assertIn("спб мск", text)
        self.assertIn("мск тлт 140 с ндс хочу 20к", text)

    def test_help_has_four_sections_and_merged_calc(self):
        self.assertEqual(set(HELP_SECTIONS), {"calc", "inn", "ttn", "tax"})
        self.assertIn("🧮 Калькулятор рейса", help_text("calc"))
        self.assertIn("Уссурийск Москва 750 тыс нал", help_text("calc"))
        payloads = [button["payload"] for row in help_menu_keyboard() for button in row]
        self.assertNotIn("help:distance", payloads)

    def test_margin_card_shows_per_km_when_distance_known(self):
        text = format_calc_card(
            "Москва", "Тольятти", Decimal("20"), _calc_result(),
            False, False, [], distance_km=1000,
        )
        self.assertIn("Ставка клиента: **750 000 ₽** (без НДС · 750.0 ₽/км)", text)
        self.assertIn("Ставка перевозчика: **600 000 ₽** (без НДС · 600.0 ₽/км)", text)

    def test_margin_card_has_no_per_km_without_distance(self):
        text = format_calc_card(
            "Москва", "Тольятти", Decimal("20"), _calc_result(),
            False, False, [], distance_km=None,
        )
        self.assertNotIn("₽/км", text)

    def test_target_profit_note_is_not_prefixed_with_warning(self):
        text = format_calc_card(
            "Москва", "Тольятти", Decimal("20"), _calc_result(),
            True, True, ["🎯 Подобрано под желаемую прибыль: 20 000 ₽"],
            distance_km=1000,
        )
        self.assertIn("\n🎯 Подобрано под желаемую прибыль: 20 000 ₽", text)
        self.assertNotIn("⚠️ 🎯", text)


class HandlerRedirectTests(unittest.IsolatedAsyncioTestCase):
    async def test_old_distance_callback_redirects_to_calc(self):
        client = SimpleNamespace(answer_callback=AsyncMock())
        payload = {"callback": {"callback_id": "cb-1", "payload": "screen:dist"}}
        edit, clear = AsyncMock(), AsyncMock()
        with patch.multiple(
            handlers,
            extract_chat_id=Mock(return_value=10),
            extract_user_id=Mock(return_value=1),
            extract_msg_body=Mock(return_value=(None, None)),
            get_or_create_user=AsyncMock(return_value={"tax_mode": "osno_22"}),
            clear_user_state=clear,
            edit_or_send=edit,
        ):
            await handlers._handle_callback(payload, client)
        self.assertIn("🧮 Калькулятор рейса", edit.await_args.args[3])
        clear.assert_awaited_once_with(1)


if __name__ == "__main__":
    unittest.main()
