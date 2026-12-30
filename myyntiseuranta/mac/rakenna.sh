#!/bin/bash
# Rakentaa Mac-sovelluksen "Myyntiseuranta" kansioon mac/dist/.
#
#   mac/rakenna.sh paikallinen  # tälle koneelle: käyttää projektin venv:iä ja kantaa
#   mac/rakenna.sh arm64        # jaettava .dmg, Apple Silicon (M1 ja uudemmat)
#   mac/rakenna.sh x86_64       # jaettava .dmg, Intel-Mac
#
# Jaettavassa versiossa on oma Python ja kirjastot mukana. Siihen EI kopioida
# myyntikantaa: myynnit tallentuvat käyttäjän kansioon
# ~/Library/Application Support/Myyntiseuranta/.
set -euo pipefail

TYYPPI="${1:-paikallinen}"
MAC="$(cd "$(dirname "$0")" && pwd)"
KOODI="$(dirname "$MAC")"
NIMI="Myyntiseuranta"
VERSIO="1.0"
PYTHON_VERSIO="3.12.16"
PYTHON_JULKAISU="20261215"
MIN_MACOS="12.0"

case "$TYYPPI" in
  paikallinen) ARKKITEHTUURI="$(uname -m)"; TUNNISTE="local.myyntiseuranta.paikallinen" ;;
  arm64|x86_64) ARKKITEHTUURI="$TYYPPI"; TUNNISTE="local.myyntiseuranta" ;;
  *) echo "Tuntematon tyyppi: $TYYPPI (paikallinen | arm64 | x86_64)" >&2; exit 1 ;;
esac

# Poistoissa ${MUUTTUJA:?} pysäyttää skriptin, jos muuttuja on tyhjä
DIST="$MAC/dist/$TYYPPI"
VALIMUISTI="$MAC/dist/.valimuisti"
TYO="$(mktemp -d)"
trap 'rm -rf "${TYO:?}"' EXIT
APP="$DIST/$NIMI.app"
RES="$APP/Contents/Resources"
rm -rf "${MAC:?}/dist/${TYYPPI:?}"
mkdir -p "$APP/Contents/MacOS" "$RES" "$TYO/kuvake.iconset" "$VALIMUISTI"

echo "Käännetään käynnistin ($ARKKITEHTUURI)"
swiftc -O -parse-as-library -target "$ARKKITEHTUURI-apple-macos$MIN_MACOS" \
  "$MAC/Kaynnistin.swift" -o "$APP/Contents/MacOS/kaynnistin"
cp "$MAC/kaynnista.py" "$RES/"

echo "Piirretään kuvake"
swiftc "$MAC/ikoni.swift" -o "$TYO/ikoni"
"$TYO/ikoni" "$MAC/liikemerkki.png" "$TYO/kuvake.png"
for koko in 16 32 128 256 512; do
  sips -z $koko $koko "$TYO/kuvake.png" --out "$TYO/kuvake.iconset/icon_${koko}x${koko}.png" >/dev/null
  sips -z $((koko * 2)) $((koko * 2)) "$TYO/kuvake.png" \
    --out "$TYO/kuvake.iconset/icon_${koko}x${koko}@2x.png" >/dev/null
done
iconutil -c icns "$TYO/kuvake.iconset" -o "$RES/kuvake.icns"

PLIST="$APP/Contents/Info.plist"
cat > "$PLIST" <<PLIST_LOPPU
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleName</key><string>$NIMI</string>
	<key>CFBundleDisplayName</key><string>$NIMI</string>
	<key>CFBundleExecutable</key><string>kaynnistin</string>
	<key>CFBundleIconFile</key><string>kuvake</string>
	<key>CFBundleIdentifier</key><string>$TUNNISTE</string>
	<key>CFBundlePackageType</key><string>APPL</string>
	<key>CFBundleShortVersionString</key><string>$VERSIO</string>
	<key>CFBundleVersion</key><string>$VERSIO</string>
	<key>CFBundleDevelopmentRegion</key><string>fi</string>
	<key>LSMinimumSystemVersion</key><string>$MIN_MACOS</string>
	<key>NSHighResolutionCapable</key><true/>
	<key>NSFileProviderDomainUsageDescription</key><string>Varmuuskopio tallennetaan iCloud Driveen, jos otat sen käyttöön.</string>
	<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict>
</plist>
PLIST_LOPPU

if [ "$TYYPPI" = paikallinen ]; then
  plutil -insert AppPython -string "$KOODI/venv/bin/python" "$PLIST"
  plutil -insert AppKoodi -string "$KOODI" "$PLIST"
else
  if [ "$TYYPPI" = arm64 ]; then PY_ARK=aarch64; else PY_ARK=x86_64; fi
  PAKETTI="cpython-$PYTHON_VERSIO+$PYTHON_JULKAISU-$PY_ARK-apple-darwin-install_only_stripped.tar.gz"
  LAHDE="https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_JULKAISU"
  if [ ! -f "$VALIMUISTI/$PAKETTI" ]; then
    echo "Ladataan $PAKETTI"
    curl -fsSL "$LAHDE/${PAKETTI/+/%2B}" -o "$TYO/$PAKETTI"
    curl -fsSL "$LAHDE/SHA256SUMS" -o "$TYO/SHA256SUMS"
    ODOTETTU="$(awk -v p="$PAKETTI" '$2 == p {print $1}' "$TYO/SHA256SUMS")"
    SAATU="$(shasum -a 256 "$TYO/$PAKETTI" | cut -d' ' -f1)"
    if [ -z "$ODOTETTU" ] || [ "$ODOTETTU" != "$SAATU" ]; then
      echo "Tarkistussumma ei täsmää: $PAKETTI" >&2; exit 1
    fi
    mv "$TYO/$PAKETTI" "$VALIMUISTI/$PAKETTI"
  fi
  tar -xzf "$VALIMUISTI/$PAKETTI" -C "$RES"

  echo "Asennetaan kirjastot"
  KIRJASTOT="$TYO/kirjastot"
  ALUSTAT=()
  for v in 12_0 11_0 10_15 10_13 10_12 10_9; do
    ALUSTAT+=(--platform "macosx_${v}_$TYYPPI" --platform "macosx_${v}_universal2")
  done
  "$KOODI/venv/bin/python" -m pip install --quiet --disable-pip-version-check --no-compile \
    --only-binary=:all: --python-version 3.12 --implementation cp "${ALUSTAT[@]}" \
    --target "$KIRJASTOT" -r "$MAC/kirjastot.txt"
  # Turhat pois: testit, otsikkotiedostot ja komentoriviskriptit (niissä on tämän koneen polkuja)
  rm -rf "${KIRJASTOT:?}/bin" "${KIRJASTOT:?}/pandas/tests" "${KIRJASTOT:?}/pyarrow/tests" "${KIRJASTOT:?}/pyarrow/include"
  ditto "$KIRJASTOT" "$RES/python/lib/python3.12/site-packages"

  echo "Kopioidaan sovellus (ilman myyntikantaa)"
  mkdir -p "$RES/sovellus"
  cp -R "$KOODI/app.py" "$KOODI/dashboard.py" "$KOODI/hae_data.py" "$KOODI/common" \
    "$KOODI/naytot" "$KOODI/connectors" "$KOODI/.streamlit" "$RES/sovellus/"
  find "$RES" -name '*.pyc' -delete
  find "$RES" -name .DS_Store -delete
  if find "$RES/sovellus" \( -name '*.db*' -o -name '*.xls*' -o -name '*.csv' -o -name '.env' \
      -o \( -type d -name Varmuuskopiot \) \) | grep -q .; then
    echo "Pakettiin oli päätymässä myyntitietoja, varmuuskopioita tai .env" >&2; exit 1
  fi
  # Valmiiksi käännetty tavukoodi: nopea käynnistys, eikä sovellus kirjoita itseensä
  "$KOODI/venv/bin/python" -m compileall -q -j 0 --invalidation-mode unchecked-hash -s "$RES" \
    "$RES/python/lib/python3.12" "$RES/sovellus" >/dev/null || true
  if grep -rqF "$HOME" "$APP"; then
    echo "Pakettiin jäi tämän koneen polkuja:" >&2; grep -rlF "$HOME" "$APP" | head >&2; exit 1
  fi
fi

codesign --force --deep --sign - "$APP" 2>/dev/null
codesign --verify --strict "$APP"

if [ "$TYYPPI" != paikallinen ]; then
  echo "Tehdään levykuva"
  mkdir "$TYO/levy"
  ditto "$APP" "$TYO/levy/$NIMI.app"
  ln -s /Applications "$TYO/levy/Ohjelmat"
  cp "$MAC/Asennusohje.txt" "$TYO/levy/"
  hdiutil create -quiet -volname "$NIMI" -srcfolder "$TYO/levy" -format UDZO -ov \
    "$DIST/$NIMI ($TYYPPI).dmg"
fi
echo "Valmis: $DIST"
