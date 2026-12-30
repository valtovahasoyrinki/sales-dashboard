"""Streamlit-sivu tapahtuma-/messukohtaiseen myyntiseurantaan.

Käyttö:
    streamlit run app.py
    (tämä sivu näkyy Streamlitin sivupalkissa nimellä "Tapahtumat")
"""

from __future__ import annotations

import html as html_lib
from datetime import date

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from common.mittarit import (
    alv_erittely,
    muotoile_tulos,
    ryhmittele_konfliktit,
    tapahtuma_tulos,
)
from common.syote import parsi_eur
from common.tietokanta import (
    hae_tapahtumat,
    linkita_myynnit_tapahtumiin,
    luo_taulu,
    luo_tapahtuma,
    paivita_tapahtuma,
)
from common.ui import (
    KANAVA_NIMET,
    PVM_MAX,
    PVM_MIN,
    hae_kaikki_cached,
    inject_css,
    md_teksti,
    muotoile_eur,
    muotoile_muutos,
    muotoile_pvm,
    rakenna_pylvaskaavio,
    rakenna_sivuotsikko_html,
    rakenna_taulukko_html,
    tyhjenna_valimuisti,
    valitse_idlla,
)

load_dotenv()
luo_taulu()

inject_css()


def _tapahtuman_paivat(tapahtuma: dict) -> int:
    try:
        alku = date.fromisoformat(str(tapahtuma["alkupvm"])[:10])
        loppu = date.fromisoformat(str(tapahtuma["loppupvm"])[:10])
    except ValueError:
        return 1
    return max((loppu - alku).days + 1, 1)


def rakenna_tapahtumataulukko_html(tapahtumat_rivit: list[dict]) -> str:
    """rivit: lista dictejä joissa nimi, alkupvm, loppupvm, sijainti, maara,
    yhteissumma, kulut (None = ei kirjattu), tulos ja myynti_per_paiva"""
    solut = []
    for rivi in tapahtumat_rivit:
        nimi = html_lib.escape(str(rivi["nimi"]))
        sijainti = rivi["sijainti"]
        sijainti = html_lib.escape(str(sijainti)) if sijainti is not None else "—"
        aikavali = html_lib.escape(
            f"{muotoile_pvm(rivi['alkupvm'])} – {muotoile_pvm(rivi['loppupvm'])}"
        )
        kulut = muotoile_eur(rivi["kulut"]) if rivi["kulut"] is not None else "—"
        if rivi["tulos"] is None:
            tulos_luokka, tulos_teksti = "td-muted", "—"
        else:
            tulos_luokka = "td-positiivinen" if rivi["tulos"] >= 0 else "td-negatiivinen"
            tulos_teksti = muotoile_tulos(rivi["tulos"])
        solut.append(
            "<tr>"
            f"<td>{nimi}</td>"
            f'<td class="td-muted">{aikavali}</td>'
            f'<td class="td-muted">{sijainti}</td>'
            f'<td>{rivi["maara"]}</td>'
            f'<td class="td-summa">{muotoile_eur(rivi["yhteissumma"])}</td>'
            f'<td class="td-summa td-muted">{kulut}</td>'
            f'<td class="td-summa {tulos_luokka}">{tulos_teksti}</td>'
            f'<td class="td-summa td-muted">{muotoile_eur(rivi["myynti_per_paiva"])}</td>'
            "</tr>"
        )

    return (
        '<table class="data-table">'
        "<thead><tr>"
        "<th>Nimi</th><th>Aikaväli</th><th>Sijainti</th><th>Myyntiä</th>"
        '<th class="th-summa">Yhteissumma</th><th class="th-summa">Kulut</th>'
        '<th class="th-summa">Tulos</th><th class="th-summa">Myynti/päivä</th>'
        "</tr></thead>"
        f"<tbody>{''.join(solut)}</tbody>"
        "</table>"
    )


# --- Ylätunniste: brändi -----------------------------------------------------------

with st.container(key="header"):
    st.markdown(rakenna_sivuotsikko_html("Tapahtumat"), unsafe_allow_html=True)


# --- Lomake: uusi tapahtuma ---------------------------------------------------------

with st.container(key="uusi-tapahtuma-kortti"):
    st.markdown('<div class="kortti-otsikko">Uusi tapahtuma</div>', unsafe_allow_html=True)

    # Onnistuneen luonnin jälkeen kentät tyhjennetään seuraavalla ajolla ennen
    # lomakkeen piirtoa (uusi klikkaus ei luo samaa tapahtumaa uudelleen).
    # Validointivirheen jälkeen kirjoitetut arvot jäävät korjattaviksi.
    if st.session_state.pop("uusi_tapahtuma_tyhjenna", False):
        for avain in ("uusi_tapahtuma_nimi", "uusi_tapahtuma_sijainti", "uusi_tapahtuma_kulut"):
            st.session_state[avain] = ""
        st.session_state["uusi_tapahtuma_alkupvm"] = date.today()
        st.session_state["uusi_tapahtuma_loppupvm"] = date.today()
    st.session_state.setdefault("uusi_tapahtuma_alkupvm", date.today())
    st.session_state.setdefault("uusi_tapahtuma_loppupvm", date.today())

    with st.form("uusi_tapahtuma_lomake"):
        nimi = st.text_input("Nimi", key="uusi_tapahtuma_nimi")
        alkupvm = st.date_input(
            "Alkupäivä", key="uusi_tapahtuma_alkupvm", min_value=PVM_MIN, max_value=PVM_MAX,
            format="DD.MM.YYYY",
        )
        loppupvm = st.date_input(
            "Loppupäivä", key="uusi_tapahtuma_loppupvm", min_value=PVM_MIN, max_value=PVM_MAX,
            format="DD.MM.YYYY",
        )
        sijainti = st.text_input("Sijainti (valinnainen)", key="uusi_tapahtuma_sijainti")
        kulut = st.text_input(
            "Kulut € (valinnainen)", key="uusi_tapahtuma_kulut", placeholder="esim. 150,00"
        )
        lahetetty = st.form_submit_button("Luo tapahtuma")

    if lahetetty:
        sijainti_arvo = sijainti.strip() or None
        try:
            # Kulut jäsennetään ennen tapahtuman luontia: virheellinen arvo estää luonnin
            kulut_arvo = parsi_eur(kulut, nimi="Kulut") or None  # tyhjä tai 0 -> NULL
            luo_tapahtuma(
                nimi, alkupvm.isoformat(), loppupvm.isoformat(), sijainti_arvo, kulut_arvo
            )
        except ValueError as virhe:
            st.error(md_teksti(virhe))
        else:
            konfliktit = linkita_myynnit_tapahtumiin()
            tyhjenna_valimuisti()
            st.session_state["tapahtuma_luotu_viesti"] = f'Tapahtuma "{nimi}" luotu.'
            if konfliktit:
                rivit_teksti = "\n".join(
                    f"- {md_teksti(r)}" for r in ryhmittele_konfliktit(konfliktit)
                )
                st.session_state["tapahtuma_konflikti_viesti"] = (
                    "Osa myyntiriveistä osuu useamman tapahtuman päällekkäiselle "
                    f"aikavälille eikä niitä linkitetty automaattisesti:\n\n{rivit_teksti}"
                )
            st.session_state["uusi_tapahtuma_tyhjenna"] = True
            st.rerun()

    # Viestit näytetään rerunin jälkeen lomakkeen alla
    if st.session_state.get("tapahtuma_luotu_viesti"):
        st.success(md_teksti(st.session_state.pop("tapahtuma_luotu_viesti")))
    if st.session_state.get("tapahtuma_konflikti_viesti"):
        st.warning(st.session_state.pop("tapahtuma_konflikti_viesti"))


# --- Tapahtumalista ------------------------------------------------------------------

with st.container(key="tapahtumalista-kortti"):
    st.markdown('<div class="kortti-otsikko">Tapahtumat</div>', unsafe_allow_html=True)

    tapahtumat = hae_tapahtumat()

    if not tapahtumat:
        st.markdown(
            '<div class="tyhja-tila">Ei vielä tapahtumia. '
            "Luo ensimmäinen yllä olevalla lomakkeella.</div>",
            unsafe_allow_html=True,
        )
        st.stop()

    tapahtumat_rivit = []
    for t in tapahtumat:
        rivit_t = hae_kaikki_cached(tapahtuma_id=t["id"])
        yhteissumma = sum(r["summa"] for r in rivit_t)
        maara = len(rivit_t)
        tulos = tapahtuma_tulos(yhteissumma, t["kulut"], _tapahtuman_paivat(t))
        tapahtumat_rivit.append(
            {
                "kulut": t["kulut"],
                "tulos": tulos["tulos"],
                "myynti_per_paiva": tulos["myynti_per_paiva"],
                "nimi": t["nimi"],
                "alkupvm": t["alkupvm"],
                "loppupvm": t["loppupvm"],
                "sijainti": t["sijainti"],
                "maara": maara,
                "yhteissumma": yhteissumma,
            }
        )

    st.markdown(
        f'<div class="taulukko-kaari">{rakenna_tapahtumataulukko_html(tapahtumat_rivit)}</div>',
        unsafe_allow_html=True,
    )

    # Valinta id:llä (ei dictillä), jotta muokkauksen jälkeen näytetään tuoreet
    # tiedot. Oletus: viimeisin jo alkanut tapahtuma, muuten uusin.
    tapahtumat_idlla = {t["id"]: t for t in tapahtumat}
    tanaan_iso = date.today().isoformat()
    alkaneet = [t for t in tapahtumat if t["alkupvm"] <= tanaan_iso]
    valittu_id = valitse_idlla(
        "Valitse tapahtuma",
        "tapahtuma_valinta",
        {
            t["id"]: f"{t['nimi']} ({muotoile_pvm(t['alkupvm'])} – {muotoile_pvm(t['loppupvm'])})"
            for t in tapahtumat
        },
        oletus=(alkaneet or tapahtumat)[0]["id"],
    )
    valittu = tapahtumat_idlla[valittu_id]

    with st.expander("Muokkaa tapahtumaa"):
        tid = valittu["id"]
        # Avaimet sisältävät id:n: kentät esitäyttyvät valitun tapahtuman tiedoilla
        with st.form(f"muokkaa_tapahtuma_lomake_{tid}"):
            m_nimi = st.text_input("Nimi", value=valittu["nimi"])
            m_alku = st.date_input(
                "Alkupäivä", value=date.fromisoformat(valittu["alkupvm"][:10]),
                min_value=PVM_MIN, max_value=PVM_MAX, format="DD.MM.YYYY",
            )
            m_loppu = st.date_input(
                "Loppupäivä", value=date.fromisoformat(valittu["loppupvm"][:10]),
                min_value=PVM_MIN, max_value=PVM_MAX, format="DD.MM.YYYY",
            )
            m_sijainti = st.text_input("Sijainti (valinnainen)", value=valittu["sijainti"] or "")
            m_kulut = st.text_input(
                "Kulut € (valinnainen)",
                value=(
                    f"{valittu['kulut']:.2f}".replace(".", ",")
                    if valittu["kulut"] is not None else ""
                ),
                placeholder="esim. 150,00",
            )
            tallenna_muutokset = st.form_submit_button("Tallenna muutokset")
        if tallenna_muutokset:
            try:
                paivita_tapahtuma(
                    tid, m_nimi.strip(), m_alku.isoformat(), m_loppu.isoformat(),
                    m_sijainti.strip() or None,
                    parsi_eur(m_kulut, nimi="Kulut") or None,  # tyhjä tai 0 -> NULL
                )
            except ValueError as virhe:
                st.error(md_teksti(virhe))
            else:
                konfliktit = linkita_myynnit_tapahtumiin()
                tyhjenna_valimuisti()
                st.session_state["tapahtuma_luotu_viesti"] = (
                    f'Tapahtuman "{m_nimi.strip()}" tiedot tallennettu.'
                )
                if konfliktit:
                    rivit_teksti = "\n".join(
                        f"- {md_teksti(r)}" for r in ryhmittele_konfliktit(konfliktit)
                    )
                    st.session_state["tapahtuma_konflikti_viesti"] = (
                        "Osa myyntiriveistä osuu useamman tapahtuman päällekkäiselle "
                        f"aikavälille eikä niitä linkitetty automaattisesti:\n\n{rivit_teksti}"
                    )
                st.rerun()


# --- Valitun tapahtuman detaljit ------------------------------------------------------

rivit = hae_kaikki_cached(tapahtuma_id=valittu["id"])
kulut = valittu["kulut"]


def _hero_stat(arvo: str, selite: str, luokka: str = "") -> str:
    return (
        '<div class="hero-stat">'
        f'<div class="hero-stat-value {luokka}">{arvo}</div>'
        f'<div class="hero-stat-label">{selite}</div>'
        "</div>"
    )


if not rivit and kulut is None:
    st.markdown(
        '<div class="tyhja-tila">Ei vielä myyntejä tässä tapahtumassa.</div>',
        unsafe_allow_html=True,
    )
else:
    # Hero näytetään myös ilman myyntejä, jos kulut on kirjattu (tulos negatiivinen)
    df = pd.DataFrame(rivit)
    if rivit:
        df["tuote"] = df["tuote"].fillna("(Tuotetta ei määritetty)")
        # rakenna_taulukko_html (common/ui.py) lukee rivi["kanava_nimi"]-arvon
        # jokaiselle riville - sarake rakennetaan samalla kaavalla kuin dashboardissa.
        df["kanava_nimi"] = df["kanava"].map(KANAVA_NIMET).fillna(df["kanava"])

    kokonaissumma = float(df["summa"].sum()) if rivit else 0.0
    myyntien_maara = len(rivit)
    keskiostos = kokonaissumma / myyntien_maara if myyntien_maara else 0.0
    tulos = tapahtuma_tulos(kokonaissumma, kulut, _tapahtuman_paivat(valittu))

    if tulos["tulos"] is None:
        tulos_stat = _hero_stat("—", "Tulos")
    else:
        tulos_stat = _hero_stat(
            muotoile_tulos(tulos["tulos"]), "Tulos",
            "positive" if tulos["tulos"] >= 0 else "negative",
        )
    tilastot = [
        _hero_stat(muotoile_eur(kulut) if kulut is not None else "—", "Kulut"),
        tulos_stat,
    ]
    if tulos["roi_pct"] is not None:
        tilastot.append(_hero_stat(muotoile_muutos(tulos["roi_pct"]), "ROI"))
    tilastot += [
        _hero_stat(str(myyntien_maara), "Myyntiä"),
        _hero_stat(muotoile_eur(keskiostos) if myyntien_maara else "—", "Keskiostos"),
    ]
    alv_rivi = (
        ", ".join(f'{k["nimi"]} {muotoile_eur(k["summa"])}' for k in alv_erittely(df))
        if rivit else ""
    )

    with st.container(key="hero"):
        st.markdown(
            '<div class="hero-label">Kokonaismyynti (sis. ALV)</div>'
            f'<div class="hero-value">{muotoile_eur(kokonaissumma)}</div>'
            f'<div class="hero-alv">{html_lib.escape(alv_rivi)}</div>'
            f'<div class="hero-secondary">{"".join(tilastot)}</div>',
            unsafe_allow_html=True,
        )
        selite = (
            "Mukana messut-kanavan myynnit tapahtuman ajalta. Summat sisältävät ALV:n; "
            "tulos = myynti − kulut."
        )
        if kulut is None:
            selite += " Kuluja ei ole kirjattu."
        st.caption(selite)

    if not rivit:
        st.markdown(
            '<div class="tyhja-tila">Ei vielä myyntejä tässä tapahtumassa.</div>',
            unsafe_allow_html=True,
        )
    else:
        with st.container(key="tapahtuma-tuote-kortti"):
            st.markdown(
                '<div class="kortti-otsikko">Myynti tuotteittain</div>', unsafe_allow_html=True
            )
            tuotteittain = df.groupby("tuote")["summa"].sum().reset_index()
            st.altair_chart(
                rakenna_pylvaskaavio(tuotteittain, "tuote"),
                width="stretch",
                theme=None,
            )

        with st.container(key="tapahtuma-taulukko-kortti"):
            st.markdown(
                '<div class="kortti-otsikko">Myynnit tapahtumassa</div>', unsafe_allow_html=True
            )
            df_jarjestetty = df.sort_values("pvm")
            st.markdown(
                f'<div class="taulukko-kaari">{rakenna_taulukko_html(df_jarjestetty)}</div>',
                unsafe_allow_html=True,
            )
