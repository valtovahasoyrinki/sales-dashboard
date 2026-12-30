"""Streamlit-sivu kaikkien myyntirivien selaamiseen, hakuun ja CSV-vientiin.
Käsin syötettyjä rivejä voi muokata ja poistaa.

Käyttö:
    streamlit run app.py
    (tämä sivu näkyy navigaatiossa nimellä "Myynnit")
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from common.mittarit import suodata_myynnit
from common.syote import parsi_eur, parsi_maara
from common.tietokanta import (
    hae_jalleenmyyjat,
    hae_myynti,
    hae_tapahtumat,
    luo_taulu,
    paivita_manuaalinen,
    poista_manuaalinen,
)
from common.ui import (
    ALV_KANNAT,
    ALV_LYHYTNIMET,
    KANAVA_NIMET,
    PVM_MAX,
    PVM_MIN,
    hae_kaikki_cached,
    inject_css,
    md_teksti,
    muotoile_alv_kanta,
    muotoile_eur,
    muotoile_pvm,
    normalisoi_alv_kanta,
    rakenna_sivuotsikko_html,
    tyhjenna_valimuisti,
)
from common.vienti import LAHDE_NIMET, vie_csv

load_dotenv()
luo_taulu()

inject_css()

# ALV-suodattimen vaihtoehdot: koodi -> nimi ("ei" = ei määritelty / tunnistamaton)
ALV_SUODATIN = {"taide": "Taide", "lahjatavara": "Lahjatavara", "ei": ALV_LYHYTNIMET[None]}
# Muokkausdialogin ALV-vaihtoehdot: "ei" säilyttää rivin määrittelemättömän kannan
MUOKKAA_ALV = {**ALV_KANNAT, "ei": ALV_LYHYTNIMET[None]}
EI_TAPAHTUMAA = 0  # selectboxin arvo "ei tapahtumaa" (None näyttäisi englanninkielisen tekstin)
RIVI_EI_KAYTETTAVISSA = (
    "Riviä ei enää löydy tai sitä ei voi muokata (se on ehkä muutettu toisaalla). "
    "Valitse rivi uudelleen."
)


def _muotoile_tapahtuma(tapahtuma: dict) -> str:
    return (
        f"{tapahtuma['nimi']} ({muotoile_pvm(tapahtuma['alkupvm'])} – "
        f"{muotoile_pvm(tapahtuma['loppupvm'])})"
    )


def _int_tai_none(arvo: object) -> int | None:
    """pandas-rivin id-arvo (numpy-luku, float tai NaN) -> int tai None."""
    if arvo is None or pd.isna(arvo):
        return None
    return int(arvo)


def _rivi_dictiksi(rivi: pd.Series) -> dict:
    """Valittu taulukkorivi tavallisiksi Python-arvoiksi (sqlite3 ei hyväksy
    numpy-lukuja parametreina)."""
    tulos = rivi.to_dict()
    for avain in ("id", "jalleenmyyja_id", "tapahtuma_id", "tapahtuma_kasin", "maara"):
        tulos[avain] = _int_tai_none(tulos.get(avain))
    tulos["summa"] = float(tulos["summa"])
    return tulos


def _summa_tekstina(summa: float) -> str:
    """12.5 -> "12,50" (muokkauskentän esitäyttö, jäsennetään parsi_eur:lla)."""
    return f"{float(summa):.2f}".replace(".", ",")


def _valmistele_muokkaus(rivi: dict) -> None:
    """Esitäyttää muokkausdialogin kentät valitun rivin arvoilla."""
    try:
        pvm = date.fromisoformat(str(rivi["pvm"])[:10])
    except ValueError:
        pvm = date.today()
    st.session_state["muokkaa_rivi"] = rivi
    st.session_state["muokkaa_pvm"] = pvm
    st.session_state["muokkaa_kanava"] = rivi["kanava"] if rivi["kanava"] in KANAVA_NIMET else "ateljee"
    st.session_state["muokkaa_jalleenmyyja"] = rivi.get("jalleenmyyja_id")
    st.session_state["muokkaa_tapahtuma"] = (
        rivi.get("tapahtuma_id") if rivi.get("tapahtuma_kasin") else None
    ) or EI_TAPAHTUMAA
    st.session_state["muokkaa_tuote"] = rivi.get("tuote") or ""
    st.session_state["muokkaa_alv"] = normalisoi_alv_kanta(rivi.get("alv_kanta")) or "ei"
    st.session_state["muokkaa_maara"] = str(int(rivi.get("maara") or 1))
    st.session_state["muokkaa_summa"] = _summa_tekstina(rivi["summa"])


def _tallennettu(viesti: str) -> None:
    tyhjenna_valimuisti()
    st.session_state["myynnit_viesti"] = viesti
    st.session_state["myynnit_versio"] = st.session_state.get("myynnit_versio", 0) + 1
    st.rerun()


@st.dialog("Muokkaa myyntiä")
def _muokkaa_dialog() -> None:
    """Samat kentät ja tarkistukset kuin "+ Lisää myynti" -lomakkeessa."""
    rivi = hae_myynti(st.session_state["muokkaa_rivi"]["id"])  # tuore tieto kannasta
    if rivi is None or rivi["lahde"] != "kasin":
        st.warning(RIVI_EI_KAYTETTAVISSA)
        return
    pvm = st.date_input(
        "Päivämäärä", key="muokkaa_pvm", min_value=PVM_MIN, max_value=PVM_MAX,
        format="DD.MM.YYYY",
    )
    kanava = st.selectbox(
        "Kanava", options=list(KANAVA_NIMET), format_func=lambda k: KANAVA_NIMET.get(k, k),
        key="muokkaa_kanava", filter_mode=None,
    )

    jalleenmyyja_id = None
    if kanava == "jalleenmyynti":
        jalleenmyyjat = {j["id"]: j for j in hae_jalleenmyyjat()}
        if not jalleenmyyjat:
            st.warning("Ei vielä jälleenmyyjiä. Luo ensin jälleenmyyjä Jälleenmyyjät-sivulla.")
        else:
            if st.session_state.get("muokkaa_jalleenmyyja") not in jalleenmyyjat:
                st.session_state["muokkaa_jalleenmyyja"] = next(iter(jalleenmyyjat))
            jalleenmyyja_id = st.selectbox(
                "Jälleenmyyjä", options=list(jalleenmyyjat),
                format_func=lambda jid: jalleenmyyjat[jid]["nimi"],
                key="muokkaa_jalleenmyyja", filter_mode=None, placeholder="Valitse…",
            )

    tapahtuma = None
    if kanava == "messut":
        tapahtumat = {t["id"]: t for t in hae_tapahtumat()}
        if st.session_state.get("muokkaa_tapahtuma") not in tapahtumat:
            st.session_state["muokkaa_tapahtuma"] = EI_TAPAHTUMAA
        tapahtuma_id = st.selectbox(
            "Tapahtuma", options=[EI_TAPAHTUMAA] + list(tapahtumat),
            format_func=lambda tid: (
                "Ei tapahtumaa (linkitetään automaattisesti päivämäärän perusteella)"
                if tid == EI_TAPAHTUMAA else _muotoile_tapahtuma(tapahtumat[tid])
            ),
            key="muokkaa_tapahtuma", filter_mode=None, placeholder="Valitse…",
        )
        tapahtuma = tapahtumat.get(tapahtuma_id)
        if tapahtuma is not None and not (
            tapahtuma["alkupvm"] <= pvm.isoformat() <= tapahtuma["loppupvm"]
        ):
            st.warning(
                "Päivämäärä ei osu tapahtuman aikavälille "
                f"({muotoile_pvm(tapahtuma['alkupvm'])} – {muotoile_pvm(tapahtuma['loppupvm'])})."
            )

    tuote = st.text_input("Tuotteen nimi", key="muokkaa_tuote")
    alv_valinta = st.selectbox(
        "ALV-kanta", options=list(MUOKKAA_ALV), format_func=lambda a: MUOKKAA_ALV[a],
        key="muokkaa_alv", filter_mode=None,
    )
    if alv_valinta == "ei":
        # Säilytetään rivin alkuperäinen arvo (NULL tai tunnistamaton vanha arvo)
        alkuperainen = rivi.get("alv_kanta")
        alv_kanta = alkuperainen if normalisoi_alv_kanta(alkuperainen) is None else None
    else:
        alv_kanta = alv_valinta
    maara_teksti = st.text_input("Määrä (kpl)", key="muokkaa_maara")
    summa_teksti = st.text_input("Hinta / summa €", key="muokkaa_summa", placeholder="esim. 12,50")

    tallenna_sarake, peru_sarake = st.columns(2)
    with tallenna_sarake:
        tallenna = st.button("Tallenna", type="primary", key="muokkaa_tallenna")
    with peru_sarake:
        if st.button("Peruuta", key="muokkaa_peruuta"):
            st.rerun()

    if tallenna:
        try:
            summa = parsi_eur(summa_teksti)
            maara = parsi_maara(maara_teksti)
        except ValueError as virhe:
            viesti = str(virhe)
            viesti = viesti[0].upper() + viesti[1:]
            st.error(md_teksti(viesti if viesti.endswith(".") else viesti + "."))
            return
        if not tuote.strip():
            st.error("Tuotteen nimi ei voi olla tyhjä.")
        elif summa is None:
            st.error("Summa puuttuu.")
        elif summa <= 0:
            st.error("Summan pitää olla suurempi kuin 0.")
        elif kanava == "jalleenmyynti" and jalleenmyyja_id is None:
            st.error("Valitse jälleenmyyjä.")
        else:
            try:
                paivita_manuaalinen(
                    rivi["id"], pvm=pvm.isoformat(), kanava=kanava, tuote=tuote,
                    alv_kanta=alv_kanta, maara=maara, summa=summa,
                    jalleenmyyja_id=jalleenmyyja_id,
                    tapahtuma_id=tapahtuma["id"] if tapahtuma is not None else None,
                )
            except ValueError as virhe:
                st.error(md_teksti(virhe))
                return
            _tallennettu(f'Myynti "{tuote.strip()}" päivitetty.')


@st.dialog("Poista myynti")
def _poista_dialog() -> None:
    rivi = hae_myynti(st.session_state["poista_rivi"]["id"])  # tuore tieto kannasta
    if rivi is None or rivi["lahde"] != "kasin":
        st.warning(RIVI_EI_KAYTETTAVISSA)
        return
    st.write(md_teksti(
        f'Poistetaanko myynti "{rivi.get("tuote") or "—"}" '
        f'({muotoile_eur(rivi["summa"])}, {muotoile_pvm(rivi["pvm"])})? '
        "Poistoa ei voi perua."
    ))
    vahvista_sarake, peru_sarake = st.columns(2)
    with vahvista_sarake:
        if st.button("Poista", type="primary", key="poista_myynti_vahvista"):
            try:
                poista_manuaalinen(rivi["id"])
            except ValueError as virhe:
                st.error(md_teksti(virhe))
                return
            _tallennettu(f'Myynti "{rivi.get("tuote") or "—"}" poistettu.')
    with peru_sarake:
        if st.button("Peruuta", key="poista_myynti_peruuta"):
            st.rerun()


# --- Ylätunniste ja suodattimet -------------------------------------------------------

with st.container(key="header"):
    st.markdown(rakenna_sivuotsikko_html("Myynnit"), unsafe_allow_html=True)

if st.session_state.get("myynnit_viesti"):
    st.success(md_teksti(st.session_state.pop("myynnit_viesti")))

st.session_state.setdefault("myynnit_alku", date.today() - timedelta(days=90))
st.session_state.setdefault("myynnit_loppu", date.today())
# Oletukset tilan kautta eikä default=-parametrilla: etusivu voi asettaa rajauksen valmiiksi
st.session_state.setdefault("myynnit_kanavat", list(KANAVA_NIMET))
st.session_state.setdefault("myynnit_alv", list(ALV_SUODATIN))

with st.container(key="myynnit-suodattimet"):
    alku_sarake, loppu_sarake, haku_sarake = st.columns([1, 1, 2])
    with alku_sarake:
        alkupvm = st.date_input(
            "Alkupäivä", key="myynnit_alku", min_value=PVM_MIN, max_value=PVM_MAX,
            format="DD.MM.YYYY",
        )
    with loppu_sarake:
        loppupvm = st.date_input(
            "Loppupäivä", key="myynnit_loppu", min_value=PVM_MIN, max_value=PVM_MAX,
            format="DD.MM.YYYY",
        )
    with haku_sarake:
        haku = st.text_input(
            "Haku", key="myynnit_haku", placeholder="Hae tuotteen tai kategorian nimellä"
        )
    st.markdown('<div class="filter-label">Kanava</div>', unsafe_allow_html=True)
    kanavat = st.pills(
        "Kanava", options=list(KANAVA_NIMET), selection_mode="multi",
        format_func=lambda k: KANAVA_NIMET.get(k, k),
        key="myynnit_kanavat", label_visibility="collapsed",
    )
    st.markdown('<div class="filter-label">ALV-kanta</div>', unsafe_allow_html=True)
    alv_valinnat = st.pills(
        "ALV-kanta", options=list(ALV_SUODATIN), selection_mode="multi",
        format_func=lambda k: ALV_SUODATIN[k],
        key="myynnit_alv", label_visibility="collapsed",
    )


# --- Data ----------------------------------------------------------------------------

def _tyhja_tila(teksti: str) -> None:
    st.markdown(f'<div class="tyhja-tila">{teksti}</div>', unsafe_allow_html=True)


if alkupvm > loppupvm:
    _tyhja_tila("Alkupäivä on loppupäivän jälkeen. Valitse aikaväli, jossa alkupäivä on "
                "ennen loppupäivää tai sama päivä.")
    st.stop()
if not kanavat:
    _tyhja_tila("Valitse vähintään yksi kanava.")
    st.stop()
if not alv_valinnat:
    _tyhja_tila("Valitse vähintään yksi ALV-kanta.")
    st.stop()

rivit = hae_kaikki_cached(
    alkupvm=alkupvm.isoformat(), loppupvm=loppupvm.isoformat(), kanava=kanavat
)
df = pd.DataFrame(rivit)
if not df.empty:
    df = suodata_myynnit(
        df, [None if k == "ei" else k for k in alv_valinnat], haku
    )

with st.container(key="myynnit-kortti"):
    if df.empty:
        st.markdown(
            '<div class="kortti-otsikko">0 riviä</div>', unsafe_allow_html=True
        )
        _tyhja_tila("Valituilla suodattimilla ei ole myyntejä.")
        st.stop()

    jalleenmyyjat = {j["id"]: j["nimi"] for j in hae_jalleenmyyjat()}
    tapahtumat = {t["id"]: t["nimi"] for t in hae_tapahtumat()}

    df = df.sort_values(["pvm", "id"], ascending=[False, False]).reset_index(drop=True)
    df["kanava_nimi"] = df["kanava"].map(KANAVA_NIMET).fillna(df["kanava"])
    df["alv"] = df["alv_kanta"].map(muotoile_alv_kanta)
    df["lahde_nimi"] = df["lahde"].map(LAHDE_NIMET).fillna(df["lahde"])
    df["jalleenmyyja"] = df["jalleenmyyja_id"].map(jalleenmyyjat)
    df["tapahtuma"] = df["tapahtuma_id"].map(tapahtumat)

    kokonaissumma = float(df["summa"].sum())
    st.markdown(
        f'<div class="kortti-otsikko">{len(df)} riviä, yhteensä {muotoile_eur(kokonaissumma)}</div>',
        unsafe_allow_html=True,
    )

    nakyma = pd.DataFrame(
        {
            # Päivämäärä ja summa pysyvät päivämääränä ja lukuna, jotta taulukon
            # lajittelu toimii; suomalainen esitys tulee column_configista.
            "Päivämäärä": pd.to_datetime(
                df["pvm"].astype(str).str[:10], format="%Y-%m-%d", errors="coerce"
            ),
            # Tuote ja summa heti alkuun, jotta ne näkyvät kapeallakin
            # näytöllä ilman vaakavieritystä.
            "Tuote": df["tuote"],
            "Summa": df["summa"].astype(float),
            "Kanava": df["kanava_nimi"],
            "ALV": df["alv"],
            "Kpl": df["maara"],
            "Kategoria": df["kategoria"],
            "Lähde": df["lahde_nimi"],
            "Jälleenmyyjä": df["jalleenmyyja"],
            "Tapahtuma": df["tapahtuma"],
        }
    )
    # Tyhjät tekstisolut tyhjinä eikä "None"-tekstinä
    for sarake in ("Tuote", "Kategoria", "Jälleenmyyjä", "Tapahtuma"):
        nakyma[sarake] = nakyma[sarake].astype(object).where(nakyma[sarake].notna(), "")

    # Taulukon avain vaihtuu suodattimien (ja tallennusten) mukana, jolloin
    # valinta nollautuu eikä osoita väärään riviin.
    suodatin_tila = repr(
        (alkupvm, loppupvm, sorted(kanavat), sorted(alv_valinnat), haku,
         st.session_state.get("myynnit_versio", 0))
    )
    taulu_avain = "myynnit_taulu_" + hashlib.md5(suodatin_tila.encode()).hexdigest()[:10]
    # Valinta palauttaa rivin sijainnin; tulkitaan se sen piirron id-listaa
    # vasten, jonka käyttäjä näki (data voi muuttua välissä toisessa välilehdessä).
    idt_avain = f"{taulu_avain}_idt"
    nahdyt_idt = st.session_state.get(idt_avain)
    nykyiset_idt = [int(i) for i in df["id"]]
    valinta = st.dataframe(
        nakyma,
        key=taulu_avain,
        hide_index=True,
        width="stretch",
        height=min(38 + 35 * len(nakyma), 560),
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "Päivämäärä": st.column_config.DateColumn("Päivämäärä", format="D.M.YYYY"),
            "Kpl": st.column_config.NumberColumn("Kpl", format="%d"),
            # "euro" muotoilee selaimen kielen mukaan (suomeksi 12,50 €)
            # Kiinteä leveys: muuten sarake mitoittuu latauksen arvoihin ja
            # oikealle tasattu "12 345,67 €" leikkautuu alusta.
            "Summa": st.column_config.NumberColumn("Summa", format="euro", width=120),
        },
    )

    toiminto_sarake, vienti_sarake = st.columns([3, 1], vertical_alignment="center")
    with vienti_sarake:
        st.download_button(
            "Lataa CSV",
            data=vie_csv(df),
            file_name=f"myynnit_{alkupvm.isoformat()}_{loppupvm.isoformat()}.csv",
            mime="text/csv",
            key="myynnit_csv",
        )

    valitut = valinta.selection.rows if valinta is not None else []
    idt = nahdyt_idt if nahdyt_idt is not None else nykyiset_idt
    st.session_state[idt_avain] = nykyiset_idt
    with toiminto_sarake:
        valittu_id = idt[valitut[0]] if valitut and valitut[0] < len(idt) else None
        if not valitut:
            st.caption("Valitse rivi taulukosta muokataksesi tai poistaaksesi sen.")
        elif valittu_id not in nykyiset_idt:
            st.warning(RIVI_EI_KAYTETTAVISSA)
        else:
            rivi = _rivi_dictiksi(df.iloc[nykyiset_idt.index(valittu_id)])
            if rivi["lahde"] == "kasin":
                muokkaa_sarake, poista_sarake, _ = st.columns([1, 1, 3])
                with muokkaa_sarake:
                    if st.button("Muokkaa", key="myynnit_muokkaa"):
                        _valmistele_muokkaus(rivi)
                        _muokkaa_dialog()
                with poista_sarake:
                    if st.button("Poista", key="myynnit_poista"):
                        st.session_state["poista_rivi"] = rivi
                        _poista_dialog()
            else:
                st.caption(
                    f"Rivi on tuotu lähteestä {rivi['lahde_nimi']}, joten sitä ei "
                    "voi muokata täällä."
                )
