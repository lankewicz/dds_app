import unittest
from decimal import Decimal
from types import SimpleNamespace

from produtividade.services.ordens import REQUIRED, preview, render_report


class OrderReportTest(unittest.TestCase):
    def setUp(self):
        self.rows = [
            list(REQUIRED),
            ["43546","11.2026","4600025149","1","Serviço","31.10.2026 23:40:00",1.1,72.6,"RHT9D22",4],
            ["43546","11.2026","4600025149","2","Hora normal","05.11.2026 10:00:00",2,132,"",0],
            ["43546","","","","Z: PEDÁGIO","",0.1,6.6,"",0],
            ["","","","","","",3.2,211.2,"",4],
        ]

    def read(self):
        def history(month):
            self.assertEqual(month, '2026-10')
            return [dict(plate="RHT9D22",teamKey="E3K61")]
        return preview(SimpleNamespace(values=self.rows), history, lambda x:x)

    def test_preview(self):
        d = self.read()
        self.assertFalse(d["canImport"])
        self.assertEqual(d["totals"]["amount"],Decimal("211.2"))
        self.assertEqual((d["orders"], d["missing"],d["external"]), (2,1,1))
        self.assertEqual(d["groups"][0]["reference"], "E3K61")
        self.assertIn("Sem placa", render_report(d))

    def test_duplicate(self):
        self.rows[2][3]="1"
        with self.assertRaisesRegex(ValueError,"repetida"):
            self.read()

    def test_period(self):
        self.rows[2][1]="10.2026"
        with self.assertRaisesRegex(ValueError,"único"):
            self.read()

    def test_total(self):
        self.rows[-1][6]=9
        with self.assertRaisesRegex(ValueError,"rodapé"):
            self.read()
