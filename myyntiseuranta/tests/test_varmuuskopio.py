"""Testit varmuuskopioinnille ja palautukselle (common/varmuuskopio.py ja
naytot/4_Varmuuskopiot.py) väliaikaisilla kannoilla.

Aja: venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from streamlit.testing.v1 import AppTest  # noqa: E402

from common import tietokanta, varmuuskopio  # noqa: E402
from common.ui import tyhjenna_valimuisti  # noqa: E402

PAIVA = date(2026, 12, 29)
NYT = datetime(2026, 12, 29, 14, 32, 5)
SOVELLUS = Path(__file__).resolve().parent.parent / "app.py"


class VarmuuskopioTestipohja(unittest.TestCase):
    def setUp(self) -> None:
        hakemisto = tempfile.TemporaryDirectory()
        self.addCleanup(hakemisto.cleanup)
        self.juuri = Path(hakemisto.name)
        self.db = self.juuri / "data" / "myynti.db"
        self.icloud = self.juuri / "icloud"
        for kohde, nimi, arvo in (
            (varmuuskopio, "_vienti", varmuuskopio._Vienti()),
            (tietokanta, "DB_POLKU", self.db),
            (varmuuskopio, "ICLOUD_JUURI", self.icloud),
        ):
            korvaus = mock.patch.object(kohde, nimi, arvo)
            korvaus.start()
            self.addCleanup(korvaus.stop)
        # Tekniset virheet tulostuvat stderriin
        stderr = contextlib.redirect_stderr(io.StringIO())
        stderr.__enter__()
        self.addCleanup(stderr.__exit__, None, None, None)

        self.kansio = varmuuskopio.kansio()
        self.assertTrue(self.kansio.is_relative_to(self.juuri))
        tietokanta.luo_taulu()

    def lisaa(self, tuote: str = "Taulu", pvm: str = "2026-12-28") -> None:
        tietokanta.tallenna_manuaalinen(
            tuote, summa=100.0, kanava="ateljee", alv_kanta="taide", pvm=pvm
        )

    def tuotteet(self, polku: Path | None = None) -> list[str]:
        with contextlib.closing(sqlite3.connect(polku or self.db)) as conn:
            return [r[0] for r in conn.execute("SELECT tuote FROM myynnit ORDER BY id")]

    def nimet(self, kansio: Path | None = None) -> list[str]:
        kansio = kansio or self.kansio
        return sorted(p.name for p in kansio.iterdir()) if kansio.exists() else []

    def turvakopiot(self) -> list[Path]:
        return sorted(self.kansio.glob("myynti-ennen-palautusta-*.db"))

    def vioita_indeksi(self) -> None:
        """Rikkoo yhden indeksiavaimen: quick_check ei huomaa, integrity_check huomaa."""
        with contextlib.closing(sqlite3.connect(self.db)) as conn:
            avain = conn.execute(
                "SELECT ulkoinen_id FROM myynnit ORDER BY id LIMIT 1 OFFSET 5"
            ).fetchone()[0].encode()
        ehja = self.db.read_bytes()
        kohta = -1
        while (kohta := ehja.find(avain, kohta + 1)) >= 0:
            data = bytearray(ehja)
            data[kohta + 8] ^= 1
            self.db.write_bytes(data)
            with contextlib.closing(sqlite3.connect(self.db)) as conn:
                if (
                    conn.execute("PRAGMA quick_check").fetchone() == ("ok",)
                    and conn.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                ):
                    return
        self.fail("indeksiä ei saatu rikottua")

    def vioita_tavu(self, kohta: int, arvo: int) -> None:
        data = bytearray(self.db.read_bytes())
        data[kohta] = arvo
        self.db.write_bytes(data)

    def vioita(self, polku: Path | None = None) -> None:
        """Otsake jää ehjäksi, muu sisältö ylikirjoitetaan."""
        polku = polku or self.db
        data = bytearray(polku.read_bytes())
        data[100:] = b"\xa5" * (len(data) - 100)
        polku.write_bytes(data)

    def tee_kopio(self, *tuotteet: str) -> Path:
        """Erillinen palautettava tiedosto, jossa on annetut myynnit."""
        polku = self.juuri / "kopio.db"
        polku.unlink(missing_ok=True)
        with mock.patch.object(tietokanta, "DB_POLKU", polku):
            tietokanta.luo_taulu()
            for tuote in tuotteet:
                self.lisaa(tuote)
        return polku


class VarmuuskopiointiTest(VarmuuskopioTestipohja):
    def test_kopio_syntyy_ja_paivittyy_vain_muutoksesta(self) -> None:
        self.lisaa("A")
        tila = varmuuskopio.varmuuskopioi(PAIVA)
        kopio = self.kansio / "myynti-2026-12-29.db"
        self.assertEqual(tila.tilanne, "ajan_tasalla")
        self.assertEqual(tila.viimeisin.polku, kopio)
        self.assertEqual(self.tuotteet(kopio), ["A"])
        self.assertEqual(kopio.stat().st_mtime_ns, self.db.stat().st_mtime_ns)

        with mock.patch.object(varmuuskopio, "_kopioi_kanta") as kopiointi:
            self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).tilanne, "ajan_tasalla")
        kopiointi.assert_not_called()

        self.lisaa("B")
        varmuuskopio.varmuuskopioi(PAIVA)
        self.assertEqual(self.nimet(), ["myynti-2026-12-29.db"])
        self.assertEqual(self.tuotteet(kopio), ["A", "B"])

    def test_luo_taulu_ei_muuta_kantaa_eika_aiheuta_uutta_kopiota(self) -> None:
        self.lisaa()
        varmuuskopio.varmuuskopioi(PAIVA)
        tietokanta.luo_taulu()
        with mock.patch.object(varmuuskopio, "_kopioi_kanta") as kopiointi:
            varmuuskopio.varmuuskopioi(PAIVA)
        kopiointi.assert_not_called()

    def test_uusi_paiva_tekee_kopion_vain_muuttuneesta(self) -> None:
        self.lisaa("A")
        varmuuskopio.varmuuskopioi(PAIVA)
        seuraava = PAIVA + timedelta(days=1)
        varmuuskopio.varmuuskopioi(seuraava)
        self.assertEqual(self.nimet(), ["myynti-2026-12-29.db"])
        self.lisaa("B")
        varmuuskopio.varmuuskopioi(seuraava)
        self.assertEqual(self.nimet(), ["myynti-2026-12-29.db", "myynti-2026-12-30.db"])
        self.assertEqual(self.tuotteet(self.kansio / "myynti-2026-12-29.db"), ["A"])

    def test_puuttuva_kanta_ei_synny(self) -> None:
        self.db.unlink()
        self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).tilanne, "ei_tietoja")
        self.assertIsNone(varmuuskopio.nykyinen_yhteenveto())
        self.assertFalse(varmuuskopio.icloud_paalla())
        self.assertFalse(self.db.exists())
        self.assertFalse(self.kansio.exists())

    def test_tyhja_kanta_ei_korvaa_kopiota(self) -> None:
        self.lisaa("A")
        varmuuskopio.varmuuskopioi(PAIVA)
        self.db.unlink()
        tietokanta.luo_taulu()
        self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).tilanne, "ei_tietoja")
        self.assertEqual(self.tuotteet(self.kansio / "myynti-2026-12-29.db"), ["A"])

    def test_vioittunut_kanta_ei_korvaa_kopiota(self) -> None:
        self.lisaa("A")
        varmuuskopio.varmuuskopioi(PAIVA)
        for otsake in (True, False):
            with self.subTest(otsake_ehja=otsake):
                self.vioita()
                if not otsake:
                    self.db.write_bytes(b"x" * 8192)
                tila = varmuuskopio.varmuuskopioi(PAIVA)
                self.assertEqual(tila.tilanne, "virhe")
                self.assertTrue(tila.vioittunut)
                self.assertEqual(tila.virhe, varmuuskopio.KANTA_VIOITTUNUT)
                self.assertEqual(tila.viimeisin.polku.name, "myynti-2026-12-29.db")
                self.assertEqual(self.nimet(), ["myynti-2026-12-29.db"])
                self.assertEqual(self.tuotteet(tila.viimeisin.polku), ["A"])

    def test_quick_check_hylkaa_lukukelpoisen_mutta_vioittuneen(self) -> None:
        for i in range(300):
            self.lisaa(f"Tuote {i}")
        varmuuskopio.varmuuskopioi(PAIVA)
        data = bytearray(self.db.read_bytes())
        data[-4096:] = b"\xa5" * 4096  # viimeinen sivu, muut sivut ehjiä
        self.db.write_bytes(data)
        tila = varmuuskopio.varmuuskopioi(PAIVA)
        self.assertTrue(tila.vioittunut)
        self.assertEqual(len(self.tuotteet(tila.viimeisin.polku)), 300)

    @unittest.skipIf(os.geteuid() == 0, "root ohittaa kirjoitusoikeudet")
    def test_kirjoituskelvoton_kansio(self) -> None:
        self.lisaa()
        self.kansio.mkdir()
        self.kansio.chmod(0o500)
        self.addCleanup(self.kansio.chmod, 0o700)
        tila = varmuuskopio.varmuuskopioi(PAIVA)
        self.assertEqual(tila.tilanne, "virhe")
        self.assertFalse(tila.vioittunut)
        self.assertEqual(tila.virhe, varmuuskopio.KOPIOINTI_EI_ONNISTUNUT)
        self.assertEqual(self.nimet(), [])
        # Lataus toimii silti
        self.assertTrue(varmuuskopio.tilannekuva().startswith(varmuuskopio.SQLITE_OTSAKE))

    def test_lukittu_kanta_ei_jumita(self) -> None:
        self.lisaa()
        with (
            mock.patch.object(varmuuskopio, "AIKARAJA", 0.2),
            contextlib.closing(sqlite3.connect(self.db)) as lukitsija,
        ):
            lukitsija.execute("BEGIN EXCLUSIVE")
            alku = time.monotonic()
            tila = varmuuskopio.varmuuskopioi(PAIVA)
            # Rivien laskenta ohitettuna lukko tulee vastaan vasta kopioinnissa
            with (
                mock.patch.object(
                    varmuuskopio, "_lue_nykyinen",
                    return_value=varmuuskopio.Yhteenveto(1, 0, 0, None),
                ),
            ):
                kopioinnissa = varmuuskopio.varmuuskopioi(PAIVA)
            self.assertLess(time.monotonic() - alku, 4)
        for tulos in (tila, kopioinnissa):
            self.assertEqual(tulos.tilanne, "virhe")
            self.assertFalse(tulos.vioittunut)
        self.assertEqual(self.nimet(), [])

    def test_indeksivika_korjataan_kopioon(self) -> None:
        for i in range(300):
            self.lisaa(f"Tuote {i}")
        self.vioita_indeksi()
        ennen = self.db.read_bytes()
        tila = varmuuskopio.varmuuskopioi(PAIVA)
        self.assertEqual(tila.tilanne, "ajan_tasalla")
        for lahde in (tila.viimeisin.polku, varmuuskopio.tilannekuva()):
            self.assertEqual(varmuuskopio.tutki(lahde).myynteja, 300)
        self.assertEqual(self.db.read_bytes(), ennen)
        varmuuskopio.palauta(self.tee_kopio("K1"), NYT)
        self.assertEqual(varmuuskopio.tutki(self.turvakopiot()[0]).myynteja, 300)

    def test_vioittuminen_huomataan_vaikka_muokkausaika_on_sama(self) -> None:
        self.lisaa()
        varmuuskopio.varmuuskopioi(PAIVA)
        aika = self.db.stat().st_mtime_ns
        self.vioita()
        os.utime(self.db, ns=(aika, aika))
        self.assertTrue(varmuuskopio.varmuuskopioi(PAIVA).vioittunut)

    def test_lukukelvoton_kanta_tunnistetaan_ja_voi_palauttaa(self) -> None:
        self.lisaa("Tuote")
        varmuuskopio.varmuuskopioi(PAIVA)
        kopio = self.kansio / "myynti-2026-12-29.db"
        ehja = self.db.read_bytes()
        for nimi, kohta, arvo in (
            ("vain luettava otsake", 18, 9),
            ("tuntematon muoto", 47, 9),
            ("rakenteen teksti", ehja.find(b"AUTOINCREMENT") + 4, 0xC9),
            ("sarakkeen nimi", ehja.find(b"summa REAL"), ord("z")),
            ("rivin teksti", ehja.rfind(b"Tuote") + 2, 0xEF),
        ):
            with self.subTest(nimi=nimi):
                self.db.write_bytes(ehja)
                self.vioita_tavu(kohta, arvo)
                tila = varmuuskopio.varmuuskopioi(PAIVA)
                self.assertTrue(tila.vioittunut)
                self.assertEqual(tila.virhe, varmuuskopio.KANTA_VIOITTUNUT)
                self.assertIsNone(varmuuskopio.nykyinen_yhteenveto())
                varmuuskopio.palauta(kopio, NYT)
                self.assertEqual(self.tuotteet(), ["Tuote"])
                self.assertFalse(varmuuskopio.varmuuskopioi(PAIVA).vioittunut)

    def test_kadonnut_tai_tyhjentynyt_kanta(self) -> None:
        paivakopio = self.kansio / "myynti-2026-12-29.db"
        for tapa in ("puuttuva", "nolla tavua", "rivitön"):
            with self.subTest(tapa=tapa):
                for tiedosto in [self.db, *self.kansio.glob("*.db")]:
                    tiedosto.unlink(missing_ok=True)
                tietokanta.luo_taulu()
                self.assertIsNone(varmuuskopio.varmuuskopioi(PAIVA).ilmoitus)
                self.lisaa("A")
                self.lisaa("B")
                varmuuskopio.varmuuskopioi(PAIVA)
                self.db.unlink()
                if tapa == "nolla tavua":
                    self.db.touch()
                elif tapa == "rivitön":
                    tietokanta.luo_taulu()
                for _ in range(3):  # säilytetään vain kerran
                    tila = varmuuskopio.varmuuskopioi(PAIVA)
                    self.assertEqual(tila.tilanne, "ei_tietoja")
                    self.assertEqual(tila.ilmoitus, varmuuskopio.TIEDOT_PUUTTUVAT)
                tietokanta.luo_taulu()
                self.lisaa("Uusi")
                self.assertIsNone(varmuuskopio.varmuuskopioi(PAIVA).ilmoitus)
                self.assertEqual(self.tuotteet(paivakopio), ["Uusi"])
                (turva,) = self.turvakopiot()
                self.assertEqual(self.tuotteet(turva), ["A", "B"])

    def test_vanhat_valiaikaistiedostot_siivotaan(self) -> None:
        self.kansio.mkdir()
        vanhat = [".myynti-1.tmp", ".myynti-x.tmp", "myynti-1.tmp", ".myynti-1.tmp2"]
        for nimi in [*vanhat, ".myynti-2.tmp"]:
            (self.kansio / nimi).touch()
        for nimi in vanhat:
            os.utime(self.kansio / nimi, (1, 1))
        self.lisaa()
        varmuuskopio.varmuuskopioi(PAIVA)
        self.assertEqual(
            self.nimet(), sorted([*vanhat[1:], ".myynti-2.tmp", "myynti-2026-12-29.db"])
        )

    def test_levy_taynna(self) -> None:
        self.lisaa()
        virhe = OSError(28, "No space left on device")
        with mock.patch.object(varmuuskopio, "_kopioi_kanta", side_effect=virhe):
            self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).virhe, varmuuskopio.LEVY_TAYNNA)


class PoistettavatTest(unittest.TestCase):
    def test_30_uusinta_ja_kuukausittaiset(self) -> None:
        paivat = [date(2026, 9, 1) + timedelta(days=i) for i in range(120)]  # 1.9.–29.12.
        nimet = [f"myynti-{p.isoformat()}.db" for p in paivat]
        sailyvat = set(nimet) - set(varmuuskopio.poistettavat(nimet))
        odotetut = set(nimet[-30:]) | {
            "myynti-2026-09-30.db", "myynti-2026-10-31.db", "myynti-2026-11-30.db",
        }
        self.assertEqual(sailyvat, odotetut)

    def test_turvakopiot_erikseen(self) -> None:
        turvat = [f"myynti-ennen-palautusta-2026-12-05-12{p:02d}00.db" for p in range(1, 14)]
        turvat.insert(0, "myynti-ennen-palautusta-2026-12-04-120000.db")
        paivat = [f"myynti-2026-12-{p:02d}.db" for p in range(1, 31)]
        self.assertEqual(
            # Jokaisen päivän ensimmäinen säilyy kymmenen uusimman lisäksi
            sorted(varmuuskopio.poistettavat(turvat + paivat)), turvat[2:4]
        )

    def test_vieraat_nimet_eivat_koskaan_mukana(self) -> None:
        vieraat = [
            "myynti.db", "myynti-varmuuskopio-2026-10-04.db", "myynti-2026-13-45.db",
            "myynti-2026-12-29 2.db", "myynti-2026-12-29.db\n", ".myynti-1.tmp",
            "myynti-ennen-palautusta-2026-12-29-996099.db",
        ]
        paivat = [f"myynti-2025-01-{p:02d}.db" for p in range(1, 32)]
        with (
            mock.patch.object(varmuuskopio, "PAIVAKOPIOITA", 0),
            mock.patch.object(varmuuskopio, "TURVAKOPIOITA", 0),
        ):
            tulos = varmuuskopio.poistettavat(vieraat + paivat)
        self.assertEqual(sorted(tulos), paivat[:-1])

    def test_juuri_kirjoitettua_ei_poisteta(self) -> None:
        with tempfile.TemporaryDirectory() as hakemisto:
            kansio = Path(hakemisto)
            for p in range(1, 32):
                (kansio / f"myynti-2026-12-{p:02d}.db").touch()
            varmuuskopio._karsi(kansio, "paiva", {"myynti-2026-12-01.db"})
            self.assertTrue((kansio / "myynti-2026-12-01.db").exists())


class IcloudTest(VarmuuskopioTestipohja):
    def setUp(self) -> None:
        super().setUp()
        self.icloud.mkdir()
        self.lisaa("A")

    def _oma(self) -> Path:
        return self.icloud / "Myyntiseuranta" / tietokanta.hae_asetus("icloud_kansio")

    def test_oletuksena_pois(self) -> None:
        self.assertTrue(varmuuskopio.icloud_saatavilla())
        self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).icloud, "pois")
        self.assertEqual(self.nimet(self.icloud), [])

    def test_kopio_omaan_alikansioon(self) -> None:
        muu = self.icloud / "Myyntiseuranta" / "Mac-toinen"
        muu.mkdir(parents=True)
        for i in range(1, 32):
            (muu / f"myynti-2020-01-{i:02d}.db").write_bytes(b"vieras")
        muun_nimet = self.nimet(muu)
        varmuuskopio.aseta_icloud(True)
        self.assertRegex(tietokanta.hae_asetus("icloud_kansio"), r"^Mac-[0-9a-f]{6}$")
        tila = varmuuskopio.varmuuskopioi(PAIVA)
        self.assertEqual(tila.icloud, "ajan_tasalla")
        self.assertEqual(self.nimet(self._oma()), ["myynti-2026-12-29.db"])
        self.assertEqual(self.tuotteet(self._oma() / "myynti-2026-12-29.db"), ["A"])
        self.assertEqual(self.nimet(muu), muun_nimet)

        # iCloud voi pyöristää muokkausajan: samaa kopiota ei silti viedä uudelleen
        os.utime(self._oma() / "myynti-2026-12-29.db", (1, 1))
        with mock.patch.object(varmuuskopio.shutil, "copyfile") as kopiointi:
            self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).icloud, "ajan_tasalla")
        kopiointi.assert_not_called()

        sijainnit = [k.sijainti for k in varmuuskopio.listaa_kopiot(True)]
        self.assertEqual(sijainnit, ["icloud_muu"] * 31 + ["mac"]
                         if sijainnit[0] == "icloud_muu" else ["mac"] + ["icloud_muu"] * 31)
        self.assertEqual({k.sijainti for k in varmuuskopio.listaa_kopiot(False)}, {"mac"})
        (self.kansio / "myynti-2026-12-29.db").unlink()
        self.assertIn("icloud", {k.sijainti for k in varmuuskopio.listaa_kopiot(True)})

    def test_tunnus_sailyy_kun_kopiointi_otetaan_pois(self) -> None:
        varmuuskopio.aseta_icloud(True)
        tunnus = tietokanta.hae_asetus("icloud_kansio")
        varmuuskopio.aseta_icloud(False)
        self.assertFalse(varmuuskopio.icloud_paalla())
        varmuuskopio.aseta_icloud(True)
        self.assertEqual(tietokanta.hae_asetus("icloud_kansio"), tunnus)

    def test_puuttuva_icloud_ei_esta_paikallista(self) -> None:
        varmuuskopio.aseta_icloud(True)
        self.icloud.rmdir()
        tila = varmuuskopio.varmuuskopioi(PAIVA)
        self.assertEqual((tila.tilanne, tila.icloud), ("ajan_tasalla", "virhe"))
        self.assertEqual(tila.icloud_virhe, varmuuskopio.ICLOUD_EI_ONNISTUNUT)
        self.assertEqual(self.nimet(), ["myynti-2026-12-29.db"])
        self.assertFalse(self.icloud.exists())

    def test_hidas_vienti_ei_pysayta_sivua(self) -> None:
        varmuuskopio.aseta_icloud(True)
        jatka = threading.Event()
        self.addCleanup(jatka.set)
        aito = varmuuskopio._vie_icloudiin

        def _hidas(*args) -> None:
            jatka.wait(30)
            aito(*args)

        with (
            mock.patch.object(varmuuskopio, "ICLOUD_ODOTUS", 0.05),
            mock.patch.object(varmuuskopio, "_vie_icloudiin", side_effect=_hidas) as vienti,
        ):
            alku = time.monotonic()
            self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).icloud, "kesken")
            self.lisaa("B")
            tila = varmuuskopio.varmuuskopioi(PAIVA)
            self.assertEqual((tila.tilanne, tila.icloud), ("ajan_tasalla", "kesken"))
            self.assertEqual(vienti.call_count, 1)
            varmuuskopio.aseta_icloud(False)
            self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).icloud, "pois")
            varmuuskopio.aseta_icloud(True)
            self.assertLess(time.monotonic() - alku, 3)
            jatka.set()
            varmuuskopio._vienti.saie.join(5)
        self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).icloud, "ajan_tasalla")
        self.assertEqual(self.tuotteet(self._oma() / "myynti-2026-12-29.db"), ["A", "B"])

    def test_epaonnistunut_vienti_yritetaan_myohemmin_uudelleen(self) -> None:
        varmuuskopio.aseta_icloud(True)
        with mock.patch.object(
            varmuuskopio, "_vie_icloudiin", side_effect=PermissionError(1, "x")
        ) as vienti:
            for _ in range(3):
                tila = varmuuskopio.varmuuskopioi(PAIVA)
                self.assertEqual((tila.tilanne, tila.icloud), ("ajan_tasalla", "virhe"))
                self.assertEqual(tila.ilmoitus, varmuuskopio.ICLOUD_EI_ONNISTUNUT)
            self.assertEqual(vienti.call_count, 1)
            with mock.patch.object(varmuuskopio, "ICLOUD_UUSI_YRITYS", 0):
                varmuuskopio.varmuuskopioi(PAIVA)
            self.assertEqual(vienti.call_count, 2)
        varmuuskopio.aseta_icloud(True)  # kytkin yrittää heti
        self.assertEqual(varmuuskopio.varmuuskopioi(PAIVA).icloud, "ajan_tasalla")

    def test_vioittuneen_kannan_icloud_kopiot_ilman_koneen_tunnusta(self) -> None:
        varmuuskopio.aseta_icloud(True)
        varmuuskopio.varmuuskopioi(PAIVA)
        self.db.write_bytes(b"\xa5" * 8192)
        self.assertIsNone(varmuuskopio.icloud_paalla())
        self.assertEqual(
            sorted(k.sijainti for k in varmuuskopio.listaa_kopiot(True)), ["icloud", "mac"]
        )

    def test_lataamattomat_paikkamerkit(self) -> None:
        varmuuskopio.aseta_icloud(True)
        varmuuskopio.varmuuskopioi(PAIVA)
        (self._oma() / ".myynti-2026-12-01.db.icloud").touch()
        (self._oma() / ".muu.db.icloud").touch()
        self.assertEqual(varmuuskopio.icloudissa_lataamatta(), 1)


class PalautusTest(VarmuuskopioTestipohja):
    def test_polusta_ja_tavuista_seka_peruminen(self) -> None:
        kopio = self.tee_kopio("K1", "K2")
        for lahde in (kopio, kopio.read_bytes()):
            with self.subTest(tyyppi=type(lahde).__name__):
                self.db.unlink()
                tietokanta.luo_taulu()
                self.lisaa("Nykyinen")
                aiemmat = set(self.turvakopiot())
                self.assertEqual(varmuuskopio.tutki(lahde).myynteja, 2)
                self.assertEqual(self.tuotteet(), ["Nykyinen"])

                yhteenveto = varmuuskopio.palauta(lahde, NYT)
                self.assertEqual(yhteenveto.myynteja, 2)
                self.assertEqual(yhteenveto.viimeisin_myynti, "2026-12-28")
                self.assertEqual(self.tuotteet(), ["K1", "K2"])
                (turva,) = set(self.turvakopiot()) - aiemmat
                self.assertEqual(self.tuotteet(turva), ["Nykyinen"])

                varmuuskopio.palauta(turva, NYT)
                self.assertEqual(self.tuotteet(), ["Nykyinen"])

    def test_hylkaykset_eivat_muuta_kantaa(self) -> None:
        self.lisaa("Nykyinen")
        ennen = self.db.read_bytes()

        vieras = self.juuri / "vieras.db"
        with contextlib.closing(sqlite3.connect(vieras)) as conn:
            conn.execute("CREATE TABLE muu (id INTEGER)")
            conn.commit()
        with_trigger = self.tee_kopio("K1")
        with contextlib.closing(sqlite3.connect(with_trigger)) as conn:
            conn.execute(
                "CREATE TRIGGER t AFTER INSERT ON myynnit BEGIN DELETE FROM myynnit; END"
            )
            conn.commit()
        triggeri = with_trigger.read_bytes()
        ehja = self.tee_kopio(*(f"K{i}" for i in range(300))).read_bytes()

        for nimi, data, viesti in (
            ("teksti", b"tuote;summa\n", varmuuskopio.EI_VARMUUSKOPIO),
            ("tyhjä", b"", varmuuskopio.EI_VARMUUSKOPIO),
            ("katkaistu", ehja[: len(ehja) // 2], varmuuskopio.KOPIO_VIOITTUNUT),
            ("vieras", vieras.read_bytes(), varmuuskopio.EI_VARMUUSKOPIO),
            ("triggeri", triggeri, varmuuskopio.EI_VARMUUSKOPIO),
            ("rivitön", self.tee_kopio().read_bytes(), varmuuskopio.KOPIO_TYHJA),
            ("puuttuva", self.juuri / "ei-ole.db", varmuuskopio.KOPIO_EI_AVAUDU),
        ):
            for funktio in (varmuuskopio.tutki, varmuuskopio.palauta):
                with self.subTest(nimi=nimi, funktio=funktio.__name__):
                    with self.assertRaises(varmuuskopio.VarmuuskopioVirhe) as virhe:
                        funktio(data)
                    self.assertEqual(str(virhe.exception), viesti)
                    self.assertEqual(self.db.read_bytes(), ennen)
        self.assertEqual(self.nimet(), [])

    def test_avausvirheen_teksti_on_totta(self) -> None:
        self.lisaa()
        kopio = self.tee_kopio("K1")
        icloud = self.icloud / "Myyntiseuranta" / "Mac-1" / "myynti-2026-12-01.db"
        for lahde, virhe, viesti in (
            (kopio, PermissionError(1, "x"), varmuuskopio.KOPIO_EI_AVAUDU),
            (icloud, PermissionError(1, "x"), varmuuskopio.KOPIO_EI_AVAUDU_ICLOUD),
            (icloud, OSError(28, "x"), varmuuskopio.LEVY_TAYNNA_AVAUS),
        ):
            for funktio in (varmuuskopio.tutki, varmuuskopio.palauta):
                with (
                    self.subTest(viesti=viesti, funktio=funktio.__name__),
                    mock.patch.object(varmuuskopio.shutil, "copyfile", side_effect=virhe),
                    self.assertRaises(varmuuskopio.VarmuuskopioVirhe) as nostettu,
                ):
                    funktio(lahde)
                self.assertEqual(str(nostettu.exception), viesti)
        with mock.patch.object(
            varmuuskopio.tempfile, "TemporaryDirectory", side_effect=OSError(28, "x")
        ):
            for funktio, viesti in (
                (lambda: varmuuskopio.tutki(b"x"), varmuuskopio.LEVY_TAYNNA_AVAUS),
                (varmuuskopio.tilannekuva, varmuuskopio.LEVY_TAYNNA),
            ):
                with self.assertRaises(varmuuskopio.VarmuuskopioVirhe) as nostettu:
                    funktio()
                self.assertEqual(str(nostettu.exception), viesti)

    def test_vanha_skeema_migroituu(self) -> None:
        vanha = self.juuri / "vanha.db"
        with contextlib.closing(sqlite3.connect(vanha)) as conn:
            conn.executescript(
                """
                CREATE TABLE myynnit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, pvm TEXT NOT NULL,
                    kanava TEXT NOT NULL, lahde TEXT NOT NULL, ulkoinen_id TEXT,
                    maksutapa TEXT, kategoria TEXT, tuote TEXT,
                    maara INTEGER NOT NULL DEFAULT 1, summa REAL NOT NULL, lisatty TEXT NOT NULL
                );
                CREATE TABLE jalleenmyyjat (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, nimi TEXT NOT NULL,
                    sijainti TEXT, luotu TEXT NOT NULL
                );
                INSERT INTO myynnit (pvm, kanava, lahde, tuote, summa, lisatty)
                VALUES ('2026-01-02', 'ateljee', 'kasin', 'Vanha', 5, '2026-01-02');
                INSERT INTO jalleenmyyjat (nimi, luotu) VALUES ('Kauppa', '2026-01-02');
                """
            )
        alkuperainen = vanha.read_bytes()
        varmuuskopio.palauta(vanha, NYT)
        self.assertIsNone(tietokanta.hae_kaikki()[0]["alv_kanta"])
        self.assertIsNone(tietokanta.hae_jalleenmyyjat()[0]["provisio_pct"])
        self.assertEqual(vanha.read_bytes(), alkuperainen)

    def test_virhe_missa_tahansa_vaiheessa_jattaa_rivit(self) -> None:
        self.lisaa("Nykyinen")
        kopio = self.tee_kopio("K1")
        aito = varmuuskopio._kopioi_kanta

        def _lopullinen_epaonnistuu(lahde: Path, kohde: Path) -> None:
            if kohde == self.db:
                raise sqlite3.OperationalError("disk I/O error")
            aito(lahde, kohde)

        for nimi, korvaus, viesti in (
            ("turvakopio",
             mock.patch.object(varmuuskopio, "_luo_kopio", side_effect=OSError(28, "täynnä")),
             varmuuskopio.TURVAKOPIO_EI_ONNISTUNUT),
            ("migraatio",
             mock.patch.object(tietokanta, "luo_taulu", side_effect=sqlite3.OperationalError("x")),
             varmuuskopio.PALAUTUS_EI_ONNISTUNUT),
            ("kirjoitus",
             mock.patch.object(varmuuskopio, "_kopioi_kanta", _lopullinen_epaonnistuu),
             varmuuskopio.PALAUTUS_EI_ONNISTUNUT),
        ):
            with self.subTest(nimi=nimi):
                with korvaus, self.assertRaises(varmuuskopio.VarmuuskopioVirhe) as virhe:
                    varmuuskopio.palauta(kopio, NYT)
                self.assertEqual(str(virhe.exception), viesti)
                self.assertEqual(self.tuotteet(), ["Nykyinen"])

    def test_lukittu_kanta_keskeyttaa(self) -> None:
        self.lisaa("Nykyinen")
        kopio = self.tee_kopio("K1")
        with (
            mock.patch.object(varmuuskopio, "AIKARAJA", 0.2),
            contextlib.closing(sqlite3.connect(self.db)) as lukitsija,
        ):
            lukitsija.execute("BEGIN IMMEDIATE")  # lukeminen onnistuu, kirjoitus ei
            with self.assertRaises(varmuuskopio.VarmuuskopioVirhe) as virhe:
                varmuuskopio.palauta(kopio, NYT)
        self.assertEqual(str(virhe.exception), varmuuskopio.PALAUTUS_EI_ONNISTUNUT)
        self.assertEqual(self.tuotteet(), ["Nykyinen"])
        self.assertEqual(sorted(p.name for p in self.db.parent.iterdir()),
                         ["Varmuuskopiot", "myynti.db"])

    def test_icloud_asetukset_sailyvat(self) -> None:
        kopio = self.tee_kopio("K1")
        with mock.patch.object(tietokanta, "DB_POLKU", kopio):
            tietokanta.aseta_asetus("icloud_kansio", "Mac-vieras")
            tietokanta.aseta_asetus("kuukausitavoite", "500")
        self.lisaa("Nykyinen")
        varmuuskopio.aseta_icloud(True)
        tunnus = tietokanta.hae_asetus("icloud_kansio")
        varmuuskopio.palauta(kopio, NYT)
        self.assertTrue(varmuuskopio.icloud_paalla())
        self.assertEqual(tietokanta.hae_asetus("icloud_kansio"), tunnus)
        self.assertEqual(tietokanta.hae_asetus("kuukausitavoite"), "500")

    def test_vioittuneen_paalle(self) -> None:
        kopio = self.tee_kopio("K1")
        with mock.patch.object(tietokanta, "DB_POLKU", kopio):
            varmuuskopio.aseta_icloud(True)
        self.lisaa("Nykyinen")
        self.vioita()
        vioittunut = self.db.read_bytes()

        with (
            mock.patch.object(varmuuskopio, "_kopioi_kanta", side_effect=OSError(5, "x")),
            self.assertRaises(varmuuskopio.VarmuuskopioVirhe),
        ):
            varmuuskopio.palauta(kopio, NYT)
        self.assertEqual(self.db.read_bytes(), vioittunut)

        varmuuskopio.palauta(kopio, NYT)
        self.assertEqual(self.tuotteet(), ["K1"])
        self.assertFalse(varmuuskopio.icloud_paalla())
        self.assertIsNone(tietokanta.hae_asetus("icloud_kansio"))
        talteen = self.db.parent / "myynti-vioittunut-2026-12-29-143205.db"
        self.assertEqual(talteen.read_bytes(), vioittunut)

    def test_puuttuvan_paalle(self) -> None:
        kopio = self.tee_kopio("K1")
        self.db.unlink()
        with (
            mock.patch.object(varmuuskopio, "_kopioi_kanta", side_effect=OSError(5, "x")),
            self.assertRaises(varmuuskopio.VarmuuskopioVirhe),
        ):
            varmuuskopio.palauta(kopio, NYT)
        self.assertFalse(self.db.exists())
        varmuuskopio.palauta(kopio, NYT)
        self.assertEqual(self.tuotteet(), ["K1"])
        self.assertEqual(self.turvakopiot(), [])

    def _riko(self, tapa: str) -> None:
        if tapa == "vioittunut":
            self.vioita()
        else:
            self.db.unlink()
            if tapa == "tyhjä":
                tietokanta.luo_taulu()

    def test_paivan_kopio_sailyy_kun_nykyista_ei_voi_kopioida(self) -> None:
        uudet = [f"Uusi {i}" for i in range(5)]
        vanha = self.tee_kopio("Vanha").read_bytes()
        paivakopio = self.kansio / "myynti-2026-12-29.db"
        for tapa in ("vioittunut", "tyhjä", "puuttuva"):
            for lahde, odotettu in ((vanha, ["Vanha"]), (paivakopio, uudet)):
                with self.subTest(tapa=tapa, oma_paivakopio=lahde is paivakopio):
                    for tiedosto in [self.db, *self.kansio.glob("*.db")]:
                        tiedosto.unlink(missing_ok=True)
                    tietokanta.luo_taulu()
                    for tuote in uudet:
                        self.lisaa(tuote)
                    varmuuskopio.varmuuskopioi(PAIVA)
                    self._riko(tapa)

                    varmuuskopio.palauta(lahde, NYT)
                    varmuuskopio.varmuuskopioi(PAIVA)
                    self.assertEqual(self.tuotteet(), odotettu)
                    self.assertEqual(self.tuotteet(paivakopio), odotettu)
                    (turva,) = self.turvakopiot()
                    self.assertEqual(self.tuotteet(turva), uudet)

    def test_paivan_kopion_sailytys_epaonnistuu(self) -> None:
        self.lisaa("Uusi")
        varmuuskopio.varmuuskopioi(PAIVA)
        kopio = self.tee_kopio("Vanha")
        self.vioita()
        ennen = self.db.read_bytes()
        with (
            mock.patch.object(varmuuskopio, "_kopioi_tiedosto", side_effect=OSError(28, "x")),
            self.assertRaises(varmuuskopio.VarmuuskopioVirhe) as virhe,
        ):
            varmuuskopio.palauta(kopio, NYT)
        self.assertEqual(str(virhe.exception), varmuuskopio.TURVAKOPIO_EI_ONNISTUNUT)
        self.assertEqual(self.db.read_bytes(), ennen)

    def test_palautettua_turvakopiota_ei_karsita(self) -> None:
        self.lisaa("Nykyinen")
        self.kansio.mkdir()
        data = self.tee_kopio("Vanha").read_bytes()
        turvat = [
            self.kansio / f"myynti-ennen-palautusta-2026-12-29-10{p:02d}00.db"
            for p in range(11)
        ]
        for turva in turvat:
            turva.write_bytes(data)
        varmuuskopio.palauta(turvat[1], NYT)
        varmuuskopio.varmuuskopioi(PAIVA)
        self.assertTrue(turvat[1].exists())
        # Seuraava palautus karsii ylimääräiset, mutta ei päivän ensimmäistä
        varmuuskopio.palauta(turvat[5], NYT + timedelta(minutes=1))
        self.assertEqual(len(self.turvakopiot()), 11)
        self.assertTrue(turvat[0].exists())
        self.assertFalse(turvat[1].exists())

    def test_luo_taulu_polulla_ei_koske_kantaan(self) -> None:
        self.db.unlink()
        muu = self.juuri / "muu" / "toinen.db"
        tietokanta.luo_taulu(muu)
        self.assertTrue(muu.exists())
        self.assertFalse(self.db.exists())


class SivuTest(VarmuuskopioTestipohja):
    def setUp(self) -> None:
        super().setUp()
        tyhjenna_valimuisti()
        self.addCleanup(tyhjenna_valimuisti)

    def _avaa(self) -> AppTest:
        at = AppTest.from_file(str(SOVELLUS), default_timeout=60).run()
        return at.switch_page("naytot/4_Varmuuskopiot.py").run()

    @staticmethod
    def _vahvista_palautus(at: AppTest) -> None:
        """AppTest ei aja dialogia fragmenttina: avauspainike painetaan samalla ajolla."""
        at.button(key="palauta_kopio").click()
        at.button(key="palautus_vahvista").click().run()

    @staticmethod
    def _tekstit(at: AppTest) -> str:
        return "\n".join(e.value for e in [*at.markdown, *at.caption, *at.error, *at.success])

    def test_terve_kanta_ja_palautus(self) -> None:
        self.lisaa("A")
        at = self._avaa()
        self.assertFalse(at.exception)
        self.assertIn("Varmuuskopio on ajan tasalla.", self._tekstit(at))
        self.assertFalse(at.sidebar.markdown)
        self.assertFalse(at.toggle)  # iCloud Drivea ei ole

        kopio = varmuuskopio.listaa_kopiot(False)[0]
        self.assertEqual(self.tuotteet(kopio.polku), ["A"])
        vanha = self.kansio / "myynti-2026-01-01.db"
        vanha.write_bytes(self.tee_kopio("K1", "K2").read_bytes())
        # Sama muokkausaika kuin toisella kopiolla: valinnan on silti osuttava oikeaan
        aika = kopio.polku.stat().st_mtime_ns
        os.utime(vanha, ns=(aika + 1, aika + 1))
        at.session_state["palautettava_kopio"] = str(vanha)
        at.session_state["poista_rivi"] = 1
        at.run()
        at.button(key="palauta_kopio").click().run()
        self.assertIn("Kopiossa: 2 myyntiä, viimeisin 28.12.2026.", self._tekstit(at))
        self._vahvista_palautus(at)
        self.assertFalse(at.exception)
        self.assertEqual(self.tuotteet(), ["K1", "K2"])
        self.assertIn("Varmuuskopio palautettu: 2 myyntiä.", self._tekstit(at))
        self.assertNotIn("poista_rivi", at.session_state)

    def test_tyhja_kanta(self) -> None:
        at = self._avaa()
        self.assertFalse(at.exception)
        self.assertIn("Ei vielä varmuuskopioitavaa.", self._tekstit(at))
        self.assertIn("Ei vielä varmuuskopioita.", self._tekstit(at))

    def test_kaikki_sivut_kestavat_lukukelvottoman_kannan(self) -> None:
        self.lisaa("Tuote")
        varmuuskopio.varmuuskopioi()
        self.vioita_tavu(self.db.read_bytes().rfind(b"Tuote") + 2, 0xEF)
        at = AppTest.from_file(str(SOVELLUS), default_timeout=60).run()
        for sivu in ("1_Tapahtumat", "2_Jalleenmyyjat", "3_Myynnit", "4_Varmuuskopiot"):
            at.switch_page(f"naytot/{sivu}.py").run()
            with self.subTest(sivu=sivu):
                self.assertFalse(at.exception)
                self.assertEqual(self._tekstit(at).count(varmuuskopio.KANTA_VIOITTUNUT), 1)

    def test_kadonneet_tiedot_ilmoitetaan_estamatta_kayttoa(self) -> None:
        self.lisaa("A")
        varmuuskopio.varmuuskopioi()
        self.db.unlink()
        at = AppTest.from_file(str(SOVELLUS), default_timeout=60).run()
        self.assertFalse(at.exception)
        self.assertEqual(self._tekstit(at).count(varmuuskopio.TIEDOT_PUUTTUVAT), 1)
        self.assertIn("Lisää myynti", [b.label for b in at.button])
        at.switch_page("naytot/4_Varmuuskopiot.py").run()
        self.assertEqual(self._tekstit(at).count(varmuuskopio.TIEDOT_PUUTTUVAT), 1)
        self.assertNotIn("Ei vielä varmuuskopioitavaa", self._tekstit(at))

    def test_vioittunut_kanta_nayttaa_icloud_kopiot(self) -> None:
        self.icloud.mkdir()
        self.lisaa("A")
        varmuuskopio.aseta_icloud(True)
        varmuuskopio.varmuuskopioi()
        for polku in self.kansio.iterdir():
            polku.unlink()
        self.db.write_bytes(b"\xa5" * 8192)
        at = self._avaa()
        self.assertFalse(at.exception)
        self.assertRegex(at.selectbox[0].options[0], r"\(iCloud\)$")
        for teksti in ("vain tällä Macilla", "ota iCloud-kopiointi", "ota ensin iCloud"):
            self.assertNotIn(teksti, self._tekstit(at))

    def test_icloud_vienti_kesken(self) -> None:
        self.icloud.mkdir()
        self.lisaa("A")
        varmuuskopio.aseta_icloud(True)
        jatka = threading.Event()
        self.addCleanup(jatka.set)
        with (
            mock.patch.object(varmuuskopio, "ICLOUD_ODOTUS", 0.05),
            mock.patch.object(varmuuskopio, "_vie_icloudiin", side_effect=lambda *a: jatka.wait(30)),
        ):
            at = self._avaa()
            self.assertIn("iCloud-kopiota tallennetaan.", self._tekstit(at))
            at.toggle[0].set_value(False).run()
            self.assertFalse(varmuuskopio.icloud_paalla())
            self.assertFalse(at.exception)

    def test_vioittunut_kanta(self) -> None:
        self.icloud.mkdir()
        self.lisaa("A")
        varmuuskopio.varmuuskopioi()
        self.vioita()
        etusivu = AppTest.from_file(str(SOVELLUS), default_timeout=60).run()
        self.assertFalse(etusivu.exception)
        self.assertEqual(self._tekstit(etusivu).count(varmuuskopio.KANTA_VIOITTUNUT), 1)
        self.assertEqual(len(etusivu.get("page_link")), 1)
        self.assertFalse(etusivu.sidebar.markdown)

        at = self._avaa()
        self.assertFalse(at.exception)
        self.assertEqual(self._tekstit(at).count(varmuuskopio.KANTA_VIOITTUNUT), 1)
        self.assertFalse(at.toggle)
        at.button(key="palauta_kopio").click().run()
        self._vahvista_palautus(at)
        self.assertFalse(at.exception)
        self.assertEqual(self.tuotteet(), ["A"])
        self.assertIn("Tämän päivän aiempi varmuuskopio löytyy", self._tekstit(at))
        self.assertIn("Tarkista, onko iCloud-kopiointi päällä.", self._tekstit(at))
        self.assertEqual(len(self.turvakopiot()), 1)

    def test_icloud_kytkin(self) -> None:
        self.icloud.mkdir()
        self.lisaa("A")
        at = self._avaa()
        self.assertFalse(at.toggle[0].value)
        at.toggle[0].set_value(True).run()
        self.assertFalse(at.exception)
        self.assertTrue(at.toggle[0].value)
        self.assertIn("iCloud-kopio on tallennettu", self._tekstit(at))
        at.toggle[0].set_value(False).run()
        self.assertFalse(varmuuskopio.icloud_paalla())


if __name__ == "__main__":
    unittest.main()
