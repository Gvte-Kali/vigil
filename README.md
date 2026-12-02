# Vigil

[Français](#français) · [English](#english) · [Documentation](https://gvte-kali.github.io/vigil/)

## Français

**Vigil** est un environnement Linux d'investigation numérique : triage USB, montage en lecture seule, analyse antivirus ClamAV/YARA, conservation de preuves, SHA-256 et rapports PDF.

**État :** documentation de la branche `main`. GUI Qt utilisable ; TUI Textual testée interactivement sous Parrot OS, validation forensique complète en cours. Les opérations système sont principalement testées sur Debian et dérivés.

**Guides :** [Installation](https://gvte-kali.github.io/vigil/fr/installation/) · [Premiers pas](https://gvte-kali.github.io/vigil/fr/premiers-pas/) · [Fonctions](https://gvte-kali.github.io/vigil/fr/fonctions/) · [Interfaces](https://gvte-kali.github.io/vigil/fr/interfaces/) · [Aide](https://gvte-kali.github.io/vigil/fr/aide/).

```bash
git clone --branch main https://github.com/Gvte-Kali/vigil.git
cd vigil
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop]'
.venv/bin/vigil doctor
.venv/bin/vigil-gui
```

Cette installation utilisateur ne configure pas les protections privilégiées. Pour le poste forensique, suivre le guide d'installation complet. Les protections RO logicielles ne remplacent pas un bloqueur matériel ; un scan négatif n'est pas une certification.

## English

**Vigil** is a Linux digital forensics workspace for USB triage, read-only mounting, ClamAV/YARA antivirus analysis, preserved evidence, SHA-256 checks and PDF reports.

**Status:** documentation follows `main`. Qt GUI is available; Textual TUI was interactively tested on Parrot OS, with complete forensic validation still underway. System operations are mainly tested on Debian-based Linux.

**Guides:** [Installation](https://gvte-kali.github.io/vigil/en/installation/) · [Getting started](https://gvte-kali.github.io/vigil/en/getting-started/) · [Features](https://gvte-kali.github.io/vigil/en/features/) · [Interfaces](https://gvte-kali.github.io/vigil/en/interfaces/) · [Help](https://gvte-kali.github.io/vigil/en/help/).

```bash
git clone --branch main https://github.com/Gvte-Kali/vigil.git
cd vigil
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop]'
.venv/bin/vigil doctor
.venv/bin/vigil-gui
```

This user installation does not set up privileged protection. Use the complete site installation guide for a forensic workstation. Software RO controls do not replace hardware write blocking; a clean scan is not a certification.

## Development

- Repository: [Gvte-Kali/vigil](https://github.com/Gvte-Kali/vigil)
- [Technical reference FR](https://gvte-kali.github.io/vigil/fr/aide/developpement/) / [EN](https://gvte-kali.github.io/vigil/en/help/development/)
- License: [GNU GPL v3](LICENSE)
