#!/bin/bash
# Fabrique l'image EvinTechGO.iso. À lancer en root sur Debian (trixie) avec live-build,
# ce que fait le workflow GitHub « EvinTechGO ».
set -euo pipefail

ICI="$(cd "$(dirname "$0")" && pwd)"
VERSION="$(cat "$ICI/VERSION")"
TRAVAIL="${TRAVAIL:-/tmp/evintechgo-os}"
SORTIE="${SORTIE:-$ICI/sortie}"

rm -rf "$TRAVAIL"
mkdir -p "$TRAVAIL" "$SORTIE"
cd "$TRAVAIL"

lb config \
  --mode debian \
  --distribution trixie \
  --archive-areas "main contrib non-free non-free-firmware" \
  --architectures amd64 \
  --linux-flavours amd64 \
  --binary-images iso-hybrid \
  --bootloaders "grub-efi,syslinux" \
  --debian-installer none \
  --apt-recommends false \
  --firmware-chroot true \
  --firmware-binary false \
  --memtest none \
  --iso-application "EvinTechGO" \
  --iso-publisher "EVINTERTECH" \
  --iso-volume "EVINTECHGO" \
  --bootappend-live "boot=live components quiet splash locales=fr_FR.UTF-8 keyboard-layouts=fr timezone=Africa/Conakry username=evintechgo hostname=evintechgo"

# Paquets, fichiers du système, scripts de fabrication
cp "$ICI/paquets.list" config/package-lists/evintechgo.list.chroot
cp -a "$ICI/racine/." config/includes.chroot/
mkdir -p config/includes.chroot/opt/evintechgo/centre
cp "$ICI"/centre/*.py config/includes.chroot/opt/evintechgo/centre/
echo "$VERSION" > config/includes.chroot/etc/evintechgo-version
cp "$ICI"/hooks/*.hook.chroot config/hooks/normal/

# Menu de démarrage de l'ISO aux couleurs EVINTERTECH (grep sans résultat ne doit pas arrêter la fabrication)
cp -a /usr/share/live/build/bootloaders config/
find config/bootloaders -name 'splash.png' -exec cp "$ICI/racine/usr/share/evintechgo/splash.png" {} \;
{ grep -rlZ "Live system" config/bootloaders || true; } | xargs -0 -r sed -i 's/Live system/EvinTechGO/g'
{ grep -rlZ "Debian GNU/Linux" config/bootloaders || true; } | xargs -0 -r sed -i 's#Debian GNU/Linux#EvinTechGO#g'
{ grep -rlZ "^timeout " config/bootloaders || true; } | xargs -0 -r sed -i 's/^timeout .*/timeout 30/'
{ grep -rlZ "set timeout=" config/bootloaders || true; } | xargs -0 -r sed -i 's/set timeout=.*/set timeout=3/'

lb build 2>&1 | tee "$SORTIE/fabrication.log"

ISO="$(ls -1 "$TRAVAIL"/*.iso | head -n1)"
mv "$ISO" "$SORTIE/EvinTechGO.iso"
(cd "$SORTIE" && sha256sum EvinTechGO.iso > EvinTechGO.iso.sha256)
echo "Image prête : $SORTIE/EvinTechGO.iso ($(du -h "$SORTIE/EvinTechGO.iso" | cut -f1))"
