#!/usr/bin/env python3
"""Générateur PDF commun pour tous les rapports d'analyse Vigil.

Trame standardisée : page d'accueil identique (entité / établissement /
adresse / téléphone / email / logo + utilisateur + projet + date), en-tête de
page (bandeau accent + titre du rapport) et pied de page numéroté. Chaque type
d'analyse n'apporte que sa section de résultats via un fichier JSON (ou un log
pour ClamAV) et un identifiant de rapport ``--kind``.

Usage :
    vigil_pdf.py --kind images|videos|clamav \
        --json <resultat.json>  (images, videos)
        --log  <scan.log>        (clamav) \
        --user "..." --project "..." --dir <dossier_rapports> \
        [--action "..."] [--options "..."] [--comment "..."] [--config-dir "..."]

La charte graphique (couleurs, polices, tableaux) est définie une seule fois
ici. Les informations de l'entité sont lues depuis la configuration statique.
"""

import argparse
from functools import wraps
from inspect import signature
from threading import RLock
import json
import os
import re
import tempfile
from itertools import count
from pathlib import Path
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor, white
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph as _ReportParagraph, Spacer, Table as _ReportTable, TableStyle, PageBreak, Image, KeepTogether,
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.platypus.flowables import HRFlowable
from reportlab.pdfgen import canvas as _canvas
from reportlab.graphics import renderPDF
from reportlab.graphics.shapes import Drawing, Line, Rect
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfdoc import PDFObjectReference

# Native scripts can run with system Python, outside the installed package.
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vigil.av_correlation import clamav_detection, correlated_files, engine_name, recorded_indicators
from vigil.progress import safe
from vigil.entity import FIELDS, data_directory
from vigil.report_settings import effective_language, read_system_config, report_language_scope

from reportlab.pdfbase.ttfonts import TTFont


class Table(_ReportTable):
    """Split tall rows when a complete row cannot fit on a page."""
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("splitInRow", 1)
        super().__init__(*args, **kwargs)


def _pdf_fonts():
    """Use embedded Unicode fonts available on the host, with PDF base fonts as fallback."""
    root = Path("/usr/share/fonts/truetype/dejavu")
    faces = ("Sans", "Sans-Bold", "SansMono")
    if all((root / f"DejaVu{face}.ttf").is_file() for face in faces):
        for face in faces:
            pdfmetrics.registerFont(TTFont(f"Vigil-{face}", str(root / f"DejaVu{face}.ttf")))
        pdfmetrics.registerFontFamily("Vigil-Sans", normal="Vigil-Sans", bold="Vigil-Sans-Bold")
        pdfmetrics.registerFontFamily("Vigil-SansMono", normal="Vigil-SansMono", bold="Vigil-SansMono")
        return "Vigil-Sans", "Vigil-Sans-Bold", "Vigil-SansMono"
    return "Helvetica", "Helvetica-Bold", "Courier"


BODY_FONT, BOLD_FONT, MONO_FONT = _pdf_fonts()
CONTENT = 165 * mm


# --------------------------------------------------------------------------- #
#  Numerotation des pages : Page X / Y
# --------------------------------------------------------------------------- #

class NumberedCanvas(_canvas.Canvas):
    """Canvas a deux passes : reporte le nombre total de pages puis dessine
    le pied de page 'Page X / Y' sur chaque page."""

    def __init__(self, *args, **kwargs):
        kwargs["lang"] = effective_language()
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def bookmarkPage(self, key, *args, **kwargs):
        destination = super().bookmarkPage(key, *args, **kwargs)
        # Pages are registered only when the buffered canvas is replayed.
        destination.setPage(PDFObjectReference(f"Page{self._pageNumber}"))
        return destination

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_number(total)
            super().showPage()
        super().save()

    def _draw_page_number(self, total):
        width, height = A4
        self.setFillColor(white)
        self.setFont(BODY_FONT, 8)
        self.drawRightString(width - 20 * mm, 9 * mm,
                             f"Page {self._pageNumber} / {total}")


# --------------------------------------------------------------------------- #
#  Charte graphique commune
# --------------------------------------------------------------------------- #

COLOR_ACCENT = HexColor("#08758A")
COLOR_DARK = HexColor("#17232E")
COLOR_DANGER = HexColor("#A32239")
COLOR_DANGER_BG = HexColor("#fdf0ee")
COLOR_SUCCESS = HexColor("#216148")
COLOR_SUCCESS_BG = HexColor("#eafaf1")
COLOR_GREY = HexColor("#465562")
COLOR_LIGHT = HexColor("#eff5f6")
COLOR_BORDER = HexColor("#bac8ce")
COLOR_ROW_ALT = HexColor("#f5f8f9")
QUALIFICATION_COLORS = {"threat": COLOR_DANGER, "suspicious": HexColor("#855600"),
                        "uninspected": HexColor("#52647A"), "informational": HexColor("#2459A6")}
QUALIFICATION_BACKGROUNDS = {"threat": HexColor("#FCE7EA"), "suspicious": HexColor("#FFF0D0"),
                             "uninspected": HexColor("#E8EDF4"), "informational": HexColor("#E6EFFC")}
QUALIFICATION_ORDER = {"threat": 0, "suspicious": 1, "uninspected": 2, "informational": 3}


REPORT_META = {
    "images": {
        "title": "Rapport d'analyse des fichiers image",
        "header": "Rapport d'analyse des fichiers image",
        "doc_title": "Rapport d'analyse des fichiers image - Vigil",
        "doc_subject": "Rapport d'analyse des fichiers image",
        "fname_prefix": "rapport_images",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés concernent "
            "l'extraction et le classement des fichiers image détectés sur le "
            "périphérique analysé."
        ),
    },
    "videos": {
        "title": "Rapport d'analyse des fichiers vidéo",
        "header": "Rapport d'analyse des fichiers vidéo",
        "doc_title": "Rapport d'analyse des fichiers vidéo - Vigil",
        "doc_subject": "Rapport d'analyse des fichiers vidéo",
        "fname_prefix": "rapport_videos",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés concernent "
            "l'extraction et le classement des fichiers vidéo détectés sur le "
            "périphérique analysé."
        ),
    },
    "audio": {
        "title": "Rapport d'analyse des fichiers audio",
        "header": "Rapport d'analyse des fichiers audio",
        "doc_title": "Rapport d'analyse des fichiers audio - Vigil",
        "doc_subject": "Rapport d'analyse des fichiers audio",
        "fname_prefix": "rapport_audio",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés concernent "
            "l'extraction et le classement des fichiers audio détectés sur le "
            "périphérique analysé."
        ),
    },
    "office": {
        "title": "Rapport d'analyse des fichiers bureautiques",
        "header": "Rapport d'analyse des fichiers bureautiques",
        "doc_title": "Rapport d'analyse des fichiers bureautiques - Vigil",
        "doc_subject": "Rapport d'analyse des fichiers bureautiques",
        "fname_prefix": "rapport_office",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés concernent "
            "l'extraction et le classement des fichiers bureautiques détectés "
            "sur le périphérique analysé."
        ),
    },
    "archives": {
        "title": "Rapport d'analyse des fichiers archives",
        "header": "Rapport d'analyse des fichiers archives",
        "doc_title": "Rapport d'analyse des fichiers archives - Vigil",
        "doc_subject": "Rapport d'analyse des fichiers archives",
        "fname_prefix": "rapport_archives",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés concernent "
            "l'extraction des fichiers archives (zip, 7z, rar, tar, etc.) "
            "détectés sur le périphérique analysé."
        ),
    },
    "crypto": {
        "title": "Rapport d'analyse des fichiers verrouillés",
        "header": "Rapport d'analyse des fichiers verrouillés",
        "doc_title": "Rapport d'analyse des fichiers verrouillés - Vigil",
        "doc_subject": "Rapport d'analyse des fichiers verrouillés",
        "fname_prefix": "rapport_crypto",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés concernent les "
            "fichiers protégés par mot de passe ou chiffrés, détectés parmi "
            "les archives et documents du périphérique analysé."
        ),
    },
    "entropy": {
        "title": "Rapport d'analyse des fichiers à forte entropie",
        "header": "Rapport d'analyse des fichiers à forte entropie",
        "doc_title": "Rapport d'analyse des fichiers à forte entropie - Vigil",
        "doc_subject": "Rapport d'analyse des fichiers à forte entropie",
        "fname_prefix": "rapport_entropy",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés concernent les "
            "fichiers à forte entropie (contenu hautement aléatoire, chiffré "
            "ou compressé) détectés sur le périphérique analysé."
        ),
    },
    "formataudit": {
        "title": "Rapport d'audit de format (extensions trompeuses)",
        "header": "Rapport d'audit de format",
        "doc_title": "Rapport d'audit de format - Vigil",
        "doc_subject": "Audit des extensions trompeuses et contenu caché",
        "fname_prefix": "rapport_formataudit",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Il présente l'audit ciblé du contenu "
            "des fichiers dont l'extension ne correspond pas au format réel "
            "(exécutable renommé, archive déguisée...) et des fichiers à "
            "forte entropie, via signatures forensiques locales et binwalk."
        ),
    },
    "bigfiles": {
        "title": "Rapport d'analyse des fichiers volumineux",
        "header": "Rapport d'analyse des fichiers volumineux",
        "doc_title": "Rapport d'analyse des fichiers volumineux - Vigil",
        "doc_subject": "Rapport d'analyse des fichiers volumineux",
        "fname_prefix": "rapport_bigfiles",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés concernent les "
            "fichiers volumineux et les fichiers creux (octets nuls) détectés "
            "sur le périphérique analysé."
        ),
    },
    "clamav": {
        "title": "Rapport d'analyse antivirus",
        "header": "Rapport d'analyse antivirus",
        "doc_title": "Rapport d'analyse antivirus - Vigil",
        "doc_subject": "Rapport de scan antivirus ClamAV",
        "fname_prefix": "rapport_clamav",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Les résultats présentés sont basés sur "
            "les signatures virales ClamAV disponibles au moment du scan."
        ),
    },
    "usbhid": {
        "title": "Rapport de triage USB (détection Rubber Ducky)",
        "header": "Rapport de triage USB (détection Rubber Ducky)",
        "doc_title": "Rapport de triage USB - Vigil",
        "doc_subject": "Détection de périphériques USB à interface clavier (HID)",
        "fname_prefix": "rapport_usbhid",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Il présente le résultat du triage des "
            "périphériques USB apparus entre la baseline (périphériques "
            "débranchés) et le branchement des périphériques à analyser. "
            "Un périphérique se présentant avec une interface clavier (HID) "
            "est signalé comme potentiellement malveillant (type Rubber "
            "Ducky) : ses frappes sont bloquées et il n'est pas proposé au "
            "montage."
        ),
    },
    "census": {
        "title": "Rapport de recensement des fichiers",
        "header": "Rapport de recensement des fichiers",
        "doc_title": "Rapport de recensement des fichiers - Vigil",
        "doc_subject": "Rapport de recensement et dédoublonnage des fichiers",
        "fname_prefix": "rapport_census",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Il présente l'inventaire intégral et "
            "neutre des fichiers présents sur le périphérique analysé, le "
            "marquage des doublons (conservés, non jetés) et le filtrage "
            "checksafe à partir des bases externes fournies par l'autorité. "
            "La base SQLite associée (dans le dossier du projet) est signée "
            "en SHA-256 comme livrable forensique."
        ),
    },
    "custody": {
        "title": "Cha\u00eene de custody (journal des actions)",
        "header": "Cha\u00eene de custody",
        "doc_title": "Cha\u00eene de custody - Vigil",
        "doc_subject": "Journal des actions de la chasse",
        "fname_prefix": "rapport_custody",
        "footer_desc": (
            "Journal chronologique des actions effectu\u00e9es pendant la "
            "recherche de menaces (montage, analyses, d\u00e9montage)."
        ),
    },
    "multi": {
        "title": "Rapport d'analyse forensique consolidé",
        "header": "Rapport consolidé",
        "doc_title": "Rapport d'analyse forensique consolidé - Vigil",
        "doc_subject": "Rapport consolidé multi-analyses",
        "fname_prefix": "rapport_multi",
        "footer_desc": (
            "Ce rapport a été généré automatiquement par Vigil, plateforme "
            "d'analyse forensique USB. Il consolide en un seul document les "
            "résultats des analyses sélectionnées, exécutées en chaîne sur le "
            "périphérique analysé."
        ),
    },
}


# Translations apply to report presentation, never to collected evidence or raw logs.
_EN_LABELS = {
    'Signature détectée / qualification': 'Detected signature / classification',
    'Chaque fichier ciblé est analysé par contenu : entropie (données chiffrées ou compressées qui se déguisent), signatures forensiques locales (identification du vrai format indépendamment du nom) et binwalk ciblé (contenu embarqué ou concaténé après la fin officielle du fichier).': 'Each targeted file is analyzed by content: entropy (disguised encrypted or compressed data), local forensic signatures (actual format regardless of name), and targeted binwalk checks (embedded or appended content).',
    "Journal chronologique des actions de la chasse (montage, analyses, démontage). Chaque action est horodatée et associée à l'opérateur.": 'Chronological record of the threat hunt (mounting, analyses, unmounting). Each action is timestamped and associated with its operator.',
    "La procédure oppose deux instantanés de l'état USB du poste d'analyse : un premier scan effectué périphériques débranchés (baseline), puis un second scan effectué après le branchement des périphériques à analyser. Tout périphérique apparu entre les deux est examiné au niveau de ses descripteurs USB. Une interface de classe HID (bInterfaceClass = 03) de sous-classe clavier (bInterfaceSubClass = 01) sur un périphérique censé être un stockage est l'indicateur d'un périphérique de type Rubber Ducky : ses frappes sont bloquées (déliaison du driver usbhid) et il n'est pas proposé au montage.": "The procedure compares two snapshots of the workstation's USB state: one before connecting the devices (baseline) and another after connection. Newly detected devices are inspected at the USB descriptor level. A keyboard HID interface (class 03, subclass 01) on a device expected to provide storage indicates a potential Rubber Ducky. Its keystrokes are blocked by unbinding the usbhid driver, and the device is excluded from mounting.",
    'Chemin de partition, signature SHA-256, taille, date de modification et type MIME de chaque fichier analysé.': 'Partition path, SHA-256 digest, size, modification date and MIME type of each analyzed file.',
    'Chemin de partition, signature SHA-256, taille, date de modification et extension de chaque fichier analysé.': 'Partition path, SHA-256 digest, size, modification date and extension of each analyzed file.',
    'Chemin de partition, signature SHA-256, taille, date de modification et type MIME de chaque fichier confirmé comme verrouillé (protégé par mot de passe ou chiffré).': 'Partition path, SHA-256 digest, size, modification date and MIME type of each file confirmed to be locked (password-protected or encrypted).',
    "Fichiers dont l'extension ment sur le contenu ou présentant des données à forte entropie. Priorité d'analyse pour l'opérateur.": 'Files with misleading extensions or high-entropy content. Prioritize these files for review.',
    "Aucune base externe trouvée dans /stockage : checksafe ne filtre rien. C'est le comportement attendu et documenté dans le rapport.": 'No external database was found in /stockage. The checksafe filter excluded no files.',
    "L'inventaire détaillé de chaque fichier (chemin relatif, hash SHA-256, taille, dates mtime/atime/ctime/btime, type MIME, extension, mode/uid/gid, marquage des doublons et filtrage checksafe) est stocké dans la base SQLite et l'export TSV du dossier du projet, livrables forensiques signés ci-dessus.": 'The signed SQLite database and TSV export in the case folder contain the detailed inventory: relative paths, SHA-256 digests, sizes, mtime/atime/ctime/btime dates, MIME types, extensions, mode/UID/GID, duplicate markers and checksafe filtering.',
    "Aucun projet actif : la base SQLite et l'export TSV n'ont pas été écrits. L'inventaire détaillé de chaque fichier (chemin, hash SHA-256, taille, dates, type MIME, marquage des doublons) n'est donc pas disponible ; relancez le recensement avec un projet actif pour générer la base SQLite.": 'No active case. The SQLite database and TSV export were not written, so a detailed file inventory (paths, SHA-256 digests, sizes, dates and MIME types) is unavailable. Run the census with an active case to generate the SQLite database.',
    "Chaque fichier dupliqué est conservé dans l'inventaire. Le détail des groupes et de leurs emplacements figure dans la base SQLite et l'export TSV du dossier du projet.": 'Every duplicate is retained in the inventory. The SQLite database and TSV export in the case folder list the duplicate groups and their locations.',
    'Descripteurs USB de chaque périphérique détecté entre la baseline et le scan post-branchement. La colonne « Interface clavier » indique si le périphérique expose une interface HID de sous-classe clavier.': 'USB descriptors for each device detected between baseline and the post-connection scan. The Keyboard interface column indicates whether the device exposes a keyboard HID interface.',
    'Alertes ClamAV enregistrées': 'Recorded ClamAV alerts',
    "Aucune extension trompeuse détectée : pour chaque fichier dont l'extension est connue, le format réel du contenu correspond à l'extension annoncée.": 'No misleading extensions were found. Each recognized extension matched the actual file format.',
    'COUVERTURE INCOMPLÈTE — archives chiffrées': 'INCOMPLETE COVERAGE — encrypted archives',
    "Entité": "Organization",
    "Établissement": "Establishment",
    "Adresse": "Address",
    "Téléphone": "Phone",
    "Utilisateur": "Operator",
    "Projet": "Case",
    "Date de l'analyse": "Analysis date",
    "(non configurée)": "(not configured)",
    "(non renseigné)": "(not specified)",
    "(sans projet)": "(no case)",
    "(inconnue)": "(unknown)",
    "(inconnu)": "(unknown)",
    "(absent)": "(missing)",
    "(échec)": "(failed)",
    "(non disponible)": "(unavailable)",
    "Commentaire": "Comment",
    "Validation du rapport": "Report validation",
    "Nom :": "Name:",
    "Date :": "Date:",
    "Signature": "Signature",
    "Identification": "Identification",
    "Résultat de l'analyse": "Analysis results",
    "Répartition par type MIME": "Breakdown by MIME type",
    "Aucune donnée de répartition disponible.": "No breakdown data is available.",
    "Type MIME": "MIME type",
    "Taille": "Size",
    "Date modif.": "Modified",
    "Chemin": "Path",
    "Chemin du fichier": "File path",
    "Chemin relatif": "Relative path",
    "Nombre de fichiers": "File count",
    "Fichiers": "Files",
    "Dossier": "Directory",
    "Extension": "Extension",
    "Format": "Format",
    "Catégorie": "Category",
    "Statut": "Status",
    "SCAN TERMINÉ": "SCAN COMPLETE",
    "SCAN INCOMPLET": "SCAN INCOMPLETE",
    "ÉCHEC DU SCAN": "SCAN FAILED",
    "Détail": "Details",
    "Horodatage": "Timestamp",
    "Opérateur": "Operator",
    "Fichiers totaux analysés": "Total files analyzed",
    "Fichiers image détectés": "Image files detected",
    "Fichiers vidéo détectés": "Video files detected",
    "Fichiers audio détectés": "Audio files detected",
    "Fichiers bureautiques détectés": "Office files detected",
    "Fichiers archives détectés": "Archive files detected",
    "Fichiers verrouillés détectés": "Locked files detected",
    "Fichiers à forte entropie": "High-entropy files",
    "Fichiers volumineux détectés": "Large files detected",
    "Détection des visages": "Face detection",
    "Visages détectés": "Faces detected",
    "Aucun visage n'a été découvert lors de l'analyse.": "No faces were detected during the analysis.",
    "Métadonnées EXIF": "EXIF metadata",
    "Fichiers avec EXIF": "Files with EXIF",
    "Fichiers sans EXIF": "Files without EXIF",
    "exiftool non disponible : extraction EXIF désactivée.": "exiftool is unavailable: EXIF extraction is disabled.",
    "Liste des fichiers image": "Image file listing",
    "Aucun fichier image trouvé lors de l'analyse.": "No image files found during the analysis.",
    "Métadonnées ffprobe": "ffprobe metadata",
    "Fichiers avec durée extraite": "Files with extracted duration",
    "Fichiers sans durée": "Files without duration",
    "ffprobe non disponible : extraction durée/résolution désactivée.": "ffprobe unavailable: duration/resolution extraction is disabled.",
    "ffprobe non disponible : extraction durée/débit désactivée.": "ffprobe unavailable: duration/bitrate extraction is disabled.",
    "Liste des fichiers vidéo": "Video file listing",
    "Aucun fichier vidéo trouvé lors de l'analyse.": "No video files found during the analysis.",
    "Liste des fichiers audio": "Audio file listing",
    "Aucun fichier audio trouvé lors de l'analyse.": "No audio files found during the analysis.",
    "Tableur": "Spreadsheet",
    "Présentation": "Presentation",
    "Répartition par catégorie": "Breakdown by category",
    "Répartition par format": "Breakdown by format",
    "Aucune donnée de format disponible.": "No format data is available.",
    "Liste des fichiers bureautiques": "Office file listing",
    "Aucun fichier bureautique trouvé lors de l'analyse.": "No office files found during the analysis.",
    "Archives protégées par mot de passe": "Password-protected archives",
    "Archives protégées détectées": "Protected archives detected",
    "7za non disponible : détection de la protection par mot de passe désactivée.": "7za unavailable: password protection detection is disabled.",
    "Liste des fichiers archives": "Archive file listing",
    "Aucun fichier archive trouvé lors de l'analyse.": "No archive files found during the analysis.",
    "Fichiers candidats (archives + documents)": "Candidate files (archives and documents)",
    "Aucun fichier verrouillé : aucune répartition.": "No locked files: no breakdown available.",
    "Méthode de détection": "Detection method",
    "Outil utilisé": "Tool used",
    "7za non disponible : détection limitée à la signature de file.": "7za unavailable: detection is limited to file signatures.",
    "Liste des fichiers verrouillés": "Locked file listing",
    "Aucun fichier verrouillé trouvé lors de l'analyse.": "No locked files found during the analysis.",
    "Paramètres de l'analyse": "Analysis parameters",
    "Candidats (octet-stream >= seuil)": "Candidates (octet-stream >= threshold)",
    "Seuil d'entropie": "Entropy threshold",
    "Taille minimale": "Minimum size",
    "Fichiers alignés (secteur 512 o)": "Aligned files (512-byte sectors)",
    "Méthode de calcul": "Calculation method",
    "zstd non disponible : calcul d'entropie désactivé.": "zstd unavailable: entropy calculation is disabled.",
    "Liste des fichiers à forte entropie": "High-entropy file listing",
    "Aucun fichier à forte entropie trouvé lors de l'analyse.": "No high-entropy files found during the analysis.",
    "Résultat de l'audit": "Audit results",
    "Fichiers ciblés par l'audit": "Files targeted by audit",
    "Extensions trompeuses": "Misleading extensions",
    "Fichiers non audités (limite atteinte)": "Files not audited (limit reached)",
    "Méthode d'audit": "Audit method",
    "Signatures forensiques locales": "Local forensic signatures",
    "Cibles": "Targets",
    "Seuil de forte entropie": "High entropy threshold",
    "extensions trompeuses + octet-stream": "misleading extensions + octet-stream",
    "installé — scan ciblé actif": "installed — targeted scan enabled",
    "non installé — signatures locales uniquement": "not installed — local signatures only",
    "Fichiers audités": "Audited files",
    "Format réel": "Actual format",
    "Entropie": "Entropy",
    "Signatures trouvées": "Signatures found",
    "extension trompeuse": "misleading extension",
    "forte entropie": "high entropy",
    "Aucun fichier suspect détecté : aucune extension trompeuse et aucun octet-stream à forte entropie dans l'index du recensement.": "No suspicious files detected: no misleading extensions or high-entropy octet-stream files in the inventory index.",
    "Fichiers creux (octets nuls)": "Sparse files (zero bytes)",
    "Fichiers non creux": "Non-sparse files",
    "Liste des fichiers volumineux": "Large file listing",
    "Aucun fichier volumineux trouvé lors de l'analyse.": "No large files found during the analysis.",
    "Résultat de la traçabilité": "Chain-of-custody results",
    "Aucun événement de custody enregistré.": "No chain-of-custody events recorded.",
    "Action": "Action",
    "Résultat du recensement": "File inventory results",
    "Fichiers recensés": "Files inventoried",
    "Doublons marqués (conservés)": "Duplicates marked (preserved)",
    "Groupes de doublons": "Duplicate groups",
    "Fichiers sains filtrés (checksafe)": "Known-safe files filtered (checksafe)",
    "Couverture": "Coverage",
    "Filtrage checksafe": "Checksafe filtering",
    "base de noms (files.safe.name)": "filename database (files.safe.name)",
    "base de signatures (files.safe.hash)": "hash database (files.safe.hash)",
    "Base(s) externe(s) utilisée(s)": "External database(s) used",
    "Fichiers retirés comme sains": "Files excluded as known safe",
    "Base SQLite (livrable forensique)": "SQLite database (forensic deliverable)",
    "Chemin de la base": "Database path",
    "Signature SHA-256": "SHA-256 checksum",
    "Export TSV (régénérable)": "TSV export (regenerable)",
    "Doublons (résumé)": "Duplicates (summary)",
    "Fichiers impliqués": "Files involved",
    "Copies redondantes": "Redundant copies",
    "Volume redondant": "Redundant volume",
    "Fichiers par dossier": "Files per directory",
    ". (racine de l'analyse)": ". (analysis root)",
    "Résultat du triage": "Triage results",
    "Périphériques USB avant branchement (baseline)": "USB devices before connection (baseline)",
    "Périphériques USB après branchement": "USB devices after connection",
    "Nouveaux périphériques détectés": "New devices detected",
    "Périphériques avec interface clavier (HID)": "Devices exposing a keyboard interface (HID)",
    "Protégés par l'utilisateur (frappes actives)": "User-allowlisted (keystrokes enabled)",
    "Frappes clavier bloquées (driver usbhid délié)": "Keyboard inputs blocked (usbhid unbound)",
    "Échecs de blocage": "Blocking failures",
    "Périphériques blacklistés bloqués": "Blocked denylisted devices",
    "Périphériques apparus lors du branchement": "Devices detected after connection",
    "Fabricant": "Manufacturer",
    "Produit": "Product",
    "N° de série": "Serial number",
    "Interface clavier": "Keyboard interface",
    "Blacklisté — bloqué": "Denylisted — blocked",
    "Clavier — protégé par l'analyste": "Keyboard — allowlisted by analyst",
    "Clavier — frappes bloquées": "Keyboard — keystrokes blocked",
    "Stockage": "Storage",
    "OUI — clavier détecté": "YES — keyboard detected",
    "Non": "No",
    "Procédure de triage": "Triage procedure",
    "Résultat du scan": "Scan results",
    "SCAN INCOMPLET": "INCOMPLETE SCAN",
    "ÉCHEC DU SCAN": "SCAN FAILED",
    "AUCUNE MENACE DÉTECTÉE": "NO THREATS DETECTED",
    "MENACES DÉTECTÉES": "THREATS DETECTED",
    "Dossiers analysés": "Directories analyzed",
    "Alertes ClamAV brutes": "Raw ClamAV alerts",
    "Alertes de chiffrement": "Encryption alerts",
    "Fichiers avec détection": "Files with detections",
    "Archives chiffrées non inspectées": "Uninspected encrypted archives",
    "Arborescence hiérarchique des dossiers. Chaque compteur indique les fichiers directement présents dans le dossier, sans inclure les sous-dossiers. Les chemins complets restent dans la base SQLite et le TSV.": "Hierarchical folder tree. Each count covers files directly in that folder, excluding subfolders. Full paths remain in the SQLite database and TSV export.",
    "Fichiers scannés": "Files scanned",
    "Fichiers infectés": "Infected files",
    "Dossiers scannés (total)": "Directories scanned (total)",
    "Données analysées": "Data scanned",
    "Durée du scan": "Scan duration",
    "Configuration du scan": "Scan configuration",
    "Action sur infectés": "Action on infected files",
    "aucune": "none",
    "Options clamscan": "clamscan options",
    "défaut": "default",
    "Moteur antivirus": "Antivirus engine",
    "Version ClamAV": "ClamAV version",
    "Signatures connues": "Known signatures",
    "Début du scan": "Scan start",
    "Fin du scan": "Scan end",
    "Résultat par dossier scanné": "Results by scanned directory",
    "Détail des menaces détectées": "Detected threats detail",
    "Signature détectée": "Detected signature",
    "Sommaire": "Table of contents",
    "[ERREUR]": "[ERROR]",
    "Type d'analyse inconnu": "Unknown analysis type",
    "Le scan ne garantit pas l'absence de menaces.": "A scan does not guarantee the absence of threats."
}
_EN_LABELS.update({
    "Je soussigné(e), atteste avoir procédé au scan antivirus documenté dans ce rapport et en valide les résultats.": "I, the undersigned, certify that I performed the antivirus scan documented in this report and validate its results.",
    "Je soussigné(e), atteste avoir procédé à l'analyse forensique documentée dans ce rapport et en valide les résultats.": "I, the undersigned, certify that I performed the forensic analysis documented in this report and validate its results.",
    "Chemin de partition, signature SHA-256, taille, date de modification et type MIME de chaque fichier analysé.": "Partition path, SHA-256 checksum, size, modification date and MIME type of each analyzed file.",
    "Chemin de partition, signature SHA-256, taille, date de modification et extension de chaque fichier analysé.": "Partition path, SHA-256 checksum, size, modification date and extension of each analyzed file.",
    "Chemin de partition, signature SHA-256, taille, date de modification et type MIME de chaque fichier confirmé comme verrouillé (protégé par mot de passe ou chiffré).": "Partition path, SHA-256 checksum, size, modification date and MIME type of each confirmed locked, password-protected or encrypted file.",
    "Chaque fichier ciblé est analysé par contenu : entropie (données chiffrées ou compressées qui se déguisent), signatures forensiques locales (identification du vrai format indépendamment du nom) et binwalk ciblé (contenu embarqué ou concaténé après la fin officielle du fichier).": "Each selected file is analyzed by content: entropy (potentially disguised encrypted or compressed data), local forensic signatures (true format identification independent of filename) and targeted binwalk inspection (embedded or appended content).",
    "Fichiers dont l'extension ment sur le contenu ou présentant des données à forte entropie. Priorité d'analyse pour l'opérateur.": "Files whose extension misrepresents their content or that contain high-entropy data. These are priority candidates for review.",
    "Journal chronologique des actions de la chasse (montage, analyses, démontage). Chaque action est horodatée et associée à l'opérateur.": "Chronological record of investigation actions (mounting, analyses and unmounting). Each action is timestamped and linked to an operator.",
    "Aucune base externe trouvée dans /stockage : checksafe ne filtre rien. C'est le comportement attendu et documenté dans le rapport.": "No external reference database was found under /stockage; checksafe did not filter any files. This is the expected behavior and is documented in the report.",
    "Aucune extension trompeuse détectée : pour chaque fichier dont l'extension est connue, le format réel du contenu correspond à l'extension annoncée.": "No misleading file extensions detected: for files with a known extension, the actual content format matches the declared extension.",
    "L'inventaire détaillé de chaque fichier (chemin relatif, hash SHA-256, taille, dates mtime/atime/ctime/btime, type MIME, extension, mode/uid/gid, marquage des doublons et filtrage checksafe) est stocké dans la base SQLite et l'export TSV du dossier du projet, livrables forensiques signés ci-dessus.": "The detailed file inventory (relative path, SHA-256, size, mtime/atime/ctime/btime, MIME type, extension, mode/uid/gid, duplicate flags and checksafe filtering) is stored in the project's SQLite database and TSV export, whose checksums are listed above.",
    "Aucun projet actif : la base SQLite et l'export TSV n'ont pas été écrits. L'inventaire détaillé de chaque fichier (chemin, hash SHA-256, taille, dates, type MIME, marquage des doublons) n'est donc pas disponible ; relancez le recensement avec un projet actif pour générer la base SQLite.": "No active case: the SQLite database and TSV export were not written. Detailed file inventory is unavailable; rerun the census with an active case to generate the SQLite database.",
    "Chaque fichier dupliqué est conservé dans l'inventaire. Le détail des groupes et de leurs emplacements figure dans la base SQLite et l'export TSV du dossier du projet.": "All duplicate files remain in the inventory. Duplicate groups and their locations are detailed in the project's SQLite database and TSV export.",
    "Arborescence des dossiers contenant au moins un fichier, avec le nombre de fichiers de chaque dossier (fichiers cachés inclus). Les dossiers sont classés par ordre alphabétique et affichés avec leur chemin complet. Le comptage est direct : les fichiers des sous-dossiers ne sont pas recomptés dans le dossier parent.": "Directory hierarchy containing at least one file, with counts including hidden files. Directories are sorted alphabetically and shown with full paths; files in subdirectories are not counted again in their parent.",
    "Descripteurs USB de chaque périphérique détecté entre la baseline et le scan post-branchement. La colonne « Interface clavier » indique si le périphérique expose une interface HID de sous-classe clavier.": "USB descriptors for each device detected between baseline and reconnection. The Keyboard interface column indicates whether a device exposes an HID keyboard subclass interface.",
    "Le détail des nouveaux périphériques USB est indisponible.": "Details of newly detected USB devices are unavailable.",
    "Aucun nouveau périphérique USB n'a été détecté entre la baseline et le scan post-branchement.": "No new USB devices were detected between baseline and the post-connection scan.",
    "La procédure oppose deux instantanés de l'état USB du poste d'analyse : un premier scan effectué périphériques débranchés (baseline), puis un second scan effectué après le branchement des périphériques à analyser. Tout périphérique apparu entre les deux est examiné au niveau de ses descripteurs USB. Une interface de classe HID (bInterfaceClass = 03) de sous-classe clavier (bInterfaceSubClass = 01) sur un périphérique censé être un stockage est l'indicateur d'un périphérique de type Rubber Ducky : ses frappes sont bloquées (déliaison du driver usbhid) et il n'est pas proposé au montage.": "The process compares two USB snapshots: a baseline taken with the target devices disconnected, and a second scan after reconnection. Newly detected devices are inspected through their USB descriptors. An HID keyboard-class interface (class 03, subclass 01) on an expected storage device may indicate a Rubber Ducky-type device; its keystrokes are blocked by unbinding the usbhid driver, and it is excluded from mounting.",
    "Le scan de {total_scanned} fichier(s) n'a révélé aucune infection dans les fichiers analysés.": "The scan of {total_scanned} files did not detect any infection among the examined files.",
    "Le scan de {total_scanned} fichier(s) a détecté {total_infected} fichier(s) infecté(s). Le détail des menaces est présenté ci-dessous.": "The scan of {total_scanned} files identified {total_infected} infected files. Details appear below.",
    "{total_infected} fichier(s) infecté(s) ont été identifiés lors du scan. Le tableau ci-dessous présente le chemin de chaque fichier et la signature du malware détecté.": "{total_infected} infected files were identified. The table shows each path and malware signature.",
    "Le(s) périphérique(s) signalé(s) hors liste d’autorisation ont été exclus de la sélection.": "Devices not on the allowlist have been excluded from selection.",
    "Fichiers non audités (limite atteinte)": "Files not audited (limit reached)",
    "Format attendu": "Expected format",
    "OUI": "YES",
    "Non": "No",
    "Clavier — frappes bloquées": "Keyboard — keystrokes blocked",
    "7za (polyvalent) + file (fallback)": "7za (multiple formats) + file (fallback)",
    "zstd (taux de compression)": "zstd (compression ratio)",
    "Fichiers audités": "Audited files"
})

_EN_REPORTS = {
    "images": [
        "Image file analysis report",
        "extraction and classification of image files detected on the examined device."
    ],
    "videos": [
        "Video file analysis report",
        "extraction and classification of video files detected on the examined device."
    ],
    "audio": [
        "Audio file analysis report",
        "extraction and classification of audio files detected on the examined device."
    ],
    "office": [
        "Office file analysis report",
        "extraction and classification of office documents detected on the examined device."
    ],
    "archives": [
        "Archive file analysis report",
        "inspection of archive files detected on the examined device."
    ],
    "crypto": [
        "Encrypted and locked file analysis report",
        "identification of password-protected or encrypted archives and documents."
    ],
    "entropy": [
        "High-entropy file analysis report",
        "identification of potentially compressed or encrypted high-entropy files."
    ],
    "formataudit": [
        "File format audit report",
        "verification of actual file formats and misleading extensions using local forensic signatures and binwalk."
    ],
    "bigfiles": [
        "Large file analysis report",
        "identification of large and sparse files on the examined device."
    ],
    "clamav": [
        "Antivirus analysis report",
        "results of ClamAV scanning with the virus signatures available at scan time."
    ],
    "usbhid": [
        "USB triage report (Rubber Ducky detection)",
        "assessment of USB devices seen between baseline and reconnection, including suspicious HID keyboard interfaces."
    ],
    "census": [
        "File inventory report",
        "file inventory, duplicate identification and checksafe filtering, with SQLite and SHA-256 deliverables where available."
    ],
    "custody": [
        "Chain-of-custody report",
        "chronological audit trail of examination operations, including mounting, analyses and unmounting."
    ],
    "multi": [
        "Consolidated forensic analysis report",
        "results of the selected analyses carried out on the examined device."
    ]
}
_RAW_EVIDENCE_STYLES = {"FilePath", "FileHash", "FileVal", "ThreatPath", "ThreatSig",
                        "DirPath", "CustodyTs", "CustodyCell", "CustodyMsg", "HidKey"}


def _english():
    return effective_language() == "en"


def _display(text):
    if not _english() or not isinstance(text, str):
        return text
    if text in _EN_LABELS:
        return _EN_LABELS[text]
    dynamic = (
        (r"^Cette analyse n'a pas pu être exécutée correctement \(statut : (.*?)\)\. Les résultats ne sont pas disponibles\.$",
         r"This analysis could not be completed (status: \1). Results are unavailable."),
        (r"^Impossible de charger les résultats : (.*)$", r"Could not load results: \1"),
        (r"^Type d'analyse inconnu : (.*)$", r"Unknown analysis type: \1"),
        (r"^Généré le (.*?) à (.*)$", r"Generated on \1 at \2"),
        (r"^Généré le (.*)$", r"Generated on \1"),
        (r"^([0-9]+) analyse\(s\) effectuée\(s\) sur le périphérique :$",
         r"\1 analysis section(s) completed on the device:"),
        (r"^\.\.\. et ([0-9]+) autre\(s\) fichier\(s\)\.$",
         r"... and \1 other file(s)."),
        (r"^Le scan de ([0-9]+) fichier\(s\) n'a révélé aucune infection dans les fichiers analysés\.$",
         r"The scan of \1 file(s) detected no infection in the scanned files."),
        (r"^([0-9]+) MENACE\(S\) DÉTECTÉE\(S\)$",
         r"\1 THREAT(S) DETECTED"),
        (r"^Le scan de ([0-9]+) fichier\(s\) a détecté ([0-9]+) fichier\(s\) infecté\(s\)\. Le détail des menaces est présenté ci-dessous\.$",
         r"The scan of \1 file(s) detected \2 infected file(s). The threats are listed below."),
        (r"^([0-9]+) fichier\(s\) infecté\(s\) ont été identifiés lors du scan\. Le tableau ci-dessous présente le chemin de chaque fichier et la signature du malware détecté\.$",
         r"\1 infected file(s) were identified. The table lists each file path and detected malware signature."),
        (r"^Inventaire partiel \(([0-9]+) diagnostics dans SQLite\)$",
         r"Partial inventory (\1 diagnostics in SQLite)"),
        (r"^([0-9]+) fichier\(s\) dont l'extension ne correspond pas au format réel du contenu.*$",
         r"\1 files have misleading extensions and may contain disguised content. Prioritize these files for content review."),
        (r"^Liste limitée aux ([0-9]+) premiers fichiers ; ([0-9]+) autre\(s\) dans la base SQLite et l'export TSV du projet\.$",
         r"List limited to the first \1 files; \2 additional files are recorded in the case SQLite database and TSV export."),
        (r"^([0-9]+) fichier\(s\) avec extension trompeuse détecté\(s\) \(liste détaillée non transmise\)\.$",
         r"\1 files with misleading extensions were found; the detailed listing was not supplied."),
        (r"^⚠ ALERTE : ([0-9]+) périphérique\(s\) se présentent avec une interface clavier \(HID\).*",
         r"WARNING: \1 devices expose an HID keyboard interface. This may indicate a malicious USB keyboard emulator. Devices not on the allowlist have been excluded from selection; review the blocking results above."),
        (r"^✔ ([0-9]+) périphérique\(s\) clavier ont été PROTÉGÉS.*",
         r"\1 HID keyboard devices were protected by the allowlist. Their keystrokes remain enabled."),
    )
    for expression, replacement in dynamic:
        updated = re.sub(expression, replacement, text, flags=re.DOTALL)
        if updated != text:
            return updated
    return text


class Paragraph(_ReportParagraph):
    def __init__(self, text, style, *args, **kwargs):
        if getattr(style, "name", "") not in _RAW_EVIDENCE_STYLES:
            text = _display(text)
        super().__init__(text, style, *args, **kwargs)


def _report_meta(kind):
    source = REPORT_META[kind]
    if not _english():
        return source
    title, purpose = _EN_REPORTS[kind]
    return {**source, "title": title,
            "header": "Consolidated report" if kind == "multi" else title,
            "doc_title": f"{title} - Vigil", "doc_subject": title,
            "footer_desc": ("Automatically generated by Vigil, a Linux digital forensics "
                            "workspace. This report covers " + purpose)}

# --------------------------------------------------------------------------- #
#  Configuration statique du système
# --------------------------------------------------------------------------- #

def load_system_config(data_dir=None):
    """Charge la configuration statique depuis data_dir/config/system.json."""
    data = Path(data_dir) if data_dir else data_directory()
    raw = read_system_config(data)
    config = {key: raw.get(key) or "" for key in (*FIELDS, "logo")}
    config["report_language"] = raw.get("report_language")
    logo = data / config["logo"] if config["logo"] else None
    config["logo_path"] = str(logo) if logo and logo.is_file() else None
    return config


# ReportLab shares registered fonts across documents; serialize its rendering.
_render_lock = RLock()


def localized_report(builder):
    parameters = signature(builder)

    @wraps(builder)
    def render(*args, **kwargs):
        call = parameters.bind(*args, **kwargs)
        config = call.arguments.get("sys_config")
        if config is None:
            config = load_system_config()
        call.arguments["sys_config"] = config
        with report_language_scope(config, explicit=call.arguments.get("report_language")), _render_lock:
            return builder(*call.args, **call.kwargs)

    return render


# --------------------------------------------------------------------------- #
#  Styles et trame
# --------------------------------------------------------------------------- #

def esc(text):
    return (safe(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))


def build_styles():
    styles = getSampleStyleSheet()
    styles["Normal"].fontName = BODY_FONT
    styles["Normal"].fontSize = 10
    styles["Normal"].leading = 14
    styles["Normal"].textColor = COLOR_DARK
    styles.add(ParagraphStyle(
        name="ReportTitle", fontName=BOLD_FONT, fontSize=24,
        textColor=COLOR_DARK, spaceAfter=2, alignment=TA_LEFT, leading=28,
    ))
    styles.add(ParagraphStyle(
        name="ReportSubtitle", fontName=BODY_FONT, fontSize=11,
        textColor=COLOR_GREY, spaceAfter=20, alignment=TA_LEFT,
    ))
    styles.add(ParagraphStyle(
        name="SectionTitle", fontName=BOLD_FONT, fontSize=14,
        textColor=COLOR_ACCENT, spaceBefore=18, spaceAfter=9, keepWithNext=True,
        borderColor=COLOR_ACCENT, borderWidth=0.7, borderPadding=(4, 6, 4, 6), backColor=COLOR_LIGHT,
        alignment=TA_LEFT,
    ))
    styles.add(ParagraphStyle(
        name="TableLabel", fontName=BOLD_FONT, fontSize=9,
        textColor=white, alignment=TA_LEFT, leading=12,
    ))
    styles.add(ParagraphStyle(
        name="TableValue", fontName=BODY_FONT, fontSize=10,
        textColor=COLOR_DARK, alignment=TA_LEFT, leading=13,
    ))
    styles.add(ParagraphStyle(
        name="TableValueBold", fontName=BOLD_FONT, fontSize=10,
        textColor=COLOR_DARK, alignment=TA_LEFT, leading=13,
    ))
    styles.add(ParagraphStyle(
        name="FilePath", fontName=MONO_FONT, fontSize=9,
        textColor=COLOR_DARK, alignment=TA_LEFT, leading=12,
    ))
    styles.add(ParagraphStyle(
        name="ThreatPath", fontName=MONO_FONT, fontSize=9,
        textColor=COLOR_DARK, alignment=TA_LEFT, leading=12,
    ))
    styles.add(ParagraphStyle(
        name="ThreatSig", fontName=BOLD_FONT, fontSize=9,
        textColor=COLOR_DANGER, alignment=TA_LEFT, leading=12,
    ))
    styles.add(ParagraphStyle(
        name="FooterText", fontName=BODY_FONT, fontSize=9,
        textColor=COLOR_GREY, alignment=TA_CENTER,
    ))
    styles.add(ParagraphStyle(
        name="StatusBig", fontName=BOLD_FONT, fontSize=16,
        textColor=COLOR_SUCCESS, alignment=TA_CENTER, leading=20,
    ))
    styles.add(ParagraphStyle(
        name="StatusBigDanger", fontName=BOLD_FONT, fontSize=16,
        textColor=COLOR_DANGER, alignment=TA_CENTER, leading=20,
    ))
    styles.add(ParagraphStyle(
        name="StatusDesc", fontName=BODY_FONT, fontSize=10,
        textColor=COLOR_GREY, alignment=TA_LEFT, leading=13,
    ))
    return styles


def _vigil_brand_logo(size):
    # Render the bundled Vigil mark as vector paths, without a new dependency.
    from xml.etree import ElementTree
    from reportlab.graphics.shapes import Drawing, Group
    from reportlab.graphics.svgpath import SvgPath

    logo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "..", "..", "data", "icons", "vigil.svg")
    if os.path.isfile(logo_path):
        root = ElementTree.parse(logo_path).getroot()
        logo = Drawing(size, size)
        group = Group()
        scale = size / 350
        group.transform = (scale, 0, 0, -scale, 0, size)
        for node in root.iter("{http://www.w3.org/2000/svg}path"):
            css = dict(part.split(":", 1) for part in node.get("style", "").split(";") if ":" in part)
            group.add(SvgPath(node.get("d"), strokeColor=None,
                              fillColor=HexColor(css.get("fill", "#000000")),
                              fillOpacity=float(css.get("opacity", "1"))))
        logo.add(group)
        return logo
    return None


def make_header_footer(config, header_label):
    """Shared print-safe masthead with both available logos."""
    entity = " / ".join(filter(None, (config.get("entity_name"), config.get("establishment"))))
    vigil_logo = _vigil_brand_logo(11 * mm)
    entity_logo = _resolve_logo(config)
    if entity_logo is not None:
        ratio = min(23 * mm / entity_logo.drawWidth, 10 * mm / entity_logo.drawHeight)
        entity_logo.drawWidth *= ratio
        entity_logo.drawHeight *= ratio
    title_style = ParagraphStyle("PageHeaderTitle", fontName=BOLD_FONT, fontSize=9, leading=11,
                                 textColor=COLOR_DARK)
    entity_style = ParagraphStyle("PageHeaderEntity", parent=title_style, fontName=BODY_FONT,
                                  textColor=COLOR_GREY)

    def header_footer(canvas_obj, doc):
        canvas_obj.saveState()
        width, height = A4
        cover = canvas_obj.getPageNumber() == 1
        canvas_obj.setFillColor(COLOR_DARK)
        canvas_obj.rect(0, height - 20 * mm, width, 20 * mm, fill=1, stroke=0)
        canvas_obj.rect(0, 0, width, 14 * mm, fill=1, stroke=0)
        canvas_obj.setFillColor(white)
        canvas_obj.roundRect(19 * mm, height - 17 * mm, 13 * mm, 13 * mm, 2 * mm, fill=1, stroke=0)
        if vigil_logo is not None:
            renderPDF.draw(vigil_logo, canvas_obj, 20 * mm, height - 16 * mm)
        else:
            canvas_obj.setFont(BOLD_FONT, 11)
            canvas_obj.setFillColor(COLOR_DARK)
            canvas_obj.drawString(20 * mm, height - 12 * mm, "Vigil")
        if entity_logo is not None:
            entity_logo.drawOn(canvas_obj, width - 20 * mm - entity_logo.drawWidth,
                               height - 15 * mm)
        # Keep repeating metadata inside its fixed header band. Full values appear on the cover.
        for value, style, baseline in ((header_label, title_style, 12), (entity, entity_style, 17)):
            style = ParagraphStyle("Masthead", parent=style, textColor=white)
            paragraph = _ReportParagraph(esc(value), style)
            available = width - 77 * mm
            if paragraph.wrap(available, 11)[1] > 11:
                value = value[:180]
                while len(value) > 1 and pdfmetrics.stringWidth(value + "…", style.fontName, 9) > available:
                    value = value[:-1]
                paragraph = _ReportParagraph(esc(value + "…"), style)
                paragraph.wrap(available, 11)
            paragraph.drawOn(canvas_obj, 34 * mm, height - baseline * mm)

        canvas_obj.setStrokeColor(COLOR_ACCENT)
        canvas_obj.setLineWidth(1)
        canvas_obj.line(20 * mm, height - 20 * mm, width - 20 * mm, height - 20 * mm)
        canvas_obj.setStrokeColor(COLOR_BORDER)
        canvas_obj.setLineWidth(0.5)
        canvas_obj.line(20 * mm, 14 * mm, width - 20 * mm, 14 * mm)
        canvas_obj.setFillColor(white)
        canvas_obj.setFont(BODY_FONT, 8)
        canvas_obj.drawString(20 * mm, 9 * mm, "Vigil  /  DFIR")
        canvas_obj.restoreState()

    return header_footer


def info_table(rows, col_widths=None, *, literal_values=False):
    """Reusable label/value grid for identification, metrics and evidence."""
    label_style = ParagraphStyle("InfoLabel", fontName=BOLD_FONT, fontSize=9,
                                 textColor=COLOR_DARK, leading=12)
    value_style = ParagraphStyle("InfoValue", fontName=BODY_FONT, fontSize=10,
                                 textColor=COLOR_DARK, leading=13)
    value_paragraph = _ReportParagraph if literal_values else Paragraph
    data = [[Paragraph(label, label_style), value_paragraph(value, value_style)]
            for label, value in rows]
    table = Table(data, colWidths=col_widths or [51 * mm, 114 * mm], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), COLOR_LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, COLOR_BORDER),
    ]))
    return table


def repartition_table(title, rows, styles):
    """Tableau de répartition (type MIME, durée, etc.) avec ligne de total."""
    headers = [
        Paragraph(title, styles["TableLabel"]),
        Paragraph("Nombre de fichiers", styles["TableLabel"]),
    ]
    data = [headers]
    total = 0
    headers.append(Paragraph("Distribution" if _english() else "Répartition", styles["TableLabel"]))
    rows = list(rows)
    maximum = max((count for _, count in rows), default=0)
    for name, count in rows:
        bar = Drawing(35 * mm, 8)
        bar.add(Rect(0, 0, bar.width, 8, fillColor=COLOR_LIGHT, strokeColor=None))
        if count > 0 and maximum > 0:
            bar.add(Rect(0, 0, bar.width * count / maximum, 8,
                         fillColor=COLOR_ACCENT, strokeColor=None))
        data.append([Paragraph(esc(name), styles["TableValue"]),
                     Paragraph(str(count), styles["TableValue"]), bar])
        total += count
    data.append([
        Paragraph("<b>Total</b>", styles["TableValue"]),
        Paragraph(f"<b>{total}</b>", styles["TableValue"]), "",
    ])
    col_widths = [85 * mm, 37 * mm, 48 * mm]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, 0), 1, COLOR_ACCENT),
        ("LINEBELOW", (0, 1), (-1, -2), 0.3, COLOR_BORDER),
        ("BACKGROUND", (0, -1), (-1, -1), COLOR_LIGHT),
        ("LINEABOVE", (0, -1), (-1, -1), 1, COLOR_ACCENT),
    ]
    for i in range(1, len(data) - 1):
        if i % 2 == 0:
            style_cmds.append(("BACKGROUND", (0, i), (-1, i), COLOR_ROW_ALT))
    table.setStyle(TableStyle(style_cmds))
    return table



def directory_tree_rows(entries):
    """Printable hierarchy retaining direct counts, including intermediate parents."""
    nodes = {"": {"children": set(), "count": 0}}
    for entry in entries:
        raw = str(entry.get("dir", ".")).strip("/")
        parts = [] if raw in ("", ".") else [x for x in raw.split("/") if x and x != "."]
        parent = ""
        for part in parts:
            path = parent + "/" + part if parent else part
            nodes.setdefault(parent, {"children": set(), "count": 0})["children"].add(path)
            nodes.setdefault(path, {"children": set(), "count": 0})
            parent = path
        nodes[parent]["count"] += int(entry.get("count", 0))
    result = [(".", nodes[""]["count"], ".")]

    def visit(parent, prefix):
        children = sorted(nodes[parent]["children"],
                          key=lambda x: (x.rsplit("/", 1)[-1].casefold(), x))
        for index, child in enumerate(children):
            last = index == len(children) - 1
            branch = "\\-- " if last else "+-- "
            visual = prefix + branch
            if len(visual) > 40:
                visual = "... " + branch
            result.append((visual + child.rsplit("/", 1)[-1], nodes[child]["count"], child))
            visit(child, prefix + ("    " if last else "|   "))

    visit("", "")
    return result


class FolderLabel(_ReportParagraph):
    def __init__(self, path, style, bulletText=None, frags=None, *, flagged=False):
        if frags is not None:
            super().__init__(path, style, bulletText=bulletText, frags=frags)
            self.folder_indent = 0
            self.folder_flagged = False
            return
        depth = min(path.count("/") + (path != "."), 12)
        indent = 7 * depth
        local_style = ParagraphStyle("FolderLabel", parent=style, leftIndent=indent + 16)
        name = path if path.count("/") >= 12 else path.rsplit("/", 1)[-1]
        super().__init__(esc(("[!] " if flagged else "") + name), local_style)
        self.folder_indent = indent
        self.folder_flagged = flagged

    def draw(self):
        canvas = self.canv
        x, y = self.folder_indent, self.height - 9
        canvas.saveState()
        canvas.setStrokeColor(COLOR_GREY)
        canvas.setFillColor(COLOR_DANGER_BG if self.folder_flagged else COLOR_LIGHT)
        canvas.setLineWidth(0.65)
        if x:
            canvas.line(x - 5, y + 9, x - 5, y + 3)
            canvas.line(x - 5, y + 3, x, y + 3)
        canvas.rect(x, y, 11, 6, fill=1)
        canvas.line(x, y + 8, x + 5, y + 8)
        canvas.line(x, y + 8, x, y + 6)
        canvas.line(x + 5, y + 8, x + 7, y + 6)
        canvas.restoreState()
        super().draw()


def flagged_folders(paths):
    folders = set()
    for path in paths:
        directory = str(path).removeprefix("/investigation/").strip("/").rpartition("/")[0]
        while directory and directory not in folders:
            folders.add(directory)
            directory = directory.rpartition("/")[0]
    return folders


def directory_tree_table(entries, styles, flagged=()):
    """Paginated static tree view; no repeated absolute paths or clipped cells."""
    headers = [Paragraph(esc(_display("Dossier")), styles["TableLabel"]),
               Paragraph(esc(_display("Fichiers")), styles["TableLabel"])]
    label_style = ParagraphStyle("DirectoryTree", fontName=MONO_FONT, fontSize=9,
                                 leading=10.5, splitLongWords=1, textColor=COLOR_DARK)
    count_style = ParagraphStyle("DirectoryCount", fontName=BODY_FONT, fontSize=9,
                                 leading=11, alignment=TA_CENTER, textColor=COLOR_DARK)
    rows = [headers]
    for _, count, path in directory_tree_rows(entries):
        rows.append([FolderLabel(path, label_style, flagged=path in flagged),
                     _ReportParagraph(str(count), count_style)])
    total = sum(int(e.get("count", 0)) for e in entries)
    rows.append([_ReportParagraph("<b>" + esc(_display("Total")) + "</b>", label_style),
                 _ReportParagraph(f"<b>{total}</b>", count_style)])
    table = Table(rows, colWidths=[145 * mm, 25 * mm], repeatRows=1, splitByRow=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [white, COLOR_ROW_ALT]),
        ("BACKGROUND", (0, -1), (-1, -1), COLOR_LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), .3, COLOR_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def scan_directory_tree_table(summaries, styles):
    """Hierarchical ClamAV scan targets with wrapping names and separate counts."""
    values = {}
    for item in summaries:
        source = str(item.get("target") or "?")
        # Strip only the known investigation prefix, preserving original labels.
        name = source[len("/investigation/"):] if source.startswith("/investigation/") else source.lstrip("/")
        name = name or "."
        try:
            scanned = int(item.get("scanned") or 0)
        except (ValueError, TypeError):
            scanned = 0
        try:
            alerts = int(item.get("infected") or 0)
        except (ValueError, TypeError):
            alerts = 0
        previous = values.get(name, (0, 0))
        values[name] = (previous[0] + scanned, previous[1] + alerts)
    records = directory_tree_rows([{"dir": name, "count": 0} for name in values])
    label_style = ParagraphStyle("ScanTreePath", fontName=MONO_FONT, fontSize=9,
                                 leading=10.5, splitLongWords=1, textColor=COLOR_DARK)
    number_style = ParagraphStyle("ScanTreeNumber", fontName=BODY_FONT, fontSize=9,
                                  leading=10.5, alignment=TA_CENTER, textColor=COLOR_DARK)
    headers = [_ReportParagraph(esc(_display(label)), styles["TableLabel"])
               for label in ("Dossier", "Fichiers scannés", "Alertes brutes")]
    rows = [headers]
    flagged = {folder for name, (_, alerts) in values.items() if alerts
               for folder in flagged_folders([name + "/_"])}
    for _, _count, path in records:
        scanned, alerts = values.get(path, (None, None))
        rows.append([FolderLabel(path, label_style, flagged=path in flagged),
                     _ReportParagraph("—" if scanned is None else str(scanned), number_style),
                     _ReportParagraph("—" if alerts is None else str(alerts), number_style)])
    table = Table(rows, colWidths=[100 * mm, 35 * mm, 35 * mm], repeatRows=1, splitByRow=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, COLOR_ROW_ALT]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), .3, COLOR_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def mime_ext_table(rows, styles):
    """Tableau de répartition par couple (type MIME, extension).

    Colonnes : Type MIME | Extension | Nombre de fichiers, avec ligne de total.
    ``rows`` est une liste de dicts {mime, ext, count} déjà triée.
    """
    headers = [
        Paragraph("Type MIME", styles["TableLabel"]),
        Paragraph("Extension", styles["TableLabel"]),
        Paragraph("Nombre de fichiers", styles["TableLabel"]),
    ]
    data = [headers]
    total = 0
    for r in rows:
        mime = r.get("mime", "")
        ext = r.get("ext", "")
        count = int(r.get("count", 0))
        data.append([
            Paragraph(esc(mime), styles["TableValue"]),
            Paragraph(esc(ext) if ext else "—", styles["TableValue"]),
            Paragraph(str(count), styles["TableValue"]),
        ])
        total += count
    data.append([
        Paragraph("<b>Total</b>", styles["TableValue"]),
        Paragraph("", styles["TableValue"]),
        Paragraph(f"<b>{total}</b>", styles["TableValue"]),
    ])
    col_widths = [85 * mm, 45 * mm, 40 * mm]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, 0), 1, COLOR_ACCENT),
        ("LINEBELOW", (0, 1), (-1, -2), 0.3, COLOR_BORDER),
        ("BACKGROUND", (0, -1), (-1, -1), COLOR_LIGHT),
        ("LINEABOVE", (0, -1), (-1, -1), 1, COLOR_ACCENT),
    ]
    for i in range(1, len(data) - 1):
        if i % 2 == 0:
            style_cmds.append(("BACKGROUND", (0, i), (-1, i), COLOR_ROW_ALT))
    table.setStyle(TableStyle(style_cmds))
    return table


def clamav_signature_category(signature):
    """Descriptive classification; verdicts remain in the antivirus summary."""
    if signature.startswith("Heuristics.Encrypted."):
        return "Encrypted content — uninspected" if _english() else "Contenu chiffré — non inspecté"
    if re.search(r"(?:^|[._:-])eicar(?:$|[._:-])", signature, re.I):
        return "Antivirus test signature" if _english() else "Signature de test antivirus"
    if re.search(r"(?:^|[.:-])(?:pwdump|hacktool)(?:$|[.:-])", signature, re.I):
        return "Potentially unsafe tool" if _english() else "Outil potentiellement dangereux"
    return "ClamAV detection — type unconfirmed" if _english() else "Détection ClamAV — nature à confirmer"


def threats_table(infected_files, styles):
    """Tableau des menaces ClamAV (chemin + signature)."""
    headers = [
        Paragraph("Chemin du fichier", styles["TableLabel"]),
        Paragraph("Signature détectée / qualification", styles["TableLabel"]),
    ]
    data = [headers]
    for f in infected_files:
        data.append([
            Paragraph(esc(f["path"]), styles["ThreatPath"]),
            Paragraph(esc(f["signature"]) + "<br/>" + esc(clamav_signature_category(f["signature"])), styles["ThreatSig"]),
        ])
    col_widths = [110 * mm, 60 * mm]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, 0), 1, COLOR_ACCENT),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, COLOR_BORDER),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            style_cmds.append(("BACKGROUND", (0, i), (-1, i), COLOR_ROW_ALT))
    table.setStyle(TableStyle(style_cmds))
    return table


def files_table(files, styles, kind):
    """Evidence records with the full-width path and SHA-256 above metadata."""
    office = kind == "office"
    missing = "Not available" if _english() else "Non renseigné"
    path_style = styles["FilePath"]
    digest_style = ParagraphStyle("EvidenceDigest", parent=path_style, textColor=COLOR_DARK)
    value_style = styles["TableValue"]
    labels = [_display(text) for text in ("Taille", "Date modif.", "Extension" if office else "Type")]
    headers = [Paragraph("Chemins et empreintes" if not _english() else "Paths and digests",
                         styles["TableLabel"]), "", ""]
    data = [headers]
    commands = [
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for item in files:
        row = len(data)
        size = item.get("size")
        metadata = (
            _human_size(int(size)) if size is not None else missing,
            str(item.get("mtime") or missing),
            str(item.get("ext" if office else "mime") or missing),
        )
        data.extend([
            [_ReportParagraph(esc(item.get("path") or missing), path_style), "", ""],
            [_ReportParagraph("SHA-256  " + esc(item.get("sha256") or missing), digest_style), "", ""],
            [_ReportParagraph(f"<b>{esc(label)}</b><br/>{esc(value)}", value_style)
             for label, value in zip(labels, metadata)],
        ])
        commands.extend([
            ("SPAN", (0, row), (-1, row)),
            ("SPAN", (0, row + 1), (-1, row + 1)),
            ("NOSPLIT", (0, row), (-1, row + 2)),
            ("BACKGROUND", (0, row), (-1, row), COLOR_LIGHT),
            ("LINEBELOW", (0, row + 2), (-1, row + 2), .45, COLOR_BORDER),
        ])
    table = Table(data, colWidths=[30 * mm, 60 * mm, 75 * mm], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle(commands))
    return table


def _human_size(num_bytes):
    """Formate une taille en octets de facon lisible (o, Ko, Mo, Go)."""
    n = float(num_bytes)
    units = ("B", "KiB", "MiB", "GiB", "TiB") if _english() else ("o", "Ko", "Mo", "Go", "To")
    for index, unit in enumerate(units):
        if n < 1024 or index == len(units) - 1:
            return f"{int(n)} {unit}" if index == 0 else f"{n:.1f} {unit}"
        n /= 1024


def _resolve_logo(config):
    """Retourne un flowable Image pour le logo, ou None."""
    logo_path = config.get("logo_path")
    if not (logo_path and os.path.isfile(logo_path)):
        return None
    try:
        from PIL import Image as PILImage
        with PILImage.open(logo_path) as img:
            iw, ih = img.size
        max_w_pt = 60 * mm
        max_h_pt = 40 * mm
        ratio = min(max_w_pt / iw, max_h_pt / ih)
        return Image(logo_path, width=iw * ratio, height=ih * ratio)
    except Exception:
        return None


# --------------------------------------------------------------------------- #
#  Page d'accueil commune (identification)
# --------------------------------------------------------------------------- #

def status_panel(label, explanation, styles, tone="neutral", *, cover=False):
    ink, background, marker = {
        "danger": (COLOR_DANGER, COLOR_DANGER_BG, "!"),
        "success": (COLOR_SUCCESS, COLOR_SUCCESS_BG, "+"),
        "warning": (HexColor("#725117"), HexColor("#faf1db"), "?"),
        "neutral": (COLOR_DARK, COLOR_LIGHT, "i"),
    }[tone]
    if cover:
        background, ink = ink, white
    explanation_style = ParagraphStyle("VerdictExplanation", parent=styles["StatusDesc"],
                                       textColor=white if cover else COLOR_GREY)
    heading = ParagraphStyle("Verdict", parent=styles["StatusBig"], textColor=ink,
                             alignment=TA_LEFT, spaceAfter=5)
    panel = Table([[[_ReportParagraph(esc(f"[{marker}] {label}"), heading),
                     _ReportParagraph(esc(explanation), explanation_style)]]],
                  colWidths=[CONTENT], hAlign="LEFT", splitInRow=0)
    panel.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), background),
        ("LINEBEFORE", (0, 0), (0, 0), 3, ink),
        ("LEFTPADDING", (0, 0), (-1, -1), 13),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 11),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
    ]))
    return panel


def cover_card(title, rows):
    """Compact, printable identification card; values are always literal."""
    label = ParagraphStyle("CoverLabel", fontName=BOLD_FONT, fontSize=8,
                           leading=10, textColor=COLOR_GREY)
    value = ParagraphStyle("CoverValue", fontName=BODY_FONT, fontSize=9,
                           leading=11, textColor=COLOR_DARK)
    heading = ParagraphStyle("CoverCardTitle", fontName=BOLD_FONT, fontSize=10,
                             leading=13, textColor=white)
    cells = [[_ReportParagraph(esc(title), heading), ""]]
    cells.extend([[_ReportParagraph(esc(key), label), _ReportParagraph(esc(val), value)]
                  for key, val in rows])
    card = Table(cells, colWidths=[35 * mm, 130 * mm], hAlign="LEFT")
    card.setStyle(TableStyle([
        ("SPAN", (0, 0), (1, 0)), ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("BOX", (0, 0), (-1, -1), 0.6, COLOR_BORDER),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, COLOR_BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return card


def build_front_page(story, styles, config, user, project, date_scan, *,
                     title, report_name="", comment="", result=None, highlights=()):
    """Shared institutional cover with the entity identity and a prominent verdict."""
    def tr(fr, en):
        return en if _english() else fr
    missing = tr("Non renseigné", "Not available")
    project_display = project if project and project != "(no-project)" else _display("(sans projet)")
    identity = ParagraphStyle("CoverEntity", fontName=BOLD_FONT, fontSize=19,
                              leading=23, textColor=COLOR_DARK)
    secondary = ParagraphStyle("CoverEntityDetail", fontName=BODY_FONT, fontSize=9,
                               leading=12, textColor=COLOR_GREY)
    details = [_ReportParagraph(tr("Entité", "Organization"), secondary),
               _ReportParagraph(esc(config.get("entity_name") or missing), identity)]
    for key in ("establishment", "address", "phone", "email"):
        if config.get(key):
            details.append(_ReportParagraph(esc(config[key]), secondary))
    cover_logo = _resolve_logo(config)
    if cover_logo is not None:
        ratio = min(55 * mm / cover_logo.drawWidth, 32 * mm / cover_logo.drawHeight)
        cover_logo.drawWidth *= ratio
        cover_logo.drawHeight *= ratio
        block = Table([[cover_logo, details]], colWidths=[62 * mm, 103 * mm], hAlign="LEFT")
        block.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                  ("LINEAFTER", (0, 0), (0, 0), 1, COLOR_ACCENT),
                                  ("LEFTPADDING", (1, 0), (1, 0), 12)]))
        story.append(block)
    else:
        story.extend(details)
    story.append(Spacer(1, 4 * mm))
    title_style = ParagraphStyle("CoverTitle", parent=styles["ReportTitle"],
                                 fontSize=22, leading=26, spaceAfter=2)
    title_items = [_ReportParagraph(esc(title), title_style)]
    if report_name:
        title_items.append(_ReportParagraph(esc(report_name), secondary))
    title_box = Table([[title_items]], colWidths=[CONTENT], hAlign="LEFT")
    title_box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), COLOR_LIGHT),
                                  ("LINEBEFORE", (0, 0), (0, 0), 3, COLOR_ACCENT),
                                  ("LEFTPADDING", (0, 0), (-1, -1), 12),
                                  ("TOPPADDING", (0, 0), (-1, -1), 8),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story.extend([title_box, Spacer(1, 3 * mm)])
    if result:
        label, explanation, tone = result
        story.extend([status_panel(label, explanation, styles, tone=tone, cover=True),
                      Spacer(1, 3 * mm)])
    display_date = date_scan or missing
    if isinstance(date_scan, str) and "T" in date_scan:
        try:
            display_date = datetime.fromisoformat(date_scan).strftime("%d/%m/%Y · %H:%M:%S %z").strip()
        except ValueError:
            pass
    story.append(cover_card(tr("Identification · Informations générales", "Identification · General information"), [
        (tr("Opérateur", "Operator"), user or missing),
        (tr("Affaire", "Case"), project_display),
        (tr("Date de l’analyse", "Analysis date"), display_date),
        *highlights,
    ]))
    story.append(Spacer(1, 3 * mm))
    story.append(cover_card(tr("Commentaire / Observations", "Comment / Observations"),
                            [(tr("Commentaire", "Comment"), comment)] if comment else []))
    lines = Table([[""]] * 3, colWidths=[CONTENT], rowHeights=[7 * mm] * 3, hAlign="LEFT")
    lines.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, COLOR_BORDER)]))
    story.extend([lines, PageBreak()])


def build_signature_page(story, styles, user, report_title=""):
    """Page de validation et signature (commune a tous les rapports).

    Le libelle s'adapte au type de rapport via ``report_title`` : pour le scan
    antiviral on conserve la formulation historique, pour les autres analyses
    on parle d'analyse forensique.
    """
    story.append(PageBreak())
    story.append(Paragraph("Validation du rapport", styles["SectionTitle"]))
    if report_title and ("antivir" in report_title.lower() or "clamav" in report_title.lower()):
        attestation = (
            "Je soussigné(e), atteste avoir procédé au scan antivirus "
            "documenté dans ce rapport et en valide les résultats."
        )
    else:
        attestation = (
            "Je soussigné(e), atteste avoir procédé à l'analyse "
            "forensique documentée dans ce rapport et en valide les "
            "résultats."
        )
    story.append(Paragraph(attestation, styles["StatusDesc"]))
    story.append(Spacer(1, 40))
    sig_label_style = ParagraphStyle(
        name="SigLabel", fontName=BOLD_FONT, fontSize=10,
        textColor=COLOR_GREY, alignment=TA_LEFT, leading=13,
    )
    sig_name_style = ParagraphStyle(
        name="SigName", fontName=BOLD_FONT, fontSize=12,
        textColor=COLOR_DARK, alignment=TA_LEFT, leading=15,
    )
    sig_date_style = ParagraphStyle(
        name="SigDate", fontName=BODY_FONT, fontSize=11,
        textColor=COLOR_DARK, alignment=TA_LEFT, leading=15,
    )
    sig_table = Table([
        [Paragraph("Nom :", sig_label_style),
         _ReportParagraph(esc(user or _display("(non renseigné)")), sig_name_style)],
        [Paragraph("Date :", sig_label_style),
         Paragraph(datetime.now().strftime("%d/%m/%Y"), sig_date_style)],
    ], colWidths=[35 * mm, 135 * mm])
    sig_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(sig_table)
    story.append(Spacer(1, 60))
    story.append(Paragraph("Signature", sig_label_style))
    story.append(Spacer(1, 24 * mm))
    story.append(HRFlowable(width="55%", color=COLOR_BORDER, hAlign="LEFT", thickness=0.7))


# --------------------------------------------------------------------------- #
#  Sections de résultats par type d'analyse
# --------------------------------------------------------------------------- #

def _section_images(story, styles, data):
    """Section résultats : analyse des fichiers image."""
    total_files = int(data.get("total_files", 0))
    image_count = int(data.get("image_count", 0))
    types = data.get("types", {})
    exif_ok = int(data.get("exif_ok", 0))
    exif_fail = int(data.get("exif_fail", 0))
    exif_available = bool(data.get("exif_available", False))
    faces_count = int(data.get("faces_count", 0))
    faces_files = data.get("faces_files", [])
    faces_available = data.get("faces_available", False)

    story.append(Paragraph("Résultat de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Fichiers totaux analysés", str(total_files)),
        ("Fichiers image détectés", str(image_count)),
    ]))

    story.append(Paragraph("Répartition par type MIME", styles["SectionTitle"]))
    if types:
        type_rows = sorted(types.items(), key=lambda x: -int(x[1]))
        story.append(repartition_table("Type MIME",
                                       [(k, int(v)) for k, v in type_rows],
                                       styles))
    else:
        story.append(Paragraph("Aucune donnée de répartition disponible.",
                               styles["StatusDesc"]))

    if faces_available:
        story.append(Paragraph("Détection des visages", styles["SectionTitle"]))
        if faces_count > 0:
            story.append(info_table([("Visages détectés", str(faces_count))]))
            story.append(Spacer(1, 8))
            file_list_style = ParagraphStyle(
                name="FacesList", fontName=BODY_FONT, fontSize=9,
                textColor=COLOR_DARK, alignment=TA_LEFT, leading=12,
            )
            for f in faces_files[:200]:
                story.append(Paragraph(esc(f),
                                       file_list_style))
            if len(faces_files) > 200:
                story.append(Paragraph(
                    f"... et {len(faces_files) - 200} autre(s) fichier(s).",
                    file_list_style))
        else:
            story.append(Paragraph(
                "Aucun visage n'a été découvert lors de l'analyse.",
                styles["StatusDesc"]))

    story.append(Paragraph("Métadonnées EXIF", styles["SectionTitle"]))
    if exif_available:
        story.append(info_table([
            ("Fichiers avec EXIF", str(exif_ok)),
            ("Fichiers sans EXIF", str(exif_fail)),
        ]))
    else:
        story.append(Paragraph(
            "exiftool non disponible : extraction EXIF désactivée.",
            styles["StatusDesc"]))

    files = data.get("files", [])
    if files:
        story.append(Paragraph("Liste des fichiers image", styles["SectionTitle"]))
        story.append(Paragraph(
            "Chemin de partition, signature SHA-256, taille, date de "
            "modification et type MIME de chaque fichier analysé.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(files_table(files, styles, "images"))
    else:
        story.append(Paragraph("Aucun fichier image trouvé lors de l'analyse.",
                               styles["StatusDesc"]))


def _section_videos(story, styles, data):
    """Section résultats : analyse des fichiers vidéo."""
    total_files = int(data.get("total_files", 0))
    video_count = int(data.get("video_count", 0))
    types = data.get("types", {})
    duration_ok = int(data.get("duration_ok", 0))
    duration_fail = int(data.get("duration_fail", 0))
    ffprobe_available = bool(data.get("ffprobe_available", False))
    durations = data.get("durations", {})

    story.append(Paragraph("Résultat de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Fichiers totaux analysés", str(total_files)),
        ("Fichiers vidéo détectés", str(video_count)),
    ]))

    story.append(Paragraph("Répartition par type MIME", styles["SectionTitle"]))
    if types:
        type_rows = sorted(types.items(), key=lambda x: -int(x[1]))
        story.append(repartition_table("Type MIME",
                                       [(k, int(v)) for k, v in type_rows],
                                       styles))
    else:
        story.append(Paragraph("Aucune donnée de répartition disponible.",
                               styles["StatusDesc"]))

    story.append(Paragraph("Métadonnées ffprobe", styles["SectionTitle"]))
    if ffprobe_available:
        story.append(info_table([
            ("Fichiers avec durée extraite", str(duration_ok)),
            ("Fichiers sans durée", str(duration_fail)),
        ]))
    else:
        story.append(Paragraph(
            "ffprobe non disponible : extraction durée/résolution désactivée.",
            styles["StatusDesc"]))

    files = data.get("files", [])
    if files:
        story.append(Paragraph("Liste des fichiers vidéo", styles["SectionTitle"]))
        story.append(Paragraph(
            "Chemin de partition, signature SHA-256, taille, date de "
            "modification et type MIME de chaque fichier analysé.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(files_table(files, styles, "videos"))
    else:
        story.append(Paragraph("Aucun fichier vidéo trouvé lors de l'analyse.",
                               styles["StatusDesc"]))


def _section_audio(story, styles, data):
    """Section résultats : analyse des fichiers audio."""
    total_files = int(data.get("total_files", 0))
    audio_count = int(data.get("audio_count", 0))
    types = data.get("types", {})
    duration_ok = int(data.get("duration_ok", 0))
    duration_fail = int(data.get("duration_fail", 0))
    ffprobe_available = bool(data.get("ffprobe_available", False))
    durations = data.get("durations", {})

    story.append(Paragraph("Résultat de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Fichiers totaux analysés", str(total_files)),
        ("Fichiers audio détectés", str(audio_count)),
    ]))

    story.append(Paragraph("Répartition par type MIME", styles["SectionTitle"]))
    if types:
        type_rows = sorted(types.items(), key=lambda x: -int(x[1]))
        story.append(repartition_table("Type MIME",
                                       [(k, int(v)) for k, v in type_rows],
                                       styles))
    else:
        story.append(Paragraph("Aucune donnée de répartition disponible.",
                               styles["StatusDesc"]))

    story.append(Paragraph("Métadonnées ffprobe", styles["SectionTitle"]))
    if ffprobe_available:
        story.append(info_table([
            ("Fichiers avec durée extraite", str(duration_ok)),
            ("Fichiers sans durée", str(duration_fail)),
        ]))
    else:
        story.append(Paragraph(
            "ffprobe non disponible : extraction durée/débit désactivée.",
            styles["StatusDesc"]))

    files = data.get("files", [])
    if files:
        story.append(Paragraph("Liste des fichiers audio", styles["SectionTitle"]))
        story.append(Paragraph(
            "Chemin de partition, signature SHA-256, taille, date de "
            "modification et type MIME de chaque fichier analysé.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(files_table(files, styles, "audio"))
    else:
        story.append(Paragraph("Aucun fichier audio trouvé lors de l'analyse.",
                               styles["StatusDesc"]))


def _section_office(story, styles, data):
    """Section résultats : analyse des fichiers bureautiques."""
    total_files = int(data.get("total_files", 0))
    office_count = int(data.get("office_count", 0))
    categories = data.get("categories", {})
    formats = data.get("formats", {})

    story.append(Paragraph("Résultat de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Fichiers totaux analysés", str(total_files)),
        ("Fichiers bureautiques détectés", str(office_count)),
    ]))

    # Statistiques par catégorie
    cat_labels = {
        "document": "Document",
        "spreadsheet": "Tableur",
        "presentation": "Présentation",
        "pdf": "PDF",
        "rtf": "RTF",
    }
    if categories:
        story.append(Paragraph("Répartition par catégorie", styles["SectionTitle"]))
        cat_rows = [(cat_labels.get(k, k), int(v))
                    for k, v in sorted(categories.items(),
                                       key=lambda x: -int(x[1]))]
        story.append(repartition_table("Catégorie", cat_rows, styles))
    else:
        story.append(Paragraph("Aucune donnée de répartition disponible.",
                               styles["StatusDesc"]))

    # Statistiques par format (extension)
    if formats:
        story.append(Paragraph("Répartition par format", styles["SectionTitle"]))
        fmt_rows = [(k, int(v)) for k, v in sorted(formats.items(),
                                                   key=lambda x: -int(x[1]))]
        story.append(repartition_table("Format", fmt_rows, styles))
    else:
        story.append(Paragraph("Aucune donnée de format disponible.",
                               styles["StatusDesc"]))

    files = data.get("files", [])
    if files:
        story.append(Paragraph("Liste des fichiers bureautiques",
                               styles["SectionTitle"]))
        story.append(Paragraph(
            "Chemin de partition, signature SHA-256, taille, date de "
            "modification et extension de chaque fichier analysé.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(files_table(files, styles, "office"))
    else:
        story.append(Paragraph("Aucun fichier bureautique trouvé lors de l'analyse.",
                               styles["StatusDesc"]))


def _section_archives(story, styles, data):
    """Section résultats : analyse des fichiers archives."""
    total_files = int(data.get("total_files", 0))
    archive_count = int(data.get("archive_count", 0))
    types = data.get("types", {})
    protected_count = int(data.get("protected_count", 0))
    protected_available = bool(data.get("protected_available", False))

    story.append(Paragraph("Résultat de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Fichiers totaux analysés", str(total_files)),
        ("Fichiers archives détectés", str(archive_count)),
    ]))

    story.append(Paragraph("Répartition par type MIME", styles["SectionTitle"]))
    if types:
        type_rows = sorted(types.items(), key=lambda x: -int(x[1]))
        story.append(repartition_table("Type MIME",
                                       [(k, int(v)) for k, v in type_rows],
                                       styles))
    else:
        story.append(Paragraph("Aucune donnée de répartition disponible.",
                               styles["StatusDesc"]))

    story.append(Paragraph("Archives protégées par mot de passe",
                           styles["SectionTitle"]))
    if protected_available:
        story.append(info_table([
            ("Archives protégées détectées", str(protected_count)),
        ]))
    else:
        story.append(Paragraph(
            "7za non disponible : détection de la protection par mot de "
            "passe désactivée.",
            styles["StatusDesc"]))

    files = data.get("files", [])
    if files:
        story.append(Paragraph("Liste des fichiers archives",
                               styles["SectionTitle"]))
        story.append(Paragraph(
            "Chemin de partition, signature SHA-256, taille, date de "
            "modification et type MIME de chaque fichier analysé.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(files_table(files, styles, "archives"))
    else:
        story.append(Paragraph("Aucun fichier archive trouvé lors de l'analyse.",
                               styles["StatusDesc"]))


def _section_crypto(story, styles, data):
    """Section résultats : analyse des fichiers verrouillés (crypto)."""
    total_files = int(data.get("total_files", 0))
    candidate_count = int(data.get("candidate_count", 0))
    locked_count = int(data.get("locked_count", 0))
    types = data.get("types", {})
    lock_method_available = bool(data.get("lock_method_available", False))

    story.append(Paragraph("Résultat de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Fichiers totaux analysés", str(total_files)),
        ("Fichiers candidats (archives + documents)", str(candidate_count)),
        ("Fichiers verrouillés détectés", str(locked_count)),
    ]))

    story.append(Paragraph("Répartition par type MIME", styles["SectionTitle"]))
    if types:
        type_rows = sorted(types.items(), key=lambda x: -int(x[1]))
        story.append(repartition_table("Type MIME",
                                       [(k, int(v)) for k, v in type_rows],
                                       styles))
    else:
        story.append(Paragraph("Aucun fichier verrouillé : aucune répartition.",
                               styles["StatusDesc"]))

    story.append(Paragraph("Méthode de détection", styles["SectionTitle"]))
    if lock_method_available:
        story.append(info_table([
            ("Outil utilisé", "7za (polyvalent) + file (fallback)"),
        ]))
    else:
        story.append(Paragraph(
            "7za non disponible : détection limitée à la signature de file.",
            styles["StatusDesc"]))

    files = data.get("files", [])
    if files:
        story.append(Paragraph("Liste des fichiers verrouillés",
                               styles["SectionTitle"]))
        story.append(Paragraph(
            "Chemin de partition, signature SHA-256, taille, date de "
            "modification et type MIME de chaque fichier confirmé comme "
            "verrouillé (protégé par mot de passe ou chiffré).",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(files_table(files, styles, "crypto"))
    else:
        story.append(Paragraph("Aucun fichier verrouillé trouvé lors de l'analyse.",
                               styles["StatusDesc"]))


def _section_entropy(story, styles, data):
    """Section résultats : analyse des fichiers à forte entropie."""
    total_files = int(data.get("total_files", 0))
    candidate_count = int(data.get("candidate_count", 0))
    entropy_count = int(data.get("entropy_count", 0))
    entropy_available = bool(data.get("entropy_available", False))
    threshold = int(data.get("threshold", 9800))
    min_size = int(data.get("min_size", 4194304))
    aligned_count = int(data.get("aligned_count", 0))

    story.append(Paragraph("Résultat de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Fichiers totaux analysés", str(total_files)),
        ("Candidats (octet-stream >= seuil)", str(candidate_count)),
        ("Fichiers à forte entropie", str(entropy_count)),
    ]))

    story.append(Paragraph("Paramètres de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Seuil d'entropie",
         f"{threshold // 100}.{threshold % 100:02d}%"),
        ("Taille minimale", _human_size(min_size)),
        ("Fichiers alignés (secteur 512 o)", str(aligned_count)),
    ]))

    story.append(Paragraph("Méthode de calcul", styles["SectionTitle"]))
    if entropy_available:
        story.append(info_table([
            ("Outil utilisé", "zstd (taux de compression)"),
        ]))
    else:
        story.append(Paragraph(
            "zstd non disponible : calcul d'entropie désactivé.",
            styles["StatusDesc"]))

    files = data.get("files", [])
    if files:
        story.append(Paragraph("Liste des fichiers à forte entropie",
                               styles["SectionTitle"]))
        story.append(Paragraph(
            "Chemin de partition, signature SHA-256, taille, date de "
            "modification et type MIME de chaque fichier analysé.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(files_table(files, styles, "entropy"))
    else:
        story.append(Paragraph("Aucun fichier à forte entropie trouvé lors de l'analyse.",
                               styles["StatusDesc"]))


def _section_formataudit(story, styles, data):
    """Section résultats : audit de format ciblé (mismatch + entropie)."""
    total_targets = int(data.get("total_targets", 0))
    audited = int(data.get("audited", 0))
    skipped = int(data.get("skipped", 0))
    mismatch_count = int(data.get("mismatch_count", 0))
    high_entropy_count = int(data.get("high_entropy_count", 0))
    binwalk_hits = int(data.get("binwalk_hits", 0))
    binwalk_available = bool(data.get("binwalk_available", False))
    signatures_active = int(data.get("signatures_active", 0))
    files = data.get("files", [])

    story.append(Paragraph("Résultat de l'audit", styles["SectionTitle"]))
    rows = [
        ("Fichiers ciblés par l'audit", str(total_targets)),
        ("Extensions trompeuses", str(mismatch_count)),
        ("Fichiers à forte entropie", str(high_entropy_count)),
    ]
    if skipped:
        rows.append(("Fichiers non audités (limite atteinte)", str(skipped)))
    story.append(info_table(rows))

    story.append(Paragraph("Méthode d'audit", styles["SectionTitle"]))
    method_rows = [
        ("Signatures forensiques locales", str(signatures_active)),
        ("Cibles", "extensions trompeuses + octet-stream"),
        ("Seuil de forte entropie", ">= 7.50 (Shannon, échantillon 4 Mo)"),
    ]
    if binwalk_available:
        method_rows.append(("binwalk", "installé — scan ciblé actif"))
    else:
        method_rows.append(
            ("binwalk", "non installé — signatures locales uniquement"))
    story.append(info_table(method_rows))
    story.append(Paragraph(
        "Chaque fichier ciblé est analysé par contenu : entropie (données "
        "chiffrées ou compressées qui se déguisent), signatures forensiques "
        "locales (identification du vrai format indépendamment du nom) et "
        "binwalk ciblé (contenu embarqué ou concaténé après la fin "
        "officielle du fichier).",
        styles["StatusDesc"]))

    if files:
        story.append(Paragraph("Fichiers audités", styles["SectionTitle"]))
        story.append(Paragraph(
            "Fichiers dont l'extension ment sur le contenu ou présentant "
            "des données à forte entropie. Priorité d'analyse pour "
            "l'opérateur.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        headers = [_display(x) for x in ("Chemin relatif", "Ext.", "Format réel",
                                        "Entropie", "Signatures trouvées")]
        rows = []
        for f in files:
            rel = str(f.get("path", ""))
            ext = os.path.splitext(rel)[1].lstrip(".") if rel else ""
            signatures = ", ".join(str(sig) for sig in f.get("signatures", []))
            marks = []
            if f.get("extension_mismatch"):
                marks.append(_display("extension trompeuse"))
            if f.get("high_entropy"):
                marks.append(_display("forte entropie"))
            if signatures:
                marks.append(signatures)
            rows.append((rel, ext, str(f.get("mime_type", "")),
                         f"{float(f.get('entropy', 0)):.2f}", " ; ".join(marks)))
        tbl = av_detail_table(headers, rows, [60, 13, 35, 16, 46], styles)
        story.append(tbl)
    else:
        story.append(Paragraph(
            "Aucun fichier suspect détecté : aucune extension trompeuse "
            "et aucun octet-stream à forte entropie dans l'index du "
            "recensement.",
            styles["StatusDesc"]))


def _section_bigfiles(story, styles, data):
    """Section résultats : analyse des fichiers volumineux."""
    total_files = int(data.get("total_files", 0))
    bigfile_count = int(data.get("bigfile_count", 0))
    sparse_count = int(data.get("sparse_count", 0))
    min_size_mb = int(data.get("min_size_mb", 512))
    types = data.get("types", {})

    story.append(Paragraph("Résultat de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Fichiers totaux analysés", str(total_files)),
        ("Fichiers volumineux détectés", str(bigfile_count)),
    ]))

    story.append(Paragraph("Paramètres de l'analyse", styles["SectionTitle"]))
    story.append(info_table([
        ("Taille minimale", f"{min_size_mb} Mo"),
        ("Fichiers creux (octets nuls)", str(sparse_count)),
        ("Fichiers non creux", str(bigfile_count - sparse_count)),
    ]))

    story.append(Paragraph("Répartition par type MIME", styles["SectionTitle"]))
    if types:
        type_rows = sorted(types.items(), key=lambda x: -int(x[1]))
        story.append(repartition_table("Type MIME",
                                       [(k, int(v)) for k, v in type_rows],
                                       styles))
    else:
        story.append(Paragraph("Aucune donnée de répartition disponible.",
                               styles["StatusDesc"]))

    files = data.get("files", [])
    if files:
        story.append(Paragraph("Liste des fichiers volumineux",
                               styles["SectionTitle"]))
        story.append(Paragraph(
            "Chemin de partition, signature SHA-256, taille, date de "
            "modification et type MIME de chaque fichier analysé.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(files_table(files, styles, "bigfiles"))
    else:
        story.append(Paragraph("Aucun fichier volumineux trouvé lors de l'analyse.",
                               styles["StatusDesc"]))


def _format_bytes(size):
    """Formate une taille en octets en notation lisible (Ko/Mo/Go)."""
    size = int(size)
    if size < 1024:
        return f"{size} o"
    for unit in ("Ko", "Mo", "Go", "To"):
        size /= 1024.0
        if size < 1024:
            return f"{size:.1f} {unit}"
    return f"{size:.1f} Po"


def _section_custody(story, styles, data):
    """Section r\u00e9sultats : cha\u00eene de custody en tableau chronologique."""
    entries = data.get("entries", [])
    story.append(Paragraph("R\u00e9sultat de la tra\u00e7abilit\u00e9",
                          styles["SectionTitle"]))
    story.append(Paragraph(
        "Journal chronologique des actions de la chasse (montage, "
        "analyses, d\u00e9montage). Chaque action est horodat\u00e9e et "
        "associ\u00e9e \u00e0 l'op\u00e9rateur.",
        styles["StatusDesc"]))
    story.append(Spacer(1, 10))
    if not entries:
        story.append(Paragraph(
            "Aucun \u00e9v\u00e9nement de custody enregistr\u00e9.",
            styles["StatusDesc"]))
        return
    headers = [
        Paragraph("Horodatage", styles["TableLabel"]),
        Paragraph("Op\u00e9rateur", styles["TableLabel"]),
        Paragraph("Action", styles["TableLabel"]),
        Paragraph("Statut", styles["TableLabel"]),
        Paragraph("D\u00e9tail", styles["TableLabel"]),
    ]
    ts_style = ParagraphStyle(
        name="CustodyTs", fontName=MONO_FONT, fontSize=9,
        textColor=COLOR_DARK, leading=12)
    cell_style = ParagraphStyle(
        name="CustodyCell", fontName=BODY_FONT, fontSize=9,
        textColor=COLOR_DARK, leading=10)
    msg_style = ParagraphStyle(
        name="CustodyMsg", fontName=BODY_FONT, fontSize=9,
        textColor=COLOR_DARK, leading=10)
    status_ok = ParagraphStyle(
        name="CustodyOk", fontName=BOLD_FONT, fontSize=9,
        textColor=COLOR_SUCCESS, leading=10)
    status_err = ParagraphStyle(
        name="CustodyErr", fontName=BOLD_FONT, fontSize=9,
        textColor=COLOR_DANGER, leading=10)
    data_rows = [headers]
    for index, e in enumerate(entries, 1):
        status = str(e.get("status", ""))
        failed = status.lower() in {"error", "erreur", "failed"}
        successful = status.lower() in {"ok", "success"}
        st_style = status_err if failed else status_ok if successful else cell_style
        marker = "[!] " if failed else "[+] " if successful else "[i] "
        timestamp = str(e.get("timestamp") or ("Not available" if _english() else "Non renseigné"))
        data_rows.append([
            _ReportParagraph(f"<b>{index:02}.</b><br/>{esc(timestamp)}", ts_style),
            Paragraph(esc(str(e.get("user", ""))), cell_style),
            Paragraph(esc(str(e.get("action", ""))), cell_style),
            Paragraph(esc(marker + status), st_style),
            Paragraph(esc(str(e.get("message", ""))), msg_style),
        ])
    col_widths = [30 * mm, 25 * mm, 30 * mm, 18 * mm, 67 * mm]
    table = Table(data_rows, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, 0), 1, COLOR_ACCENT),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, COLOR_BORDER),
    ]
    for i in range(1, len(data_rows)):
        if i % 2 == 0:
            style_cmds.append(
                ("BACKGROUND", (0, i), (-1, i), COLOR_ROW_ALT))
    table.setStyle(TableStyle(style_cmds))
    story.append(table)


def _section_census(story, styles, data):
    """Section résultats : recensement et dédoublonnage des fichiers."""
    total_files = int(data.get("total_files", 0))
    duplicate_count = int(data.get("duplicate_count", 0))
    duplicate_groups = int(data.get("duplicate_groups", 0))
    safe_filtered_count = int(data.get("safe_filtered_count", 0))
    checksafe_active = bool(data.get("checksafe_active", False))
    checksafe_base_name = bool(data.get("checksafe_base_name", False))
    checksafe_base_hash = bool(data.get("checksafe_base_hash", False))
    mime_stats = data.get("mime_stats", {})
    mime_ext_stats = data.get("mime_ext_stats", [])
    dup_doc = data.get("dup_doc", [])
    mismatch_count = int(data.get("mismatch_count", 0))
    mismatch_files = data.get("mismatch_files", [])
    db_path = data.get("db_path", "")
    db_sha256 = data.get("db_sha256", "")
    tsv_path = data.get("tsv_path", "")

    story.append(Paragraph("Résultat du recensement", styles["SectionTitle"]))
    result_rows = [
        ("Fichiers recensés", str(total_files)),
        ("Doublons marqués (conservés)", str(duplicate_count)),
        ("Groupes de doublons", str(duplicate_groups)),
        ("Fichiers sains filtrés (checksafe)", str(safe_filtered_count)),
    ]
    if data.get("scan_status") == "partial":
        result_rows.insert(0, ("Couverture", f"Inventaire partiel ({int(data['error_count'])} diagnostics dans SQLite)"))
    story.append(info_table(result_rows))

    story.append(Paragraph("Filtrage checksafe", styles["SectionTitle"]))
    if checksafe_active:
        bases = []
        if checksafe_base_name:
            bases.append("base de noms (files.safe.name)")
        if checksafe_base_hash:
            bases.append("base de signatures (files.safe.hash)")
        story.append(info_table([
            ("Base(s) externe(s) utilisée(s)", esc(" / ".join(bases))),
            ("Fichiers retirés comme sains", str(safe_filtered_count)),
        ]))
    else:
        story.append(Paragraph(
            "Aucune base externe trouvée dans /stockage : checksafe ne filtre "
            "rien. C'est le comportement attendu et documenté dans le rapport.",
            styles["StatusDesc"]))

    story.append(Paragraph("Extensions trompeuses", styles["SectionTitle"]))
    if mismatch_count > 0 and mismatch_files:
        story.append(Paragraph(
            f"{mismatch_count} fichier(s) dont l'extension ne correspond pas "
            "au format réel du contenu (ex. un fichier .jpg qui est en "
            "réalité un exécutable). Ces fichiers sont des cibles "
            "prioritaires pour l'analyse de contenu.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        rows = [(m.get("path", ""),
                 f'{m.get("extension") or "—"} → {m.get("mime_type") or "—"}',
                 m.get("expected_format") or "—") for m in mismatch_files]
        tbl = av_detail_table(
            [_display("Chemin relatif"),
             "Apparent → detected" if _english() else "Apparent → détecté",
             _display("Format attendu")],
            rows, [79, 56, 35], styles)
        story.append(tbl)
        if mismatch_count > len(mismatch_files):
            story.append(Spacer(1, 4))
            story.append(Paragraph(
                f"Liste limitée aux {len(mismatch_files)} premiers fichiers ; "
                f"{mismatch_count - len(mismatch_files)} autre(s) dans la base "
                "SQLite et l'export TSV du projet.",
                styles["StatusDesc"]))
    elif mismatch_count > 0:
        story.append(Paragraph(
            f"{mismatch_count} fichier(s) avec extension trompeuse détecté(s) "
            "(liste détaillée non transmise).",
            styles["StatusDesc"]))
    else:
        story.append(Paragraph(
            "Aucune extension trompeuse détectée : pour chaque fichier dont "
            "l'extension est connue, le format réel du contenu correspond à "
            "l'extension annoncée.",
            styles["StatusDesc"]))

    story.append(Paragraph("Répartition par type MIME", styles["SectionTitle"]))
    if mime_ext_stats:
        story.append(mime_ext_table(mime_ext_stats, styles))
    elif mime_stats:
        type_rows = sorted(mime_stats.items(), key=lambda x: -int(x[1]))
        story.append(repartition_table("Type MIME",
                                       [(k, int(v)) for k, v in type_rows],
                                       styles))
    else:
        story.append(Paragraph("Aucune donnée de répartition disponible.",
                               styles["StatusDesc"]))

    story.append(Paragraph("Base SQLite (livrable forensique)",
                           styles["SectionTitle"]))
    if db_path:
        sig_rows = [
            ("Chemin de la base", esc(db_path)),
            ("Signature SHA-256", esc(db_sha256 or "(échec)")),
        ]
        if tsv_path:
            sig_rows.append(("Export TSV (régénérable)", esc(tsv_path)))
        story.append(info_table(sig_rows))
        story.append(Spacer(1, 8))
        story.append(Paragraph(
            "L'inventaire détaillé de chaque fichier (chemin relatif, hash "
            "SHA-256, taille, dates mtime/atime/ctime/btime, type MIME, "
            "extension, mode/uid/gid, marquage des doublons et filtrage "
            "checksafe) est stocké dans la base SQLite et l'export TSV du "
            "dossier du projet, livrables forensiques signés ci-dessus.",
            styles["StatusDesc"]))
    else:
        story.append(Paragraph(
            "Aucun projet actif : la base SQLite et l'export TSV n'ont pas "
            "été écrits. L'inventaire détaillé de chaque fichier (chemin, hash "
            "SHA-256, taille, dates, type MIME, marquage des doublons) n'est "
            "donc pas disponible ; relancez le recensement avec un projet "
            "actif pour générer la base SQLite.",
            styles["StatusDesc"]))

    # Résumé concis des doublons : sur un gros disque, lister chaque groupe
    # de doublons multiplie les pages du rapport. On n'indique que les
    # compteurs ; le détail (groupes, emplacements) reste dans la base
    # SQLite et l'export TSV du projet, livrables forensiques signés.
    dup_summary = data.get("dup_doc")
    if isinstance(dup_summary, dict) and (
            int(dup_summary.get("duplicate_groups", 0)) > 0
            or int(dup_summary.get("duplicate_files", 0)) > 0):
        story.append(Paragraph("Doublons (résumé)", styles["SectionTitle"]))
        story.append(Paragraph(
            "Chaque fichier dupliqué est conservé dans l'inventaire. Le "
            "détail des groupes et de leurs emplacements figure dans la base "
            "SQLite et l'export TSV du dossier du projet.",
            styles["StatusDesc"]))
        story.append(info_table([
            ("Groupes de doublons",
             str(int(dup_summary.get("duplicate_groups", 0)))),
            ("Fichiers impliqués",
             str(int(dup_summary.get("duplicate_files", 0)))),
            ("Copies redondantes",
             str(int(dup_summary.get("redundant_copies", 0)))),
            ("Volume redondant",
             _format_bytes(int(dup_summary.get("redundant_bytes", 0)))),
        ]))

    # Static tree view replaces repeated full-path directory table.
    dir_stats = data.get("dir_stats", [])
    if dir_stats:
        flagged = flagged_folders(entry.get("path", "") for entry in data.get("mismatch_files", []))
        story.append(Paragraph(_display("Fichiers par dossier"), styles["SectionTitle"]))
        if flagged:
            story.append(Paragraph("[!] Directory with reported files" if _english()
                                   else "[!] Dossier contenant des fichiers signalés", styles["StatusDesc"]))
        story.append(Paragraph(_display(
            "Arborescence hiérarchique des dossiers. Chaque compteur indique les fichiers "
            "directement présents dans le dossier, sans inclure les sous-dossiers. "
            "Les chemins complets restent dans la base SQLite et le TSV."),
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        story.append(directory_tree_table(dir_stats, styles, flagged))


def _parse_clamav_log(log_path):
    """Extrait le résumé d'un log clamscan."""
    info = {"infected": "0", "scanned": "0", "scanned_dirs": "",
            "engine": "", "known_viruses": "", "data_scanned": "",
            "time": "", "start_date": "", "end_date": "",
            "infected_files": [], "warnings": []}
    if not log_path or not os.path.exists(log_path):
        return info
    # Nom du dossier scanné déduit du nom de fichier clamav_<target>_<stamp>.log
    base = os.path.basename(log_path)
    m = re.match(r"clamav_(.*)_\d{8}_\d{6}\.log$", base)
    if m:
        info["target"] = m.group(1)
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace", newline="\n") as fh:
            content = fh.read()
    except OSError:
        return info
    patterns = {
        "scanned": r"Scanned files:\s*(\d+)",
        "scanned_dirs": r"Scanned directories:\s*(\d+)",
        "infected": r"Infected files:\s*(\d+)",
        "engine": r"Engine version:\s*([^\n]+)",
        "known_viruses": r"Known viruses:\s*(\d+)",
        "data_scanned": r"Data scanned:\s*([^\n]+)",
        "time": r"Time:\s*([^\n]+)",
        "start_date": r"Start Date:\s*([^\n]+)",
        "end_date": r"End Date:\s*([^\n]+)",
    }
    info["summary_recorded"] = all(re.search(patterns[key], content, re.IGNORECASE)
                                   for key in ("scanned", "infected"))
    for key, pat in patterns.items():
        m = re.search(pat, content, re.IGNORECASE)
        if m:
            info[key] = m.group(1).strip()
    for line in content.split("\n"):
        line = line.removesuffix("\r")
        stripped = line.strip()
        if re.match(r"^(?:LibClamAV\s+)?(?:Warning|Error)\b", stripped, re.I):
            info["warnings"].append(stripped)
        if detection := clamav_detection(line):
            path, signature = detection
            info["infected_files"].append({"path": path, "signature": signature})
    return info


def _format_clamav_date(raw):
    """Convertit une date ClamAV (2026:09:10 16:55:41) en jj/mm/aaaa à HH:MM:SS."""
    if not raw:
        return "(non disponible)"
    text = str(raw).strip()
    m = re.match(r"(\d{4}):(\d{2}):(\d{2})\s+(\d{2}):(\d{2}):(\d{2})", text)
    if m:
        return (f"{m.group(3)}/{m.group(2)}/{m.group(1)} à "
                f"{m.group(4)}:{m.group(5)}:{m.group(6)}")
    m = re.match(r"(\d{4}):(\d{2}):(\d{2})", text)
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    return text


def _section_usbhid(story, styles, data):
    """Section résultats : triage USB anti-Rubber Ducky (interfaces HID)."""
    baseline_count = int(data.get("baseline_count", 0))
    after_count = int(data.get("after_count", 0))
    new_count = int(data.get("new_count", 0))
    hid_count = int(data.get("hid_count", 0))
    protected_count = int(data.get("protected_count", 0))
    blocked_count = int(data.get("blocked_count", 0))
    block_fail_count = int(data.get("block_fail_count", 0))
    blacklisted_count = int(data.get("blacklisted_count", 0))
    devices = data.get("devices", [])

    story.append(Paragraph("Résultat du triage", styles["SectionTitle"]))
    story.append(info_table([
        ("Périphériques USB avant branchement (baseline)", str(baseline_count)),
        ("Périphériques USB après branchement", str(after_count)),
        ("Nouveaux périphériques détectés", str(new_count)),
        ("Périphériques avec interface clavier (HID)", str(hid_count)),
        ("Protégés par l'utilisateur (frappes actives)", str(protected_count)),
        ("Frappes clavier bloquées (driver usbhid délié)", str(blocked_count)),
        ("Échecs de blocage", str(block_fail_count)),
        ("Périphériques blacklistés bloqués", str(blacklisted_count)),
    ]))

    if hid_count > 0:
        story.append(Spacer(1, 10))
        alert_style = ParagraphStyle(
            name="HidAlert", fontName=BOLD_FONT, fontSize=12,
            textColor=COLOR_DANGER, leading=16)
        story.append(Paragraph(
            "⚠ ALERTE : {} périphérique(s) se présentent avec une interface "
            "clavier (HID). Un périphérique de stockage légitime ne se "
            "présente pas en clavier : ce comportement est caractéristique "
            "d'un Rubber Ducky ou d'un périphérique malveillant. Le(s) "
            "périphérique(s) signalé(s) hors liste d’autorisation ont été "
            "exclus de la sélection. Consultez les compteurs ci-dessus "
            "pour distinguer les blocages et les échecs.".format(hid_count),
            alert_style))
        story.append(Spacer(1, 10))

    if protected_count > 0:
        story.append(Spacer(1, 10))
        ok_style = ParagraphStyle(
            name="ProtectedOk", fontName=BOLD_FONT, fontSize=11,
            textColor=COLOR_SUCCESS, leading=15)
        story.append(Paragraph(
            "✔ {} périphérique(s) clavier ont été PROTÉGÉS par "
            "la liste d’autorisation. Leurs frappes restent "
            "actives et ils restent utilisables.".format(protected_count),
            ok_style))
        story.append(Spacer(1, 10))

    if devices:
        story.append(Paragraph("Périphériques apparus lors du branchement",
                                styles["SectionTitle"]))
        story.append(Paragraph(
            "Descripteurs USB de chaque périphérique détecté entre la "
            "baseline et le scan post-branchement. La colonne « Interface "
            "clavier » indique si le périphérique expose une interface "
            "HID de sous-classe clavier.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 6))
        headers = [Paragraph(h, styles["TableLabel"]) for h in (
            "Fabricant", "Produit", "VID:PID", "N° de série",
            "Interface clavier", "Statut")]
        val_style = ParagraphStyle(
            name="HidVal", fontName=BODY_FONT, fontSize=9,
            textColor=COLOR_DARK, leading=10)
        key_style = ParagraphStyle(
            name="HidKey", fontName=MONO_FONT, fontSize=9,
            textColor=COLOR_DARK, leading=10)
        rows = [headers]
        for dev in devices:
            is_hid = bool(dev.get("hid", False))
            is_protected = bool(dev.get("protected", False))
            is_blacklisted = bool(dev.get("blacklisted", False))
            if is_blacklisted:
                status_text = _display("Blacklisté — bloqué")
            elif is_hid and is_protected:
                status_text = _display("Clavier — protégé par l'analyste")
            elif is_hid:
                status_text = _display("Clavier — frappes bloquées")
            else:
                status_text = _display("Stockage")
            rows.append([
                Paragraph(esc(dev.get("manufacturer", "") or "(inconnu)"), val_style),
                Paragraph(esc(dev.get("product", "") or "(inconnu)"), val_style),
                Paragraph(esc("{}:{}".format(dev.get("vid", "?"),
                                             dev.get("pid", "?"))), key_style),
                Paragraph(esc(dev.get("serial", "") or "(absent)"), key_style),
                Paragraph(_display("OUI — clavier détecté") if is_hid else _display("Non"),
                          val_style),
                Paragraph(status_text, val_style),
            ])
        table = Table(rows, colWidths=[40 * mm, 40 * mm, 22 * mm,
                                       30 * mm, 20 * mm, 18 * mm], repeatRows=1)
        style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LINEBELOW", (0, 0), (-1, 0), 1, COLOR_ACCENT),
            ("LINEBELOW", (0, 1), (-1, -1), 0.2, COLOR_BORDER),
        ]
        for i, dev in enumerate(devices, start=1):
            if bool(dev.get("blacklisted", False)) or bool(dev.get("hid", False)):
                style_cmds.append(("BACKGROUND", (0, i), (-1, i), COLOR_DANGER_BG))
            elif i % 2 == 0:
                style_cmds.append(("BACKGROUND", (0, i), (-1, i), COLOR_ROW_ALT))
        table.setStyle(TableStyle(style_cmds))
        story.append(table)
    else:
        story.append(Paragraph(
            "Le détail des nouveaux périphériques USB est indisponible." if new_count else
            "Aucun nouveau périphérique USB n'a été détecté entre la baseline et le scan post-branchement.",
            styles["StatusDesc"]))

    story.append(Spacer(1, 10))
    story.append(Paragraph("Procédure de triage", styles["SectionTitle"]))
    story.append(Paragraph(
        "La procédure oppose deux instantanés de l'état USB du poste "
        "d'analyse : un premier scan effectué périphériques débranchés "
        "(baseline), puis un second scan effectué après le branchement des "
        "périphériques à analyser. Tout périphérique apparu entre les deux "
        "est examiné au niveau de ses descripteurs USB. Une interface de "
        "classe HID (bInterfaceClass = 03) de sous-classe clavier "
        "(bInterfaceSubClass = 01) sur un périphérique censé être un "
        "stockage est l'indicateur d'un périphérique de type Rubber Ducky : "
        "ses frappes sont bloquées (déliaison du driver usbhid) et il n'est "
        "pas proposé au montage.",
        styles["StatusDesc"]))


def _clamav_totals(summaries):
    total_scanned = 0
    total_infected = 0
    all_infected = []
    for s in summaries:
        try:
            total_scanned += int(s["scanned"] or "0")
        except ValueError:
            pass
        try:
            total_infected += int(s["infected"] or "0")
        except ValueError:
            pass
        for f in s["infected_files"]:
            entry = dict(f)
            entry["target"] = s.get("target", "")
            all_infected.append(entry)
    raw_alerts = total_infected
    encrypted = [entry for entry in all_infected if entry["signature"].startswith("Heuristics.Encrypted.")]
    all_infected = [entry for entry in all_infected if not entry["signature"].startswith("Heuristics.Encrypted.")]
    total_infected = max(0, raw_alerts - len({(entry["target"], entry["path"]) for entry in encrypted} - {(entry["target"], entry["path"]) for entry in all_infected}))
    return total_scanned, total_infected, raw_alerts, all_infected, encrypted


def _standalone_scan_status(summaries):
    scanned, threats, _, _, encrypted = _clamav_totals(summaries)
    if threats:
        return (_display("MENACES DÉTECTÉES"),
                "See the scan details." if _english() else "Voir le détail du scan.", "danger")
    if encrypted or not scanned or not all(item.get("summary_recorded") and not item["warnings"] for item in summaries):
        return ("Coverage not confirmed" if _english() else "Couverture non confirmée",
                "See the scan limitations." if _english() else "Voir les limites du scan.", "warning")
    return (_display("AUCUNE MENACE DÉTECTÉE"),
            "Result for scanned files only." if _english() else "Résultat limité aux fichiers analysés.",
            "success")


def _section_clamav(story, styles, log_paths, action, options, *, status=None, show_engine=True, assessment=None, show_findings=True):
    """Section résultats : scan antivirus ClamAV (un ou plusieurs dossiers).

    ``log_paths`` est une liste de chemins de journaux clamscan. Quand elle
    contient plusieurs dossiers, un résumé global consolidé est produit (total
    scanné / infecté) suivi d'un détail par dossier puis des menaces.
    """
    if isinstance(log_paths, str):
        log_paths = [log_paths]
    summaries = [_parse_clamav_log(p) for p in log_paths]
    summaries = [s for s in summaries if s["scanned"] or s["infected"]
                 or s["infected_files"]]
    if not summaries:
        summaries = [_parse_clamav_log(log_paths[0] if log_paths else "")]

    total_scanned, total_infected, raw_alerts, all_infected, encrypted = _clamav_totals(summaries)
    is_clean = total_infected == 0
    multi = len(summaries) > 1

    if assessment is not None:
        total_infected = assessment["threats"]
        is_clean = total_infected == 0
    if assessment is not None:
        pass  # The consolidated caller renders execution and verdict separately.
    elif status is None and not all(s.get("summary_recorded") and not s["warnings"] for s in summaries):
        story.append(Paragraph("Coverage not confirmed" if _english() else "Couverture non confirmée",
                               styles["StatusDesc"]))
    elif status in {"partial", "failed"}:
        label = "SCAN INCOMPLET" if status == "partial" else "ÉCHEC DU SCAN"
        story.append(Paragraph(label, styles["StatusBigDanger"]))
    elif is_clean and encrypted:
        story.append(Paragraph("COUVERTURE INCOMPLÈTE — archives chiffrées", styles["StatusDesc"]))
    elif is_clean:
        story.append(status_panel(
            _display("AUCUNE MENACE DÉTECTÉE"),
            _display(f"Le scan de {total_scanned} fichier(s) n'a révélé aucune infection dans les fichiers analysés."),
            styles, tone="success"))
    else:
        story.append(status_panel(
            _display(f"{total_infected} MENACE(S) DÉTECTÉE(S)"),
            _display(f"Le scan de {total_scanned} fichier(s) a détecté {total_infected} fichier(s) infecté(s). "
                     "Le détail des menaces est présenté ci-dessous."),
            styles, tone="danger"))
    story.append(Spacer(1, 18))
    story.append(Paragraph("Résultat du scan", styles["SectionTitle"]))
    result_rows = [
        ("Statut", {"complete": "SCAN TERMINÉ", "partial": "SCAN INCOMPLET", "failed": "ÉCHEC DU SCAN"}.get(
            status, _standalone_scan_status(summaries)[0])),
        ("Dossiers analysés", str(len(summaries))),
        ("Fichiers scannés", str(total_scanned)),
        ("Alertes ClamAV brutes", str(raw_alerts)),
        ("Fichiers avec détection", str(total_infected)),
        ("Alertes de chiffrement", str(len(encrypted))),
    ]
    ref = summaries[0]
    total_dirs = 0
    for s in summaries:
        try:
            total_dirs += int(s.get("scanned_dirs", "") or "0")
        except ValueError:
            pass
    if total_dirs:
        result_rows.append(("Dossiers scannés (total)", str(total_dirs)))
    total_data = ref.get("data_scanned", "")
    if total_data and not multi:
        result_rows.append(("Données analysées", esc(total_data)))
    if ref.get("time") and not multi:
        result_rows.append(("Durée du scan", esc(ref["time"])))
    story.append(info_table(result_rows))
    story.append(Paragraph("Configuration du scan", styles["SectionTitle"]))
    story.append(info_table([
        ("Action sur infectés", esc(action or "aucune")),
        ("Options clamscan", esc(options or "défaut")),
    ]))
    engine_rows = []
    if ref["engine"]:
        engine_rows.append(("Version ClamAV", esc(ref["engine"])))
    if ref["known_viruses"]:
        engine_rows.append(("Signatures connues", esc(ref["known_viruses"])))
    if ref["start_date"]:
        engine_rows.append(("Début du scan",
                            esc(_format_clamav_date(ref["start_date"]))))
    if ref["end_date"]:
        engine_rows.append(("Fin du scan",
                            esc(_format_clamav_date(ref["end_date"]))))
    if engine_rows and show_engine:
        story.append(Paragraph("Moteur antivirus", styles["SectionTitle"]))
        engine_table = info_table(engine_rows)
        if status is not None:
            heading = story.pop()
            story.append(KeepTogether([heading, engine_table]))
        else:
            story.append(engine_table)

    # --- Render a readable tree instead of overflowing target-path columns. ---
    if multi:
        story.append(Spacer(1, 14))
        story.append(Paragraph(_display("Résultat par dossier scanné"),
                               styles["SectionTitle"]))
        story.append(scan_directory_tree_table(summaries, styles))

    if show_findings and all_infected and assessment is not None:
        story.append(Paragraph("Alertes ClamAV enregistrées", styles["SectionTitle"]))
        story.append(threats_table(all_infected, styles))
    elif show_findings and all_infected:
        story.append(Spacer(1, 12))
        story.append(Paragraph("Détail des menaces détectées",
                               styles["SectionTitle"]))
        story.append(Paragraph(
            f"{total_infected} fichier(s) infecté(s) ont été identifiés "
            f"lors du scan. Le tableau ci-dessous présente le chemin de "
            f"chaque fichier et la signature du malware détecté.",
            styles["StatusDesc"]))
        story.append(Spacer(1, 12))
        story.append(threats_table(all_infected, styles))
    if show_findings and encrypted:
        story.append(Paragraph("Archives chiffrées non inspectées", styles["SectionTitle"]))
        story.append(threats_table(encrypted, styles))
    return {"summaries": summaries, "scanned_count": total_scanned,
            "infected_count": total_infected, "is_clean": is_clean}


# --------------------------------------------------------------------------- #
#  Assemblage du rapport
# --------------------------------------------------------------------------- #

_SECTION_DISPATCH = {
    "usbhid": _section_usbhid,
    "images": _section_images,
    "videos": _section_videos,
    "audio": _section_audio,
    "office": _section_office,
    "archives": _section_archives,
    "crypto": _section_crypto,
    "entropy": _section_entropy,
    "bigfiles": _section_bigfiles,
    "census": _section_census,
    "formataudit": _section_formataudit,
    "custody": _section_custody,
}


class VigilTOCDoc(SimpleDocTemplate):
    """Register stable destinations during each TOC layout pass."""
    def afterFlowable(self, flowable):
        key = getattr(flowable, "_vigil_toc_key", None)
        if key is not None:
            title = flowable._vigil_toc_title
            self.canv.bookmarkHorizontalAbsolute(key, self.frame._y + flowable.height)
            self.canv.addOutlineEntry(title, key, level=0)
            self.notify("TOCEntry", (0, esc(title), self.page, key))


def insert_report_toc(story, styles, position):
    """Index numbered result headings and retain the signature destination."""
    headings = [p for p in story[position:]
                if isinstance(p, _ReportParagraph) and p.style.name == "SectionTitle"]
    for index, heading in enumerate(headings, 1):
        heading._vigil_toc_key = f"vigil_section_{index}"
        heading._vigil_toc_title = f"{index:02}. {heading.getPlainText()}"
    toc = TableOfContents()
    toc.dotsMinLevel = 0
    toc.levelStyles = [ParagraphStyle(
        name="VigilToc", fontName=BODY_FONT, fontSize=10,
        textColor=COLOR_ACCENT, leading=15, spaceAfter=3,
        leftIndent=0, firstLineIndent=0)]
    story[position:position] = [
        Paragraph("Contents" if _english() else "Sommaire", styles["ReportTitle"]),
        Spacer(1, 12), toc, PageBreak()]


def publish_pdf(doc, story, header_footer, target):
    """Render privately, then publish under the first available report name."""
    target = Path(target)
    with tempfile.TemporaryDirectory(prefix=".vigil-pdf-", dir=target.parent) as stage:
        staged = Path(stage) / "report.pdf"
        doc.filename = str(staged)
        doc.multiBuild(story, onFirstPage=header_footer, onLaterPages=header_footer,
                       canvasmaker=NumberedCanvas)
        for index in count(1):
            candidate = target if index == 1 else target.with_name(f"{target.stem}_{index}.pdf")
            try:
                candidate.open("xb").close()
            except FileExistsError:
                continue
            try:
                os.replace(staged, candidate)
            except OSError:
                candidate.unlink(missing_ok=True)
                raise
            return str(candidate)


@localized_report
def build_multi_report(sections, user, project, out_dir, sys_config=None,
                       comment="", fname_prefix="", *, report_language=None):
    """Assemble un rapport consolidé multi-analyses en un seul PDF.

    ``sections`` est une liste de tuples ``(kind, source_path, status)`` :
      - kind : identifiant de rapport (images, videos, ..., clamav, census).
      - source_path : chemin du JSON de résultat (ou du log ClamAV).
      - status : "ok" si l'analyse a réussi, "error" sinon.

    Structure : page d'accueil commune → sommaire → une section par analyse
    → page de signature.
    """

    styles = build_styles()
    story = []
    meta = _report_meta("multi")

    # --- Date d'analyse (première section disponible) ---
    date_scan = ""
    for kind, source_path, _status in sections:
        if kind == "clamav":
            logs = source_path if isinstance(source_path, list) else [source_path]
            logs = [p for p in logs if p]
            if logs:
                clamav_summary = _parse_clamav_log(logs[0])
                date_scan = _format_clamav_date(clamav_summary["start_date"])
                break
        else:
            try:
                with open(source_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                date_scan = data.get("date", "")
                break
            except (OSError, json.JSONDecodeError):
                continue

    build_front_page(story, styles, sys_config, user, project, date_scan,
                     title=meta["title"], report_name=fname_prefix, comment=comment)
    toc_position = len(story)
    story.append(Paragraph("Executive summary" if _english() else "Synthèse exécutive",
                           styles["SectionTitle"]))
    story.append(info_table([
        ("Analyses", str(len(sections))),
        ("Reported successful" if _english() else "Déclarées réussies",
         str(sum(status == "ok" for _, _, status in sections))),
    ]))
    for kind, source_path, status in sections:
        sec_title = _report_meta(kind)["title"] if kind in REPORT_META else kind
        if status != "ok":
            sec_title = ("[Execution failed] " if _english() else "[Échec d’exécution] ") + sec_title
        story.append(Paragraph(esc(sec_title), styles["SectionTitle"]))

        if status != "ok":
            story.append(Paragraph(
                f"Cette analyse n'a pas pu être exécutée correctement "
                f"(statut : {esc(status)}). Les résultats ne sont pas disponibles.",
                styles["StatusDesc"]))
            continue

        if kind == "clamav":
            logs = source_path if isinstance(source_path, list) else [source_path]
            logs = [p for p in logs if p]
            _section_clamav(story, styles, logs, "", "")
        elif kind in _SECTION_DISPATCH:
            try:
                if kind == "custody":
                    # chain_of_custody.json est un JSONL (un objet par
                    # ligne, ajoute au fil de la chasse). Par robustesse,
                    # le chargeur accepte aussi des entrees multi-lignes
                    # (pretty-print) : json.JSONDecoder consomme les
                    # objets les uns apres les autres.
                    data = {"entries": []}
                    with open(source_path, "r", encoding="utf-8") as fh:
                        raw = fh.read()
                    decoder = json.JSONDecoder()
                    pos = 0
                    n = len(raw)
                    while pos < n:
                        while pos < n and raw[pos] in " \t\r\n,":
                            pos += 1
                        if pos >= n:
                            break
                        try:
                            obj, pos = decoder.raw_decode(raw, pos)
                        except json.JSONDecodeError:
                            break
                        data["entries"].append(obj)
                else:
                    with open(source_path, "r", encoding="utf-8") as fh:
                        data = json.load(fh)
            except (OSError, json.JSONDecodeError) as exc:
                story.append(Paragraph(
                    f"Impossible de charger les résultats : {esc(str(exc))}",
                    styles["StatusDesc"]))
                continue
            _SECTION_DISPATCH[kind](story, styles, data)
        else:
            story.append(Paragraph(
                f"Type d'analyse inconnu : {esc(kind)}",
                styles["StatusDesc"]))

    # --- Pied du rapport ---
    story.append(Spacer(1, 20))
    story.append(HRFlowable(width="100%", thickness=0.5,
                            color=COLOR_BORDER, spaceAfter=8))
    story.append(Paragraph(meta["footer_desc"], styles["StatusDesc"]))
    build_signature_page(story, styles, user, meta["title"])

    # --- Rendu PDF ---
    os.makedirs(out_dir, exist_ok=True)
    # --fname-prefix remplace le prefix standard (recherche de menaces :
    # rapport_menaces ou <nom>_rapport_menaces).
    # Format du nom : rapport_<type>_<jj>-<mm>-<aaaa>_<hh>h<mm>m<ss>s.pdf
    now = datetime.now()
    stamp = now.strftime("%d-%m-%Y_%Hh%Mm%Ss")
    fname = f"{fname_prefix or meta['fname_prefix']}_{stamp}.pdf"
    out_path = os.path.join(out_dir, fname)

    insert_report_toc(story, styles, toc_position)
    doc = VigilTOCDoc(
        out_path, pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=25 * mm, bottomMargin=18 * mm,
        title=meta["doc_title"], author="Vigil",
        subject=meta["doc_subject"],
    )
    header_footer = make_header_footer(sys_config, meta["header"])
    return publish_pdf(doc, story, header_footer, out_path)


@localized_report
def build_report(kind, source_path, user, project, out_dir,
                 sys_config=None, action="", options="", comment="", report_name="", *, report_language=None):
    """Assemble le rapport PDF : page d'accueil commune + section résultats."""
    if kind not in REPORT_META:
        raise ValueError(f"Type de rapport inconnu : {kind}")
    meta = _report_meta(kind)

    styles = build_styles()
    story = []

    # --- Chargement des données et date d'analyse ---
    clamav_summary = None
    if kind == "clamav":
        # source_path : chemin unique ou liste de chemins (multi-dossiers).
        logs = source_path if isinstance(source_path, list) else [source_path]
        logs = [p for p in logs if p]
        clamav_summary = _parse_clamav_log(logs[0] if logs else "")
        date_scan = _format_clamav_date(clamav_summary["start_date"])
    else:
        logs = None
        with open(source_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        date_scan = data.get("date", "")

    result = _standalone_scan_status([_parse_clamav_log(path) for path in logs]) if kind == "clamav" else None
    build_front_page(story, styles, sys_config, user, project, date_scan,
                     title=meta["title"], report_name=report_name, comment=comment, result=result)
    toc_position = len(story)
    metrics = []
    if kind == "clamav" and clamav_summary.get("summary_recorded"):
        metrics.append(("Fichiers scannés", "Files scanned", clamav_summary["scanned"]))
    if kind != "clamav":
        metrics = [(fr, en, data[key]) for key, fr, en in (
            ("total_files", "Fichiers recensés", "Files inventoried"),
            ("new_count", "Nouveaux périphériques", "New devices"),
            ("audited", "Fichiers audités", "Files audited"),
            ("mismatch_count", "Extensions trompeuses", "Misleading extensions"),
        ) if data.get(key) is not None]
    story.append(Paragraph("Executive summary" if _english() else "Synthèse exécutive",
                           styles["SectionTitle"]))
    if metrics:
        story.append(info_table([(en if _english() else fr, esc(value))
                                 for fr, en, value in metrics]))
    else:
        story.append(Paragraph("No summary metrics were provided." if _english()
                               else "Aucun indicateur de synthèse n’a été fourni.", styles["StatusDesc"]))

    # --- Section résultats propre au type ---
    if kind in _SECTION_DISPATCH:
        _SECTION_DISPATCH[kind](story, styles, data)
    elif kind == "clamav":
        if logs:
            signature = {}
            try:
                with open(logs[0], encoding="utf-8", errors="replace") as stream:
                    prefix = "Vigil ClamAV metadata: "
                    line = stream.readline()
                    if line.startswith(prefix):
                        signature = json.loads(line.removeprefix(prefix))
            except (OSError, ValueError):
                pass
            en = _english()
            append_signature_status(story, styles, signature, lambda fr, en_text: en_text if en else fr)
        _section_clamav(story, styles, logs, action, options)

    # --- Pied du rapport (description + signature pour ClamAV) ---
    story.append(Spacer(1, 20))
    story.append(HRFlowable(width="100%", thickness=0.5,
                            color=COLOR_BORDER, spaceAfter=8))
    story.append(Paragraph(meta["footer_desc"], styles["StatusDesc"]))

    build_signature_page(story, styles, user, meta["title"])

    # --- Rendu PDF ---
    os.makedirs(out_dir, exist_ok=True)
    # Format du nom : rapport_<type>_<jj>-<mm>-<aaaa>_<hh>h<mm>m<ss>s.pdf
    now = datetime.now()
    stamp = now.strftime("%d-%m-%Y_%Hh%Mm%Ss")
    fname = f"{meta['fname_prefix']}_{stamp}.pdf"
    out_path = os.path.join(out_dir, fname)

    insert_report_toc(story, styles, toc_position)
    doc = VigilTOCDoc(
        out_path, pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=25 * mm, bottomMargin=18 * mm,
        title=meta["doc_title"], author="Vigil",
        subject=meta["doc_subject"],
    )
    header_footer = make_header_footer(sys_config, meta["header"])
    return publish_pdf(doc, story, header_footer, out_path)


def append_signature_status(story, styles, database, tr):
    fields = {"engine", "engine_update", "directory", "daily_version", "daily_published", "age_hours", "freshness"}
    if isinstance(database, dict) and fields <= database.keys():
        engine_state = {"outdated": tr("obsolète", "outdated"),
                        "unknown": tr("non vérifié", "not verified")}
        freshness = tr("obsolètes", "stale") if database["freshness"] == "stale" else tr("à jour", "current")
        story.append(info_table([
            (tr("Moteur", "Engine"), esc(database["engine"])),
            (tr("État du moteur", "Engine status"), engine_state.get(database["engine_update"], "—")),
            (tr("Répertoire de signatures", "Signature directory"), esc(database["directory"])),
            ("Daily", f"{database['daily_version']} · {esc(database['daily_published'])}"),
            (tr("Âge des signatures", "Signature age"), f"{database['age_hours']} h · {freshness}"),
            (tr("Poursuite hors ligne", "Offline continuation"),
             tr("Oui", "Yes") if database.get("offline") else tr("Non", "No")),
        ]))
    else:
        story.append(Paragraph(tr("État des signatures non enregistré.", "Signature status not recorded."),
                               styles["StatusDesc"]))


def av_detail_table(headers, rows, widths, styles, *, qualifications=(), split_rows=True):
    """Compact, wrapping cells with repeated headers and intact evidence."""
    cell = ParagraphStyle("AvCell", fontName=BODY_FONT, fontSize=9,
                          leading=11, textColor=COLOR_DARK, splitLongWords=1)
    header_style = styles["TableValueBold" if qualifications else "TableLabel"]
    data = [[Paragraph(esc(h), header_style) for h in headers]]
    for row in rows:
        data.append([_ReportParagraph(esc(str(value)), cell) for value in row])
    table = Table(data, colWidths=[w * mm for w in widths], repeatRows=1,
                  splitByRow=1, splitInRow=int(split_rows))
    commands = [
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_ACCENT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, COLOR_ROW_ALT]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, COLOR_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if qualifications:
        commands[0] = ("BACKGROUND", (0, 0), (-1, 0), COLOR_DARK)
        backgrounds = QUALIFICATION_BACKGROUNDS
        for header in data[0]:
            header.style = styles["TableLabel"]
        for row, qualification in enumerate(qualifications, 1):
            commands.append(("BACKGROUND", (0, row), (-1, row), backgrounds.get(qualification, COLOR_LIGHT)))
            commands.append(("LINEBEFORE", (0, row), (0, row), 3, QUALIFICATION_COLORS.get(qualification, COLOR_GREY)))
    table.setStyle(TableStyle(commands))
    return table


def collect_file_findings(summary, parsed_logs, tr):
    """Project existing scan results into a single, split-capable card per file."""
    signatures = {}
    enrichment = summary.get("enrichment") or {}
    for match in enrichment.get("yara_matches") or []:
        signatures.setdefault((match.get("path"), match.get("rule")), []).append(match)
    files = {}
    for log in parsed_logs:
        for record in log["infected_files"]:
            signature = record["signature"]
            encrypted = signature.startswith("Heuristics.Encrypted.")
            files.setdefault(record["path"], []).append(
                ("ClamAV", "uninspected" if encrypted else "threat", signature,
                 _display(clamav_signature_category(signature))))
    for record in (enrichment.get("findings") or summary.get("findings") or []):
        if not isinstance(record, dict):
            continue
        tool = record.get("tool", "")
        code = str(record.get("code", ""))
        path = str(record.get("path", ""))
        detail = str(record.get("detail", ""))
        if tool == "yara":
            matches = signatures.get((path, code), [])
            if matches:
                labels = (("collection", tr("Collection", "Collection")),
                          ("source_sha256", tr("SHA-256 de la source", "Source SHA-256")),
                          ("qualification_reason", tr("Explication", "Explanation")),
                          ("format", tr("Format détecté", "Detected format")))
                provenance = " | ".join(" · ".join(f"{label}: {match[key]}" for key, label in labels
                                              if match.get(key)) for match in matches)
                detail = " | ".join(filter(None, (re.sub(r" \[[a-zA-Z0-9_]+_[0-9a-f]{64}\]$", "", detail), provenance)))
            else:
                detail = re.sub(r" \[[a-zA-Z0-9_]+_[0-9a-f]{64}\]$", "", detail)
        elif tool == "format":
            apparent = os.path.splitext(path)[1] or tr("sans extension", "no extension")
            detected = {"hidden_pe": "PE", "hidden_zip": "ZIP"}.get(code)
            prefix = "Forensic magic signature: "
            if code == "magic_mismatch" and detail.startswith(prefix):
                detected = detail.removeprefix(prefix)
            if detected:
                detail = f"{apparent} → {detected} | {detail}"
        files.setdefault(path, []).append((tool, record.get("severity"), code, detail))
    return {path: list(dict.fromkeys(records)) for path, records in files.items()}


def finding_priority(records):
    return min((QUALIFICATION_ORDER.get(record[1], 4) for record in records), default=4)


def report_metrics(metrics):
    """High-contrast two-column metrics; labels and values remain textual."""
    label = ParagraphStyle("MetricLabel", fontName=BOLD_FONT, fontSize=9,
                           leading=12, textColor=COLOR_GREY)
    cells = []
    for name, value, ink in metrics:
        number = ParagraphStyle("MetricValue", fontName=BOLD_FONT, fontSize=17,
                                leading=21, textColor=ink)
        cells.append([_ReportParagraph(esc(name), label), _ReportParagraph(esc(value), number)])
    if len(cells) % 2:
        cells.append("")
    table = Table([cells[i:i+2] for i in range(0, len(cells), 2)],
                  colWidths=[CONTENT / 2] * 2, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), COLOR_LIGHT),
        ("GRID", (0, 0), (-1, -1), 1.5, white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
    ]))
    return table


def append_file_findings(story, styles, summary, parsed_logs, tr, *, files=None):
    files = collect_file_findings(summary, parsed_logs, tr) if files is None else files
    enrichment = summary.get("enrichment") or {}
    story.append(Paragraph(tr("Détections par fichier", "Findings by file"), styles["SectionTitle"]))
    if not files:
        story.append(Paragraph(tr("Aucune fiche de détection disponible.",
                                   "No file-level findings available."), styles["StatusDesc"]))
        return
    badges = {
        "threat": ("!", tr("Menace", "Threat")),
        "suspicious": ("?", tr("Suspect", "Suspicious")),
        "informational": ("i", tr("Information", "Information")),
        "uninspected": ("–", tr("Non inspecté", "Uninspected")),
    }
    missing = tr("Non renseigné", "Not available")
    correlations = summary.get("correlations")
    if correlations is None:
        correlations = correlated_files(recorded_indicators(summary["logs"], enrichment))
    correlated_paths = {row["path"] for row in correlations}
    # Each finding row carries its full path; even an oversized split row
    # retains its first-row identity. No orphan filename-only header rows.
    cell = ParagraphStyle("CompactFinding", fontName=BODY_FONT, fontSize=9,
                          leading=12, splitLongWords=1)
    path_style = ParagraphStyle("CompactFindingPath", parent=cell, fontName=BOLD_FONT,
                                textColor=white)
    labels = [
        tr("Menaces — priorité haute", "Threats — high priority"),
        tr("Indicateurs suspects", "Suspicious indicators"),
        tr("Fichiers non inspectés", "Uninspected files"),
        tr("Indicateurs informatifs", "Informational indicators"),
        tr("Qualification non documentée", "Undocumented classification"),
    ]
    for priority in range(len(labels)):
        group = [(path, records) for path, records in files.items() if finding_priority(records) == priority]
        if not group:
            continue
        story.append(Paragraph(labels[priority] + f" ({len(group)})", styles["SectionTitle"]))
        for path, records in sorted(group, key=lambda item: (item[0] not in correlated_paths, item[0])):
            records = sorted(records, key=lambda item: QUALIFICATION_ORDER.get(item[1], 4))
            data = [[_ReportParagraph(esc(path or missing), path_style)]]
            commands = [
                ("BACKGROUND", (0, 0), (-1, 0), COLOR_DARK),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
            for index, (tool, severity, code, detail) in enumerate(records):
                marker, label = badges.get(severity, ("i", missing))
                if path in correlated_paths and index == 0:
                    label += tr(" · concordance", " · correlation")
                ink = QUALIFICATION_COLORS.get(severity, COLOR_GREY)
                label_style = ParagraphStyle("FindingQualification", parent=cell,
                                             fontName=BOLD_FONT, textColor=ink)
                data.append([[_ReportParagraph(esc(f"[{marker}] {label} · {engine_name(tool)}"), label_style),
                              _ReportParagraph(esc(code + (" — " + detail if detail else "")), cell)]])
                row = len(data) - 1
                commands.extend([("BACKGROUND", (0, row), (-1, row), QUALIFICATION_BACKGROUNDS.get(severity, COLOR_LIGHT)),
                                 ("LINEBEFORE", (0, row), (0, row), 3, ink),
                                 ("LINEBELOW", (0, row), (-1, row), 0.3, COLOR_BORDER)])
            table = Table(data, colWidths=[CONTENT], repeatRows=1, splitByRow=1,
                          splitInRow=1, hAlign="LEFT")
            table.setStyle(TableStyle(commands))
            story.append(table)
            story.append(Spacer(1, 5))
    if any(severity == "uninspected" and tool == "ClamAV"
           for records in files.values() for tool, severity, _, _ in records):
        story.append(Paragraph(tr("Archives chiffrées non inspectées : voir les lignes ClamAV non inspectées ci-dessus.",
                                   "Encrypted archives not inspected: see uninspected ClamAV rows above."),
                               styles["StatusDesc"]))


@localized_report
def build_antivirus_report(path, run, summary, started, user, project, *, sys_config=None, report_language=None):
    """Reuse the Vigil cover, USB and ClamAV sections for a single workflow PDF."""
    english = _english()

    def tr(fr, en):
        return en if english else fr

    config = sys_config
    meta = _report_meta("clamav")
    styles = build_styles()
    styles["SectionTitle"].keepWithNext = 1
    styles["SectionTitle"].spaceBefore = 15
    styles["SectionTitle"].spaceAfter = 8
    story = []
    verdict = summary.get("verdict")
    try:
        from vigil.antivirus_reports import VERDICT_LABELS, EXECUTION_LABELS, COVERAGE_LABELS
    except ModuleNotFoundError:
        from antivirus_reports import VERDICT_LABELS, EXECUTION_LABELS, COVERAGE_LABELS
    verdict_text = tr(*VERDICT_LABELS.get(verdict, VERDICT_LABELS["indeterminate"]))
    tone = {"threat": "danger", "blocked": "danger", "clean": "success"}.get(verdict, "warning")
    coverage = tr(*COVERAGE_LABELS.get(summary.get("coverage"), COVERAGE_LABELS["not_evaluated"]))
    scope = tr("Couverture : ", "Coverage: ") + coverage
    if summary.get("status") != "complete" or summary.get("coverage") != "complete":
        scope += tr(". Voir les limites du rapport.", ". See report limitations.")
    else:
        scope += tr(". Le résultat porte sur les contrôles exécutés.",
                    ". The result applies to the checks performed.")
    report_name = re.sub(r"\.pdf$", "", str(summary.get("report_name") or path.name), flags=re.I)
    support = run / "support.txt"
    import shlex
    rows = []
    labels = {"MODEL": tr("Modèle", "Model"), "SERIAL": tr("Numéro de série", "Serial"),
              "WWN": "WWN", "UUID": "UUID", "SIZE": tr("Capacité", "Capacity")}
    for line in (support.read_text(errors="replace").splitlines() if support.exists() else []):
        parts = line.split(maxsplit=2)
        if line.startswith("/dev/") and len(parts) == 3:
            device, filesystem, opts = parts
            option_parts = opts.split(maxsplit=1)
            opts = option_parts[0]
            flags = opts.split(",")
            rows.extend([(tr("Périphérique", "Device"), device),
                         (tr("Système de fichiers", "Filesystem"), filesystem),
                         (tr("Mode de montage", "Mount mode"), tr("Lecture seule", "Read only") if "ro" in flags else tr("Lecture/écriture", "Read/write") if "rw" in flags else "—"),
                         (tr("Protections", "Protections"), ", ".join(x for x in ("nosuid", "nodev", "noexec") if x in flags)),
                         (tr("Options originales", "Original options"), opts)])
            if len(option_parts) == 2:
                rows.append((tr("Point de montage", "Mount point"), option_parts[1]))
        elif line.startswith("/investigation/"):
            rows.append((tr("Point de montage", "Mount point"), line))
        else:
            try:
                fields = shlex.split(line)
            except ValueError:
                fields = []
            if fields and all("=" in x and x.split("=", 1)[0] in labels for x in fields):
                for field in fields:
                    key, value = field.split("=", 1)
                    rows.append((labels[key], value or tr("Non renseigné", "Not available")))
            else:
                rows.append((tr("Relevé original", "Original record"), line))
    devices = (summary.get("triage") or {}).get("devices", [])
    # Only use a unique new USB descriptor, and label its provenance explicitly.
    if len(devices) == 1 and not devices[0].get("hid") and not devices[0].get("blacklisted"):
        dev = devices[0]
        fallback = {labels["MODEL"]: dev.get("product"), labels["SERIAL"]: dev.get("serial")}
        missing = tr("Non renseigné", "Not available")
        rows = [(k, str(fallback[k]) + tr(" (descripteur USB unique)", " (unique USB descriptor)")
                 if v == missing and fallback.get(k) else v) for k, v in rows]
    cover_rows = [(tr("Profil", "Profile"), {"standard": tr("Standard", "Standard"),
                   "deep": tr("Approfondi", "Deep")}.get(summary.get("profile"), summary.get("profile") or "—"))]
    for key in (tr("Périphérique", "Device"), labels["MODEL"], labels["SIZE"],
                tr("Système de fichiers", "Filesystem"), tr("Mode de montage", "Mount mode")):
        values = list(dict.fromkeys(str(v) for k, v in rows if k == key and v))
        if values:
            cover_rows.append((key, values[0] if len(values) == 1 else
                               tr(f"{len(values)} valeurs — voir identification", f"{len(values)} values — see identification")))
    cover_rows.append((tr("Moteurs / exécution", "Engines / execution"),
                       " · ".join(f"{name}: {tr(*EXECUTION_LABELS.get((summary.get(key) or {}).get('execution'), EXECUTION_LABELS['not_run']))}"
                                  for name, key in (("ClamAV", "clamav"), ("YARA", "yara")))))
    build_front_page(story, styles, config, user, project, started,
                     title=tr("Rapport Vigil consolidé", "Consolidated Vigil report"),
                     report_name=report_name, result=(verdict_text, scope, tone),
                     highlights=cover_rows, comment=summary.get("comment", ""))
    toc_position = len(story)
    parsed_logs = [_parse_clamav_log(str(log)) for log in summary["logs"]]
    file_findings = collect_file_findings(summary, parsed_logs, tr)
    story.append(Paragraph(tr("Synthèse exécutive", "Executive summary"), styles["SectionTitle"]))
    story.append(status_panel(verdict_text, scope, styles, tone=tone, cover=True))
    story.append(Spacer(1, 8))
    def metric(value):
        return "—" if value is None else str(value)
    metrics = [
        (tr("Fichiers recensés", "Files inventoried"), metric(summary.get("expected")), COLOR_ACCENT),
        (tr("Fichiers analysés par ClamAV", "Files scanned by ClamAV"), metric(summary.get("scanned")), COLOR_ACCENT),
        (tr("Menaces recensées", "Threats recorded"), metric(summary.get("threats")), COLOR_DANGER if summary.get("threats") else COLOR_DARK),
        (tr("Fichiers scannés par YARA", "Files scanned by YARA"), metric(((summary.get("enrichment") or {}).get("counts") or {}).get("yara_files")), COLOR_ACCENT),
        (tr("Indicateurs suspects (occurrences)", "Suspicious indicators (occurrences)"), metric(summary.get("suspicions")), QUALIFICATION_COLORS["suspicious"]),
        (tr("Couverture globale", "Overall coverage"), coverage, COLOR_SUCCESS if summary.get("coverage") == "complete" else QUALIFICATION_COLORS["suspicious"]),
    ]
    story.append(report_metrics(metrics))
    story.append(Spacer(1, 8))
    priority_rows = [(path, engine_name(tool), code) for path, records in sorted(file_findings.items())
                     for tool, severity, code, _ in records if severity == "threat"]
    if priority_rows:
        story.append(Paragraph(tr("Découvertes prioritaires", "Priority findings"), styles["SectionTitle"]))
        story.append(av_detail_table([tr("Fichier", "File"), tr("Moteur", "Engine"), tr("Signature / règle", "Signature / rule")],
                                     priority_rows, [90, 25, 50], styles,
                                     qualifications=["threat"] * len(priority_rows)))
    yara_summary = summary.get("yara") or {}
    if summary.get("coverage") != "complete":
        limits = [(tr(fr, en), metric(yara_summary[key])) for key, fr, en in (
            ("profile_excluded", "YARA — exclusions de profil", "YARA — profile exclusions"),
            ("size_limit", "YARA — exclusions de taille", "YARA — size exclusions"),
            ("errors", "YARA — erreurs", "YARA — errors")) if key in yara_summary]
        limits.append((tr("Diagnostics / limites enregistrés", "Recorded diagnostics / limitations"), str(len(summary.get("issues") or []))))
        story.append(Spacer(1, 6))
        story.append(status_panel(tr("Réserves de couverture", "Coverage limitations"), scope, styles, tone="warning"))
        story.append(info_table(limits))
    story.append(PageBreak())
    story.append(Paragraph(tr("Méthodologie", "Methodology"), styles["SectionTitle"]))
    story.append(Paragraph(tr("Le rapport distingue le triage USB, l’exécution des moteurs, les détections et la couverture.",
                               "The report records USB triage, engine execution, detections and coverage separately."),
                           styles["StatusDesc"]))
    story.append(Paragraph(tr("Identification du support", "Media identification"), styles["SectionTitle"]))
    if rows:
        story.append(av_detail_table([tr("Information", "Information"), tr("Valeur", "Value")], rows, [52, 113], styles))
    if not support.exists() or not support.stat().st_size:
        story.append(Paragraph(tr("Support non documenté.", "Media details unavailable."), styles["StatusDesc"]))
    story.append(Paragraph(tr("Triage USB", "USB triage"), styles["SectionTitle"]))
    story.append(Paragraph(tr("Contrôles HID, liste d’autorisation et liste de blocage.", "HID checks, allowlist and blocklist."), styles["StatusDesc"]))
    if summary["triage"] is not None:
        _section_usbhid(story, styles, summary["triage"])
        if summary["triage"].get("selection_version") == 1:
            decisions = {"available": tr("Non sélectionné", "Not selected"),
                         "blocked": tr("Bloqué", "Blocked"), "mounted": tr("Monté RO", "Mounted RO"),
                         "incomplete": tr("Montage incomplet", "Mount incomplete"),
                         "unsupported": tr("Accès non pris en charge", "Unsupported access")}
            mounted_rows = [(d.get("port", ""), d.get("product", ""), ", ".join(d.get("access", [])),
                             decisions.get(d.get("selection_state"), "—")) for d in devices]
            if mounted_rows:
                story.append(av_detail_table([tr("Port USB", "USB port"), tr("Produit", "Product"),
                                              tr("Accès", "Access"), tr("Sélection", "Selection")],
                                             mounted_rows, [24, 50, 56, 35], styles))
    else:
        story.append(Paragraph(tr("Aucun relevé de triage USB disponible.", "USB triage log unavailable."), styles["StatusDesc"]))
    story.append(Spacer(1, 12))
    story.append(Paragraph(tr("Moteurs et disponibilité", "Engines and availability"), styles["SectionTitle"]))
    signatures = run / "clamav-signatures.json"
    try:
        database = json.loads(signatures.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        database = {}
    engines = (summary.get("enrichment") or {}).get("engines") or {}
    providers = {"archive": "Python zipfile", "lnk": "LnkParse3",
                 "office": "oletools.olevba", "pdfid": "pdfid / pdfid.py",
                 "yara": "yara-python", "signatures": "osslsigncode"}
    internal = {"autorun", "forensic_signatures", "format", "pdf", "scripts", "entropy", "reputation"}
    states = {"ok": tr("Opérationnel", "Operational"), "unavailable": tr("Indisponible", "Unavailable"),
              "not_configured": tr("Non configuré", "Not configured")}
    unknown = tr("Non documenté", "Not documented")
    def engine_state(assessment):
        return (tr(*EXECUTION_LABELS[assessment["execution"]]) if assessment.get("execution") in EXECUTION_LABELS else unknown,
                tr(*COVERAGE_LABELS[assessment["coverage"]]) if assessment.get("coverage") in COVERAGE_LABELS else unknown)

    rows = [("ClamAV", "clamscan", tr("Disponible", "Available")
             if any(item.get("engine") for item in parsed_logs) else unknown,
             *engine_state(summary.get("clamav", {})))]
    for tool, state in sorted({"yara": None, **engines}.items()):
        provider = providers.get(tool, "Vigil av_enrichment.py" if tool in internal else tr("Non documenté", "Not documented"))
        names = {"archive": tr("Archives", "Archives"), "autorun": "Autorun",
                 "forensic_signatures": tr("Signatures forensiques", "Forensic signatures"),
                 "format": tr("Formats de fichiers", "File formats"), "lnk": tr("Raccourcis Windows", "Windows shortcuts"),
                 "office": tr("Macros Office", "Office macros"), "pdf": tr("Analyse statique PDF", "Static PDF analysis"),
                 "pdfid": "PDFiD", "scripts": "Scripts", "yara": "YARA", "entropy": tr("Entropie", "Entropy"),
                 "reputation": tr("Réputation locale", "Local reputation"), "signatures": "Authenticode"}
        assessment = summary.get("yara", {}) if tool == "yara" else {}
        rows.append((names.get(tool, tool), provider, states.get(state, state or unknown), *engine_state(assessment)))
    story.append(av_detail_table([tr("Analyse", "Analysis"), tr("Module", "Module"),
                                  tr("Disponibilité", "Availability"), tr("Exécution", "Execution"),
                                  tr("Couverture", "Coverage")], rows, [38, 35, 29, 34, 29], styles))
    annex = []
    signatures_by_name = {}
    for parsed in parsed_logs:
        for record in parsed["infected_files"]:
            name = record["signature"]
            signatures_by_name[name] = signatures_by_name.get(name, 0) + 1
    if signatures_by_name:
        annex.append(av_detail_table(
            ["ClamAV", tr("Qualification", "Classification"), tr("Occurrences", "Occurrences")],
            [(name, _display(clamav_signature_category(name)), str(count))
             for name, count in sorted(signatures_by_name.items())], [87, 48, 30], styles))
    story.append(Spacer(1, 8))
    story.append(Paragraph(tr("ClamAV — moteur et signatures", "ClamAV — engine and signatures"), styles["SectionTitle"]))
    details = []
    if database:
        details = [(tr("Version du moteur", "Engine version"), database.get("engine", "—")),
                   (tr("État du moteur", "Engine status"), {"outdated": tr("Obsolète", "Outdated"), "unknown": tr("Non vérifié", "Not verified"), "current": tr("À jour", "Current")}.get(database.get("engine_update"), "—")),
                   (tr("Base Daily", "Daily database"), f"{database.get('daily_version', '—')} · {database.get('daily_published', '—')}"),
                   (tr("Âge des signatures", "Signature age"), f"{database.get('age_hours', '—')} h · " + {"stale": tr("Obsolètes", "Stale"), "current": tr("À jour", "Current"), "fresh": tr("À jour", "Current")}.get(database.get("freshness"), str(database.get("freshness", "—")))),
                   (tr("Répertoire des signatures", "Signature directory"), database.get("directory", "—")),
                   (tr("Poursuite hors ligne", "Offline continuation"), tr("Oui", "Yes") if database.get("offline") else tr("Non", "No"))]
    for index, item in enumerate(parsed_logs, 1):
        for label, key in [(tr("Signatures connues", "Known signatures"), "known_viruses"),
                           (tr("Début du scan", "Scan start"), "start_date"),
                           (tr("Fin du scan", "Scan end"), "end_date")]:
            if item.get(key):
                details.append((label + (f" #{index}" if len(parsed_logs) > 1 else ""), item[key]))
    if details:
        story.append(av_detail_table([tr("Paramètre", "Parameter"), tr("Valeur", "Value")], details, [55, 110], styles))
    story.append(Paragraph(tr("Analyse antivirus ClamAV", "ClamAV antivirus analysis"), styles["SectionTitle"]))
    clamav = summary.get("clamav", {})
    if clamav:
        story.append(info_table([
            (tr("Exécution", "Execution"), tr(*EXECUTION_LABELS[clamav["execution"]])),
            (tr("Couverture ClamAV", "ClamAV coverage"), tr(*COVERAGE_LABELS[clamav["coverage"]])),
            (tr("Menaces", "Threats"), str(clamav["threats"])),
            (tr("Signatures de test", "Test signatures"), str(clamav["test_alerts"])),
            (tr("Outils potentiellement dangereux", "Potentially unsafe tools"), str(clamav["tool_alerts"])),
        ]))
    if clamav.get("coverage", summary["status"]) != "complete":
        diagnostic = []
        try:
            for index, line in enumerate((run / "scan-coverage.tsv").read_text().splitlines(), 1):
                total, code = map(int, line.split())
                diagnostic.append((f"clamscan #{index}", f"exit={code}; files={total}"))
        except (OSError, ValueError):
            diagnostic.append(("clamscan", tr("Code de sortie non enregistré", "Exit code not recorded")))
        for log in summary["logs"]:
            with log.open(encoding="utf-8", errors="replace") as stream:
                for raw in stream:
                    line = raw.rstrip("\n\r")
                    if re.search(r"^(?:ERROR|WARNING|LibClamAV (?:Error|Warning))\b| ERROR$|Heuristics\.Encrypted\.|\b(?:skipped|limit exceeded)\b", line, re.I):
                        diagnostic.append((log.name, line))
        story.append(Paragraph(tr("Diagnostic ClamAV", "ClamAV diagnostics"), styles["SectionTitle"]))
        if diagnostic:
            story.append(av_detail_table([tr("Source", "Source"), tr("Sortie originale / code", "Original output / code")],
                                         diagnostic, [42, 123], styles))

    warnings_by_message = {}
    for parsed in parsed_logs:
        for message in parsed.get("warnings", []):
            warnings_by_message[message] = warnings_by_message.get(message, 0) + 1
    if warnings_by_message:
        story.append(Paragraph(tr("Avertissements du moteur ClamAV", "ClamAV engine warnings"), styles["SectionTitle"]))
        story.append(Paragraph(tr("Ces messages techniques ne constituent pas des signatures de malware. Ils peuvent signaler une analyse interne limitée.",
                                   "These technical messages are not malware signatures. They may indicate limited internal analysis."), styles["StatusDesc"]))
        story.append(av_detail_table([tr("Message original", "Original message"), tr("Occurrences", "Occurrences")],
            [(message, str(count)) for message, count in sorted(warnings_by_message.items())], [135, 30], styles))
    story.append(Spacer(1, 10))
    options = run / "scan-options.txt"
    if summary["logs"]:
        _section_clamav(story, styles, [str(log) for log in summary["logs"]], "Antivirus",
                        options.read_text(errors="replace").strip() if options.exists() else "",
                        status=("complete" if clamav.get("execution") in {"success", "warnings"} else "failed")
                        if clamav else summary["status"], show_engine=False, assessment=clamav or None, show_findings=False)
    else:
        story.append(Paragraph(tr("Aucun journal ClamAV exploitable.", "No usable ClamAV log."), styles["StatusDesc"]))
    story.append(PageBreak())
    append_file_findings(story, styles, summary, parsed_logs, tr, files=file_findings)
    enrichment = summary.get("enrichment")
    if enrichment:
        story.append(Spacer(1, 12))
        story.append(Paragraph(tr("Contrôles de sécurité complémentaires", "Additional security checks"),
                               styles["SectionTitle"]))
        profile_label = {"standard": tr("Standard", "Standard"),
                         "deep": tr("Approfondi", "Deep")}
        additional = summary.get("additional", {})
        coverage_label = tr(*COVERAGE_LABELS.get(additional.get("coverage", summary.get("coverage")),
                                                  COVERAGE_LABELS["not_evaluated"]))
        yara = summary.get("yara", {})
        if yara:
            story.append(Paragraph(tr("Analyse YARA", "YARA analysis"), styles["SectionTitle"]))
            story.append(info_table([
                (tr("Exécution YARA", "YARA execution"), tr(*EXECUTION_LABELS[yara["execution"]])),
                (tr("Couverture YARA", "YARA coverage"), tr(*COVERAGE_LABELS[yara["coverage"]])),
                *[(tr(fr, en), str(yara.get(key, "—"))) for key, fr, en in (
                    ("compilation", "Compilation", "Compilation"), ("rules", "Règles actives", "Active rules"),
                    ("eligible", "Fichiers éligibles", "Eligible files"), ("profile_excluded", "Exclusions de profil", "Profile exclusions"),
                    ("size_limit", "Limite de taille", "Size limit"), ("count_limit", "Budget de fichiers", "File budget"),
                    ("errors", "Erreurs", "Errors"), ("timeouts", "Délais dépassés", "Timeouts"),
                    ("matches", "Correspondances", "Matches"), ("duration_seconds", "Durée YARA (s)", "YARA duration (s)"))],
            ]))
        counts = enrichment.get("counts") or {}
        story.append(Paragraph(tr("Inventaire des contrôles complémentaires", "Additional checks inventory"), styles["SectionTitle"]))
        story.append(info_table([
            (tr("Profil du scan", "Scan profile"), profile_label.get(summary.get("profile"), "—")),
            (tr("Couverture", "Coverage"), coverage_label),
            (tr("Fichiers parcourus", "Files enumerated"), str(counts.get("files", "—"))),
            (tr("Fichiers scannés par YARA", "Files scanned by YARA"), str(counts.get("yara_files", "—"))),
            (tr("Durée des contrôles", "Additional checks duration"),
             f"{enrichment['duration_seconds']} s" if enrichment.get('duration_seconds') is not None else "—"),
            (tr("Empreinte SHA-256 des règles YARA", "YARA rules SHA-256"), str(enrichment.get("yara_rules_sha256") or "—")),
            (tr("Scripts", "Scripts"), str(counts.get("scripts", "—"))),
            (tr("Fichiers PDF", "PDF files"), str(counts.get("pdf", "—"))),
            (tr("Documents Office", "Office documents"), str(counts.get("office", "—"))),
            (tr("Raccourcis LNK", "LNK shortcuts"), str(counts.get("lnk", "—"))),
            (tr("Exécutables", "Executables"), str(counts.get("executables", "—"))),
            (tr("Fichiers cachés", "Hidden files"), str(counts.get("hidden", "—"))),
        ]))
        correlations = summary.get("correlations")
        if correlations is None:
            correlations = correlated_files(recorded_indicators(summary["logs"], enrichment))
        if correlations:
            story.append(Paragraph(tr("Indicateurs concordants", "Correlated indicators"), styles["SectionTitle"]))
            story.append(Paragraph(tr("Plusieurs moteurs ont signalé le même fichier. Cette concordance ne prouve pas une infection.",
                                       "Multiple engines flagged the same file. This does not prove infection."), styles["StatusDesc"]))
            story.append(av_detail_table([tr("Fichier", "File"), tr("Moteurs", "Engines")],
                [(str(row["path"]), ", ".join(row["engines"])) for row in correlations], [115, 50], styles,
                split_rows=False))
        informational = enrichment.get("informational_summary") or {}
        if informational:
            story.append(Paragraph(tr("Indicateurs informatifs", "Informational indicators"), styles["SectionTitle"]))
            story.append(Paragraph(tr("Ces correspondances ne modifient pas le verdict. Le détail technique reste dans le JSON.",
                                       "These matches do not affect the verdict. Technical details remain in JSON."), styles["StatusDesc"]))
            story.append(av_detail_table([tr("Indicateur", "Indicator"), tr("Occurrences", "Occurrences")],
                                         [(key, str(value)) for key, value in sorted(informational.items(), key=lambda item: (-item[1], item[0]))[:10]] + ([(tr("Autres indicateurs (détail JSON)", "Other indicators (JSON detail)"), str(sum(value for _, value in sorted(informational.items(), key=lambda item: (-item[1], item[0]))[10:])))] if len(informational) > 10 else []),
                                         [135, 30], styles))
        findings = [r for r in summary.get("findings", []) if isinstance(r, dict)]
        omitted = int((enrichment.get("skipped") or {}).get("findings_truncated", 0) or 0)
        if omitted:
            story.append(Paragraph(tr(f"Résultats non conservés par le moteur : {omitted}. Consulter les limites et diagnostics JSON.",
                                      f"Results not retained by the engine: {omitted}. See JSON limits and diagnostics."),
                                   styles["StatusDesc"]))
        if summary.get("coverage") != "complete":
            story.append(Paragraph(
                tr("Couverture incomplète : certaines analyses sont indisponibles ou limitées. "
                   "Ce rapport ne constitue pas un certificat d'absence de malwares.",
                   "Incomplete coverage: some analyses were unavailable or limited. "
                   "This report does not certify the absence of malware."),
                styles["StatusDesc"]))
    story.append(Paragraph(tr("Fichiers ignorés, erreurs et limites", "Skipped files, errors and limitations"), styles["SectionTitle"]))
    expected = summary["expected"]
    story.append(info_table([
        (tr("Fichiers recensés", "Files inventoried"), str(expected) if expected is not None else tr("Non renseigné", "Not available")),
        (tr("Fichiers analysés", "Files scanned"), str(summary["scanned"])),
        (tr("Fichiers vides signalés par ClamAV", "Empty files reported by ClamAV"),
         str(summary.get("empty_files", 0))),
        (tr("Menaces recensées", "Threats recorded"), str(summary["threats"]) if summary["threats"] is not None else tr("Non renseigné", "Not available")),
    ]))
    story.append(Paragraph(
        tr("Les fichiers chiffrés, illisibles ou au-delà des limites du moteur peuvent échapper à l’analyse. "
           "Le détail original est conservé dans les journaux techniques.",
           "Encrypted, unreadable or oversized files may escape analysis. "
           "The original details are retained in the technical logs."), styles["StatusDesc"]))
    diagnostics = (enrichment or {}).get("parser_diagnostics", [])
    if diagnostics:
        story.append(Paragraph(tr("Diagnostics des parseurs", "Parser diagnostics"), styles["SectionTitle"]))
        story.append(av_detail_table([tr("Moteur", "Engine"), tr("Fichier et cause", "File and cause")],
            [(str(d.get("engine", "")), str(d.get("path", "")) + " — " + str(d.get("message", ""))) for d in diagnostics], [30, 135], styles))
    if summary["issues"]:
        story.append(av_detail_table([tr("Limite ou erreur", "Limitation or error")],
                                     [(tr(*summary.get("issue_labels", {}).get(index, (issue, issue))),)
                                      for index, issue in enumerate(summary["issues"])], [165], styles))
    story.append(Paragraph(tr("Conclusion et statut final", "Conclusion and final status"), styles["SectionTitle"]))
    story.append(status_panel(verdict_text, scope, styles, tone=tone, cover=True))
    story.append(Spacer(1, 8))
    story.append(info_table([
        (tr("Verdict", "Verdict"), verdict_text),
        (tr("Couverture globale", "Overall coverage"), tr(*COVERAGE_LABELS.get(
            summary.get("coverage"), COVERAGE_LABELS["incomplete"]))),
    ]))
    if annex:
        story.append(Paragraph(tr("Annexe technique par moteur", "Technical appendix by engine"),
                               styles["SectionTitle"]))
        story.extend(annex)
    build_signature_page(story, styles, user, meta["title"])
    header_footer = make_header_footer(config, meta["header"])
    insert_report_toc(story, styles, toc_position)
    VigilTOCDoc(str(path), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                      topMargin=25 * mm, bottomMargin=18 * mm, title=meta["doc_title"],
                      author="Vigil", subject=meta["doc_subject"]).multiBuild(
                          story, onFirstPage=header_footer, onLaterPages=header_footer,
                          canvasmaker=NumberedCanvas)


def main():
    import sys
    ap = argparse.ArgumentParser(
        description="Génère un rapport PDF Vigil (trame standardisée).")
    ap.add_argument("--kind", required=True,
                    choices=sorted(REPORT_META.keys()),
                    help="Type de rapport")
    ap.add_argument("--json", default="",
                    help="Fichier JSON de résultat (images, vidéos)")
    ap.add_argument("--log", default=[], action="append",
                    help="Chemin du journal clamscan (clamav) ; répétable pour "
                         "consolider plusieurs dossiers dans un seul rapport")
    ap.add_argument("--section", default=[], action="append",
                    help="Section multi-analyse (mode multi) : format "
                         "<kind>:<status>:<path> où kind=images/videos/... "
                         "et status=ok/error et path=chemin JSON ou log. "
                         "Répétable pour plusieurs sections.")
    ap.add_argument("--user", default="")
    ap.add_argument("--project", default="")
    ap.add_argument("--action", default="", help="Action sur infectés (clamav)")
    ap.add_argument("--options", default="", help="Options clamscan (clamav)")
    ap.add_argument("--comment", default="",
                    help="Commentaire de l'utilisateur (clamav)")
    ap.add_argument("--dir", default="/opt/vigil/rapports",
                    help="Répertoire de sortie du PDF")
    ap.add_argument("--fname-prefix", default="",
                    help="Préfixe de nom de fichier (mode multi) : remplace "
                         "rapport_multi (ex. rapport_menaces)")
    ap.add_argument("--config-dir", default="",
                    help="Répertoire de données Vigil (contient config/system.json)")
    ap.add_argument("--report-language", choices=("fr", "en"), help="Override the report language")
    args = ap.parse_args()
    sys_config = load_system_config(args.config_dir)

    if args.kind == "multi":
        if not args.section:
            print("Erreur : --section <kind>:<status>:<path> est requis en "
                  "mode multi (répétable).", file=sys.stderr)
            sys.exit(2)
        sections = []
        for spec in args.section:
            parts = spec.split(":", 2)
            if len(parts) != 3:
                print(f"Erreur : format --section invalide : {spec}",
                      file=sys.stderr)
                print("Format attendu : <kind>:<status>:<path>",
                      file=sys.stderr)
                sys.exit(2)
            sec_kind, sec_status, sec_path = parts
            if sec_kind not in REPORT_META:
                print(f"Erreur : type de section inconnu : {sec_kind}",
                      file=sys.stderr)
                sys.exit(2)
            sections.append((sec_kind, sec_path, sec_status))
        out = build_multi_report(sections, args.user, args.project,
                                args.dir, sys_config=sys_config,
                                comment=args.comment,
                                fname_prefix=args.fname_prefix, report_language=args.report_language)
        print(out)
        return

    if args.kind == "clamav":
        source_path = args.log
    else:
        source_path = args.json
    if not source_path:
        print("Erreur : --json (images/vidéos) ou --log (clamav) est requis.",
              file=sys.stderr)
        sys.exit(2)

    out = build_report(args.kind, source_path, args.user, args.project,
                       args.dir, sys_config=sys_config, action=args.action,
                       options=args.options, comment=args.comment, report_name=args.fname_prefix,
                       report_language=args.report_language)
    print(out)


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from vigil.progress import LiveActivity, duration

    try:
        with LiveActivity("report", formatter=lambda state, elapsed, dots: (
                None, f"PDF report{dots} | elapsed {duration(elapsed)}")) as activity:
            main()
            activity.outcome("Completed", "PDF report written")
    except KeyboardInterrupt:
        raise SystemExit(130) from None
