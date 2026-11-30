#!/usr/bin/bash
# Optional Debian/Parrot antivirus tools; never remove existing system packages.
# Sourced by the initial installer and by the site update command.
vigil_antivirus_optional_packages() {
    local site="${1:-/opt/vigil}"
    local manifest="$site/data/apt-installed-by-vigil.txt"
    local package result status=0 work
    local -a install_packages=()
    local -a wanted=(pdfid osslsigncode)

    if ! command -v dpkg-query >/dev/null 2>&1 ||
       ! command -v apt-get >/dev/null 2>&1 ||
       ! command -v apt-cache >/dev/null 2>&1; then
        printf '%s\n' 'Vigil: APT absent, optional system analyzers skipped / APT unavailable.' >&2
        return 0
    fi
    if [[ ! -f "$manifest" || -L "$manifest" || ! -d "$site/data" || -L "$site/data" ]]; then
        printf '%s\n' 'Vigil: manifeste APT manquant ou non sûr / unsafe or missing APT inventory.' >&2
        return 1
    fi
    for package in "${wanted[@]}"; do
        if [[ $(dpkg-query -W -f='${db:Status-Abbrev}' -- "$package" 2>/dev/null || :) == ii* ]]; then
            printf 'Vigil: %s : already installed / déjà présent\n' "$package"
            continue
        fi
        if apt-cache show -- "$package" >/dev/null 2>&1; then
            install_packages+=("$package")
        else
            printf 'Vigil: %s : unavailable in configured APT repositories / indisponible\n' "$package" >&2
        fi
    done
    ((${#install_packages[@]})) || return 0

    # Simulation must never propose removing unrelated software.
    if ! result=$(LC_ALL=C apt-get -s install --no-install-recommends -- "${install_packages[@]}"); then
        printf '%s\n' 'Vigil: optional APT simulation failed / échec de simulation APT.' >&2
        return 1
    fi
    if grep -Eq '^Remv ' <<< "$result"; then
        printf '%s\n' 'Vigil: optional APT transaction would remove packages / suppression APT refusée.' >&2
        return 1
    fi

    work=$(mktemp -d "$site/data/.antivirus-apt.XXXXXXXX") || return 1
    _vigil_av_snapshot() {
        dpkg-query -W -f='${db:Status-Abbrev} ${binary:Package}\n' |
            awk '$1 == "ii" { print $2 }' | LC_ALL=C sort -u
    }
    if ! _vigil_av_snapshot > "$work/before"; then
        rm -rf -- "$work"
        return 1
    fi
    printf 'Vigil: optional APT analyzers / analyseurs APT : %s\n' "${install_packages[*]}"
    sudo apt-get install -y --no-install-recommends -- "${install_packages[@]}" || status=$?
    if ! _vigil_av_snapshot > "$work/after"; then
        rm -rf -- "$work"
        return 1
    fi
    # Record only newly installed packages (including dependencies), never
    # packages already present before this transaction.
    LC_ALL=C comm -13 "$work/before" "$work/after" > "$work/new"
    cat -- "$manifest" "$work/new" | LC_ALL=C sort -u > "$work/combined"
    chmod 0600 "$work/combined"
    if [[ -L "$manifest" || ! -f "$manifest" ]] ||
       ! mv -fT -- "$work/combined" "$manifest"; then
        rm -rf -- "$work"
        return 1
    fi
    rm -rf -- "$work"
    return "$status"
}
