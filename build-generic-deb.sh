#!/usr/bin/env bash
# Általános .deb-készítő olyan projektekhez, amiknek nincs saját packaging/deb/build_deb.sh-juk.
# A Build-GUI (és a régi legacy/build-select.sh) hívja:   BUILD_PROJECT_NAME=<mappanév> [BUILD_BRANCH=<ág>] build-generic-deb.sh <forrás_mappa>
# Kimenet: <forrás_mappa>/build/<csomagnév>.deb  és a "==> Built:" sor.
#
# Találgat (szabályok): belépési pont = main.py | app.py | __main__.py | <projekt>.py | a gyökér egyetlen .py-je;
# verzió = APP_VERSION a version_info.py / app_version.py / */app_version.py fájlból, különben 0.0.0~dátum;
# függőségek a PySide6 / PyQt5 / PyQt6 említéséből a requirements*.txt-ben vagy a forrásban.
# Saját csomagolás kell, ha ez kevés: packaging/deb/build_deb.sh (azt a varázsló előnyben részesíti).
set -euo pipefail

SRC="$(cd "${1:?használat: build-generic-deb.sh <forrás_mappa>}" && pwd)"
PROJECT="${BUILD_PROJECT_NAME:-$(basename "$SRC")}"
BRANCH="${BUILD_BRANCH:-$(git -C "$SRC" rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)}"
SLUG="$(printf '%s' "$PROJECT" | iconv -f utf-8 -t ascii//TRANSLIT 2>/dev/null | tr 'A-Z_ ' 'a-z--' | tr -cd 'a-z0-9.+-' | sed 's/^-*//;s/-*$//')"
[ -n "$SLUG" ] || SLUG="projekt"

case "$BRANCH" in
  main|master) APP_NAME="$SLUG";           TITLE="$PROJECT" ;;
  preview)     APP_NAME="$SLUG-preview";   TITLE="$PROJECT (előzetes)" ;;
  *)           APP_NAME="$SLUG-dev";       TITLE="$PROJECT (fejlesztői)" ;;
esac

# --- belépési pont ---
ENTRY=""
for c in main.py app.py __main__.py "$SLUG.py" "${SLUG//-/_}.py"; do
  [ -f "$SRC/$c" ] && { ENTRY="$c"; break; }
done
if [ -z "$ENTRY" ]; then
  mapfile -t pys < <(cd "$SRC" && ls -1 ./*.py 2>/dev/null | sed 's|^\./||')
  [ "${#pys[@]}" -eq 1 ] && ENTRY="${pys[0]}"
fi
if [ -z "$ENTRY" ]; then
  echo "HIBA: nem találtam belépési pontot (main.py / app.py / <projekt>.py) itt: $SRC" >&2
  exit 1
fi

# --- verzió ---
VERSION=""
for f in version_info.py app_version.py */app_version.py; do
  [ -f "$SRC/$f" ] || continue
  v="$(sed -nE 's/^APP_VERSION[[:space:]]*=[[:space:]]*["'\'']([^"'\'']+)["'\''].*/\1/p' "$SRC/$f" | head -1)"
  [ -n "$v" ] && { VERSION="$v"; break; }
done
[ -n "$VERSION" ] || VERSION="0.0.0~$(date +%Y%m%d)"

# --- függőségek ---
DEPS="python3"
if grep -rqsiE 'pyside6' "$SRC"/requirements*.txt "$SRC"/*.py 2>/dev/null; then
  DEPS="$DEPS, libpyside6-py3-6.8, python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets"
elif grep -rqsiE 'pyqt6' "$SRC"/requirements*.txt "$SRC"/*.py 2>/dev/null; then
  DEPS="$DEPS, python3-pyqt6"
elif grep -rqsiE 'pyqt5' "$SRC"/requirements*.txt "$SRC"/*.py 2>/dev/null; then
  DEPS="$DEPS, python3-pyqt5"
fi

BUILD_DIR="$SRC/build"
PKG_DIR="$BUILD_DIR/${APP_NAME}_${VERSION}_all"
DEB_FILE="$BUILD_DIR/${APP_NAME}.deb"
echo "==> Általános csomagoló: $PROJECT -> $APP_NAME $VERSION (ág: $BRANCH, belépés: $ENTRY)"
echo "==> Függőségek: $DEPS"

rm -rf "$PKG_DIR"
mkdir -p "$PKG_DIR/DEBIAN" "$PKG_DIR/usr/share/$APP_NAME" "$PKG_DIR/usr/bin" "$PKG_DIR/usr/share/applications"

rsync -a \
  --exclude ".git" --exclude ".venv" --exclude "venv" --exclude "build" --exclude "dist" \
  --exclude "__pycache__" --exclude "*.pyc" --exclude "tests" --exclude "backup" --exclude "backup*" \
  --exclude ".vscode" --exclude ".claude" --exclude "*.log" --exclude "*.db" --exclude "*.desktop" \
  --exclude "*.bak" --exclude "node_modules" \
  "$SRC/" "$PKG_DIR/usr/share/$APP_NAME/"

cat > "$PKG_DIR/DEBIAN/control" <<EOF_CTRL
Package: $APP_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Maintainer: Gergely Szabó <szabogergely26@gmail.com>
Depends: $DEPS
Description: $TITLE
 Automatikusan csomagolt helyi alkalmazás ($PROJECT).
EOF_CTRL

cat > "$PKG_DIR/usr/bin/$APP_NAME" <<EOF_BIN
#!/usr/bin/env bash
cd /usr/share/$APP_NAME
exec python3 $ENTRY "\$@"
EOF_BIN

ICON=""
for i in "$SRC"/*logo*.png "$SRC"/icon*.png "$SRC"/icons/*.png; do [ -f "$i" ] && { ICON="$i"; break; }; done
if [ -n "$ICON" ]; then
  mkdir -p "$PKG_DIR/usr/share/icons/hicolor/256x256/apps"
  cp "$ICON" "$PKG_DIR/usr/share/icons/hicolor/256x256/apps/$APP_NAME.png"
fi
cat > "$PKG_DIR/usr/share/applications/$APP_NAME.desktop" <<EOF_DESK
[Desktop Entry]
Type=Application
Name=$TITLE
Exec=$APP_NAME
Icon=$APP_NAME
Terminal=false
Categories=Utility;
EOF_DESK

find "$PKG_DIR" -type d -exec chmod 755 {} \;
find "$PKG_DIR" -type f -exec chmod 644 {} \;
chmod 755 "$PKG_DIR/usr/bin/$APP_NAME"
dpkg-deb --root-owner-group -Zgzip --build "$PKG_DIR" "$DEB_FILE"
echo "==> Built: $DEB_FILE"
