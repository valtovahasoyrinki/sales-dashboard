"""Jaetut UI-apurit: design-tokenit, muotoilufunktiot, kaavio/taulukko-rakentajat
ja globaali CSS. Käytetään dashboard.py:ssä ja naytot/-alasivuilla.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import math
import re
from collections.abc import Callable
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

# Uudelleenviennit: sivut tuovat nämä common.ui:sta
from common.alv import (  # noqa: F401
    ALV_KANNAT,
    ALV_LYHYTNIMET,
    ALV_PROSENTIT,
    EI_MAARITELTY,
    normalisoi_alv_kanta,
)
from common.mittarit import (  # noqa: F401
    KUUKAUSI_LYHENTEET,
    KUUKAUSI_NIMET,
    PVM_MAX,
    PVM_MIN,
    muotoile_aikavali,
    muotoile_eur,
    muotoile_kuukausi,
    muotoile_muutos,
    muotoile_prosentti,
    muotoile_pvm,
    muotoile_tulos,
    noin_eur,
)
from common.tietokanta import hae_kaikki as _hae_kaikki

# Datan korostusväri (palkit, viivat): sama kuin --data ja ALV-kanta Taide
ACCENT = "#26703A"
# Ei-korkeimpien pylväiden täyttö (datamerkki): --border-control, koska
# --divider (#EEEAE2) olisi valkoisella kortilla lähes näkymätön.
NEUTRAL = "#D6D0C4"
TEXT_PRIMARY = "#1B1B1B"
TEXT_SECONDARY = "#625F58"
BG_CARD = "#FFFFFF"
FONT_FAMILY = "Montserrat, system-ui, sans-serif"

KANAVA_NIMET = {
    "taide_verkkokauppa": "Taide-verkkokauppa",
    "lahjatavara_verkkokauppa": "Lahjatavara-verkkokauppa",
    "messut": "Messut",
    "ateljee": "Ateljee",
    "jalleenmyynti": "Jälleenmyynti",
}

# Värit ALV-kannoittain (kaaviot, palkit). Avain None = "Ei määritelty".
ALV_VARIT = {"taide": "#26703A", "lahjatavara": "#C9781F", None: "#8F8B83"}
WARNING = "#9A4F06"


@st.cache_data(ttl=5)
def hae_kaikki_cached(
    alkupvm: str | None = None,
    loppupvm: str | None = None,
    kanava: str | list[str] | None = None,
    tapahtuma_id: int | None = None,
    jalleenmyyja_id: int | None = None,
) -> list[dict]:
    """Välimuistissa 5s. Kutsu hae_kaikki_cached.clear() jokaisen tallennuksen/
    poiston jälkeen ennen st.rerun(), tai käyttäjä näkee vanhentunutta dataa."""
    return _hae_kaikki(
        alkupvm=alkupvm, loppupvm=loppupvm, kanava=kanava,
        tapahtuma_id=tapahtuma_id, jalleenmyyja_id=jalleenmyyja_id,
    )


def tyhjenna_valimuisti() -> None:
    """Tyhjentää datahakujen välimuistin tallennuksen/poiston jälkeen."""
    hae_kaikki_cached.clear()


def _pysyva_avain(avain: str) -> str:
    return f"{avain}_valinta"


def alusta_valinta(avain: str, oletus: object, vaihtoehdot: list) -> None:
    """Kutsu JOKA AJOLLA ennen segmented_controlia (ilman default-parametria).

    Valinta säilytetään widgetistä erillisessä avaimessa, koska Streamlit
    poistaa widgetin oman avaimen, kun sivulta siirrytään pois. Widgetin avain
    alustetaan siitä, joten käyttäjän viimeisin valinta palautuu myös toiselta
    sivulta palattaessa."""
    arvo = st.session_state.get(_pysyva_avain(avain), oletus)
    if arvo not in vaihtoehdot:
        arvo = oletus
    st.session_state[_pysyva_avain(avain)] = arvo
    st.session_state[avain] = arvo


def pida_valinta(avain: str, oletus: object) -> None:
    """on_change-callback segmented_controlille: aktiivisen vaihtoehdon klikkaus
    (uusi arvo None) palauttaa nykyisen valinnan, joten jokin vaihtoehto on aina
    valittuna. Käyttö: alusta_valinta(...) ennen widgettiä ja
    on_change=pida_valinta, args=(avain, oletus)."""
    if st.session_state.get(avain) is None:
        st.session_state[avain] = st.session_state.get(_pysyva_avain(avain), oletus)
    else:
        st.session_state[_pysyva_avain(avain)] = st.session_state[avain]


def valitse_idlla(
    otsikko: str,
    avain: str,
    nimet: dict,
    oletus: object = None,
    muutos: Callable[[], None] | None = None,
) -> object:
    """Selectbox, jonka arvot ovat id:itä ja näkyvät tekstit nimet[id].

    Valittu id säilytetään widgetistä erillisessä avaimessa (avain), joten se
    säilyy sivulta toiselle siirryttäessä. Widgetin avain sisältää nimien
    tiivisteen: kun nimi muuttuu (esim. uudelleennimeäminen), widget luodaan
    uudelleen samalla valinnalla eikä se näytä vanhaa nimeä. muutos = valinnainen
    lisäcallback, jota kutsutaan valinnan muututtua (arvo luettavissa
    st.session_state[avain]:sta)."""
    tiiviste = hashlib.md5(repr(list(nimet.items())).encode()).hexdigest()[:8]
    widget_avain = f"{avain}__{tiiviste}"
    valittu = st.session_state.get(avain)
    if valittu not in nimet:
        valittu = oletus if oletus in nimet else next(iter(nimet))
        st.session_state[avain] = valittu
    if st.session_state.get(widget_avain) not in nimet:
        st.session_state[widget_avain] = valittu

    def _talleta() -> None:
        st.session_state[avain] = st.session_state[widget_avain]
        if muutos is not None:
            muutos()

    arvo = st.selectbox(
        otsikko,
        options=list(nimet),
        format_func=lambda i: nimet[i],
        key=widget_avain,
        on_change=_talleta,
        filter_mode=None,
        placeholder="Valitse…",
    )
    st.session_state[avain] = arvo
    return arvo


_MARKDOWN_ERIKOISMERKIT = set("\\`*_{}[]()#+-.!|<>~$:")


def md_teksti(teksti: object) -> str:
    """Käyttäjän syöttämä teksti turvallisesti Streamlitin markdown-viesteihin
    (st.success, st.write ym.): erikoismerkit escapetaan, ettei esim. "*" tai
    "$" muotoile tekstiä."""
    return "".join("\\" + m if m in _MARKDOWN_ERIKOISMERKIT else m for m in str(teksti))


# --- Kaavio: vaakapylväät, korkein arvo aksenttivärillä, loput neutraalilla -----

# Nimi piirretään omalle rivilleen pylvään yläpuolelle eikä vasemmalle akselille:
# pitkä akselilabel veisi kapeassa kortissa koko leveyden ja Vegan fit-autosize
# puristaisi pylväät nollaleveyksisiksi. Näin pylväsalue on aina koko leveys
# miinus summateksti, nimen pituudesta riippumatta.
PYLVAS_RIVIN_KORKEUS = 48
PYLVAS_PAKSUUS = 14
PYLVAS_TEKSTIVARA = 84  # summatekstin tila pylvään oikealla puolella (px)
PYLVAS_TEKSTIVARA_OSUUS = 128  # sama, kun summan perään tulee osuus " (42 %)"


def muotoile_kpl(maara: float) -> str:
    return f"{int(round(maara)):,}".replace(",", " ") + " kpl"

PYLVAS_TYNKA = 3  # px: jokainen positiivinen arvo näkyy vähintään tämän levyisenä


def rakenna_pylvaskaavio(
    data: pd.DataFrame,
    nimi_sarake: str,
    arvo_muoto: str = "eur",
    jarjestys: list[str] | None = None,
    nayta_osuus: bool = False,
) -> alt.Chart:
    """Vaakapylväät sarakkeesta "summa". arvo_muoto "eur" tai "kpl" (summa on
    silloin kappalemäärä). jarjestys = kiinteä nimijärjestys ylhäältä alas
    (oletus: suurin ylimpänä). nayta_osuus lisää arvon perään osuuden " (42 %)"."""
    data = data.copy()
    maksimi = float(data["summa"].max())
    data["on_korkein"] = data["summa"] == maksimi
    muotoilija = muotoile_kpl if arvo_muoto == "kpl" else muotoile_eur
    data["summa_teksti"] = data["summa"].apply(muotoilija)
    tekstivara = PYLVAS_TEKSTIVARA
    if nayta_osuus:
        kokonais = float(data["summa"].sum())
        osuudet = data["summa"] / kokonais * 100 if kokonais > 0 else data["summa"] * 0
        data["summa_teksti"] = data["summa_teksti"] + osuudet.map(lambda o: f" ({o:.0f} %)")
        tekstivara = PYLVAS_TEKSTIVARA_OSUUS

    # Pylväsalueen leveys = kaavion leveys - summatekstin vara, joten korkeinkin
    # pylväs jättää tilaa summatekstille eikä teksti leikkaudu.
    x_asteikko = alt.Scale(
        domain=[0, maksimi if maksimi > 0 else 1],
        range=[0, alt.expr(f"max(width - {tekstivara}, 0)")],
    )
    tooltip = [
        alt.Tooltip(f"{nimi_sarake}:N", title="Nimi"),
        alt.Tooltip("summa_teksti:N", title="Määrä" if arvo_muoto == "kpl" else "Summa"),
    ]

    perusta = alt.Chart(data).encode(
        y=alt.Y(
            f"{nimi_sarake}:N",
            sort=(
                jarjestys
                if jarjestys is not None
                else alt.EncodingSortField(field="summa", op="min", order="descending")
            ),
            title=None,
            axis=None,
        )
    )

    # Nimi pylvään yläpuolella, rivin koko leveys käytössä (liian pitkä katkeaa
    # "…"-merkkiin, koko nimi näkyy tooltipissa).
    nimet = perusta.mark_text(
        align="left",
        baseline="bottom",
        dy=-4,
        x=0,
        color=TEXT_PRIMARY,
        fontSize=13,
        fontWeight=500,
        limit=alt.expr("width"),
    ).encode(text=f"{nimi_sarake}:N", tooltip=tooltip)

    # Kiinteä 3 px tynkä pylvään alla: pienikin positiivinen arvo näkyy, mutta
    # pylväiden pituudet pysyvät suhteessa todellisiin summiin.
    tyngat = (
        perusta.mark_bar(size=PYLVAS_PAKSUUS, yOffset=PYLVAS_PAKSUUS / 2 + 2)
        .encode(
            x=alt.value(0),
            x2=alt.value(PYLVAS_TYNKA),
            color=alt.condition(alt.datum.on_korkein, alt.value(ACCENT), alt.value(NEUTRAL)),
            # 0 €: ei tynkää. Piilotetaan läpinäkyvyydellä eikä transform_filterillä,
            # koska eri data kerroksittain rikkoo yhteisen y-järjestyksen (suurin ylimpänä).
            opacity=alt.condition("datum.summa > 0", alt.value(1), alt.value(0)),
            tooltip=tooltip,
        )
    )

    pylvaat = perusta.mark_bar(
        cornerRadiusEnd=4, size=PYLVAS_PAKSUUS, yOffset=PYLVAS_PAKSUUS / 2 + 2
    ).encode(
        x=alt.X("summa:Q", title=None, axis=None, scale=x_asteikko),
        color=alt.condition(alt.datum.on_korkein, alt.value(ACCENT), alt.value(NEUTRAL)),
        tooltip=tooltip,
    )

    tekstit = perusta.mark_text(
        align="left",
        baseline="middle",
        dx=8,
        dy=PYLVAS_PAKSUUS / 2 + 2,
        color=TEXT_SECONDARY,
        fontSize=12,
        fontWeight=500,
    ).encode(
        x=alt.X("summa:Q", scale=x_asteikko),
        text="summa_teksti:N",
    )

    return (
        (tyngat + pylvaat + tekstit + nimet)
        .properties(
            # Kiinteä korkeus = rivit x rivikorkeus (sama kuin alt.Step(48)
            # oletuspaddingeilla). Step-korkeus antaisi Vegan "Dropping fit-y"
            # -varoituksen kaikilla fit-tyypeillä, myös fit-x:llä.
            height=len(data) * PYLVAS_RIVIN_KORKEUS,
            padding={"left": 0, "right": 0, "top": 4, "bottom": 4},
            # Vain leveys sovitetaan korttiin, korkeus pysyy rivien mukaisena.
            autosize=alt.AutoSizeParams(type="fit-x", contains="padding"),
        )
        # configure() ensin: se korvaa koko configin, joten myöhemmät
        # configure_*-kutsut eivät saa jäädä sen alle.
        .configure(font=FONT_FAMILY)
        .configure_view(strokeWidth=0, fill="transparent")
        .configure_axis(grid=False)
    )


# --- Taulukko: kevyt oma HTML natiivin st.dataframe-ulkoasun sijaan ------------


def muotoile_alv_kanta(arvo: object) -> str:
    """Rivin ALV-kanta prosenttina ("13,5 %"), tuntematon -> "—"."""
    kanta = normalisoi_alv_kanta(arvo)
    if kanta is None:
        return "—"
    return f"{ALV_PROSENTIT[kanta]}".replace(".", ",") + " %"


def rakenna_taulukko_html(rivit: pd.DataFrame) -> str:
    """Myyntirivit taulukkona. Kategoria-sarake vain, jos jollakin rivillä on
    kategoria (käsin syötetyillä riveillä sitä ei ole)."""
    nayta_kategoria = any(pd.notna(k) and str(k).strip() for k in rivit["kategoria"])
    solut = []
    for _, rivi in rivit.iterrows():
        kanava_nimi = html_lib.escape(str(rivi["kanava_nimi"]))
        tuote = rivi["tuote"] if pd.notna(rivi["tuote"]) else "—"
        tuote = html_lib.escape(str(tuote))
        kategoria = rivi["kategoria"] if pd.notna(rivi["kategoria"]) else "—"
        kategoria = f'<td class="td-muted">{html_lib.escape(str(kategoria))}</td>'
        solut.append(
            "<tr>"
            f'<td class="td-muted">{html_lib.escape(muotoile_pvm(rivi["pvm"]))}</td>'
            f"<td>{kanava_nimi}</td>"
            f"<td>{tuote}</td>"
            f"{kategoria if nayta_kategoria else ''}"
            f'<td class="td-muted td-alv">{muotoile_alv_kanta(rivi.get("alv_kanta"))}</td>'
            f'<td class="td-summa">{muotoile_eur(rivi["summa"])}</td>'
            "</tr>"
        )

    return (
        '<table class="data-table">'
        "<thead><tr>"
        "<th>Päivämäärä</th><th>Kanava</th><th>Tuote</th>"
        f"{'<th>Kategoria</th>' if nayta_kategoria else ''}<th>ALV</th>"
        '<th class="th-summa">Summa</th>'
        "</tr></thead>"
        f"<tbody>{''.join(solut)}</tbody>"
        "</table>"
    )


# --- ALV-erittelytaulukko (common.mittarit.alv_erittely) ----------


def _muotoile_osuus(osuus: float) -> str:
    return f"{osuus:.1f}".replace(".", ",") + " %"


def rakenna_alv_erittely_html(erittely: list[dict]) -> str:
    """ALV-erittelytaulukko + yhteensä-rivi. Arviot "—", kun kantaa ei tunneta.
    Yhteensä-rivin arviot sisältävät vain rivit, joiden kanta tunnetaan."""
    solut = []
    for kohde in erittely:
        vero = kohde["vero_arvio"]
        veroton = kohde["veroton_arvio"]
        solut.append(
            "<tr>"
            f'<td><i class="alv-piste" style="background:{ALV_VARIT[kohde["kanta"]]}"></i>'
            f'{html_lib.escape(kohde["nimi"])}</td>'
            f'<td class="td-summa">{muotoile_eur(kohde["summa"])}</td>'
            f'<td class="td-summa td-muted">{muotoile_eur(vero) if vero is not None else "—"}</td>'
            f'<td class="td-summa td-muted">{muotoile_eur(veroton) if veroton is not None else "—"}</td>'
            f'<td class="td-summa td-muted">{_muotoile_osuus(kohde["osuus_pct"])}</td>'
            "</tr>"
        )
    summa = sum(k["summa"] for k in erittely)
    tunnetut = [k for k in erittely if k["vero_arvio"] is not None]
    vero_yht = sum(k["vero_arvio"] for k in tunnetut)
    veroton_yht = sum(k["veroton_arvio"] for k in tunnetut)
    # Tähti: arviot eivät sisällä "Ei määritelty" -myyntiä (selite kortin alla)
    tahti = "*" if any(k["kanta"] is None and k["summa"] != 0 for k in erittely) else ""
    solut.append(
        '<tr class="tr-yhteensa">'
        "<td>Yhteensä</td>"
        f'<td class="td-summa">{muotoile_eur(summa)}</td>'
        f'<td class="td-summa">{muotoile_eur(vero_yht) + tahti if tunnetut else "—"}</td>'
        f'<td class="td-summa">{muotoile_eur(veroton_yht) + tahti if tunnetut else "—"}</td>'
        f'<td class="td-summa">{_muotoile_osuus(100.0 if summa > 0 else 0.0)}</td>'
        "</tr>"
    )
    return (
        '<table class="data-table alv-erittely">'
        "<thead><tr>"
        "<th>ALV-kanta</th>"
        '<th class="th-summa">Myynti sis. ALV</th>'
        '<th class="th-summa">ALV-osuus (arvio)</th>'
        '<th class="th-summa">Veroton (arvio)</th>'
        '<th class="th-summa">Osuus</th>'
        "</tr></thead>"
        f"<tbody>{''.join(solut)}</tbody>"
        "</table>"
    )


# --- Sparkline: pieni inline-SVG-viiva kuukausisummista ---------------------------


def rakenna_sparkline_svg(arvot: list[float], leveys: int = 120, korkeus: int = 32) -> str:
    """Inline-SVG-viiva (aksenttiväri) ja piste viimeisessä arvossa. Pelkät
    nollat -> tasainen viiva pohjalla. Tyhjä lista -> ""."""
    if not arvot:
        return ""
    vara = 3  # px reunoilla, ettei viiva tai piste leikkaudu
    maksimi = max(max(arvot), 0)
    askel = (leveys - 2 * vara) / (len(arvot) - 1) if len(arvot) > 1 else 0
    pisteet = []
    for i, arvo in enumerate(arvot):
        x = vara + i * askel if len(arvot) > 1 else leveys - vara
        suhde = max(arvo, 0) / maksimi if maksimi > 0 else 0
        y = korkeus - vara - suhde * (korkeus - 2 * vara)
        pisteet.append((round(float(x), 1), round(float(y), 1)))
    polku = " ".join(f"{x},{y}" for x, y in pisteet)
    viimeinen_x, viimeinen_y = pisteet[-1]
    kuvaus = html_lib.escape(
        f"Myynti kuukausittain, {len(arvot)} kk. Viimeisin kuukausi {muotoile_eur(arvot[-1])}.",
        quote=True,
    )
    return (
        f'<svg class="sparkline" width="{leveys}" height="{korkeus}" '
        f'viewBox="0 0 {leveys} {korkeus}" role="img" aria-label="{kuvaus}">'
        f'<polyline points="{polku}" fill="none" stroke="{ACCENT}" stroke-width="1.5" '
        'stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{viimeinen_x}" cy="{viimeinen_y}" r="2.5" fill="{ACCENT}"/>'
        "</svg>"
    )


# --- Jälleenmyyjäkortit (common.mittarit.jalleenmyyjakortit -> HTML-ruudukko) ------


def _alv_palkki_html(alv: dict, summa: float) -> str:
    """Ohut pinottu palkki + selitteet. "Ei määritelty" vain jos > 0."""
    kannat = ["taide", "lahjatavara"] + ([None] if alv.get(None, 0) > 0 else [])
    osat = []
    rivit = []
    for kanta in kannat:
        arvo = alv.get(kanta, 0.0)
        vari = ALV_VARIT[kanta]
        if summa > 0 and arvo > 0:
            osat.append(f'<span style="width:{arvo / summa * 100:.3f}%;background:{vari}"></span>')
        rivit.append(
            '<div class="jm-alv-rivi">'
            f'<span class="jm-alv-nimi"><i style="background:{vari}"></i>'
            f"{html_lib.escape(ALV_LYHYTNIMET[kanta])}</span>"
            f"<span>{muotoile_eur(arvo)}</span>"
            "</div>"
        )
    return (
        f'<div class="jm-alv-palkki">{"".join(osat)}</div>'
        f'<div class="jm-alv-rivit">{"".join(rivit)}</div>'
    )


def _tilitystila(viimeisin_kk: tuple[int, int] | None) -> str:
    if viimeisin_kk is None:
        return "Ei vielä tilityksiä"
    return f"Viimeisin tilitys: {muotoile_kuukausi(viimeisin_kk)}"


def _tilitystila_html(kortti: dict) -> str:
    return f'<div class="jm-tilitys">{_tilitystila(kortti["viimeisin_kk"])}</div>'


def rakenna_jalleenmyyjakortit_html(kortit: list[dict]) -> str:
    """Ruudukko jälleenmyyjäkortteja (järjestys tulee kutsujalta). Kaikki teksti
    escapetaan."""
    osat = []
    for kortti in kortit:
        nimi = html_lib.escape(kortti["nimi"])
        sijainti = html_lib.escape(kortti["sijainti"]) if kortti.get("sijainti") else ""

        muutos = kortti["muutos_pct"]
        if muutos is None:
            delta = '<div class="jm-delta muted">Ei vertailutietoa</div>'
        else:
            luokka = "positive" if muutos >= 0 else "negative"
            delta = (
                f'<div class="jm-delta {luokka}">{muotoile_muutos(muutos)} '
                "vs. edellinen jakso</div>"
            )

        kpl = f'<span>{muotoile_kpl(kortti["kpl"])}</span>'
        if kortti["eur_per_kpl"] is not None:
            kpl += f'<span>{muotoile_eur(kortti["eur_per_kpl"])}/kpl</span>'

        provisio = ""
        if kortti.get("provisio_pct") is not None:
            prosentti = f'{kortti["provisio_pct"]:g}'.replace(".", ",")
            provisio = (
                f'<div class="jm-provisio">Provisio {prosentti} %: sinulle arvio '
                f'<span>{muotoile_eur(kortti["sinulle_arvio"])}</span></div>'
            )

        osat.append(
            '<div class="jm-kortti">'
            f'<div class="jm-nimi" title="{nimi}">{nimi}</div>'
            f'<div class="jm-sijainti">{sijainti}</div>'
            f'<div class="jm-summa">{muotoile_eur(kortti["summa"])}</div>'
            f"{delta}"
            f'<div class="jm-kpl">{kpl}</div>'
            f"{provisio}"
            f'{_alv_palkki_html(kortti["alv"], kortti["summa"])}'
            '<div class="jm-sparkline">'
            f'{rakenna_sparkline_svg(kortti["sparkline"])}'
            '<span>12 kk</span></div>'
            f"{_tilitystila_html(kortti)}"
            "</div>"
        )
    return f'<div class="jm-grid">{"".join(osat)}</div>'


# --- Muutospilleri ja huomiolaatikko -----------------------------------------

_NUOLI_POLUT = {
    "nuoli-ylos": "M6 10V2M2.5 5.5 6 2l3.5 3.5",
    "nuoli-alas": "M6 2v8M2.5 6.5 6 10l3.5-3.5",
}


def _nuoli_svg(suunta: str) -> str:
    return (
        f'<svg class="muutos-nuoli {suunta}" width="12" height="12" viewBox="0 0 12 12" '
        'aria-hidden="true" focusable="false">'
        f'<path d="{_NUOLI_POLUT[suunta]}" stroke="currentColor" fill="none" '
        'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )


def muutos_pilleri_html(muutos: float | None) -> str:
    """Muutosprosentti pillerinä: nuoli (inline-SVG) + etumerkillinen teksti.
    None/NaN/ääretön -> "" (ei vertailupohjaa). Pyöristettynä nolla -> neutraali
    "0,0 %" ilman nuolta."""
    if muutos is None:
        return ""
    try:
        arvo = float(muutos)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(arvo):
        return ""
    if round(arvo, 1) == 0:
        return '<span class="muutos-pilleri neutral">0,0 %</span>'
    if arvo > 0:
        luokka, suunta = "positive", "nuoli-ylos"
    else:
        luokka, suunta = "negative", "nuoli-alas"
    teksti = html_lib.escape(muotoile_muutos(arvo))
    return f'<span class="muutos-pilleri {luokka}">{_nuoli_svg(suunta)}{teksti}</span>'


_HUOMIO_IKONIT = {
    # Varoituskolmio + huutomerkki
    "varoitus": (
        '<path d="M8 1.75 14.75 13.5H1.25L8 1.75Z" stroke="currentColor" fill="none" '
        'stroke-width="1.5" stroke-linejoin="round"/>'
        '<path d="M8 6.25v3.25" stroke="currentColor" fill="none" stroke-width="1.5" '
        'stroke-linecap="round"/>'
        '<circle cx="8" cy="11.6" r="0.9" fill="currentColor"/>'
    ),
    # Ympyrä + i
    "info": (
        '<circle cx="8" cy="8" r="6.75" stroke="currentColor" fill="none" stroke-width="1.5"/>'
        '<path d="M8 7.25v4" stroke="currentColor" fill="none" stroke-width="1.5" '
        'stroke-linecap="round"/>'
        '<circle cx="8" cy="4.9" r="0.9" fill="currentColor"/>'
    ),
}

_SALLITUT_LINKKIALUT = ("#", "http://", "https://")


def _linkki_sallittu(linkki: str) -> bool:
    puhdas = linkki.strip().lower()
    if puhdas.startswith("/"):
        return not puhdas.startswith("//")
    return puhdas.startswith(_SALLITUT_LINKKIALUT)


def huomio_html(
    otsikko: str,
    linkkiteksti: str | None = None,
    linkki: str | None = None,
    *,
    tyyppi: str = "varoitus",
) -> str:
    """Huomiolaatikko: varoitus (kolmio) tai info (i-ikoni), valinnainen linkki.
    Otsikko ja linkkiteksti escapetetaan; linkiksi sallitaan vain suhteellinen
    polku ("/..."), ankkuri ("#...") tai http(s)-osoite."""
    if tyyppi not in _HUOMIO_IKONIT:
        raise ValueError(f"Tuntematon huomiotyyppi: {tyyppi!r}")
    if (linkkiteksti is None) != (linkki is None):
        raise ValueError("Anna sekä linkkiteksti että linkki, tai ei kumpaakaan.")
    if linkki is not None and not _linkki_sallittu(linkki):
        raise ValueError(f"Linkki ei ole sallittu: {linkki!r}")

    ikoni = (
        '<svg class="huomio-ikoni" width="16" height="16" viewBox="0 0 16 16" '
        f'aria-hidden="true" focusable="false">{_HUOMIO_IKONIT[tyyppi]}</svg>'
    )
    teksti = f'<span class="huomio-otsikko">{html_lib.escape(otsikko)}</span>'
    if linkki is not None:
        teksti += (
            f' <a class="huomio-linkki" href="{html_lib.escape(linkki, quote=True)}">'
            f"{html_lib.escape(linkkiteksti)}</a>"
        )
    return (
        f'<div class="huomio huomio-{tyyppi}" lang="fi">{ikoni}'
        f'<div class="huomio-teksti">{teksti}</div></div>'
    )


# --- Etusivun listat ja kaavioselite -----------------------------------------------


def rakenna_variselite_html(varit: dict[str, str], viiva: str | None = None) -> str:
    """Kaavion HTML-selite: värineliö + nimi jokaisesta ryhmästä. viiva = lisäksi
    viivamerkki ja sen nimi (vuosikaavion edellinen vuosi)."""
    osat = "".join(
        f'<span><i style="background:{vari}"></i>{html_lib.escape(nimi)}</span>'
        for nimi, vari in varit.items()
    )
    if viiva is not None:
        osat += f'<span><i class="viiva"></i>{html_lib.escape(viiva)}</span>'
    return f'<div class="kaavio-selite">{osat}</div>'


def rakenna_kanavapalkit_html(kanavat: list[tuple[str, float]]) -> str:
    """Kanavat (nimi, summa) suurin ensin: nimi, summa ja aksenttipalkki
    suhteessa suurimpaan kanavaan."""
    if not kanavat:
        return '<div class="kortti-tyhja">Ei myyntejä valittuna vuonna.</div>'
    maksimi = max(float(s) for _, s in kanavat)
    rivit = []
    for nimi, summa in kanavat:
        leveys = float(summa) / maksimi * 100 if maksimi > 0 else 0.0
        rivit.append(
            '<div class="kanavapalkki">'
            '<div class="kanavapalkki-teksti">'
            f"<span>{html_lib.escape(str(nimi))}</span>"
            f"<span>{muotoile_eur(summa)}</span></div>"
            f'<div class="kanavapalkki-tausta"><span style="width:{max(leveys, 0):.3f}%"></span></div>'
            "</div>"
        )
    return f'<div class="kanavapalkit">{"".join(rivit)}</div>'


def rakenna_top_lista_html(tuotteet: pd.DataFrame, arvo_muoto: str = "eur") -> str:
    """Numeroitu tuotelista (sarakkeet tuote, arvo). arvo_muoto "eur" tai "kpl"."""
    if tuotteet.empty:
        return '<div class="kortti-tyhja">Ei myyntejä valittuna vuonna.</div>'
    muotoilija = muotoile_kpl if arvo_muoto == "kpl" else muotoile_eur
    rivit = []
    for numero, (tuote, arvo) in enumerate(zip(tuotteet["tuote"], tuotteet["arvo"]), start=1):
        nimi = html_lib.escape(str(tuote))
        rivit.append(
            "<li>"
            f'<span class="top-numero">{numero}</span>'
            f'<span class="top-nimi" title="{nimi}">{nimi}</span>'
            f'<span class="top-arvo">{muotoilija(arvo)}</span>'
            "</li>"
        )
    return f'<ol class="top-lista">{"".join(rivit)}</ol>'


# --- Etusivun vuosinäkymä: vuosikortti, kaavio, tunnusluvut ja listat ----------------


def rakenna_vuosi_html(
    vuosi: int,
    summa: float,
    vertailu: dict | None,
    varit: dict[str, str],
    viime_vuosi_mukana: bool,
) -> str:
    """Vuosikortin yläosa: vuoden myynti, muutospilleri ja vertailusumma
    (vertailu = common.mittarit.vuosivertailu) sekä kaavion selite."""
    pilleri = vertailuteksti = ""
    if vertailu is not None:
        pilleri = muutos_pilleri_html(vertailu["muutos_pct"])
        aika = "yhteensä" if vertailu["koko_vuosi"] else "samaan aikaan"
        vertailuteksti = (
            f'<div class="hero-vertailu">Vuonna {vuosi - 1} {aika} '
            f'n. {noin_eur(vertailu["summa"])}</div>'
        )
    selite = rakenna_variselite_html(varit, f"Vuosi {vuosi - 1}" if viime_vuosi_mukana else None)
    return (
        '<div class="vuosi-yhteenveto"><div>'
        f'<div class="hero-otsikko">Myynti {vuosi} (sis. ALV)</div>'
        f'<div class="hero-summarivi"><span class="hero-summa">{muotoile_eur(summa)}</span>'
        f"{pilleri}</div>{vertailuteksti}</div>{selite}</div>"
    )


def vuosikaavion_varit(kuukaudet: list[dict]) -> dict[str, str]:
    """Vuosikaavion ryhmät {nimi: väri} alhaalta ylös. "Ei määritelty" vain, jos
    sitä on jonain kuukautena."""
    kannat = ["taide", "lahjatavara"]
    if any(k["kannat"][None] != 0 for k in kuukaudet):
        kannat.append(None)
    return {ALV_LYHYTNIMET[kanta]: ALV_VARIT[kanta] for kanta in kannat}


# Kapeassa kaaviossa kuukaudet ovat numeroina ja summatekstit pystyssä. Raja on
# niin leveä, että viisinumeroiset summat (12 345 €) mahtuvat vaakaan vierekkäin.
VUOSIKAAVIO_KAPEA = "width < 640"
VUOSIKAAVIO_KORKEUS = 208  # sovitettu niin, että jälleenmyyjien ensimmäinen rivi näkyy 1280×820-ikkunassa


def rakenna_vuosikaavio(kuukaudet: list[dict], vuosi: int) -> alt.LayerChart:
    """Vuoden myynti kuukausipalkkeina ALV-kannoittain pinottuna, edellisen vuoden
    sama kuukausi vaakaviivana ja kuukauden summa palkin päällä. kuukaudet =
    common.mittarit.vuoden_kuukaudet."""
    varit = vuosikaavion_varit(kuukaudet)
    kannat = [kanta for kanta, nimi in ALV_LYHYTNIMET.items() if nimi in varit]
    palkit, summat, kuvaus = [], [], []
    for k in kuukaudet:
        nimi = f"{KUUKAUSI_NIMET[k['kuukausi'] - 1]} {vuosi}"
        viime = k["viime_vuosi"]
        # Tuleva kuukausi ilman myyntejä jää tyhjäksi, muuten näytetään myös "0 €"
        nakyva = k["tila"] != "tuleva" or any(arvo != 0 for arvo in k["kannat"].values())
        yhteiset = {
            "kuukausi": k["kuukausi"],
            "kuukausi_teksti": nimi + (" (kesken)" if k["tila"] == "kuluva" else ""),
            "yhteensa_teksti": muotoile_eur(k["summa"]),
            "viime_teksti": muotoile_eur(viime) if viime is not None else "—",
        }
        summat.append(
            {
                **yhteiset,
                "huippu": sum(arvo for arvo in k["kannat"].values() if arvo > 0),
                "pohja": sum(arvo for arvo in k["kannat"].values() if arvo < 0),
                "teksti": noin_eur(k["summa"]) if nakyva else "",
                "viime_vuosi": float(viime or 0),
            }
        )
        palkit += [
            {
                **yhteiset,
                "kanta": ALV_LYHYTNIMET[kanta],
                "jarjestys": i,
                "summa": k["kannat"][kanta],
                "summa_teksti": muotoile_eur(k["kannat"][kanta]),
            }
            for i, kanta in enumerate(kannat)
        ]
        if nakyva:
            kuvaus.append(f"{KUUKAUSI_NIMET[k['kuukausi'] - 1]} {noin_eur(k['summa'])}")

    lyhenteet = "[" + ", ".join(f"'{nimi}'" for nimi in KUUKAUSI_LYHENTEET) + "]"
    x = alt.X(
        "kuukausi:O",
        title=None,
        scale=alt.Scale(domain=list(range(1, 13))),
        axis=alt.Axis(
            labelAngle=0,
            labelOverlap=False,
            labelExpr=f"{VUOSIKAAVIO_KAPEA} ? datum.value : {lyhenteet}[datum.value - 1]",
            domain=False,
            ticks=False,
            labelColor=TEXT_SECONDARY,
            labelFontSize=12,
            labelPadding=8,
        ),
    )
    viimeiset = [s["viime_vuosi"] for s in summat]
    # Palkkien yläpuolelle jää kiinteä tila summateksteille
    y_asteikko = alt.Scale(
        domain=[
            min(0, *(s["pohja"] for s in summat), *viimeiset),
            max(1, *(s["huippu"] for s in summat), *viimeiset),
        ],
        range=[alt.expr("height"), alt.expr(f"{VUOSIKAAVIO_KAPEA} ? 56 : 24")],
        nice=False,
    )

    def _y(sarake: str) -> alt.Y:
        return alt.Y(f"{sarake}:Q", title=None, axis=None, scale=y_asteikko)

    tooltip_kuukausi = alt.Tooltip("kuukausi_teksti:N", title="Kuukausi")
    tooltip_summat = [
        alt.Tooltip("yhteensa_teksti:N", title="Kuukausi yhteensä"),
        alt.Tooltip("viime_teksti:N", title=f"Vuonna {vuosi - 1}"),
    ]
    kerrokset = [
        alt.Chart(pd.DataFrame(palkit))
        .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
        .encode(
            x=x,
            y=_y("summa").stack("zero"),
            color=alt.Color(
                "kanta:N",
                scale=alt.Scale(domain=list(varit), range=list(varit.values())),
                legend=None,
            ),
            order=alt.Order("jarjestys:Q", sort="ascending"),
            tooltip=[
                tooltip_kuukausi,
                alt.Tooltip("kanta:N", title="ALV-kanta"),
                alt.Tooltip("summa_teksti:N", title="Summa"),
                *tooltip_summat,
            ],
        )
    ]
    # Tyhjä kerros antaisi Vegan "Infinite extent" -varoituksen, joten viivat
    # piirretään vain, jos niitä on. Valkoinen reuna erottaa viivan palkista.
    viivat = [s for s in summat if s["viime_vuosi"] != 0]
    if viivat:
        viiva = alt.Chart(pd.DataFrame(viivat)).encode(
            x=x.bandPosition(0),
            x2=alt.X2("kuukausi", bandPosition=1),
            y=_y("viime_vuosi"),
            tooltip=[tooltip_kuukausi, *tooltip_summat],
        )
        kerrokset += [
            viiva.mark_rule(color=BG_CARD, strokeWidth=4),
            viiva.mark_rule(color=TEXT_SECONDARY, strokeWidth=2),
        ]
    # Tuleva vuosi ilman myyntejä: ei yhtään tekstiä, joten ei myöskään kerrosta
    tekstit = [s for s in summat if s["teksti"]]
    if tekstit:
        # Jos edellisen vuoden viiva osuisi tekstin kohdalle, teksti nousee sen yläpuolelle
        # (y-asteikko kattaa myös viivat, joten ylhäällä on aina tilaa)
        ero = "(scale('y', datum.huippu) - scale('y', datum.viime_vuosi))"
        siirto = f"({ero} > 0 && {ero} < ({VUOSIKAAVIO_KAPEA} ? 56 : 20) ? {ero} : 0)"
        teksti = alt.Chart(pd.DataFrame(tekstit)).encode(x=x, y=_y("huippu"), text="teksti:N")
        asettelu = {
            "fontSize": 12,
            "fontWeight": 500,
            "angle": alt.expr(f"{VUOSIKAAVIO_KAPEA} ? 270 : 0"),
            "align": alt.expr(f"{VUOSIKAAVIO_KAPEA} ? 'left' : 'center'"),
            "baseline": alt.expr(f"{VUOSIKAAVIO_KAPEA} ? 'middle' : 'bottom'"),
            "dx": alt.expr(f"{VUOSIKAAVIO_KAPEA} ? 6 + {siirto} : 0"),
            "dy": alt.expr(f"{VUOSIKAAVIO_KAPEA} ? 0 : -5 - {siirto}"),
        }
        kerrokset += [
            teksti.mark_text(
                color=BG_CARD, stroke=BG_CARD, strokeWidth=4, strokeJoin="round", **asettelu
            ),
            teksti.mark_text(color=TEXT_PRIMARY, **asettelu),
        ]

    return (
        alt.layer(*kerrokset)
        .properties(
            height=VUOSIKAAVIO_KORKEUS,
            padding={"left": 0, "right": 0, "top": 0, "bottom": 4},
            description=f"Myynti kuukausittain vuonna {vuosi}: {', '.join(kuvaus) or 'ei myyntejä'}.",
        )
        .configure(font=FONT_FAMILY)  # ensin: configure() korvaa koko configin
        .configure_view(strokeWidth=0, fill="transparent")
        .configure_axis(grid=False)
        .configure_scale(bandPaddingInner=0.25)
    )


def rakenna_tunnusluvut_html(luvut: list[tuple[str, str, str]]) -> str:
    """Vuosikortin tunnusluvut (otsikko, arvo, selite) vierekkäin."""
    osat = []
    for otsikko, arvo, selite in luvut:
        # Sitovat välilyönnit: "2 621 €" ei katkea kahdelle riville
        selite = re.sub(r"(?<=\d) (?=[\d€])", "\u00a0", html_lib.escape(selite))
        lisa = f'<span class="tunnusluku-selite">{selite}</span>' if selite else ""
        osat.append(
            '<div class="tunnusluku">'
            f'<span class="tunnusluku-otsikko">{html_lib.escape(otsikko)}</span>'
            f'<span class="tunnusluku-arvo">{html_lib.escape(arvo)}</span>{lisa}</div>'
        )
    return f'<div class="tunnusluvut">{"".join(osat)}</div>'


def rakenna_jalleenmyyjavuosi_html(kortit: list[dict], vuosi: int) -> str:
    """Etusivun jälleenmyyjärivit (common.mittarit.jalleenmyyjien_vuosi): nimi,
    palkki suhteessa suurimpaan, viimeisin tilitys, summa sekä muutos ja
    edellisen vuoden vertailusumma. Vertailusumma näytetään, vaikka prosenttia
    ei voisi laskea (tilitykset alkaneet kesken edellisen vuoden)."""
    if not kortit:
        return '<div class="kortti-tyhja">Ei vielä jälleenmyyjiä.</div>'
    maksimi = max(k["summa"] for k in kortit)
    rivit = []
    for kortti in kortit:
        nimi = html_lib.escape(kortti.get("nimi") or "")
        sijainti = html_lib.escape(kortti["sijainti"]) if kortti.get("sijainti") else ""
        leveys = max(kortti["summa"] / maksimi * 100, 0) if maksimi > 0 else 0
        arvio = ""
        if kortti.get("sinulle_arvio") is not None and kortti["summa"] > 0:
            arvio = (
                '<span class="jm-vuosi-selite">sinulle arvio '
                f'{muotoile_eur(kortti["sinulle_arvio"])}</span>'
            )
        muutos = muutos_pilleri_html(kortti["muutos_pct"])
        if (kortti["vertailu_summa"] or 0) > 0:
            muutos += (
                f'<span class="jm-vuosi-selite">{vuosi - 1}: '
                f'{noin_eur(kortti["vertailu_summa"])}</span>'
            )
        rivit.append(
            "<li>"
            f'<div class="jm-vuosi-tiedot"><span class="jm-vuosi-nimi">{nimi}</span>'
            f'<span class="jm-vuosi-selite">{sijainti}</span></div>'
            '<div class="jm-vuosi-palkki">'
            f'<div class="jm-vuosi-tausta"><span style="width:{leveys:.3f}%"></span></div>'
            f'<span class="jm-vuosi-selite">{_tilitystila(kortti["viimeisin_kk"])}</span></div>'
            f'<div class="jm-vuosi-summa"><span>{muotoile_eur(kortti["summa"])}</span>{arvio}</div>'
            f'<div class="jm-vuosi-muutos">{muutos}</div>'
            "</li>"
        )
    return f'<div class="jm-vuosi"><ul>{"".join(rivit)}</ul></div>'


def rakenna_tapahtumalista_html(tapahtumat: list[dict], vuosi: int) -> str:
    """Vuoden tapahtumat (common.mittarit.vuoden_tapahtumat): nimi, aikaväli ja
    oikealla myynti sekä tulos tai tila."""
    if not tapahtumat:
        return f'<div class="kortti-tyhja">Ei tapahtumia vuonna {vuosi}.</div>'
    rivit = []
    for t in tapahtumat:
        arvo, selite, luokka = muotoile_eur(t["myynti"]), "", ""
        if t["tila"] == "tulossa":
            arvo, selite = "", "Tulossa"
        elif t["tila"] == "kaynnissa":
            selite = "Käynnissä"
        elif t["tulos"] is not None:
            selite = f"tulos {muotoile_tulos(t['tulos'])}"
            luokka = " positive" if t["tulos"] >= 0 else " negative"
        rivit.append(
            f'<li><div><span class="tapahtuma-nimi">{html_lib.escape(t["nimi"])}</span>'
            f'<span class="tapahtuma-summa">{arvo}</span></div>'
            f'<div class="tapahtuma-selite"><span>{muotoile_aikavali(t["alku"], t["loppu"])}</span>'
            f'<span class="tapahtuma-tila{luokka}">{selite}</span></div></li>'
        )
    return f'<ul class="tapahtumalista">{"".join(rivit)}</ul>'


# --- Design-tokenit ja globaali CSS ---------------------------------------------


LOGO = Path(__file__).parent / "kuvat" / "logo.png"


def nayta_logo() -> None:
    st.logo(str(LOGO), size="large")


def rakenna_sivuotsikko_html(otsikko: str) -> str:
    return f'<div class="ylapalkki-otsikko" role="heading" aria-level="1">{html_lib.escape(otsikko)}</div>'


def inject_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Serif+Display&family=Montserrat:wght@400;500;600;700&display=swap');

        :root {
            --bg-page: #F7F5F1;
            --bg-card: #FFFFFF;
            --bg-subtle: #F3F0EA;
            --border: #E6E1D8;
            --divider: #EEEAE2;
            --border-control: #D6D0C4;
            --text-primary: #1B1B1B;
            --text-body: #3B3A37;
            --text-secondary: #625F58;
            --accent: #1B1B1B;
            --accent-hover: #3B3A37;
            --accent-soft: #F0ECE4;
            --data: #26703A;
            --alv-taide: #26703A;
            --alv-lahja: #C9781F;
            --alv-muu: #8F8B83;
            --positive: #067647;
            --negative: #A8200D;
            --negative-soft: #FDECEA;
            --positive-soft: #E7F5EC;
            --warning-text: #6B3604;
            --warning-icon: #9A4F06;
            --warning-soft: #FFF6E8;
            --radius-card: 14px;
            --radius-control: 10px;
            --radius-pill: 999px;
            --font-otsikko: "DM Serif Display", Georgia, serif;
        }

        html, body, [data-testid="stApp"] {
            font-family: "Montserrat", system-ui, sans-serif;
            font-variant-numeric: tabular-nums;
        }

        [data-testid="stAppViewContainer"] { background: var(--bg-page); }
        /* Streamlitin oma (näkymätön) yläpalkki jää sivun yläreunan päälle:
           klikkaukset sen läpi etusivun vuosivalitsimeen ja "+ Lisää myynti" -painikkeeseen */
        [data-testid="stHeader"] { background: transparent; height: 0; pointer-events: none; }
        #MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {
            visibility: hidden;
            height: 0;
        }
        [data-testid="stExpandSidebarButton"] {
            visibility: visible !important;
            pointer-events: auto;
        }

        .block-container {
            padding-top: 0 !important;
            padding-bottom: 48px !important;
            max-width: 1120px;
        }

        /* Ylätunniste: otsikko suoraan sivun taustalla, alla ohut viiva.
           (Streamlitin sisäkkäinen scroll-kontti estää position:sticky:n
           toimimasta luotettavasti, joten tunniste ei jää kiinni vieritettäessä.) */
        .st-key-header {
            border-bottom: 1px solid var(--border);
            padding: 20px 8px;
            margin: 0 0 40px 0;
        }

        /* Varmuuskopion ilmoitus ennen ylätunnistetta (tyhjää säiliötä ei piirretä) */
        .st-key-varmuuskopio-ilmoitus { padding-top: 16px; }

        /* Etusivun yläpalkki: otsikko vasemmalla, vuosi + Lisää myynti oikealla;
           kapeammalla toiminnot rivittyvät otsikon alle. Muita sivuja matalampi,
           jotta vuosikortti ja jälleenmyyjien alku mahtuvat ensimmäiseen näkymään. */
        .st-key-header:has(.st-key-ylapalkki) { padding: 16px 8px; margin-bottom: 24px; }
        .st-key-ylapalkki { row-gap: 16px; }
        .st-key-ylapalkki > [data-testid="stLayoutWrapper"]:has(> .st-key-ylapalkki-otsikko) {
            flex: 1 1 280px;
            min-width: min(280px, 100%);
        }
        .st-key-ylapalkki-otsikko { gap: 4px; }
        .st-key-header [data-testid="stMarkdownContainer"] { margin-bottom: 0; }
        .ylapalkki-otsikko {
            font-family: var(--font-otsikko);
            font-size: 32px;
            font-weight: 400;
            line-height: 1.2;
            color: var(--text-primary);
        }
        .st-key-ylapalkki-toiminnot { flex-wrap: wrap; justify-content: flex-end; }

        /* Suodatinrivi (Myynnit-sivu) */
        .st-key-myynnit-suodattimet { margin: 0 8px 40px 8px; }
        .filter-label {
            font-size: 12px;
            color: var(--text-secondary);
            font-weight: 500;
            margin-bottom: 8px;
        }

        /* Hero (Tapahtumat- ja Jälleenmyyjät-sivut): ei korttia, typografialla */
        .hero-label {
            font-size: 15px;
            color: var(--text-secondary);
            font-weight: 500;
            margin-bottom: 4px;
        }
        .hero-value {
            font-size: 68px;
            font-weight: 600;
            color: var(--text-primary);
            letter-spacing: -0.02em;
            line-height: 1.1;
        }
        .hero-secondary { display: flex; flex-wrap: wrap; gap: 24px 48px; margin-top: 32px; }
        .hero-stat-value { font-size: 22px; font-weight: 600; color: var(--text-primary); }
        .hero-stat-value.positive { color: var(--positive); }
        .hero-stat-value.negative { color: var(--negative); }
        .hero-alv { font-size: 14px; color: var(--text-secondary); margin-top: 8px; }
        .hero-stat-label { font-size: 13px; color: var(--text-secondary); margin-top: 2px; }

        /* Sisältökortit: eivät lasia, reuna, ei varjoa, yksi pyöristysarvo.
           Korttien väli 20px = Streamlitin flex-gap 16px + margin-bottom 4px. */
        .st-key-vuosi-kortti, .st-key-kanava-kortti, .st-key-taulukko-kortti, .st-key-uusi-tapahtuma-kortti, .st-key-tapahtumalista-kortti, .st-key-tapahtuma-tuote-kortti, .st-key-tapahtuma-taulukko-kortti,
        .st-key-uusi-jalleenmyyja-kortti, .st-key-jalleenmyyjalista-kortti,
        .st-key-jalleenmyyja-tuote-kortti,
        .st-key-jalleenmyyja-taulukko-kortti, .st-key-alv-kanta-kortti,
        .st-key-jalleenmyyja-koonti-kortti, .st-key-jalleenmyyjat-kortti,
        .st-key-top-tuotteet-kortti, .st-key-etusivu-tapahtumat-kortti, .st-key-myynnit-kortti,
        .st-key-varmuuskopio-tila-kortti, .st-key-varmuuskopio-icloud-kortti,
        .st-key-varmuuskopio-palautus-kortti {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: var(--radius-card);
            padding: 24px;
            margin-bottom: 4px;
        }
        .kortti-otsikko {
            font-size: 16px;
            font-weight: 600;
            color: var(--text-primary);
            margin-bottom: 20px;
            letter-spacing: -0.01em;
        }
        /* Otsikko + pieni selite sen alla (8px-ruudukko: 2px otsikon alla, 16px selitteen alla) */
        .kortti-otsikko.selitteella { margin-bottom: 2px; }
        .kortti-selite {
            font-size: 13px;
            color: var(--text-secondary);
            font-weight: 400;
            margin-bottom: 16px;
        }

        /* Taulukko: ohuet rivierottimet, ei raidoitusta */
        .data-table { width: 100%; border-collapse: collapse; font-size: 14px; }
        .data-table th {
            text-align: left;
            font-weight: 500;
            font-size: 13px;
            color: var(--text-secondary);
            padding: 0 12px 10px 0;
            border-bottom: 1px solid var(--border);
        }
        .data-table td {
            padding: 12px 12px 12px 0;
            border-bottom: 1px solid var(--divider);
            color: var(--text-primary);
        }
        /* Streamlitin markdown-taulukon oletusruudukko (pysty- ja yläreunat) pois:
           vain vaakasuorat rivierottimet. */
        .data-table th, .data-table td {
            border-top: none;
            border-left: none;
            border-right: none;
        }
        .data-table tbody tr:last-child td { border-bottom: none; }
        .data-table .td-muted { color: var(--text-secondary); }
        .data-table .td-alv { white-space: nowrap; }
        .data-table .td-summa {
            text-align: right;
            white-space: nowrap;
            font-variant-numeric: tabular-nums;
            font-weight: 500;
        }
        .data-table .th-summa { text-align: right; }
        .data-table .td-positiivinen { color: var(--positive); }
        .data-table .td-negatiivinen { color: var(--negative); }
        .taulukko-kaari { overflow-x: auto; max-width: 100%; }

        /* Streamlitin Vega-Lite-kääre asettaa SVG:lle oman taustavärin teemasta
           riippumatta - ohitetaan se, jotta kaavio sulautuu valkoiseen korttiin. */
        [data-testid="stVegaLiteChart"] svg { background: transparent !important; }

        /* Etusivun kolmen kortin rivi (kanavat, tuotteet, tapahtumat): 20px väli,
           rivin kortit yhtä korkeita, kapealla näytöllä allekkain. */
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-top-tuotteet-kortti) {
            flex-wrap: wrap;
            column-gap: 20px !important;
            row-gap: 20px;
        }
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-top-tuotteet-kortti)
            > [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] {
            flex: 1 1 auto;
        }
        /* Rivitys sisältöalueen leveyden (ei ikkunan) mukaan: sarakkeella on
           vähimmäisleveys, ja kun rivi ei mahdu, sarakkeet rivittyvät ja venyvät
           (flex-grow). Sivupalkki kaventaa sisältöaluetta, joten media query ei riitä. */
        [data-testid="stColumn"]:has(> [data-testid="stVerticalBlock"] :is(.st-key-kanava-kortti, .st-key-top-tuotteet-kortti, .st-key-etusivu-tapahtumat-kortti)) {
            min-width: min(240px, 100%);
        }
        :is(.st-key-kanava-kortti, .st-key-top-tuotteet-kortti, .st-key-etusivu-tapahtumat-kortti) {
            height: 100%;
        }

        /* Vuosikortti: vuoden myynti ja muutos vasemmalla, kaavion selite oikealla */
        .vuosi-yhteenveto {
            display: flex;
            justify-content: space-between;
            align-items: flex-end;
            gap: 16px 24px;
        }
        .vuosi-yhteenveto > div:first-child { flex: none; max-width: 100%; }
        .vuosi-yhteenveto .kaavio-selite { justify-content: flex-end; }
        /* Streamlitin markdown-kääreen negatiivinen alamarginaali söisi kortin
           alareunan ja huomion alla olevan painikkeen välin */
        [data-testid="stMarkdownContainer"]:has(> :is(.tunnusluvut, .huomio, .kanavapalkit)) { margin-bottom: 0; }
        .hero-otsikko { font-size: 14px; color: var(--text-secondary); }
        .hero-summarivi {
            display: flex;
            align-items: baseline;
            flex-wrap: wrap;
            gap: 8px 16px;
            margin-top: 8px;
        }
        .hero-summa {
            white-space: nowrap;
            font-size: 48px;
            font-weight: 600;
            letter-spacing: -0.02em;
            line-height: 1;
            color: var(--text-primary);
        }
        .hero-summarivi .muutos-pilleri { font-size: 14px; padding: 4px 10px; }
        .hero-vertailu { font-size: 13px; color: var(--text-secondary); margin-top: 8px; }
        .kaavio-selite i {
            display: inline-block;
            width: 10px;
            height: 10px;
            border-radius: 3px;
            margin-right: 6px;
            vertical-align: -1px;
        }
        /* Edellisen vuoden viivamerkki (sama kuin kaaviossa) */
        .kaavio-selite i.viiva {
            width: 14px;
            height: 2px;
            border-radius: 0;
            background: var(--text-secondary);
            vertical-align: 4px;
        }

        /* Vuosikortin tunnusluvut: neljä vierekkäin, kapealla 2×2 */
        .tunnusluvut {
            display: grid;
            grid-template-columns: repeat(4, auto);
            gap: 16px;
            padding-top: 16px;
            border-top: 1px solid var(--divider);
        }
        .tunnusluku { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
        .tunnusluku-otsikko, .tunnusluku-selite { font-size: 13px; color: var(--text-secondary); }
        .tunnusluku-arvo { font-size: 20px; font-weight: 600; color: var(--text-primary); }

        /* Kortin (ei ikkunan) leveyden mukaan, koska sivupalkki kaventaa sisältöaluetta */
        .st-key-vuosi-kortti { container-type: inline-size; }
        @container (max-width: 699.98px) {
            .vuosi-yhteenveto { flex-wrap: wrap; }
            .vuosi-yhteenveto .kaavio-selite { justify-content: flex-start; }
            .tunnusluvut { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }

        .kaavio-selite {
            display: flex;
            flex-wrap: wrap;
            gap: 8px 16px;
            font-size: 13px;
            color: var(--text-body);
        }
        /* Korttien otsikkorivit: otsikko + selite vasemmalla, toiminto oikealla */
        :is(.st-key-top-otsikkorivi, .st-key-tapahtumat-otsikkorivi, .st-key-alv-otsikkorivi, .st-key-jm-otsikkorivi) {
            margin-bottom: 8px;
            row-gap: 8px;
        }
        :is(.st-key-top-otsikkorivi, .st-key-tapahtumat-otsikkorivi, .st-key-alv-otsikkorivi, .st-key-jm-otsikkorivi) :is(.kortti-otsikko, .kortti-selite) {
            margin-bottom: 0;
        }
        /* Streamlitin markdown-kääreen negatiivinen alamarginaali pois, ettei
           rivittynyt toiminto nouse otsikon päälle */
        :is(.st-key-top-otsikkorivi, .st-key-tapahtumat-otsikkorivi, .st-key-alv-otsikkorivi, .st-key-jm-otsikkorivi) [data-testid="stMarkdownContainer"] {
            margin-bottom: 0;
        }
        /* Kapeat kortit: otsikko ja toiminto aina samalla rivillä. Negatiivinen marginaali
           pitää otsikon samalla korkeudella kuin kortissa, jossa toimintoa ei ole. */
        :is(.st-key-top-otsikkorivi, .st-key-tapahtumat-otsikkorivi) {
            flex-wrap: nowrap;
            column-gap: 8px;
            margin: -6px 0 2px 0;
        }
        /* Linkin teksti (ei sen sisäreuna) tasautuu kortin oikeaan reunaan */
        :is(.st-key-tapahtumat-otsikkorivi, .st-key-jm-linkit) > :last-child a[data-testid="stPageLink-NavLink"] {
            padding-right: 0;
        }
        .kortti-tyhja { font-size: 14px; color: var(--text-secondary); padding: 8px 0; }

        /* Myynti kanavittain: nimi + summa ja aksenttipalkki */
        .kanavapalkit { display: flex; flex-direction: column; gap: 16px; }
        .kanavapalkki-teksti {
            display: flex;
            justify-content: space-between;
            gap: 8px;
            font-size: 13px;
            color: var(--text-primary);
        }
        .kanavapalkki-teksti span:first-child { min-width: 0; overflow-wrap: anywhere; }
        .kanavapalkki-teksti span:last-child { font-weight: 600; white-space: nowrap; }
        .kanavapalkki-tausta {
            height: 8px;
            border-radius: var(--radius-pill);
            background: var(--divider);
            margin-top: 6px;
        }
        .kanavapalkki-tausta span {
            display: block;
            height: 100%;
            border-radius: var(--radius-pill);
            background: var(--data);
        }

        /* Myydyimmät tuotteet ja tapahtumat: listat rivierottimilla */
        .top-lista, .tapahtumalista { list-style: none; margin: 0; padding: 0; }
        .top-lista li, .tapahtumalista li {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 10px 0;
            margin: 0;
            border-bottom: 1px solid var(--divider);
            font-size: 13px;
        }
        .top-lista li:last-child, .tapahtumalista li:last-child { border-bottom: none; }
        .top-numero {
            width: 20px;
            height: 20px;
            flex: none;
            border-radius: 6px;
            background: var(--bg-subtle);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 12px;
            font-weight: 600;
            color: var(--text-body);
        }
        .top-nimi { flex: 1 1 auto; min-width: 0; line-height: 1.3; color: var(--text-primary); overflow-wrap: anywhere; }
        .top-arvo { font-weight: 600; white-space: nowrap; color: var(--text-primary); }
        .tapahtumalista li { flex-direction: column; align-items: stretch; gap: 2px; }
        .tapahtumalista li > div { display: flex; justify-content: space-between; gap: 0 8px; }
        .tapahtuma-nimi { font-weight: 600; color: var(--text-primary); min-width: 0; overflow-wrap: anywhere; }
        .tapahtuma-summa { font-weight: 600; white-space: nowrap; color: var(--text-primary); }
        .tapahtuma-selite { flex-wrap: wrap; font-size: 13px; color: var(--text-secondary); }
        .tapahtuma-tila { margin-left: auto; white-space: nowrap; }
        .tapahtuma-tila.positive { color: var(--positive); }
        .tapahtuma-tila.negative { color: var(--negative); }

        /* Pitkä selite rivittyy, jotta linkit pysyvät otsikon oikealla puolella */
        .st-key-jm-otsikkorivi > :first-child { flex: 1 1 260px !important; min-width: 0; }
        /* Etusivun jälleenmyyjät: nimi, palkki, summa ja muutos rivillä. Subgrid
           pitää sarakkeet (ja siten palkit) samanlevyisinä kaikilla riveillä;
           container-sääntö kaventaa kortin leveyden, ei ikkunan mukaan. */
        .jm-vuosi { container-type: inline-size; }
        .jm-vuosi ul {
            list-style: none;
            margin: 0;
            padding: 0;
            display: grid;
            grid-template-columns: minmax(0, 1.3fr) minmax(0, 1.6fr) auto minmax(96px, auto);
            column-gap: 16px;
        }
        .jm-vuosi li {
            grid-column: 1 / -1;
            display: grid;
            grid-template-columns: minmax(0, 1.3fr) minmax(0, 1.6fr) auto minmax(96px, auto);
            grid-template-columns: subgrid;
            column-gap: 16px;
            align-items: center;
            padding: 10px 0;
            margin: 0;
            border-bottom: 1px solid var(--divider);
            font-size: 14px;
        }
        .jm-vuosi li:last-child { border-bottom: none; }
        .jm-vuosi-tiedot, .jm-vuosi-palkki, .jm-vuosi-summa {
            display: flex;
            flex-direction: column;
            gap: 2px;
            min-width: 0;
        }
        .jm-vuosi-nimi { font-weight: 600; color: var(--text-primary); overflow-wrap: anywhere; }
        .jm-vuosi-selite { font-size: 13px; font-weight: 400; color: var(--text-secondary); }
        .jm-vuosi-palkki { gap: 6px; }
        .jm-vuosi-tausta {
            height: 8px;
            border-radius: var(--radius-pill);
            background: var(--divider);
        }
        .jm-vuosi-tausta span {
            display: block;
            height: 100%;
            border-radius: var(--radius-pill);
            background: var(--data);
        }
        .jm-vuosi-summa {
            align-items: flex-end;
            font-weight: 600;
            white-space: nowrap;
            color: var(--text-primary);
        }
        .jm-vuosi-muutos {
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 2px;
            white-space: nowrap;
        }
        @container (max-width: 559.98px) {
            .jm-vuosi ul { grid-template-columns: minmax(0, 1fr) auto; }
            .jm-vuosi li { row-gap: 8px; }
            .jm-vuosi-palkki, .jm-vuosi-muutos { grid-column: 1 / -1; }
            .jm-vuosi-palkki { order: 1; }
            .jm-vuosi-muutos { order: 2; flex-direction: row; align-items: center; gap: 8px; }
            .jm-vuosi-muutos:empty { display: none; }
        }

        /* ALV-erittelytaulukko */
        .alv-erittely { font-size: 13px; }
        .alv-erittely td, .alv-erittely th { white-space: nowrap; }
        .alv-erittely th { white-space: normal; font-size: 13px; }
        .alv-erittely .tr-yhteensa td {
            font-weight: 600;
            border-top: 1px solid var(--border-control);
        }
        .alv-piste {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            margin-right: 8px;
        }

        /* Jälleenmyyjät-sivun jaksovalinta, kortit ja valinta */
        .st-key-jm-jakso { margin: 0 8px 16px 8px; }
        .st-key-jalleenmyyjakortit { margin: 0 0 40px 0; }
        .st-key-jalleenmyyja-valinta { margin: 0 8px 32px 8px; max-width: 400px; }

        /* Jälleenmyyjäkortit: litteät (reunaviiva, ei varjoa) */
        .jm-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
            gap: 16px;
        }
        .jm-kortti {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: var(--radius-card);
            padding: 20px 20px 16px 20px;
            min-width: 0;
            display: flex;
            flex-direction: column;
        }
        .jm-nimi {
            font-size: 15px;
            font-weight: 600;
            color: var(--text-primary);
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .jm-sijainti {
            font-size: 13px;
            color: var(--text-secondary);
            min-height: 18px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .jm-summa {
            font-size: 28px;
            font-weight: 600;
            color: var(--text-primary);
            letter-spacing: -0.01em;
            margin-top: 16px;
            font-variant-numeric: tabular-nums;
        }
        .jm-delta { font-size: 13px; font-weight: 500; margin-top: 2px; }
        .jm-delta.positive { color: var(--positive); }
        .jm-delta.negative { color: var(--negative); }
        .jm-delta.muted { color: var(--text-secondary); font-weight: 400; }
        .jm-kpl {
            display: flex;
            gap: 16px;
            font-size: 13px;
            color: var(--text-secondary);
            margin-top: 8px;
        }
        .jm-provisio span { white-space: nowrap; }
        .jm-provisio { font-size: 13px; color: var(--text-primary); margin-top: 4px; }
        .jm-alv-palkki {
            display: flex;
            height: 6px;
            border-radius: 3px;
            overflow: hidden;
            background: var(--divider);
            margin-top: 16px;
        }
        .jm-alv-rivit { margin-top: 8px; }
        .jm-alv-rivi {
            display: flex;
            justify-content: space-between;
            gap: 8px;
            font-size: 12px;
            color: var(--text-secondary);
            line-height: 20px;
            font-variant-numeric: tabular-nums;
        }
        .jm-alv-nimi i {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            margin-right: 6px;
            vertical-align: 0;
        }
        .jm-sparkline {
            display: flex;
            align-items: flex-end;
            gap: 8px;
            margin-top: 16px;
        }
        .jm-sparkline span { font-size: 11px; color: var(--text-secondary); }
        .jm-tilitys {
            font-size: 12px;
            color: var(--text-secondary);
            margin-top: 12px;
            padding-top: 12px;
            border-top: 1px solid var(--border);
        }

        /* ---- Widgetit (vaihe 2) ------------------------------------------------
           Streamlit 1.64:n DOM tarkistettu Playwrightilla. Painikkeet kohdistetaan
           kääreen kautta, ei [data-testid^="stBaseButton-"] -valitsimella (se osuisi
           myös ylätunnisteen, työkalurivin ja ikonipainikkeisiin). Popoverin runko
           on portaalissa (#stFloatingOverlayPortal), joten syötesäännöissä ei ole
           esivalitsinta. */

        /* Toissijainen painike + popoverien laukaisimet */
        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"], [data-testid="stDownloadButton"])
            button:is([data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"]),
        [data-testid="stPopover"] [data-testid="stPopoverButton"] {
            background: var(--bg-card);
            border: 1px solid var(--border-control);
            color: var(--text-primary);
            font-weight: 500;
            border-radius: var(--radius-pill);
            min-height: 44px;
            padding: 0 20px;
        }
        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"], [data-testid="stDownloadButton"])
            button:is([data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"]):hover:not(:disabled),
        [data-testid="stPopover"] [data-testid="stPopoverButton"]:hover:not(:disabled) {
            border-color: var(--accent);
            color: var(--accent);
        }

        /* Pääpainike + "+ Lisää myynti" -popoverin laukaisin (toissijaisen jälkeen) */
        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"], [data-testid="stDownloadButton"])
            button:is([data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"]),
        .st-key-lisaa-myynti-popover [data-testid="stPopoverButton"] {
            background: var(--accent);
            border: 1px solid var(--accent);
            color: var(--bg-card);
            font-weight: 600;
            border-radius: var(--radius-pill);
            min-height: 44px;
            padding: 0 20px;
        }
        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"], [data-testid="stDownloadButton"])
            button:is([data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"]):hover:not(:disabled),
        .st-key-lisaa-myynti-popover [data-testid="stPopoverButton"]:hover:not(:disabled) {
            background: var(--accent-hover);
            border-color: var(--accent-hover);
            color: var(--bg-card);
        }

        /* Yhteiset: teksti perii painikkeelta, fokusrengas, disabled */
        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"], [data-testid="stDownloadButton"], [data-testid="stPopover"])
            button :is(p, span:not([data-testid="stIconMaterial"])) {
            color: inherit;
            font-weight: inherit;
        }
        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"], [data-testid="stDownloadButton"], [data-testid="stPopover"])
            button:focus-visible {
            outline: 2px solid var(--accent);
            outline-offset: 2px;
            box-shadow: none;
        }
        /* :disabled:hover/:active mukana, koska natiivi .x:disabled:hover (0,3,0) voittaisi */
        :is([data-testid="stButton"], [data-testid="stFormSubmitButton"], [data-testid="stDownloadButton"], [data-testid="stPopover"])
            button:disabled:is(*, :hover, :active, :focus-visible) {
            background: var(--bg-subtle);
            color: var(--text-secondary);
            border-color: var(--border);
            cursor: not-allowed;
        }

        /* Suodatinsirut (st.pills) */
        [data-testid="stButtonGroup"] button[data-variant="pills"] {
            min-height: 36px;
            padding: 0 14px;
            border-radius: var(--radius-pill);
            background: var(--bg-card);
            border: 1px solid var(--border-control);
            color: var(--text-body);
            font-size: 14px;
            font-weight: 500;
        }
        /* Natiivi hover/fokus käyttää react-arian [data-hovered]/[data-focus-visible]
           -attribuutteja (0,3,0 / 0,4,0), joten tilat kirjoitetaan auki. */
        [data-testid="stButtonGroup"] button[data-variant="pills"]:not([data-selected]):is([data-hovered], [data-focus-visible], :hover) {
            background: var(--bg-card);
            color: var(--text-body);
        }
        [data-testid="stButtonGroup"] button[data-variant="pills"]:not([data-selected]):is([data-hovered], :hover) {
            border-color: var(--text-secondary);
        }
        [data-testid="stButtonGroup"] button[data-variant="pills"][data-selected],
        [data-testid="stButtonGroup"] button[data-variant="pills"][data-selected]:is([data-hovered], [data-focus-visible], :hover) {
            background: var(--accent);
            border-color: var(--accent);
            color: var(--bg-card);
            font-weight: 600;
        }

        /* Segmentoitu valitsin (st.segmented_control): ryhmä on yksi kehys */
        [data-testid="stButtonGroup"] div:has(> button[data-variant="segmented_control"]) {
            display: inline-flex;
            gap: 2px;
            padding: 3px;
            background: var(--bg-card);
            border: 1px solid var(--border-control);
            border-radius: var(--radius-control);
        }
        [data-testid="stButtonGroup"] button[data-variant="segmented_control"] {
            border: none;
            margin: 0;
            border-radius: calc(var(--radius-control) - 3px);
            min-height: 36px;
            background: transparent;
            color: var(--text-body);
            font-weight: 500;
        }
        [data-testid="stButtonGroup"] button[data-variant="segmented_control"]:not([data-selected]):is([data-hovered], [data-focus-visible], :hover) {
            background: var(--bg-subtle);
            color: var(--text-body);
        }
        [data-testid="stButtonGroup"] button[data-variant="segmented_control"][data-selected],
        [data-testid="stButtonGroup"] button[data-variant="segmented_control"][data-selected]:is([data-hovered], [data-focus-visible], :hover) {
            background: var(--accent);
            color: var(--bg-card);
            font-weight: 600;
        }

        /* Sirut ja segmentit: lapset perivät, fokusrengas (react-aria: data-focus-visible) */
        [data-testid="stButtonGroup"] button:is([data-variant="pills"], [data-variant="segmented_control"]) * {
            color: inherit;
            font-weight: inherit;
        }
        [data-testid="stButtonGroup"] button:is([data-variant="pills"], [data-variant="segmented_control"]):is(:focus-visible, [data-focus-visible]) {
            outline: 2px solid var(--accent);
            outline-offset: 2px;
            box-shadow: none;
        }

        /* Syötteet kaikkialla (myös lomakkeet ja popoverit) */
        [data-testid="stTextInputRootElement"],
        [data-testid="stNumberInputContainer"],
        [data-testid="stDateInputField"],
        [data-testid="stSelectbox"] [role="group"] {
            border: 1px solid var(--border-control);
            border-radius: var(--radius-control);
            background: var(--bg-card);
        }
        [data-testid="stTextInputRootElement"] :is(input, button),
        [data-testid="stNumberInputContainer"] :is(input, button),
        [data-testid="stSelectbox"] [role="group"] :is(input, button) {
            background: transparent;
        }
        [data-testid="stTextInputRootElement"]:focus-within,
        [data-testid="stNumberInputContainer"]:focus-within,
        [data-testid="stDateInputField"]:focus-within,
        [data-testid="stSelectbox"] [role="group"]:focus-within {
            border-color: var(--accent);
            box-shadow: 0 0 0 1px var(--accent);
        }
        [data-testid="stDateInputField"][data-has-error] { border-color: var(--negative); }
        [data-testid="stDateInputField"][data-has-error]:focus-within { box-shadow: 0 0 0 1px var(--negative); }

        /* Tiedoston valinta (st.file_uploader): Streamlitin englanninkieliset tekstit
           suomeksi. Kun tiedosto on valittu, ohjetta ei ole DOMissa, joten :has rajaa
           säännön valintapainikkeeseen eikä se osu tiedoston poistopainikkeeseen. */
        [data-testid="stFileUploaderDropzoneInstructions"] { display: none; }
        [data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"])
            button [data-testid="stMarkdownContainer"] { display: none; }
        [data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"])
            button::after { content: "Valitse tiedosto"; margin-left: 8px; font-size: 14px; }

        /* Logo (st.logo): sivupalkin yläreunassa, ja kun palkki on
           kiinni, sivun yläreunassa avausnapin vieressä */
        [data-testid="stSidebarHeader"] { height: auto; padding-top: 20px; padding-bottom: 20px; }
        img[data-testid="stSidebarLogo"] { height: 48px; max-width: none; margin: 0; }
        img[data-testid="stHeaderLogo"] { visibility: visible; height: 36px; max-width: none; margin: 0; }
        /* Sivupalkki kiinni: yläpalkki on peittävä, ettei sisältö vieri logon alta
           näkyviin, ja sivun otsikko alkaa sen alapuolelta */
        [data-testid="stHeader"]:has(img[data-testid="stHeaderLogo"]) {
            height: 56px;
            min-height: 56px;
            background: var(--bg-page);
        }
        [data-testid="stApp"]:has(img[data-testid="stHeaderLogo"]) .st-key-header,
        [data-testid="stApp"]:has(img[data-testid="stHeaderLogo"]) .st-key-header:has(.st-key-ylapalkki) { padding-top: 56px; }
        /* Sivupalkin navigaatio (st.navigation) */
        [data-testid="stSidebar"] {
            background: var(--bg-card);
            border-right: 1px solid var(--border);
        }
        a[data-testid="stSidebarNavLink"] {
            min-height: 44px;
            display: flex;
            align-items: center;
            padding: 0 12px;
            border-radius: var(--radius-control);
            color: var(--text-body);
            font-size: 14px;
            font-weight: 500;
        }
        a[data-testid="stSidebarNavLink"] * { color: inherit; }
        a[data-testid="stSidebarNavLink"] :is(p, span[label]) {
            font-size: inherit;
            font-weight: inherit;
        }
        a[data-testid="stSidebarNavLink"]:is(:hover, :focus-visible) {
            background: var(--bg-subtle);
            font-weight: 500;
        }
        a[data-testid="stSidebarNavLink"][aria-current="page"] {
            background: var(--accent-soft);
            color: var(--accent-hover);
            font-weight: 600;
        }
        a[data-testid="stSidebarNavLink"]:focus-visible {
            outline: 2px solid var(--accent);
            outline-offset: 2px;
        }

        /* st.page_link */
        a[data-testid="stPageLink-NavLink"] {
            min-height: 44px;
            display: flex;
            align-items: center;
            border-radius: var(--radius-control);
            color: var(--accent);
            font-weight: 500;
        }
        a[data-testid="stPageLink-NavLink"] * { color: inherit; font-weight: inherit; }
        a[data-testid="stPageLink-NavLink"]:is(:hover, :focus-visible) { background: var(--accent-soft); }
        a[data-testid="stPageLink-NavLink"]:focus-visible {
            outline: 2px solid var(--accent);
            outline-offset: 2px;
        }

        /* Painike, joka näyttää samalta kuin sen vieressä oleva st.page_link */
        .st-key-jm-linkit button[data-testid="stBaseButton-tertiary"] {
            min-height: 44px;
            padding: 4px 8px;
            border-radius: var(--radius-control);
            color: var(--accent);
            font-weight: 500;
        }
        .st-key-jm-linkit button[data-testid="stBaseButton-tertiary"] * { color: inherit; font-weight: inherit; }
        .st-key-jm-linkit button[data-testid="stBaseButton-tertiary"]:is(:hover, :focus-visible) { background: var(--accent-soft); }

        /* Jälleenmyyjät-sivun avattava "Kirjaa tilitys" -osio korttina */
        .st-key-tilitys_osio { margin-bottom: 8px; }
        .st-key-tilitys_osio details {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: var(--radius-card);
        }
        .st-key-tilitys_osio summary {
            min-height: 44px;
            background: transparent;
            color: var(--text-primary);
        }
        .st-key-tilitys_osio summary p { font-weight: 600; }

        /* Muutospilleri (muutos_pilleri_html) */
        .muutos-pilleri {
            display: inline-flex;
            align-items: center;
            gap: 4px;
            padding: 2px 8px;
            border-radius: var(--radius-pill);
            font-size: 13px;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
        }
        .muutos-pilleri .muutos-nuoli { width: 12px; height: 12px; flex: none; }
        .muutos-pilleri.positive { background: var(--positive-soft); color: var(--positive); }
        .muutos-pilleri.negative { background: var(--negative-soft); color: var(--negative); }
        .muutos-pilleri.neutral { background: var(--bg-subtle); color: var(--text-secondary); }

        /* Huomiolaatikko (huomio_html): varoitus ja neutraali info */
        .huomio {
            display: flex;
            gap: 12px;
            padding: 12px 16px;
            border-radius: var(--radius-control);
            font-size: 14px;
            line-height: 1.4;
        }
        .huomio .huomio-ikoni { width: 16px; height: 16px; flex: none; margin-top: 1px; }
        .huomio-teksti { min-width: 0; overflow-wrap: anywhere; hyphens: auto; }
        .huomio-varoitus { background: var(--warning-soft); color: var(--warning-text); }
        .huomio-varoitus .huomio-ikoni { color: var(--warning-icon); }
        .huomio-info { background: var(--bg-subtle); color: var(--text-body); }
        .huomio-info .huomio-ikoni { color: var(--text-secondary); }
        .huomio-linkki { font-weight: 600; text-decoration: underline; }
        .huomio-varoitus .huomio-linkki { color: var(--warning-text); }
        .huomio-info .huomio-linkki { color: var(--accent); }
        .huomio-linkki:focus-visible {
            outline: 2px solid var(--accent);
            outline-offset: 2px;
            border-radius: 2px;
        }

        .tyhja-tila {
            padding: 64px 8px;
            text-align: center;
            color: var(--text-secondary);
            font-size: 15px;
        }

        /* Sivupalkin avaus-/sulkunappi: kosketusalue vähintään 44px
           (kapealla näytöllä ainoa tie navigaatioon). */
        [data-testid="stExpandSidebarButton"],
        [data-testid="stSidebarCollapseButton"] button {
            min-width: 44px;
            min-height: 44px;
        }

        /* Kapea näyttö (< 860px) */
        @media (max-width: 859.98px) {
            /* Avausnappi kelluu vasemmassa yläkulmassa: tunnisteen sisältö sen alle */
            .st-key-varmuuskopio-ilmoitus { padding-top: 56px; }
            .st-key-header { padding-top: 56px; margin-bottom: 32px; }
            .st-key-header:has(.st-key-ylapalkki) { padding-top: 56px; }
            .st-key-ylapalkki-toiminnot { justify-content: flex-start; }

            .hero-value { font-size: 44px; }
            .hero-summa { font-size: 40px; }
            .vuosi-yhteenveto { flex-wrap: wrap; }
            .vuosi-yhteenveto .kaavio-selite { justify-content: flex-start; }
            .tunnusluvut { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            /* Neljä tunnuslukua 2×2-ruudukkoon */
            .hero-secondary {
                display: grid;
                grid-template-columns: repeat(2, minmax(0, 1fr));
                gap: 20px 24px;
            }
            .hero-stat-value { font-size: 20px; text-wrap: balance; }

            /* Korttirivit allekkain */
            [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-top-tuotteet-kortti) {
                flex-wrap: wrap;
            }
            [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-top-tuotteet-kortti) > [data-testid="stColumn"] {
                min-width: 100%;
            }
            .jm-grid { grid-template-columns: minmax(0, 1fr); }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
