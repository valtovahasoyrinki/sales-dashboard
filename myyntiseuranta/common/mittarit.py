"""Myyntimittarit ja niiden aikajaksot (ei Streamlit-riippuvuutta, jotta testattavissa).

Kaikki "tänään"-riippuvaiset funktiot ottavat päivän parametrina (tanaan), jotta
kuukausi- ja vuodenvaihteet voidaan testata. Summat lasketaan Decimalilla
senttitarkasti, joten osasummat (esim. ALV-kannoittain) täsmäävät kokonaissummaan.

Muotoiluapurit ja kalenterinimet ovat täällä (eivätkä common/ui.py:ssä), koska
jaksojen nimet tarvitsevat niitä; ui.py vie ne edelleen sivuille.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from common.alv import ALV_LYHYTNIMET, alv_osuus, normalisoi_alv_kanta

PVM_MIN = date(2000, 1, 1)
PVM_MAX = date(2100, 1, 1)

KUUKAUSI_NIMET = [
    "tammikuu", "helmikuu", "maaliskuu", "huhtikuu", "toukokuu", "kesäkuu",
    "heinäkuu", "elokuu", "syyskuu", "lokakuu", "marraskuu", "joulukuu",
]
KUUKAUSI_LYHENTEET = [
    "tammi", "helmi", "maalis", "huhti", "touko", "kesä",
    "heinä", "elo", "syys", "loka", "marras", "joulu",
]
TUOTE_PUUTTUU = "(Tuotetta ei määritetty)"


# --- Muotoiluapurit (suomalainen pvm/valuutta/prosentti-esitys) -----------------


def muotoile_eur(luku: float) -> str:
    merkkijono = f"{luku:,.2f}"
    merkkijono = merkkijono.replace(",", " ").replace(".", ",")
    return f"{merkkijono} €"


def noin_eur(summa: float) -> str:
    """Pyöristetty euromäärä ilman senttejä: "5 147 €"."""
    return f"{_luku(round(float(summa)))} €"


def _luku(maara: int) -> str:
    return f"{maara:,}".replace(",", " ")


def muotoile_tulos(tulos: float) -> str:
    """Tulos etumerkillä: +250,00 € / −40,00 €."""
    return ("+" if tulos >= 0 else "−") + muotoile_eur(abs(tulos))


def muotoile_prosentti(muutos: float) -> str:
    merkki = "+" if muutos >= 0 else "−"
    return f"{merkki}{abs(muutos):.1f}".replace(".", ",") + " %"


def muotoile_pvm(pvm_iso: str) -> str:
    """"VVVV-KK-PP" (myös "VVVV-KK-PP HH:MM:SS") -> "P.K.VVVV". Ei koskaan nosta
    poikkeusta: tunnistamaton arvo palautetaan sellaisenaan tavallisena
    merkkijonona (HTML-kutsujat escapettavat tuloksen itse)."""
    try:
        d = date.fromisoformat(str(pvm_iso)[:10])
    except (TypeError, ValueError):
        return str(pvm_iso)
    return f"{d.day}.{d.month}.{d.year}"


def muotoile_muutos(muutos: float) -> str:
    """Muutosprosentti; yli ±999 % näytetään "yli +999 %" / "yli −999 %",
    ettei ohut vertailupohja tuota harhaanjohtavia lukuja (esim. +15484 %)."""
    if muutos > 999:
        return "yli +999 %"
    if muutos < -999:
        return "yli −999 %"
    return muotoile_prosentti(muutos)


def muotoile_kuukausi(vuosi_kuukausi: tuple[int, int]) -> str:
    """(2026, 8) -> "elokuu 2026"."""
    vuosi, kuukausi = vuosi_kuukausi
    return f"{KUUKAUSI_NIMET[kuukausi - 1]} {vuosi}"


# --- Yleiset apurit ---------------------------------------------------------------


def jasenna_pvm(arvo: object) -> date | None:
    """Rivin pvm -> date (vain 10 ensimmäistä merkkiä), tunnistamaton -> None."""
    try:
        return date.fromisoformat(str(arvo)[:10])
    except (TypeError, ValueError):
        return None


def _eur(arvo: object) -> Decimal:
    """Summa Decimaliksi senttitarkkaan yhteenlaskuun (None/NaN -> 0)."""
    if arvo is None:
        return Decimal(0)
    try:
        luku = Decimal(str(arvo))
    except ArithmeticError:
        return Decimal(0)
    return luku if luku.is_finite() else Decimal(0)


def _kpl(arvo: object) -> int:
    try:
        return int(arvo)
    except (TypeError, ValueError):
        return 1


def kuukausi_lisaa(d: date, n: int) -> date:
    """d:n kuukauden ensimmäinen päivä siirrettynä n kuukautta (n voi olla < 0)."""
    indeksi = d.year * 12 + (d.month - 1) + n
    return date(indeksi // 12, indeksi % 12 + 1, 1)


def kuukauden_viimeinen(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def muutos_prosentti(nykyinen: float, vertailu: float | None) -> float | None:
    """Muutos prosentteina; None, jos vertailupohjaa ei ole (None tai ≤ 0)."""
    if vertailu is None or vertailu <= 0:
        return None
    return (nykyinen - vertailu) / vertailu * 100


def vertailu_kattava(ensimmainen: date | None, v_alku: date) -> bool:
    """Onko dataa koko vertailujaksolta: True vain, jos aikaisin myyntipäivä
    tunnetaan ja se on viimeistään vertailujakson alussa."""
    return ensimmainen is not None and ensimmainen <= v_alku


# --- Jälleenmyyjäkortit: kuukausiin perustuvat jaksot -----------------------------

JAKSO_VALINNAT = ["Edellinen kuukausi", "3 kk", "12 kk", "Tämä vuosi", "Kaikki"]
JAKSO_OLETUS = "12 kk"


def jakso_kuukausina(
    valinta: str, tanaan: date
) -> tuple[date, date, date | None, date | None]:
    """Palauttaa (alku, loppu, vertailu_alku, vertailu_loppu).

    - "Edellinen kuukausi": viimeisin kokonainen kuukausi vs. sitä edeltävä
    - "3 kk" / "12 kk": N kokonaista kuukautta viime kuun loppuun asti vs. N
      kuukautta ennen sitä
    - "Tämä vuosi": 1.1. – kuluvan kuun viimeinen päivä vs. sama jakso viime vuonna
    - "Kaikki": PVM_MIN – kuluvan kuun viimeinen päivä, ei vertailua
    Tuntematon valinta käsitellään oletuksena (JAKSO_OLETUS)."""
    tama_kuu = kuukausi_lisaa(tanaan, 0)
    if valinta == "Edellinen kuukausi":
        kuukausia = 1
    elif valinta == "3 kk":
        kuukausia = 3
    elif valinta == "Tämä vuosi":
        loppu = kuukauden_viimeinen(tanaan)
        v_loppu = kuukauden_viimeinen(date(tanaan.year - 1, tanaan.month, 1))
        return date(tanaan.year, 1, 1), loppu, date(tanaan.year - 1, 1, 1), v_loppu
    elif valinta == "Kaikki":
        return PVM_MIN, kuukauden_viimeinen(tanaan), None, None
    else:
        kuukausia = 12

    alku = kuukausi_lisaa(tama_kuu, -kuukausia)
    loppu = tama_kuu - timedelta(days=1)
    v_alku = kuukausi_lisaa(tama_kuu, -2 * kuukausia)
    v_loppu = alku - timedelta(days=1)
    return alku, loppu, v_alku, v_loppu


def kuukausisummat(rivit: list[dict], loppukuukausi: date, n: int = 12) -> list[float]:
    """n kuukauden myyntisummat kronologisesti, viimeisenä loppukuukausi.
    Kuukaudet ilman myyntiä ovat 0. Tunnistamattoman pvm:n rivit ohitetaan."""
    kuukaudet = [kuukausi_lisaa(loppukuukausi, -i) for i in range(n - 1, -1, -1)]
    summat: dict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for rivi in rivit:
        d = jasenna_pvm(rivi.get("pvm"))
        if d is not None:
            summat[(d.year, d.month)] += _eur(rivi.get("summa"))
    return [float(summat.get((k.year, k.month), Decimal(0))) for k in kuukaudet]


def alv_jakauma(rivit: list[dict]) -> dict[str | None, float]:
    """{"taide": €, "lahjatavara": €, None: €} – tunnistamaton kanta -> None."""
    summat: dict[str | None, Decimal] = {"taide": Decimal(0), "lahjatavara": Decimal(0), None: Decimal(0)}
    for rivi in rivit:
        summat[normalisoi_alv_kanta(rivi.get("alv_kanta"))] += _eur(rivi.get("summa"))
    return {kanta: float(summa) for kanta, summa in summat.items()}


def jalleenmyyja_kortti(
    jm: dict,
    rivit_jm: list[dict],
    alku: date,
    loppu: date,
    v_alku: date | None,
    v_loppu: date | None,
) -> dict:
    """Yhden jälleenmyyjän kortin luvut valitulta jaksolta (ks. JAKSO_VALINNAT).

    rivit_jm = jälleenmyyjän KAIKKI myyntirivit; jakso rajataan tässä.
    Rivit, joiden pvm:ää ei tunnisteta, eivät osu mihinkään jaksoon."""
    jakson_rivit: list[dict] = []
    vertailu = Decimal(0)
    kuukaudet: set[tuple[int, int]] = set()
    for rivi in rivit_jm:
        d = jasenna_pvm(rivi.get("pvm"))
        if d is None:
            continue
        kuukaudet.add((d.year, d.month))
        if alku <= d <= loppu:
            jakson_rivit.append(rivi)
        elif v_alku is not None and v_loppu is not None and v_alku <= d <= v_loppu:
            vertailu += _eur(rivi.get("summa"))

    summa = float(sum((_eur(r.get("summa")) for r in jakson_rivit), Decimal(0)))
    kpl = sum(_kpl(r.get("maara")) for r in jakson_rivit)
    vertailu_summa = float(vertailu) if v_alku is not None else None
    # Muutos vain, jos jälleenmyyjän ensimmäinen tilitys on viimeistään
    # vertailujakson ensimmäiseltä kuukaudelta (muuten pohja olisi vajaa)
    ensimmainen_kk = date(*min(kuukaudet), 1) if kuukaudet else None
    vertailu_ok = v_alku is not None and vertailu_kattava(ensimmainen_kk, v_alku)

    provisio = jm.get("provisio_pct")
    return {
        "id": jm.get("id"),
        "provisio_pct": provisio,
        # Oletus: tilityksen summa on myyntihinta, josta jälleenmyyjä pidättää provision
        "sinulle_arvio": summa * (1 - provisio / 100) if provisio is not None else None,
        "nimi": jm.get("nimi") or "",
        "sijainti": jm.get("sijainti"),
        "summa": summa,
        "rivit": len(jakson_rivit),
        "kpl": kpl,
        "eur_per_kpl": summa / kpl if kpl else None,
        "vertailu_summa": vertailu_summa,
        "muutos_pct": muutos_prosentti(summa, vertailu_summa) if vertailu_ok else None,
        "alv": alv_jakauma(jakson_rivit),
        "sparkline": kuukausisummat(rivit_jm, loppu, 12),
        "viimeisin_kk": max(kuukaudet) if kuukaudet else None,
    }


def jalleenmyyjakortit(
    jalleenmyyjat: list[dict],
    rivit: list[dict],
    alku: date,
    loppu: date,
    v_alku: date | None,
    v_loppu: date | None,
) -> list[dict]:
    """Kortit kaikille jälleenmyyjille, järjestys: jakson summa laskevasti, sitten
    nimi. rivit = jälleenmyyntikanavan rivit (haettu kerran); rivit ilman
    jälleenmyyjää (jalleenmyyja_id NULL) jätetään huomiotta."""
    ryhmat: dict[int, list[dict]] = defaultdict(list)
    for rivi in rivit:
        if rivi.get("jalleenmyyja_id") is not None:
            ryhmat[rivi["jalleenmyyja_id"]].append(rivi)
    kortit = [
        jalleenmyyja_kortti(jm, ryhmat.get(jm["id"], []), alku, loppu, v_alku, v_loppu)
        for jm in jalleenmyyjat
    ]
    return sorted(kortit, key=lambda k: (-k["summa"], k["nimi"].casefold()))


# --- ALV-erittely -----------------------------------------------------------------


def alv_erittely(df: pd.DataFrame) -> list[dict]:
    """Myynti ALV-kannoittain: taide, lahjatavara ja "Ei määritelty" (vain jos
    summa ≠ 0, myös hyvitys). Kohteen kentät: kanta (koodi tai None), nimi, summa (sis. ALV), rivit,
    osuus_pct (osuus kokonaismyynnistä), vero_arvio ja veroton_arvio (None, kun
    kantaa ei tunneta)."""
    summat: dict[str | None, Decimal] = {"taide": Decimal(0), "lahjatavara": Decimal(0), None: Decimal(0)}
    rivit: dict[str | None, int] = {"taide": 0, "lahjatavara": 0, None: 0}
    if len(df):
        kannat = df["alv_kanta"] if "alv_kanta" in df.columns else [None] * len(df)
        for kanta_arvo, summa in zip(kannat, df["summa"]):
            kanta = normalisoi_alv_kanta(kanta_arvo)
            summat[kanta] += _eur(summa)
            rivit[kanta] += 1
    kokonais = sum(summat.values(), Decimal(0))

    tulos = []
    for kanta in ("taide", "lahjatavara", None):
        if kanta is None and summat[None] == 0:
            continue
        summa = float(summat[kanta])
        vero = alv_osuus(summa, kanta)
        tulos.append(
            {
                "kanta": kanta,
                "nimi": ALV_LYHYTNIMET[kanta],
                "summa": summa,
                "rivit": rivit[kanta],
                "osuus_pct": float(summat[kanta] / kokonais * 100) if kokonais > 0 else 0.0,
                "vero_arvio": vero,
                "veroton_arvio": (
                    float(Decimal(str(summa)) - Decimal(str(vero))) if vero is not None else None
                ),
            }
        )
    return tulos


# --- Etusivun lisämittarit --------------------------------------------------------


def _vuosi_sitten(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29.2. -> 28.2.
        return date(d.year - 1, 2, 28)


def top_tuotteet(df: pd.DataFrame, n: int = 5, mittari: str = "summa") -> pd.DataFrame:
    """n myydyintä tuotetta: sarakkeet tuote, arvo. mittari "summa" (€) tai
    "maara" (kpl). Järjestys arvo laskevasti, sitten nimi. Puuttuva nimi ->
    TUOTE_PUUTTUU."""
    if df.empty:
        return pd.DataFrame({"tuote": pd.Series(dtype="str"), "arvo": pd.Series(dtype="float")})
    tuotteet = df["tuote"].where(df["tuote"].notna(), TUOTE_PUUTTUU).astype(str).str.strip()
    tuotteet = tuotteet.where(tuotteet != "", TUOTE_PUUTTUU)
    # Puuttuva/ei-numeerinen määrä lasketaan yhdeksi kappaleeksi (kuten herossa)
    arvot = pd.to_numeric(df[mittari], errors="coerce").fillna(1 if mittari == "maara" else 0)
    koonti = (
        pd.DataFrame({"tuote": tuotteet, "arvo": arvot})
        .groupby("tuote", as_index=False)["arvo"]
        .sum()
    )
    koonti["_avain"] = koonti["tuote"].str.casefold()
    koonti = koonti.sort_values(["arvo", "_avain"], ascending=[False, True]).head(n)
    return koonti.drop(columns="_avain").reset_index(drop=True)


# --- Etusivun vuosinäkymä ---------------------------------------------------------
#
# rivit = kannan kelvolliset rivit (kelpo_rivit), ellei toisin sanota.
# ensimmainen = koko kannan aikaisin myyntipäivä (None, jos ei tiedossa).

TAPAHTUMIA_ENNEN_MENNEITA = 2  # käynnissä olevia ja tulevia enintään näin monta


def rivien_summa(rivit: list[dict]) -> float:
    return float(sum((_eur(r.get("summa")) for r in rivit), Decimal(0)))


def kelpo_rivit(rivit: list[dict]) -> list[dict]:
    """Rivit, joiden päivämäärä tunnistetaan ja on välillä PVM_MIN–PVM_MAX (samat
    rajat kuin päivämääräkentissä). Muut rivit eivät näy missään vuodessa."""
    return rajaa_rivit(rivit, PVM_MIN, PVM_MAX)


def ensimmainen_pvm(rivit: list[dict]) -> date | None:
    """Kelvollisten rivien aikaisin myyntipäivä, None jos rivejä ei ole."""
    return min((jasenna_pvm(r["pvm"]) for r in rivit), default=None)


def rajaa_rivit(rivit: list[dict], alku: date, loppu: date) -> list[dict]:
    """Rivit, joiden pvm on välillä alku–loppu (päät mukaan lukien)."""
    return [
        r for r in rivit if (d := jasenna_pvm(r.get("pvm"))) is not None and alku <= d <= loppu
    ]


def vuoden_rivit(rivit: list[dict], vuosi: int) -> list[dict]:
    """Vuoden rivit; tunnistamattoman pvm:n rivit jäävät pois."""
    return rajaa_rivit(rivit, date(vuosi, 1, 1), date(vuosi, 12, 31))


def myyntivuodet(rivit: list[dict], tanaan: date) -> list[int]:
    """Vuodet, joilla on rivejä, sekä kuluva vuosi, uusin ensin."""
    vuodet = {jasenna_pvm(r["pvm"]).year for r in rivit}
    return sorted(vuodet | {tanaan.year}, reverse=True)


def _kuukauden_tila(vuosi: int, kuukausi: int, tanaan: date) -> str:
    if (vuosi, kuukausi) == (tanaan.year, tanaan.month):
        return "kuluva"
    return "mennyt" if (vuosi, kuukausi) < (tanaan.year, tanaan.month) else "tuleva"


def vuoden_kuukaudet(
    rivit: list[dict], vuosi: int, tanaan: date, ensimmainen: date | None
) -> list[dict]:
    """Vuoden 12 kuukautta: kuukausi (1–12), summa, kannat {"taide",
    "lahjatavara", None}, tila ("mennyt"/"kuluva"/"tuleva") ja viime_vuosi (saman
    kuukauden summa vuotta aiemmin; None, jos koko kannan ensimmäinen myynti on
    vasta sen jälkeen tai viime vuodelta ei ole yhtään riviä)."""

    def _kuukausittain(vuoden: list[dict]) -> dict[int, list[dict]]:
        ryhmat: dict[int, list[dict]] = defaultdict(list)
        for rivi in vuoden:
            ryhmat[jasenna_pvm(rivi["pvm"]).month].append(rivi)
        return ryhmat

    nyt = _kuukausittain(vuoden_rivit(rivit, vuosi))
    viime = _kuukausittain(vuoden_rivit(rivit, vuosi - 1))
    tulos = []
    for kuukausi in range(1, 13):
        kuun_rivit = nyt.get(kuukausi, [])
        viime_vuosi = None
        if viime and ensimmainen is not None:
            if ensimmainen <= kuukauden_viimeinen(date(vuosi - 1, kuukausi, 1)):
                viime_vuosi = rivien_summa(viime.get(kuukausi, []))
        tulos.append(
            {
                "kuukausi": kuukausi,
                "summa": rivien_summa(kuun_rivit),
                "kannat": alv_jakauma(kuun_rivit),
                "tila": _kuukauden_tila(vuosi, kuukausi, tanaan),
                "viime_vuosi": viime_vuosi,
            }
        )
    return tulos


def _sama_paiva_viime_vuonna(tanaan: date) -> date:
    """Kuun viimeinen päivä vastaa aina kuun viimeistä päivää (28.2.2029 -> 29.2.2028)."""
    if tanaan == kuukauden_viimeinen(tanaan):
        return kuukauden_viimeinen(date(tanaan.year - 1, tanaan.month, 1))
    return _vuosi_sitten(tanaan)


def vuosivertailu(
    rivit: list[dict], vuosi: int, tanaan: date, ensimmainen: date | None
) -> dict | None:
    """Vuoden myynti verrattuna edelliseen: {"summa", "muutos_pct", "koko_vuosi"}.
    summa = edellisen vuoden vertailusumma, johon prosentti lasketaan.

    Mennyt vuosi verrataan koko edelliseen vuoteen, kuluva samaan
    kalenteripäivään asti. Tilitykset kirjataan kuun viimeiselle päivälle, joten
    jos jälleenmyyjältä on jo tilitys kuluvan kuun loppupäiville, vertailuun
    otetaan myös hänen (mutta ei muiden) vastaavat rivinsä vuotta aiemmin.
    Tammikuussa muutos_pct on None (muutaman päivän pohja). Tulos on None, kun
    vertailupohjaa ei ole koko edelliseltä vuodelta."""
    if vuosi > tanaan.year or ensimmainen is None:
        return None
    if not vertailu_kattava(ensimmainen.replace(day=1), date(vuosi - 1, 1, 1)):
        return None
    vertailurivit = vuoden_rivit(rivit, vuosi - 1)
    koko_vuosi = vuosi < tanaan.year
    if not koko_vuosi:
        raja = _sama_paiva_viime_vuonna(tanaan)
        jalleenmyynti = [
            r for r in rivit
            if r.get("kanava") == "jalleenmyynti" and r.get("jalleenmyyja_id") is not None
        ]
        paiva = timedelta(days=1)
        tilittaneet = {
            r["jalleenmyyja_id"]
            for r in rajaa_rivit(jalleenmyynti, tanaan + paiva, kuukauden_viimeinen(tanaan))
        }
        vertailurivit = rajaa_rivit(vertailurivit, date(vuosi - 1, 1, 1), raja) + [
            r for r in rajaa_rivit(jalleenmyynti, raja + paiva, kuukauden_viimeinen(raja))
            if r["jalleenmyyja_id"] in tilittaneet
        ]
    summa = rivien_summa(vertailurivit)
    if summa <= 0:
        return None
    muutos = muutos_prosentti(rivien_summa(vuoden_rivit(rivit, vuosi)), summa)
    if not koko_vuosi and tanaan.month == 1:
        muutos = None
    return {"summa": summa, "muutos_pct": muutos, "koko_vuosi": koko_vuosi}


def _kuukausivali(alku: int, loppu: int) -> str:
    """(1, 11) -> "tammi–marraskuu", (3, 3) -> "maaliskuu"."""
    if alku == loppu:
        return KUUKAUSI_NIMET[alku - 1]
    return f"{KUUKAUSI_LYHENTEET[alku - 1]}–{KUUKAUSI_NIMET[loppu - 1]}"


def vuoden_tunnusluvut(
    rivit: list[dict], vuosi: int, tanaan: date, ensimmainen: date | None
) -> list[tuple[str, str, str]]:
    """Vuosikortin neljä tunnuslukua: (otsikko, arvo, selite). Tyhjä selite = ei selitettä."""
    vuoden = vuoden_rivit(rivit, vuosi)
    summa = rivien_summa(vuoden)
    kuukaudet = vuoden_kuukaudet(rivit, vuosi, tanaan, ensimmainen)

    if vuosi == tanaan.year:
        kuluva = kuukaudet[tanaan.month - 1]
        nimi = KUUKAUSI_NIMET[tanaan.month - 1]
        selite = ""
        if kuluva["viime_vuosi"] is not None:
            selite = f"{nimi} {vuosi - 1} yhteensä {noin_eur(kuluva['viime_vuosi'])}"
        ensin = (f"{nimi.capitalize()} tähän mennessä", noin_eur(kuluva["summa"]), selite)
    else:
        selite = (
            f"keskimäärin {noin_eur(summa / len(vuoden))}/kirjaus" if vuoden and summa > 0 else ""
        )
        ensin = ("Myyntikirjauksia", _luku(len(vuoden)), selite)

    paras = max(kuukaudet, key=lambda k: (k["summa"], -k["kuukausi"]))
    if paras["summa"] > 0:
        paras_arvo = (noin_eur(paras["summa"]), KUUKAUSI_NIMET[paras["kuukausi"] - 1])
    else:
        paras_arvo = ("—", "")

    # Keskiarvo vain täysistä kuukausista: kuluva kuukausi ja aika ennen koko
    # kannan ensimmäistä myyntiä jäävät pois
    if vuosi > tanaan.year:
        keskiarvo = ("—", "")
    else:
        alku = ensimmainen.month if ensimmainen is not None and ensimmainen.year == vuosi else 1
        loppu = 12 if vuosi < tanaan.year else tanaan.month - 1
        if ensimmainen is None or ensimmainen.year > vuosi or alku > loppu:
            keskiarvo = ("—", "näkyy, kun ensimmäinen kuukausi on täynnä")
        else:
            jakso = rajaa_rivit(vuoden, date(vuosi, alku, 1), kuukauden_viimeinen(date(vuosi, loppu, 1)))
            keskiarvo = (
                noin_eur(rivien_summa(jakso) / (loppu - alku + 1)), _kuukausivali(alku, loppu)
            )

    kpl = sum(_kpl(r.get("maara")) for r in vuoden)
    kpl_selite = f"keskimäärin {noin_eur(summa / kpl)}/kpl" if kpl > 0 and summa > 0 else ""
    return [
        ensin,
        ("Paras kuukausi", *paras_arvo),
        ("Keskimäärin kuukaudessa", *keskiarvo),
        ("Myytyjä tuotteita", f"{_luku(kpl)} kpl", kpl_selite),
    ]


def jalleenmyyjien_vuosi(
    jalleenmyyjat: list[dict],
    rivit: list[dict],
    vuosi: int,
    tanaan: date,
    loppu: date | None = None,
) -> list[dict]:
    """Jälleenmyyjien kortit (ks. jalleenmyyja_kortti) yhdeltä vuodelta, summa
    laskevasti, sitten nimi. Tilityksiä tulee epäsäännöllisesti, joten kuluvaa
    vuotta verrataan edelliseen vain jälleenmyyjän viimeisimpään
    tilityskuukauteen asti. Ei rivejä vuodelta tai tuleva vuosi -> ei vertailua.
    loppu = jakson viimeinen päivä, jos muu kuin 31.12. (samalta vuodelta)."""
    alku, loppu = date(vuosi, 1, 1), loppu or date(vuosi, 12, 31)
    ryhmat: dict[int, list[dict]] = defaultdict(list)
    for rivi in rivit:
        if rivi.get("kanava") == "jalleenmyynti" and rivi.get("jalleenmyyja_id") is not None:
            ryhmat[rivi["jalleenmyyja_id"]].append(rivi)
    kortit = []
    for jm in jalleenmyyjat:
        omat = ryhmat.get(jm["id"], [])
        v_alku = v_loppu = None
        kuukaudet = [jasenna_pvm(r["pvm"]).month for r in rajaa_rivit(omat, alku, loppu)]
        if kuukaudet and vuosi <= tanaan.year:
            viimeinen = max(kuukaudet) if vuosi == tanaan.year else 12
            v_alku = date(vuosi - 1, 1, 1)
            v_loppu = kuukauden_viimeinen(date(vuosi - 1, viimeinen, 1))
        kortit.append(jalleenmyyja_kortti(jm, omat, alku, loppu, v_alku, v_loppu))
    return sorted(kortit, key=lambda k: (-k["summa"], k["nimi"].casefold()))


def vuoden_tapahtumat(
    tapahtumat: list[dict], rivit: list[dict], vuosi: int, tanaan: date, enintaan: int = 5
) -> list[dict]:
    """Vuoteen osuvat tapahtumat (kuluvalla vuodella myös kaikki myöhemmin
    alkavat, jotta joulukuussa näkyvät jo alkuvuoden messut): nimi, alku, loppu, tila ("kaynnissa",
    "tulossa", "mennyt"), myynti ja tulos (vain menneelle, jonka kulut on
    kirjattu). Ensin enintään TAPAHTUMIA_ENNEN_MENNEITA käynnissä olevaa tai
    tulevaa, sitten menneet uusimmasta alkaen. Lukukelvoton pvm ohitetaan."""
    myynnit: dict[int, list[dict]] = defaultdict(list)
    for rivi in rivit:
        if rivi.get("tapahtuma_id") is not None:
            myynnit[rivi["tapahtuma_id"]].append(rivi)

    kohteet = []
    for tapahtuma in tapahtumat:
        alku, loppu = jasenna_pvm(tapahtuma["alkupvm"]), jasenna_pvm(tapahtuma["loppupvm"])
        if alku is None or loppu is None:
            continue
        myohemmin = vuosi == tanaan.year < alku.year
        if not (alku.year <= vuosi <= loppu.year or myohemmin):
            continue
        tila = "tulossa" if alku > tanaan else "mennyt" if loppu < tanaan else "kaynnissa"
        myynti = rivien_summa(myynnit.get(tapahtuma["id"], []))
        tulos = None
        if tila == "mennyt":
            tulos = tapahtuma_tulos(myynti, tapahtuma["kulut"], (loppu - alku).days + 1)["tulos"]
        kohteet.append(
            {
                "id": tapahtuma["id"], "nimi": tapahtuma["nimi"], "alku": alku, "loppu": loppu,
                "tila": tila, "myynti": myynti, "tulos": tulos,
            }
        )
    tulevat = sorted(
        (k for k in kohteet if k["tila"] != "mennyt"),
        key=lambda k: (k["tila"] != "kaynnissa", k["alku"], k["id"]),
    )
    menneet = sorted(
        (k for k in kohteet if k["tila"] == "mennyt"),
        key=lambda k: (k["loppu"], k["alku"], k["id"]),
        reverse=True,
    )
    return (tulevat[:TAPAHTUMIA_ENNEN_MENNEITA] + menneet)[:enintaan]


def alv_jaksot(vuosi: int) -> dict[str, tuple[str, date, date]]:
    """ALV-kortin jaksot: avain -> (nimi, alku, loppu). Avaimet "vuosi", "q1"–"q4"
    ja "kk1"–"kk12" ovat samat joka vuonna, joten valinta säilyy vuotta vaihdettaessa."""

    def _jakso(nimi: str, alku: int, loppu: int) -> tuple[str, date, date]:
        return nimi, date(vuosi, alku, 1), kuukauden_viimeinen(date(vuosi, loppu, 1))

    jaksot = {"vuosi": _jakso(f"Koko vuosi {vuosi}", 1, 12)}
    for q in range(1, 5):
        alku, loppu = 3 * q - 2, 3 * q
        jaksot[f"q{q}"] = _jakso(f"{q}. neljännes ({_kuukausivali(alku, loppu)})", alku, loppu)
    for k in range(1, 13):
        jaksot[f"kk{k}"] = _jakso(KUUKAUSI_NIMET[k - 1].capitalize(), k, k)
    return jaksot


def viimeisimmat_myynnit(rivit: list[dict], tanaan: date, n: int = 10) -> list[dict]:
    """n viimeisintä riviä. Tulevaisuuteen päivätyt (kuun loppuun kirjattu
    tilitys) lasketaan tälle päivälle, jotta ne eivät peitä juuri lisättyä
    myyntiä; saman päivän sisällä viimeksi lisätty ensin."""
    kelvolliset = [(d, r) for r in rivit if (d := jasenna_pvm(r.get("pvm"))) is not None]
    kelvolliset.sort(key=lambda p: (min(p[0], tanaan), p[1].get("id") or 0), reverse=True)
    return [r for _, r in kelvolliset[:n]]


# --- Myynnit-sivun suodatus -------------------------------------------------------


def suodata_myynnit(
    df: pd.DataFrame, alv_kannat: list[str | None], haku: str = ""
) -> pd.DataFrame:
    """Rajaa rivit ALV-kannan ja tekstihaun mukaan. alv_kannat: lista koodeja,
    None = "Ei määritelty" (kattaa NULLin ja tunnistamattomat arvot).
    haku: kirjainkoosta riippumaton osamerkkijono tuotteesta tai kategoriasta."""
    if df.empty:
        return df
    kannat = df["alv_kanta"].map(normalisoi_alv_kanta)
    maski = kannat.isin([k for k in alv_kannat if k is not None])
    if None in alv_kannat:
        maski |= kannat.isna()
    haku = (haku or "").strip().casefold()
    if haku:
        tuote = df["tuote"].fillna("").astype(str).str.casefold()
        kategoria = df["kategoria"].fillna("").astype(str).str.casefold()
        maski &= tuote.str.contains(haku, regex=False) | kategoria.str.contains(haku, regex=False)
    return df[maski]


# --- Tilitys ja tapahtumakonfliktit -----------------------------------------------


def oletus_tilityskuukausi(tanaan: date) -> tuple[int, int]:
    """Tilityksen oletuskuukausi: edellinen kuukausi (tammikuussa
    edellisen vuoden joulukuu)."""
    edellinen = kuukausi_lisaa(tanaan, -1)
    return edellinen.year, edellinen.month


def muotoile_aikavali(alku: date, loppu: date) -> str:
    """3.5.2026 / 3.5.–4.5.2026 / 30.12.2025–2.1.2026."""
    if alku == loppu:
        return f"{alku.day}.{alku.month}.{alku.year}"
    if alku.year == loppu.year:
        return f"{alku.day}.{alku.month}.–{loppu.day}.{loppu.month}.{loppu.year}"
    return f"{alku.day}.{alku.month}.{alku.year}–{loppu.day}.{loppu.month}.{loppu.year}"


def ryhmittele_konfliktit(konfliktit: list[dict]) -> list[str]:
    """Ryhmittelee linkita_myynnit_tapahtumiin()-konfliktit ehdokastapahtumien
    joukon mukaan: yksi rivi per ryhmä, esim. "12 myyntiriviä 3.5.–4.5.2026:
    Messu A, Messu B". Järjestys: ryhmän aikaisin päivä."""
    ryhmat: dict[tuple, dict] = {}
    for konflikti in konfliktit:
        ehdokkaat = konflikti["ehdokastapahtumat"]
        avain = tuple(sorted(e["id"] for e in ehdokkaat))
        ryhma = ryhmat.setdefault(
            avain, {"nimet": [e["nimi"] for e in ehdokkaat], "pvmt": [], "maara": 0}
        )
        ryhma["maara"] += 1
        d = jasenna_pvm(konflikti.get("pvm"))
        if d is not None:
            ryhma["pvmt"].append(d)

    rivit = []
    for ryhma in sorted(ryhmat.values(), key=lambda r: min(r["pvmt"]) if r["pvmt"] else date.max):
        sana = "myyntirivi" if ryhma["maara"] == 1 else "myyntiriviä"
        vali = f" {muotoile_aikavali(min(ryhma['pvmt']), max(ryhma['pvmt']))}" if ryhma["pvmt"] else ""
        rivit.append(f"{ryhma['maara']} {sana}{vali}: {', '.join(ryhma['nimet'])}")
    return rivit


# --- Tapahtuman tulos ---------------------------------------------------------------


def tapahtuma_tulos(myynti: float, kulut: float | None, paivia: int) -> dict:
    """Tapahtuman tulos: tulos = myynti − kulut (None, jos kuluja ei ole
    kirjattu, ettei myynti näytä voitolta), roi_pct = tulos / kulut × 100 vain
    kun kulut > 0 (muuten None), myynti_per_paiva = myynti / päivien määrä
    (vähintään 1 päivä). Summat sis. ALV."""
    kulut_arvo = float(kulut) if kulut is not None else 0.0
    tulos = float(myynti) - kulut_arvo if kulut is not None else None
    return {
        "tulos": tulos,
        "roi_pct": tulos / kulut_arvo * 100 if tulos is not None and kulut_arvo > 0 else None,
        "myynti_per_paiva": float(myynti) / max(paivia, 1),
    }
