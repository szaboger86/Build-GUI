#!/usr/bin/env bash
# Build & Backup .deb csomag.
# Csatorna (version_info.py -> BUILD_CHANNEL):  stable -> build-gui,  preview -> build-gui-preview
# (egymás mellett telepíthetők). A 'dev' csatornából nem épül csomag.
# Kimenet: packaging/deb/dist/<csomagnév>.deb
# APP_ID = a .desktop fájl és az ikon neve (RDNS) - ennek egyeznie kell a
# buildgui/config.py-ban számolt APP_ID-val (Wayland: ebből találja meg a KDE az ikont).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

py_value() {
    python3 -c "import sys; sys.path.insert(0, '$PROJECT_DIR'); import version_info as v; print(v.$1)"
}
BUILD_CHANNEL="$(py_value BUILD_CHANNEL)"
VERSION="$(py_value APP_VERSION)"

case "$BUILD_CHANNEL" in
    stable)  PACKAGE_NAME="build-gui";          DISPLAY_NAME="Build & Backup"
             APP_ID="hu.szabogergely.BuildGui" ;;
    preview) PACKAGE_NAME="build-gui-preview";  DISPLAY_NAME="Build & Backup (előzetes)"
             APP_ID="hu.szabogergely.BuildGuiPreview" ;;
    *)
        echo "Hiba: .deb csomag csak 'stable' vagy 'preview' BUILD_CHANNEL-ből építhető (kapott: $BUILD_CHANNEL)." >&2
        exit 1
        ;;
esac

BUILD_DIR="$SCRIPT_DIR/build"
DIST_DIR="$SCRIPT_DIR/dist"
PKG="$BUILD_DIR/package"
APP_DIR="$PKG/usr/share/$PACKAGE_NAME"

echo "Projekt könyvtár: $PROJECT_DIR/"
echo "Build csatorna: $BUILD_CHANNEL"
echo "Csomag neve: $PACKAGE_NAME"
echo "Verzió: $VERSION"
echo "App azonosító: $APP_ID"

rm -rf "$BUILD_DIR"
mkdir -p "$PKG/DEBIAN" "$APP_DIR" "$PKG/usr/bin" "$PKG/usr/share/applications" \
         "$PKG/usr/share/doc/$PACKAGE_NAME" "$DIST_DIR"
rm -f "$DIST_DIR"/*.deb

# --- program ---
cp -a "$PROJECT_DIR/main.py" "$PROJECT_DIR/version_info.py" "$PROJECT_DIR/build-generic-deb.sh" "$APP_DIR/"
cp -a "$PROJECT_DIR/buildgui" "$APP_DIR/"
cp -a "$PROJECT_DIR/assets" "$APP_DIR/"
cp -a "$PROJECT_DIR/README.md" "$PKG/usr/share/doc/$PACKAGE_NAME/README.md"

# --- ikonok (hicolor) ---
for f in "$PROJECT_DIR"/assets/icons/build-gui_*.png; do
    size="$(basename "$f" .png)"; size="${size#build-gui_}"
    mkdir -p "$PKG/usr/share/icons/hicolor/${size}x${size}/apps"
    cp "$f" "$PKG/usr/share/icons/hicolor/${size}x${size}/apps/$APP_ID.png"
done

# --- indító parancs ---
cat > "$PKG/usr/bin/$PACKAGE_NAME" <<EOF_BIN
#!/usr/bin/env bash
exec python3 /usr/share/$PACKAGE_NAME/main.py "\$@"
EOF_BIN

# --- menübejegyzés (KDE: Fejlesztőeszközök) ---
cat > "$PKG/usr/share/applications/$APP_ID.desktop" <<EOF_DESK
[Desktop Entry]
Type=Application
Name=$DISPLAY_NAME
GenericName=Deb-csomag készítő és mentés
GenericName[hu]=Deb-csomag készítő és mentés
Comment=.deb csomag készítése és biztonsági mentés a Projects-helyi projektjeihez
Comment[hu]=.deb csomag készítése és biztonsági mentés a Projects-helyi projektjeihez
Exec=$PACKAGE_NAME
Icon=$APP_ID
Terminal=false
StartupNotify=true
Categories=Development;Building;Qt;
Keywords=build;deb;csomag;package;backup;mentés;
EOF_DESK

# --- control ---
cat > "$PKG/DEBIAN/control" <<EOF_CTRL
Package: $PACKAGE_NAME
Version: $VERSION
Section: devel
Priority: optional
Architecture: all
Depends: python3, python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets
Recommends: git, rsync
Maintainer: Szabó Gergely <szabogergely26@gmail.com>
Description: Build & Backup – .deb készítő és mentő a Projects-helyi projektjeihez
 Grafikus felület: projektekből (git-ágak commitolt állapotából) .deb csomagot
 készít, és biztonsági mentést készít a venv mappák nélkül.
EOF_CTRL

find "$PKG" -type d -name "__pycache__" -prune -exec rm -rf {} +
find "$PKG" -type f -name "*.pyc" -delete

# Egységes jogosultságok - a chmod-ok MINDIG utoljára, a dpkg-deb előtt.
find "$PKG" -type d -exec chmod 755 {} \;
find "$PKG" -type f -exec chmod 644 {} \;
chmod 755 "$PKG/usr/bin/$PACKAGE_NAME"

OUTPUT_FILE="$DIST_DIR/$PACKAGE_NAME.deb"
dpkg-deb --root-owner-group -Zgzip --build "$PKG" "$OUTPUT_FILE"

echo
echo "Elkészült:"
echo "$OUTPUT_FILE"
