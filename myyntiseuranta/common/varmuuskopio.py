"""Tietokannan automaattinen varmuuskopio ja palautus (ei Streamlit-riippuvuutta).

Päiväkopiot (myynti-VVVV-KK-PP.db) ja ennen palautusta otetut turvakopiot
tallentuvat kannan viereen kansioon Varmuuskopiot ja halutessa iCloud Driveen.
Kopion muokkausaika on kannan muokkausaika, joten siitä näkee, onko kanta
muuttunut viimeisimmän kopion jälkeen.
"""

from __future__ import annotations

import errno
import os
import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

# Moduulina, jotta DB_POLKU luetaan aina ajon aikana (testit korvaavat sen)
from common import tietokanta

ICLOUD_JUURI = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs"
ICLOUD_KANSIO_NIMI = "Myyntiseuranta"

PAIVAKOPIO = re.compile(r"^myynti-(\d{4}-\d{2}-\d{2})\.db$", re.ASCII)
TURVAKOPIO = re.compile(
    r"^myynti-ennen-palautusta-(\d{4}-\d{2}-\d{2})-(\d{6})\.db$", re.ASCII
)
PAIVAKOPIOITA = 30
TURVAKOPIOITA = 10
VALIAIKAINEN = re.compile(r"^\.myynti-\d+\.tmp$", re.ASCII)

# Asetukset, jotka kuuluvat tälle Macille eivätkä vaihdu palautuksessa
KONEASETUKSET = ("icloud_kopiointi", "icloud_kansio")

AIKARAJA = 5  # sekuntia: lukitun kannan odotus
ICLOUD_ODOTUS = 0.5  # sekuntia: nopea iCloud-vienti ehtii valmiiksi samalla ajolla
ICLOUD_UUSI_YRITYS = 30  # sekuntia epäonnistuneen viennin jälkeen
SQLITE_OTSAKE = b"SQLite format 3\x00"
# Alkuperäiset sarakkeet: myöhemmin lisätyt syntyvät luo_taulu()-migraatiossa
TAULUT = {
    "myynnit": {
        "id", "pvm", "kanava", "lahde", "ulkoinen_id", "maksutapa", "kategoria",
        "tuote", "maara", "summa", "lisatty",
    },
    "tapahtumat": {
        "id", "nimi", "tyyppi", "alkupvm", "loppupvm", "sijainti", "kulut", "luotu",
    },
    "jalleenmyyjat": {"id", "nimi", "sijainti", "luotu"},
    "asetukset": {"avain", "arvo"},
}

EI_VARMUUSKOPIO = "Tiedosto ei ole Myyntiseurannan varmuuskopio."
KOPIO_VIOITTUNUT = (
    "Varmuuskopio on vioittunut, joten sitä ei voi palauttaa. Valitse toinen kopio."
)
KOPIO_TYHJA = "Varmuuskopiossa ei ole tietoja, joten sitä ei palautettu."
KOPIO_EI_AVAUDU = "Kopiota ei saatu avattua. Yritä uudelleen tai valitse toinen kopio."
KOPIO_EI_AVAUDU_ICLOUD = (
    "Kopiota ei saatu avattua. Jos se on iCloudissa, tarkista internetyhteys "
    "ja yritä uudelleen."
)
TURVAKOPIO_EI_ONNISTUNUT = (
    "Nykyisistä tiedoista ei saatu turvakopiota, joten palautusta ei tehty. "
    "Tietosi ovat ennallaan."
)
PALAUTUS_EI_ONNISTUNUT = "Palautus ei onnistunut. Tietosi ovat ennallaan."
KOPIOINTI_EI_ONNISTUNUT = (
    "Varmuuskopiointi ei onnistunut. Sovellus yrittää automaattisesti uudelleen."
)
LEVY_TAYNNA = "Levytila on loppu, joten varmuuskopiota ei voitu tehdä."
LEVY_TAYNNA_AVAUS = "Levytila on loppu, joten kopiota ei voitu avata."
KANTA_VIOITTUNUT = "Myyntitietokanta on vioittunut. Palauta viimeisin varmuuskopio."
ICLOUD_EI_ONNISTUNUT = (
    "iCloud-kopiota ei voitu tallentaa. Tarkista, että iCloud Drive on käytössä "
    "ja että Myyntiseurannalla on lupa käyttää sitä."
)

TIEDOT_PUUTTUVAT = (
    "Sovelluksessa ei ole myyntejä, mutta varmuuskopioita löytyy. "
    "Voit palauttaa ne Varmuuskopiot-sivulla."
)

# Kopiointi ja palautus eivät saa mennä päällekkäin (useita ikkunoita auki)
_LUKKO = threading.Lock()


class VarmuuskopioVirhe(ValueError):
    """Viesti on valmis suomenkielinen teksti käyttäjälle."""


class KantaVioittunut(Exception):
    """Nykyistä kantaa ei voi lukea tai käyttää."""


@dataclass(frozen=True)
class Kopio:
    polku: Path
    hetki: datetime  # päiväkopio: viimeisin muutos, turvakopio: palautuksen hetki
    tyyppi: Literal["paiva", "turva"]
    sijainti: Literal["mac", "icloud", "icloud_muu"]


@dataclass(frozen=True)
class Yhteenveto:
    myynteja: int
    tapahtumia: int
    jalleenmyyjia: int
    viimeisin_myynti: str | None  # VVVV-KK-PP

    @property
    def tyhja(self) -> bool:
        return not (self.myynteja or self.tapahtumia or self.jalleenmyyjia)


@dataclass(frozen=True)
class Tila:
    tilanne: Literal["ajan_tasalla", "ei_tietoja", "virhe"]
    viimeisin: Kopio | None = None  # "ei_tietoja": kopioita on, vaikka kanta on tyhjä
    virhe: str | None = None
    vioittunut: bool = False
    icloud: Literal["pois", "ajan_tasalla", "kesken", "virhe"] = "pois"
    icloud_virhe: str | None = None

    @property
    def ilmoitus(self) -> str | None:
        """Kaikilla sivuilla näytettävä teksti."""
        if self.tilanne == "ei_tietoja" and self.viimeisin is not None:
            return TIEDOT_PUUTTUVAT
        return self.virhe or self.icloud_virhe


# --- SQLite-apurit ----------------------------------------------------------------


def _yhdista(polku: Path, tila: str = "rw") -> sqlite3.Connection:
    """Avaa olemassa olevan kannan (rw ei luo tiedostoa). Ei mode=ro: se ei pysty
    toipumaan kaatumisen jättämästä journalista."""
    return sqlite3.connect(
        f"{polku.absolute().as_uri()}?mode={tila}", uri=True, timeout=AIKARAJA
    )


def _kopioi_kanta(lahde: Path, kohde: Path) -> None:
    """Kopioi kannan SQLiten backup API:lla. Virheessä SQLite peruu muutoksen."""
    alku = time.monotonic()

    def _valvo(tilakoodi: int, _jaljella: int, _yhteensa: int) -> None:
        # Ilman tätä Connection.backup() yrittäisi lukitulla kannalla loputtomasti
        if (
            tilakoodi in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
            and time.monotonic() - alku >= AIKARAJA
        ):
            raise sqlite3.OperationalError("database is locked")

    with closing(_yhdista(lahde)) as mista, closing(_yhdista(kohde, "rwc")) as mihin:
        mista.backup(mihin, progress=_valvo)


def _virhekoodi(virhe: Exception) -> int:
    """SQLiten päävirhekoodi, 0 jos virhe ei tullut SQLitelta."""
    return getattr(virhe, "sqlite_errorcode", 0) & 0xFF


def _on_ohimeneva(virhe: Exception) -> bool:
    """Lukitus tai täysi levy ei tarkoita, että kanta olisi vioittunut."""
    return _virhekoodi(virhe) in (
        sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_FULL
    )


def _on_taulu(conn: sqlite3.Connection, taulu: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (taulu,)
    ).fetchone() is not None


def _sarakkeet_ok(conn: sqlite3.Connection) -> bool:
    return all(
        sarakkeet <= {rivi[1] for rivi in conn.execute(f"PRAGMA table_info({taulu})")}
        for taulu, sarakkeet in TAULUT.items()
        if _on_taulu(conn, taulu)
    )


def _lue_kanta(polku: Path, tarkistus: str = "quick_check") -> Yhteenveto:
    """Tarkistaa kannan ja lukee sen kaikki rivit kuten sovellus: SQLiten oma
    tarkistus ei huomaa esimerkiksi rikkinäistä tekstiä. Puuttuva taulu = 0 riviä."""
    with polku.open("rb") as tiedosto:
        otsake = tiedosto.read(20)
    # Tavut 18-19: kirjoitus- ja lukuversio. Yli 2 tekisi kannasta vain luettavan.
    if otsake and (otsake[:16] != SQLITE_OTSAKE or max(otsake[18:], default=9) > 2):
        raise sqlite3.DatabaseError("viallinen otsake")
    maarat = {}
    viimeisin = None
    with closing(_yhdista(polku)) as conn:
        tulos = conn.execute(f"PRAGMA {tarkistus}").fetchone()
        if tulos != ("ok",):
            raise sqlite3.DatabaseError(f"{tarkistus}: {tulos}")
        if not _sarakkeet_ok(conn):
            raise sqlite3.DatabaseError("sarakkeita puuttuu")
        for taulu in TAULUT:
            maarat[taulu] = (
                sum(1 for _ in conn.execute(f"SELECT * FROM {taulu}"))
                if _on_taulu(conn, taulu) else 0
            )
        if maarat["myynnit"]:
            viimeisin = conn.execute(
                "SELECT MAX(substr(pvm, 1, 10)) FROM myynnit "
                "WHERE pvm GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'"
            ).fetchone()[0]
    return Yhteenveto(
        maarat["myynnit"], maarat["tapahtumat"], maarat["jalleenmyyjat"], viimeisin
    )


def _lue_nykyinen() -> Yhteenveto:
    """Ainoa paikka, jossa päätetään, onko nykyinen kanta vioittunut."""
    try:
        yhteenveto = _lue_kanta(tietokanta.DB_POLKU)
        if not os.access(tietokanta.DB_POLKU, os.W_OK):
            raise PermissionError(errno.EACCES, "kantaan ei voi kirjoittaa")
        return yhteenveto
    except Exception as virhe:
        if _on_ohimeneva(virhe):
            raise
        raise KantaVioittunut(repr(virhe)) from virhe


def _varmista_kopio(polku: Path) -> Yhteenveto:
    """Kopion on läpäistävä integrity_check, muuten sitä ei voisi palauttaa. Pelkkä
    indeksivika korjataan tähän kopioon, ei koskaan nykyiseen kantaan."""
    try:
        return _lue_kanta(polku, "integrity_check")
    except sqlite3.DatabaseError as virhe:
        _kirjaa(virhe)
    # Vasta except-lohkon jälkeen: poikkeus pitäisi keskeytyneen luvun lukkoa yllä
    with closing(_yhdista(polku)) as conn:
        conn.execute("REINDEX")
    return _lue_kanta(polku, "integrity_check")


def _lue_koneasetukset() -> dict[str, str]:
    """KONEASETUKSET nykyisestä kannasta. Puuttuva kanta tai taulu -> {}."""
    if not tietokanta.DB_POLKU.exists():
        return {}
    with closing(_yhdista(tietokanta.DB_POLKU)) as conn:
        if not _on_taulu(conn, "asetukset"):
            return {}
        paikat = ", ".join("?" for _ in KONEASETUKSET)
        return dict(
            conn.execute(
                f"SELECT avain, arvo FROM asetukset WHERE avain IN ({paikat})", KONEASETUKSET
            )
        )


# --- Tiedostoapurit ---------------------------------------------------------------


def _kirjaa(virhe: Exception) -> None:
    """Tekninen virhe stderriin (Mac-sovelluksessa lokitiedostoon)."""
    print(f"Varmuuskopio: {virhe!r}", file=sys.stderr)


def _on_levy_taynna(virhe: Exception) -> bool:
    return (
        _virhekoodi(virhe) == sqlite3.SQLITE_FULL
        or isinstance(virhe, OSError) and virhe.errno in (errno.ENOSPC, errno.EDQUOT)
    )


def _poista(polku: Path) -> None:
    for tiedosto in (polku, Path(f"{polku}-journal")):
        try:
            tiedosto.unlink(missing_ok=True)
        except OSError as virhe:
            _kirjaa(virhe)


def _valiaikainen(kansio_: Path) -> Path:
    return kansio_ / f".myynti-{os.getpid()}.tmp"


def _vapaa_polku(kansio_: Path, alku: str, nyt: datetime) -> Path:
    """<alku>-VVVV-KK-PP-HHMMSS.db, joka ei korvaa aiempaa tiedostoa."""
    while (polku := kansio_ / f"{alku}-{nyt:%Y-%m-%d-%H%M%S}.db").exists():
        nyt += timedelta(seconds=1)
    return polku


def _tunnista(nimi: str) -> tuple[str, datetime] | None:
    """Kopion tyyppi ja nimen aikaleima, tai None jos nimi ei ole kopion nimi."""
    for tyyppi, malli, muoto in (
        ("paiva", PAIVAKOPIO, "%Y-%m-%d"),
        ("turva", TURVAKOPIO, "%Y-%m-%d%H%M%S"),
    ):
        osuma = malli.fullmatch(nimi)
        if osuma:
            try:
                return tyyppi, datetime.strptime("".join(osuma.groups()), muoto)
            except ValueError:
                return None
    return None


def _lue_kansio(kansio_: Path, sijainti: str) -> list[Kopio]:
    """Kansion kopiot uusin ensin. Puuttuva tai lukukelvoton kansio -> []."""
    kopiot = []
    try:
        polut = list(kansio_.iterdir())
    except OSError:
        return []
    for polku in polut:
        tunniste = _tunnista(polku.name)
        if tunniste is None:
            continue
        tyyppi, hetki = tunniste
        if tyyppi == "paiva":
            try:
                hetki = datetime.fromtimestamp(polku.stat().st_mtime)
            except OSError:
                continue
        kopiot.append(Kopio(polku, hetki, tyyppi, sijainti))
    return sorted(kopiot, key=lambda k: k.hetki, reverse=True)


def poistettavat(nimet: list[str]) -> list[str]:
    """Karsittavat kopiot. Säilyvät: 30 uusinta päiväkopiota, jokaisen vanhemman
    kuukauden uusin päiväkopio, 10 uusinta turvakopiota ja jokaisen päivän
    ensimmäinen turvakopio (tila ennen päivän ensimmäistä palautusta).
    Tunnistamattomia nimiä ei palauteta koskaan."""
    paivat, turvat = [], []
    for nimi in nimet:
        tunniste = _tunnista(nimi)
        if tunniste is not None:
            (paivat if tunniste[0] == "paiva" else turvat).append((tunniste[1], nimi))
    paivat.sort(reverse=True)
    turvat.sort(reverse=True)

    kuukauden_uusin: dict[tuple[int, int], str] = {}
    for hetki, nimi in paivat:
        kuukauden_uusin.setdefault((hetki.year, hetki.month), nimi)
    sailyvat = set(kuukauden_uusin.values())
    vanhat = [nimi for _, nimi in paivat[PAIVAKOPIOITA:] if nimi not in sailyvat]
    paivan_ensimmainen = {hetki.date(): nimi for hetki, nimi in turvat}
    sailyvat = set(paivan_ensimmainen.values())
    return vanhat + [nimi for _, nimi in turvat[TURVAKOPIOITA:] if nimi not in sailyvat]


def _karsi(kansio_: Path, tyyppi: str, sailyta: set[str | None]) -> None:
    """Karsii vain juuri kirjoitetun tyypin kopioita: palautettu turvakopio saa
    säilyä myös palautusta seuraavan päiväkopion yli. sailyta = nimet, joita ei
    poisteta (juuri kirjoitettu ja palautettavaksi valittu)."""
    try:
        for nimi in poistettavat([polku.name for polku in kansio_.iterdir()]):
            if _tunnista(nimi)[0] == tyyppi and nimi not in sailyta:
                (kansio_ / nimi).unlink(missing_ok=True)
    except OSError as virhe:
        _kirjaa(virhe)


# --- Varmuuskopiointi -------------------------------------------------------------


def kansio() -> Path:
    return tietokanta.DB_POLKU.parent / "Varmuuskopiot"


def paivan_kopio(paiva: date) -> Path | None:
    """Annetun päivän paikallinen päiväkopio, jos sellainen on."""
    polku = kansio() / f"myynti-{paiva.isoformat()}.db"
    return polku if polku.exists() else None


def _luo_kopio(kohde: Path, mtime_ns: int | None = None) -> None:
    """Kopioi nykyisen kannan. Kohde korvataan vasta, kun kopio on todettu ehjäksi."""
    kohde.parent.mkdir(parents=True, exist_ok=True)
    valiaikainen = _valiaikainen(kohde.parent)
    try:
        _poista(valiaikainen)
        _kopioi_kanta(tietokanta.DB_POLKU, valiaikainen)
        try:
            _varmista_kopio(valiaikainen)
        except (sqlite3.Error, UnicodeError) as virhe:
            if _on_ohimeneva(virhe):
                raise
            raise KantaVioittunut(repr(virhe)) from virhe
        if mtime_ns is not None:
            os.utime(valiaikainen, ns=(mtime_ns, mtime_ns))
        os.replace(valiaikainen, kohde)
    finally:
        _poista(valiaikainen)


def _sailyta_paivakopio(paiva: date, sailyta: set[str | None]) -> None:
    """Päivän kopio talteen turvakopioksi, kun nykyistä kantaa ei voi kopioida tai se
    on tyhjä: seuraava kopiointi kirjoittaisi muuten sen päälle. Sama muokkausaika
    kertoo, että kopio on jo tallessa."""
    lahde = paivan_kopio(paiva)
    if lahde is None:
        return
    mtime_ns = lahde.stat().st_mtime_ns
    if any(
        kopio.tyyppi == "turva" and kopio.polku.stat().st_mtime_ns == mtime_ns
        for kopio in _lue_kansio(kansio(), "mac")
    ):
        return
    nyt = datetime.combine(paiva, datetime.now().time())
    kohde = _vapaa_polku(kansio(), "myynti-ennen-palautusta", nyt)
    _kopioi_tiedosto(lahde, kohde, mtime_ns)
    _karsi(kansio(), "turva", {kohde.name, *sailyta})


def _kopioi_tiedosto(lahde: Path, kohde: Path, mtime_ns: int) -> None:
    valiaikainen = _valiaikainen(kohde.parent)
    try:
        shutil.copyfile(lahde, valiaikainen)
        os.utime(valiaikainen, ns=(mtime_ns, mtime_ns))
        os.replace(valiaikainen, kohde)
    finally:
        _poista(valiaikainen)


def _siivoa_valiaikaiset() -> None:
    """Kesken jääneiden kopiointien jäänteet, joita mikään prosessi ei enää käytä."""
    try:
        for polku in kansio().iterdir():
            if VALIAIKAINEN.fullmatch(polku.name) and time.time() - polku.stat().st_mtime > 3600:
                _poista(polku)
    except OSError:
        pass


def _varmuuskopioi_paikallisesti(tanaan: date) -> Tila:
    db = tietokanta.DB_POLKU
    olemassa = db.exists()
    # Ennen kopiointia: jos kanta muuttuu kesken, seuraava ajo kopioi uudelleen
    mtime_ns = db.stat().st_mtime_ns if olemassa else 0
    # Luetaan joka ajolla: levyvika ei muuta muokkausaikaa
    if not olemassa or _lue_nykyinen().tyhja:
        _sailyta_paivakopio(tanaan, set())
        return Tila("ei_tietoja", next(iter(_lue_kansio(kansio(), "mac")), None))
    for kopio in _lue_kansio(kansio(), "mac"):
        if kopio.tyyppi == "paiva" and kopio.polku.stat().st_mtime_ns == mtime_ns:
            return Tila("ajan_tasalla", kopio)

    _siivoa_valiaikaiset()
    kohde = kansio() / f"myynti-{tanaan.isoformat()}.db"
    _luo_kopio(kohde, mtime_ns)
    _karsi(kansio(), "paiva", {kohde.name})
    hetki = datetime.fromtimestamp(mtime_ns / 1e9)
    return Tila("ajan_tasalla", Kopio(kohde, hetki, "paiva", "mac"))


def varmuuskopioi(tanaan: date | None = None) -> Tila:
    """Tekee kopion, jos kanta on muuttunut viimeisimmästä kopiosta. Ei koskaan
    nosta poikkeusta: virhe on palautetussa tilassa."""
    with _LUKKO:
        try:
            tila = _varmuuskopioi_paikallisesti(tanaan or date.today())
        except Exception as virhe:
            _kirjaa(virhe)
            vioittunut = isinstance(virhe, KantaVioittunut)
            if vioittunut:
                teksti = KANTA_VIOITTUNUT
            elif _on_levy_taynna(virhe):
                teksti = LEVY_TAYNNA
            else:
                teksti = KOPIOINTI_EI_ONNISTUNUT
            paivakopiot = [k for k in _lue_kansio(kansio(), "mac") if k.tyyppi == "paiva"]
            return Tila(
                "virhe", next(iter(paivakopiot), None), virhe=teksti, vioittunut=vioittunut
            )

    if tila.tilanne != "ajan_tasalla" or not icloud_paalla():
        return tila
    icloud = _vie_taustalla(tila.viimeisin.polku)
    return replace(
        tila, icloud=icloud, icloud_virhe=ICLOUD_EI_ONNISTUNUT if icloud == "virhe" else None
    )


# --- iCloud-vienti taustasäikeessä ------------------------------------------------


@dataclass
class _Vienti:
    """Viimeisin iCloud-vienti. Säilyy muistissa, koska iCloud voi pyöristää
    tiedoston muokkausajan: pelkkä vertailu tiedostoon kirjoittaisi sen aina uudelleen."""
    saie: threading.Thread | None = None
    viety: tuple[Path, int] | None = None  # kopio ja sen muokkausaika
    virhe_hetki: float | None = None


_vienti = _Vienti()
_VIENTI_LUKKO = threading.Lock()


def _vie_icloudiin(kopio: Path, mtime_ns: int, tunnus: str | None) -> None:
    """Kopioi valmiin tiedoston tämän Macin iCloud-kansioon, jos se on muuttunut."""
    # Juurta ei luoda itse: puuttuva juuri tarkoittaa, ettei iCloud Drive ole käytössä
    if not tunnus or not ICLOUD_JUURI.is_dir():
        raise FileNotFoundError(errno.ENOENT, "iCloud Drive ei ole käytettävissä")
    oma = ICLOUD_JUURI / ICLOUD_KANSIO_NIMI / tunnus
    oma.mkdir(parents=True, exist_ok=True)
    kohde = oma / kopio.name
    if kohde.exists() and kohde.stat().st_mtime_ns == mtime_ns:
        return
    _kopioi_tiedosto(kopio, kohde, mtime_ns)
    _karsi(oma, "paiva", {kohde.name})


def _vie_taustalla(kopio: Path) -> str:
    """Käynnistää viennin tarvittaessa ja kertoo sen tilan. iCloud voi olla hidas tai
    odottaa käyttäjän lupaa, joten sivu ei jää odottamaan sitä."""
    vienti = _vienti

    def _aja(avain: tuple[Path, int], tunnus: str | None) -> None:
        try:
            _vie_icloudiin(*avain, tunnus)
            vienti.viety, vienti.virhe_hetki = avain, None
        except Exception as virhe:
            _kirjaa(virhe)
            vienti.virhe_hetki = time.monotonic()

    def _kesken() -> str:
        # Uusintayrityksen aikana näytetään edelleen edellinen virhe
        return "kesken" if vienti.virhe_hetki is None else "virhe"

    try:
        avain = (kopio, kopio.stat().st_mtime_ns)
        tunnus = _lue_koneasetukset().get("icloud_kansio")
    except (OSError, sqlite3.Error) as virhe:
        _kirjaa(virhe)
        return "virhe"
    with _VIENTI_LUKKO:
        if vienti.saie is not None and vienti.saie.is_alive():
            return _kesken()
        if vienti.viety == avain:
            return "ajan_tasalla"
        if (
            vienti.virhe_hetki is not None
            and time.monotonic() - vienti.virhe_hetki < ICLOUD_UUSI_YRITYS
        ):
            return "virhe"
        saie = threading.Thread(target=_aja, args=(avain, tunnus), daemon=True)
        vienti.saie = saie
        saie.start()
    saie.join(ICLOUD_ODOTUS)
    if saie.is_alive():
        return _kesken()
    return "ajan_tasalla" if vienti.viety == avain else "virhe"


def tilannekuva() -> bytes:
    """Eheä kopio nykyisestä kannasta tavuina (lataus selaimeen). Tehdään temp-
    kansiossa, joten se toimii, vaikka varmuuskopiokansioon ei voisi kirjoittaa."""
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tyokansio:
            kohde = Path(tyokansio) / "tilannekuva.db"
            _kopioi_kanta(tietokanta.DB_POLKU, kohde)
            _varmista_kopio(kohde)
            return kohde.read_bytes()
    except Exception as virhe:
        _kirjaa(virhe)
        teksti = LEVY_TAYNNA if _on_levy_taynna(virhe) else KOPIOINTI_EI_ONNISTUNUT
        raise VarmuuskopioVirhe(teksti) from virhe


# --- iCloud -----------------------------------------------------------------------


def icloud_saatavilla() -> bool:
    """Vain juurikansion olemassaolo: sisältöä ei lueta ennen käyttäjän valintaa,
    koska macOS voisi kysyä siihen lupaa."""
    try:
        return ICLOUD_JUURI.is_dir()
    except OSError:
        return False


def icloud_paalla() -> bool | None:
    """None, jos asetusta ei voi lukea."""
    try:
        return _lue_koneasetukset().get("icloud_kopiointi") == "1"
    except (sqlite3.Error, UnicodeError):
        return None


def aseta_icloud(paalla: bool) -> None:
    """Kytkee iCloud-kopioinnin. Jokaisella Macilla on oma alikansio, jottei kaksi
    Macia kirjoita samaan tiedostoon. Tunnus säilyy, vaikka kopiointi otetaan pois."""
    if paalla and not tietokanta.hae_asetus("icloud_kansio"):
        tietokanta.aseta_asetus("icloud_kansio", f"Mac-{secrets.token_hex(3)}")
    tietokanta.aseta_asetus("icloud_kopiointi", "1" if paalla else None)
    # Kytkin yrittää heti uudelleen myös epäonnistuneen viennin jälkeen
    _vienti.viety = _vienti.virhe_hetki = None


def _icloud_alikansiot() -> list[Path]:
    try:
        return [p for p in (ICLOUD_JUURI / ICLOUD_KANSIO_NIMI).iterdir() if p.is_dir()]
    except OSError:
        return []


def listaa_kopiot(icloud: bool) -> list[Kopio]:
    """Kaikki kopiot uusin ensin. icloud=False ei lue iCloud-kansiota lainkaan."""
    kopiot = _lue_kansio(kansio(), "mac")
    if icloud:
        macilla = {kopio.polku.name for kopio in kopiot}
        try:
            oma = _lue_koneasetukset().get("icloud_kansio")
        except (sqlite3.Error, UnicodeError):
            oma = None  # ei tiedetä, mikä alikansio on tämän Macin
        for alikansio in _icloud_alikansiot():
            sijainti = "icloud" if oma in (None, alikansio.name) else "icloud_muu"
            kopiot += [
                kopio
                for kopio in _lue_kansio(alikansio, sijainti)
                if not (alikansio.name == oma and kopio.polku.name in macilla)
            ]
    return sorted(kopiot, key=lambda k: k.hetki, reverse=True)


def icloudissa_lataamatta() -> int:
    """Vanhat macOS-versiot näyttävät vain pilvessä olevan tiedoston paikkamerkkinä
    ".<nimi>.icloud". Palauttaa niiden kopioiden määrän."""
    maara = 0
    for alikansio in _icloud_alikansiot():
        try:
            nimet = [polku.name for polku in alikansio.iterdir()]
        except OSError:
            continue
        maara += sum(
            nimi.startswith(".") and nimi.endswith(".icloud")
            and _tunnista(nimi[1:-len(".icloud")]) is not None
            for nimi in nimet
        )
    return maara


# --- Palautus ---------------------------------------------------------------------


def nykyinen_yhteenveto() -> Yhteenveto | None:
    """None, jos kantaa ei ole tai sitä ei voi lukea."""
    if not tietokanta.DB_POLKU.exists():
        return None
    try:
        return _lue_nykyinen()
    except (KantaVioittunut, sqlite3.Error) as virhe:
        _kirjaa(virhe)
        return None


def _valmistele(lahde: Path | bytes, tyokansio: str) -> tuple[Path, Yhteenveto]:
    """Tarkistettu työkopio temp-kansioon. Alkuperäistä ei avata SQLitellä. Vain
    iCloudissa oleva tiedosto latautuu tässä. Hylkää muun kuin ehjän, tietoja
    sisältävän Myyntiseurannan kannan."""
    polku = Path(tyokansio) / "palautettava.db"
    if isinstance(lahde, bytes):
        polku.write_bytes(lahde)
    else:
        shutil.copyfile(lahde, polku)
    with polku.open("rb") as tiedosto:
        if tiedosto.read(len(SQLITE_OTSAKE)) != SQLITE_OTSAKE:
            raise VarmuuskopioVirhe(EI_VARMUUSKOPIO)
    try:
        with closing(_yhdista(polku)) as conn:
            # Sovellus ei käytä triggereitä eikä näkymiä: vieras tiedosto
            vieraita = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type IN ('trigger', 'view') LIMIT 1"
            ).fetchone()
            if vieraita or not _on_taulu(conn, "myynnit") or not _sarakkeet_ok(conn):
                raise VarmuuskopioVirhe(EI_VARMUUSKOPIO)
        yhteenveto = _varmista_kopio(polku)
    except (sqlite3.Error, UnicodeError) as virhe:
        _kirjaa(virhe)
        raise VarmuuskopioVirhe(
            LEVY_TAYNNA_AVAUS if _on_levy_taynna(virhe) else KOPIO_VIOITTUNUT
        ) from virhe
    if yhteenveto.tyhja:
        raise VarmuuskopioVirhe(KOPIO_TYHJA)
    return polku, yhteenveto


def _avausvirhe(lahde: Path | bytes, virhe: OSError) -> VarmuuskopioVirhe:
    _kirjaa(virhe)
    if _on_levy_taynna(virhe):
        return VarmuuskopioVirhe(LEVY_TAYNNA_AVAUS)
    if isinstance(lahde, Path) and lahde.is_relative_to(ICLOUD_JUURI):
        return VarmuuskopioVirhe(KOPIO_EI_AVAUDU_ICLOUD)
    return VarmuuskopioVirhe(KOPIO_EI_AVAUDU)


def tutki(lahde: Path | bytes) -> Yhteenveto:
    """Tarkistaa kopion ja kertoo sen sisällön. Ei muuta mitään."""
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tyokansio:
            return _valmistele(lahde, tyokansio)[1]
    except OSError as virhe:
        raise _avausvirhe(lahde, virhe) from virhe


def _paivita_tyokopio(polku: Path) -> Yhteenveto:
    """Työkopio nykyiseen skeemaan ja tämän Macin asetuksiin. Tehdään ennen kuin
    nykyiseen kantaan kosketaan, joten epäonnistunut migraatio ei riko sitä."""
    try:
        koneasetukset = _lue_koneasetukset()
    except (sqlite3.Error, UnicodeError) as virhe:
        if _on_ohimeneva(virhe):
            raise
        koneasetukset = {}
    with closing(_yhdista(polku)) as conn:
        conn.execute("PRAGMA journal_mode=DELETE")
    tietokanta.luo_taulu(polku)
    with closing(_yhdista(polku)) as conn, conn:
        for avain in KONEASETUKSET:
            conn.execute("DELETE FROM asetukset WHERE avain = ?", (avain,))
            if avain in koneasetukset:
                conn.execute(
                    "INSERT INTO asetukset (avain, arvo) VALUES (?, ?)",
                    (avain, koneasetukset[avain]),
                )
    return _varmista_kopio(polku)


def _ota_turvakopio(nyt: datetime, valittu: str | None) -> bool:
    """Turvakopio nykyisestä kannasta, tai jos se ei onnistu, päivän viimeisin kopio
    talteen. valittu = palautettavan kopion nimi, jota ei karsita. Palauttaa True,
    jos nykyinen kanta on vioittunut."""
    vioittunut = False
    try:
        if tietokanta.DB_POLKU.exists() and not _lue_nykyinen().tyhja:
            kohde = _vapaa_polku(kansio(), "myynti-ennen-palautusta", nyt)
            _luo_kopio(kohde)
            _karsi(kansio(), "turva", {kohde.name, valittu})
            return False
    except KantaVioittunut as virhe:
        _kirjaa(virhe)
        vioittunut = True
    _sailyta_paivakopio(nyt.date(), {valittu})
    return vioittunut


def _korvaa_kanta(uusi: Path, vioittunut: bool, nyt: datetime) -> None:
    """Kirjoittaa työkopion nykyisen kannan päälle. Vioittunut kanta siirretään
    ensin sivuun, koska backup API ei välttämättä pysty kirjoittamaan sen päälle."""
    db = tietokanta.DB_POLKU
    siirretyt: list[tuple[Path, Path]] = []
    luodaan = False
    try:
        if vioittunut:
            sivuun = _vapaa_polku(db.parent, "myynti-vioittunut", nyt)
            for paate in ("", "-journal"):
                vanha, talteen = Path(f"{db}{paate}"), Path(f"{sivuun}{paate}")
                if vanha.exists():
                    os.replace(vanha, talteen)
                    siirretyt.append((vanha, talteen))
        db.parent.mkdir(parents=True, exist_ok=True)
        luodaan = not db.exists()
        _kopioi_kanta(uusi, db)
    except (sqlite3.Error, OSError):
        if luodaan:
            _poista(db)
        for vanha, talteen in siirretyt:
            os.replace(talteen, vanha)
        raise


def palauta(lahde: Path | bytes, nyt: datetime | None = None) -> Yhteenveto:
    """Korvaa nykyisen kannan kopiolla. Järjestys on sitova: kopio tarkistetaan ja
    päivitetään temp-kansiossa ja turvakopio otetaan ennen kuin nykyiseen kantaan
    kosketaan."""
    try:
        with _LUKKO, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tyokansio:
            return _palauta(lahde, nyt or datetime.now(), tyokansio)
    except OSError as virhe:  # muut vaiheet muuttavat virheensä itse
        raise _avausvirhe(lahde, virhe) from virhe


def _palauta(lahde: Path | bytes, nyt: datetime, tyokansio: str) -> Yhteenveto:
    uusi, _ = _valmistele(lahde, tyokansio)
    valittu = lahde.name if isinstance(lahde, Path) else None
    viesti = PALAUTUS_EI_ONNISTUNUT
    try:
        yhteenveto = _paivita_tyokopio(uusi)
        viesti = TURVAKOPIO_EI_ONNISTUNUT
        vioittunut = _ota_turvakopio(nyt, valittu)
        viesti = PALAUTUS_EI_ONNISTUNUT
        _korvaa_kanta(uusi, vioittunut, nyt)
    except Exception as virhe:
        _kirjaa(virhe)
        raise VarmuuskopioVirhe(viesti) from virhe
    return yhteenveto
