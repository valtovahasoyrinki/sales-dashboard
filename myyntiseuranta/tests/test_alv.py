"""Yksikkötestit ALV-kannan tunnistukselle ja arviolaskennalle (common/alv.py).

Aja: venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.alv import (  # noqa: E402
    ALV_KANNAT,
    alv_osuus,
    ehdota_alv_kanta,
    normalisoi_alv_kanta,
    paattele_alv_kanta,
)


class EhdotaAlvKantaTest(unittest.TestCase):
    def test_kanavan_oletus_ja_fallback(self) -> None:
        tapaukset = {
            "taide_verkkokauppa": "taide",
            "lahjatavara_verkkokauppa": "lahjatavara",
            "messut": "taide",
            "ateljee": "taide",
            "jalleenmyynti": "taide",
            "tuntematon": "taide",
            None: "taide",
        }
        for kanava, odotettu in tapaukset.items():
            with self.subTest(kanava=kanava):
                self.assertEqual(ehdota_alv_kanta(kanava), odotettu)
                self.assertIn(ehdota_alv_kanta(kanava), ALV_KANNAT)


class NormalisoiAlvKantaTest(unittest.TestCase):
    def test_tunnistetut_muodot(self) -> None:
        tapaukset = {
            "taide": "taide",
            " Taide ": "taide",
            "TAIDE": "taide",
            "Taide (13,5 %)": "taide",
            "taide (13,5 %)": "taide",
            "13,5": "taide",
            "13.5": "taide",
            "13,5 %": "taide",
            "13.5%": "taide",
            13.5: "taide",
            "lahjatavara": "lahjatavara",
            "Lahjatavara (25,5 %)": "lahjatavara",
            "25,5": "lahjatavara",
            "25.5%": "lahjatavara",
            " 25,5 % ": "lahjatavara",
        }
        for arvo, odotettu in tapaukset.items():
            with self.subTest(arvo=arvo):
                self.assertEqual(normalisoi_alv_kanta(arvo), odotettu)

    def test_tuntemattomat_none(self) -> None:
        for arvo in [None, "", "  ", "24", "14", "10 %", "ruoka", float("nan"), True, 0]:
            with self.subTest(arvo=arvo):
                self.assertIsNone(normalisoi_alv_kanta(arvo))

    def test_nayttonimet_kaikki_tunnistetaan(self) -> None:
        for koodi, nimi in ALV_KANNAT.items():
            self.assertEqual(normalisoi_alv_kanta(nimi), koodi)


class PaatteleAlvKantaTest(unittest.TestCase):
    def test_vihje_voittaa_kategorian(self) -> None:
        self.assertEqual(
            paattele_alv_kanta("ateljee", "Keramiikka", vihje="13,5"), "taide"
        )

    def test_tunnistamaton_vihje_ohitetaan(self) -> None:
        self.assertEqual(
            paattele_alv_kanta("ateljee", "Keramiikka", vihje="ei tietoa"), "lahjatavara"
        )
        self.assertEqual(
            paattele_alv_kanta("ateljee", "Julisteet", vihje=float("nan")), "taide"
        )

    def test_kategoriat(self) -> None:
        for kategoria in ["Alkuperäistaide", "Canvastaulut", "Julisteet", "Postikortit"]:
            self.assertEqual(paattele_alv_kanta("messut", kategoria), "taide")
        for kategoria in ["Keramiikka", "Korut", "Kodintekstiilit", "Sisustustuotteet"]:
            self.assertEqual(paattele_alv_kanta("messut", kategoria), "lahjatavara")

    def test_lahjakortti_none_ilman_kanavan_oletusta(self) -> None:
        self.assertIsNone(paattele_alv_kanta("lahjatavara_verkkokauppa", "Lahjakortit"))

    def test_kanavan_oletus(self) -> None:
        self.assertEqual(paattele_alv_kanta("taide_verkkokauppa", None), "taide")
        self.assertEqual(
            paattele_alv_kanta("lahjatavara_verkkokauppa", "Tuntematon"), "lahjatavara"
        )
        self.assertEqual(paattele_alv_kanta("taide_verkkokauppa", float("nan")), "taide")

    def test_ei_mitaan_tietoa(self) -> None:
        self.assertIsNone(paattele_alv_kanta("ateljee", None))
        self.assertIsNone(paattele_alv_kanta("messut", "Tuntematon"))
        self.assertIsNone(paattele_alv_kanta(None, None))


class AlvOsuusTest(unittest.TestCase):
    def test_esimerkit(self) -> None:
        self.assertEqual(alv_osuus(100, "taide"), 11.89)
        self.assertEqual(alv_osuus(100, "lahjatavara"), 20.32)
        self.assertEqual(alv_osuus(0, "taide"), 0.0)

    def test_pyoristys_puolet_ylos(self) -> None:
        # 125,50 × 25,5 / 125,5 = 25,50 tarkalleen; 12,55 × 25,5/125,5 = 2,55
        self.assertEqual(alv_osuus(125.5, "lahjatavara"), 25.5)
        self.assertEqual(alv_osuus(12.55, "lahjatavara"), 2.55)
        # 113,5 × 13,5 / 113,5 = 13,5
        self.assertEqual(alv_osuus(113.5, "taide"), 13.5)

    def test_tuntematon_kanta(self) -> None:
        self.assertIsNone(alv_osuus(100, None))
        self.assertIsNone(alv_osuus(100, "ruoka"))


if __name__ == "__main__":
    unittest.main()
