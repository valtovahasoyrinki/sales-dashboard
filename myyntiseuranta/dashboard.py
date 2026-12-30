"""Streamlit-dashboard myyntidatan tarkasteluun (etusivu): yksi vuosi kerrallaan.

Käyttö:
    streamlit run app.py
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from common.mittarit import (
    alv_erittely,
    alv_jaksot,
    ensimmainen_pvm,
    jalleenmyyjien_vuosi,
    kelpo_rivit,
    myyntivuodet,
    rajaa_rivit,
    rivien_summa,
    top_tuotteet,
    viimeisimmat_myynnit,
    vuoden_kuukaudet,
    vuoden_rivit,
    vuoden_tapahtumat,
    vuoden_tunnusluvut,
    vuosivertailu,
)
from common.alv import ehdota_alv_kanta
from common.syote import parsi_eur
from common.tietokanta import (
    hae_jalleenmyyjat,
    hae_tapahtuma,
    hae_tapahtumat,
    linkita_myynnit_tapahtumiin,
    luo_taulu,
    tallenna_manuaalinen,
)
from common.ui import (
    ALV_KANNAT,
    ALV_LYHYTNIMET,
    KANAVA_NIMET,
    PVM_MAX,
    PVM_MIN,
    alusta_valinta,
    hae_kaikki_cached,
    huomio_html,
    inject_css,
    md_teksti,
    muotoile_eur,
    muotoile_pvm,
    pida_valinta,
    rakenna_alv_erittely_html,
    rakenna_jalleenmyyjavuosi_html,
    rakenna_kanavapalkit_html,
    rakenna_tapahtumalista_html,
    rakenna_taulukko_html,
    rakenna_top_lista_html,
    rakenna_tunnusluvut_html,
    rakenna_vuosi_html,
    rakenna_vuosikaavio,
    tyhjenna_valimuisti,
    valitse_idlla,
    vuosikaavion_varit,
)

load_dotenv()
luo_taulu()

VUOSI_AVAIN = "etusivu_vuosi"
VUOSI_TANAAN = "etusivu_vuosi_tanaan"  # kalenterivuosi, jolloin valinta tehtiin
ALV_JAKSO_AVAIN = "etusivu_alv_jakso"
ALV_JAKSO_OLETUS = "vuosi"
JALLEENMYYJIA_ENINTAAN = 8


def _muotoile_tapahtuma(tapahtuma: dict) -> str:
    return (
        f"{tapahtuma['nimi']} ({muotoile_pvm(tapahtuma['alkupvm'])} – "
        f"{muotoile_pvm(tapahtuma['loppupvm'])})"
    )


def _tapahtuma_valittu() -> None:
    """Tapahtuman vaihto siirtää päivämäärän tapahtuman alkuun (tai tähän
    päivään, jos tapahtumaa ei valita). Päivämäärää voi muokata sen jälkeen."""
    tapahtuma_id = st.session_state["lisaa_myynti_tapahtuma"]
    tapahtuma = hae_tapahtuma(tapahtuma_id) if tapahtuma_id else None  # 0 = ei tapahtumaa
    uusi_pvm = date.today()
    if tapahtuma is not None:
        try:
            uusi_pvm = date.fromisoformat(str(tapahtuma["alkupvm"])[:10])
        except ValueError:
            pass  # tunnistamaton alkupäivä kannassa -> jätetään tämä päivä
    st.session_state["lisaa_myynti_pvm"] = uusi_pvm


def _kanava_vaihtui() -> None:
    """Kanavan vaihto vaihtaa lomakkeen ALV-kannan kanavan oletukseen
    (esim. lahjatavara-verkkokauppa -> lahjatavara). Kantaa voi muuttaa sen
    jälkeen; valinta säilyy, kunnes kanava vaihdetaan uudelleen."""
    st.session_state["lisaa_myynti_alv_kanta"] = ehdota_alv_kanta(
        st.session_state.get("lisaa_myynti_kanava")
    )


def _vuosi_vaihtui() -> None:
    """Merkitsee valinnan tehdyksi tänä vuonna, jottei vuodenvaihteen nollaus
    (ks. alempana) pyyhi juuri tehtyä valintaa."""
    vuosi_nyt = date.today().year
    pida_valinta(VUOSI_AVAIN, vuosi_nyt)
    st.session_state[VUOSI_TANAAN] = vuosi_nyt


def _lisaa_myynti_sisalto(nakyva_vuosi: int) -> None:
    """"+ Lisää myynti" -popoverin sisältö (kanavakohtaiset kentät, lomake,
    validointi ja onnistumisviesti). nakyva_vuosi = etusivulla valittu vuosi."""
    kanava = st.selectbox(
        "Kanava",
        options=list(KANAVA_NIMET.keys()),
        format_func=lambda k: KANAVA_NIMET.get(k, k),
        key="lisaa_myynti_kanava",
        on_change=_kanava_vaihtui,
        filter_mode=None,
    )
    # Ensimmäisellä piirrolla (tai kun widgetin tila on poistunut) ALV-kanta
    # alustetaan kanavan oletukseen; muuten käyttäjän valinta säilyy.
    st.session_state.setdefault("lisaa_myynti_alv_kanta", ehdota_alv_kanta(kanava))

    valittu_jalleenmyyja_id = None
    if kanava == "jalleenmyynti":
        jalleenmyyjat = hae_jalleenmyyjat()
        if not jalleenmyyjat:
            st.warning(
                "Ei vielä jälleenmyyjiä. Luo ensin jälleenmyyjä "
                "Jälleenmyyjät-sivulla."
            )
        else:
            # Valinta id:llä (ei dictillä): säilyy, vaikka nimi muuttuisi
            valittu_jalleenmyyja_id = valitse_idlla(
                "Jälleenmyyjä",
                "lisaa_myynti_jalleenmyyja",
                {j["id"]: j["nimi"] for j in jalleenmyyjat},
            )

    # Messuille: tapahtuman ja päivämäärän valinta (muut kanavat tallentuvat
    # aina tälle päivälle ilman käsin valittua tapahtumaa)
    valittu_tapahtuma = None
    myynti_pvm = None
    if kanava == "messut":
        tapahtumat_valinnat = {t["id"]: t for t in hae_tapahtumat()}
        # 0 = "ei tapahtumaa" (None näyttäisi Streamlitin englanninkielisen
        # "Choose an option" -tekstin)
        valittu_tapahtuma_id = valitse_idlla(
            "Tapahtuma",
            "lisaa_myynti_tapahtuma",
            {
                0: "Ei tapahtumaa (linkitetään automaattisesti päivämäärän perusteella)",
                **{tid: _muotoile_tapahtuma(t) for tid, t in tapahtumat_valinnat.items()},
            },
            oletus=0,
            muutos=_tapahtuma_valittu,
        )
        if not tapahtumat_valinnat:
            st.caption("Ei vielä tapahtumia – luo tapahtuma Tapahtumat-sivulla.")
        valittu_tapahtuma = tapahtumat_valinnat.get(valittu_tapahtuma_id)

        st.session_state.setdefault("lisaa_myynti_pvm", date.today())
        myynti_pvm = st.date_input(
            "Päivämäärä",
            key="lisaa_myynti_pvm",
            min_value=PVM_MIN,
            max_value=PVM_MAX,
            format="DD.MM.YYYY",
        )
        if valittu_tapahtuma is not None and not (
            valittu_tapahtuma["alkupvm"]
            <= myynti_pvm.isoformat()
            <= valittu_tapahtuma["loppupvm"]
        ):
            st.warning(
                "Päivämäärä ei osu tapahtuman aikavälille "
                f"({muotoile_pvm(valittu_tapahtuma['alkupvm'])} – "
                f"{muotoile_pvm(valittu_tapahtuma['loppupvm'])})."
            )

    # Lomaketta ei tyhjennetä automaattisesti (clear_on_submit=False), jotta
    # virheellinen syöte jää korjattavaksi; onnistuneen tallennuksen jälkeen
    # kentät tyhjennetään seuraavalla ajolla ennen lomakkeen piirtoa.
    if st.session_state.pop("lisaa_myynti_tyhjenna", False):
        st.session_state["lisaa_myynti_tuote"] = ""
        st.session_state["lisaa_myynti_summa"] = ""

    with st.form("lisaa_myynti_lomake", clear_on_submit=False):
        tuote = st.text_input("Tuotteen nimi", key="lisaa_myynti_tuote")
        alv_kanta = st.selectbox(
            "ALV-kanta",
            options=list(ALV_KANNAT.keys()),
            format_func=lambda a: ALV_KANNAT.get(a, a),
            key="lisaa_myynti_alv_kanta",
            filter_mode=None,
        )
        summa_teksti = st.text_input(
            "Hinta / summa €", key="lisaa_myynti_summa", placeholder="esim. 12,50"
        )
        lahetetty = st.form_submit_button("Lisää myynti")

    if lahetetty:
        summa = None
        summa_virhe = None
        try:
            summa = parsi_eur(summa_teksti)
        except ValueError as virhe:
            summa_virhe = str(virhe)

        if not tuote.strip():
            st.error("Tuotteen nimi ei voi olla tyhjä.")
        elif summa_virhe is not None:
            st.error(summa_virhe)
        elif summa is None:
            st.error("Summa puuttuu.")
        elif summa <= 0:
            st.error("Summan pitää olla suurempi kuin 0.")
        elif kanava == "jalleenmyynti" and valittu_jalleenmyyja_id is None:
            st.error("Valitse jälleenmyyjä.")
        else:
            pvm = myynti_pvm or date.today()
            tallenna_manuaalinen(
                tuote.strip(),
                summa=summa,
                kanava=kanava,
                alv_kanta=alv_kanta,
                jalleenmyyja_id=valittu_jalleenmyyja_id,
                pvm=pvm.isoformat(),
                tapahtuma_id=(
                    valittu_tapahtuma["id"] if valittu_tapahtuma is not None else None
                ),
            )
            if valittu_tapahtuma is None:
                linkita_myynnit_tapahtumiin()
            tyhjenna_valimuisti()
            # ALV-kannan valinta säilyy seuraavaa myyntiä varten, joten
            # viesti kertoo, millä kannalla myynti tallentui
            viesti = f'Myynti "{tuote.strip()}" lisätty {muotoile_pvm(pvm.isoformat())}'
            if valittu_tapahtuma is not None:
                viesti += f' tapahtumaan "{valittu_tapahtuma["nimi"]}"'
            viesti += f" ({ALV_LYHYTNIMET[alv_kanta]})."
            if pvm.year != nakyva_vuosi:
                viesti += f" Se näkyy vuoden {pvm.year} luvuissa."
            st.session_state["myynti_lisatty_viesti"] = viesti
            st.session_state["lisaa_myynti_tyhjenna"] = True
            st.rerun()

    # Onnistumisviesti popoverin sisällä lomakkeen ja virheiden jälkeen
    if st.session_state.get("myynti_lisatty_viesti"):
        st.success(md_teksti(st.session_state.pop("myynti_lisatty_viesti")))


def _avaa_myynnit(alku: date, loppu: date, vain_ilman_alvia: bool = False) -> None:
    """Avaa Myynnit-sivun valmiiksi rajattuna. Rajaus asetetaan sivun omiin
    widget-avaimiin, joten sitä voi muuttaa siellä tavalliseen tapaan. Päivät
    rajataan kenttien sallimalle välille."""
    st.session_state["myynnit_alku"] = min(max(alku, PVM_MIN), PVM_MAX)
    st.session_state["myynnit_loppu"] = min(max(loppu, PVM_MIN), PVM_MAX)
    st.session_state["myynnit_haku"] = ""
    st.session_state["myynnit_kanavat"] = list(KANAVA_NIMET)
    st.session_state["myynnit_alv"] = ["ei"] if vain_ilman_alvia else ["taide", "lahjatavara", "ei"]
    st.switch_page("naytot/3_Myynnit.py")


inject_css()

# Kaikki vuoden luvut lasketaan samasta rivilistasta, jotta summat täsmäävät.
# Rivit, joiden päivämäärä ei kelpaa, jäävät niistä pois (kerrotaan vuosikortissa).
tanaan = date.today()
rivit_kannassa = hae_kaikki_cached()
rivit_kaikki = kelpo_rivit(rivit_kannassa)
ensimmainen = ensimmainen_pvm(rivit_kaikki)

# Vuodenvaihteessa auki jäänyt sivu palaa kuluvaan vuoteen, ellei käyttäjä juuri
# itse vaihtanut vuotta (_vuosi_vaihtui on ajettu jo ennen tätä)
if st.session_state.get(VUOSI_TANAAN) != tanaan.year:
    st.session_state.pop(f"{VUOSI_AVAIN}_valinta", None)
    st.session_state[VUOSI_TANAAN] = tanaan.year


# --- Yläpalkki: otsikko, vuosi ja Lisää myynti -----------------------------------------

with st.container(key="header"):
    with st.container(
        horizontal=True,
        horizontal_alignment="distribute",
        vertical_alignment="center",
        gap="medium",
        key="ylapalkki",
    ):
        with st.container(key="ylapalkki-otsikko"):
            st.markdown(
                '<div class="ylapalkki-otsikko" role="heading" aria-level="1">'
                "Myynnin yleiskuva</div>",
                unsafe_allow_html=True,
            )
        with st.container(
            horizontal=True,
            width="content",
            vertical_alignment="center",
            gap="small",
            key="ylapalkki-toiminnot",
        ):
            # Ei mitään ehdollista ennen popoveria: jos elementtejä ilmestyy tai
            # katoaa sen edeltä, Streamlit rakentaa popoverin uudelleen suljettuna.
            # Siksi vuosivalitsin piirretään myös, kun vuosia on vain yksi.
            with st.container(width=120, key="etusivu-vuosi"):
                vuodet = myyntivuodet(rivit_kaikki, tanaan)
                alusta_valinta(VUOSI_AVAIN, tanaan.year, vuodet)
                vuosi = st.selectbox(
                    "Vuosi",
                    options=vuodet,
                    key=VUOSI_AVAIN,
                    on_change=_vuosi_vaihtui,
                    label_visibility="collapsed",
                    filter_mode=None,
                )
            with st.popover("+ Lisää myynti", type="primary", key="lisaa-myynti-popover"):
                _lisaa_myynti_sisalto(vuosi)

if not rivit_kannassa:
    st.markdown(
        '<div class="tyhja-tila">Ei vielä myyntejä. Lisää ensimmäinen '
        "&quot;+ Lisää myynti&quot; -painikkeesta.</div>",
        unsafe_allow_html=True,
    )
    st.stop()


# --- Laskenta ------------------------------------------------------------------------

rivit = vuoden_rivit(rivit_kaikki, vuosi)
jalleenmyyjat = hae_jalleenmyyjat()
tapahtumat = hae_tapahtumat()
df = pd.DataFrame(rivit)
if rivit:
    df["kanava_nimi"] = df["kanava"].map(KANAVA_NIMET).fillna(df["kanava"])


# --- Vuoden myynti kuukausittain -------------------------------------------------------

with st.container(key="vuosi-kortti"):
    kuukaudet = vuoden_kuukaudet(rivit_kaikki, vuosi, tanaan, ensimmainen)
    st.markdown(
        rakenna_vuosi_html(
            vuosi,
            rivien_summa(rivit),
            vuosivertailu(rivit_kaikki, vuosi, tanaan, ensimmainen),
            vuosikaavion_varit(kuukaudet),
            viime_vuosi_mukana=any(k["viime_vuosi"] for k in kuukaudet),
        ),
        unsafe_allow_html=True,
    )
    st.altair_chart(rakenna_vuosikaavio(kuukaudet, vuosi), width="stretch", theme=None)
    st.markdown(
        rakenna_tunnusluvut_html(vuoden_tunnusluvut(rivit_kaikki, vuosi, tanaan, ensimmainen)),
        unsafe_allow_html=True,
    )
    ohitettu = len(rivit_kannassa) - len(rivit_kaikki)
    if ohitettu > 0:
        st.caption(
            f"{ohitettu} {'myyntirivi' if ohitettu == 1 else 'myyntiriviä'} ei näy missään "
            "vuodessa, koska päivämäärä puuttuu tai on virheellinen."
        )


# --- Jälleenmyyjät ---------------------------------------------------------------------

with st.container(key="jalleenmyyjat-kortti"):
    kortit = jalleenmyyjien_vuosi(jalleenmyyjat, rivit_kaikki, vuosi, tanaan)
    jm_rivit = [r for r in rivit if r["kanava"] == "jalleenmyynti"]
    selite = ""
    if kortit or jm_rivit:
        selite = f"Yhteensä {muotoile_eur(rivien_summa(jm_rivit))} vuonna {vuosi}."
    if vuosi == tanaan.year and any((k["vertailu_summa"] or 0) > 0 for k in kortit):
        selite += f" Vuosi {vuosi - 1} kunkin viimeisimpään tilityskuukauteen asti."
    with st.container(
        horizontal=True,
        horizontal_alignment="distribute",
        vertical_alignment="center",
        key="jm-otsikkorivi",
    ):
        st.markdown(
            '<div class="kortti-otsikko selitteella">Jälleenmyyjät</div>'
            f'<div class="kortti-selite">{selite}</div>',
            unsafe_allow_html=True,
            width="content",
        )
        # st.page_link eikä href: tavallinen linkki lataisi sivun uudelleen
        # ja nollaisi session_staten (valinnat)
        with st.container(
            horizontal=True,
            width="content",
            vertical_alignment="center",
            gap="small",
            key="jm-linkit",
        ):
            if st.button(
                "Kirjaa tilitys", key="etusivu_kirjaa_tilitys", type="tertiary", icon=":material/add:"
            ):
                # Avaa sivun "Kirjaa tilitys" -osion (osion tila on tässä avaimessa)
                st.session_state["tilitys_osio"] = True
                st.switch_page("naytot/2_Jalleenmyyjat.py")
            st.page_link("naytot/2_Jalleenmyyjat.py", label="Kaikki")
    st.markdown(
        rakenna_jalleenmyyjavuosi_html(kortit[:JALLEENMYYJIA_ENINTAAN], vuosi),
        unsafe_allow_html=True,
    )
    muut = kortit[JALLEENMYYJIA_ENINTAAN:]
    if muut:
        st.caption(
            f"Lisäksi {len(muut)} {'muu' if len(muut) == 1 else 'muuta'}, "
            f"yhteensä {muotoile_eur(sum(k['summa'] for k in muut))}."
        )
    jm_idt = {j["id"] for j in jalleenmyyjat}
    liittamatta = rivien_summa([r for r in jm_rivit if r["jalleenmyyja_id"] not in jm_idt])
    if liittamatta != 0:
        st.caption(
            f"Mukana {muotoile_eur(liittamatta)} myyntiä, jota ei ole liitetty jälleenmyyjään."
        )


# --- Kanavat, tuotteet, tapahtumat -------------------------------------------------------

kanava_sarake, tuote_sarake, tapahtuma_sarake = st.columns(3, gap="medium")

with kanava_sarake:
    with st.container(key="kanava-kortti"):
        st.markdown('<div class="kortti-otsikko">Myynti kanavittain</div>', unsafe_allow_html=True)
        kanavittain = (
            df.groupby("kanava_nimi")["summa"].sum().sort_values(ascending=False).items()
            if rivit
            else []
        )
        st.markdown(rakenna_kanavapalkit_html(list(kanavittain)), unsafe_allow_html=True)

with tuote_sarake:
    with st.container(key="top-tuotteet-kortti"):
        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
            key="top-otsikkorivi",
        ):
            st.markdown(
                '<div class="kortti-otsikko">Myydyimmät</div>',
                unsafe_allow_html=True,
                width="content",
            )
            alusta_valinta("top_tuotteet_mittari", "€", ["€", "kpl"])
            mittari_valinta = st.segmented_control(
                "Mittari",
                options=["€", "kpl"],
                key="top_tuotteet_mittari",
                on_change=pida_valinta,
                args=("top_tuotteet_mittari", "€"),
                label_visibility="collapsed",
            )
        mittari = "maara" if mittari_valinta == "kpl" else "summa"
        st.markdown(
            rakenna_top_lista_html(
                top_tuotteet(df, 5, mittari), "kpl" if mittari == "maara" else "eur"
            ),
            unsafe_allow_html=True,
        )

with tapahtuma_sarake:
    with st.container(key="etusivu-tapahtumat-kortti"):
        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
            key="tapahtumat-otsikkorivi",
        ):
            st.markdown(
                '<div class="kortti-otsikko">Tapahtumat</div>',
                unsafe_allow_html=True,
                width="content",
            )
            st.page_link("naytot/1_Tapahtumat.py", label="Kaikki")
        st.markdown(
            rakenna_tapahtumalista_html(
                vuoden_tapahtumat(tapahtumat, rivit_kannassa, vuosi, tanaan), vuosi
            ),
            unsafe_allow_html=True,
        )


# --- ALV-yhteenveto ----------------------------------------------------------------------

nimet_jm = {j["id"]: j["nimi"] for j in jalleenmyyjat}
nimet_tapahtumat = {t["id"]: t["nimi"] for t in tapahtumat}

with st.container(key="alv-kanta-kortti"):
    jaksot = alv_jaksot(vuosi)
    with st.container(
        horizontal=True,
        horizontal_alignment="distribute",
        vertical_alignment="center",
        key="alv-otsikkorivi",
    ):
        st.markdown(
            '<div class="kortti-otsikko selitteella">ALV-yhteenveto</div>'
            '<div class="kortti-selite">Arvio myyntisummista, tarkista kirjanpidosta.</div>',
            unsafe_allow_html=True,
            width="content",
        )
        alusta_valinta(ALV_JAKSO_AVAIN, ALV_JAKSO_OLETUS, list(jaksot))
        jakso = st.selectbox(
            "Jakso",
            options=list(jaksot),
            format_func=lambda avain: jaksot[avain][0],
            key=ALV_JAKSO_AVAIN,
            on_change=pida_valinta,
            args=(ALV_JAKSO_AVAIN, ALV_JAKSO_OLETUS),
            label_visibility="collapsed",
            filter_mode=None,
            width=260,
        )
    _, jakson_alku, jakson_loppu = jaksot[jakso]
    jakson_rivit = rajaa_rivit(rivit, jakson_alku, jakson_loppu)
    if not jakson_rivit:
        st.markdown(
            '<div class="kortti-tyhja">Ei myyntejä valitulla jaksolla.</div>',
            unsafe_allow_html=True,
        )
    else:
        erittely = alv_erittely(pd.DataFrame(jakson_rivit))
        st.markdown(
            f'<div class="taulukko-kaari">{rakenna_alv_erittely_html(erittely)}</div>',
            unsafe_allow_html=True,
        )
        maarittelematon = sum(k["summa"] for k in erittely if k["kanta"] is None)
        if maarittelematon != 0:
            st.caption(
                "\\* ALV-osuus ja veroton eivät sisällä Ei määritelty -myyntiä "
                f"({muotoile_eur(maarittelematon)})."
            )
            st.markdown(
                huomio_html(f"{muotoile_eur(maarittelematon)} myyntiä ilman ALV-kantaa."),
                unsafe_allow_html=True,
            )
            if st.button("Korjaa kirjaukset", key="etusivu_korjaa_alv"):
                _avaa_myynnit(jakson_alku, jakson_loppu, vain_ilman_alvia=True)


# --- Viimeisimmät myynnit -----------------------------------------------------------------


def _kanava_tarkenteella(rivi: dict) -> str:
    """Kanavan nimi ja sen perässä jälleenmyyjä tai tapahtuma, jos se tiedetään."""
    nimi = KANAVA_NIMET.get(rivi["kanava"], rivi["kanava"])
    tarkenne = None
    if rivi["kanava"] == "jalleenmyynti":
        tarkenne = nimet_jm.get(rivi["jalleenmyyja_id"])
    elif rivi["kanava"] == "messut":
        tarkenne = nimet_tapahtumat.get(rivi["tapahtuma_id"])
    return f"{nimi}, {tarkenne}" if tarkenne else nimi


with st.container(key="taulukko-kortti"):
    st.markdown('<div class="kortti-otsikko">Viimeisimmät myynnit</div>', unsafe_allow_html=True)
    if not rivit:
        st.markdown(
            f'<div class="kortti-tyhja">Ei myyntejä vuonna {vuosi}.</div>', unsafe_allow_html=True
        )
    else:
        viimeisimmat = pd.DataFrame(
            {**r, "kanava_nimi": _kanava_tarkenteella(r)}
            for r in viimeisimmat_myynnit(rivit, tanaan)
        )
        st.markdown(
            f'<div class="taulukko-kaari">{rakenna_taulukko_html(viimeisimmat)}</div>',
            unsafe_allow_html=True,
        )
        if st.button(f"Näytä vuoden {vuosi} myynnit", key="etusivu_nayta_myynnit"):
            _avaa_myynnit(date(vuosi, 1, 1), date(vuosi, 12, 31))
