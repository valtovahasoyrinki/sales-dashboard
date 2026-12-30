"""Yksikkötestit common/ui.py:n muotoilufunktioille.

Aja: venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import logging
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Streamlit varoittaa puuttuvasta ajoympäristöstä @st.cache_data-koristelussa;
# tuonti ei muuten tee mitään (ei tietokantayhteyttä).
logging.getLogger("streamlit").setLevel(logging.ERROR)

import pandas as pd  # noqa: E402

from common.ui import (  # noqa: E402
    huomio_html,
    muotoile_alv_kanta,
    muotoile_pvm,
    muutos_pilleri_html,
    rakenna_alv_erittely_html,
    rakenna_jalleenmyyjakortit_html,
    rakenna_pylvaskaavio,
    rakenna_sparkline_svg,
    rakenna_taulukko_html,
)


class MuotoilePvmTest(unittest.TestCase):
    def test_iso_pvm(self) -> None:
        self.assertEqual(muotoile_pvm("2026-09-01"), "1.9.2026")

    def test_pvm_ja_kellonaika(self) -> None:
        self.assertEqual(muotoile_pvm("2026-05-02 14:33:00"), "2.5.2026")

    def test_tunnistamaton_palautetaan_sellaisenaan(self) -> None:
        for arvo in ["2026-09-1x", "garbage", "", "<b>x</b>"]:
            with self.subTest(arvo=arvo):
                self.assertEqual(muotoile_pvm(arvo), arvo)

    def test_none_ei_nosta(self) -> None:
        self.assertEqual(muotoile_pvm(None), "None")


class SparklineTest(unittest.TestCase):
    def test_tyhja(self) -> None:
        self.assertEqual(rakenna_sparkline_svg([]), "")

    def test_nollat_tasainen_pohja(self) -> None:
        svg = rakenna_sparkline_svg([0.0] * 12, leveys=120, korkeus=32)
        self.assertIn('points="3.0,29.0', svg)
        self.assertIn('aria-label="', svg)
        pisteet = svg.split('points="')[1].split('"')[0].split()
        self.assertEqual({p.split(",")[1] for p in pisteet}, {"29.0"})

    def test_viimeinen_piste(self) -> None:
        svg = rakenna_sparkline_svg([0, 5, 10])
        self.assertIn('<circle cx="117.0" cy="3.0"', svg)

    def test_yksi_arvo(self) -> None:
        self.assertIn("<circle", rakenna_sparkline_svg([4.0]))


def _kortti(**muutokset) -> dict:
    kortti = {
        "id": 1, "nimi": "Kauppa", "sijainti": None, "summa": 0.0, "rivit": 0, "kpl": 0,
        "eur_per_kpl": None, "vertailu_summa": None, "muutos_pct": None,
        "alv": {"taide": 0.0, "lahjatavara": 0.0, None: 0.0}, "sparkline": [0.0] * 12,
        "viimeisin_kk": None, "sinulle_arvio": None,
    }
    kortti.update(muutokset)
    return kortti


class JalleenmyyjakortitHtmlTest(unittest.TestCase):
    def test_escape(self) -> None:
        html = rakenna_jalleenmyyjakortit_html([_kortti(nimi="<b>X</b>", sijainti="A & B")])
        self.assertNotIn("<b>X</b>", html)
        self.assertIn("&lt;b&gt;X&lt;/b&gt;", html)
        self.assertIn("A &amp; B", html)

    def test_tilat(self) -> None:
        html = rakenna_jalleenmyyjakortit_html([_kortti()])
        self.assertIn("Ei vielä tilityksiä", html)
        self.assertIn("Ei vertailutietoa", html)
        self.assertNotIn("Ei määritelty", html)

        html = rakenna_jalleenmyyjakortit_html([_kortti(
            viimeisin_kk=(2026, 6),
            muutos_pct=-12.34, alv={"taide": 5.0, "lahjatavara": 0.0, None: 1.0}, summa=6.0,
        )])
        self.assertIn("Viimeisin tilitys: kesäkuu 2026", html)
        self.assertNotIn("uuttuu", html)
        self.assertIn("−12,3 % vs. edellinen jakso", html)
        self.assertIn("Ei määritelty", html)


class TaulukkoHtmlTest(unittest.TestCase):
    def test_alv_sarake(self) -> None:
        df = pd.DataFrame([
            {"pvm": "2026-09-01", "kanava_nimi": "Messut", "tuote": "A", "kategoria": None,
             "summa": 1.0, "alv_kanta": "taide"},
            {"pvm": "2026-09-01", "kanava_nimi": "Messut", "tuote": "B", "kategoria": None,
             "summa": 1.0, "alv_kanta": None},
        ])
        html = rakenna_taulukko_html(df)
        self.assertIn("<th>ALV</th>", html)
        self.assertIn(">13,5 %<", html)
        self.assertNotIn("Kategoria", html)  # yhdelläkään rivillä ei ole kategoriaa
        self.assertEqual(html.count("<td"), 2 * html.count("<th>") + 2)  # + summasarake
        df.loc[0, "kategoria"] = "<b>Korut</b>"
        html = rakenna_taulukko_html(df)
        self.assertIn("<th>Kategoria</th>", html)
        self.assertIn("&lt;b&gt;Korut", html)
        self.assertEqual(muotoile_alv_kanta("lahjatavara"), "25,5 %")
        self.assertEqual(muotoile_alv_kanta(None), "—")


class AlvErittelyHtmlTest(unittest.TestCase):
    def test_yhteensa_ja_puuttuvat(self) -> None:
        erittely = [
            {"kanta": "taide", "nimi": "Taide 13,5 %", "summa": 100.0, "rivit": 1,
             "osuus_pct": 80.0, "vero_arvio": 11.89, "veroton_arvio": 88.11},
            {"kanta": None, "nimi": "Ei määritelty", "summa": 25.0, "rivit": 1,
             "osuus_pct": 20.0, "vero_arvio": None, "veroton_arvio": None},
        ]
        html = rakenna_alv_erittely_html(erittely)
        self.assertIn("125,00 €", html)
        self.assertIn("11,89 €", html)
        self.assertIn("—", html)
        self.assertIn("11,89 €*", html)
        self.assertIn("88,11 €*", html)

    def test_ei_tahtea_ilman_maarittelematonta(self) -> None:
        erittely = [{"kanta": "taide", "nimi": "Taide 13,5 %", "summa": 100.0, "rivit": 1,
                     "osuus_pct": 100.0, "vero_arvio": 11.89, "veroton_arvio": 88.11}]
        self.assertNotIn("*", rakenna_alv_erittely_html(erittely))


class PylvaskaavioTest(unittest.TestCase):
    def test_osuus_ja_kpl(self) -> None:
        data = pd.DataFrame({"nimi": ["A", "B"], "summa": [3.0, 1.0]})
        spec = rakenna_pylvaskaavio(data, "nimi", arvo_muoto="kpl", nayta_osuus=True).to_dict()
        tekstit = {r["summa_teksti"] for r in spec["datasets"][next(iter(spec["datasets"]))]}
        self.assertEqual(tekstit, {"3 kpl (75 %)", "1 kpl (25 %)"})

    def test_oletus_ennallaan(self) -> None:
        data = pd.DataFrame({"nimi": ["A"], "summa": [1234.5]})
        spec = rakenna_pylvaskaavio(data, "nimi").to_dict()
        tekstit = {r["summa_teksti"] for r in spec["datasets"][next(iter(spec["datasets"]))]}
        self.assertEqual(tekstit, {"1 234,50 €"})

    def test_autosize_ja_lajittelu(self) -> None:
        # Vain leveys sovitetaan (ei "Dropping fit-y" -varoitusta) ja jokaisen
        # kerroksen y-lajittelu on sama (ei "conflicting sort" -varoitusta).
        data = pd.DataFrame({"nimi": ["A", "B"], "summa": [3.0, 1.0]})
        spec = rakenna_pylvaskaavio(data, "nimi").to_dict()
        self.assertEqual(spec["autosize"]["type"], "fit-x")
        lajittelut = [k["encoding"]["y"]["sort"] for k in spec["layer"]]
        self.assertTrue(lajittelut)
        for lajittelu in lajittelut:
            self.assertEqual(lajittelu["op"], "min")
            self.assertEqual(lajittelu["order"], "descending")


class TokenivaritTest(unittest.TestCase):
    """HTML-rakentajien värit ovat v2-tokenien arvoja (literaalit, ei vakioita)."""

    @staticmethod
    def _varit(html: str) -> set[str]:
        return {v.upper() for v in re.findall(r"#[0-9A-Fa-f]{6}", html)}

    def test_sparkline_aksenttivari(self) -> None:
        self.assertEqual(self._varit(rakenna_sparkline_svg([1, 2])), {"#26703A"})

    def test_alv_erittely_tokenivarit(self) -> None:
        erittely = [
            {"kanta": kanta, "nimi": nimi, "summa": 1.0, "rivit": 1, "osuus_pct": 33.3,
             "vero_arvio": None, "veroton_arvio": None}
            for kanta, nimi in [("taide", "Taide"), ("lahjatavara", "Lahja"), (None, "Ei")]
        ]
        self.assertEqual(
            self._varit(rakenna_alv_erittely_html(erittely)),
            {"#26703A", "#C9781F", "#8F8B83"},
        )


class MuutosPilleriTest(unittest.TestCase):
    def test_positiivinen(self) -> None:
        html = muutos_pilleri_html(12.34)
        self.assertIn('class="muutos-pilleri positive"', html)
        self.assertIn("nuoli-ylos", html)
        self.assertNotIn("nuoli-alas", html)
        self.assertIn("+12,3 %", html)

    def test_negatiivinen(self) -> None:
        html = muutos_pilleri_html(-5)
        self.assertIn('class="muutos-pilleri negative"', html)
        self.assertIn("nuoli-alas", html)
        self.assertNotIn("nuoli-ylos", html)
        self.assertIn("\u22125,0 %", html)

    def test_nolla_ja_pyoristyy_nollaan_neutraali(self) -> None:
        for arvo in (0, -0.04):
            with self.subTest(arvo=arvo):
                html = muutos_pilleri_html(arvo)
                self.assertIn('class="muutos-pilleri neutral"', html)
                self.assertNotIn("<svg", html)
                self.assertIn("0,0 %", html)
                self.assertNotIn("\u2212", html)

    def test_puuttuva_arvo_tyhja(self) -> None:
        for arvo in (None, float("nan"), float("inf"), float("-inf")):
            with self.subTest(arvo=arvo):
                self.assertEqual(muutos_pilleri_html(arvo), "")

    def test_yli_999(self) -> None:
        html = muutos_pilleri_html(15484.0)
        self.assertIn("yli +999 %", html)
        self.assertIn("positive", html)

    def test_nuoli_svg_ei_emojia(self) -> None:
        html = muutos_pilleri_html(3.0) + muutos_pilleri_html(-3.0)
        self.assertEqual(html.count('aria-hidden="true"'), 2)
        self.assertEqual(html.count('focusable="false"'), 2)
        self.assertIn('stroke="currentColor"', html)
        for merkki in "\u2191\u2193\u25b2\u25bc":
            self.assertNotIn(merkki, html)


class HuomioHtmlTest(unittest.TestCase):
    def test_varoitus_escapetus(self) -> None:
        html = huomio_html('<script>alert(1)</script> & "x"')
        self.assertIn('class="huomio huomio-varoitus"', html)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;x&quot;", html)
        self.assertIn('aria-hidden="true"', html)
        self.assertIn('class="huomio-ikoni"', html)

    def test_info_ilman_linkkia(self) -> None:
        html = huomio_html("Tilitykset kirjataan kuun lopussa", tyyppi="info")
        self.assertIn('class="huomio huomio-info"', html)
        self.assertNotIn("<a", html)
        self.assertIn("Tilitykset kirjataan kuun lopussa", html)

    def test_linkin_escapetus(self) -> None:
        html = huomio_html("Otsikko", "Korjaa <kirjaukset>", '/myynnit?a=1&b="x"')
        self.assertIn('href="/myynnit?a=1&amp;b=&quot;x&quot;"', html)
        self.assertIn(">Korjaa &lt;kirjaukset&gt;</a>", html)
        self.assertIn('class="huomio-linkki"', html)

    def test_sallitut_linkit(self) -> None:
        for linkki in ("/Myynnit", "#alv", "https://example.com", " HTTP://example.com"):
            with self.subTest(linkki=linkki):
                self.assertIn("huomio-linkki", huomio_html("O", "L", linkki))

    def test_virheelliset_parametrit(self) -> None:
        for kwargs in (
            {"linkkiteksti": "L", "linkki": "javascript:alert(1)"},
            {"linkkiteksti": "L", "linkki": " JavaScript:alert(1)"},
            {"linkkiteksti": "L", "linkki": "//evil.example"},
            {"linkkiteksti": "L", "linkki": "data:text/html,x"},
            {"tyyppi": "virhe"},
            {"linkkiteksti": "L"},
            {"linkki": "/myynnit"},
        ):
            with self.subTest(**{k: str(v) for k, v in kwargs.items()}):
                with self.assertRaises(ValueError):
                    huomio_html("O", **kwargs)


# --- Etusivun rakentajat ----------------------------------------------------------

from datetime import date  # noqa: E402

from common.mittarit import vuoden_kuukaudet  # noqa: E402
from common.ui import (  # noqa: E402
    ACCENT,
    ALV_VARIT,
    rakenna_jalleenmyyjavuosi_html,
    rakenna_kanavapalkit_html,
    rakenna_tapahtumalista_html,
    rakenna_top_lista_html,
    rakenna_tunnusluvut_html,
    rakenna_variselite_html,
    rakenna_vuosi_html,
    rakenna_vuosikaavio,
    vuosikaavion_varit,
)

_XSS = '<script>alert("x")</script>'


def _tapahtuma(**muutokset) -> dict:
    return {"id": 1, "nimi": "Messut", "alku": date(2026, 5, 3), "loppu": date(2026, 5, 4),
            "tila": "mennyt", "myynti": 400.0, "tulos": None, **muutokset}


class ListaHtmlTest(unittest.TestCase):
    def test_escape(self) -> None:
        for html in [
            rakenna_kanavapalkit_html([(_XSS, 10.0)]),
            rakenna_top_lista_html(pd.DataFrame({"tuote": [_XSS], "arvo": [5.0]})),
            rakenna_jalleenmyyjavuosi_html([_kortti(nimi=_XSS, sijainti=_XSS)], 2026),
            rakenna_variselite_html({_XSS: ACCENT}),
            rakenna_variselite_html({}, viiva=_XSS),
            rakenna_tunnusluvut_html([(_XSS, _XSS, _XSS)]),
            rakenna_tapahtumalista_html([_tapahtuma(nimi=_XSS)], 2026),
        ]:
            with self.subTest(html=html[:40]):
                self.assertNotIn("<script>", html)
                self.assertIn("&lt;script&gt;", html)

    def test_kanavapalkit_suhteessa_maksimiin_ja_nollat(self) -> None:
        html = rakenna_kanavapalkit_html([("A", 200.0), ("B", 50.0)])
        self.assertIn("width:100.000%", html)
        self.assertIn("width:25.000%", html)
        nollat = rakenna_kanavapalkit_html([("A", 0.0)])
        self.assertIn("width:0.000%", nollat)
        self.assertIn("kortti-tyhja", rakenna_kanavapalkit_html([]))

    def test_top_lista_numerot_ja_kpl(self) -> None:
        df = pd.DataFrame({"tuote": ["A", "B"], "arvo": [3.0, 1.0]})
        html = rakenna_top_lista_html(df, "kpl")
        self.assertIn('<span class="top-numero">2</span>', html)
        self.assertIn("3 kpl", html)
        self.assertIn("kortti-tyhja", rakenna_top_lista_html(df.iloc[0:0]))

    def test_ei_pistetta_erottimena(self) -> None:
        html = (
            rakenna_kanavapalkit_html([("A", 1.0)])
            + rakenna_jalleenmyyjavuosi_html([_kortti(sijainti="B")], 2026)
            + rakenna_tapahtumalista_html([_tapahtuma()], 2026)
        )
        self.assertNotIn("·", html)


class VuosiHtmlTest(unittest.TestCase):
    VARIT = {"Taide": ALV_VARIT["taide"]}

    def test_vertailu(self) -> None:
        html = rakenna_vuosi_html(
            2026, 1234.5, {"summa": 5147.2, "muutos_pct": -76.0, "koko_vuosi": False}, self.VARIT, True
        )
        self.assertIn("Myynti 2026 (sis. ALV)", html)
        self.assertIn("1 234,50 €", html)
        self.assertIn("Vuonna 2025 samaan aikaan n. 5 147 €", html)
        self.assertIn("−76,0 %", html)
        self.assertIn("Vuosi 2025", html)

    def test_mennyt_vuosi_ja_tammikuu(self) -> None:
        html = rakenna_vuosi_html(
            2025, 1.0, {"summa": 5.0, "muutos_pct": None, "koko_vuosi": True}, self.VARIT, True
        )
        self.assertIn("Vuonna 2024 yhteensä n. 5 €", html)
        self.assertNotIn("muutos-pilleri", html)

    def test_ilman_vertailua(self) -> None:
        html = rakenna_vuosi_html(2026, 1.0, None, self.VARIT, False)
        self.assertNotIn("2025", html)
        self.assertNotIn("muutos-pilleri", html)


class TunnusluvutHtmlTest(unittest.TestCase):
    def test_tyhja_selite_pois_ja_euro_ei_katkea(self) -> None:
        html = rakenna_tunnusluvut_html([("A", "1", ""), ("B", "2", "yhteensä 1 234 €")])
        self.assertEqual(html.count("tunnusluku-selite"), 1)
        self.assertIn("yhteensä 1\u00a0234\u00a0€", html)


class JalleenmyyjavuosiHtmlTest(unittest.TestCase):
    def test_rivi(self) -> None:
        html = rakenna_jalleenmyyjavuosi_html([
            _kortti(summa=200.0, sinulle_arvio=140.0, muutos_pct=10.0, viimeisin_kk=(2026, 8)),
            _kortti(summa=50.0), _kortti(summa=0.0, sinulle_arvio=0.0),
        ], 2026)
        for osa in ("width:100.000%", "width:25.000%", "width:0.000%", "+10,0 %",
                    "sinulle arvio 140,00 €", "Viimeisin tilitys: elokuu 2026", "Ei vielä tilityksiä"):
            self.assertIn(osa, html)
        self.assertEqual(html.count("sinulle arvio"), 1)
        self.assertNotIn("uuttuu", html)

    def test_vertailusumma_myos_ilman_prosenttia(self) -> None:
        html = rakenna_jalleenmyyjavuosi_html([_kortti(summa=50.0, vertailu_summa=1234.4)], 2026)
        self.assertIn("2025: 1 234 €", html)
        self.assertNotIn("muutos-pilleri", html)
        html = rakenna_jalleenmyyjavuosi_html([_kortti(vertailu_summa=100.0, muutos_pct=5.0)], 2026)
        self.assertLess(html.index("muutos-pilleri"), html.index("2025: 100 €"))
        for summa in (None, 0.0, -5.0):
            html = rakenna_jalleenmyyjavuosi_html([_kortti(vertailu_summa=summa)], 2026)
            self.assertIn('<div class="jm-vuosi-muutos"></div>', html)

    def test_tyhja(self) -> None:
        self.assertIn("Ei vielä jälleenmyyjiä.", rakenna_jalleenmyyjavuosi_html([], 2026))


class TapahtumalistaHtmlTest(unittest.TestCase):
    def test_tilat(self) -> None:
        html = rakenna_tapahtumalista_html([_tapahtuma(tulos=-40.0)], 2026)
        self.assertIn("3.5.–4.5.2026", html)
        self.assertIn("400,00 €", html)
        self.assertIn("tulos −40,00 €", html)
        self.assertIn("negative", html)
        self.assertNotIn("tulos", rakenna_tapahtumalista_html([_tapahtuma()], 2026))
        self.assertIn("Käynnissä", rakenna_tapahtumalista_html([_tapahtuma(tila="kaynnissa")], 2026))
        html = rakenna_tapahtumalista_html([_tapahtuma(tila="tulossa")], 2026)
        self.assertIn("Tulossa", html)
        self.assertNotIn("€", html)

    def test_tyhja(self) -> None:
        self.assertIn("Ei tapahtumia vuonna 2026.", rakenna_tapahtumalista_html([], 2026))


class VuosikaavioTest(unittest.TestCase):
    T = date(2026, 6, 15)

    def _kaavio(self, rivit: list[tuple], ensimmainen: date | None = date(2020, 1, 1)):
        rivit = [{"pvm": p, "summa": s, "alv_kanta": a} for p, s, a in rivit]
        kuukaudet = vuoden_kuukaudet(rivit, 2026, self.T, ensimmainen)
        return rakenna_vuosikaavio(kuukaudet, 2026).to_dict(), kuukaudet

    @staticmethod
    def _merkit(spec: dict) -> list[str]:
        return [k["mark"]["type"] for k in spec["layer"]]

    @staticmethod
    def _data(spec: dict, kerros: int) -> list[dict]:
        return spec["datasets"][spec["layer"][kerros]["data"]["name"]]

    def test_kaksitoista_kuukautta_ja_viivat(self) -> None:
        rivit = [(f"{v}-{k:02d}-10", 100.0 * k, "taide") for v in (2025, 2026) for k in range(1, 13)]
        spec, _ = self._kaavio(rivit)
        self.assertEqual(self._merkit(spec), ["bar", "rule", "rule", "text", "text"])
        self.assertEqual(spec["layer"][0]["encoding"]["x"]["scale"]["domain"], list(range(1, 13)))
        self.assertEqual(spec["layer"][0]["encoding"]["y"]["scale"]["domain"], [0, 1200.0])
        self.assertEqual(len(self._data(spec, 1)), 12)
        self.assertEqual(len(self._data(spec, 3)), 12)  # myös tulevat, joilla on rivejä
        tekstit = {r["kuukausi_teksti"] for r in self._data(spec, 0)}
        self.assertIn("kesäkuu 2026 (kesken)", tekstit)
        self.assertIn("tammikuu 100 €", spec["description"])
        self.assertTrue(spec["config"]["font"].startswith("Montserrat"))
        self.assertIn("view", spec["config"])

    def test_pelkat_nollat_ilman_viime_vuotta(self) -> None:
        spec, kuukaudet = self._kaavio([])
        self.assertEqual(self._merkit(spec), ["bar", "text", "text"])  # ei viivakerrosta
        self.assertEqual([r["teksti"] for r in self._data(spec, 1)], ["0 €"] * 6)
        self.assertEqual(spec["layer"][0]["encoding"]["y"]["scale"]["domain"], [0, 1])
        self.assertEqual(list(vuosikaavion_varit(kuukaudet).values()),
                         [ALV_VARIT["taide"], ALV_VARIT["lahjatavara"]])

    def test_negatiiviset_ja_maarittelematon(self) -> None:
        spec, kuukaudet = self._kaavio(
            [("2026-01-01", 100.0, "taide"), ("2026-01-02", -30.0, None), ("2026-02-02", -50.0, "taide")]
        )
        self.assertEqual(spec["layer"][0]["encoding"]["y"]["scale"]["domain"], [-50.0, 100.0])
        self.assertEqual([r["teksti"] for r in self._data(spec, 1)][:2], ["70 €", "-50 €"])
        vari = spec["layer"][0]["encoding"]["color"]
        self.assertIsNone(vari["legend"])
        self.assertEqual(
            vari["scale"]["range"],
            [ALV_VARIT["taide"], ALV_VARIT["lahjatavara"], ALV_VARIT[None]],
        )
        self.assertIn("Ei määritelty", vuosikaavion_varit(kuukaudet))


if __name__ == "__main__":
    unittest.main()
