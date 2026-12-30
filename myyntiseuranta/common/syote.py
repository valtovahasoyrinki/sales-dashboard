"""Käyttäjän syötteiden jäsennys (ei Streamlit-riippuvuutta, jotta testattavissa).

Rahasummat hyväksytään sekä pilkulla että pisteellä desimaalierottimena
("12,50" ja "12.50"), ja välilyönti kelpaa tuhaterottimeksi ("1 234,56").
"""

from __future__ import annotations

import math
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

SUMMA_MAKSIMI = 1_000_000.00
MAARA_MAKSIMI = 100_000  # myös suoja SQLite INTEGER -ylivuotoa vastaan

_KOKONAISLUKU = re.compile(r"^\d+$")
_TUHATRYHMAT = re.compile(r"^\d{1,3}( \d{3})+$")
_LUKU = re.compile(r"^\d*([.,]\d*)?$")
_KAKSI_DESIMAALIA = Decimal("0.01")


def _tarkista_ja_pyorista(luku: Decimal, nimi: str) -> float:
    if luku < 0:
        raise ValueError(f"{nimi}: arvo ei voi olla negatiivinen.")
    pyoristetty = luku.quantize(_KAKSI_DESIMAALIA, rounding=ROUND_HALF_UP)
    if pyoristetty > Decimal(str(SUMMA_MAKSIMI)):
        raise ValueError(f"{nimi}: arvo on liian suuri (enintään 1 000 000 €).")
    return float(pyoristetty)


def parsi_eur(arvo: object, nimi: str = "Summa") -> float | None:
    """Jäsentää euromäärän. Palauttaa None tyhjälle syötteelle, muuten
    kahteen desimaaliin pyöristetyn floatin (voi olla 0.0). Virheellisestä
    syötteestä ValueError, jonka viesti on valmis näytettäväksi käyttäjälle."""
    if arvo is None:
        return None

    if isinstance(arvo, bool):
        raise ValueError(
            f'{nimi}: "{arvo}" ei ole kelvollinen luku. Käytä muotoa 12,50 tai 12.50.'
        )

    if isinstance(arvo, (int, float)):
        if isinstance(arvo, float) and math.isnan(arvo):
            return None
        if isinstance(arvo, float) and math.isinf(arvo):
            raise ValueError(
                f'{nimi}: "{arvo}" ei ole kelvollinen luku. Käytä muotoa 12,50 tai 12.50.'
            )
        return _tarkista_ja_pyorista(Decimal(str(arvo)), nimi)

    alkuperainen = str(arvo)
    virheellinen = ValueError(
        f'{nimi}: "{alkuperainen.strip()}" ei ole kelvollinen luku. '
        "Käytä muotoa 12,50 tai 12.50."
    )

    teksti = alkuperainen.strip()
    if not teksti:
        return None

    teksti = teksti.strip("€").strip()
    if teksti.startswith(("-", "−")):
        raise ValueError(f"{nimi}: arvo ei voi olla negatiivinen.")

    teksti = teksti.replace(" ", " ").replace(" ", " ")

    if "," in teksti and "." in teksti:
        raise ValueError(
            f"{nimi}: käytä vain yhtä desimaalierotinta, esim. 1234,56 tai 1 234,56."
        )

    if " " in teksti:
        kokonaisosa, erotin, desimaalit = teksti.partition(
            "," if "," in teksti else "."
        )
        if not _TUHATRYHMAT.match(kokonaisosa) or " " in desimaalit:
            raise virheellinen
        teksti = kokonaisosa.replace(" ", "") + erotin + desimaalit

    if not _LUKU.match(teksti) or not any(merkki.isdigit() for merkki in teksti):
        raise virheellinen

    _, _, desimaalit = teksti.replace(",", ".").partition(".")
    if len(desimaalit) > 2:
        raise ValueError(f"{nimi}: enintään kaksi desimaalia.")

    try:
        luku = Decimal(teksti.replace(",", "."))
    except InvalidOperation as virhe:
        raise virheellinen from virhe

    return _tarkista_ja_pyorista(luku, nimi)


def parsi_prosentti(arvo: object, nimi: str = "Provisio") -> float | None:
    """Jäsentää prosenttiluvun 0–100 ("30", "12,5", "12.5 %"). Tyhjä -> None.
    Muu -> ValueError, jonka viesti on valmis näytettäväksi."""
    if arvo is None:
        return None
    teksti = str(arvo).strip().rstrip("%").strip()
    if not teksti:
        return None
    virhe = ValueError(f'{nimi}: "{str(arvo).strip()}" ei ole prosentti väliltä 0–100.')
    if not re.match(r"^\d+([.,]\d+)?$", teksti):
        raise virhe
    luku = float(teksti.replace(",", "."))
    if not 0 <= luku <= 100:
        raise virhe
    return luku


def parsi_maara(arvo: object) -> int:
    """Jäsentää kappalemäärän: kokonaisluku 1–MAARA_MAKSIMI, tyhjä -> 1.
    Desimaalit ("1,5", "1.5"), nolla, negatiiviset, liian suuret ja muu teksti
    -> ValueError (ei pyöristystä eikä katkaisua, jotta määrä ei muutu huomaamatta)."""
    virhe = ValueError("määrä pitää olla kokonaisluku 1–100 000")

    if arvo is None:
        return 1
    if isinstance(arvo, bool):
        raise virhe
    if isinstance(arvo, float):
        if math.isnan(arvo):
            return 1
        if not arvo.is_integer():
            raise virhe
        arvo = int(arvo)
    if isinstance(arvo, int):
        if not 1 <= arvo <= MAARA_MAKSIMI:
            raise virhe
        return arvo

    teksti = str(arvo).strip()
    if not teksti:
        return 1
    if not _KOKONAISLUKU.match(teksti) or not 1 <= int(teksti) <= MAARA_MAKSIMI:
        raise virhe
    return int(teksti)
