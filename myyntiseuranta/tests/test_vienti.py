"""Yksikkötestit CSV-viennille (common/vienti.py) ja Myynnit-sivun suodatukselle.

Aja: venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from common.mittarit import suodata_myynnit  # noqa: E402
from common.vienti import vie_csv  # noqa: E402


class VieCsvTest(unittest.TestCase):
    def test_muoto(self) -> None:
        df = pd.DataFrame([
            {"pvm": "2026-09-01", "kanava_nimi": "Jälleenmyynti", "tuote": "Keraaminen muki; iso",
             "kategoria": None, "alv": "25,5 %", "maara": 2, "summa": 12.5,
             "lahde_nimi": "Käsin", "jalleenmyyja": "Kauppa Ä", "tapahtuma": float("nan")},
            {"pvm": "2026-09-02", "kanava_nimi": "Messut", "tuote": "Kortti",
             "kategoria": "Postikortit", "alv": "13,5 %", "maara": 1, "summa": 1234.0,
             "lahde_nimi": "Excel", "jalleenmyyja": None, "tapahtuma": "Messu A"},
        ])
        data = vie_csv(df)
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))  # UTF-8 BOM
        rivit = data.decode("utf-8-sig").split("\r\n")
        self.assertEqual(
            rivit[0],
            "Päivämäärä;Kanava;Tuote;Kategoria;ALV;Kpl;Summa;Lähde;Jälleenmyyjä;Tapahtuma",
        )
        self.assertEqual(
            rivit[1],
            '1.9.2026;Jälleenmyynti;"Keraaminen muki; iso";;25,5 %;2;12,50;Käsin;Kauppa Ä;',
        )
        self.assertEqual(rivit[2], "2.9.2026;Messut;Kortti;Postikortit;13,5 %;1;1234,00;Excel;;Messu A")
        self.assertEqual(len([r for r in rivit if r]), 3)

    def test_kaavainjektio_estetaan(self) -> None:
        df = pd.DataFrame([
            {"pvm": "2026-09-01", "kanava_nimi": "Ateljee", "tuote": "=HYPERLINK(\"x\")",
             "kategoria": "+SUM(A1)", "alv": "—", "maara": 1, "summa": 5.0,
             "lahde_nimi": "Käsin", "jalleenmyyja": "@kauppa", "tapahtuma": "-messu"},
        ])
        rivi = vie_csv(df).decode("utf-8-sig").split("\r\n")[1]
        self.assertEqual(
            rivi,
            "1.9.2026;Ateljee;\"'=HYPERLINK(\"\"x\"\")\";'+SUM(A1);—;1;5,00;Käsin;'@kauppa;'-messu",
        )

    def test_tyhja(self) -> None:
        rivit = vie_csv(pd.DataFrame()).decode("utf-8-sig").split("\r\n")
        self.assertEqual(len([r for r in rivit if r]), 1)


class SuodataMyynnitTest(unittest.TestCase):
    DF = pd.DataFrame([
        {"tuote": "Keraaminen MUKI", "kategoria": "Keramiikka", "alv_kanta": "lahjatavara"},
        {"tuote": "Juliste", "kategoria": "Julisteet", "alv_kanta": "taide"},
        {"tuote": None, "kategoria": "Lahjakortit", "alv_kanta": None},
        {"tuote": "Vanha", "kategoria": None, "alv_kanta": "24"},
    ])

    def test_alv(self) -> None:
        self.assertEqual(len(suodata_myynnit(self.DF, ["taide", "lahjatavara", None])), 4)
        self.assertEqual(suodata_myynnit(self.DF, ["taide"])["tuote"].tolist(), ["Juliste"])
        # "Ei määritelty" kattaa NULLin ja tunnistamattoman arvon
        self.assertEqual(len(suodata_myynnit(self.DF, [None])), 2)

    def test_haku(self) -> None:
        kaikki = ["taide", "lahjatavara", None]
        self.assertEqual(suodata_myynnit(self.DF, kaikki, "muki")["tuote"].tolist(), ["Keraaminen MUKI"])
        self.assertEqual(len(suodata_myynnit(self.DF, kaikki, " lahjakort ")), 1)
        self.assertEqual(len(suodata_myynnit(self.DF, kaikki, "a.*")), 0)  # ei regexiä
        self.assertEqual(len(suodata_myynnit(self.DF, kaikki, "")), 4)


if __name__ == "__main__":
    unittest.main()
