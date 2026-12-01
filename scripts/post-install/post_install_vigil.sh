#!/usr/bin/bash
set -euo pipefail

script_directory=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
. "$script_directory/../lib/vigil-terminal.sh"
. "$script_directory/../lib/vigil-launchers.sh"
vigil_maintenance_choose_language
requirements="$script_directory/requirements.txt"
mapfile -t packages < <(awk 'NF && $1 !~ /^#/ { print $1 }' "$requirements")
if [ "${#packages[@]}" -eq 0 ]; then
    echo "$(vigil_text "Liste APT absente ou vide : $requirements" "Missing or empty APT list: $requirements")" >&2
    exit 1
fi
skip_update=0
case "${1:-}" in
    --dry-run)
        printf 'APT :'
        printf ' %s' "${packages[@]}"
        printf '\n%s\n' "$(vigil_text 'Le post-install prépare /opt/vigil/.venv, les zones, les lanceurs, udev et AppArmor si présent.' 'Post-install prepares /opt/vigil/.venv, mount zones, launchers, udev and AppArmor when available.')"
        printf '%s\n' "$(vigil_text 'Analyseurs antivirus facultatifs : PDFiD et osslsigncode via APT si disponibles ; yara-python, oletools et LnkParse3 dans le venv.' 'Optional antivirus analyzers: PDFiD and osslsigncode via APT if available; yara-python, oletools and LnkParse3 in the venv.')"
        exit 0 ;;
    --skip-apt-update) skip_update=1 ;;
    '') ;;
    *) echo "Usage: $0 [--dry-run|--skip-apt-update]" >&2; exit 2 ;;
esac
if [ "$EUID" -eq 0 ]; then
    echo "$(vigil_text "Démarrez le post-install depuis la session de l'opérateur, avec sudo interactif." "Run post-install from the operator session with interactive sudo.")"
    exit 1
fi
if [ "$script_directory" != /opt/vigil/scripts/post-install ]; then
    echo "$(vigil_text "Installez le dépôt dans /opt/vigil avant le post-install." "Install the repository in /opt/vigil before post-install.")" >&2
    exit 1
fi
case "$(python3 -c 'import sys; print(int(sys.version_info >= (3, 11)))')" in
    1) ;;
    *) echo "$(vigil_text "Python 3.11 minimum est requis." "Python 3.11 or later is required.")" >&2; exit 1 ;;
esac
vigil_launchers_preflight /opt/vigil /usr/local/bin /usr/bin /usr/share/applications/vigil.desktop
sudo -v
vigil_maintenance_start install 7 "$(vigil_text 'Vigil · Installation' 'Vigil · Installation')"
trap 'vigil_maintenance_exit "$?"' EXIT
vigil_maintenance_step "$(vigil_text 'Contrôles système' 'System checks')"
if sudo test -e /etc/sudoers.d/vigil; then
    echo "$(vigil_text "Règle sudoers Vigil existante : faites-la examiner et retirer par l'administrateur." "Existing Vigil sudoers rule: have an administrator review and remove it.")"
    echo "$(vigil_text 'Voir https://gvte-kali.github.io/vigil/fr/installation/#reprendre-le-post-install' 'See https://gvte-kali.github.io/vigil/en/installation/#resume-installation')"
    exit 1
fi
check_vigil_zones_unmounted() {
    local targets
    if ! targets=$(findmnt -rn -o TARGET); then
        echo "$(vigil_text "Impossible de vérifier les montages avant maintenance." "Unable to check mounts before maintenance.")" >&2
        return 1
    fi
    if awk '$0 ~ "^/(investigation|stockage)(/|$)" { found=1 } END { exit !found }' <<< "$targets"; then
        echo "$(vigil_text "Démontez les supports des zones Vigil avant la maintenance." "Unmount media from Vigil zones before maintenance.")" >&2
        return 1
    fi
}
check_vigil_zones_unmounted

if [ ! -w /opt/vigil ] || [ ! -w /opt/vigil/data ] || [ ! -w /opt/vigil/logs ] || [ ! -w /opt/vigil/rapports ]; then
    echo "$(vigil_text "Faites préparer les répertoires de données par l'administrateur." "Have an administrator prepare the data directories.")"
    echo "$(vigil_text 'Voir https://gvte-kali.github.io/vigil/fr/development/phase-01-transition/' 'See https://gvte-kali.github.io/vigil/en/development/phase-01-transition/')"
    exit 1
fi

# Keep a record of packages newly installed during the APT transaction.
manifest=/opt/vigil/data/apt-installed-by-vigil.txt
apt_snapshot() {
    dpkg-query -W -f='${db:Status-Abbrev} ${binary:Package}\n' |
        awk '$1 == "ii" { print $2 }' | LC_ALL=C sort -u
}
apt_work=$(mktemp -d)
trap 'status=$?; rm -rf -- "$apt_work"; vigil_maintenance_exit "$status"' EXIT
vigil_maintenance_step "$(vigil_text 'Dépôts et dépendances' 'Repositories and dependencies')"
if (( ! skip_update )); then vigil_maintenance_run sudo apt-get update; fi
missing=()
for pkg in "${packages[@]}"; do
    if [[ $(dpkg-query -W -f='${db:Status-Abbrev}' "$pkg" 2>/dev/null || :) != ii* ]]; then missing+=("$pkg"); fi
done
if ((${#missing[@]})); then vigil_maintenance_run sudo apt-get -s install -- "${missing[@]}"; fi
apt_snapshot > "$apt_work/before"
apt_status=0
if ((${#missing[@]})); then vigil_maintenance_run sudo apt-get install -y -- "${missing[@]}" || apt_status=$?; fi
apt_snapshot > "$apt_work/after"
LC_ALL=C comm -13 "$apt_work/before" "$apt_work/after" > "$apt_work/new"
if [ -f "$manifest" ]; then
    cat "$manifest" >> "$apt_work/new"
fi
LC_ALL=C sort -u "$apt_work/new" > "$apt_work/manifest"
install -m 0600 "$apt_work/manifest" "$manifest"
[ "$apt_status" -eq 0 ] || exit "$apt_status"
. "$script_directory/../lib/vigil-antivirus-packages.sh"
if ! vigil_maintenance_run vigil_antivirus_optional_packages /opt/vigil; then
    echo "$(vigil_text 'Analyseurs PDFiD/Authenticode non disponibles : ils seront signalés comme absents.' 'PDFiD/Authenticode analyzers unavailable; scans will report missing tools.')" >&2
fi

# --- 1. Verifier et creer les repertoires necessaires ---
vigil_maintenance_step "$(vigil_text 'Répertoires et zones' 'Directories and zones')"
if [ -L /investigation ] || { [ -e /investigation ] && [ ! -d /investigation ]; }; then
    echo "$(vigil_text "/investigation doit être un vrai répertoire." "/investigation must be a real directory.")" >&2
    exit 1
fi
if [ -d /investigation ]; then
    investigation_entries=$(sudo find /investigation -mindepth 1 -maxdepth 1 -print -quit)
    if [ -n "$investigation_entries" ]; then
        echo "$(vigil_text "/investigation doit être vide avant de corriger ses permissions." "/investigation must be empty before correcting permissions.")" >&2
        exit 1
    fi
fi
check_vigil_zones_unmounted
sudo install -d -o root -g root -m 0755 /investigation
vigil_maintenance_run sh /opt/vigil/scripts/post-install/prepare-storage.sh
sudo mkdir -p /opt/vigil/{data,scripts,logs,rapports}


# --- 6. Initialiser les logs et données ---
mkdir -p /opt/vigil/data/{config/logo,projects,users,scans,usb}
mkdir -p /opt/vigil/logs
mkdir -p /opt/vigil/rapports
touch /opt/vigil/data/active_user
touch /opt/vigil/data/active_project
touch /opt/vigil/data/usb/whitelist.txt /opt/vigil/data/usb/blacklist.txt

# --- 6.1. Installer Qt dans /opt/vigil ---
vigil_maintenance_step "$(vigil_text 'Environnement Python et Vigil' 'Python environment and Vigil')"
vigil_maintenance_run vigil_install_cli /opt/vigil /usr/local/bin /usr/bin /usr/share/applications/vigil.desktop
. "$script_directory/../lib/vigil-freshclam.sh"
vigil_maintenance_step "$(vigil_text 'ClamAV et AppArmor' 'ClamAV and AppArmor')"
vigil_maintenance_run vigil_prepare_freshclam /opt/vigil/data/state/clamav

# --- 8. Créer le raccourci bureau (item 6 du checklist) ---
vigil_maintenance_step "$(vigil_text 'Raccourcis' 'Shortcuts')"
# Installer l'icône SVG de l'application dans le chemin système des icônes.
# Le nom 'vigil' est référencé par Icon= dans le fichier .desktop ; KDE/Qt
# résolvent le nom vers /usr/share/icons/hicolor/scalable/apps/vigil.svg.
if [ -f /opt/vigil/data/icons/vigil.svg ]; then
    sudo mkdir -p /usr/share/icons/hicolor/scalable/apps
    sudo install -m 0644 /opt/vigil/data/icons/vigil.svg /usr/share/icons/hicolor/scalable/apps/vigil.svg
    sudo gtk-update-icon-cache -f /usr/share/icons/hicolor 2>/dev/null || true
    # Forcer le cache d'icônes GTK au cas ou la commande est absente (KDE).
    sudo touch /usr/share/icons/hicolor
    VIGIL_ICON="vigil"
else
    echo "$(vigil_text '⚠️  /opt/vigil/data/icons/vigil.svg introuvable — icône générique utilisée.' '⚠️  /opt/vigil/data/icons/vigil.svg missing — using a generic icon.')"
    VIGIL_ICON="utilities-terminal"
fi
sudo tee /usr/share/applications/vigil.desktop >/dev/null <<DESKTOP_EOF
[Desktop Entry]
Name=Vigil
Comment=Outil d'analyse forensique pour périphériques USB
Exec=/usr/local/bin/vigil-gui
Icon=$VIGIL_ICON
Terminal=false
Type=Application
Categories=Utility;System;
Keywords=forensique;USB;analyse;investigation;
DESKTOP_EOF
vigil_install_desktop_shortcut
sudo update-desktop-database 2>/dev/null || true
# Rafraîchir le menu KDE : sans kbuildsycoca, la nouvelle entrée (et son icône)
# n'apparaît dans le lanceur qu'après la prochaine reconnexion.
if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 --noincremental 2>/dev/null || true
elif command -v kbuildsycoca5 >/dev/null 2>&1; then
    kbuildsycoca5 --noincremental 2>/dev/null || true
fi


# Install the hotplug rule without replaying events for devices already connected.
vigil_maintenance_step "$(vigil_text 'Protection USB et vérification' 'USB protection and checks')"
vigil_maintenance_run sh /opt/vigil/scripts/post-install/install-hotplug.sh
vigil_maintenance_run /opt/vigil/.venv/bin/vigil --version
vigil_maintenance_finish

echo "$(vigil_text 'Installation terminée. Initialisez les signatures depuis Actions rapides.' 'Installation complete. Initialize signatures from Quick actions.')"
echo "$(vigil_text "Inventaire des paquets nouvellement installés : $manifest" "Newly installed package inventory: $manifest")"
