"""Yksikkötestit tietokantakerrokselle (common/tietokanta.py) väliaikaisella kannalla.

Aja: venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from common import tietokanta  # noqa: E402
from common.schema import Myyntitapahtuma  # noqa: E402
from common.vienti import LAHDE_NIMET  # noqa: E402


def _rivi(**muutokset) -> Myyntitapahtuma:
    arvot = dict(
        pvm="2026-09-28",
        kanava="taide_verkkokauppa",
        lahde="excel",
        ulkoinen_id="T-1",
        maksutapa="kortti",
        kategoria="Julisteet",
        tuote="Juliste",
        maara=1,
        summa=35.0,
        alv_kanta=None,
    )
    arvot.update(muutokset)
    return Myyntitapahtuma(**arvot)


class TietokantaTestipohja(unittest.TestCase):
    def setUp(self) -> None:
        self._hakemisto = tempfile.TemporaryDirectory()
        self.db = Path(self._hakemisto.name) / "testi.db"
        self._patch = mock.patch.object(tietokanta, "DB_POLKU", self.db)
        self._patch.start()
        tietokanta.luo_taulu()

    def tearDown(self) -> None:
        self._patch.stop()
        self._hakemisto.cleanup()

    def kysy(self, sql: str, parametrit: tuple = ()) -> list[tuple]:
        with sqlite3.connect(self.db) as conn:
            return conn.execute(sql, parametrit).fetchall()


class PvmNormalisointiTest(TietokantaTestipohja):
    def test_tallenna_poistaa_kellonajan(self) -> None:
        tietokanta.tallenna([_rivi(pvm="2026-09-28 14:00:00")])
        self.assertEqual(self.kysy("SELECT pvm FROM myynnit"), [("2026-09-28",)])

    def test_kellonajallinen_rivi_osuu_aikavaliin(self) -> None:
        tietokanta.tallenna([_rivi(pvm="2026-09-28T14:00:00+03:00")])
        rivit = tietokanta.hae_kaikki(alkupvm="2026-09-01", loppupvm="2026-09-28")
        self.assertEqual(len(rivit), 1)

    def test_tunnistamaton_pvm_sellaisenaan(self) -> None:
        tietokanta.tallenna([_rivi(pvm="28.9.2026 klo 14")])
        self.assertEqual(self.kysy("SELECT pvm FROM myynnit"), [("28.9.2026 klo 14",)])

    def test_migraatio_korjaa_vanhat_rivit(self) -> None:
        with sqlite3.connect(self.db) as conn:
            conn.executemany(
                "INSERT INTO myynnit (pvm, kanava, lahde, ulkoinen_id, summa, lisatty) "
                "VALUES (?, 'messut', 'excel', ?, 10, 'x')",
                [
                    ("2026-09-28 14:00:00", "A"),
                    ("2026-09-27", "B"),
                    ("roskaa-pitkä-arvo", "C"),
                ],
            )
        tietokanta.luo_taulu()
        self.assertEqual(
            self.kysy("SELECT ulkoinen_id, pvm FROM myynnit ORDER BY ulkoinen_id"),
            [("A", "2026-09-28"), ("B", "2026-09-27"), ("C", "roskaa-pitkä-arvo")],
        )


class TaydennaAlvKannatTest(TietokantaTestipohja):
    def test_taydentaa_vain_puuttuvat_liitinrivit(self) -> None:
        tietokanta.tallenna(
            [
                _rivi(ulkoinen_id="1", kategoria="Julisteet"),
                _rivi(ulkoinen_id="2", kategoria="Tuntematon",
                      kanava="lahjatavara_verkkokauppa", lahde="excel"),
                _rivi(ulkoinen_id="3", kategoria="Lahjakortit",
                      kanava="lahjatavara_verkkokauppa", lahde="excel"),
                # Valmiiksi asetettu kanta säilyy, vaikka kartta sanoisi muuta
                _rivi(ulkoinen_id="4", kategoria="Julisteet", alv_kanta="lahjatavara"),
                _rivi(ulkoinen_id="5", kategoria=None, kanava="ateljee", lahde="excel"),
            ]
        )
        # Käsin syötetty rivi ilman kantaa (vanha data) jää koskematta
        tietokanta.tallenna(
            [_rivi(ulkoinen_id="KASIN-1", lahde="kasin", kategoria="Julisteet")]
        )

        self.assertEqual(tietokanta.taydenna_alv_kannat(), 2)
        self.assertEqual(
            self.kysy("SELECT ulkoinen_id, alv_kanta FROM myynnit ORDER BY ulkoinen_id"),
            [
                ("1", "taide"),
                ("2", "lahjatavara"),
                ("3", None),
                ("4", "lahjatavara"),
                ("5", None),
                ("KASIN-1", None),
            ],
        )

    def test_idempotentti(self) -> None:
        tietokanta.tallenna([_rivi(ulkoinen_id="1")])
        self.assertEqual(tietokanta.taydenna_alv_kannat(), 1)
        self.assertEqual(tietokanta.taydenna_alv_kannat(), 0)



class LinkitysVainMessutTest(TietokantaTestipohja):
    def setUp(self) -> None:
        super().setUp()
        self.tapahtuma = tietokanta.luo_tapahtuma("Messu", "2026-05-02", "2026-05-03")

    def _linkit(self) -> dict:
        return dict(self.kysy("SELECT ulkoinen_id, tapahtuma_id FROM myynnit"))

    def test_vain_messut_linkitetaan(self) -> None:
        tietokanta.tallenna([
            _rivi(ulkoinen_id="ATELJEE", kanava="ateljee", lahde="excel", pvm="2026-05-02"),
            _rivi(ulkoinen_id="MESSUT", kanava="messut", lahde="excel", pvm="2026-05-02"),
            _rivi(ulkoinen_id="VERKKO", pvm="2026-05-03"),
        ])
        self.assertEqual(tietokanta.linkita_myynnit_tapahtumiin(), [])
        self.assertEqual(
            self._linkit(), {"ATELJEE": None, "MESSUT": self.tapahtuma, "VERKKO": None}
        )

    def test_konfliktit_vain_messut(self) -> None:
        tietokanta.luo_tapahtuma("Toinen", "2026-05-01", "2026-05-02")
        tietokanta.tallenna([
            _rivi(ulkoinen_id="ATELJEE", kanava="ateljee", lahde="excel", pvm="2026-05-02"),
            _rivi(ulkoinen_id="MESSUT", kanava="messut", lahde="excel", pvm="2026-05-02"),
        ])
        konfliktit = tietokanta.linkita_myynnit_tapahtumiin()
        self.assertEqual(len(konfliktit), 1)

    def test_kasin_linkitys_sailyy(self) -> None:
        # Vanha käsin tehty linkitys muulla kanavalla (tapahtuma_kasin = 1) säilyy
        tietokanta.tallenna_manuaalinen(
            "Kortti", summa=5, kanava="ateljee", alv_kanta="taide", pvm="2026-06-01"
        )
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "UPDATE myynnit SET tapahtuma_id = ?, tapahtuma_kasin = 1", (self.tapahtuma,)
            )
        tietokanta.luo_taulu()
        tietokanta.linkita_myynnit_tapahtumiin()
        self.assertEqual(
            self.kysy("SELECT tapahtuma_id, tapahtuma_kasin FROM myynnit"), [(self.tapahtuma, 1)]
        )

    def test_vanha_vaara_linkki_puretaan(self) -> None:
        tietokanta.tallenna([_rivi(ulkoinen_id="VERKKO", pvm="2026-05-03")])
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE myynnit SET tapahtuma_id = ?", (self.tapahtuma,))
        tietokanta.luo_taulu()
        self.assertEqual(self._linkit(), {"VERKKO": None})
        # Myös pelkkä linkitysajo purkaa väärän linkin
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE myynnit SET tapahtuma_id = ?", (self.tapahtuma,))
        tietokanta.linkita_myynnit_tapahtumiin()
        self.assertEqual(self._linkit(), {"VERKKO": None})

    def test_kahdesti_ei_muutosta(self) -> None:
        tietokanta.tallenna([
            _rivi(ulkoinen_id="MESSUT", kanava="messut", lahde="excel", pvm="2026-05-02"),
            _rivi(ulkoinen_id="VERKKO", pvm="2026-05-03"),
        ])
        tietokanta.linkita_myynnit_tapahtumiin()
        ensin = self._linkit()
        tietokanta.luo_taulu()
        tietokanta.linkita_myynnit_tapahtumiin()
        self.assertEqual(self._linkit(), ensin)


class EnsimmainenMyyntipvmTest(TietokantaTestipohja):
    def test_tyhja_ja_kanavat(self) -> None:
        self.assertIsNone(tietokanta.ensimmainen_myyntipvm())
        tietokanta.tallenna([
            _rivi(ulkoinen_id="1", pvm="2026-03-01"),
            _rivi(ulkoinen_id="2", pvm="2025-12-31", kanava="messut", lahde="excel"),
            _rivi(ulkoinen_id="3", pvm="roskaa"),
        ])
        from datetime import date
        self.assertEqual(tietokanta.ensimmainen_myyntipvm(), date(2025, 12, 31))
        self.assertEqual(
            tietokanta.ensimmainen_myyntipvm(["taide_verkkokauppa"]), date(2026, 3, 1)
        )
        self.assertIsNone(tietokanta.ensimmainen_myyntipvm(["ateljee"]))
        self.assertIsNone(tietokanta.ensimmainen_myyntipvm([]))



class MuokkaaManuaalistaTest(TietokantaTestipohja):
    def setUp(self) -> None:
        super().setUp()
        self.messu = tietokanta.luo_tapahtuma("Messu E", "2026-05-02", "2026-05-03")
        self.jm = tietokanta.luo_jalleenmyyja("Kauppa")
        tietokanta.tallenna_manuaalinen(
            "Muki", summa=12.5, kanava="messut", alv_kanta="lahjatavara",
            pvm="2026-05-02", tapahtuma_id=self.messu,
        )
        self.id = self.kysy("SELECT id FROM myynnit")[0][0]

    def _rivi(self) -> tuple:
        return self.kysy(
            "SELECT pvm, kanava, tuote, alv_kanta, maara, summa, jalleenmyyja_id, "
            "tapahtuma_id, tapahtuma_kasin FROM myynnit WHERE id = ?", (self.id,)
        )[0]

    def _paivita(self, **muutokset) -> None:
        arvot = dict(pvm="2026-05-02", kanava="messut", tuote="Muki", alv_kanta="lahjatavara",
                     maara=1, summa=12.5)
        arvot.update(muutokset)
        tietokanta.paivita_manuaalinen(self.id, **arvot)

    def test_messut_ateljeeksi_irrottaa_tapahtumasta(self) -> None:
        self._paivita(kanava="ateljee", summa=15.5, tapahtuma_id=self.messu)
        self.assertEqual(
            self._rivi(), ("2026-05-02", "ateljee", "Muki", "lahjatavara", 1, 15.5, None, None, 0)
        )
        self.assertEqual(tietokanta.hae_kaikki(tapahtuma_id=self.messu), [])

    def test_messut_ilman_tapahtumaa_linkitetaan_automaattisesti(self) -> None:
        self._paivita(tapahtuma_id=None)
        self.assertEqual(self._rivi()[7:], (self.messu, 0))

    def test_messut_tapahtumalla_kasin(self) -> None:
        self._paivita(pvm="2026-06-01", tapahtuma_id=self.messu)
        self.assertEqual(self._rivi()[7:], (self.messu, 1))

    def test_jalleenmyyja_vain_jalleenmyynnissa(self) -> None:
        self._paivita(kanava="jalleenmyynti", jalleenmyyja_id=self.jm)
        self.assertEqual(self._rivi()[6], self.jm)
        self._paivita(kanava="ateljee", jalleenmyyja_id=self.jm)
        self.assertIsNone(self._rivi()[6])

    def test_liitinrivia_ei_voi_muokata_eika_poistaa(self) -> None:
        tietokanta.tallenna([_rivi(ulkoinen_id="WC-1")])
        wc_id = self.kysy("SELECT id FROM myynnit WHERE lahde != 'kasin'")[0][0]
        with self.assertRaises(ValueError):
            tietokanta.paivita_manuaalinen(
                wc_id, pvm="2026-05-02", kanava="ateljee", tuote="X", alv_kanta=None,
                maara=1, summa=1.0,
            )
        with self.assertRaises(ValueError):
            tietokanta.poista_manuaalinen(wc_id)
        with self.assertRaises(ValueError):
            tietokanta.poista_manuaalinen(999999)
        self.assertEqual(self.kysy("SELECT summa FROM myynnit WHERE id = ?", (wc_id,)), [(35.0,)])

    def test_poista(self) -> None:
        tietokanta.poista_manuaalinen(self.id)
        self.assertEqual(self.kysy("SELECT COUNT(*) FROM myynnit"), [(0,)])



class JalleenmyyjaTest(TietokantaTestipohja):
    def test_nimi_siistitaan_ja_duplikaatti_hylataan(self) -> None:
        jid = tietokanta.luo_jalleenmyyja("  Kauppa X  ", None, 30)
        self.assertEqual(self.kysy("SELECT nimi, provisio_pct FROM jalleenmyyjat"), [("Kauppa X", 30.0)])
        with self.assertRaises(ValueError) as konteksti:
            tietokanta.luo_jalleenmyyja("kauppa x ")
        self.assertEqual(str(konteksti.exception), 'Jälleenmyyjä "Kauppa X" on jo olemassa.')
        with self.assertRaises(ValueError):  # sisäiset välilyönnit yhdeksi
            tietokanta.luo_jalleenmyyja("Kauppa   X")
        tietokanta.luo_jalleenmyyja("  Uusi   kauppa ")
        self.assertIn("Uusi kauppa", [j["nimi"] for j in tietokanta.hae_jalleenmyyjat()])
        tietokanta.luo_jalleenmyyja("ÄLVÄ")
        with self.assertRaises(ValueError):  # casefold toimii myös ääkkösillä
            tietokanta.luo_jalleenmyyja("älvä")
        self.assertEqual(len(tietokanta.hae_jalleenmyyjat()), 3)
        self.assertIsNotNone(jid)

    def test_paivitys(self) -> None:
        a = tietokanta.luo_jalleenmyyja("A")
        tietokanta.luo_jalleenmyyja("B")
        tietokanta.paivita_jalleenmyyja(a, " a ", "Turku", 12.5)  # sama nimi itsellä ok
        self.assertEqual(tietokanta.hae_jalleenmyyja(a)["nimi"], "a")
        self.assertEqual(tietokanta.hae_jalleenmyyja(a)["provisio_pct"], 12.5)
        with self.assertRaises(ValueError):
            tietokanta.paivita_jalleenmyyja(a, "b", None, None)
        with self.assertRaises(ValueError):
            tietokanta.paivita_jalleenmyyja(9999, "Uusi", None, None)


class TallennaManuaalisetTest(TietokantaTestipohja):
    def test_kaikki_tai_ei_mitaan(self) -> None:
        jm = tietokanta.luo_jalleenmyyja("Kauppa")
        rivit = [
            {"tuote": "A", "summa": 10.0, "alv_kanta": "taide", "maara": 1},
            {"tuote": "B", "summa": None, "alv_kanta": "taide", "maara": 1},  # NOT NULL -> virhe
            {"tuote": "C", "summa": 5.0, "alv_kanta": "taide", "maara": 1},
        ]
        with self.assertRaises(sqlite3.Error):
            tietokanta.tallenna_manuaaliset(
                rivit, kanava="jalleenmyynti", pvm="2026-08-31", jalleenmyyja_id=jm
            )
        self.assertEqual(self.kysy("SELECT COUNT(*) FROM myynnit"), [(0,)])

    def test_tallennus_ja_linkit_suoraan(self) -> None:
        jm = tietokanta.luo_jalleenmyyja("Kauppa")
        messu = tietokanta.luo_tapahtuma("Messu", "2026-05-01", "2026-05-02")
        n = tietokanta.tallenna_manuaaliset(
            [{"tuote": "A", "summa": 10.0, "alv_kanta": "taide", "maara": 2},
             {"tuote": "B", "summa": 5.0, "alv_kanta": "lahjatavara"}],
            kanava="jalleenmyynti", pvm="2026-08-31", jalleenmyyja_id=jm, tapahtuma_id=messu,
        )
        self.assertEqual(n, 2)
        self.assertEqual(
            self.kysy("SELECT tuote, maara, lahde, jalleenmyyja_id, tapahtuma_id, tapahtuma_kasin "
                      "FROM myynnit ORDER BY tuote"),
            [("A", 2, "kasin", jm, None, 0), ("B", 1, "kasin", jm, None, 0)],
        )
        tietokanta.tallenna_manuaalinen(
            "Kortti", summa=3.0, kanava="messut", alv_kanta="taide",
            pvm="2026-06-01", tapahtuma_id=messu,
        )
        self.assertEqual(
            self.kysy("SELECT tapahtuma_id, tapahtuma_kasin FROM myynnit WHERE tuote = 'Kortti'"),
            [(messu, 1)],
        )



class PaivitaTapahtumaTest(TietokantaTestipohja):
    def test_paivitys_ja_uudelleenlinkitys(self) -> None:
        tid = tietokanta.luo_tapahtuma("Messu", "2026-05-01", "2026-05-02")
        tietokanta.tallenna([
            _rivi(ulkoinen_id="M1", kanava="messut", lahde="excel", pvm="2026-05-02"),
            _rivi(ulkoinen_id="M2", kanava="messut", lahde="excel", pvm="2026-05-05"),
        ])
        tietokanta.linkita_myynnit_tapahtumiin()
        self.assertEqual(len(tietokanta.hae_kaikki(tapahtuma_id=tid)), 1)
        tietokanta.paivita_tapahtuma(tid, "Messu 2", "2026-05-04", "2026-05-06", "Turku", 150.0)
        tietokanta.linkita_myynnit_tapahtumiin()
        self.assertEqual(
            [r["ulkoinen_id"] for r in tietokanta.hae_kaikki(tapahtuma_id=tid)], ["M2"]
        )
        t = tietokanta.hae_tapahtuma(tid)
        self.assertEqual((t["nimi"], t["sijainti"], t["kulut"]), ("Messu 2", "Turku", 150.0))

    def test_validointi(self) -> None:
        tid = tietokanta.luo_tapahtuma("Messu", "2026-05-01", "2026-05-02")
        with self.assertRaises(ValueError):
            tietokanta.paivita_tapahtuma(tid, " ", "2026-05-01", "2026-05-02")
        with self.assertRaises(ValueError):
            tietokanta.paivita_tapahtuma(tid, "X", "2026-05-03", "2026-05-02")
        with self.assertRaises(ValueError):
            tietokanta.paivita_tapahtuma(9999, "X", "2026-05-01", "2026-05-02")



class VanhaLahdeTest(TietokantaTestipohja):
    """Kantaan jääneet rivit poistetuista lähteistä (esim. vanhat liitinrivit)
    eivät kaada mitään eivätkä ole muokattavissa."""

    def test_tuntematon_lahde_ei_kaada(self) -> None:
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO myynnit (pvm, kanava, lahde, ulkoinen_id, summa, lisatty) "
                "VALUES ('2026-05-02', 'messut', 'vanha_lahde', 'V-1', 10, 'x')"
            )
        tietokanta.luo_taulu()
        tietokanta.taydenna_alv_kannat()
        tietokanta.linkita_myynnit_tapahtumiin()
        rivit = tietokanta.hae_kaikki()
        self.assertEqual(len(rivit), 1)
        rivi_id = self.kysy("SELECT id FROM myynnit")[0][0]

        with self.assertRaises(ValueError):
            tietokanta.paivita_manuaalinen(
                rivi_id, pvm="2026-05-02", kanava="ateljee", tuote="X", alv_kanta=None,
                maara=1, summa=1.0,
            )
        with self.assertRaises(ValueError):
            tietokanta.poista_manuaalinen(rivi_id)

        # Sama fallback kuin dashboard.py:ssä ja naytot/3_Myynnit.py:ssä
        df = pd.DataFrame(rivit)
        lahde_nimi = df["lahde"].map(LAHDE_NIMET).fillna(df["lahde"])
        self.assertEqual(lahde_nimi.tolist(), ["vanha_lahde"])


class AsetuksetTest(TietokantaTestipohja):
    def test_edestakaisin(self) -> None:
        self.assertIsNone(tietokanta.hae_asetus("kuukausitavoite"))
        tietokanta.aseta_asetus("kuukausitavoite", "5000.0")
        self.assertEqual(tietokanta.hae_asetus("kuukausitavoite"), "5000.0")
        tietokanta.aseta_asetus("kuukausitavoite", "6000.0")
        self.assertEqual(tietokanta.hae_asetus("kuukausitavoite"), "6000.0")
        tietokanta.aseta_asetus("kuukausitavoite", None)
        self.assertIsNone(tietokanta.hae_asetus("kuukausitavoite"))
        tietokanta.luo_taulu()  # idempotentti
        self.assertEqual(self.kysy("SELECT COUNT(*) FROM asetukset"), [(0,)])


if __name__ == "__main__":
    unittest.main()
