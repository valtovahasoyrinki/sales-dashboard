"""Yksikkötestit myyntimittareille (common/mittarit.py).

Aja: venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from common.mittarit import (  # noqa: E402
    PVM_MAX,
    PVM_MIN,
    TUOTE_PUUTTUU,
    alv_erittely,
    alv_jaksot,
    jalleenmyyjien_vuosi,
    muotoile_tulos,
    ensimmainen_pvm,
    kelpo_rivit,
    myyntivuodet,
    noin_eur,
    rajaa_rivit,
    rivien_summa,
    viimeisimmat_myynnit,
    vuoden_kuukaudet,
    vuoden_rivit,
    vuoden_tapahtumat,
    vuoden_tunnusluvut,
    vuosivertailu,
    top_tuotteet,
    muotoile_muutos,
    oletus_tilityskuukausi,
    ryhmittele_konfliktit,
    tapahtuma_tulos,
    vertailu_kattava,
    jakso_kuukausina,
    jalleenmyyja_kortti,
    jalleenmyyjakortit,
    kuukausi_lisaa,
    kuukausisummat,
    muutos_prosentti,
)


def _r(pvm: str, summa: float, alv: str | None = "taide", maara: int = 1, jm: int | None = 1) -> dict:
    return {"pvm": pvm, "summa": summa, "alv_kanta": alv, "maara": maara, "jalleenmyyja_id": jm}


class KuukausiLisaaTest(unittest.TestCase):
    def test_perus(self) -> None:
        self.assertEqual(kuukausi_lisaa(date(2026, 9, 28), 0), date(2026, 9, 1))
        self.assertEqual(kuukausi_lisaa(date(2026, 9, 28), 1), date(2026, 10, 1))
        self.assertEqual(kuukausi_lisaa(date(2026, 9, 28), -1), date(2026, 8, 1))

    def test_vuodenvaihde(self) -> None:
        self.assertEqual(kuukausi_lisaa(date(2026, 12, 31), 1), date(2027, 1, 1))
        self.assertEqual(kuukausi_lisaa(date(2026, 1, 15), -1), date(2025, 12, 1))
        self.assertEqual(kuukausi_lisaa(date(2026, 1, 1), -12), date(2025, 1, 1))
        self.assertEqual(kuukausi_lisaa(date(2026, 1, 1), -13), date(2024, 12, 1))
        self.assertEqual(kuukausi_lisaa(date(2026, 3, 31), -25), date(2024, 2, 1))

    def test_karkausvuosi(self) -> None:
        self.assertEqual(kuukausi_lisaa(date(2024, 2, 29), 12), date(2025, 2, 1))


class JaksoKuukausinaTest(unittest.TestCase):
    T = date(2026, 9, 28)

    def test_edellinen_kuukausi(self) -> None:
        self.assertEqual(
            jakso_kuukausina("Edellinen kuukausi", self.T),
            (date(2026, 8, 1), date(2026, 8, 31), date(2026, 7, 1), date(2026, 7, 31)),
        )

    def test_edellinen_kuukausi_tammikuussa(self) -> None:
        self.assertEqual(
            jakso_kuukausina("Edellinen kuukausi", date(2026, 1, 5)),
            (date(2025, 12, 1), date(2025, 12, 31), date(2025, 11, 1), date(2025, 11, 30)),
        )

    def test_edellinen_kuukausi_maaliskuussa_karkausvuonna(self) -> None:
        self.assertEqual(
            jakso_kuukausina("Edellinen kuukausi", date(2024, 3, 1)),
            (date(2024, 2, 1), date(2024, 2, 29), date(2024, 1, 1), date(2024, 1, 31)),
        )

    def test_3_kk(self) -> None:
        self.assertEqual(
            jakso_kuukausina("3 kk", self.T),
            (date(2026, 6, 1), date(2026, 8, 31), date(2026, 3, 1), date(2026, 5, 31)),
        )

    def test_12_kk_ja_oletus(self) -> None:
        odotettu = (date(2025, 9, 1), date(2026, 8, 31), date(2024, 9, 1), date(2025, 8, 31))
        self.assertEqual(jakso_kuukausina("12 kk", self.T), odotettu)
        self.assertEqual(jakso_kuukausina("tuntematon", self.T), odotettu)

    def test_12_kk_tammikuussa(self) -> None:
        self.assertEqual(
            jakso_kuukausina("12 kk", date(2027, 1, 1)),
            (date(2026, 1, 1), date(2026, 12, 31), date(2025, 1, 1), date(2025, 12, 31)),
        )

    def test_tama_vuosi(self) -> None:
        self.assertEqual(
            jakso_kuukausina("Tämä vuosi", self.T),
            (date(2026, 1, 1), date(2026, 9, 30), date(2025, 1, 1), date(2025, 9, 30)),
        )

    def test_tama_vuosi_helmikuu_karkausvuosi(self) -> None:
        self.assertEqual(
            jakso_kuukausina("Tämä vuosi", date(2024, 2, 29)),
            (date(2024, 1, 1), date(2024, 2, 29), date(2023, 1, 1), date(2023, 2, 28)),
        )
        self.assertEqual(
            jakso_kuukausina("Tämä vuosi", date(2025, 2, 10))[3], date(2024, 2, 29)
        )

    def test_tama_vuosi_joulukuussa(self) -> None:
        self.assertEqual(
            jakso_kuukausina("Tämä vuosi", date(2026, 12, 31)),
            (date(2026, 1, 1), date(2026, 12, 31), date(2025, 1, 1), date(2025, 12, 31)),
        )

    def test_kaikki(self) -> None:
        self.assertEqual(
            jakso_kuukausina("Kaikki", self.T), (PVM_MIN, date(2026, 9, 30), None, None)
        )


class MuutosProsenttiTest(unittest.TestCase):
    def test_arvot(self) -> None:
        self.assertAlmostEqual(muutos_prosentti(150, 100), 50.0)
        self.assertAlmostEqual(muutos_prosentti(50, 100), -50.0)
        self.assertAlmostEqual(muutos_prosentti(0, 100), -100.0)

    def test_ei_vertailupohjaa(self) -> None:
        self.assertIsNone(muutos_prosentti(100, None))
        self.assertIsNone(muutos_prosentti(100, 0))
        self.assertIsNone(muutos_prosentti(100, -5))


class KuukausisummatTest(unittest.TestCase):
    def test_nollatayttö_ja_jarjestys(self) -> None:
        rivit = [
            _r("2026-08-31", 10.10),
            _r("2026-08-01", 0.20),
            _r("2026-06-15 12:00:00", 5),
            _r("2025-09-30", 1),  # 12 kk ikkunan ulkopuolella (ikkuna 10/2025–9/2026)
            _r("roskaa", 99),
            _r(None, 99),
        ]
        summat = kuukausisummat(rivit, date(2026, 9, 15))
        self.assertEqual(len(summat), 12)
        self.assertEqual(summat[-1], 0.0)  # syyskuu
        self.assertEqual(summat[-2], 10.30)  # elokuu, senttitarkka
        self.assertEqual(summat[-4], 5.0)  # kesäkuu
        self.assertEqual(sum(summat), 15.30)

    def test_vuodenvaihde(self) -> None:
        summat = kuukausisummat([_r("2025-12-31", 3), _r("2026-01-01", 4)], date(2026, 1, 1), n=2)
        self.assertEqual(summat, [3.0, 4.0])

    def test_tyhja(self) -> None:
        self.assertEqual(kuukausisummat([], date(2026, 1, 1), n=3), [0.0, 0.0, 0.0])


class JalleenmyyjaKorttiTest(unittest.TestCase):
    JM = {"id": 1, "nimi": "Kauppa A", "sijainti": "Turku"}
    T = date(2026, 9, 28)

    def kortti(self, rivit: list[dict], valinta: str = "12 kk") -> dict:
        return jalleenmyyja_kortti(self.JM, rivit, *jakso_kuukausina(valinta, self.T))

    def test_summat_ja_alv(self) -> None:
        rivit = [
            _r("2026-08-31", 100.10, "taide", maara=2),
            _r("2026-07-31", 50.20, "lahjatavara", maara=3),
            _r("2026-07-31", 9.70, None),
            _r("2026-07-31", 0.10, "tuntematon"),
            _r("2025-08-31", 80.00, "taide"),  # vertailujaksolla
            _r("2024-09-30", 0.0, "taide"),  # tilitys jo vertailujakson alusta
            _r("2026-09-30", 999.0, "taide"),  # kuluva kuu: ei 12 kk jaksolla
            _r("xx", 5.0),
        ]
        k = self.kortti(rivit)
        self.assertEqual(k["summa"], 160.10)
        self.assertEqual(k["rivit"], 4)
        self.assertEqual(k["kpl"], 7)
        self.assertAlmostEqual(k["eur_per_kpl"], 160.10 / 7)
        self.assertEqual(k["vertailu_summa"], 80.0)
        self.assertAlmostEqual(k["muutos_pct"], (160.10 - 80) / 80 * 100)
        self.assertEqual(k["alv"], {"taide": 100.10, "lahjatavara": 50.20, None: 9.80})
        self.assertEqual(round(sum(k["alv"].values()), 2), k["summa"])
        self.assertEqual(len(k["sparkline"]), 12)
        self.assertEqual(k["sparkline"][-1], 100.10)  # elokuu = jakson viimeinen kk
        self.assertEqual(k["viimeisin_kk"], (2026, 9))

    def test_ei_riveja(self) -> None:
        k = self.kortti([])
        self.assertEqual(k["summa"], 0.0)
        self.assertEqual(k["kpl"], 0)
        self.assertIsNone(k["eur_per_kpl"])
        self.assertIsNone(k["muutos_pct"])
        self.assertIsNone(k["viimeisin_kk"])
        self.assertEqual(k["sparkline"], [0.0] * 12)

    def test_ensimmainen_tilitys_vertailujakson_jalkeen_ei_muutosta(self) -> None:
        # Vertailujakso alkaa 1.9.2024, ensimmäinen tilitys 10/2024 -> ohut pohja
        k = self.kortti([_r("2024-10-31", 10), _r("2026-08-31", 100)])
        self.assertEqual(k["vertailu_summa"], 10.0)
        self.assertIsNone(k["muutos_pct"])
        # Ensimmäinen tilitys vertailujakson ensimmäisessä kuussa -> vertailu kelpaa
        k = self.kortti([_r("2024-09-30", 10), _r("2026-08-31", 100)])
        self.assertAlmostEqual(k["muutos_pct"], 900.0)

    def test_vertailusumma_nolla_ei_muutosta(self) -> None:
        k = self.kortti([_r("2026-08-31", 10)])
        self.assertEqual(k["vertailu_summa"], 0.0)
        self.assertIsNone(k["muutos_pct"])

    def test_kaikki_ei_vertailua(self) -> None:
        k = self.kortti([_r("2020-01-31", 10), _r("2026-09-30", 5)], "Kaikki")
        self.assertEqual(k["summa"], 15.0)
        self.assertIsNone(k["vertailu_summa"])
        self.assertIsNone(k["muutos_pct"])

class JalleenmyyjakortitTest(unittest.TestCase):
    def test_ryhmittely_ja_jarjestys(self) -> None:
        jalleenmyyjat = [
            {"id": 1, "nimi": "b-kauppa", "sijainti": None},
            {"id": 2, "nimi": "A-kauppa", "sijainti": None},
            {"id": 3, "nimi": "Iso", "sijainti": None},
        ]
        rivit = [
            _r("2026-08-31", 100, jm=3),
            _r("2026-08-31", 10, jm=1),
            _r("2026-08-31", 10, jm=2),
            _r("2026-08-31", 500, jm=None),  # ei jälleenmyyjää -> ohitetaan
        ]
        t = date(2026, 9, 28)
        kortit = jalleenmyyjakortit(jalleenmyyjat, rivit, *jakso_kuukausina("12 kk", t))
        self.assertEqual([k["nimi"] for k in kortit], ["Iso", "A-kauppa", "b-kauppa"])
        self.assertEqual([k["summa"] for k in kortit], [100.0, 10.0, 10.0])


def _df(rivit: list[tuple]) -> pd.DataFrame:
    """(pvm, summa, alv_kanta[, tuote, maara]) -> DataFrame."""
    return pd.DataFrame(
        [
            {
                "pvm": r[0],
                "summa": r[1],
                "alv_kanta": r[2],
                "tuote": r[3] if len(r) > 3 else "Tuote",
                "maara": r[4] if len(r) > 4 else 1,
            }
            for r in rivit
        ]
    )


class AlvErittelyTest(unittest.TestCase):
    def test_erittely(self) -> None:
        df = _df([("2026-09-01", 100, "taide"), ("2026-09-01", 100, "lahjatavara"),
                  ("2026-09-01", 50, None), ("2026-09-01", 0.5, "Taide (13,5 %)")])
        erittely = alv_erittely(df)
        self.assertEqual([e["kanta"] for e in erittely], ["taide", "lahjatavara", None])
        taide, lahja, muu = erittely
        self.assertEqual(taide["summa"], 100.5)
        self.assertEqual(taide["rivit"], 2)
        self.assertEqual(taide["nimi"], "Taide 13,5 %")
        self.assertEqual(lahja["vero_arvio"], 20.32)
        self.assertEqual(lahja["veroton_arvio"], 79.68)
        self.assertIsNone(muu["vero_arvio"])
        self.assertIsNone(muu["veroton_arvio"])
        self.assertAlmostEqual(sum(e["osuus_pct"] for e in erittely), 100.0)
        self.assertEqual(round(sum(e["summa"] for e in erittely), 2), 250.5)
        for e in (taide, lahja):
            self.assertAlmostEqual(e["vero_arvio"] + e["veroton_arvio"], e["summa"], places=2)

    def test_ei_maariteltya_vain_jos_ei_nolla(self) -> None:
        erittely = alv_erittely(_df([("2026-09-01", 10, "taide")]))
        self.assertEqual([e["kanta"] for e in erittely], ["taide", "lahjatavara"])
        self.assertEqual(erittely[1]["summa"], 0.0)
        self.assertEqual(erittely[1]["osuus_pct"], 0.0)

    def test_hyvitys_ilman_kantaa_mukana(self) -> None:
        erittely = alv_erittely(_df([("2026-09-01", 100, "taide"), ("2026-09-02", -20, None)]))
        self.assertEqual([e["summa"] for e in erittely], [100.0, 0.0, -20.0])

    def test_tyhja(self) -> None:
        erittely = alv_erittely(pd.DataFrame())
        self.assertEqual([e["summa"] for e in erittely], [0.0, 0.0])
        self.assertEqual([e["osuus_pct"] for e in erittely], [0.0, 0.0])

    def test_kaikki_maarittelemattomia(self) -> None:
        erittely = alv_erittely(_df([("2026-09-01", 10, None)]))
        self.assertEqual(erittely[2]["osuus_pct"], 100.0)


class VertailuKattavaTest(unittest.TestCase):
    def test_rajat(self) -> None:
        v_alku = date(2026, 6, 1)
        self.assertFalse(vertailu_kattava(None, v_alku))
        self.assertTrue(vertailu_kattava(date(2026, 6, 1), v_alku))
        self.assertTrue(vertailu_kattava(date(2025, 1, 1), v_alku))
        self.assertFalse(vertailu_kattava(date(2026, 6, 2), v_alku))


class MuotoileMuutosTest(unittest.TestCase):
    def test_rajat(self) -> None:
        self.assertEqual(muotoile_muutos(999), "+999,0 %")
        self.assertEqual(muotoile_muutos(999.1), "yli +999 %")
        self.assertEqual(muotoile_muutos(-1000), "yli −999 %")
        self.assertEqual(muotoile_muutos(15484), "yli +999 %")
        self.assertEqual(muotoile_muutos(-12.34), "−12,3 %")


class TopTuotteetTest(unittest.TestCase):
    DF = _df([
        ("2026-09-01", 480, None, "Taulu", 1),
        ("2026-09-01", 9, None, "Kortti", 6),
        ("2026-09-02", 9, None, "Kortti", 4),
        ("2026-09-02", 20, None, None, 2),
        ("2026-09-02", 5, None, "  ", 1),
        ("2026-09-02", 30, None, "Muki", 2),
    ])

    def test_eurot(self) -> None:
        tulos = top_tuotteet(self.DF, 5, "summa")
        self.assertEqual(tulos["tuote"].tolist(), ["Taulu", "Muki", TUOTE_PUUTTUU, "Kortti"])
        self.assertEqual(tulos["arvo"].tolist(), [480, 30, 25, 18])

    def test_kappaleet_ja_n(self) -> None:
        tulos = top_tuotteet(self.DF, 2, "maara")
        self.assertEqual(tulos["tuote"].tolist(), ["Kortti", TUOTE_PUUTTUU])
        self.assertEqual(tulos["arvo"].tolist(), [10, 3])

    def test_tyhja(self) -> None:
        self.assertTrue(top_tuotteet(pd.DataFrame(), 5).empty)

    def test_puuttuva_maara_on_yksi(self) -> None:
        df = pd.DataFrame({"tuote": ["A", "A", "B"], "summa": [1.0, None, 2.0],
                           "maara": [None, "x", 3]})
        kpl = top_tuotteet(df, 5, "maara")
        self.assertEqual(dict(zip(kpl["tuote"], kpl["arvo"])), {"B": 3, "A": 2})
        eur = top_tuotteet(df, 5, "summa")
        self.assertEqual(dict(zip(eur["tuote"], eur["arvo"])), {"B": 2.0, "A": 1.0})


class KorttiProvisioTest(unittest.TestCase):
    def test_provisio(self) -> None:
        t = date(2026, 9, 28)
        jm = {"id": 1, "nimi": "A", "sijainti": None, "provisio_pct": 30.0}
        k = jalleenmyyja_kortti(jm, [_r("2026-08-31", 1000)], *jakso_kuukausina("12 kk", t))
        self.assertAlmostEqual(k["sinulle_arvio"], 700.0)
        jm["provisio_pct"] = None
        k = jalleenmyyja_kortti(jm, [_r("2026-08-31", 1000)], *jakso_kuukausina("12 kk", t))
        self.assertIsNone(k["sinulle_arvio"])


class OletusTilityskuukausiTest(unittest.TestCase):
    def test_kuukaudet(self) -> None:
        self.assertEqual(oletus_tilityskuukausi(date(2026, 9, 28)), (2026, 8))
        self.assertEqual(oletus_tilityskuukausi(date(2027, 1, 15)), (2026, 12))
        self.assertEqual(oletus_tilityskuukausi(date(2024, 3, 31)), (2024, 2))


class RyhmitteleKonfliktitTest(unittest.TestCase):
    def test_ryhmat(self) -> None:
        a = {"id": 1, "nimi": "Messu A"}
        b = {"id": 2, "nimi": "Messu B"}
        c = {"id": 3, "nimi": "Messu C"}
        konfliktit = (
            [{"rivi_id": i, "pvm": "2026-05-03", "ehdokastapahtumat": [a, b]} for i in range(10)]
            + [{"rivi_id": 10 + i, "pvm": "2026-05-04", "ehdokastapahtumat": [b, a]} for i in range(10)]
            + [{"rivi_id": 99, "pvm": "2026-04-01", "ehdokastapahtumat": [a, c]}]
        )
        self.assertEqual(
            ryhmittele_konfliktit(konfliktit),
            ["1 myyntirivi 1.4.2026: Messu A, Messu C",
             "20 myyntiriviä 3.5.–4.5.2026: Messu A, Messu B"],
        )

    def test_tyhja(self) -> None:
        self.assertEqual(ryhmittele_konfliktit([]), [])


class TapahtumaTulosTest(unittest.TestCase):
    def test_kulut_ja_roi(self) -> None:
        tulos = tapahtuma_tulos(400, 150, 2)
        self.assertEqual(tulos["tulos"], 250.0)
        self.assertAlmostEqual(tulos["roi_pct"], 166.666, places=2)
        self.assertEqual(tulos["myynti_per_paiva"], 200.0)

    def test_ei_kuluja(self) -> None:
        tulos = tapahtuma_tulos(400, None, 1)
        self.assertIsNone(tulos["tulos"])  # kuluja ei kirjattu -> ei tulosta
        self.assertIsNone(tulos["roi_pct"])
        tulos = tapahtuma_tulos(400, 0, 1)
        self.assertEqual(tulos["tulos"], 400.0)
        self.assertIsNone(tulos["roi_pct"])

    def test_kulut_ilman_myyntia(self) -> None:
        tulos = tapahtuma_tulos(0, 150, 2)
        self.assertEqual(tulos["tulos"], -150.0)
        self.assertEqual(tulos["roi_pct"], -100.0)

    def test_tappio_ja_nolla_paivaa(self) -> None:
        tulos = tapahtuma_tulos(100, 150, 0)
        self.assertEqual(tulos["tulos"], -50.0)
        self.assertAlmostEqual(tulos["roi_pct"], -33.333, places=2)
        self.assertEqual(tulos["myynti_per_paiva"], 100.0)


# --- Etusivun vuosinäkymä -----------------------------------------------------------


def _m(pvm: str, summa: float, jm: int | None = None, **muut) -> dict:
    """Myyntirivi; jm = jälleenmyyjän id, jolloin kanava on jälleenmyynti."""
    kanava = "ateljee" if jm is None else "jalleenmyynti"
    return {"id": 0, "pvm": pvm, "summa": summa, "alv_kanta": "taide", "maara": 1,
            "kanava": kanava, "jalleenmyyja_id": jm, "tapahtuma_id": None, **muut}


VANHA = date(2020, 1, 1)  # kannan ensimmäinen myynti: vertailupohja kattava


class VuosiApuritTest(unittest.TestCase):
    def test_muotoilut(self) -> None:
        self.assertEqual(noin_eur(5146.5001), "5 147 €")
        self.assertEqual(muotoile_tulos(250), "+250,00 €")
        self.assertEqual(muotoile_tulos(-40), "−40,00 €")

    def test_myyntivuodet_kuluva_aina_mukana(self) -> None:
        self.assertEqual(myyntivuodet([], date(2026, 5, 1)), [2026])
        rivit = [_m("2024-05-01", 1), _m("2027-01-01", 1)]
        self.assertEqual(myyntivuodet(rivit, date(2026, 5, 1)), [2027, 2026, 2024])

    def test_rajaukset(self) -> None:
        rivit = [_m("2025-12-31", 1), _m("2026-01-01", 2), _m("2026-12-31 10:00", 4), _m("xx", 8),
                 _m(None, 16)]
        self.assertEqual(rivien_summa(vuoden_rivit(rivit, 2026)), 6.0)
        self.assertEqual(rivien_summa(rajaa_rivit(rivit, date(2026, 1, 1), date(2026, 1, 1))), 2.0)

    def test_kelpo_rivit_ja_ensimmainen(self) -> None:
        kelvottomat = ["0001-01-01", "1899-12-31", "1999-12-31", "2100-01-02", "9999-12-31", "xx", None]
        rivit = [_m(pvm, 1) for pvm in kelvottomat]
        self.assertEqual(kelpo_rivit(rivit), [])
        self.assertIsNone(ensimmainen_pvm([]))
        kelvolliset = [_m("2026-05-01 10:00", 1), _m(PVM_MAX.isoformat(), 1), _m(PVM_MIN.isoformat(), 1)]
        self.assertEqual(kelpo_rivit(rivit + kelvolliset), kelvolliset)
        self.assertEqual(ensimmainen_pvm(kelvolliset), PVM_MIN)

    def test_viimeisimmat_kuun_lopun_tilitys_ei_peita(self) -> None:
        tanaan = date(2026, 12, 10)
        rivit = [_m("2026-12-31", 1, jm=1, id=i) for i in range(1, 21)]
        rivit += [_m("2026-12-10", 5, id=21), _m("2026-12-09", 5, id=22)]
        tulos = viimeisimmat_myynnit(rivit, tanaan)
        self.assertEqual(len(tulos), 10)
        self.assertEqual([r["id"] for r in tulos[:3]], [21, 20, 19])


class VuodenKuukaudetTest(unittest.TestCase):
    def test_summat_tasmaavat_myos_hyvityksilla(self) -> None:
        rivit = [
            _m("2026-01-05", 0.1), _m("2026-01-06", 0.2, alv_kanta="lahjatavara"),
            _m("2026-03-05", -50.55, alv_kanta=None), _m("2026-03-06", 20.10),
            _m("2026-12-31", 7.77, jm=1), _m("2025-03-01", 99), _m("xx", 5),
        ]
        kuukaudet = vuoden_kuukaudet(rivit, 2026, date(2026, 6, 15), VANHA)
        self.assertEqual([k["kuukausi"] for k in kuukaudet], list(range(1, 13)))
        self.assertEqual(
            round(sum(k["summa"] for k in kuukaudet), 2), rivien_summa(vuoden_rivit(rivit, 2026))
        )
        for k in kuukaudet:
            self.assertEqual(round(sum(k["kannat"].values()), 2), k["summa"])
        self.assertEqual(kuukaudet[0]["summa"], 0.3)
        self.assertEqual(
            [k["tila"] for k in kuukaudet], ["mennyt"] * 5 + ["kuluva"] + ["tuleva"] * 6
        )
        self.assertEqual(kuukaudet[2]["viime_vuosi"], 99.0)
        self.assertEqual(kuukaudet[3]["viime_vuosi"], 0.0)

    def test_tilat_muina_vuosina(self) -> None:
        for vuosi, tila in [(2025, "mennyt"), (2027, "tuleva")]:
            kuukaudet = vuoden_kuukaudet([], vuosi, date(2026, 6, 15), None)
            self.assertEqual({k["tila"] for k in kuukaudet}, {tila})

    def test_viime_vuosi_puuttuu_ennen_ensimmaista_myyntia(self) -> None:
        rivit = [_m("2025-03-20", 10), _m("2026-01-01", 5)]
        viime = [k["viime_vuosi"] for k in
                 vuoden_kuukaudet(rivit, 2026, date(2026, 6, 1), date(2025, 3, 20))]
        self.assertEqual(viime[:4], [None, None, 10.0, 0.0])
        # Viime vuodelta ei yhtään riviä
        kuukaudet = vuoden_kuukaudet([_m("2026-01-01", 5)], 2026, date(2026, 6, 1), VANHA)
        self.assertEqual({k["viime_vuosi"] for k in kuukaudet}, {None})


class VuosivertailuTest(unittest.TestCase):
    def test_sama_kalenteripaiva(self) -> None:
        rivit = [_m("2025-06-15", 100), _m("2025-06-16", 900), _m("2026-06-15", 150)]
        self.assertEqual(
            vuosivertailu(rivit, 2026, date(2026, 6, 15), VANHA),
            {"summa": 100.0, "muutos_pct": 50.0, "koko_vuosi": False},
        )

    def test_kuun_lopun_tilitys_samalta_jalleenmyyjalta(self) -> None:
        tanaan = date(2026, 12, 29)
        rivit = [_m("2025-05-01", 100), _m("2025-12-31", 10, jm=1), _m("2025-12-31", 1000, jm=2),
                 _m("2025-12-31", 5000), _m("2026-05-01", 100)]
        ilman = vuosivertailu(rivit, 2026, tanaan, VANHA)
        self.assertEqual(ilman["summa"], 100.0)
        mukana = vuosivertailu(rivit + [_m("2026-12-31", 32, jm=1)], 2026, tanaan, VANHA)
        self.assertEqual(mukana["summa"], 110.0)
        self.assertAlmostEqual(mukana["muutos_pct"], 20.0)

    def test_karkausvuodet(self) -> None:
        rivit = [_m("2028-02-28", 1), _m("2028-02-29", 2), _m("2028-03-01", 4)]
        self.assertEqual(vuosivertailu(rivit, 2029, date(2029, 2, 28), VANHA)["summa"], 3.0)
        self.assertEqual(vuosivertailu(rivit, 2029, date(2029, 2, 27), VANHA), None)
        rivit = [_m("2027-02-28", 1), _m("2027-03-01", 4)]
        self.assertEqual(vuosivertailu(rivit, 2028, date(2028, 2, 29), VANHA)["summa"], 1.0)
        self.assertEqual(vuosivertailu(rivit, 2028, date(2028, 2, 28), VANHA)["summa"], 1.0)

    def test_tammikuussa_ei_prosenttia(self) -> None:
        rivit = [_m("2026-01-03", 100), _m("2027-01-04", 300)]
        self.assertEqual(
            vuosivertailu(rivit, 2027, date(2027, 1, 5), VANHA),
            {"summa": 100.0, "muutos_pct": None, "koko_vuosi": False},
        )

    def test_ensimmainen_myynti_tammikuussa_kelpaa(self) -> None:
        rivit = [_m("2025-02-10", 100), _m("2026-02-10", 100)]
        t = date(2026, 6, 1)
        self.assertIsNotNone(vuosivertailu(rivit, 2026, t, date(2025, 1, 7)))
        self.assertIsNone(vuosivertailu(rivit, 2026, t, date(2025, 2, 1)))
        self.assertIsNone(vuosivertailu(rivit, 2026, t, None))

    def test_ei_pohjaa(self) -> None:
        t = date(2026, 6, 1)
        self.assertIsNone(vuosivertailu([_m("2026-01-01", 5)], 2026, t, VANHA))
        self.assertIsNone(
            vuosivertailu([_m("2025-01-01", -5), _m("2026-01-01", 5)], 2026, t, VANHA)
        )

    def test_mennyt_ja_tuleva_vuosi(self) -> None:
        rivit = [_m("2024-12-31", 200), _m("2025-01-01", 100), _m("2027-01-01", 5)]
        t = date(2026, 1, 5)  # tammikuun sääntö koskee vain kuluvaa vuotta
        self.assertEqual(
            vuosivertailu(rivit, 2025, t, VANHA),
            {"summa": 200.0, "muutos_pct": -50.0, "koko_vuosi": True},
        )
        self.assertIsNone(vuosivertailu(rivit, 2027, t, VANHA))


class VuodenTunnusluvutTest(unittest.TestCase):
    def test_kuluva_vuosi(self) -> None:
        rivit = [_m("2025-12-05", 1234), _m("2026-01-05", 100, maara=3), _m("2026-09-05", 1000),
                 _m("2026-12-01", 200, maara=None)]
        self.assertEqual(
            vuoden_tunnusluvut(rivit, 2026, date(2026, 12, 29), VANHA),
            [
                ("Joulukuu tähän mennessä", "200 €", "joulukuu 2025 yhteensä 1 234 €"),
                ("Paras kuukausi", "1 000 €", "syyskuu"),
                ("Keskimäärin kuukaudessa", "100 €", "tammi–marraskuu"),
                ("Myytyjä tuotteita", "5 kpl", "keskimäärin 260 €/kpl"),
            ],
        )

    def test_mennyt_vuosi_ja_tasatilanne(self) -> None:
        rivit = [_m("2025-04-05", 60), _m("2025-02-05", 60)]
        luvut = vuoden_tunnusluvut(rivit, 2025, date(2026, 5, 1), VANHA)
        self.assertEqual(luvut[0], ("Myyntikirjauksia", "2", "keskimäärin 60 €/kirjaus"))
        self.assertEqual(luvut[1], ("Paras kuukausi", "60 €", "helmikuu"))
        self.assertEqual(luvut[2], ("Keskimäärin kuukaudessa", "10 €", "tammi–joulukuu"))

    def test_tammikuu_ei_keskiarvoa(self) -> None:
        luvut = vuoden_tunnusluvut([_m("2026-01-05", 60)], 2026, date(2026, 1, 9), VANHA)
        self.assertEqual(luvut[0], ("Tammikuu tähän mennessä", "60 €", ""))
        self.assertEqual(luvut[2][1:], ("—", "näkyy, kun ensimmäinen kuukausi on täynnä"))

    def test_kesken_vuotta_alkanut_ensimmainen_vuosi(self) -> None:
        rivit = [_m("2026-05-05", 100), _m("2026-06-05", 200), _m("2026-07-05", 999)]
        luvut = vuoden_tunnusluvut(rivit, 2026, date(2026, 7, 9), date(2026, 5, 5))
        self.assertEqual(luvut[2][1:], ("150 €", "touko–kesäkuu"))
        luvut = vuoden_tunnusluvut(rivit, 2026, date(2026, 6, 9), date(2026, 5, 5))
        self.assertEqual(luvut[2][1:], ("100 €", "toukokuu"))
        luvut = vuoden_tunnusluvut(rivit, 2026, date(2026, 5, 9), date(2026, 5, 5))
        self.assertEqual(luvut[2][1], "—")

    def test_tyhja_ja_tuleva_vuosi(self) -> None:
        luvut = vuoden_tunnusluvut([_m("2025-05-05", 10)], 2026, date(2026, 7, 9), VANHA)
        self.assertEqual(luvut[1], ("Paras kuukausi", "—", ""))
        self.assertEqual(luvut[2][1], "0 €")
        self.assertEqual(luvut[3], ("Myytyjä tuotteita", "0 kpl", ""))
        luvut = vuoden_tunnusluvut([_m("2027-05-05", 10)], 2027, date(2026, 7, 9), VANHA)
        self.assertEqual(luvut[2], ("Keskimäärin kuukaudessa", "—", ""))


class JalleenmyyjienVuosiTest(unittest.TestCase):
    JMT = [{"id": 1, "nimi": "B", "sijainti": None}, {"id": 2, "nimi": "a", "sijainti": None},
           {"id": 3, "nimi": "Iso", "sijainti": None}]
    T = date(2026, 12, 29)

    def test_vertailu_viimeisimpaan_tilityskuukauteen(self) -> None:
        rivit = [_m("2025-01-31", 100, jm=3), _m("2025-08-31", 100, jm=3), _m("2025-09-30", 700, jm=3),
                 _m("2026-08-31", 300, jm=3), _m("2026-08-31", 999), _m("2026-08-31", 50, jm=None,
                                                                         kanava="jalleenmyynti")]
        kortit = jalleenmyyjien_vuosi(self.JMT, rivit, 2026, self.T)
        self.assertEqual([k["nimi"] for k in kortit], ["Iso", "a", "B"])
        self.assertEqual(kortit[0]["summa"], 300.0)
        self.assertEqual(kortit[0]["vertailu_summa"], 200.0)
        self.assertAlmostEqual(kortit[0]["muutos_pct"], 50.0)
        self.assertIsNone(kortit[1]["muutos_pct"])
        self.assertIsNone(kortit[1]["viimeisin_kk"])

    def test_mennyt_vuosi_ja_vuosi_ilman_riveja(self) -> None:
        rivit = [_m("2024-01-31", 100, jm=1), _m("2024-12-31", 100, jm=1), _m("2025-02-28", 100, jm=1)]
        kortti = jalleenmyyjien_vuosi(self.JMT[:1], rivit, 2025, self.T)[0]
        self.assertAlmostEqual(kortti["muutos_pct"], -50.0)  # koko vuosi 2024
        kortti = jalleenmyyjien_vuosi(self.JMT[:1], rivit, 2026, self.T)[0]
        self.assertEqual(kortti["summa"], 0.0)
        self.assertIsNone(kortti["muutos_pct"])
        self.assertEqual(kortti["viimeisin_kk"], (2025, 2))  # kaikista riveistä

    def test_jakson_loppu_rajaa_summan_ja_vertailun(self) -> None:
        # Kesäkuussa tuleville kuukausille kirjatut rivit eivät kuulu jaksoon
        rivit = [_m("2025-01-31", 100, jm=1), _m("2025-05-31", 100, jm=1), _m("2025-06-30", 800, jm=1),
                 _m("2025-09-30", 800, jm=1), _m("2026-05-31", 300, jm=1), _m("2026-09-30", 40, jm=1)]
        tanaan = date(2026, 6, 15)
        kortti = jalleenmyyjien_vuosi(self.JMT[:1], rivit, 2026, tanaan, date(2026, 6, 30))[0]
        self.assertEqual((kortti["summa"], kortti["vertailu_summa"]), (300.0, 200.0))
        self.assertAlmostEqual(kortti["muutos_pct"], 50.0)
        self.assertEqual(jalleenmyyjien_vuosi(self.JMT[:1], rivit, 2026, tanaan)[0]["summa"], 340.0)

    def test_tuleva_vuosi_ei_vertailua(self) -> None:
        rivit = [_m("2026-01-31", 100, jm=1), _m("2027-01-31", 100, jm=1)]
        self.assertIsNone(jalleenmyyjien_vuosi(self.JMT[:1], rivit, 2027, self.T)[0]["muutos_pct"])


class VuodenTapahtumatTest(unittest.TestCase):
    T = date(2026, 6, 15)

    @staticmethod
    def _t(tid: int, alku: str, loppu: str, kulut: float | None = None) -> dict:
        return {"id": tid, "nimi": f"T{tid}", "alkupvm": alku, "loppupvm": loppu, "kulut": kulut}

    def test_jarjestys_ja_enimmaismaara(self) -> None:
        tapahtumat = [
            self._t(1, "2026-09-01", "2026-09-02"), self._t(2, "2026-07-01", "2026-07-02"),
            self._t(3, "2026-06-14", "2026-06-16"), self._t(4, "2026-01-10", "2026-01-11"),
            self._t(5, "2026-02-10", "2026-02-11"), self._t(6, "2026-03-10", "2026-03-11"),
            self._t(7, "2026-04-10", "2026-04-11"), self._t(8, "2025-04-10", "2025-04-11"),
        ]
        tulos = vuoden_tapahtumat(tapahtumat, [], 2026, self.T)
        self.assertEqual([t["id"] for t in tulos], [3, 2, 7, 6, 5])
        self.assertEqual([t["tila"] for t in tulos[:3]], ["kaynnissa", "tulossa", "mennyt"])

    def test_kuluvalla_vuodella_myos_ensi_vuoden_tulevat(self) -> None:
        tapahtumat = [self._t(1, "2027-02-12", "2027-02-14"), self._t(2, "2026-05-01", "2026-05-02"),
                      self._t(3, "2025-05-01", "2025-05-02")]
        joulukuu = date(2026, 12, 29)
        self.assertEqual(
            [t["id"] for t in vuoden_tapahtumat(tapahtumat, [], 2026, joulukuu)], [1, 2]
        )
        self.assertEqual([t["id"] for t in vuoden_tapahtumat(tapahtumat, [], 2025, joulukuu)], [3])
        self.assertEqual([t["id"] for t in vuoden_tapahtumat(tapahtumat, [], 2027, joulukuu)], [1])

    def test_vuodenvaihteen_yli_kuuluu_molempiin(self) -> None:
        tapahtuma = self._t(1, "2025-12-30", "2026-01-02", kulut=50)
        rivit = [_m("2025-12-31", 100, tapahtuma_id=1), _m("2026-01-01", 20, tapahtuma_id=1)]
        for vuosi in (2025, 2026):
            tulos = vuoden_tapahtumat([tapahtuma], rivit, vuosi, self.T)[0]
            self.assertEqual((tulos["myynti"], tulos["tulos"]), (120.0, 70.0))
        self.assertEqual(vuoden_tapahtumat([tapahtuma], rivit, 2024, self.T), [])

    def test_tulos_vain_menneelle_jolla_kulut(self) -> None:
        tapahtumat = [self._t(1, "2026-07-01", "2026-07-02", kulut=100),
                      self._t(2, "2026-05-01", "2026-05-02")]
        self.assertEqual(
            [t["tulos"] for t in vuoden_tapahtumat(tapahtumat, [], 2026, self.T)], [None, None]
        )

    def test_lukukelvoton_pvm_ohitetaan(self) -> None:
        self.assertEqual(
            vuoden_tapahtumat([self._t(1, "roskaa", "2026-05-02")], [], 2026, self.T), []
        )


class AlvJaksotTest(unittest.TestCase):
    def test_jaksot(self) -> None:
        jaksot = alv_jaksot(2026)
        self.assertEqual(len(jaksot), 17)
        self.assertEqual(jaksot["vuosi"], ("Koko vuosi 2026", date(2026, 1, 1), date(2026, 12, 31)))
        self.assertEqual(
            jaksot["q1"], ("1. neljännes (tammi–maaliskuu)", date(2026, 1, 1), date(2026, 3, 31))
        )
        self.assertEqual(jaksot["q2"][1:], (date(2026, 4, 1), date(2026, 6, 30)))
        self.assertEqual(jaksot["q3"][1:], (date(2026, 7, 1), date(2026, 9, 30)))
        self.assertEqual(jaksot["q4"][1:], (date(2026, 10, 1), date(2026, 12, 31)))
        self.assertEqual(jaksot["kk1"][0], "Tammikuu")
        self.assertEqual(alv_jaksot(2028)["kk2"][2], date(2028, 2, 29))


if __name__ == "__main__":
    unittest.main()
