"""Luo myyntikannan keksityillä myynneillä, jotta sovellusta voi kokeilla.

Käyttö:
    MYYNTI_DATA_KANSIO=/tmp/myynti-demo python demodata.py
    MYYNTI_DATA_KANSIO=/tmp/myynti-demo streamlit run app.py

Nimet ja summat ovat keksittyjä. Olemassa olevaan myyntikantaan ei kirjoiteta.
"""

import os
import random
import sys
from datetime import date

from common import tietokanta

TUOTTEET = [
    ("Maalaus, pieni", "taide", 180, 420),
    ("Juliste", "taide", 25, 45),
    ("Postikorttisetti", "taide", 9, 18),
    ("Keraaminen kulho", "lahjatavara", 28, 60),
    ("Kaulakoru", "lahjatavara", 35, 75),
]
JALLEENMYYJAT = ["Demo Galleria", "Esimerkkikauppa", "Mallipuoti"]


def luo(tanaan: date) -> int:
    arpa = random.Random(7)
    myyjat = [tietokanta.luo_jalleenmyyja(nimi) for nimi in JALLEENMYYJAT]
    messut = {}
    for vuosi in (tanaan.year - 1, tanaan.year):
        messut[vuosi] = tietokanta.luo_tapahtuma(
            f"Esimerkkimessut {vuosi}", f"{vuosi}-05-08", f"{vuosi}-05-10"
        )
    maara = 0

    def myy(pvm: date, kanava: str, **muut) -> None:
        nonlocal maara
        if pvm > tanaan:
            return
        tuote, kanta, alin, ylin = arpa.choice(TUOTTEET)
        tietokanta.tallenna_manuaalinen(
            tuote=tuote,
            summa=float(arpa.randint(alin, ylin)),
            alv_kanta=kanta,
            maara=1,
            kanava=kanava,
            pvm=pvm.isoformat(),
            **muut,
        )
        maara += 1

    for vuosi in (tanaan.year - 1, tanaan.year):
        kasvu = 1 if vuosi == tanaan.year else 0
        for kk in range(1, 13):
            for _ in range(arpa.randint(2, 4) + kasvu + (3 if kk in (11, 12) else 0)):
                kanava = arpa.choice(["taide_verkkokauppa", "lahjatavara_verkkokauppa", "ateljee"])
                myy(date(vuosi, kk, arpa.randint(1, 28)), kanava)
            if kk % 3 == 0:
                for myyja in myyjat:
                    myy(date(vuosi, kk, 28), "jalleenmyynti", jalleenmyyja_id=myyja)
        for paiva in (8, 9, 10):
            for _ in range(3):
                myy(date(vuosi, 5, paiva), "messut", tapahtuma_id=messut[vuosi])
    return maara


if __name__ == "__main__":
    if not os.environ.get("MYYNTI_DATA_KANSIO"):
        sys.exit("Anna MYYNTI_DATA_KANSIO, jotta demodata ei mene oikeaan myyntikantaan.")
    tietokanta.luo_taulu()
    if tietokanta.onko_myynteja():
        sys.exit("Kannassa on jo myyntejä. Demodataa ei lisätty.")
    print(f"Lisättiin {luo(date.today())} keksittyä myyntiä.")
