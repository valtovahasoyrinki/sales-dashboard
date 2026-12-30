"""SQLite-tietokannan hallinta: taulun luonti, tallennus ja haku."""

from __future__ import annotations

import os
import re
import sqlite3
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from common.alv import paattele_alv_kanta
from common.schema import Myyntitapahtuma

# pvm tallennetaan aina muodossa VVVV-KK-PP: merkkijonovertailu (pvm <= loppupvm)
# jättäisi muuten esim. "2026-09-28 14:00:00" pois aikavälistä, joka päättyy 28.9.
_ISO_PVM_ALKU = re.compile(r"^\d{4}-\d{2}-\d{2}")

# Mac-sovellus (mac/) antaa MYYNTI_DATA_KANSIO-muuttujan, jotta myynnit säilyvät
# sovelluksen ulkopuolella. Muuten käytetään projektin data-kansiota.
DATA_KANSIO = Path(
    os.environ.get("MYYNTI_DATA_KANSIO") or Path(__file__).resolve().parent.parent / "data"
)
DB_POLKU = DATA_KANSIO / "myynti.db"


def luo_taulu(polku: Path | None = None) -> None:
    """Luo taulut ja uniikin indeksin, jos niitä ei vielä ole, ja lisää puuttuvat
    sarakkeet. polku: muu kanta kuin DB_POLKU (varmuuskopion palautus)."""
    polku = polku or DB_POLKU
    polku.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(polku) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS myynnit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pvm TEXT NOT NULL,
                kanava TEXT NOT NULL,
                lahde TEXT NOT NULL,
                ulkoinen_id TEXT,
                maksutapa TEXT,
                kategoria TEXT,
                tuote TEXT,
                maara INTEGER NOT NULL DEFAULT 1,
                summa REAL NOT NULL,
                lisatty TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_lahde_ulkoinen
            ON myynnit(lahde, ulkoinen_id)
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tapahtumat (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nimi TEXT NOT NULL,
                tyyppi TEXT NOT NULL DEFAULT 'messut',
                alkupvm TEXT NOT NULL,
                loppupvm TEXT NOT NULL,
                sijainti TEXT,
                kulut REAL,
                luotu TEXT NOT NULL,
                CHECK (alkupvm <= loppupvm)
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jalleenmyyjat (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nimi TEXT NOT NULL,
                sijainti TEXT,
                luotu TEXT NOT NULL
            )
            """
        )

        # Sovelluksen asetukset avain-arvo-pareina (esim. icloud_kopiointi)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS asetukset (
                avain TEXT PRIMARY KEY,
                arvo TEXT
            )
            """
        )

        sarakkeet = {rivi[1] for rivi in conn.execute("PRAGMA table_info(myynnit)")}
        if "tapahtuma_id" not in sarakkeet:
            conn.execute(
                "ALTER TABLE myynnit ADD COLUMN tapahtuma_id INTEGER REFERENCES tapahtumat(id)"
            )
        if "jalleenmyyja_id" not in sarakkeet:
            conn.execute(
                "ALTER TABLE myynnit ADD COLUMN jalleenmyyja_id INTEGER REFERENCES jalleenmyyjat(id)"
            )
        if "alv_kanta" not in sarakkeet:
            conn.execute("ALTER TABLE myynnit ADD COLUMN alv_kanta TEXT")
        jm_sarakkeet = {rivi[1] for rivi in conn.execute("PRAGMA table_info(jalleenmyyjat)")}
        if "provisio_pct" not in jm_sarakkeet:
            # Jälleenmyyjän provisio prosentteina (NULL = ei tiedossa)
            conn.execute("ALTER TABLE jalleenmyyjat ADD COLUMN provisio_pct REAL")
        if "tapahtuma_kasin" not in sarakkeet:
            # 1 = tapahtuma valittu käsin, linkita_myynnit_tapahtumiin() ei koske riviin
            conn.execute(
                "ALTER TABLE myynnit ADD COLUMN tapahtuma_kasin INTEGER NOT NULL DEFAULT 0"
            )

        # Vain messut-kanavan rivit linkitetään automaattisesti tapahtumiin:
        # puretaan aiemman version väärät automaattiset linkitykset (käsin tehdyt
        # linkitykset, tapahtuma_kasin = 1, säilyvät)
        conn.execute(
            """
            UPDATE myynnit SET tapahtuma_id = NULL
            WHERE kanava != 'messut' AND tapahtuma_kasin = 0 AND tapahtuma_id IS NOT NULL
            """
        )

        # Vanhat rivit, joiden pvm sisältää kellonajan -> pelkkä päivämääräosa
        conn.execute(
            """
            UPDATE myynnit SET pvm = substr(pvm, 1, 10)
            WHERE length(pvm) > 10
              AND pvm GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'
            """
        )

        conn.commit()


def normalisoi_pvm(pvm: str) -> str:
    """"VVVV-KK-PP..." -> "VVVV-KK-PP" (kellonaika pois). Muut arvot sellaisenaan."""
    if isinstance(pvm, str) and _ISO_PVM_ALKU.match(pvm):
        return pvm[:10]
    return pvm


def tallenna(rivit: list[Myyntitapahtuma]) -> tuple[int, int]:
    """Tallentaa myyntitapahtumat kantaan.

    Palauttaa parin (uusia, ohitettu). Rivit, joissa ulkoinen_id on None,
    ohitetaan varoituksella eikä niitä yritetä tallentaa (uniikki indeksi
    ei toimisi NULL-arvoilla luotettavasti kaikissa tilanteissa, ja ilman
    ulkoista id:tä duplikaattien tunnistus ei ole mahdollista).
    """
    uusia = 0
    ohitettu = 0
    with sqlite3.connect(DB_POLKU) as conn:
        for rivi in rivit:
            if rivi.ulkoinen_id is None:
                print(
                    f"VAROITUS: ohitetaan rivi ilman ulkoinen_id-arvoa "
                    f"(lahde={rivi.lahde}, tuote={rivi.tuote})"
                )
                ohitettu += 1
                continue

            lisatty = datetime.now(timezone.utc).isoformat(timespec="seconds")
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO myynnit
                    (pvm, kanava, lahde, ulkoinen_id, maksutapa, kategoria,
                     tuote, maara, summa, lisatty, alv_kanta)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    normalisoi_pvm(rivi.pvm),
                    rivi.kanava,
                    rivi.lahde,
                    rivi.ulkoinen_id,
                    rivi.maksutapa,
                    rivi.kategoria,
                    rivi.tuote,
                    rivi.maara,
                    rivi.summa,
                    lisatty,
                    rivi.alv_kanta,
                ),
            )
            if cursor.rowcount == 1:
                uusia += 1
            else:
                ohitettu += 1
        conn.commit()
    return uusia, ohitettu


def taydenna_alv_kannat() -> int:
    """Täydentää ALV-kannan liittimien tuomille riveille, joilta se puuttuu
    (alv_kanta IS NULL), common.alv:n kategoria-/kanavakartan perusteella.

    Käsin syötettyihin riveihin (lahde = 'kasin') ja rivejä, joilla on jo
    ALV-kanta, ei kosketa. Rivit, joille kartta ei anna kantaa (esim.
    lahjakortit), jäävät NULL:ksi. Idempotentti: palauttaa päivitettyjen
    rivien määrän (toinen ajo -> 0)."""
    paivitetty = 0
    with sqlite3.connect(DB_POLKU) as conn:
        rivit = conn.execute(
            "SELECT id, kanava, kategoria FROM myynnit "
            "WHERE alv_kanta IS NULL AND lahde != 'kasin'"
        ).fetchall()
        for rivi_id, kanava, kategoria in rivit:
            kanta = paattele_alv_kanta(kanava, kategoria)
            if kanta is None:
                continue
            conn.execute(
                "UPDATE myynnit SET alv_kanta = ? WHERE id = ? AND alv_kanta IS NULL",
                (kanta, rivi_id),
            )
            paivitetty += 1
        conn.commit()
    return paivitetty


def tallenna_manuaalinen(
    tuote: str,
    *,
    summa: float,
    kanava: str,
    alv_kanta: str,
    maara: int = 1,
    pvm: str | None = None,
    jalleenmyyja_id: int | None = None,
    kategoria: str | None = None,
    tapahtuma_id: int | None = None,
) -> None:
    """Tallentaa yhden käsin syötetyn myyntirivin kantaan.

    Kategoria on valinnainen: käsin syötetyillä riveillä sitä ei kysytä, joten
    se jää NULL:ksi (sarake säilyy liittimien tuomia rivejä varten).

    Jos tapahtuma_id annetaan (vain messut-kanavalla), rivi linkitetään siihen
    käsin (tapahtuma_kasin=1), eikä automaattinen linkitys päivämäärän
    perusteella enää muuta sitä."""
    tallenna_manuaaliset(
        [{"tuote": tuote, "summa": summa, "alv_kanta": alv_kanta, "maara": maara,
          "kategoria": kategoria}],
        kanava=kanava,
        pvm=pvm,
        jalleenmyyja_id=jalleenmyyja_id,
        tapahtuma_id=tapahtuma_id,
    )


def tallenna_manuaaliset(
    rivit: list[dict],
    *,
    kanava: str,
    pvm: str | None = None,
    jalleenmyyja_id: int | None = None,
    tapahtuma_id: int | None = None,
) -> int:
    """Tallentaa käsin syötetyt rivit (dictit: tuote, summa, alv_kanta,
    valinnaiset maara ja kategoria) YHDESSÄ transaktiossa: jos yksikin rivi
    epäonnistuu, mitään ei tallenneta (poikkeus nostetaan kutsujalle).
    Palauttaa tallennettujen rivien määrän.

    jalleenmyyja_id ja tapahtuma_id kirjoitetaan suoraan riveille; tapahtuma
    hyväksytään vain messut-kanavalla (muulloin ohitetaan)."""
    if kanava != "messut":
        tapahtuma_id = None
    pvm_arvo = normalisoi_pvm(pvm) if pvm is not None else date.today().isoformat()
    lisatty = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with sqlite3.connect(DB_POLKU) as conn:  # with-lohko perua (rollback) virheessä
        for rivi in rivit:
            conn.execute(
                """
                INSERT INTO myynnit
                    (pvm, kanava, lahde, ulkoinen_id, maksutapa, kategoria, tuote,
                     maara, summa, lisatty, alv_kanta, jalleenmyyja_id, tapahtuma_id,
                     tapahtuma_kasin)
                VALUES (?, ?, 'kasin', ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pvm_arvo,
                    kanava,
                    f"KASIN-{uuid.uuid4().hex[:12]}",
                    rivi.get("kategoria"),
                    rivi.get("tuote"),
                    rivi.get("maara", 1),
                    rivi.get("summa"),
                    lisatty,
                    rivi.get("alv_kanta"),
                    jalleenmyyja_id,
                    tapahtuma_id,
                    1 if tapahtuma_id is not None else 0,
                ),
            )
        conn.commit()
    return len(rivit)


def paivita_manuaalinen(
    rivi_id: int,
    *,
    pvm: str,
    kanava: str,
    tuote: str,
    alv_kanta: str | None,
    maara: int,
    summa: float,
    jalleenmyyja_id: int | None = None,
    tapahtuma_id: int | None = None,
) -> None:
    """Päivittää käsin syötetyn myyntirivin (lahde = 'kasin'). Liittimien tuomia
    rivejä ei voi muokata (ne palaisivat seuraavassa hae_data.py-ajossa), joten
    muu rivi -> ValueError.

    Jälleenmyyjä säilyy vain jalleenmyynti-kanavalla. Tapahtuma: muu kuin
    messut -> ei tapahtumaa; messut + tapahtuma -> käsin linkitys
    (tapahtuma_kasin = 1); messut ilman tapahtumaa -> automaattinen linkitys
    päivämäärän perusteella (linkita_myynnit_tapahtumiin)."""
    if not tuote or not tuote.strip():
        raise ValueError("Tuotteen nimi ei voi olla tyhjä")
    if kanava != "jalleenmyynti":
        jalleenmyyja_id = None
    if kanava != "messut":
        tapahtuma_id = None
    tapahtuma_kasin = 1 if tapahtuma_id is not None else 0

    with sqlite3.connect(DB_POLKU) as conn:
        cursor = conn.execute(
            """
            UPDATE myynnit
            SET pvm = ?, kanava = ?, tuote = ?, alv_kanta = ?, maara = ?, summa = ?,
                jalleenmyyja_id = ?, tapahtuma_id = ?, tapahtuma_kasin = ?
            WHERE id = ? AND lahde = 'kasin'
            """,
            (
                normalisoi_pvm(pvm), kanava, tuote.strip(), alv_kanta, maara, summa,
                jalleenmyyja_id, tapahtuma_id, tapahtuma_kasin, rivi_id,
            ),
        )
        if cursor.rowcount == 0:
            raise ValueError("Vain käsin syötettyjä myyntirivejä voi muokata.")
        conn.commit()

    if kanava == "messut" and tapahtuma_id is None:
        linkita_myynnit_tapahtumiin()


def poista_manuaalinen(rivi_id: int) -> None:
    """Poistaa käsin syötetyn myyntirivin. Muu rivi -> ValueError."""
    with sqlite3.connect(DB_POLKU) as conn:
        cursor = conn.execute(
            "DELETE FROM myynnit WHERE id = ? AND lahde = 'kasin'", (rivi_id,)
        )
        if cursor.rowcount == 0:
            raise ValueError("Vain käsin syötettyjä myyntirivejä voi poistaa.")
        conn.commit()


def hae_kaikki(
    alkupvm: str | None = None,
    loppupvm: str | None = None,
    kanava: str | list[str] | None = None,
    tapahtuma_id: int | None = None,
    jalleenmyyja_id: int | None = None,
) -> list[dict]:
    """Hakee myyntirivit annetuilla suodattimilla dict-listana.

    kanava: None = ei suodatinta, [] = palauta tyhjä lista heti,
    list[str] = WHERE kanava IN (...), str = yksi kanava-arvo.
    """
    if isinstance(kanava, list) and len(kanava) == 0:
        return []

    ehdot: list[str] = []
    parametrit: list = []

    if alkupvm is not None:
        ehdot.append("pvm >= ?")
        parametrit.append(alkupvm)

    if loppupvm is not None:
        ehdot.append("pvm <= ?")
        parametrit.append(loppupvm)

    if kanava is not None:
        if isinstance(kanava, list):
            paikat = ", ".join("?" for _ in kanava)
            ehdot.append(f"kanava IN ({paikat})")
            parametrit.extend(kanava)
        else:
            ehdot.append("kanava = ?")
            parametrit.append(kanava)

    if tapahtuma_id is not None:
        ehdot.append("tapahtuma_id = ?")
        parametrit.append(tapahtuma_id)

    if jalleenmyyja_id is not None:
        ehdot.append("jalleenmyyja_id = ?")
        parametrit.append(jalleenmyyja_id)

    kysely = "SELECT * FROM myynnit"
    if ehdot:
        kysely += " WHERE " + " AND ".join(ehdot)

    with sqlite3.connect(DB_POLKU) as conn:
        conn.row_factory = sqlite3.Row
        rivit = conn.execute(kysely, parametrit).fetchall()

    return [dict(r) for r in rivit]


def ensimmainen_myyntipvm(kanava: list[str] | None = None) -> date | None:
    """Aikaisin kelvollinen myyntipäivä (valinnaisesti annetuilta kanavilta),
    tai None jos rivejä ei ole. Tunnistamattomat pvm-arvot ohitetaan."""
    if kanava is not None and len(kanava) == 0:
        return None
    kysely = (
        "SELECT MIN(substr(pvm, 1, 10)) FROM myynnit "
        "WHERE pvm GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'"
    )
    parametrit: list = []
    if kanava is not None:
        kysely += f" AND kanava IN ({', '.join('?' for _ in kanava)})"
        parametrit.extend(kanava)
    with sqlite3.connect(DB_POLKU) as conn:
        arvo = conn.execute(kysely, parametrit).fetchone()[0]
    try:
        return date.fromisoformat(arvo) if arvo else None
    except ValueError:
        return None


def hae_asetus(avain: str) -> str | None:
    """Asetuksen arvo tai None, jos asetusta ei ole."""
    with sqlite3.connect(DB_POLKU) as conn:
        rivi = conn.execute("SELECT arvo FROM asetukset WHERE avain = ?", (avain,)).fetchone()
    return rivi[0] if rivi is not None else None


def aseta_asetus(avain: str, arvo: str | None) -> None:
    """Tallentaa asetuksen; arvo None poistaa sen."""
    with sqlite3.connect(DB_POLKU) as conn:
        if arvo is None:
            conn.execute("DELETE FROM asetukset WHERE avain = ?", (avain,))
        else:
            conn.execute(
                "INSERT INTO asetukset (avain, arvo) VALUES (?, ?) "
                "ON CONFLICT(avain) DO UPDATE SET arvo = excluded.arvo",
                (avain, arvo),
            )
        conn.commit()


def hae_myynti(rivi_id: int) -> dict | None:
    """Yksi myyntirivi id:llä, tai None jos riviä ei (enää) ole."""
    with sqlite3.connect(DB_POLKU) as conn:
        conn.row_factory = sqlite3.Row
        rivi = conn.execute("SELECT * FROM myynnit WHERE id = ?", (rivi_id,)).fetchone()
    return dict(rivi) if rivi is not None else None


def onko_myynteja() -> bool:
    """Onko kannassa yhtään myyntiriviä (suodattimista riippumatta)."""
    with sqlite3.connect(DB_POLKU) as conn:
        return conn.execute("SELECT 1 FROM myynnit LIMIT 1").fetchone() is not None


def _tarkista_tapahtuma(nimi: str, alkupvm: str, loppupvm: str) -> None:
    """Tapahtuman kenttien tarkistus (luonti ja muokkaus). Virhe -> ValueError."""
    if not nimi or not nimi.strip():
        raise ValueError("Tapahtuman nimi ei voi olla tyhjä")

    try:
        alkupvm_d = date.fromisoformat(alkupvm)
        loppupvm_d = date.fromisoformat(loppupvm)
    except (TypeError, ValueError) as virhe:
        raise ValueError(
            f"Päivämäärän pitää olla ISO-muodossa (VVVV-KK-PP): {virhe}"
        ) from virhe

    if loppupvm_d < alkupvm_d:
        raise ValueError("Loppupäivä ei voi olla ennen alkupäivää")


def luo_tapahtuma(
    nimi: str,
    alkupvm: str,
    loppupvm: str,
    sijainti: str | None = None,
    kulut: float | None = None,
    tyyppi: str = "messut",
) -> int:
    """Luo uuden tapahtuman ja palauttaa sen id:n."""
    _tarkista_tapahtuma(nimi, alkupvm, loppupvm)

    luotu = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with sqlite3.connect(DB_POLKU) as conn:
        cursor = conn.execute(
            """
            INSERT INTO tapahtumat
                (nimi, tyyppi, alkupvm, loppupvm, sijainti, kulut, luotu)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (nimi, tyyppi, alkupvm, loppupvm, sijainti, kulut, luotu),
        )
        conn.commit()

    return cursor.lastrowid


def paivita_tapahtuma(
    tapahtuma_id: int,
    nimi: str,
    alkupvm: str,
    loppupvm: str,
    sijainti: str | None = None,
    kulut: float | None = None,
) -> None:
    """Päivittää tapahtuman (samat tarkistukset kuin luonnissa). Kutsujan on
    ajettava linkita_myynnit_tapahtumiin() perään, jos päivämäärät muuttuivat.
    Tuntematon id -> ValueError."""
    _tarkista_tapahtuma(nimi, alkupvm, loppupvm)
    with sqlite3.connect(DB_POLKU) as conn:
        cursor = conn.execute(
            "UPDATE tapahtumat SET nimi = ?, alkupvm = ?, loppupvm = ?, sijainti = ?, "
            "kulut = ? WHERE id = ?",
            (nimi, alkupvm, loppupvm, sijainti, kulut, tapahtuma_id),
        )
        if cursor.rowcount == 0:
            raise ValueError("Tapahtumaa ei löytynyt.")
        conn.commit()


def hae_tapahtumat() -> list[dict]:
    """Hakee kaikki tapahtumat, uusin alkupäivä ensin."""
    with sqlite3.connect(DB_POLKU) as conn:
        conn.row_factory = sqlite3.Row
        rivit = conn.execute("SELECT * FROM tapahtumat ORDER BY alkupvm DESC").fetchall()

    return [dict(r) for r in rivit]


def hae_tapahtuma(tapahtuma_id: int) -> dict | None:
    """Hakee yhden tapahtuman id:llä, tai None jos ei löydy."""
    with sqlite3.connect(DB_POLKU) as conn:
        conn.row_factory = sqlite3.Row
        rivi = conn.execute(
            "SELECT * FROM tapahtumat WHERE id = ?", (tapahtuma_id,)
        ).fetchone()

    return dict(rivi) if rivi is not None else None


def _tarkista_jalleenmyyjan_nimi(
    conn: sqlite3.Connection, nimi: str, ohita_id: int | None = None
) -> str:
    """Siistitty nimi (reunat pois, sisäiset välilyönnit yhdeksi); tyhjä tai
    (kirjainkoosta riippumatta) jo käytössä oleva nimi -> ValueError."""
    siisti = " ".join((nimi or "").split())
    if not siisti:
        raise ValueError("Jälleenmyyjän nimi ei voi olla tyhjä")
    for jm_id, olemassa in conn.execute("SELECT id, nimi FROM jalleenmyyjat"):
        if jm_id != ohita_id and " ".join((olemassa or "").split()).casefold() == siisti.casefold():
            raise ValueError(f'Jälleenmyyjä "{olemassa}" on jo olemassa.')
    return siisti


def luo_jalleenmyyja(
    nimi: str, sijainti: str | None = None, provisio_pct: float | None = None
) -> int:
    """Luo uuden jälleenmyyjän ja palauttaa sen id:n. Nimi siistitään, ja
    sama nimi (kirjainkoosta riippumatta) hylätään."""
    luotu = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with sqlite3.connect(DB_POLKU) as conn:
        siisti = _tarkista_jalleenmyyjan_nimi(conn, nimi)
        cursor = conn.execute(
            "INSERT INTO jalleenmyyjat (nimi, sijainti, provisio_pct, luotu) "
            "VALUES (?, ?, ?, ?)",
            (siisti, sijainti, provisio_pct, luotu),
        )
        conn.commit()

    return cursor.lastrowid


def paivita_jalleenmyyja(
    jalleenmyyja_id: int, nimi: str, sijainti: str | None, provisio_pct: float | None
) -> None:
    """Päivittää jälleenmyyjän tiedot (sama nimitarkistus kuin luonnissa,
    jälleenmyyjä itse pois lukien). Tuntematon id -> ValueError."""
    with sqlite3.connect(DB_POLKU) as conn:
        siisti = _tarkista_jalleenmyyjan_nimi(conn, nimi, ohita_id=jalleenmyyja_id)
        cursor = conn.execute(
            "UPDATE jalleenmyyjat SET nimi = ?, sijainti = ?, provisio_pct = ? WHERE id = ?",
            (siisti, sijainti, provisio_pct, jalleenmyyja_id),
        )
        if cursor.rowcount == 0:
            raise ValueError("Jälleenmyyjää ei löytynyt.")
        conn.commit()


def hae_jalleenmyyjat() -> list[dict]:
    """Hakee kaikki jälleenmyyjät aakkosjärjestyksessä nimen mukaan."""
    with sqlite3.connect(DB_POLKU) as conn:
        conn.row_factory = sqlite3.Row
        rivit = conn.execute(
            "SELECT * FROM jalleenmyyjat ORDER BY nimi COLLATE NOCASE ASC"
        ).fetchall()

    return [dict(r) for r in rivit]


def hae_jalleenmyyja(jalleenmyyja_id: int) -> dict | None:
    """Hakee yhden jälleenmyyjän id:llä, tai None jos ei löydy."""
    with sqlite3.connect(DB_POLKU) as conn:
        conn.row_factory = sqlite3.Row
        rivi = conn.execute(
            "SELECT * FROM jalleenmyyjat WHERE id = ?", (jalleenmyyja_id,)
        ).fetchone()

    return dict(rivi) if rivi is not None else None


def poista_jalleenmyyja(jalleenmyyja_id: int) -> None:
    """Irrottaa jälleenmyyjään linkitetyt myynnit (jalleenmyyja_id=NULL)
    ja poistaa jälleenmyyjän. Myyntirivejä ei poisteta."""
    with sqlite3.connect(DB_POLKU) as conn:
        conn.execute(
            "UPDATE myynnit SET jalleenmyyja_id = NULL WHERE jalleenmyyja_id = ?",
            (jalleenmyyja_id,),
        )
        conn.execute("DELETE FROM jalleenmyyjat WHERE id = ?", (jalleenmyyja_id,))
        conn.commit()


def linkita_myynnit_tapahtumiin() -> list[dict]:
    """Linkittää vain messut-kanavan rivit niihin osuviin tapahtumiin.

    Muiden kanavien rivit (tapahtuma_kasin = 0) saavat aina tapahtuma_id = NULL,
    joten mahdolliset aiemmat väärät linkitykset puretaan samalla.

    Käy läpi KAIKKI myyntirivit joka ajolla (ei vain
    linkittämättömät), koska uusi tapahtuma voi myöhemmin osua jo
    linkitettyyn riviin ja aiheuttaa konfliktin. Tila lasketaan aina
    tyhjästä pelkän (pvm, kanava, tapahtumat) -datan perusteella, joten ajo on
    idempotentti: rivin tapahtuma_id päivitetään vain jos laskettu arvo
    eroaa nykyisestä. Palauttaa listan konflikteista (rivejä joiden pvm
    osuu useamman tapahtuman päällekkäiselle aikavälille) - näitä ei
    linkitetä.

    Käsin tapahtumaan linkitetyt rivit (tapahtuma_kasin = 1) ohitetaan
    kokonaan: käsin tehty linkitys voittaa aina, eikä niitä raportoida
    konflikteina."""
    # HUOM: tapahtumien poistoa ei ole. Jos se lisätään, poiston on asetettava
    # linkitetyille riveille tapahtuma_id = NULL ja tapahtuma_kasin = 0, muuten
    # käsin linkitetyt rivit jäävät osoittamaan poistettuun tapahtumaan.
    tapahtumat = hae_tapahtumat()
    konfliktit: list[dict] = []

    with sqlite3.connect(DB_POLKU) as conn:
        rivit = conn.execute(
            """
            SELECT id, pvm, tapahtuma_id, kanava
            FROM myynnit
            WHERE tapahtuma_kasin = 0
            ORDER BY pvm, id
            """
        ).fetchall()

        for rivi_id, pvm, nykyinen_tapahtuma_id, kanava in rivit:
            if kanava == "messut":
                osuvat = [t for t in tapahtumat if t["alkupvm"] <= pvm <= t["loppupvm"]]
            else:
                osuvat = []

            if len(osuvat) == 1:
                uusi_tapahtuma_id = osuvat[0]["id"]
            else:
                uusi_tapahtuma_id = None  # 0 osumaa TAI useampi osuma (konflikti)

            if uusi_tapahtuma_id != nykyinen_tapahtuma_id:
                conn.execute(
                    "UPDATE myynnit SET tapahtuma_id = ? WHERE id = ?",
                    (uusi_tapahtuma_id, rivi_id),
                )

            if len(osuvat) > 1:
                konfliktit.append(
                    {
                        "rivi_id": rivi_id,
                        "pvm": pvm,
                        "ehdokastapahtumat": [
                            {
                                "id": t["id"],
                                "nimi": t["nimi"],
                                "alkupvm": t["alkupvm"],
                                "loppupvm": t["loppupvm"],
                                "sijainti": t["sijainti"],
                            }
                            for t in osuvat
                        ],
                    }
                )

        conn.commit()

    return konfliktit
