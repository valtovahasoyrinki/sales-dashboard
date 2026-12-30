"""Yksikkötestit rahasummien jäsennykselle (common/syote.py).

Aja: venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.syote import parsi_eur, parsi_maara, parsi_prosentti  # noqa: E402


class ParsiEurTest(unittest.TestCase):
    def test_kelvolliset(self) -> None:
        tapaukset = {
            "12,5": 12.5,
            "12.5": 12.5,
            "1 234,56": 1234.56,
            "1 234,56": 1234.56,
            "1 234,56": 1234.56,
            "1234.56": 1234.56,
            "0,99": 0.99,
            "12": 12.0,
            " 12,50 € ": 12.5,
            "12,50€": 12.5,
            ",5": 0.5,
            "12,": 12.0,
            "0": 0.0,
            "1 000 000": 1000000.0,
            12.5: 12.5,
            12.345: 12.35,
            7: 7.0,
        }
        for syote, odotettu in tapaukset.items():
            with self.subTest(syote=syote):
                self.assertEqual(parsi_eur(syote), odotettu)

    def test_tyhjat(self) -> None:
        for syote in ["", "   ", None, float("nan")]:
            with self.subTest(syote=syote):
                self.assertIsNone(parsi_eur(syote))

    def test_virheelliset(self) -> None:
        for syote in [
            "abc", "12,5x", "1,2,3", "1.234,56", "1,234.56", "-5", "−5",
            "12,345", "1.234", "12 5", "1 23,4", "1e3", "nan", "inf",
            "1000000,01", -1.0,
        ]:
            with self.subTest(syote=syote):
                with self.assertRaises(ValueError):
                    parsi_eur(syote)

    def test_viestit(self) -> None:
        odotetut = {
            "abc": 'Summa: "abc" ei ole kelvollinen luku. Käytä muotoa 12,50 tai 12.50.',
            "-5": "Summa: arvo ei voi olla negatiivinen.",
            "1.234,56": "Summa: käytä vain yhtä desimaalierotinta, esim. 1234,56 tai 1 234,56.",
            "12,345": "Summa: enintään kaksi desimaalia.",
            "1000000,01": "Summa: arvo on liian suuri (enintään 1 000 000 €).",
        }
        for syote, viesti in odotetut.items():
            with self.subTest(syote=syote):
                with self.assertRaises(ValueError) as konteksti:
                    parsi_eur(syote)
                self.assertEqual(str(konteksti.exception), viesti)

    def test_nimi_viestissa(self) -> None:
        with self.assertRaises(ValueError) as konteksti:
            parsi_eur("x", nimi="Kulut")
        self.assertTrue(str(konteksti.exception).startswith("Kulut"))


class ParsiMaaraTest(unittest.TestCase):
    def test_kelvolliset(self) -> None:
        tapaukset = {
            "1": 1, "3": 3, " 12 ": 12, "": 1, "   ": 1, None: 1, 4: 4, 2.0: 2,
            "100000": 100000, 100000: 100000,
        }
        for syote, odotettu in tapaukset.items():
            with self.subTest(syote=syote):
                self.assertEqual(parsi_maara(syote), odotettu)

    def test_nan_on_tyhja(self) -> None:
        self.assertEqual(parsi_maara(float("nan")), 1)

    def test_virheelliset(self) -> None:
        for syote in [
            "1,5", "1.5", "2,5", "0", "-1", "abc", "1e3", "1 000", 0, -2, 1.5, True,
            "100001", "99999999999999999999", 100001, 1e20,
        ]:
            with self.subTest(syote=syote):
                with self.assertRaises(ValueError) as konteksti:
                    parsi_maara(syote)
                self.assertEqual(
                    str(konteksti.exception), "määrä pitää olla kokonaisluku 1–100 000"
                )



class ParsiProsenttiTest(unittest.TestCase):
    def test_kelvolliset(self) -> None:
        for arvo, odotettu in {"30": 30.0, "12,5": 12.5, "12.5": 12.5, " 40 % ": 40.0,
                               "0": 0.0, "100": 100.0}.items():
            with self.subTest(arvo=arvo):
                self.assertEqual(parsi_prosentti(arvo), odotettu)

    def test_tyhja(self) -> None:
        for arvo in [None, "", "  ", "%"]:
            self.assertIsNone(parsi_prosentti(arvo))

    def test_virheelliset(self) -> None:
        for arvo in ["-5", "100,1", "abc", "1,2,3", "12,"]:
            with self.subTest(arvo=arvo):
                with self.assertRaises(ValueError):
                    parsi_prosentti(arvo)


if __name__ == "__main__":
    unittest.main()
