"""Excel-tuonti ateljeen myynneille."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pandas as pd

from common.alv import paattele_alv_kanta
from common.schema import Myyntitapahtuma

VAADITUT_SARAKKEET = ["pvm", "tuote", "kategoria", "maara", "summa", "maksutapa"]
# Valinnainen sarake: "taide"/"lahjatavara" tai "13,5"/"25,5". Jos sarake puuttuu
# tai arvoa ei tunnisteta, ALV-kanta päätellään kategoriasta (common/alv.py).
ALV_SARAKE = "alv_kanta"
KANAVA = "ateljee"

PROJEKTIN_JUURI = Path(__file__).resolve().parent.parent


def hae_myynnit(alkupvm: date, loppupvm: date) -> list[Myyntitapahtuma]:
    """Lukee ateljeen myynnit Excel-tiedostosta (polku EXCEL_TIEDOSTO-ympäristömuuttujasta)."""
    excel_polku = os.getenv("EXCEL_TIEDOSTO")
    if not excel_polku:
        print(
            "EXCEL_TIEDOSTO-ympäristömuuttujaa ei ole asetettu. "
            "Aseta se .env-tiedostoon, esim. EXCEL_TIEDOSTO=data/excel_pohja.xlsx"
        )
        return []

    polku = Path(excel_polku)
    if not polku.is_absolute():
        polku = PROJEKTIN_JUURI / polku
    if not polku.exists():
        print(f"Excel-tiedostoa ei löytynyt polusta: {polku}")
        return []

    df = pd.read_excel(polku)

    puuttuvat = [s for s in VAADITUT_SARAKKEET if s not in df.columns]
    if puuttuvat:
        print(f"Excel-tiedostosta puuttuu vaadittuja sarakkeita: {', '.join(puuttuvat)}")
        return []

    if df.empty:
        print("Excel-tiedosto on tyhjä.")
        return []

    tulokset: list[Myyntitapahtuma] = []
    for juokseva_indeksi, rivi in enumerate(df.itertuples(), start=1):
        try:
            pvm_date = pd.to_datetime(rivi.pvm).date()
        except (ValueError, TypeError):
            print(
                f"Ohitettu Excel-rivi {juokseva_indeksi}: "
                f"virheellinen päivämäärä {rivi.pvm!r}"
            )
            continue

        try:
            summa = float(rivi.summa)
        except (ValueError, TypeError):
            print(
                f"Ohitettu Excel-rivi {juokseva_indeksi}: "
                f"virheellinen summa {rivi.summa!r}"
            )
            continue

        try:
            maara = 1 if pd.isna(rivi.maara) else int(rivi.maara)
        except (ValueError, TypeError):
            print(
                f"Ohitettu Excel-rivi {juokseva_indeksi}: "
                f"virheellinen määrä {rivi.maara!r}"
            )
            continue

        maksutapa = "muu" if pd.isna(rivi.maksutapa) else rivi.maksutapa

        if not (alkupvm <= pvm_date <= loppupvm):
            continue

        pvm_str = pvm_date.isoformat()
        tulokset.append(
            Myyntitapahtuma(
                pvm=pvm_str,
                kanava=KANAVA,
                lahde="excel",
                ulkoinen_id=f"EXCEL-{pvm_str}-{juokseva_indeksi:03d}",
                maksutapa=maksutapa,
                kategoria=rivi.kategoria,
                tuote=rivi.tuote,
                maara=maara,
                summa=summa,
                alv_kanta=paattele_alv_kanta(
                    KANAVA, rivi.kategoria, vihje=getattr(rivi, ALV_SARAKE, None)
                ),
            )
        )
    return tulokset
