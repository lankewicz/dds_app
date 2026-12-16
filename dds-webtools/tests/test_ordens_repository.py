"""Teste de integração opcional no Neon de desenvolvimento. Sempre desfaz o lote."""
from contextlib import nullcontext
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import os
import unittest

from produtividade.services import ordens_repository as repo


class TestPrioridade(unittest.TestCase):
    def test_compare(self):
        rows = [dict(competencia=date(2026,11,1), contrato="10", placa=plate, us=Decimal("123.25"))
                for plate in ("ABC1234", "XYZ1234", None)]
        docs = [dict(monthKey=m, contract=c, plate="ABC1234", metrics=dict(totalUs=u))
                for m,c,u in [("2026-11","10",135),("2026-11","20",300),("2026-10","10",99)]]
        repo.compare(rows, docs, lambda p:p)
        self.assertEqual(rows[0]["diferenca"],Decimal("11.75"))
        self.assertEqual(rows[0]["definitiva"],135)
        self.assertNotIn("definitiva",rows[1])
        self.assertNotIn("definitiva",rows[2])

    def test_requires_actor(self):
        with self.assertRaises(ValueError):
            repo.process({}, [], "hash", True, None)


@unittest.skipUnless(os.getenv("DDS_ORDENS_TEST_FILE") and repo.configured(), "Requer planilha de teste e Neon dev")
class TestOrdensDev(unittest.TestCase):
    def test_import(self):
        from produtividade.services import producao_import_service as svc
        from produtividade.routes.prod_routes import saved_orders
        from starlette.requests import Request
        file = Path(os.environ["DDS_ORDENS_TEST_FILE"])
        contents = file.read_bytes()
        request = Request({"type":"http","headers":[],"query_string":b""})
        with repo.connection() as db:
            with db.transaction(force_rollback=True):
                self.assertEqual(db.execute("SELECT current_setting('neon.branch_id')").fetchone()[0],
                                 "br-still-cell-bdnjm5pd")
                with patch.object(repo,"connection",return_value=nullcontext(db)), patch.object(svc,"db") as store:
                    store.collection.return_value.where.return_value.select.return_value.stream.return_value=[]
                    def run(commit):
                        return svc.analyze_import_file(file_name=file.name,file_bytes=contents,
                                                       actor="teste",commit=commit)
                    before=run(False)
                    self.assertEqual(before["orders"],4500)
                    self.assertEqual(before["totals"]["us"],Decimal("23257.0504"))
                    first=run(True)
                    self.assertEqual(first["check"],before["check"])
                    again=run(True)
                    self.assertEqual(again["check"]["new"],0)
                    self.assertEqual(again["check"]["repeated"],4500)
                    self.assertEqual(again["check"]["newAdjustments"],0)
                    self.assertFalse(run(False)["canImport"])
                    rows=repo.registered(2026,"4600025149")
                    self.assertEqual(sum(r["ordens"] for r in rows),4500)
                    self.assertIn("RHT9D22",saved_orders(request,2026).body.decode())
                    number=db.execute("SELECT numero_os FROM producao.ordens LIMIT 1").fetchone()[0]
                    self.assertIn(number,saved_orders(request,2026,os_numero=number).body.decode())
                    db.execute("UPDATE producao.ordens SET km=km+1 WHERE numero_os=%s",(number,))
                    self.assertIn(number,run(False)["check"]["conflicts"])
                    with self.assertRaisesRegex(ValueError,"divergentes"):
                        run(True)
