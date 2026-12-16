import asyncio
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from starlette.requests import Request

from produtividade.routes.prod_routes import productivity_home


class ProductivityCityTest(unittest.TestCase):
    def test_monthly_city(self):
        missing = "Sem localização"
        city = "Santo Antônio do Sudoeste"
        rows = [dict(teamKey="E3T23", monthKey=f"2026-{m:02d}", cityBase=c,
                     metrics={"totalUs": m}) for m, c in [(7,None),(8," "),(9,""),(10,city)]]
        rows.append(dict(teamKey="E3ZERO", monthKey="2026-07", metrics={}))
        with patch("produtividade.services.productivity_service.list_productivity_data",return_value=rows), patch("produtividade.routes.prod_routes.get_filters_cache",return_value={}):
            for group, months in [(missing,["2026_07","2026_08","2026_09"]), (city,["2026_10"])]:
                for view in ["",months[0]]:
                    query = urlencode(dict(cidade=group, equipe="E3T23",visao=view))
                    request = Request({"type":"http","headers":[],"query_string":query.encode()})
                    response = asyncio.run(productivity_home(request,ano=2026))
                    self.assertEqual(response.context["data"]["months"], months)
                    self.assertIn('data-team="E3T23"',response.body.decode())
                    self.assertIn(f'value="{group}" selected',response.body.decode())
                    if group == missing:
                        self.assertIn("E3ZERO", response.context["team_keys"])
                    if view:
                        self.assertEqual(response.context["monthly_rows"][0]["city"], group)
        self.assertIsNone(rows[0]["cityBase"])

    def test_official_name(self):
        name = "Santo Antônio do Sudoeste"
        rows = [dict(teamKey="E3T23", monthKey=f"2026-{i}", cityBase=c, metrics={"totalUs": 100})
                for i, c in enumerate([name, "SANTO ANTONIO DO SUDOESTE", " Santo   Antônio do sudoeste "], 10)]
        with patch("produtividade.services.productivity_service.list_productivity_data",return_value=rows), patch("produtividade.routes.prod_routes.get_filters_cache",return_value={}):
            request = Request({"type":"http","headers":[],"query_string":b"cidade=Santo+Antonio+do+Sudoeste&visao=2026_11"})
            ctx = asyncio.run(productivity_home(request,ano=2026)).context
            self.assertEqual(ctx["filters"]["cidades"], [name])
            self.assertEqual(ctx["monthly_rows"][0]["city"], name)
            self.assertEqual(ctx["data"]["teams"][0]["total_sum"], 300)
