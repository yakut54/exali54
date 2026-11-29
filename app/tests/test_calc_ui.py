import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from bot import handlers
from bot.ui.help_screens import HELP_SECTIONS, help_menu_keyboard, help_text
from bot.ui.keyboards import main_menu_keyboard
from bot.ui.screens import screen_text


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
