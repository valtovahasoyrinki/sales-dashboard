---
name: ui-design
description: "Myyntiseurannan visuaalinen tyyliohje (v2): design-tokenit, typografia, kortit ja Streamlit-tyylittely. Käytä aina, kun muokataan sovelluksen ulkoasua, tyylejä tai layoutia (dashboard.py, naytot/, common/ui.py)."
---

# UI: myyntiseurannan tyyliohje (v2)

Tavoite: hillitty, selkeä ja rauhallinen dashboard. Sisältö johtaa:
luvut ja kaaviot ovat pääosassa.

Ilme: musta ja valkoinen, Montserrat, DM Serif Display -otsikot ja pyöreät painikkeet. Pohja
on lämmin paperinsävy, ja data on metsänvihreä.

## Logo
- Vaakalogo `common/kuvat/logo.png` näytetään `st.logo`lla
  (`nayta_logo()`, `app.py`): sivupalkin yläreunassa, kapeassa ikkunassa sivun
  yläreunassa. Älä väritä, venytä tai piirrä logoa uudelleen
- Mac-kuvake: liikemerkki `mac/liikemerkki.png` valkoisella pohjalla

## Design-tokenit

Kaikki värit, reunat ja pyöristykset tulevat tästä taulukosta. Python-vakiot
(`ACCENT`, `NEUTRAL`, `TEXT_PRIMARY`, `TEXT_SECONDARY`, `ALV_VARIT`,
`WARNING` ym. `common/ui.py`:ssä) ja `inject_css()`:n `:root`-muuttujat
pidetään näiden arvojen kanssa yhtä pitävinä. Älä kovakoodaa muita värejä.

| Token | Arvo | Käyttö |
|---|---|---|
| `--bg-page` | `#F7F5F1` | sivun tausta |
| `--bg-card` | `#FFFFFF` | kortit, syötteet |
| `--bg-subtle` | `#F3F0EA` | numerolaatat, info-laatikot |
| `--border` | `#E6E1D8` | korttien reuna, 1px |
| `--divider` | `#EEEAE2` | rivierottimet, palkkien tausta |
| `--border-control` | `#D6D0C4` | painikkeiden ja sirujen reuna |
| `--text-primary` | `#1B1B1B` | otsikot, luvut |
| `--text-body` | `#3B3A37` | leipäteksti, painikkeiden teksti |
| `--text-secondary` | `#625F58` | selitteet, akselit (≥ 4.5:1 valkoisella) |
| `--accent` | `#1B1B1B` | pääpainike, aktiivinen tila, linkit |
| `--data` | `#26703A` | palkit ja viivat (Python: `ACCENT`) |
| `--accent-hover` | `#3B3A37` | hover, aktiivinen navigaatiolinkki |
| `--accent-soft` | `#F0ECE4` | aktiivisen navigaatiolinkin tausta |
| `--alv-taide` | `#26703A` | Taide 13,5 % |
| `--alv-lahja` | `#C9781F` | Lahjatavara 25,5 % |
| `--alv-muu` | `#8F8B83` | Ei määritelty |
| `--positive` | `#067647` | positiivinen muutos |
| `--negative` | `#A8200D` | negatiivinen muutos |
| `--negative-soft` | `#FDECEA` | muutospillerin tausta (negatiivinen) |
| `--positive-soft` | `#E7F5EC` | muutospillerin tausta (positiivinen) |
| `--warning-text` | `#6B3604` | varoituksen teksti |
| `--warning-icon` | `#9A4F06` | varoitusikoni, "Ei määritelty" -rivi taulukossa |
| `--warning-soft` | `#FFF6E8` | varoituslaatikon tausta |
| `--radius-card` | `14px` | kortit |
| `--radius-control` | `10px` | syötteet, segmentoitu valitsin |
| `--radius-pill` | `999px` | painikkeet, suodatinsirut (Myynnit), muutospilleri |

## Typografia
- Sivun otsikot: DM Serif Display (Google Fonts), fallback Georgia. Vain
  sivun pääotsikossa, ei luvuissa eikä korttien otsikoissa
- Muu teksti: Montserrat (Google Fonts, painot 400/500/600/700),
  fallback `system-ui, sans-serif`
- Kaikissa luvuissa `font-variant-numeric: tabular-nums`, jotta sarakkeet
  linjautuvat

| Elementti | Koko / paino |
|---|---|
| Sivun otsikko | 32px / 400, DM Serif Display |
| Hero-luku (vuoden myynti) | 48px / 600, letter-spacing −0.02em, line-height 1 |
| Tunnusluku (vuosikortti) | 20px / 600 |
| Kortin otsikko | 16px / 600 |
| Leipäteksti | 14px / 400 |
| Selite, akseli | 13px / 400 (akselit 12px) |

- ÄLÄ käytä kaikki isoilla -labeleita, ÄLÄ lihavoi/väritä yksittäisiä
  sanoja otsikoissa korostuskeinona

## Välistys ja pyöristys
- 8px-ruudukko kaikkeen välistykseen (8, 16, 24, 32, 48...)
- Korttien väli 20px, kortin sisäinen padding 24px
- Pyöristys tokeneilla: `--radius-card` (14px) korteille,
  `--radius-control` (10px) syötteille ja segmentoidulle valitsimelle,
  `--radius-pill` (999px) painikkeille, suodatinsiruille ja muutospillerille.
  Pidä arvot johdonmukaisina koko sovelluksessa.

## Materiaali
Ei lasi- tai blur-pintoja. Ylätunniste (`.st-key-header`) on suoraan sivun
taustalla, ja sen alla on 1px `--border`-viiva.

## Kortit
- Sisältökortit: valkoinen tausta (`--bg-card`), 1px `--border`-reuna,
  `--radius-card`, padding 24px, **ei varjoa** eikä lasiefektiä
```css
background: var(--bg-card);
border: 1px solid var(--border);
border-radius: var(--radius-card);
padding: 24px;
```
- Hierarkia tehdään typografialla ja sijoittelulla, ei varjoilla

## Etusivu
Näyttää yhden vuoden kerrallaan (vuosivalitsin ylätunnisteessa). Järjestys:
1. Vuosikortti: vuoden myynti, muutos edelliseen vuoteen, kuukausipalkit ja
   neljä tunnuslukua
2. Jälleenmyyjät: nimi, palkki suhteessa suurimpaan, viimeisin tilitys, summa,
   muutosprosentti (jos vertailupohja riittää) ja edellisen vuoden summa
3. Kolme korttia: kanavat, tuotteet, messut ja tapahtumat
4. ALV-yhteenveto (jaksovalinta), täysleveä
5. Viimeisimmät myynnit, täysleveä

Vuosikortti ja jälleenmyyjien ensimmäinen rivi näkyvät 1280×820-ikkunassa
vierittämättä.

Vuosikaavio (`rakenna_vuosikaavio`):
- Aina 12 kuukautta, palkit pinottu ALV-väreillä, taide alimpana. "Ei
  määritelty" mukana vain, jos sitä on
- Edellinen vuosi vaakaviivana (2px `--text-secondary`, valkoinen reuna), ei
  omina palkkeinaan
- Kuukauden summa palkin päällä, ei y-akselia eikä ruudukkoa. Jos viiva osuu
  tekstin kohdalle, teksti nousee viivan yläpuolelle
- Alle 640px leveässä kaaviossa kuukaudet numeroina ja summat pystyssä
- Selite HTML:nä kortin yläosassa, ei kaavion sisällä

Jälleenmyyjän ilmoittama myynti on nimeltään "tilitys". Tilityksiä tulee
epäsäännöllisesti, joten puuttuvista ei huomauteta.

## Luvut, väri ja saavutettavuus
- Iso luku + pieni selite-label (esim. kokonaismyynti), ei ylimääräisiä
  ikoneita tai koristeita ellei niillä ole oikea funktio
- Käytä väriä vain tiedon välittämiseen, ei koristeena. ALV-kannat
  aina tokeneilla `--alv-taide`, `--alv-lahja` ja `--alv-muu`
- Positiivinen ja negatiivinen muutos merkitään aina myös nuolella tai
  etumerkillä (`--positive` / `--negative`), ei pelkällä värillä
- Kontrasti: kaikki teksti vähintään 4.5:1
- Kosketusalueet: painikkeet, sirut ja navigaatiolinkit vähintään 44px
  korkeita; suodatinsirut (Myynnit) ja kompaktit segmenttivalitsimet vähintään 36px

## Streamlit-tekniset ohjeet
- Perusväritys `.streamlit/config.toml`:ssa: `base = "light"`,
  `primaryColor`, `backgroundColor`, `secondaryBackgroundColor` ja
  `textColor` tokenien mukaisesti
- Kaikki CSS yhdessä `inject_css()`-funktiossa (`common/ui.py`): fontin
  tuonti, `:root`-muuttujat, ylätunniste ja korttiluokat
  (`.st-key-*-kortti`)
- Widgetit tyylitellään `.st-key-*`- ja `[data-testid="..."]`-valitsimilla.
  ÄLÄ käytä Streamlitin generoimia css-hash-luokkia, koska ne muuttuvat
  versioiden välillä
- `layout="wide"` `st.set_page_config()`:ssa

## Vältä näitä (yleisimmät tekoälyn generoiman designin tunnusmerkit)
- Lasi-/blur-efekti kaikkialla koristeena
- Varjot korttien hierarkiakeinona
- Gradienttitaustat koristeena ilman funktiota
- Kaikki isoilla -labelit, pisteillä erotetut metatiedot (A · B · C)
- Emojit: ei koskaan (ikonit inline-SVG:nä tai Streamlitin material-ikoneina)
