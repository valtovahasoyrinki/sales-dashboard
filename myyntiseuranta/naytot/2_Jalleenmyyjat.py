"""Streamlit-sivu jälleenmyyjien hallintaan ja tilitysten kirjaamiseen.

Käyttö:
    streamlit run app.py
    (tämä sivu näkyy Streamlitin sivupalkissa nimellä "Jälleenmyyjät")
"""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from common.mittarit import (
    JAKSO_OLETUS,
    JAKSO_VALINNAT,
    jakso_kuukausina,
    jalleenmyyjakortit,
    jalleenmyyjien_vuosi,
    jasenna_pvm,
    kelpo_rivit,
    oletus_tilityskuukausi,
)
from common.syote import parsi_eur, parsi_maara, parsi_prosentti
from common.tietokanta import (
    hae_jalleenmyyjat,
    luo_jalleenmyyja,
    luo_taulu,
    paivita_jalleenmyyja,
    poista_jalleenmyyja,
    tallenna_manuaaliset,
)
from common.ui import (
    ALV_KANNAT,
    KANAVA_NIMET,
    KUUKAUSI_NIMET,
    PVM_MAX,
    PVM_MIN,
    alusta_valinta,
    hae_kaikki_cached,
    inject_css,
    md_teksti,
    muotoile_eur,
    muotoile_pvm,
    pida_valinta,
    rakenna_jalleenmyyjakortit_html,
    rakenna_pylvaskaavio,
    rakenna_sivuotsikko_html,
    rakenna_taulukko_html,
    tyhjenna_valimuisti,
    valitse_idlla,
)

load_dotenv()
luo_taulu()

inject_css()


@st.dialog("Vahvista poisto")
def _poisto_vahvistus_dialog() -> None:
    jid = st.session_state["poista_jalleenmyyja_id"]
    nimi = st.session_state["poista_jalleenmyyja_nimi"]
    myynnit_maara = len(hae_kaikki_cached(jalleenmyyja_id=jid))
    if myynnit_maara > 0:
        st.warning(
            f"Tällä jälleenmyyjällä on {myynnit_maara} myyntiä, jotka säilyvät "
            "mutta irtoavat jälleenmyyjästä. Poistetaanko silti?"
        )
    else:
        st.write(md_teksti(f'Poistetaanko jälleenmyyjä "{nimi}"?'))

    vahvista_sarake, peru_sarake = st.columns(2)
    with vahvista_sarake:
        if st.button("Poista", key="poista_vahvista_lopullisesti", type="primary"):
            poista_jalleenmyyja(jid)
            tyhjenna_valimuisti()
            del st.session_state["poista_jalleenmyyja_id"]
            del st.session_state["poista_jalleenmyyja_nimi"]
            st.session_state["jalleenmyyja_poistettu_viesti"] = f'Jälleenmyyjä "{nimi}" poistettu.'
            st.rerun()
    with peru_sarake:
        if st.button("Peruuta", key="poista_peruuta"):
            del st.session_state["poista_jalleenmyyja_id"]
            del st.session_state["poista_jalleenmyyja_nimi"]
            st.rerun()


# --- Ylätunniste: brändi -----------------------------------------------------------

with st.container(key="header"):
    st.markdown(rakenna_sivuotsikko_html("Jälleenmyyjät"), unsafe_allow_html=True)

if st.session_state.get("jalleenmyyja_poistettu_viesti"):
    st.success(md_teksti(st.session_state.pop("jalleenmyyja_poistettu_viesti")))


PROVISIO_OHJE = (
    "Oletus: tilityksen summa on myyntihinta, josta jälleenmyyjä pidättää provision."
)


def _provisio_tekstina(provisio_pct: float | None) -> str:
    return "" if provisio_pct is None else f"{provisio_pct:g}".replace(".", ",")


def _nayta_hallinta(jalleenmyyjat: list[dict], avoinna: bool) -> None:
    """Jälleenmyyjien lisäys, muokkaus ja poisto sivun lopussa avattavassa osiossa."""
    with st.expander("Hallitse jälleenmyyjiä", expanded=avoinna):
        lisaa_valilehti, muokkaa_valilehti, poista_valilehti = st.tabs(
            ["Lisää", "Muokkaa", "Poista"]
        )

        with lisaa_valilehti:
            with st.form("uusi_jalleenmyyja_lomake"):
                nimi = st.text_input("Nimi")
                sijainti = st.text_input("Sijainti (valinnainen)")
                provisio = st.text_input(
                    "Provisio % (valinnainen)", placeholder="esim. 30", help=PROVISIO_OHJE
                )
                lahetetty = st.form_submit_button("Luo jälleenmyyjä")

            if lahetetty:
                try:
                    luo_jalleenmyyja(
                        nimi, sijainti.strip() or None, parsi_prosentti(provisio)
                    )
                except ValueError as virhe:
                    st.error(md_teksti(virhe))
                else:
                    tyhjenna_valimuisti()
                    st.session_state["jalleenmyyja_luotu_viesti"] = (
                        f'Jälleenmyyjä "{nimi.strip()}" luotu.'
                    )
                    st.rerun()

        with muokkaa_valilehti:
            _nayta_muokkaus(jalleenmyyjat)

        with poista_valilehti:
            _nayta_poisto(jalleenmyyjat)

    if st.session_state.get("poista_jalleenmyyja_id") is not None:
        _poisto_vahvistus_dialog()


def _valitse_jalleenmyyja(otsikko: str, avain: str, jalleenmyyjat: list[dict]) -> dict:
    """Selectbox jälleenmyyjän id:llä (ei dictillä): valinta säilyy nimen
    muuttuessa, ja palautettava tietue haetaan aina tuoreesta listasta."""
    tiedot = {j["id"]: j for j in jalleenmyyjat}
    jid = valitse_idlla(otsikko, avain, {i: j["nimi"] for i, j in tiedot.items()})
    return tiedot[jid]


def _nayta_muokkaus(jalleenmyyjat: list[dict]) -> None:
    if not jalleenmyyjat:
        st.caption("Ei jälleenmyyjiä muokattavaksi.")
        return
    muokattava = _valitse_jalleenmyyja(
        "Valitse muokattava jälleenmyyjä", "muokkaa_jalleenmyyja_valinta", jalleenmyyjat
    )
    jid = muokattava["id"]
    # Lomakkeen avaimet sisältävät id:n, joten kentät esitäyttyvät valitulla
    with st.form(f"muokkaa_jalleenmyyja_lomake_{jid}"):
        nimi = st.text_input("Nimi", value=muokattava["nimi"])
        sijainti = st.text_input("Sijainti (valinnainen)", value=muokattava["sijainti"] or "")
        provisio = st.text_input(
            "Provisio % (valinnainen)",
            value=_provisio_tekstina(muokattava.get("provisio_pct")),
            placeholder="esim. 30",
            help=PROVISIO_OHJE,
        )
        lahetetty = st.form_submit_button("Tallenna muutokset")
    if lahetetty:
        try:
            paivita_jalleenmyyja(jid, nimi, sijainti.strip() or None, parsi_prosentti(provisio))
        except ValueError as virhe:
            st.error(md_teksti(virhe))
        else:
            tyhjenna_valimuisti()
            st.session_state["jalleenmyyja_luotu_viesti"] = (
                f'Jälleenmyyjän "{nimi.strip()}" tiedot tallennettu.'
            )
            st.rerun()


def _nayta_poisto(jalleenmyyjat: list[dict]) -> None:
    if not jalleenmyyjat:
        st.caption("Ei jälleenmyyjiä poistettavaksi.")
    else:
        poistettava = _valitse_jalleenmyyja(
            "Valitse poistettava jälleenmyyjä", "poista_jalleenmyyja_valinta", jalleenmyyjat
        )
        if st.button("Poista", key="poista_jalleenmyyja_nappi"):
            st.session_state["poista_jalleenmyyja_id"] = poistettava["id"]
            st.session_state["poista_jalleenmyyja_nimi"] = poistettava["nimi"]


# Viestit näytetään rerunin jälkeen sivun yläosassa (hallintaosio on sivun lopussa
# ja voi olla suljettuna, jolloin sen sisällä oleva viesti ei näkyisi)
if st.session_state.get("jalleenmyyja_luotu_viesti"):
    st.success(md_teksti(st.session_state.pop("jalleenmyyja_luotu_viesti")))

jalleenmyyjat = hae_jalleenmyyjat()

if not jalleenmyyjat:
    st.markdown(
        '<div class="tyhja-tila">Ei vielä jälleenmyyjiä. Lisää ensimmäinen alla '
        "olevasta Hallitse jälleenmyyjiä -osiosta.</div>",
        unsafe_allow_html=True,
    )
    _nayta_hallinta(jalleenmyyjat, avoinna=True)
    st.stop()


# --- Tilitys (avattava osio sivun alussa) ---------------------------------------------

NIMI_ALV_KANTA = {nimi: koodi for koodi, nimi in ALV_KANNAT.items()}


def _nayta_tilitys(jalleenmyyjat: list[dict], tanaan: date) -> None:
    """Tilityksen kirjaus osiossa valitulle jälleenmyyjälle. Valinta on erillinen
    sivun muusta jälleenmyyjävalinnasta."""
    st.caption(
        "Kirjaa tilitys silloin, kun se tulee. Valitse kuukausi, jolle myynti kuuluu. "
        "Jos tilitys kattaa useamman kuukauden, valitse niistä viimeinen. "
        "Valitse jälleenmyyjä ensin: rivit tyhjenevät, jos vaihdat sen kesken."
    )
    valittu = _valitse_jalleenmyyja("Jälleenmyyjä", "tilitys_jalleenmyyja", jalleenmyyjat)
    jm_rivit = hae_kaikki_cached(jalleenmyyja_id=valittu["id"])

    # Oletuksena edellinen (juuri päättynyt) kuukausi
    oletus_vuosi, oletus_kuukausi = oletus_tilityskuukausi(tanaan)
    kuukausi_sarake, vuosi_sarake = st.columns(2)
    with kuukausi_sarake:
        kuukausi = st.selectbox(
            "Kuukausi",
            options=list(range(1, 13)),
            format_func=lambda k: KUUKAUSI_NIMET[k - 1],
            index=oletus_kuukausi - 1,
            key="tilitys_kuukausi",
            filter_mode=None,
        )
    with vuosi_sarake:
        vuodet = list(range(PVM_MIN.year, PVM_MAX.year + 1))
        vuosi = st.selectbox(
            "Vuosi",
            options=vuodet,
            index=vuodet.index(oletus_vuosi),
            key="tilitys_vuosi",
        )
    if (vuosi, kuukausi) == (tanaan.year, tanaan.month):
        st.caption(
            "Kuluvan kuukauden tilitys näkyy heti etusivulla ja jaksoissa Tämä vuosi ja "
            "Kaikki. Muissa jaksoissa se näkyy kuun vaihduttua."
        )

    st.session_state.setdefault("tilitys_versio", 0)

    # Onko valitulle kuukaudelle jo kirjattu rivejä? Tallennus estetään, kunnes
    # käyttäjä vahvistaa lisäävänsä rivit silti (estää saman tilityksen tuplakirjauksen).
    kuukauden_etuliite = f"{vuosi:04d}-{kuukausi:02d}"
    kuukauden_rivit = [r for r in jm_rivit if str(r["pvm"]).startswith(kuukauden_etuliite)]
    lisaa_silti = True
    if kuukauden_rivit:
        kuukauden_summa = sum(r["summa"] for r in kuukauden_rivit)
        st.warning(
            f"Tälle kuukaudelle on jo kirjattu {len(kuukauden_rivit)} riviä "
            f"({muotoile_eur(kuukauden_summa)})."
        )
        lisaa_silti = st.checkbox(
            "Lisää silti uudet rivit",
            key=(
                f"tilitys_silti_{valittu['id']}_{kuukauden_etuliite}_"
                f"{st.session_state['tilitys_versio']}"
            ),
        )
    editor_key = f"tilitys_{valittu['id']}_{st.session_state['tilitys_versio']}"

    tyhja_df = pd.DataFrame(
        {
            "tuote": pd.Series(dtype="str"),
            "alv_kanta": pd.Series(dtype="str"),
            "maara": pd.Series(dtype="str"),
            "summa": pd.Series(dtype="str"),
        }
    )

    muokattu = st.data_editor(
        tyhja_df,
        num_rows="dynamic",
        key=editor_key,
        width="stretch",
        column_config={
            "tuote": st.column_config.TextColumn("Tuote"),
            "alv_kanta": st.column_config.SelectboxColumn(
                "ALV-kanta", options=list(ALV_KANNAT.values())
            ),
            # Tekstisarake: NumberColumn muutti "1,5":n huomaamatta 15:ksi (jäsennys parsi_maara)
            "maara": st.column_config.TextColumn("Määrä", default="1", help="Kokonaisluku, esim. 1"),
            # Tekstisarake, jotta sekä "12,50" että "12.50" kelpaavat (jäsennys parsi_eur)
            "summa": st.column_config.TextColumn("Summa €", help="Esim. 12,50 tai 12.50"),
        },
    )

    tallenna_klikattu = st.button("Tallenna tilitys", disabled=not lisaa_silti)
    if st.session_state.get("tilitys_viesti"):
        st.success(md_teksti(st.session_state.pop("tilitys_viesti")))

    if tallenna_klikattu:
        viimeinen_paiva = calendar.monthrange(vuosi, kuukausi)[1]
        pvm_iso = date(vuosi, kuukausi, viimeinen_paiva).isoformat()

        virheet: list[str] = []
        kelvolliset: list[dict] = []

        for i, rivi in muokattu.iterrows():
            rivinumero = i + 1
            tuote_arvo = rivi["tuote"]
            alv_kanta_arvo = rivi["alv_kanta"]
            maara_virhe = None
            try:
                maara_arvo = parsi_maara(rivi["maara"])
            except ValueError as virhe:
                maara_arvo = None
                maara_virhe = str(virhe)
            summa_virhe = None
            try:
                summa_arvo = parsi_eur(rivi["summa"])
            except ValueError as virhe:
                summa_arvo = None
                summa_virhe = str(virhe)

            tuote_tyhja = pd.isna(tuote_arvo) or not str(tuote_arvo).strip()
            alv_kanta_tyhja = pd.isna(alv_kanta_arvo) or not str(alv_kanta_arvo).strip()

            if tuote_tyhja and alv_kanta_tyhja and summa_arvo is None and summa_virhe is None:
                continue

            rivin_virheet = []
            if tuote_tyhja:
                rivin_virheet.append(f"Rivi {rivinumero}: tuote puuttuu")
            if alv_kanta_tyhja:
                rivin_virheet.append(f"Rivi {rivinumero}: ALV-kanta puuttuu")
            if summa_virhe is not None:
                rivin_virheet.append(f"Rivi {rivinumero}: {summa_virhe}")
            elif summa_arvo is None or summa_arvo <= 0:
                rivin_virheet.append(f"Rivi {rivinumero}: summa puuttuu tai on virheellinen")
            if maara_virhe is not None:
                rivin_virheet.append(f"Rivi {rivinumero}: {maara_virhe}")

            if rivin_virheet:
                virheet.extend(rivin_virheet)
            else:
                kelvolliset.append(
                    {
                        "tuote": str(tuote_arvo).strip(),
                        "alv_kanta": NIMI_ALV_KANTA.get(
                            str(alv_kanta_arvo).strip(), str(alv_kanta_arvo).strip()
                        ),
                        "maara": maara_arvo,
                        "summa": summa_arvo,
                    }
                )

        # Kaikki rivit validoidaan ennen tallennusta, ja tallennus tehdään yhdessä
        # transaktiossa: yksikin virhe -> mitään ei tallenneta.
        if virheet:
            st.error("\n".join(virheet))
        elif not kelvolliset:
            st.warning("Ei tallennettavia rivejä.")
        else:
            try:
                tallenna_manuaaliset(
                    kelvolliset,
                    kanava="jalleenmyynti",
                    pvm=pvm_iso,
                    jalleenmyyja_id=valittu["id"],
                )
            except sqlite3.Error as virhe:
                st.error(f"Tallennus epäonnistui, mitään ei tallennettu: {virhe}")
                return
            tyhjenna_valimuisti()
            st.session_state["tilitys_versio"] += 1
            st.session_state["tilitys_viesti"] = (
                f"{len(kelvolliset)} myyntiriviä tallennettu jälleenmyyjälle {valittu['nimi']} "
                f"({KUUKAUSI_NIMET[kuukausi - 1]} {vuosi})."
            )
            st.rerun()


tanaan = date.today()

# Osion tila on avaimessa tilitys_osio: etusivun "Kirjaa tilitys" avaa sen valmiiksi
with st.expander("Kirjaa tilitys", key="tilitys_osio", on_change="rerun"):
    _nayta_tilitys(jalleenmyyjat, tanaan)


# --- Jakso ja jälleenmyyjäkortit -----------------------------------------------------

with st.container(key="jm-jakso"):
    alusta_valinta("jm_jakso", JAKSO_OLETUS, JAKSO_VALINNAT)
    valinta = st.segmented_control(
        "Jakso",
        options=JAKSO_VALINNAT,
        key="jm_jakso",
        on_change=pida_valinta,
        args=("jm_jakso", JAKSO_OLETUS),
        label_visibility="collapsed",
    )
    valinta = valinta or JAKSO_OLETUS  # varmistus: aktiivisen klikkaus palauttaa edellisen
    alku, loppu, v_alku, v_loppu = jakso_kuukausina(valinta, tanaan)
    if valinta == "Kaikki":
        jakso_teksti = "kaikki ajat"
        st.caption(f"Kaikki myynnit {muotoile_pvm(loppu.isoformat())} asti, ei vertailua.")
    else:
        jakso_teksti = f"{muotoile_pvm(alku.isoformat())} – {muotoile_pvm(loppu.isoformat())}"
        if valinta == "Tämä vuosi":
            vertailu = f"vuoteen {tanaan.year - 1} kunkin viimeisimpään tilityskuukauteen asti"
        else:
            vertailu = f"{muotoile_pvm(v_alku.isoformat())} – {muotoile_pvm(v_loppu.isoformat())}"
        st.caption(f"Jakso {jakso_teksti}, vertailu {vertailu}.")

with st.container(key="jalleenmyyjakortit"):
    jm_myynnit = hae_kaikki_cached(kanava="jalleenmyynti")
    if valinta == "Tämä vuosi":
        # Sama vertailusääntö kuin etusivulla, jotta muutosprosentit täsmäävät
        kortit = jalleenmyyjien_vuosi(
            jalleenmyyjat, kelpo_rivit(jm_myynnit), tanaan.year, tanaan, loppu
        )
    else:
        kortit = jalleenmyyjakortit(jalleenmyyjat, jm_myynnit, alku, loppu, v_alku, v_loppu)
    st.markdown(rakenna_jalleenmyyjakortit_html(kortit), unsafe_allow_html=True)

with st.container(key="jalleenmyyja-valinta"):
    valittu = _valitse_jalleenmyyja("Valitse jälleenmyyjä", "jalleenmyyja_valinta", jalleenmyyjat)


# --- Valitun jälleenmyyjän detaljit ---------------------------------------------------

rivit = hae_kaikki_cached(jalleenmyyja_id=valittu["id"])
if rivit:
    # Kaikkien aikojen rivit: myynnin koonti ja myyntitaulukko alempana
    df = pd.DataFrame(rivit)
    df["tuote"] = df["tuote"].fillna("(Tuotetta ei määritetty)")
    df["kanava_nimi"] = df["kanava"].map(KANAVA_NIMET).fillna(df["kanava"])

# Hero ja tuotekaavio seuraavat valittua jaksoa
jakson_rivit = [
    r for r in rivit
    if (d := jasenna_pvm(r["pvm"])) is not None and alku <= d <= loppu
]

if not rivit:
    st.markdown(
        '<div class="tyhja-tila">Ei vielä myyntejä tältä jälleenmyyjältä.</div>',
        unsafe_allow_html=True,
    )
elif not jakson_rivit:
    st.markdown(
        '<div class="tyhja-tila">Ei myyntejä valitulla jaksolla.</div>',
        unsafe_allow_html=True,
    )
else:
    jakso_df = pd.DataFrame(jakson_rivit)
    jakso_df["tuote"] = jakso_df["tuote"].fillna("(Tuotetta ei määritetty)")

    kokonaissumma = float(jakso_df["summa"].sum())
    myyntien_maara = len(jakso_df)
    keskiostos = kokonaissumma / myyntien_maara if myyntien_maara else 0.0

    with st.container(key="hero"):
        st.markdown(
            f'<div class="hero-label">Kokonaismyynti, {jakso_teksti}</div>'
            f'<div class="hero-value">{muotoile_eur(kokonaissumma)}</div>'
            '<div class="hero-secondary">'
            '<div class="hero-stat">'
            f'<div class="hero-stat-value">{myyntien_maara}</div>'
            '<div class="hero-stat-label">Myyntiä</div>'
            "</div>"
            '<div class="hero-stat">'
            f'<div class="hero-stat-value">{muotoile_eur(keskiostos)}</div>'
            '<div class="hero-stat-label">Keskiostos</div>'
            "</div>"
            "</div>",
            unsafe_allow_html=True,
        )

    with st.container(key="jalleenmyyja-tuote-kortti"):
        st.markdown(
            '<div class="kortti-otsikko">Myynti tuotteittain</div>', unsafe_allow_html=True
        )
        tuotteittain = jakso_df.groupby("tuote")["summa"].sum().reset_index()
        st.altair_chart(
            rakenna_pylvaskaavio(tuotteittain, "tuote"),
            width="stretch",
            theme=None,
        )


# --- Myynnin koonti ------------------------------------------------------------------

with st.container(key="jalleenmyyja-koonti-kortti"):
    st.markdown(
        '<div class="kortti-otsikko selitteella">Myynnin koonti</div>'
        '<div class="kortti-selite">Kaikki ajat</div>',
        unsafe_allow_html=True,
    )

    tarkkuus = st.radio(
        "Tarkkuus", options=["Kuukausittain", "Vuosittain"], horizontal=True,
        key=f"koonti_tarkkuus_{valittu['id']}", label_visibility="collapsed",
    )

    if not rivit:
        st.markdown('<div class="tyhja-tila">Ei vielä myyntejä.</div>', unsafe_allow_html=True)
    else:
        jakso = "M" if tarkkuus == "Kuukausittain" else "Y"
        koonti_df = df.copy()
        koonti_df["jakso"] = pd.to_datetime(koonti_df["pvm"]).dt.to_period(jakso)
        koonti = (
            koonti_df.groupby("jakso")["summa"].sum()
            .reset_index().sort_values("jakso")
        )
        koonti["jakso_nimi"] = koonti["jakso"].astype(str)

        st.dataframe(
            koonti[["jakso_nimi", "summa"]].rename(columns={"jakso_nimi": "Jakso", "summa": "Yhteissumma €"}),
            width="stretch", hide_index=True,
        )
        st.altair_chart(
            rakenna_pylvaskaavio(koonti[["jakso_nimi", "summa"]], "jakso_nimi"),
            width="stretch", theme=None,
        )


# --- Myynnit jälleenmyyjältä (taulukko) -----------------------------------------------

if rivit:
    with st.container(key="jalleenmyyja-taulukko-kortti"):
        st.markdown(
            '<div class="kortti-otsikko">Myynnit jälleenmyyjältä</div>', unsafe_allow_html=True
        )
        df_jarjestetty = df.sort_values("pvm")
        st.markdown(
            f'<div class="taulukko-kaari">{rakenna_taulukko_html(df_jarjestetty)}</div>',
            unsafe_allow_html=True,
        )


# --- Jälleenmyyjien hallinta (sivun lopussa) -----------------------------------------

_nayta_hallinta(jalleenmyyjat, avoinna=False)
