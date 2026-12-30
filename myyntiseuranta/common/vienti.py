"""Myyntirivien CSV-vienti (ei Streamlit-riippuvuutta, jotta testattavissa).

Tiedosto on tehty avautumaan suoraan suomenkielisessä Excelissä: erotin ";",
desimaalipilkku, päivämäärät muodossa P.K.VVVV ja UTF-8 BOM (ä/ö oikein).
"""

from __future__ import annotations

import csv
import io
import math

import pandas as pd

from common.mittarit import muotoile_pvm

LAHDE_NIMET = {
    "kasin": "Käsin",
    "excel": "Excel",
}

# (sisäinen sarake, otsikko) vientijärjestyksessä
VIENTI_SARAKKEET = [
    ("pvm", "Päivämäärä"),
    ("kanava_nimi", "Kanava"),
    ("tuote", "Tuote"),
    ("kategoria", "Kategoria"),
    ("alv", "ALV"),
    ("maara", "Kpl"),
    ("summa", "Summa"),
    ("lahde_nimi", "Lähde"),
    ("jalleenmyyja", "Jälleenmyyjä"),
    ("tapahtuma", "Tapahtuma"),
]


# Taulukko-ohjelma tulkitsee näillä alkavan solun kaavaksi (CSV-kaavainjektio)
_KAAVAN_ALKUMERKIT = ("=", "+", "-", "@")
_LUKUSARAKKEET = {"pvm", "summa", "maara"}


def _tyhja(arvo: object) -> bool:
    if arvo is None:
        return True
    try:
        return bool(pd.isna(arvo))
    except (TypeError, ValueError):
        return False


def _muotoile(sarake: str, arvo: object) -> str:
    if _tyhja(arvo):
        return ""
    if sarake == "pvm":
        return muotoile_pvm(arvo)
    if sarake == "summa":
        luku = float(arvo)
        return "" if math.isinf(luku) else f"{luku:.2f}".replace(".", ",")
    if sarake == "maara":
        try:
            return str(int(arvo))
        except (TypeError, ValueError):
            return str(arvo)
    teksti = str(arvo)
    if sarake not in _LUKUSARAKKEET and teksti.startswith(_KAAVAN_ALKUMERKIT):
        return "'" + teksti  # heittomerkki: Excel näyttää tekstin, ei suorita kaavaa
    return teksti


def vie_csv(df: pd.DataFrame) -> bytes:
    """Rivit CSV-tavuina (VIENTI_SARAKKEET, puuttuva sarake -> tyhjä)."""
    puskuri = io.StringIO()
    kirjoittaja = csv.writer(puskuri, delimiter=";", lineterminator="\r\n")
    kirjoittaja.writerow([otsikko for _, otsikko in VIENTI_SARAKKEET])
    for rivi in df.to_dict("records"):
        kirjoittaja.writerow(
            [_muotoile(sarake, rivi.get(sarake)) for sarake, _ in VIENTI_SARAKKEET]
        )
    return puskuri.getvalue().encode("utf-8-sig")
