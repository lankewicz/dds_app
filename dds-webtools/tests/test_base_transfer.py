import unittest
from copy import deepcopy
from produtividade.services.base_transfer import plan


class BaseTransferTests(unittest.TestCase):
    def setUp(self):
        self.base = dict(city="Palmas", contract="1")
        self.docs = {f"2024-0{i}": dict(cityBase="Palmas") for i in range(1, 5)}
        self.records = {"2024-01": dict(monthKey="2024-01", values=self.base, status="confirmed")}

    def move(self, day="2024-02-15", choice="old"):
        return plan(self.records, self.docs, self.base, day, "Pinhão", choice, "user")

    def test_old(self):
        changes, cities, active = self.move()
        self.assertTrue(active)
        self.assertNotIn("2024-01", cities)
        self.assertEqual(cities["2024-02"], "Palmas")
        self.assertEqual(cities["2024-03"], "Pinhão")
        r = changes["2024-02"]
        self.assertEqual(r["periods"][0]["untilExclusive"], "2024-02-15")
        self.assertEqual(r["closingValues"]["city"], "Pinhão")
        self.assertEqual(r["values"]["city"], "Palmas")

    def test_new(self):
        for day in ("2024-02-01", "2024-02-15"):
            changes, cities, _ = self.move(day, "new")
            self.assertEqual(cities["2024-02"], "Pinhão")
            self.assertEqual(changes["2024-02"]["values"]["city"], "Pinhão")

    def test_later_transfer(self):
        self.records["2024-03"] = dict(monthKey="2024-03", values=dict(city="Palmas", contract="2"))
        self.records["2024-04"] = dict(monthKey="2024-04", values=dict(city="Curitiba"))
        before = deepcopy(self.records)
        changes, cities, active = self.move()
        self.assertFalse(active)
        self.assertNotIn("2024-04", cities)
        self.assertEqual(changes["2024-03"]["values"], dict(city="Pinhão", contract="2"))
        self.assertEqual(before, self.records)

    def test_two_changes(self):
        self.records.update(self.move()[0])
        updates, _, _ = plan(self.records, self.docs, self.base, "2024-02-20", "Fênix", "old", "user")
        self.assertEqual(updates["2024-02"]["values"]["city"], "Pinhão")
        self.assertEqual(len(updates["2024-02"]["periods"]), 3)

    def test_invalid(self):
        for date, choice in [("2024-02-30","old"), ("2099-01-01","new"), ("2024-02-15","")]:
            with self.assertRaises(ValueError):
                self.move(date, choice)

    def test_initial_city_before_first_import(self):
        city = "Santo Antônio do Sudoeste"
        values = dict(city=city, contract="4600026988")
        records = {"2026-10": dict(monthKey="2026-10", values=values, status="confirmed")}
        docs = {f"2026-0{i}": dict(cityBase=None) for i in (7, 8, 9)}
        docs["2026-10"] = dict(cityBase=city)
        args = records, docs, {}, "2026-06-01"
        self.assertEqual(plan(*args), "")
        updates, cities, active = plan(*args, city, "new", "user")
        self.assertTrue(active)
        self.assertEqual(set(cities), {"2026-06", "2026-07", "2026-08", "2026-09"})
        self.assertEqual(updates["2026-06"]["status"], "pending")
        self.assertNotIn("2026-10", updates)
        self.assertEqual(set(cities.values()), {city})

    def test_initial_midmonth(self):
        updates, cities, _ = plan({}, {}, {}, "2024-06-15", "Palmas", "old", "user")
        self.assertEqual(cities["2024-06"], "Palmas")
        self.assertFalse(updates["2024-06"]["periods"][0]["values"].get("city"))
