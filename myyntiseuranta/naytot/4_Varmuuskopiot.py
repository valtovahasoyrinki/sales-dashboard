"""Streamlit-sivu varmuuskopioiden tilaan, iCloud-kopiointiin ja palautukseen.

Käyttö:
    streamlit run app.py
    (tämä sivu näkyy navigaatiossa nimellä "Varmuuskopiot")
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from common.tietokanta import luo_taulu
from common.ui import (
    huomio_html,
    inject_css,
    muotoile_pvm,
    rakenna_sivuotsikko_html,
    tyhjenna_valimuisti,
    valitse_idlla,
)
from common.varmuuskopio import (
    Kopio,
    Tila,
    VarmuuskopioVirhe,
    Yhteenveto,
    aseta_icloud,
    icloud_paalla,
    icloud_saatavilla,
    icloudissa_lataamatta,
    kansio,
    listaa_kopiot,
    nykyinen_yhteenveto,
    paivan_kopio,
    palauta,
    tilannekuva,
    tutki,
)

load_dotenv()
tila: Tila = st.session_state["varmuuskopio_tila"]  # app.py asettaa joka ajolla
# Sivun on toimittava myös vioittuneella kannalla: palautusta tarvitaan juuri silloin
kanta_kunnossa = not tila.vioittunut
if kanta_kunnossa:
    try:
        luo_taulu()
    except sqlite3.Error:
        kanta_kunnossa = False

inject_css()

ICLOUD_AVAIN = "icloud_kopiointi_kytkin"


def _muotoile_hetki(hetki: datetime, kello: str = "%H.%M") -> str:
    return f"{muotoile_pvm(hetki.date().isoformat())} klo {hetki.strftime(kello)}"


def _kopion_nimi(kopio: Kopio, kello: str = "%H.%M") -> str:
    nimi = _muotoile_hetki(kopio.hetki, kello)
    if kopio.tyyppi == "turva":
        nimi += ", turvakopio"
    if kopio.sijainti == "icloud":
        nimi += " (iCloud)"
    elif kopio.sijainti == "icloud_muu":
        nimi += " (iCloud, toinen Mac)"
    return nimi


def _kopioiden_nimet(kopiot: list[Kopio]) -> dict[str, str]:
    """Polku -> yksilöllinen nimi. st.selectbox tunnistaa valinnan näkyvästä
    tekstistä: samannimisistä palautuisi aina ensimmäinen, siis väärä kopio."""
    minuutteina = [_kopion_nimi(kopio) for kopio in kopiot]
    nimet: dict[str, str] = {}
    for kopio, nimi in zip(kopiot, minuutteina):
        if minuutteina.count(nimi) > 1:
            nimi = _kopion_nimi(kopio, "%H.%M.%S")
        pohja, numero = nimi, 1
        while nimi in nimet.values():
            numero += 1
            nimi = f"{pohja} ({numero})"
        nimet[str(kopio.polku)] = nimi
    return nimet


def _myynteja(maara: int) -> str:
    return "1 myynti" if maara == 1 else f"{maara} myyntiä"


def _sisalto(yhteenveto: Yhteenveto) -> str:
    teksti = _myynteja(yhteenveto.myynteja)
    if yhteenveto.viimeisin_myynti:
        teksti += f", viimeisin {muotoile_pvm(yhteenveto.viimeisin_myynti)}"
    return f"{teksti}."


def _icloud_muuttui() -> None:
    try:
        aseta_icloud(st.session_state[ICLOUD_AVAIN])
    except sqlite3.Error:
        st.session_state["icloud_asetusvirhe"] = True


@st.dialog("Palautetaanko varmuuskopio?")
def _palautus_dialogi(lahde: Path | bytes) -> None:
    try:
        with st.spinner("Tarkistetaan kopiota…"):
            kopiossa = tutki(lahde)
    except VarmuuskopioVirhe as virhe:
        st.error(str(virhe))
        if st.button("Sulje", key="palautus_sulje"):
            st.rerun()
        return

    nykyinen = None if tila.vioittunut else nykyinen_yhteenveto()
    st.write(f"Kopiossa: {_sisalto(kopiossa)}")
    if nykyinen is None:
        st.write("Nykyisiä tietoja ei voi lukea.")
    else:
        st.write(f"Nyt sovelluksessa: {_sisalto(nykyinen)}")

    varoitus = (
        "Nykyiset tiedot korvataan kopion tiedoilla. Kopion jälkeen lisätyt myynnit "
        "poistuvat näkyvistä."
    )
    # Vioittuneesta tai tyhjästä kannasta ei synny turvakopiota: silloin säilytetään
    # tämän päivän kopio, jos sellainen on
    turvakopio_tulee = nykyinen is not None and not nykyinen.tyhja
    if turvakopio_tulee:
        varoitus += (
            " Nykyisistä tiedoista tallennetaan ensin turvakopio, joten voit perua "
            "palautuksen."
        )
    paivakopio_sailyy = not turvakopio_tulee and paivan_kopio(date.today()) is not None
    if paivakopio_sailyy:
        varoitus += " Tämän päivän varmuuskopio säilytetään."
    st.warning(varoitus)

    vahvista_sarake, peru_sarake = st.columns(2)
    with vahvista_sarake:
        vahvistettu = st.button("Korvaa ja palauta", key="palautus_vahvista", type="primary")
    with peru_sarake:
        if st.button("Peruuta", key="palautus_peruuta"):
            st.rerun()
    if not vahvistettu:
        return

    try:
        palautettu = palauta(lahde)
    except VarmuuskopioVirhe as virhe:
        st.error(str(virhe))
        return
    viesti = f"Varmuuskopio palautettu: {_myynteja(palautettu.myynteja)}."
    if turvakopio_tulee:
        viesti += " Aiemmat tiedot löytyvät luettelosta nimellä ”turvakopio”."
    elif paivakopio_sailyy:
        viesti += (
            " Tämän päivän aiempi varmuuskopio löytyy luettelosta nimellä "
            "”turvakopio”."
        )
    if nykyinen is None:
        viesti += " Tarkista, onko iCloud-kopiointi päällä."
    tyhjenna_valimuisti()
    # Istunnossa voi olla rivi-id:itä (esim. poistettava rivi), jotka osuisivat
    # palautetussa kannassa väärään riviin
    st.session_state.clear()
    st.session_state["varmuuskopio_viesti"] = viesti
    st.rerun()


# --- Ylätunniste: brändi -----------------------------------------------------------

with st.container(key="header"):
    st.markdown(rakenna_sivuotsikko_html("Varmuuskopiot"), unsafe_allow_html=True)

if st.session_state.get("varmuuskopio_viesti"):
    st.success(st.session_state.pop("varmuuskopio_viesti"))

icloud = icloud_paalla()
# Jos vioittuneen kannan asetusta ei voi lukea, iCloud-kopiot voivat olla ainoat.
# Kesken olevan viennin aikana iCloud-kansion luku voisi jäädä odottamaan.
lue_icloud = tila.icloud != "kesken" and (
    icloud if icloud is not None else tila.vioittunut and icloud_saatavilla()
)


# --- Tila ja lataus ------------------------------------------------------------------

with st.container(key="varmuuskopio-tila-kortti"):
    st.markdown('<div class="kortti-otsikko">Varmuuskopio</div>', unsafe_allow_html=True)
    if tila.tilanne == "virhe":
        st.markdown(huomio_html(tila.virhe), unsafe_allow_html=True)
    elif tila.tilanne == "ei_tietoja":
        if tila.ilmoitus:
            st.markdown(huomio_html(tila.ilmoitus), unsafe_allow_html=True)
        else:
            st.write(
                "Ei vielä varmuuskopioitavaa. Kopio tehdään automaattisesti, kun lisäät "
                "ensimmäisen myynnin."
            )
    else:
        st.write("Varmuuskopio on ajan tasalla.")
        st.write(f"Viimeisin muutos kopioitu {_muotoile_hetki(tila.viimeisin.hetki)}.")
    st.caption(
        "Kopio tehdään automaattisesti aina, kun tiedot muuttuvat. Kopiot ovat tällä "
        "Macilla kansiossa:"
    )
    st.code(str(kansio()), language=None, wrap_lines=True)
    if kanta_kunnossa and not icloud:
        st.caption(
            "Kopiot ovat vain tällä Macilla. Tallenna kopio välillä myös muistitikulle "
            "tai ota iCloud-kopiointi käyttöön."
        )
    if tila.tilanne != "ei_tietoja":
        try:
            ladattava = tilannekuva()
        except VarmuuskopioVirhe:
            ladattava = None
        if ladattava is not None:
            st.download_button(
                "Lataa varmuuskopio",
                data=ladattava,
                file_name=f"myynti-{date.today().isoformat()}.db",
                mime="application/octet-stream",
                key="varmuuskopio_lataa",
                on_click="ignore",
            )


# --- iCloud --------------------------------------------------------------------------

if kanta_kunnossa and (icloud or icloud_saatavilla()):
    with st.container(key="varmuuskopio-icloud-kortti"):
        st.markdown('<div class="kortti-otsikko">Kopio iCloudiin</div>', unsafe_allow_html=True)
        st.session_state[ICLOUD_AVAIN] = bool(icloud)  # arvo aina kannasta
        st.toggle(
            "Tallenna kopio myös iCloud Driveen", key=ICLOUD_AVAIN, on_change=_icloud_muuttui
        )
        if st.session_state.pop("icloud_asetusvirhe", False):
            st.error("Asetusta ei voitu tallentaa. Yritä uudelleen.")
        if tila.icloud == "virhe":
            st.markdown(huomio_html(tila.icloud_virhe), unsafe_allow_html=True)
        elif tila.icloud == "kesken":
            st.write("iCloud-kopiota tallennetaan.")
        elif tila.icloud == "ajan_tasalla":
            st.write("iCloud-kopio on tallennettu kansioon iCloud Drive / Myyntiseuranta.")
        st.caption(
            "Kopio auttaa, jos tämä Mac hajoaa tai katoaa. iCloudiin tallentuvat kaikki "
            "sovelluksen tiedot: myynnit, tapahtumat ja jälleenmyyjien nimet, sijainnit ja "
            "provisiot. iCloud on Applen pilvipalvelu."
        )
        st.caption("Mac voi kysyä lupaa käyttää iCloud Drivea. Valitse Salli.")
        st.caption(
            "Jos otat kopioinnin pois, aiemmat kopiot jäävät iCloudiin. Voit poistaa ne "
            "Finderissa."
        )


# --- Palautus ------------------------------------------------------------------------

with st.container(key="varmuuskopio-palautus-kortti"):
    st.markdown(
        '<div class="kortti-otsikko selitteella">Palauta varmuuskopio</div>'
        '<div class="kortti-selite">Palautus korvaa kaikki nykyiset tiedot valitulla '
        "kopiolla.</div>",
        unsafe_allow_html=True,
    )
    kopiot = listaa_kopiot(lue_icloud)
    if kopiot:
        valittu = valitse_idlla(
            "Valitse kopio", "palautettava_kopio", _kopioiden_nimet(kopiot)
        )
        if st.button("Palauta valittu kopio", key="palauta_kopio"):
            _palautus_dialogi(Path(valittu))
    else:
        st.caption("Ei vielä varmuuskopioita.")
    if lue_icloud and icloudissa_lataamatta() > 0:
        st.caption(
            "Osa kopioista on vain iCloudissa. Lataa ne Finderissa, niin ne näkyvät tässä."
        )

    tiedosto = st.file_uploader(
        "Tai valitse tiedosto, esimerkiksi muistitikulta", type=["db"], key="palautettava_tiedosto"
    )
    if tiedosto is not None and st.button("Palauta valittu tiedosto", key="palauta_tiedosto"):
        _palautus_dialogi(tiedosto.getvalue())
    if kanta_kunnossa:
        st.caption(
            "Uudella Macilla: ota ensin iCloud-kopiointi käyttöön, niin vanhan Macin kopiot "
            "näkyvät luettelossa."
        )
