"""ALV-kannat ja niiden päättely (ei Streamlit-riippuvuutta, jotta testattavissa).

Myyntisummat tallennetaan ja näytetään aina bruttona (sis. ALV). Tämän moduulin
alv_osuus() laskee summasta arvion sen sisältämästä verosta; luvut ovat arvioita
eivätkä korvaa kirjanpitoa.

KATEGORIA_ALV ja KANAVA_ALV ovat ainoa paikka, jossa liittimien tuomien rivien
ALV-kanta päätetään. Muokkaa niitä, jos tuotevalikoima tai verokohtelu muuttuu.
HUOM: varmista kirjanpitäjältä, kuuluvatko julisteet, painotuotteet ja
postikortit alennettuun 13,5 %:n kantaan (tässä oletettu kuuluvan).
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

ALV_KANNAT = {"taide": "Taide (13,5 %)", "lahjatavara": "Lahjatavara (25,5 %)"}
ALV_PROSENTIT = {"taide": 13.5, "lahjatavara": 25.5}
EI_MAARITELTY = "Ei määritelty"
# Lyhyet nimet korteille, tiilille ja kaavion selitteelle (None = ei kantaa)
ALV_LYHYTNIMET = {"taide": "Taide 13,5 %", "lahjatavara": "Lahjatavara 25,5 %", None: EI_MAARITELTY}

# Tuotekategoria -> ALV-kanta. Arvo None = kategoria tunnetaan, mutta sillä ei
# ole myyntihetken ALV-kantaa (lahjakortti verotetaan vasta käytettäessä), joten
# kanavan oletusta EI käytetä.
KATEGORIA_ALV: dict[str, str | None] = {
    "Alkuperäistaide": "taide",
    "Canvastaulut": "taide",
    "Julisteet": "taide",
    "Postikortit": "taide",
    "Keramiikka": "lahjatavara",
    "Korut": "lahjatavara",
    "Kodintekstiilit": "lahjatavara",
    "Sisustustuotteet": "lahjatavara",
    "Lahjakortit": None,
}

# Kanavan oletus-ALV-kanta, kun kategoriaa ei tunneta.
KANAVA_ALV: dict[str, str] = {
    "taide_verkkokauppa": "taide",
    "lahjatavara_verkkokauppa": "lahjatavara",
}

# "+ Lisää myynti" -lomakkeen ALV-oletus kanaville, joilla ei ole KANAVA_ALV-kantaa
LOMAKE_ALV_OLETUS = "taide"

_KAKSI_DESIMAALIA = Decimal("0.01")


def ehdota_alv_kanta(kanava: str | None) -> str:
    """Käsin syötettävän myynnin ehdotettu ALV-kanta kanavan perusteella:
    KANAVA_ALV-kartan kanta, muuten LOMAKE_ALV_OLETUS."""
    if kanava is None:
        return LOMAKE_ALV_OLETUS
    return KANAVA_ALV.get(kanava, LOMAKE_ALV_OLETUS)


def _avain(teksti: str) -> str:
    """Vertailuavain: pienet kirjaimet, ei välilyöntejä, pilkku -> piste."""
    return "".join(teksti.lower().split()).replace(",", ".")


_TUNNISTETUT: dict[str, str] = {}
for _koodi, _nimi in ALV_KANNAT.items():
    _TUNNISTETUT[_avain(_koodi)] = _koodi
    _TUNNISTETUT[_avain(_nimi)] = _koodi
    _prosentti = f"{ALV_PROSENTIT[_koodi]}"  # "13.5"
    _TUNNISTETUT[_prosentti] = _koodi
    _TUNNISTETUT[_prosentti + "%"] = _koodi


def normalisoi_alv_kanta(arvo: object) -> str | None:
    """Tunnistaa ALV-kannan monessa muodossa ja palauttaa koodin ("taide" /
    "lahjatavara") tai None. Kelpaavat esim. "taide", "Taide (13,5 %)", "13,5",
    "13.5", "13,5 %", "25,5", "25.5%" sekä luku 13.5 (kirjainkoko ja välilyönnit
    eivät vaikuta). Tyhjä, NaN ja tunnistamaton arvo -> None."""
    if arvo is None or isinstance(arvo, bool):
        return None
    if isinstance(arvo, float) and math.isnan(arvo):
        return None
    return _TUNNISTETUT.get(_avain(str(arvo)))


def paattele_alv_kanta(
    kanava: str | None, kategoria: object, vihje: object = None
) -> str | None:
    """Päättelee rivin ALV-kannan järjestyksessä: 1) eksplisiittinen vihje
    (esim. Excelin alv_kanta-sarake), jos se
    tunnistetaan, 2) tuotekategoria (KATEGORIA_ALV), 3) kanavan oletus
    (KANAVA_ALV), 4) None."""
    vihjeesta = normalisoi_alv_kanta(vihje)
    if vihjeesta is not None:
        return vihjeesta
    if isinstance(kategoria, str) and kategoria.strip() in KATEGORIA_ALV:
        return KATEGORIA_ALV[kategoria.strip()]
    return KANAVA_ALV.get(kanava) if kanava is not None else None


def alv_osuus(brutto: float, kanta: str | None) -> float | None:
    """Bruttosummaan sisältyvä ALV (arvio): brutto × p / (100 + p), pyöristetty
    kahteen desimaaliin (puolet ylöspäin). None, jos kantaa ei tunneta."""
    if kanta not in ALV_PROSENTIT:
        return None
    prosentti = Decimal(str(ALV_PROSENTIT[kanta]))
    vero = Decimal(str(brutto)) * prosentti / (Decimal(100) + prosentti)
    return float(vero.quantize(_KAKSI_DESIMAALIA, rounding=ROUND_HALF_UP))
