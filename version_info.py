"""Egyetlen közös forrás a Build & Backup verziójához és kiadási csatornájához.

Ezt a fájlt kell módosítani kiadáskor / ágváltáskor. A névjegy (Súgó → Névjegy)
és az általános csomagoló (build-generic-deb.sh, az APP_VERSION sort olvassa)
innen veszi a verziót - máshol NE írd át kézzel.

Új nagy funkció / átalakítás:       0.1.0 --> 1.1.0  - major
Kisebb újítás / bővítés:            0.1.0 --> 0.2.0  - minor
Javítás / apró finomítás:           0.1.0 --> 0.1.1  - patch
"""

APP_VERSION = "0.1.2"

# Ágváltáskor csak az alábbi sort kell átírni (main: stable, preview, dev):

BUILD_CHANNEL = "preview"  # "dev" | "preview" | "stable"
