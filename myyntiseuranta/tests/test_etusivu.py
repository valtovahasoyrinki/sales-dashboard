"""Etusivun ja Jälleenmyyjät-sivun testit Streamlitin AppTestillä väliaikaisella kannalla.

Aja: venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from common import tietokanta, varmuuskopio  # noqa: E402
from common.mittarit import PVM_MAX, muotoile_muutos, oletus_tilityskuukausi  # noqa: E402
from common.ui import (  # noqa: E402
    ALV_KANNAT,
    KANAVA_NIMET,
    muotoile_pvm,
    tyhjenna_valimuisti,
)

SOVELLUS = Path(__file__).resolve().parent.parent / "app.py"
VUOSI = date.today().year


class EtusivuPohja(unittest.TestCase):
    """Väliaikainen kanta ja apurit koko sovelluksen testeille."""

    def setUp(self) -> None:
        hakemisto = tempfile.TemporaryDirectory()
        self.addCleanup(hakemisto.cleanup)
        juuri = Path(hakemisto.name)
        # Moduulien polut on luettu jo tuonnissa, joten ne korvataan erikseen
        for korvaus in (
            mock.patch.dict(os.environ, {"MYYNTI_DATA_KANSIO": str(juuri / "data"), "HOME": str(juuri)}),
            mock.patch.object(tietokanta, "DB_POLKU", juuri / "data" / "myynti.db"),
            mock.patch.object(varmuuskopio, "_vienti", varmuuskopio._Vienti()),
            mock.patch.object(varmuuskopio, "ICLOUD_JUURI", juuri / "icloud"),
        ):
            korvaus.start()
            self.addCleanup(korvaus.stop)
        stderr = contextlib.redirect_stderr(io.StringIO())
        stderr.__enter__()
        self.addCleanup(stderr.__exit__, None, None, None)
        tyhjenna_valimuisti()
        self.addCleanup(tyhjenna_valimuisti)
        tietokanta.luo_taulu()

    @staticmethod
    def lisaa(pvm: str, summa: float = 100.0, **muut) -> None:
        arvot = {"kanava": "ateljee", "alv_kanta": "taide", **muut}
        tietokanta.tallenna_manuaalinen("Taulu", summa=summa, pvm=pvm, **arvot)

    def avaa(self) -> AppTest:
        at = AppTest.from_file(str(SOVELLUS), default_timeout=60).run()
        self.assertFalse(at.exception)
        return at

    @staticmethod
    def tekstit(at: AppTest) -> str:
        return "\n".join(e.value for e in [*at.markdown, *at.caption])


class EtusivuTest(EtusivuPohja):
    def test_tyhja_kanta(self) -> None:
        at = self.avaa()
        self.assertIn("Ei vielä myyntejä.", self.tekstit(at))
        self.assertNotIn("ALV-yhteenveto", self.tekstit(at))
        self.assertEqual(at.selectbox(key="etusivu_vuosi").options, [str(VUOSI)])

    def test_vain_viime_vuoden_myynteja_ja_vuoden_vaihto(self) -> None:
        self.lisaa(f"{VUOSI - 1}-03-10", 250)
        at = self.avaa()
        self.assertEqual(at.selectbox(key="etusivu_vuosi").value, VUOSI)
        teksti = self.tekstit(at)
        self.assertIn(f"Myynti {VUOSI} (sis. ALV)", teksti)
        self.assertIn(f"Ei myyntejä vuonna {VUOSI}.", teksti)
        self.assertIn("Ei myyntejä valitulla jaksolla.", teksti)
        self.assertIn("Ei myyntejä valittuna vuonna.", teksti)
        self.assertIn("Ei vielä jälleenmyyjiä.", teksti)

        at.selectbox(key="etusivu_vuosi").select(VUOSI - 1).run()
        self.assertFalse(at.exception)
        self.assertIn(f"Myynti {VUOSI - 1} (sis. ALV)", self.tekstit(at))
        self.assertIn("250,00 €", self.tekstit(at))

    def test_vuodenvaihde_palauttaa_kuluvaan_vuoteen(self) -> None:
        self.lisaa(f"{VUOSI - 1}-03-10")
        at = self.avaa()
        at.selectbox(key="etusivu_vuosi").select(VUOSI - 1).run()
        at.run()
        self.assertEqual(at.selectbox(key="etusivu_vuosi").value, VUOSI - 1)  # valinta säilyy
        at.session_state["etusivu_vuosi_tanaan"] = VUOSI - 1
        at.run()
        self.assertEqual(at.selectbox(key="etusivu_vuosi").value, VUOSI)

    def test_vuodenvaihteen_jalkeen_ensimmainen_valinta_tarttuu(self) -> None:
        self.lisaa(f"{VUOSI - 1}-03-10")
        at = self.avaa()
        at.session_state["etusivu_vuosi_tanaan"] = VUOSI - 1
        at.selectbox(key="etusivu_vuosi").select(VUOSI - 1).run()
        self.assertEqual(at.selectbox(key="etusivu_vuosi").value, VUOSI - 1)
        at.run()
        self.assertEqual(at.selectbox(key="etusivu_vuosi").value, VUOSI - 1)

    def test_jalleenmyyjien_maarat(self) -> None:
        self.lisaa(f"{VUOSI}-01-31", 40, kanava="jalleenmyynti")  # ei liitetty jälleenmyyjään
        for i in range(12):
            tietokanta.luo_jalleenmyyja(f"Kauppa {i:02d}", None)
            if i == 0:
                teksti = self.tekstit(self.avaa())
                self.assertIn("Kauppa 00", teksti)
                self.assertNotIn("Lisäksi", teksti)
        for i, jm in enumerate(tietokanta.hae_jalleenmyyjat()):
            self.lisaa(f"{VUOSI}-01-31", 120 - 10 * i, kanava="jalleenmyynti", jalleenmyyja_id=jm["id"])
        tyhjenna_valimuisti()
        teksti = self.tekstit(self.avaa())
        # Rajaus koskee korttia; viimeisimmissä myynneissä näkyvät muidenkin nimet
        lista = next(osa for osa in teksti.split("\n") if osa.startswith('<div class="jm-vuosi">'))
        self.assertIn("Kauppa 07", lista)
        self.assertNotIn("Kauppa 08", lista)
        self.assertIn("Lisäksi 4 muuta, yhteensä 100,00 €.", teksti)  # 40 + 30 + 20 + 10
        self.assertIn(f"Yhteensä 820,00 € vuonna {VUOSI}.", teksti)
        self.assertIn("Mukana 40,00 € myyntiä, jota ei ole liitetty jälleenmyyjään.", teksti)

    def test_vertailuselite_ja_kanavan_tarkenteet(self) -> None:
        tietokanta.luo_jalleenmyyja("Galleria <A>", None)
        jm = tietokanta.hae_jalleenmyyjat()[0]["id"]
        for vuosi in (VUOSI - 1, VUOSI):
            self.lisaa(f"{vuosi}-03-31", 100, kanava="jalleenmyynti", jalleenmyyja_id=jm)
        tietokanta.luo_tapahtuma("Joulumessut", f"{VUOSI}-01-01", f"{VUOSI}-01-02", None, None)
        tapahtuma = tietokanta.hae_tapahtumat()[0]["id"]
        self.lisaa(f"{VUOSI}-01-01", 30, kanava="messut", tapahtuma_id=tapahtuma)
        at = self.avaa()
        teksti = self.tekstit(at)
        self.assertIn(f"{VUOSI - 1}: 100 €", teksti)  # ei prosenttia, mutta summa näkyy
        selite = "kunkin viimeisimpään tilityskuukauteen asti."
        self.assertIn(selite, teksti)
        self.assertIn("Jälleenmyynti, Galleria &lt;A&gt;", teksti)
        self.assertIn("Messut, Joulumessut", teksti)
        at.selectbox(key="etusivu_vuosi").select(VUOSI - 1).run()
        self.assertNotIn(selite, self.tekstit(at))

    def test_korjaa_kirjaukset_avaa_rajatun_myynnit_sivun(self) -> None:
        self.lisaa(f"{VUOSI}-02-10", 120, alv_kanta=None)
        self.lisaa(f"{VUOSI}-02-11", 80)
        self.lisaa(f"{VUOSI}-05-10", 30, alv_kanta=None)
        at = self.avaa()
        at.selectbox(key="etusivu_alv_jakso").select("q1").run()
        self.assertIn("120,00 € myyntiä ilman ALV-kantaa.", self.tekstit(at))
        at.button(key="etusivu_korjaa_alv").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.date_input(key="myynnit_alku").value, date(VUOSI, 1, 1))
        self.assertEqual(at.date_input(key="myynnit_loppu").value, date(VUOSI, 3, 31))
        self.assertEqual(at.session_state["myynnit_alv"], ["ei"])
        self.assertEqual(at.session_state["myynnit_kanavat"], list(KANAVA_NIMET))
        self.assertIn("1 riviä, yhteensä 120,00 €", self.tekstit(at))

    def test_nayta_vuoden_myynnit(self) -> None:
        self.lisaa(f"{VUOSI}-12-31", 70)
        at = self.avaa()
        at.button(key="etusivu_nayta_myynnit").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.date_input(key="myynnit_loppu").value, date(VUOSI, 12, 31))
        self.assertIn("1 riviä, yhteensä 70,00 €", self.tekstit(at))

    def test_vanha_kuukausitavoite_sailyy_kannassa(self) -> None:
        tietokanta.aseta_asetus("kuukausitavoite", "5000.0")
        self.lisaa(f"{VUOSI}-01-10")
        self.assertNotIn("avoite", self.tekstit(self.avaa()))
        self.assertEqual(tietokanta.hae_asetus("kuukausitavoite"), "5000.0")

    def test_tunnistamaton_paivamaara_kerrotaan(self) -> None:
        self.lisaa("roskaa")
        self.assertIn("1 myyntirivi ei näy missään vuodessa", self.tekstit(self.avaa()))

    def test_epakelvot_vuodet_eivat_kaada(self) -> None:
        for pvm in ("0001-01-01", "1899-05-05", "9999-12-31"):
            self.lisaa(pvm, 1000)
        teksti = self.tekstit(self.avaa())
        self.assertIn("3 myyntiriviä ei näy missään vuodessa", teksti)
        self.assertNotIn("1 000,00 €", teksti)

        self.lisaa(f"{VUOSI}-01-10", 70)
        self.lisaa("2100-01-01", 5)
        tyhjenna_valimuisti()
        at = self.avaa()
        self.assertEqual(at.selectbox(key="etusivu_vuosi").options, ["2100", str(VUOSI)])
        self.assertIn("70,00 €", self.tekstit(at))
        at.selectbox(key="etusivu_vuosi").select(2100).run()
        at.button(key="etusivu_nayta_myynnit").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.date_input(key="myynnit_loppu").value, PVM_MAX)

    # --- Lisää myynti ---

    def _tallenna_myynti(self, at: AppTest) -> str:
        at.text_input(key="lisaa_myynti_tuote").input("Muki")
        at.text_input(key="lisaa_myynti_summa").input("12,50")
        next(b for b in at.button if b.label == "Lisää myynti").click().run()
        self.assertFalse(at.exception)
        return at.success[0].value.replace("\\", "")  # md_teksti lisää kenoviivat

    def test_lisaysviesti_kertoo_paivan_ja_vuoden(self) -> None:
        self.lisaa(f"{VUOSI - 1}-03-10")
        at = self.avaa()
        paiva = muotoile_pvm(date.today().isoformat())
        viesti = self._tallenna_myynti(at)
        self.assertIn(f"lisätty {paiva} (", viesti)
        self.assertNotIn("Se näkyy", viesti)

        at.selectbox(key="etusivu_vuosi").select(VUOSI - 1).run()
        self.assertIn(f"Se näkyy vuoden {VUOSI} luvuissa.", self._tallenna_myynti(at))
        self.assertEqual(at.selectbox(key="etusivu_vuosi").value, VUOSI - 1)

    def test_lisaysviesti_tapahtumalle(self) -> None:
        tietokanta.luo_tapahtuma("Messu", f"{VUOSI - 2}-05-01", f"{VUOSI - 2}-05-02", None, None)
        at = self.avaa()
        at.selectbox(key="lisaa_myynti_kanava").select("messut").run()
        tapahtuma = next(s for s in at.selectbox if s.label == "Tapahtuma")
        tapahtuma.select(tietokanta.hae_tapahtumat()[0]["id"]).run()
        viesti = self._tallenna_myynti(at)
        self.assertIn(f'lisätty 1.5.{VUOSI - 2} tapahtumaan "Messu" (', viesti)
        self.assertIn(f"Se näkyy vuoden {VUOSI - 2} luvuissa.", viesti)
        self.assertEqual(at.selectbox(key="etusivu_vuosi").value, VUOSI)


class JalleenmyyjatSivuTest(EtusivuPohja):
    def setUp(self) -> None:
        super().setUp()
        for nimi in ("Alfa", "Beeta"):
            tietokanta.luo_jalleenmyyja(nimi, None)
        self.alfa, self.beeta = (j["id"] for j in tietokanta.hae_jalleenmyyjat())

    def _tilitys(self, jid: int, pvm: str, summa: float) -> None:
        self.lisaa(pvm, summa, kanava="jalleenmyynti", jalleenmyyja_id=jid)

    @staticmethod
    def _osion_valinta(at: AppTest):
        return next(s for s in at.selectbox if s.label == "Jälleenmyyjä")

    def test_tama_vuosi_sama_vertailu_kuin_etusivulla(self) -> None:
        # Alfa on tilittänyt vain tammikuun: vertailu tammikuuhun, ei koko vuoteen
        self._tilitys(self.alfa, f"{VUOSI - 1}-01-31", 100)
        self._tilitys(self.alfa, f"{VUOSI - 1}-12-31", 500)
        self._tilitys(self.alfa, f"{VUOSI}-01-31", 150)
        at = self.avaa()
        self.assertIn(muotoile_muutos(50.0), self.tekstit(at))
        at.switch_page("naytot/2_Jalleenmyyjat.py").run()
        at.segmented_control(key="jm_jakso").select("Tämä vuosi").run()
        self.assertFalse(at.exception)
        teksti = self.tekstit(at)
        self.assertIn(muotoile_muutos(50.0), teksti)
        self.assertIn(
            f"vertailu vuoteen {VUOSI - 1} kunkin viimeisimpään tilityskuukauteen asti.", teksti
        )

    def test_kirjaa_tilitys_avaa_osion(self) -> None:
        self._tilitys(self.alfa, f"{VUOSI}-01-31", 100)
        at = self.avaa()
        at.button(key="etusivu_kirjaa_tilitys").click().run()
        self.assertFalse(at.exception)
        self.assertTrue(at.session_state["tilitys_osio"])
        self.assertIn("Tallenna tilitys", [b.label for b in at.button])

    def test_osio_oletuksena_suljettu(self) -> None:
        at = AppTest.from_file(str(SOVELLUS), default_timeout=60).run()
        at.switch_page("naytot/2_Jalleenmyyjat.py").run()
        self.assertFalse(at.session_state["tilitys_osio"])

    def test_tuplavaroitus_osion_jalleenmyyjasta(self) -> None:
        edellinen_vuosi, edellinen_kk = oletus_tilityskuukausi(date.today())
        self._tilitys(self.beeta, f"{edellinen_vuosi}-{edellinen_kk:02d}-28", 100)
        at = self.avaa()
        at.switch_page("naytot/2_Jalleenmyyjat.py").run()
        self.assertEqual(len(at.warning), 0)  # Alfa valittuna
        self._osion_valinta(at).select(self.beeta).run()
        self.assertIn("Tälle kuukaudelle on jo kirjattu 1 riviä", at.warning[0].value)
        # Sivun muu valinta ei muutu
        self.assertEqual(at.session_state["jalleenmyyja_valinta"], self.alfa)

    def test_tilitys_osion_jalleenmyyjalle(self) -> None:
        at = self.avaa()
        at.session_state["tilitys_osio"] = True
        at.switch_page("naytot/2_Jalleenmyyjat.py").run()
        rivi = {"tuote": "Muki", "alv_kanta": ALV_KANNAT["lahjatavara"], "maara": "1", "summa": "12,50"}
        # Editorin syöttö ei onnistu AppTestissä, joten syötetyt rivit korvataan.
        # Vain Alfan editorissa on rivi: valinnan vaihto ei saa siirtää sitä Beetalle.
        def editori(df, key, **_):
            return pd.DataFrame([rivi]) if key.startswith(f"tilitys_{self.alfa}_") else df

        def tallenna() -> None:
            next(b for b in at.button if b.label == "Tallenna tilitys").click().run()
            self.assertFalse(at.exception)

        with mock.patch("streamlit.data_editor", editori):
            at.run()
            self._osion_valinta(at).select(self.beeta).run()
            tallenna()
            self.assertEqual(tietokanta.hae_kaikki(), [])
            self._osion_valinta(at).select(self.alfa).run()
            tallenna()
        self.assertEqual([r["jalleenmyyja_id"] for r in tietokanta.hae_kaikki()], [self.alfa])
        self.assertIn("jälleenmyyjälle Alfa", at.success[0].value)
        self.assertTrue(at.session_state["tilitys_osio"])

    def test_ei_jalleenmyyjia(self) -> None:
        for jid in (self.alfa, self.beeta):
            tietokanta.poista_jalleenmyyja(jid)
        self.lisaa(f"{VUOSI}-01-10")
        at = self.avaa()
        at.button(key="etusivu_kirjaa_tilitys").click().run()
        self.assertFalse(at.exception)
        self.assertIn("Ei vielä jälleenmyyjiä.", self.tekstit(at))


if __name__ == "__main__":
    unittest.main()
