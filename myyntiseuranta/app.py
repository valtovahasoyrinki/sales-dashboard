"""Sovelluksen entry point. Käyttö: streamlit run app.py"""
from __future__ import annotations

import sys
from importlib.metadata import version

import streamlit as st

# Sovellus käyttää Streamlit 1.64:n ominaisuuksia (esim. selectboxin
# filter_mode). Python 3.9:llä pip asentaa vain Streamlit 1.50:n, joten
# vanha Python tai vanha virtuaaliympäristö kaataisi sivun epäselvään
# virheeseen. Tarkistetaan versiot ensin ja kerrotaan korjausohje.
PYTHON_MINIMI = (3, 11)
STREAMLIT_MINIMI = (1, 64)


def _versio_tuple(teksti: str) -> tuple[int, ...]:
    osat = []
    for osa in teksti.split(".")[:2]:
        numerot = "".join(merkki for merkki in osa if merkki.isdigit())
        osat.append(int(numerot or 0))
    return tuple(osat)


_streamlit_versio = version("streamlit")
if sys.version_info[:2] < PYTHON_MINIMI or _versio_tuple(_streamlit_versio) < STREAMLIT_MINIMI:
    st.set_page_config(page_title="Myyntiseuranta", layout="centered")
    st.error(
        "Myyntiseuranta tarvitsee Python 3.11:n (tai uudemman) ja Streamlit 1.64:n "
        "(tai uudemman).\n\n"
        f"Nyt käytössä: Python {sys.version.split()[0]}, Streamlit {_streamlit_versio}."
    )
    st.markdown(
        "Asenna uudempi Python (esim. python.org tai `brew install python@3.12`) "
        "ja luo virtuaaliympäristö uudelleen kansiossa `myyntiseuranta`:"
    )
    st.code(
        "rm -rf venv\n"
        "python3.12 -m venv venv\n"
        "source venv/bin/activate\n"
        "pip install -r requirements.txt\n"
        "streamlit run app.py",
        language="bash",
    )
    st.stop()

# Vasta versiotarkistuksen jälkeen, jotta vanha Python näyttää korjausohjeen
from common.ui import huomio_html, inject_css, nayta_logo  # noqa: E402
from common.varmuuskopio import varmuuskopioi  # noqa: E402

st.set_page_config(page_title="Myyntiseuranta", layout="wide")

etusivu = st.Page("dashboard.py", title="Etusivu", icon=":material/home:", default=True)
myynnit = st.Page("naytot/3_Myynnit.py", title="Myynnit", icon=":material/receipt_long:")
tapahtumat = st.Page("naytot/1_Tapahtumat.py", title="Tapahtumat", icon=":material/event:")
jalleenmyyjat = st.Page(
    "naytot/2_Jalleenmyyjat.py", title="Jälleenmyyjät", icon=":material/storefront:"
)
varmuuskopiot = st.Page(
    "naytot/4_Varmuuskopiot.py", title="Varmuuskopiot", icon=":material/backup:"
)

nayta_logo()
sivu = st.navigation([etusivu, myynnit, tapahtumat, jalleenmyyjat, varmuuskopiot])

# Ennen sivua: tallennukset päättyvät st.rerun()-kutsuun, joka keskeyttäisi myös
# sivun jälkeisen koodin. Näin kopio syntyy heti tallennusta seuraavalla ajolla ja
# ennen uuden version migraatioita.
varmuuskopio_tila = varmuuskopioi()
st.session_state["varmuuskopio_tila"] = varmuuskopio_tila
# Säiliö luodaan aina: sivun elementtien paikat eivät siirry ilmoituksen ilmestyessä,
# joten "+ Lisää myynti" -popover pysyy auki
with st.container(key="varmuuskopio-ilmoitus"):
    # Varmuuskopiot-sivu näyttää saman viestin itse
    if varmuuskopio_tila.ilmoitus and sivu is not varmuuskopiot:
        st.markdown(huomio_html(varmuuskopio_tila.ilmoitus), unsafe_allow_html=True)
        st.page_link(varmuuskopiot, label="Avaa varmuuskopiot")
if varmuuskopio_tila.vioittunut and sivu is not varmuuskopiot:
    inject_css()
    st.stop()  # muut sivut kaatuisivat tekniseen virheeseen

sivu.run()
