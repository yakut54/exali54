import json
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from services import parser
from services.parser import _normalize_rate, _rate_hint, extract_two_cities
from services.cities_dict import has_known_cities, normalize_city_name


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": json.dumps(self._payload)}}]}


class _FakeClient:
    def __init__(self, payload):
        self._payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *args, **kwargs):
        return _FakeResponse(self._payload)


class RateHintTests(unittest.TestCase):
    def assert_rate(self, text, amount, rate_type="total"):
        hint = _rate_hint(text)
        self.assertIsNotNone(hint)
        raw, kind, _ = hint
        self.assertEqual((raw, kind), (Decimal(str(amount)), rate_type))

    def test_plain_short_rate_is_total_thousands(self):
        self.assert_rate("тайшет айхал 200", 200)
        self.assertEqual(
            _normalize_rate(Decimal("200"), "total", None, None, [], "тайшет айхал 200"),
            Decimal("200000"),
        )

    def test_explicit_units(self):
        self.assert_rate("тайшет айхал 200 тыс", 200)
        self.assert_rate("тайшет айхал 200 р/км", 200, "per_km")
        self.assert_rate("калининград мхч 80 ндс", 80)

    def test_weight_and_date_are_not_rates(self):
        self.assertIsNone(_rate_hint("тайшет айхал 20т"))
        self.assertIsNone(_rate_hint("тайшет айхал 20/82"))
        self.assertIsNone(_rate_hint("тайшет айхал 27.11"))

    def test_city_normalization(self):
        self.assertEqual(normalize_city_name("улан уде"), "Улан-Удэ")
        self.assertEqual(normalize_city_name("мхч"), "Махачкала")
        self.assertTrue(has_known_cities("тайшет вилюйск"))

    def test_requested_route_and_rate_cases(self):
        self.assertEqual(extract_two_cities("вилюйск тында"), ("Вилюйск", "Тында"))
        self.assert_rate("тайшет айхал 200", 200)
        self.assert_rate("урюпинск тойбохой 750 тыс наличным", 750)
        self.assert_rate("калининград мхч 80 ндс", 80)
        self.assertEqual(
            _normalize_rate(Decimal("750"), "total", None, None, [], "урюпинск тойбохой 750 тыс наличным"),
            Decimal("750000"),
        )


class ParserCarrierVatTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _payload() -> dict:
        return {
            "from_city": "Москва",
            "to_city": "Тольятти",
            "weight_t": 20,
            "client_rate_raw": 140,
            "client_rate_type": "total",
            "client_vat": True,
            "carrier_rate_raw": None,
            "carrier_vat": None,
            "target_profit_raw": 20,
            "calc_mode": "margin",
        }

    async def _parse(self, text: str):
        settings_stub = SimpleNamespace(
            DEEPSEEK_API_KEY="test", DEEPSEEK_API_URL="http://test"
        )
        with patch.object(parser, "settings", settings_stub), \
                patch.object(parser.httpx, "AsyncClient", lambda *a, **k: _FakeClient(self._payload())), \
                patch.object(parser, "get_road_distance_km", AsyncMock(return_value=(1000, False))):
            return await parser.parse_order_text(text)

    async def test_carrier_vat_marker_after_target_profit(self):
        cases = (
            ("мск тлт 140 с ндс хочу 20к / с ндс", True),
            ("мск тлт 140 с ндс хочу 20к с ндс", True),
            ("мск тлт 140 с ндс хочу 20к ип", False),
            ("мск тлт 140 с ндс хочу 20к нал", False),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                parsed = await self._parse(text)
                self.assertIsNotNone(parsed)
                self.assertEqual(parsed.client_rate, Decimal("140000"))
                self.assertIsNone(parsed.carrier_rate)
                self.assertIs(parsed.carrier_vat, expected)


if __name__ == "__main__":
    unittest.main()
