# Myyntiseuranta

Työkalu myynnin seurantaan kanavittain ja kategorioittain. Myyntidata tulee
kahdesta lähteestä: käsin syötöstä sovelluksessa ("+ Lisää myynti") ja ateljeen
Excel-tuonnista (`hae_data.py`). Data tallennetaan SQLite-kantaan ja näytetään
Streamlit-dashboardilla. Rajapintaliitäntöjä (verkkokaupat, kassajärjestelmä)
ei toistaiseksi ole tietosuojasyistä.

## Asennus

Vaatii **Python 3.11:n tai uudemman**. Tarkista versio komennolla
`python3 --version`. Macin oma `python3` on usein 3.9, jolla pip asentaa liian
vanhan Streamlitin (1.50) ja sovellus kaatuu virheeseen
`selectbox() got an unexpected keyword argument 'filter_mode'`. Asenna tällöin
uudempi Python (python.org tai `brew install python@3.12`) ja käytä sitä:

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Jos `venv` on jo luotu vanhalla Pythonilla, poista se ensin (`rm -rf venv`)
ja aja yllä olevat komennot uudelleen.

Täytä `.env`-tiedosto tarvittaessa (esim. `EXCEL_TIEDOSTO`-polku).

**Huom:** `data/excel_pohja.xlsx` sisältää kaksi esimerkkiriviä pelkästään
havainnollistamassa Excel-muotoa (päivämäärät on siirretty haku-ikkunan
ulkopuolelle, jotta ne eivät vahingossa tallennu oikeana myyntinä) — poista
tai korvaa ne omalla datalla ennen kuin tiedostoa aletaan käyttää oikeasti.

## Ajo

Aktivoi venv aina ennen ajokomentoja (jos ei jo aktiivinen):

```bash
source venv/bin/activate
```

1. Tuo ateljeen Excel-myynnit kantaan:

   ```bash
   source venv/bin/activate && python hae_data.py
   ```

2. Käynnistä dashboard:

   ```bash
   source venv/bin/activate && streamlit run app.py
   ```

Oletuksena haetaan viimeiset 90 päivää. Pidemmän historian (esim.
vuosivertailua varten) saa valitsimella `--paivia`:

```bash
source venv/bin/activate && python hae_data.py --paivia 400
```

Huom: `--paivia 400` tuo myös `data/excel_pohja.xlsx`:n kaksi esimerkkiriviä
(syyskuu 2025), koska ne osuvat pidemmälle aikavälille.

Ajo `python hae_data.py` voi toistaa turvallisesti — jo tallennetut rivit
tunnistetaan lähteen ja ulkoisen id:n perusteella eikä niitä tallenneta
uudestaan.

## Etusivu ja vuosivertailu

Etusivu näyttää yhden vuoden kerrallaan. Kuluvaa vuotta verrataan edelliseen
vuoteen samaan päivään asti ja mennyttä vuotta koko edelliseen vuoteen.
Vertailu näytetään vain, kun myyntejä on edellisen vuoden tammikuusta (tai sitä
ennen) alkaen. Tammikuussa näkyy vain edellisen vuoden summa ilman prosenttia,
koska muutaman päivän perusteella prosentti olisi harhaanjohtava.

Rivit, joiden päivämäärä puuttuu, on virheellinen tai ei ole välillä 1.1.2000 –
1.1.2100, eivät näy missään vuodessa. Etusivu kertoo niiden määrän.

Tilitykset kirjautuvat kuukauden viimeiselle päivälle. Jos jälleenmyyjä on jo
tilittänyt kuluvan kuukauden, vertailuun otetaan mukaan myös hänen saman
kuukauden tilityksensä edelliseltä vuodelta.

## Tilitykset

Jälleenmyyjän ilmoittama myynti kirjataan silloin, kun tilitys tulee:
Jälleenmyyjät-sivun alussa on avattava osio "Kirjaa tilitys", ja etusivun
samanniminen painike avaa sen suoraan. Tilityksiä ei tarvitse tulla joka
kuukausi, eikä puuttuvista huomauteta. Etusivulla ja Jälleenmyyjät-sivun
jaksossa "Tämä vuosi" jälleenmyyjän myyntiä verrataan edelliseen vuoteen hänen
viimeisimpään tilityskuukauteensa asti.

## Mac-sovellus

`mac/rakenna.sh` tekee sovelluksesta tavallisen Mac-ohjelman, jolla on oma
ikkuna ja kuvake (tulos kansioon `mac/dist/`, ei gitissä):

```bash
mac/rakenna.sh paikallinen  # tälle koneelle: projektin venv ja data/myynti.db
mac/rakenna.sh arm64        # jaettava .dmg, Apple Silicon (macOS 12+)
mac/rakenna.sh x86_64       # jaettava .dmg, Intel
```

Jaettava versio sisältää oman Pythonin ja kirjastot (`mac/kirjastot.txt`), mutta
ei myyntikantaa. Myynnit tallentuvat käyttäjän koneelle kansioon
`~/Library/Application Support/Myyntiseuranta/`, joten ne säilyvät, kun
sovellus korvataan uudella versiolla. Loki: `~/Library/Logs/Myyntiseuranta.log`. Sovellusta ei ole notarisoitu, joten ensimmäinen avaus
vaatii hyväksynnän (ks. `mac/Asennusohje.txt`). Excel-tuonti toimii vain
komentoriviltä, ei Mac-sovelluksesta.

## Varmuuskopiot

Sovellus kopioi myyntikannan automaattisesti aina, kun tiedot ovat muuttuneet
(`common/varmuuskopio.py`). Kopiot ovat kannan vieressä kansiossa
`Varmuuskopiot/` (kehitysversiossa `data/Varmuuskopiot/`, ei gitissä): 30
uusinta päiväkopiota ja jokaisen vanhemman kuukauden uusin. Varmuuskopiot-sivulla
kopion voi ladata tai palauttaa ja ottaa käyttöön kopioinnin iCloud Driveen
(oletuksena pois). Palautus korvaa kaikki tiedot, mutta nykyisistä tallennetaan
ensin turvakopio.

## ALV-kannat

Summat tallennetaan ja näytetään aina verollisina (sis. ALV). Jokaiselle
riville päätellään ALV-kanta `common/alv.py`:n kartoista tässä järjestyksessä:

1. rivin oma vihje (Excelin valinnainen `alv_kanta`-sarake, arvoksi kelpaa
   esim. `taide`, `lahjatavara`, `13,5` tai `25,5`)
2. tuotekategoria (`KATEGORIA_ALV`): Alkuperäistaide, Canvastaulut,
   Julisteet ja Postikortit → taide 13,5 %; Keramiikka, Korut,
   Kodintekstiilit ja Sisustustuotteet → lahjatavara 25,5 %; Lahjakortit →
   ei kantaa
3. kanavan oletus (`KANAVA_ALV`): taide-verkkokauppa → taide,
   lahjatavara-verkkokauppa → lahjatavara

`hae_data.py` täydentää lopuksi puuttuvat kannat myös tuoduille riveille
(käsin syötettyihin riveihin ei kosketa). Dashboardin ALV-osuudet ja verottomat
summat ovat arvioita (summa × kanta / (100 + kanta)).

**Tarkista kirjanpitäjältä**, kuuluvatko julisteet, painokuvat ja postikortit
alennettuun 13,5 %:n kantaan — kartassa ne on oletettu taiteeksi. Muuta
tarvittaessa `KATEGORIA_ALV`-karttaa.

## Excel-tuonti

Ateljeen Excel-rivit (`data/excel_pohja.xlsx` tai muu `EXCEL_TIEDOSTO`-polun
tiedosto) pitää aina lisätä tiedoston **loppuun**, koska rivin `ulkoinen_id`
lasketaan sen järjestysnumerosta tiedostossa — rivien järjestyksen
muuttaminen jälkikäteen voi aiheuttaa duplikaatteja tai kadonneita rivejä
kannassa.
