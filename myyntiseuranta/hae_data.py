"""Tuo ateljeen Excel-myynnit SQLite-kantaan.

Käyttö:
    python hae_data.py              # viimeiset 90 päivää
    python hae_data.py --paivia 400 # pidempi historia (esim. vuosivertailua varten)
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from dotenv import load_dotenv

from common.schema import Myyntitapahtuma
from common.tietokanta import (
    linkita_myynnit_tapahtumiin,
    luo_taulu,
    tallenna,
    taydenna_alv_kannat,
)
from connectors import excel_tuonti

OLETUS_PAIVIA = 90


def _positiivinen_kokonaisluku(arvo: str) -> int:
    try:
        luku = int(arvo)
    except ValueError:
        raise argparse.ArgumentTypeError(f"ei kokonaisluku: {arvo!r}") from None
    if luku < 1:
        raise argparse.ArgumentTypeError("päivien määrän pitää olla vähintään 1")
    return luku


def main(argv: list[str] | None = None) -> None:
    jasennin = argparse.ArgumentParser(
        description="Tuo ateljeen Excel-myynnit SQLite-kantaan."
    )
    jasennin.add_argument(
        "--paivia",
        type=_positiivinen_kokonaisluku,
        default=OLETUS_PAIVIA,
        help=f"kuinka monta päivää taaksepäin haetaan (oletus {OLETUS_PAIVIA})",
    )
    argumentit = jasennin.parse_args(argv)

    load_dotenv()
    luo_taulu()

    alkupvm = date.today() - timedelta(days=argumentit.paivia)
    loppupvm = date.today()

    print(f"Haetaan myyntidataa väliltä {alkupvm} - {loppupvm}\n")

    kaikki_rivit: list[Myyntitapahtuma] = []

    try:
        rivit = excel_tuonti.hae_myynnit(alkupvm, loppupvm)
        print(f"excel (ateljee): {len(rivit)} riviä")
        kaikki_rivit.extend(rivit)
    except Exception as virhe:
        print(f"VIRHE haettaessa lähteestä excel (ateljee): {virhe}")

    uusia, ohitettu = tallenna(kaikki_rivit)
    taydennetty = taydenna_alv_kannat()
    print(f"ALV-kanta täydennetty {taydennetty} riville")

    konfliktit = linkita_myynnit_tapahtumiin()
    if konfliktit:
        for k in konfliktit:
            print(
                f"VAROITUS: rivi {k['rivi_id']} ({k['pvm']}) osuu useampaan "
                f"tapahtumaan: {', '.join(e['nimi'] for e in k['ehdokastapahtumat'])}"
            )

    print(f"\nYhteensä {len(kaikki_rivit)} riviä käsitelty.")
    print(f"Tallennettu: {uusia} uutta, {ohitettu} jo olemassa (tai ohitettu).")


if __name__ == "__main__":
    main()
