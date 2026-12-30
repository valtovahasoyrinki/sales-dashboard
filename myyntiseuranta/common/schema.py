"""Yhteinen tietomalli kaikille myyntilähteille."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Myyntitapahtuma:
    """Yksi myyntitapahtuma, riippumatta siitä mistä lähteestä se tulee.

    Excel-tuonnin (connectors/excel_tuonti.py) ja käsin syötön on palautettava
    listat tätä tyyppiä olevia olioita, jotta common/-kerros ja dashboard.py
    voivat käsitellä dataa lähteestä riippumatta.
    """

    pvm: str
    kanava: str
    lahde: str
    ulkoinen_id: str | None
    maksutapa: str | None
    kategoria: str | None
    tuote: str | None
    maara: int
    summa: float
    alv_kanta: str | None = None
