#!/usr/bin/env python3
"""
video_infos_optimise.py - Toutes les informations d'un fichier vidéo (version optimisée)
=======================================================================================

USER STORY
  En tant qu'utilisateur,
  je lance le script et je colle le chemin d'une vidéo (ou d'un dossier) dans le terminal,
  je vois d'abord un tableau de synthèse et la liste des pistes, puis toutes les informations
  classées par sections dans des tableaux ASCII alignés. Un rapport texte garde aussi le détail
  technique complet, et je peux coller une autre vidéo. En quittant, un récapitulatif de la
  session résume toutes les vidéos analysées.

Ce qui est affiché
  - Synthèse  : définition, durée, taille, débit, codecs, images/s
  - Pistes    : un tableau avec toutes les pistes (vidéo, audio, sous-titres, pièces jointes)
  - Fichier   : dossier, taille, dates, site d'origine du téléchargement s'il est connu
  - Conteneur : format, durée, débit, logiciel de création, titre et autres étiquettes
  - Vidéo     : définition, format d'image, images/s, codec, profil, couleurs, HDR, rotation,
                réglages d'encodage x264/x265 s'ils sont inscrits dans le fichier
  - Audio     : langue, codec, canaux, fréquence, débit, volume moyen et maximal
  - Sous-titres, chapitres, pièces jointes
  - Mesures   : images clés, régularité des images, débit le plus haut (lecture du fichier entier)
  - Bilan     : durée de chaque étape, avertissements, emplacement du rapport
  Une information absente du fichier n'est pas affichée.

Le fichier vidéo est seulement lu, jamais modifié.
Les rapports sont dans le dossier « infos video », à côté du script.

Utilisation
  python video_infos_optimise.py                    (ou double-clic, ou glisser une vidéo dessus)
  python video_infos_optimise.py film.mkv "D:\\Vidéos"
  python video_infos_optimise.py --rapide film.mkv  (sans lecture complète du fichier)

Options (facultatives) : --rapide, --sans-couleur, -h / --help.
La variable d'environnement NO_COLOR désactive aussi les couleurs.
Ctrl+C pendant les mesures : elles sont abandonnées, le reste est affiché.
Nécessite ffmpeg et ffprobe. Aucune bibliothèque externe (Python 3.8+).
"""

from __future__ import annotations

import contextlib
import json
import plistlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union
from urllib.parse import unquote, urlparse

__version__ = "2.1.0"
AUTEUR_SCRIPT = "Calvin Enos (@Calvin-Enos)"
__author__ = AUTEUR_SCRIPT

Json = Dict[str, Any]

# ====================================================================
# CONFIGURATION
# ====================================================================

DOSSIER_RAPPORTS = Path(__file__).resolve().parent / "infos video"
LARGEUR_CHAMP = 24                    # colonne des noms de champs (au plus)
LARGEUR_ECRAN_MAX = 118               # les tableaux ne s'étalent pas au-delà
LARGEUR_RAPPORT = 110                 # largeur des tableaux dans le rapport texte
CHAMPS_DU_RAPPORT = ("Réglages complets", "Autres champs")   # trop techniques pour l'écran
DEBUT_LU = 8 * 1024 ** 2              # où chercher les réglages d'encodage x264/x265
DELAI_SONDE = 120.0                   # secondes : ffprobe ne doit jamais bloquer le script
EXTENSIONS_VIDEO = frozenset({
    ".mp4", ".m4v", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".webm", ".ts", ".m2ts", ".mts",
    ".mpg", ".mpeg", ".vob", ".3gp", ".ogv", ".divx", ".rm", ".rmvb", ".asf", ".f4v"})

LANGUES = {"fre": "français", "fra": "français", "fr": "français", "eng": "anglais", "en": "anglais",
           "jpn": "japonais", "ja": "japonais", "spa": "espagnol", "es": "espagnol", "ger": "allemand",
           "deu": "allemand", "de": "allemand", "ita": "italien", "it": "italien", "por": "portugais",
           "pt": "portugais", "rus": "russe", "ru": "russe", "kor": "coréen", "ko": "coréen",
           "chi": "chinois", "zho": "chinois", "zh": "chinois", "ara": "arabe", "ar": "arabe",
           "dut": "néerlandais", "nld": "néerlandais", "nl": "néerlandais", "pol": "polonais", "pl": "polonais",
           "tur": "turc", "tr": "turc", "hin": "hindi", "hi": "hindi", "swe": "suédois", "sv": "suédois",
           "tha": "thaï", "th": "thaï", "vie": "vietnamien", "vi": "vietnamien", "ind": "indonésien",
           "id": "indonésien", "gre": "grec", "ell": "grec", "el": "grec", "heb": "hébreu", "he": "hébreu"}
ROLES = {"default": "par défaut", "forced": "forcée", "dub": "doublage", "original": "version originale",
         "comment": "commentaire", "hearing_impaired": "malentendants", "visual_impaired": "malvoyants",
         "attached_pic": "image jointe", "lyrics": "paroles", "karaoke": "karaoké"}
ENTRELACEMENT = {"progressive": "progressif", "tt": "entrelacé (haut d'abord)", "bb": "entrelacé (bas d'abord)",
                 "tb": "entrelacé (haut d'abord)", "bt": "entrelacé (bas d'abord)"}
HDR = {"smpte2084": "HDR10 (PQ)", "arib-std-b67": "HLG"}
ETIQUETTES = {"title": "Titre", "artist": "Artiste", "album": "Album", "date": "Date", "comment": "Commentaire",
              "description": "Description", "encoder": "Logiciel de création", "creation_time": "Créé (étiquette)",
              "genre": "Genre", "copyright": "Droits d'auteur", "major_brand": "Type MP4",
              "handler_name": "Nom de la piste", "compatible_brands": "Types compatibles",
              "minor_version": "Version du type", "language": "Langue", "filename": "Nom du fichier",
              "mimetype": "Type MIME", "author": "Auteur", "uploader": "Publié par", "creator": "Créateur",
              "album_artist": "Artiste de l'album", "composer": "Compositeur", "publisher": "Éditeur",
              "channel": "Chaîne", "purl": "URL d'origine", "source": "Source", "website": "Site web",
              "url": "URL"}
# Auteur et origine du fichier analysé : toujours affichés, même vides
CLES_AUTEUR = ("author", "artist", "uploader", "creator", "album_artist", "composer", "copyright", "publisher",
               "channel")
CLES_ORIGINE = ("purl", "source", "website", "url", "comment")
AUTEUR_INCONNU = "Inconnu"
NON_RENSEIGNE = "Non renseigné"
ZONES = {"0": "cet ordinateur", "1": "réseau local", "2": "site de confiance", "3": "Internet", "4": "site sensible"}
NOMS_TYPES = {"video": "vidéo", "audio": "audio", "subtitle": "sous-titres", "attachment": "pièce jointe",
              "data": "données"}
TITRES_TYPES = {"video": "VIDÉO", "audio": "AUDIO", "subtitle": "SOUS-TITRES", "attachment": "PIÈCE JOINTE"}
CANAUX = {1: "mono", 2: "stéréo", 3: "2.1", 6: "5.1", 7: "6.1", 8: "7.1"}

# ====================================================================
# CONSOLE : couleurs facultatives, badges et barre de progression 100 % ASCII
# ====================================================================

STYLES = {"titre": "1;36", "ok": "1;32", "warn": "1;33", "err": "1;31", "dim": "2", "gras": "1",
          "info": "1;36", "lien": "4;94", "bord": "36", "entete": "1;97", "total": "1"}
BADGES = {"ok": "[OK]", "warn": "[!]", "err": "[ERR]", "info": "[INFO]", "go": "[>>]", "skip": "[--]"}
STYLE_BADGE = {"ok": "ok", "warn": "warn", "err": "err", "info": "info", "go": "info", "skip": "dim"}
SPINNER = "|/-\\"


@dataclass
class EtatConsole:
    tty: bool = False          # sortie vers un vrai terminal
    ansi: bool = False         # codes de contrôle (effacer une ligne, l'écran) compris
    couleurs: bool = False
    liens: bool = False        # liens cliquables OSC 8


CONSOLE = EtatConsole()


def _activer_vt_windows() -> bool:
    """Active les codes ANSI dans la console Windows directement par l'API, sans lancer de shell."""
    try:
        import ctypes  # noqa: PLC0415 (Windows seulement)
        noyau = ctypes.windll.kernel32  # type: ignore[attr-defined]
        poignee = noyau.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not noyau.GetConsoleMode(poignee, ctypes.byref(mode)):
            return False
        return bool(mode.value & 0x0004) or bool(noyau.SetConsoleMode(poignee, mode.value | 0x0004))
    except Exception:
        return False


def couleurs_voulues(flux: Any, env: Mapping[str, str] = os.environ) -> bool:
    """NO_COLOR (https://no-color.org) > FORCE_COLOR > TERM=dumb > terminal ou non."""
    if env.get("NO_COLOR"):
        return False
    force = env.get("FORCE_COLOR", "").lower()
    if force in ("0", "false", "no"):
        return False
    if force or env.get("CLICOLOR_FORCE", "0") not in ("", "0"):
        return True
    if env.get("TERM") == "dumb":
        return False
    return bool(getattr(flux, "isatty", lambda: False)())


def init_console(couleurs: Optional[bool] = None) -> None:
    for flux in (sys.stdout, sys.stderr):
        reconfigurer = getattr(flux, "reconfigure", None)
        if reconfigurer:
            with contextlib.suppress(ValueError, OSError):
                reconfigurer(encoding="utf-8", errors="replace")
    tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
    ansi = tty and (os.name != "nt" or _activer_vt_windows())
    voulues = couleurs_voulues(sys.stdout) if couleurs is None else couleurs
    CONSOLE.tty, CONSOLE.ansi = tty, ansi
    CONSOLE.couleurs = voulues and (ansi or not tty)
    CONSOLE.liens = CONSOLE.couleurs and ansi and bool(
        os.environ.get("WT_SESSION") or os.environ.get("VTE_VERSION")
        or os.environ.get("TERM_PROGRAM") in ("vscode", "iTerm.app", "WezTerm"))


def sty(texte: str, style: str = "") -> str:
    return f"\033[{STYLES[style]}m{texte}\033[0m" if CONSOLE.couleurs and style and texte else texte


def sans_style(texte: str, _: str = "") -> str:
    return texte


def badge(genre: str, style: Callable[[str, str], str] = sty) -> str:
    return style(BADGES[genre], STYLE_BADGE[genre])


def lien(texte: str, cible: Path) -> str:
    """Texte cliquable (Ctrl+clic) dans Windows Terminal, VS Code, iTerm2... ; texte normal ailleurs."""
    if not CONSOLE.liens:
        return texte
    return f"\033]8;;{cible.as_uri()}\033\\{sty(texte, 'lien')}\033]8;;\033\\"


def dire(genre: str, message: str, retrait: int = 2) -> None:
    print(f"{' ' * retrait}{badge(genre)} {message}")


_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_CONTROLES = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def retirer_ansi(texte: str) -> str:
    return _ANSI.sub("", texte)


def propre(texte: object) -> str:
    """Neutralise ce qui pourrait piloter le terminal (ESC, BEL, caractères bidi...) dans les
    noms de fichiers et les étiquettes : une vidéo ne doit pas pouvoir réécrire l'écran."""
    t = str(texte)
    if t.isprintable():
        return t
    return _CONTROLES.sub("", t.replace("\t", " ").replace("\r\n", " ").replace("\n", " ").replace("\r", " "))


@lru_cache(maxsize=8192)
def _largeur_car(c: str) -> int:
    if unicodedata.combining(c) or unicodedata.category(c) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1


def largeur(texte: str) -> int:
    """Largeur affichée : accents combinés = 0, idéogrammes et emojis = 2 colonnes."""
    return len(texte) if texte.isascii() else sum(map(_largeur_car, texte))


def _decouper(texte: str, place: int) -> Tuple[str, str]:
    """(début qui tient dans place colonnes, reste) ; prend au moins un caractère."""
    total = 0
    for k, c in enumerate(texte):
        total += _largeur_car(c)
        if total > place and k:
            return texte[:k], texte[k:]
    return texte, ""


def tronquer(texte: str, place: int) -> str:
    if largeur(texte) <= place:
        return texte
    if place <= 3:
        return "." * max(place, 0)
    return _decouper(texte, place - 3)[0].rstrip() + "..."


def couper(texte: str, place: int) -> List[str]:
    """Retour à la ligne selon la largeur affichée (textwrap compte les caractères, pas les colonnes)."""
    place = max(1, place)
    if largeur(texte) <= place:
        return [texte]
    lignes: List[str] = []
    courant, lc = "", 0
    for brut in texte.split():
        mot, lm = brut, largeur(brut)
        while lm > place:
            if courant:
                lignes.append(courant)
                courant, lc = "", 0
            debut, mot = _decouper(mot, place)
            lignes.append(debut)
            lm = largeur(mot)
        if not mot:
            continue
        if courant and lc + 1 + lm <= place:
            courant, lc = f"{courant} {mot}", lc + 1 + lm
        else:
            if courant:
                lignes.append(courant)
            courant, lc = mot, lm
    if courant:
        lignes.append(courant)
    return lignes or [""]


def caler(texte: str, place: int, align: str = "<") -> str:
    vide = " " * max(0, place - largeur(texte))
    if align == ">":
        return vide + texte
    if align == "^":
        moitie = len(vide) // 2
        return vide[:moitie] + texte + vide[moitie:]
    return texte + vide


def largeur_ecran() -> int:
    """Largeur utile des tableaux : s'adapte au terminal, sans s'étaler sur les écrans très larges."""
    colonnes = shutil.get_terminal_size((100, 30)).columns
    return max(40, min(colonnes - 4, LARGEUR_ECRAN_MAX))


class Progression:
    """  [>>] Mesures               [##########----------]  50,0 %  0:00:04  reste ~0:00:04"""

    def __init__(self, etape: str) -> None:
        self.etape, self.debut, self.affichee = etape, time.monotonic(), False
        if not CONSOLE.tty:
            dire("go", f"{etape}...")

    def ligne(self, part: float, colonnes: int) -> str:
        part = min(max(part, 0.0), 1.0)
        ecoule = time.monotonic() - self.debut
        n = max(10, min(30, colonnes - 76))
        pleins = int(round(part * n))
        reste = f"  reste ~{duree_texte(ecoule * (1 - part) / part)}" if 0.03 < part < 1 and ecoule > 1 else ""
        tourne = SPINNER[int(ecoule * 8) % len(SPINNER)]
        return (f"  {sty('[>>]', 'info')} {tourne} {tronquer(self.etape, 26):<26} "
                f"[{sty('#' * pleins, 'info')}{sty('-' * (n - pleins), 'dim')}] "
                f"{virgule(part * 100, 1):>5} %  {duree_texte(ecoule)}{reste}")

    def maj(self, part: float) -> None:
        if not CONSOLE.tty:
            return
        colonnes = shutil.get_terminal_size((100, 30)).columns
        sys.stdout.write("\r" + self.ligne(part, colonnes))
        sys.stdout.flush()
        self.affichee = True

    def fin(self) -> None:
        if CONSOLE.tty and self.affichee:
            colonnes = shutil.get_terminal_size((100, 30)).columns
            sys.stdout.write("\r\033[2K" if CONSOLE.ansi else "\r" + " " * (colonnes - 1) + "\r")
            sys.stdout.flush()
        self.affichee = False

# ====================================================================
# TABLEAUX ASCII
# ====================================================================

Cellule = Union[str, Tuple[str, str]]      # texte, ou (texte, style)
SEPARATEUR: List[Cellule] = []             # rangée spéciale : un filet entre deux fiches


@dataclass
class Colonne:
    titre: str = ""
    align: str = "<"        # "<" texte, ">" nombres, "^" centré
    mini: int = 3
    maxi: int = 0           # 0 = sans limite
    souple: bool = False    # prend la place restante, revient à la ligne au lieu de tronquer
    style: str = ""


def _texte(c: Cellule) -> str:
    return propre(c[0] if isinstance(c, tuple) else c)


def _style_de(c: Cellule, defaut: str) -> str:
    return c[1] if isinstance(c, tuple) else defaut


def largeurs_colonnes(colonnes: Sequence[Colonne], lignes: Sequence[Sequence[Cellule]], place: int,
                      plein: bool, entetes: bool) -> List[int]:
    nat = []
    for k, col in enumerate(colonnes):
        w = max([col.mini, largeur(col.titre) if entetes else 0]
                + [max((largeur(x) for x in _texte(r[k]).split("\n")), default=0) for r in lignes if k < len(r)])
        nat.append(min(w, col.maxi) if col.maxi else w)
    exces = sum(nat) + 3 * len(nat) + 1 - place
    souples = [k for k, c in enumerate(colonnes) if c.souple]
    while exces > 0:                               # 1) les colonnes souples cèdent leur place
        cible = max((i for i in souples if nat[i] > colonnes[i].mini), key=lambda i: nat[i], default=None)
        if cible is None:
            break
        nat[cible] -= 1
        exces -= 1
    while exces > 0:                               # 2) puis la plus large des autres, une à une
        autre = max((i for i in range(len(nat)) if nat[i] > colonnes[i].mini), key=lambda i: nat[i], default=None)
        if autre is None:
            break
        nat[autre] -= 1
        exces -= 1
    if plein and exces < 0:                        # 3) remplir toute la largeur demandée
        cibles = souples or list(range(len(nat)))
        for j in range(-exces):
            nat[cibles[j % len(cibles)]] += 1
    return nat


def tableau(colonnes: Sequence[Colonne], lignes: Sequence[Sequence[Cellule]], *, titre: str = "", note: str = "",
            place: int = 100, plein: bool = False, entetes: bool = True, pied: Optional[Sequence[Cellule]] = None,
            style: Callable[[str, str], str] = sty, vide: str = "(aucune donnée)") -> List[str]:
    """Un tableau ASCII strictement aligné : chaque ligne a exactement la même largeur affichée.

    +------------------------------------------+
    | TITRE                               note |
    +------------+-----------------------------+
    | Colonne    | Colonne                     |
    +============+=============================+
    | texte      |                      12 345 |
    +------------+-----------------------------+
    """
    toutes = list(lignes) + ([pied] if pied else [])
    ws = largeurs_colonnes(colonnes, toutes, place, plein, entetes)
    if sum(ws) + 3 * len(ws) + 1 > place and len(colonnes) > 2 and entetes:
        return fiches(colonnes, lignes, titre=titre, note=note, place=place, pied=pied, style=style, vide=vide)
    interieur = sum(ws) + 3 * len(ws) - 3       # entre « | » et « | »

    def bord(t: str) -> str:
        return style(t, "bord")

    v = bord("|")
    filet = bord("+" + "+".join("-" * (w + 2) for w in ws) + "+")
    double = bord("+" + "+".join("=" * (w + 2) for w in ws) + "+")
    res: List[str] = []
    if titre:
        res.append(bord("+" + "-" * (interieur + 2) + "+"))
        n = tronquer(propre(note), max(0, interieur // 2)) if note else ""
        t = tronquer(propre(titre), interieur - (largeur(n) + 2 if n else 0))
        trou = interieur - largeur(t) - largeur(n)
        res.append(f"{v} {style(t, 'titre')}{' ' * trou}{style(n, 'dim')} {v}")
    res.append(filet)
    if entetes:
        res.append(v + v.join(f" {style(caler(tronquer(c.titre, w), w, c.align), 'entete')} "
                              for c, w in zip(colonnes, ws)) + v)
        res.append(double)

    def rangee(cellules: Sequence[Cellule], fort: bool = False) -> List[str]:
        morceaux = []
        for k, (col, w) in enumerate(zip(colonnes, ws)):
            c: Cellule = cellules[k] if k < len(cellules) else ""
            texte = _texte(c)
            if col.souple:
                bouts = [b for para in texte.split("\n") for b in couper(para, w)]
            else:
                bouts = [tronquer(texte.replace("\n", " "), w)]
            morceaux.append((bouts, _style_de(c, "total" if fort else col.style), col.align, w))
        hauteur = max(len(m[0]) for m in morceaux)
        sortie = []
        for i in range(hauteur):
            sortie.append(v + v.join(
                f" {style(caler(b[i] if i < len(b) else '', w, a), st)} " for b, st, a, w in morceaux) + v)
        return sortie

    if not lignes:
        res.append(f"{v} {style(caler(tronquer(vide, interieur), interieur, '^'), 'dim')} {v}")
    for r in lignes:
        if r is SEPARATEUR:
            res.append(filet)
        else:
            res.extend(rangee(r))
    if pied:
        res.append(double)
        res.extend(rangee(pied, fort=True))
    res.append(filet)
    return res


def fiches(colonnes: Sequence[Colonne], lignes: Sequence[Sequence[Cellule]], *, titre: str, note: str,
           place: int, pied: Optional[Sequence[Cellule]], style: Callable[[str, str], str], vide: str) -> List[str]:
    """Terminal trop étroit pour toutes les colonnes : chaque rangée devient une fiche « colonne | valeur »."""
    rangees: List[List[Cellule]] = []
    for k, r in enumerate(list(lignes) + ([pied] if pied else [])):
        if k:
            rangees.append(SEPARATEUR)
        fort = pied is not None and k == len(lignes)
        for col, c in zip(colonnes, r):
            if _texte(c):
                rangees.append([(col.titre, "total" if fort else "dim"),
                                c if isinstance(c, tuple) else (c, "total" if fort else col.style)])
    cols = [Colonne("Champ", maxi=LARGEUR_CHAMP), Colonne("Valeur", souple=True, mini=6)]
    return tableau(cols, rangees, titre=titre, note=note, place=place, plein=True, entetes=False, style=style,
                   vide=vide)


def tableau_champs(titre: str, lignes: Sequence[Tuple[str, str]], place: int,
                   style: Callable[[str, str], str] = sty, note: str = "") -> List[str]:
    """Section « champ | valeur » sur toute la largeur."""
    cols = [Colonne("Champ", maxi=LARGEUR_CHAMP, style="dim"), Colonne("Valeur", souple=True, mini=10)]
    return tableau(cols, [list(lig) for lig in lignes], titre=titre, note=note, place=place,
                   plein=True, entetes=False, style=style)


def cadre(lignes: Sequence[Tuple[str, str]], place: int, style: Callable[[str, str], str] = sty,
          trait: str = "=") -> List[str]:
    """Bandeau encadré : [(texte, style)]."""
    interieur = place - 4
    bord = style("+" + trait * (place - 2) + "+", "bord")
    res = [bord]
    for texte, st in lignes:
        for bout in couper(propre(texte), interieur) if texte else [""]:
            res.append(f"{style('|', 'bord')} {style(caler(bout, interieur), st)} {style('|', 'bord')}")
    res.append(bord)
    return res

# ====================================================================
# MISE EN FORME DES NOMBRES
# ====================================================================


def virgule(x: float, decimales: int = 2) -> str:
    """Nombre à la française, sans zéros inutiles au-delà d'une décimale : 23,976 / 25."""
    texte = f"{x:.{decimales}f}"
    if decimales > 1:
        texte = texte.rstrip("0").rstrip(".")
    if texte in ("-0", "-0.0"):
        texte = texte[1:]
    return texte.replace(".", ",")


def milliers(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def duree_texte(secondes: float) -> str:
    """0:24:10 ; gère les instants négatifs (début de flux à -0,023 s) au lieu d'afficher -1:59:59."""
    s = round(secondes)
    signe, s = ("-", -s) if s < 0 else ("", s)
    return f"{signe}{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def secondes_texte(secondes: float) -> str:
    if 0 <= secondes < 0.01:
        return "< 0,01 s"
    return f"{virgule(secondes, 2)} s" if secondes < 60 else duree_texte(secondes)


def taille_texte(octets: float) -> str:
    """3 chiffres significatifs : 812 o, 4,74 Mo, 23,5 Go (l'original arrondissait 4,74 Mo à « 5 Mo »)."""
    if octets < 1024:
        return f"{octets:.0f} o"
    unite = "Ko"
    for unite in ("Ko", "Mo", "Go", "To"):
        octets /= 1024
        if octets < 1024 or unite == "To":
            break
    texte = f"{octets:.{2 if octets < 10 else 1 if octets < 100 else 0}f}"
    if "." in texte:
        texte = texte.rstrip("0").rstrip(".")
    return f"{texte.replace('.', ',')} {unite}"


def debit_texte(bits: float) -> str:
    return f"{virgule(bits / 1e6)} Mb/s" if bits >= 1e6 else f"{bits / 1000:.0f} kb/s"


def nombre(valeur: object) -> float:
    """Convertit un champ ffprobe (« 24000/1001 », « 12.5 », « N/A »...) ; 0 si c'est impossible."""
    if isinstance(valeur, (int, float)):
        return float(valeur)
    try:
        return float(Fraction(str(valeur)))
    except (ValueError, ZeroDivisionError, TypeError):
        return 0.0


def classe_definition(l: int, h: int) -> str:  # noqa: E741
    p = min(l, h)
    for seuil, nom in ((4320, "8K"), (2160, "4K UHD"), (1440, "QHD"), (1080, "Full HD"), (720, "HD")):
        if p >= seuil * 0.95:
            return nom
    return "SD" if p else ""


def proportions(s: Json, l: int, h: int) -> str:  # noqa: E741
    """16:9 tel quel ; les rapports peu parlants sont donnés en nombre : 1,78:1 (71:40)."""
    rapport = str(s.get("display_aspect_ratio", "") or "")
    if rapport in ("16:9", "9:16", "4:3", "3:4", "1:1", "21:9"):
        return rapport
    connu = ":" in rapport and rapport not in ("0:1", "N/A")
    try:
        a, b = (int(x) for x in rapport.split(":", 1)) if connu else (int(l), int(h))
    except ValueError:
        return ""
    if not b:
        return ""
    return f"{virgule(a / b)}:1" + (f" ({rapport})" if connu else "")


_CHAMPS_ENCODAGE = re.compile(r"(\w+)=(\S+)")


def mode_encodage(reglages: str) -> str:
    """La partie parlante des réglages x264/x265 : qualité ou débit demandé."""
    champs = dict(c.split("=", 1) for c in reglages.split() if "=" in c)
    if champs.get("rc") == "crf" or ("crf" in champs and "bitrate" not in champs):
        return f"qualité constante, CRF {virgule(nombre(champs.get('crf')), 1)} (plus c'est bas, meilleure est l'image)"
    if "bitrate" in champs:
        return f"débit visé, {debit_texte(nombre(champs['bitrate']) * 1000)}"
    return ""


def langue(code: str) -> str:
    return "non indiquée" if code in ("", "und") else LANGUES.get(code.lower(), code)

# ====================================================================
# LECTURE DU FICHIER
# ====================================================================

SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sonder(chemin: Path, delai: float = DELAI_SONDE) -> Tuple[Json, str]:
    """Retourne (informations ffprobe, erreur). Ne bloque jamais plus de delai secondes."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-show_chapters",
                            "-of", "json", str(chemin)], stdin=subprocess.DEVNULL, capture_output=True, check=False,
                           timeout=delai, creationflags=SANS_FENETRE)
    except subprocess.TimeoutExpired:
        return {}, f"ffprobe n'a pas répondu en {delai:.0f} s (fichier sur un réseau lent ou bloqué ?)"
    except OSError as e:
        return {}, f"ffprobe ne peut pas être lancé : {e.strerror or e}"
    erreur = r.stderr.decode("utf-8", "replace").strip()
    try:
        data = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not data.get("streams"):
        return {}, erreur or "aucune piste trouvée"
    return data, erreur


@dataclass
class Paquets:
    """Ce qu'on apprend en parcourant tout le fichier, sans le décoder.
    Les instants ne sont gardés que pour la piste suivie (l'original les gardait pour toutes)."""
    piste: int = -1
    nombre: Counter[int] = field(default_factory=Counter)
    octets: Counter[int] = field(default_factory=Counter)
    instants: List[float] = field(default_factory=list)
    cles: List[float] = field(default_factory=list)
    par_seconde: Counter[int] = field(default_factory=Counter)
    position: float = 0.0       # dernier instant lu (pour la progression)


def lire_flux_paquets(lignes: Iterable[bytes], res: Paquets) -> None:
    """Analyse « piste|instant|taille|drapeaux » ligne à ligne, en octets (sans décodage texte)."""
    nombre, octets, suivie = res.nombre, res.octets, res.piste
    instants, cles, par_seconde = res.instants, res.cles, res.par_seconde
    for ligne in lignes:
        champs = ligne.split(b"|", 4)
        if len(champs) < 4 or not champs[0].isdigit():
            continue
        piste = int(champs[0])
        taille = champs[2]
        o = int(taille) if taille.isdigit() else 0
        nombre[piste] += 1
        octets[piste] += o
        if piste != suivie:
            continue
        try:
            t = float(champs[1])
        except ValueError:
            continue  # vieux AVI : pas d'instant de présentation
        instants.append(t)
        par_seconde[int(t)] += o
        if b"K" in champs[3]:
            cles.append(t)
        res.position = t


def commande_paquets(chemin: Path) -> List[str]:
    return ["ffprobe", "-v", "quiet", "-show_entries", "packet=stream_index,pts_time,size,flags",
            "-of", "compact=p=0:nk=1", str(chemin)]


def commande_volume(chemin: Path, rangs: Sequence[int]) -> List[str]:
    """Une seule lecture du fichier pour toutes les pistes audio (l'original le décodait une fois par piste).
    Chaque filtre porte un nom (volumedetect@p<rang>) pour attribuer chaque résultat à sa piste."""
    graphe = ";".join(f"[0:a:{r}]volumedetect@p{r}[o{r}]" for r in rangs)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-loglevel", "info", "-progress", "pipe:1",
           "-vn", "-sn", "-dn", "-i", str(chemin), "-filter_complex", graphe]
    for r in rangs:
        cmd += ["-map", f"[o{r}]", "-f", "null", "-"]
    return cmd


_VOLUME = re.compile(rb"volumedetect@p(\d+) @ [^\]]*\] (mean|max)_volume: (\S+) dB")


def lire_volumes(lignes: Iterable[bytes], trouves: Dict[int, Dict[str, str]]) -> None:
    for ligne in lignes:
        m = _VOLUME.search(ligne)
        if m:
            trouves.setdefault(int(m[1]), {})[m[2].decode()] = m[3].decode().replace(".", ",") + " dB"


def lire_progression_ffmpeg(lignes: Iterable[bytes], etat: Dict[str, float]) -> None:
    for ligne in lignes:
        if ligne.startswith(b"out_time_us="):
            etat["son"] = nombre(ligne[12:].strip().decode("ascii", "replace")) / 1e6


@dataclass
class Mesures:
    paquets: Optional[Paquets] = None
    volumes: Dict[int, Tuple[str, str]] = field(default_factory=dict)   # index de piste -> (moyen, max)
    interrompues: bool = False
    ignorees: bool = False
    avertissements: List[str] = field(default_factory=list)
    temps: float = 0.0


def _lancer(cmd: List[str], stderr: Any) -> subprocess.Popen:  # type: ignore[type-arg]
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr,
                            creationflags=SANS_FENETRE)


def _fil(cible: Callable[..., None], *args: Any) -> threading.Thread:
    t = threading.Thread(target=cible, args=args, daemon=True)
    t.start()
    return t


def piste_suivie(data: Json) -> Optional[Json]:
    """La vraie piste vidéo principale (pas une pochette)."""
    return next((s for s in data.get("streams", []) if s.get("codec_type") == "video"
                 and not s.get("disposition", {}).get("attached_pic")), None)


def mesurer(chemin: Path, data: Json, duree: float, progression: Optional[Progression] = None) -> Mesures:
    """Parcourt les paquets (ffprobe) ET mesure le volume de toutes les pistes (ffmpeg) EN PARALLÈLE.
    Ctrl+C arrête proprement les deux processus ; ce qui est déjà lu est perdu, le reste est affiché."""
    debut = time.monotonic()
    res = Mesures()
    audio = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    principale = piste_suivie(data)
    suivie = principale or (data.get("streams") or [{}])[0]
    paquets = Paquets(piste=int(suivie.get("index", 0)))
    trouves: Dict[int, Dict[str, str]] = {}
    etat = {"son": 0.0}
    procs: List[subprocess.Popen] = []  # type: ignore[type-arg]
    fils: List[threading.Thread] = []
    try:
        p_paquets = _lancer(commande_paquets(chemin), subprocess.DEVNULL)
        procs.append(p_paquets)
        fils.append(_fil(lire_flux_paquets, p_paquets.stdout, paquets))
        p_son = None
        if audio:
            p_son = _lancer(commande_volume(chemin, range(len(audio))), subprocess.PIPE)
            procs.append(p_son)
            fils += [_fil(lire_progression_ffmpeg, p_son.stdout, etat), _fil(lire_volumes, p_son.stderr, trouves)]
        while any(f.is_alive() for f in fils):
            next(f for f in fils if f.is_alive()).join(0.1)
            if progression and duree:
                parts = [paquets.position / duree] + ([etat["son"] / duree] if p_son else [])
                progression.maj(sum(min(max(p, 0.0), 1.0) for p in parts) / len(parts))
        for p in procs:
            p.wait()
        if p_paquets.returncode:
            res.avertissements.append(f"lecture des paquets incomplète (ffprobe a renvoyé {p_paquets.returncode})")
        if p_son is not None and p_son.returncode and len(audio) > 1 and len(trouves) < len(audio):
            # une piste illisible fait échouer toute la passe commune : on mesure alors piste par piste
            for rang in range(len(audio)):
                if rang not in trouves:
                    p = _lancer(commande_volume(chemin, [rang]), subprocess.PIPE)
                    procs.append(p)
                    _fil(lire_progression_ffmpeg, p.stdout, etat)
                    lire_volumes(p.stderr or [], trouves)
                    p.wait()
        res.paquets = paquets
    except KeyboardInterrupt:
        res.interrompues = True
        res.paquets = None
    except OSError as e:
        res.avertissements.append(f"mesures impossibles : {e.strerror or e}")
        res.paquets = None
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(timeout=5)
        for f in fils:
            f.join(1)
        if progression:
            progression.fin()
    if not res.interrompues:
        for rang, s in enumerate(audio):
            v = trouves.get(rang, {})
            if v:
                res.volumes[int(s["index"])] = (v.get("mean", ""), v.get("max", ""))
        if audio and len(res.volumes) < len(audio):
            res.avertissements.append(f"volume non mesuré pour {len(audio) - len(res.volumes)} piste(s) audio")
    res.temps = time.monotonic() - debut
    return res


_ENCODAGE = re.compile(rb"(x26[45]) (?:- core|\(build) (\d+)[\x20-\x7e]*?options: ([\x20-\x7e]+)")


def reglages_encodage(chemin: Path) -> Tuple[str, str]:
    """x264 et x265 inscrivent souvent leur version et leurs réglages au début de l'image."""
    try:
        with open(chemin, "rb") as fh:
            debut = fh.read(DEBUT_LU)
    except OSError:
        return "", ""
    m = _ENCODAGE.search(debut) if b"x26" in debut else None
    return (f"{m[1].decode()} version {m[2].decode()}", m[3].decode().strip()) if m else ("", "")


def origine(chemin: Path) -> Dict[str, str]:
    """Windows note d'où vient un fichier téléchargé, dans un flux caché du fichier."""
    try:
        with open(f"{chemin}:Zone.Identifier", encoding="utf-8", errors="replace") as fh:
            contenu = fh.read(65536)
    except OSError:
        return {}
    return dict(ligne.strip().split("=", 1) for ligne in contenu.splitlines() if "=" in ligne)


def _xattr(chemin: Path, nom: str) -> bytes:
    """Attribut étendu (Linux, macOS) ; b"" s'il n'existe pas ou si le système ne les gère pas (Windows)."""
    lire = getattr(os, "getxattr", None)
    if lire is None:
        return b""
    try:
        return bytes(lire(str(chemin), nom))
    except (OSError, ValueError, TypeError):
        return b""


def origine_linux(chemin: Path) -> Dict[str, str]:
    """Chrome, Firefox, wget... notent l'adresse dans user.xdg.origin.url / user.xdg.referrer.url."""
    res: Dict[str, str] = {}
    for cle, nom in (("url", "user.xdg.origin.url"), ("page", "user.xdg.referrer.url")):
        valeur = propre(_xattr(chemin, nom).decode("utf-8", "replace")).strip("\x00 ")
        if valeur:
            res[cle] = valeur
    return res


def origine_macos(chemin: Path) -> List[str]:
    """Safari, Chrome... : liste d'adresses (fichier puis page) dans un plist binaire."""
    brut = _xattr(chemin, "com.apple.metadata:kMDItemWhereFroms")
    if not brut:
        return []
    try:
        valeur = plistlib.loads(brut)
    except Exception:
        return []
    if isinstance(valeur, str):
        valeur = [valeur]
    if not isinstance(valeur, list):
        return []
    return [propre(v).strip() for v in valeur if isinstance(v, str) and propre(v).strip()]


_URL = re.compile(r"(?:https?|ftp)://[^\s<>\"']+", re.IGNORECASE)


def toutes_etiquettes(data: Json) -> List[Tuple[str, str]]:
    """Étiquettes du conteneur d'abord, puis celles des pistes : [(clé en minuscules, valeur)]."""
    res: List[Tuple[str, str]] = []
    sources = [data.get("format", {}).get("tags", {})] + [s.get("tags", {}) for s in data.get("streams", [])]
    for tags in sources:
        if isinstance(tags, dict):
            res += [(str(k).lower(), str(v)) for k, v in tags.items()]
    return res


def origine_etiquettes(data: Json) -> Tuple[str, str]:
    """(adresse, clé) depuis purl, source, website, url, ou un commentaire qui contient une adresse."""
    tags = toutes_etiquettes(data)
    for cle in CLES_ORIGINE:
        for k, v in tags:
            if k != cle:
                continue
            m = _URL.search(v)
            if m:
                return propre(m.group(0)).rstrip(".,;)"), cle
            if cle in ("source", "website") and propre(v).strip():
                return propre(v).strip(), cle
    return "", ""


@dataclass
class OrigineFichier:
    url: str = ""
    page: str = ""
    provenance: str = ""        # zone Windows : Internet, réseau local...
    source: str = ""            # d'où vient l'information

    def texte(self) -> str:
        return self.url or self.page or NON_RENSEIGNE


def detecter_origine(chemin: Path, data: Optional[Json] = None) -> OrigineFichier:
    """Windows (Zone.Identifier) > Linux (user.xdg.*) > macOS (kMDItemWhereFroms) > étiquettes de la vidéo."""
    o = OrigineFichier()
    zone = origine(chemin)
    o.provenance = propre(ZONES.get(zone.get("ZoneId", "").strip(), ""))
    hote, page = propre(zone.get("HostUrl", "")).strip(), propre(zone.get("ReferrerUrl", "")).strip()
    if hote.startswith("about:"):
        hote = ""
    if hote or page:
        o.url, o.page, o.source = hote or page, page, "Windows (Zone.Identifier)"
    elif lin := origine_linux(chemin):
        o.url, o.page, o.source = lin.get("url") or lin.get("page", ""), lin.get("page", ""), \
            "attributs étendus (user.xdg)"
    elif mac := origine_macos(chemin):
        o.url, o.page, o.source = mac[0], mac[1] if len(mac) > 1 else "", "macOS (kMDItemWhereFroms)"
    elif data:
        url, cle = origine_etiquettes(data)
        if url:
            o.url, o.source = url, f"étiquette de la vidéo ({cle})"
    if o.page == o.url:
        o.page = ""
    return o


def detecter_auteur(data: Json) -> Tuple[str, str]:
    """(auteur, clé) : author, artist, uploader, creator... ; ("", "") si la vidéo ne le dit pas."""
    tags = toutes_etiquettes(data)
    for cle in CLES_AUTEUR:
        for k, v in tags:
            if k == cle and propre(v).strip():
                return propre(v).strip(), cle
    return "", ""


def texte_auteur(data: Json, detail: bool = False) -> str:
    auteur, cle = detecter_auteur(data)
    if not auteur:
        return AUTEUR_INCONNU
    return f"{auteur} [{ETIQUETTES.get(cle, cle).lower()}]" if detail else auteur

# ====================================================================
# SECTIONS : [(titre, [(champ, valeur)])]
# ====================================================================

Section = Tuple[str, List[Tuple[str, str]]]


def statistique(cle: str) -> bool:
    """Étiquettes ajoutées par mkvmerge : déjà données autrement (durée, débit...)."""
    return cle.upper().startswith(("_STATISTICS", "DURATION", "BPS", "NUMBER_OF_"))


def restes(data: Json, montres: set) -> str:  # type: ignore[type-arg]
    """Les champs techniques sans ligne à eux : rien de ce que donne le fichier n'est caché."""
    stats = {k: v for k, v in data.get("tags", {}).items() if statistique(k)}
    return " ; ".join(f"{k}={v}" for k, v in {**data, **stats}.items()
                      if k not in montres and not isinstance(v, (dict, list)) and str(v) not in ("", "N/A", "0/0"))


def etiquettes(tags: Json) -> List[Tuple[str, str]]:
    return [(ETIQUETTES.get(k.lower(), k), str(v)) for k, v in tags.items()
            if k.lower() != "language" and not statistique(k)]


def _date(t: float) -> str:
    return time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(t))


def section_fichier(chemin: Path, data: Optional[Json] = None) -> Section:
    st = chemin.stat()
    o = detecter_origine(chemin, data)
    # st_ctime n'est la date de création que sous Windows (ailleurs : dernier changement d'attributs)
    creation = getattr(st, "st_birthtime", None) or (st.st_ctime if os.name == "nt" else None)
    return "FICHIER", [
        ("Nom", chemin.name),
        ("Dossier", str(chemin.parent)),
        ("Auteur", texte_auteur(data or {}, detail=True)),        # toujours affiché
        ("Origine", o.texte()),                                   # toujours affiché
        ("Origine relevée par", o.source),
        ("Page d'origine", o.page),
        ("Provenance", o.provenance),
        ("Taille", f"{taille_texte(st.st_size)} ({milliers(st.st_size)} octets)"),
        ("Modifié le", _date(st.st_mtime)),
        ("Créé sur ce disque le", _date(creation) if creation else "")]


def section_conteneur(data: Json) -> Section:
    f = data.get("format", {})
    types = Counter(s.get("codec_type", "?") for s in data["streams"])
    return "CONTENEUR", [
        ("Format", f"{f.get('format_long_name', '?')} ({f.get('format_name', '?')})"),
        ("Durée", f"{duree_texte(nombre(f['duration']))} ({virgule(nombre(f['duration']), 3)} s)"
         if f.get("duration") else ""),
        ("Débit total", debit_texte(nombre(f["bit_rate"])) if f.get("bit_rate") else ""),
        ("Pistes", ", ".join(f"{n} {NOMS_TYPES.get(t, t)}" for t, n in types.items())),
        ("Début", f"{virgule(nombre(f.get('start_time')), 3)} s" if nombre(f.get("start_time")) else ""),
        *etiquettes(f.get("tags", {}))]


def debit_piste(s: Json, paquets: Optional[Paquets], duree: float) -> float:
    if nombre(s.get("bit_rate")):
        return nombre(s["bit_rate"])
    index = s.get("index")
    if paquets and duree and isinstance(index, int) and paquets.octets.get(index):
        return paquets.octets[index] * 8 / duree
    return nombre(s.get("tags", {}).get("BPS"))


def roles(s: Json) -> str:
    return ", ".join(ROLES.get(k, k) for k, v in s.get("disposition", {}).items() if v)


def codec(s: Json) -> str:
    return " - ".join(filter(None, [s.get("codec_name", "") or "?", s.get("codec_long_name", "")]))


_BITS = re.compile(r"(?:p0?|gray)(\d\d)(?:le|be)$")


def bits_couleur(s: Json) -> str:
    """bits_per_raw_sample, sinon déduit du format : yuv420p10le, p010le, gray12le -> 10 / 10 / 12."""
    m = _BITS.search(str(s.get("pix_fmt", "")))
    return str(s.get("bits_per_raw_sample") or (m[1] if m else "8"))


def niveau(s: Json) -> str:
    n = nombre(s.get("level", -99))
    diviseur = {"h264": 10, "hevc": 30}.get(s.get("codec_name", ""))
    return f"niveau {virgule(n / diviseur, 1)}" if diviseur and n > 0 else ""


def rotation_de(s: Json) -> int:
    return int(next((nombre(d["rotation"]) for d in s.get("side_data_list", []) if d.get("rotation")), 0))


def section_video(s: Json, titre: str, encodage: Tuple[str, str], paquets: Optional[Paquets],
                  duree: float) -> Section:
    l, h = int(s.get("width", 0) or 0), int(s.get("height", 0) or 0)  # noqa: E741
    ips = nombre(s.get("avg_frame_rate")) or nombre(s.get("r_frame_rate"))
    debit = debit_piste(s, paquets, duree)
    image_jointe = s.get("disposition", {}).get("attached_pic")
    rotation = rotation_de(s)
    pixels = str(s.get("sample_aspect_ratio", "1:1"))
    affichee = ""
    if pixels not in ("1:1", "0:1", "N/A") and h and ":" in pixels:
        try:
            a, b = (int(x) for x in pixels.split(":", 1))
            if a and b:
                affichee = f"{round(l * a / b)}x{h} (pixels non carrés, {pixels})"
        except ValueError:
            pass
    encodeur, reglages = ("", "") if image_jointe else encodage
    lignes = [
        ("Définition", f"{l}x{h} ({min(l, h)}p {classe_definition(l, h)}, {virgule(l * h / 1e6)} mégapixels)"
         if l and h else ""),
        ("Affichée en", affichee),
        ("Format d'image", proportions(s, l, h)),
        ("Orientation", "verticale" if (h > l) != (abs(rotation) % 180 == 90) else "horizontale"),
        ("Rotation", f"{rotation}°" if rotation else ""),
        ("Codec", codec(s)),
        ("Profil et niveau", " ".join(filter(None, [s.get("profile", ""), niveau(s)]))),
        ("Images par seconde", "" if image_jointe or not ips else virgule(ips, 3)),
        ("Nombre d'images", milliers(int(nombre(s.get("nb_frames")))) if nombre(s.get("nb_frames")) else ""),
        ("Balayage", ENTRELACEMENT.get(s.get("field_order", ""), "")),
        ("Débit", debit_texte(debit) if debit and not image_jointe else ""),
        ("Bits par pixel", f"{virgule(debit / (l * h * ips), 3)} (plus c'est haut, moins l'image est compressée)"
         if debit and l * h * ips and not image_jointe else ""),
        ("Couleurs", f"{s.get('pix_fmt', '?')}, {bits_couleur(s)} bits par couleur"),
        ("Espace de couleurs", ", ".join(dict.fromkeys(filter(None, (
            s.get(k) for k in ("color_space", "color_primaries", "color_transfer", "color_range")))))),
        ("HDR", HDR.get(s.get("color_transfer", ""), "non (image standard)" if not image_jointe else "")),
        ("Encodeur", encodeur),
        ("Réglage demandé", mode_encodage(reglages)),
        ("Réglages complets", reglages),
        ("Rôle", roles(s)),
        *etiquettes(s.get("tags", {}))]
    if s.get("tags", {}).get("language", "und") != "und":
        lignes.insert(0, ("Langue", langue(s["tags"]["language"])))
    for d in s.get("side_data_list", []):
        lignes.append((d.get("side_data_type", "Donnée annexe"),
                       ", ".join(f"{k}={v}" for k, v in d.items() if k not in ("side_data_type", "displaymatrix"))))
    lignes.append(("Autres champs", restes(s, {
        "width", "height", "codec_name", "codec_long_name", "profile", "level", "avg_frame_rate", "nb_frames",
        "field_order", "bit_rate", "pix_fmt", "bits_per_raw_sample", "display_aspect_ratio", "sample_aspect_ratio",
        "color_space", "color_primaries", "color_transfer", "color_range", "codec_type", "index"})))
    return titre, lignes


def section_audio(s: Json, titre: str, paquets: Optional[Paquets], duree: float, volume: Tuple[str, str]) -> Section:
    tags = s.get("tags", {})
    debit = debit_piste(s, paquets, duree)
    canaux = CANAUX.get(int(s.get("channels", 0) or 0), "") or str(s.get("channel_layout", ""))
    frequence = int(nombre(s.get("sample_rate")))
    return titre, [
        ("Langue", langue(tags.get("language", ""))),
        ("Codec", codec(s)),
        ("Profil", s.get("profile", "")),
        ("Canaux", f"{s.get('channels', '?')}" + (f" ({canaux})" if canaux else "")),
        ("Fréquence", f"{milliers(frequence)} Hz" if frequence else ""),
        ("Débit", debit_texte(debit) if debit else ""),
        ("Volume moyen", volume[0]),
        ("Volume maximal", volume[1] + (" (au maximum : risque de saturation)"
                                        if volume[1] in ("0,0 dB", "-0,0 dB") else "")),
        ("Rôle", roles(s)),
        *etiquettes(tags),
        ("Autres champs", restes(s, {"codec_name", "codec_long_name", "profile", "channels", "sample_rate",
                                     "bit_rate", "codec_type", "index"}))]


def section_autre(s: Json, titre: str) -> Section:
    tags = s.get("tags", {})
    return titre, [
        ("Langue", langue(tags.get("language", "")) if s.get("codec_type") == "subtitle" else ""),
        ("Format", " - ".join(filter(None, [s.get("codec_name", ""), s.get("codec_long_name", "")]))),
        ("Rôle", roles(s)),
        *etiquettes(tags),
        ("Autres champs", restes(s, {"codec_name", "codec_long_name", "codec_type", "index"}))]


def mediane(valeurs: List[float]) -> float:
    ordre = sorted(valeurs)
    return ordre[len(ordre) // 2]


def section_mesures(s: Json, paquets: Paquets, duree: float) -> Section:
    piste = s["index"]
    instants = sorted(paquets.instants) if paquets.piste == piste else []
    cles = sorted(paquets.cles) if paquets.piste == piste else []
    lignes = [("Images comptées", milliers(paquets.nombre[piste])),
              ("Poids de l'image", taille_texte(paquets.octets[piste])),
              ("Poids du reste", taille_texte(sum(paquets.octets.values()) - paquets.octets[piste]))]
    ecarts = [b - a for a, b in zip(instants, instants[1:]) if b > a]
    if ecarts:
        milieu = mediane(ecarts)
        tolerance = max(0.002, 0.1 * milieu)
        irreguliers = sum(abs(e - milieu) > tolerance for e in ecarts)
        regulier = irreguliers <= 0.01 * len(ecarts)
        lignes.append(("Cadence", ("constante" if regulier else "variable")
                       + (f" ({milliers(irreguliers)} écart(s) irrégulier(s))" if irreguliers else "")))
        plus_long = max(ecarts)
        if plus_long > 1:
            lignes.append(("Plus long trou", f"{virgule(plus_long, 1)} s sans nouvelle image"))
    if cles:
        intervalles = [b - a for a, b in zip(cles, cles[1:])]
        detail = f", une toutes les {virgule(sum(intervalles) / len(intervalles), 1)} s en moyenne " \
                 f"(au plus {virgule(max(intervalles), 1)} s)" if intervalles else ""
        lignes.append(("Images clés", milliers(len(cles)) + detail))
    secondes = paquets.par_seconde if paquets.piste == piste else Counter()
    if secondes:
        pic = max(secondes, key=lambda k: secondes[k])
        lignes.append(("Débit le plus haut", f"{debit_texte(secondes[pic] * 8)} à {duree_texte(pic)}"))
    return "MESURES (fichier parcouru en entier)", lignes


def section_chapitres(chapitres: List[Json]) -> Section:
    return f"CHAPITRES ({len(chapitres)})", [
        (duree_texte(nombre(c.get("start_time"))), c.get("tags", {}).get("title", f"Chapitre {k}"))
        for k, c in enumerate(chapitres, 1)]


# ====================================================================
# TABLEAUX DE SYNTHÈSE
# ====================================================================


def _codec_audio(data: Json) -> str:
    audio = [s for s in data["streams"] if s.get("codec_type") == "audio"]
    return audio[0].get("codec_name", "?") if audio else "sans son"


def resume(data: Json) -> str:
    """L'essentiel en une ligne : 1080p | 0:24:10 | 285 Mo | h264 + aac | 23,976 images/s"""
    f = data.get("format", {})
    v = piste_suivie(data) or {}
    ips = nombre(v.get("avg_frame_rate"))
    return " | ".join(filter(None, [
        f"{min(int(v['width']), int(v.get('height', 0)))}p" if v.get("width") else "pas d'image",
        duree_texte(nombre(f.get("duration"))), taille_texte(nombre(f.get("size"))),
        " + ".join(filter(None, [v.get("codec_name", ""), _codec_audio(data)])),
        f"{virgule(ips, 3)} images/s" if ips else ""]))


def fusionner_filets(haut: str, bas: str) -> str:
    """Raccorde deux tableaux de même largeur : un « + » partout où l'un des deux filets a une jonction."""
    return "".join("+" if "+" in (a, b) else b for a, b in zip(haut, bas))


def synthese(data: Json, place: int, style: Callable[[str, str], str] = sty, nom: str = "",
             chemin: Optional[Path] = None) -> List[str]:
    """Tableau de synthèse : les chiffres clés d'un coup d'oeil, puis l'auteur et l'origine (toujours visibles)."""
    f = data.get("format", {})
    v = piste_suivie(data) or {}
    l, h = int(v.get("width", 0) or 0), int(v.get("height", 0) or 0)  # noqa: E741
    ips = nombre(v.get("avg_frame_rate")) or nombre(v.get("r_frame_rate"))
    hdr = HDR.get(v.get("color_transfer", ""), "")
    cols = [Colonne("Définition", mini=6), Colonne("Durée", ">"), Colonne("Taille", ">"), Colonne("Débit", ">"),
            Colonne("Vidéo", mini=5), Colonne("Audio", mini=5), Colonne("Images/s", ">"),
            Colonne("Pistes", ">")]
    valeurs: List[Cellule] = [
        (f"{min(l, h)}p {classe_definition(l, h)}" + (f" {hdr.split()[0]}" if hdr else "")) if l and h
        else ("pas d'image", "warn"),
        duree_texte(nombre(f.get("duration"))) if f.get("duration") else "-",
        taille_texte(nombre(f.get("size"))) if f.get("size") else "-",
        debit_texte(nombre(f.get("bit_rate"))) if nombre(f.get("bit_rate")) else "-",
        v.get("codec_name", "-") or "-",
        _codec_audio(data),
        virgule(ips, 3) if ips and v else "-",
        str(len(data["streams"]))]
    chiffres = tableau(cols, [valeurs], titre="SYNTHÈSE", note=nom, place=place, plein=True, style=style)
    auteur = texte_auteur(data)
    origine_texte = detecter_origine(chemin, data).texte() if chemin else (origine_etiquettes(data)[0] or NON_RENSEIGNE)
    premiere = len(retirer_ansi(chiffres[-1]).split("+")[1]) - 2      # aligne « Auteur » sous « Définition »
    identite = tableau([Colonne("Champ", mini=max(7, min(premiere, LARGEUR_CHAMP)), maxi=LARGEUR_CHAMP, style="dim"),
                        Colonne("Valeur", souple=True, mini=10)],
                       [["Auteur", (auteur, "dim") if auteur == AUTEUR_INCONNU else auteur],
                        ["Origine", (origine_texte, "dim") if origine_texte == NON_RENSEIGNE else origine_texte]],
                       place=place, plein=True, entetes=False, style=style)
    bas, haut = retirer_ansi(chiffres[-1]), retirer_ansi(identite[0])
    if len(bas) != len(haut):           # terminal minuscule : largeurs différentes, deux blocs séparés
        return chiffres + identite
    return chiffres[:-1] + [style(fusionner_filets(bas, haut), "bord")] + identite[1:]


def tableau_pistes(data: Json, mesures: Mesures, duree: float, place: int,
                   style: Callable[[str, str], str] = sty) -> List[str]:
    paquets = mesures.paquets
    lignes: List[List[Cellule]] = []
    for s in data["streams"]:
        genre = s.get("codec_type", "?")
        tags = s.get("tags", {})
        details: List[str] = []
        if genre == "video":
            if s.get("disposition", {}).get("attached_pic"):
                details.append("pochette / image jointe")
            else:
                ips = nombre(s.get("avg_frame_rate")) or nombre(s.get("r_frame_rate"))
                details += [f"{s.get('width', '?')}x{s.get('height', '?')}",
                            f"{virgule(ips, 3)} i/s" if ips else "", str(s.get("pix_fmt", "")),
                            HDR.get(s.get("color_transfer", ""), "")]
        elif genre == "audio":
            n = int(s.get("channels", 0) or 0)
            vol = mesures.volumes.get(s.get("index", -1))
            details += [CANAUX.get(n, f"{n} canaux"), f"{milliers(int(nombre(s.get('sample_rate'))))} Hz",
                        f"moy. {vol[0]} / max. {vol[1]}" if vol and vol[0] else ""]
        elif genre == "attachment":
            details.append(str(tags.get("filename", "")))
        else:
            details.append(str(s.get("codec_long_name", "")))
        debit = debit_piste(s, paquets, duree) if genre in ("video", "audio") else 0
        code = str(tags.get("language", ""))
        lignes.append([
            str(s.get("index", "?")),
            NOMS_TYPES.get(genre, genre),
            str(s.get("codec_name", "?")),
            langue(code) if code and code != "und" else "-",
            ", ".join(filter(None, details)),
            debit_texte(debit) if debit else "-",
            roles(s) or "-"])
    cols = [Colonne("#", ">", mini=1), Colonne("Type", mini=4, maxi=12), Colonne("Codec", mini=4, maxi=12),
            Colonne("Langue", mini=4, maxi=12), Colonne("Détails", souple=True, mini=12),
            Colonne("Débit", ">", mini=5), Colonne("Rôle", mini=4, maxi=22)]
    return tableau(cols, lignes, titre=f"PISTES ({len(lignes)})", place=place, plein=True, style=style)


def tableau_chapitres(chapitres: List[Json], duree: float, place: int,
                      style: Callable[[str, str], str] = sty) -> List[str]:
    lignes: List[List[Cellule]] = []
    for k, c in enumerate(chapitres, 1):
        debut = nombre(c.get("start_time"))
        fin = nombre(c.get("end_time")) or duree
        lignes.append([str(k), duree_texte(debut), duree_texte(fin), duree_texte(max(0.0, fin - debut)),
                       c.get("tags", {}).get("title", f"Chapitre {k}")])
    cols = [Colonne("#", ">", mini=1), Colonne("Début", ">"), Colonne("Fin", ">"), Colonne("Durée", ">"),
            Colonne("Titre", souple=True, mini=10)]
    return tableau(cols, lignes, titre=f"CHAPITRES ({len(lignes)})", place=place, plein=True, style=style)


@dataclass
class Etape:
    nom: str
    duree: Optional[float]
    statut: str                 # clé de BADGES
    detail: str = ""


def tableau_bilan(etapes: Sequence[Etape], place: int, style: Callable[[str, str], str] = sty,
                  total: Optional[float] = None) -> List[str]:
    lignes: List[List[Cellule]] = [
        [e.nom, secondes_texte(e.duree) if e.duree is not None else "-",
         (BADGES[e.statut], STYLE_BADGE[e.statut]), e.detail] for e in etapes]
    alertes = sum(e.statut in ("warn", "err") for e in etapes)
    pied: Optional[List[Cellule]] = None
    if total is not None:
        pied = ["TOTAL", secondes_texte(total),
                (BADGES["ok"], "ok") if not alertes else (BADGES["warn"], "warn"),
                "aucun problème" if not alertes else f"{alertes} point(s) à vérifier"]
    cols = [Colonne("Étape", mini=6, maxi=34), Colonne("Durée", ">", mini=5), Colonne("Statut", "^", mini=6),
            Colonne("Détail", souple=True, mini=10)]
    return tableau(cols, lignes, titre="BILAN DE L'ANALYSE", note=f"par {AUTEUR_SCRIPT}", place=place, plein=True,
                   style=style, pied=pied)

# ====================================================================
# ANALYSE COMPLÈTE D'UNE VIDÉO
# ====================================================================


def construire(chemin: Path, data: Json, mesures: Mesures) -> List[Section]:
    duree = nombre(data.get("format", {}).get("duration"))
    paquets = mesures.paquets
    sections = [section_fichier(chemin, data), section_conteneur(data)]
    totaux, vus = Counter(s.get("codec_type") for s in data["streams"]), Counter()   # type: ignore[var-annotated]
    encodage: Optional[Tuple[str, str]] = None       # lu une seule fois, même avec plusieurs pistes vidéo
    principale = piste_suivie(data)
    for s in data["streams"]:
        genre = s.get("codec_type")
        vus[genre] += 1
        titre = TITRES_TYPES.get(genre, "DONNÉES") + (f" {vus[genre]}/{totaux[genre]}" if totaux[genre] > 1 else "")
        if genre == "video":
            if encodage is None and not s.get("disposition", {}).get("attached_pic"):
                encodage = reglages_encodage(chemin)
            sections.append(section_video(s, titre, encodage or ("", ""), paquets, duree))
        elif genre == "audio":
            sections.append(section_audio(s, titre, paquets, duree, mesures.volumes.get(s["index"], ("", ""))))
        else:
            sections.append(section_autre(s, titre))
    if paquets and principale:
        sections.append(section_mesures(principale, paquets, duree))
    return [(titre, [(propre(c), propre(v)) for c, v in lignes if v]) for titre, lignes in sections]


def rendre(data: Json, sections: Sequence[Section], mesures: Mesures, place: int,
           style: Callable[[str, str], str] = sty, complet: bool = False, avec_synthese: bool = True,
           nom: str = "", chemin: Optional[Path] = None) -> List[str]:
    """Les mêmes tableaux servent à l'écran (couleurs, largeur du terminal) et au rapport (complet, sans style)."""
    duree = nombre(data.get("format", {}).get("duration"))
    blocs: List[List[str]] = []
    if avec_synthese:
        blocs.append(synthese(data, place, style, nom, chemin))
    blocs.append(tableau_pistes(data, mesures, duree, place, style))
    for titre, lignes in sections:
        visibles = [(c, v) for c, v in lignes if complet or c not in CHAMPS_DU_RAPPORT]
        if visibles:
            blocs.append(tableau_champs(titre, visibles, place, style))
    if data.get("chapters"):
        blocs.append(tableau_chapitres(data["chapters"], duree, place, style))
    res: List[str] = []
    for bloc in blocs:
        res += [""] + bloc
    return res


def entete_rapport(chemin: Path) -> str:
    return f"INFOS VIDÉO - {chemin}"


def chemin_rapport(chemin: Path, dossier: Optional[Path] = None) -> Path:
    """film.mkv.txt ; si un autre film.mkv (autre dossier) a déjà son rapport : film.mkv (2).txt.
    L'original écrasait le rapport de la première vidéo."""
    dossier = dossier or DOSSIER_RAPPORTS
    nom = propre(chemin.name)[:200]
    entete = entete_rapport(chemin)
    for k in range(1, 1000):
        candidat = dossier / (f"{nom}.txt" if k == 1 else f"{nom} ({k}).txt")
        if not candidat.exists():
            return candidat
        try:
            with open(candidat, encoding="utf-8-sig", errors="replace") as fh:
                if fh.readline().rstrip("\r\n") == entete:
                    return candidat
        except OSError:
            continue
    return dossier / f"{nom} ({int(time.time())}).txt"


def ecrire_rapport(chemin: Path, data: Json, sections: Sequence[Section], mesures: Mesures,
                   etapes: Sequence[Etape], dossier: Optional[Path] = None) -> Tuple[Optional[Path], str]:
    """Écriture atomique (fichier temporaire puis remplacement) : jamais de rapport à moitié écrit."""
    dossier = dossier or DOSSIER_RAPPORTS
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        rapport = chemin_rapport(chemin, dossier)
        signature = f"video_infos v{__version__} - script de {AUTEUR_SCRIPT}"
        texte = [entete_rapport(chemin), f"Relevé du {time.strftime('%d/%m/%Y %H:%M')} - {signature}",
                 "", resume(data)]
        texte += rendre(data, sections, mesures, LARGEUR_RAPPORT, sans_style, complet=True, nom=chemin.name,
                        chemin=chemin)
        texte += [""] + tableau_bilan(etapes, LARGEUR_RAPPORT, sans_style)
        texte += ["", f"-- Rapport généré par {signature} --"]
        texte += ["", "", "  DONNÉES BRUTES (ffprobe)", "", json.dumps(data, indent=2, ensure_ascii=False)]
        temporaire = rapport.with_name(rapport.name + ".tmp")
        temporaire.write_text("\n".join(ligne.rstrip() for ligne in texte) + "\n", encoding="utf-8-sig")
        os.replace(temporaire, rapport)
        return rapport, ""
    except OSError as e:
        return None, str(e.strerror or e)


@dataclass
class Resultat:
    chemin: Path
    ok: bool
    definition: str = "-"
    duree: float = 0.0
    taille: float = 0.0
    temps: float = 0.0
    message: str = ""
    alertes: int = 0


def erreur_lisible(erreur: str, chemin: Optional[Path] = None) -> str:
    lignes = [ligne for ligne in erreur.splitlines() if ligne.strip()]
    message = lignes[-1] if lignes else "erreur inconnue"
    if chemin is not None and message.startswith(f"{chemin}: "):
        message = message[len(str(chemin)) + 2:]       # le chemin est déjà affiché juste au-dessus
    return propre(message)


def traiter(chemin: Path, rapide: bool = False, mesureur: Callable[..., Mesures] = mesurer,
            dossier_rapports: Optional[Path] = None) -> Resultat:
    debut = time.monotonic()
    place = largeur_ecran()
    print()
    dire("go", sty(propre(str(chemin)), "gras"))
    data, erreur = sonder(chemin)
    t_sonde = time.monotonic() - debut
    if not data:
        message = erreur_lisible(erreur, chemin)
        print()
        print("\n".join(tableau([Colonne("Fichier", maxi=40), Colonne("Problème", souple=True, mini=12)],
                                [[propre(chemin.name), (message, "err")]],
                                titre="ERREUR : fichier abîmé ou qui n'est pas une vidéo", place=place, plein=True)))
        return Resultat(chemin, False, temps=time.monotonic() - debut, message=message)

    print()
    print("\n".join(synthese(data, place, nom=chemin.name, chemin=chemin)))
    duree = nombre(data.get("format", {}).get("duration"))
    if rapide:
        mesures = Mesures(ignorees=True)
    else:
        mesures = mesureur(chemin, data, duree, Progression("Mesures (images + volume)"))
        if mesures.interrompues:
            dire("warn", sty("Mesures interrompues : le reste est affiché.", "warn"))
    sections = construire(chemin, data, mesures)
    print("\n".join(rendre(data, sections, mesures, place, avec_synthese=False)))

    nb_audio = sum(s.get("codec_type") == "audio" for s in data["streams"])
    if mesures.ignorees:
        etape_mesures = Etape("Mesures (images + volume)", None, "skip", "ignorées (mode rapide)")
    elif mesures.interrompues:
        etape_mesures = Etape("Mesures (images + volume)", mesures.temps, "warn", "interrompues (Ctrl+C)")
    else:
        compte = milliers(sum(mesures.paquets.nombre.values())) if mesures.paquets else "0"
        etape_mesures = Etape("Mesures (images + volume)", mesures.temps, "warn" if mesures.avertissements else "ok",
                              f"{compte} paquets lus, " + (f"{len(mesures.volumes)}/{nb_audio} piste(s) audio "
                                                         "mesurée(s), en parallèle" if nb_audio else "sans piste audio"))
    etapes = [Etape("Lecture des informations", t_sonde, "ok", f"ffprobe : {len(data['streams'])} piste(s)"),
              etape_mesures]
    if erreur:
        etapes.append(Etape("Défaut signalé à la lecture", None, "warn", propre(erreur.splitlines()[0])))
    etapes += [Etape("Avertissement", None, "warn", propre(a)) for a in mesures.avertissements]
    t_rapport = time.monotonic()
    rapport, probleme = ecrire_rapport(chemin, data, sections, mesures, etapes, dossier_rapports)
    etapes.append(Etape("Rapport texte", time.monotonic() - t_rapport, "ok" if rapport else "err",
                        rapport.name if rapport else f"non écrit : {probleme}"))
    total = time.monotonic() - debut
    print()
    print("\n".join(tableau_bilan(etapes, place, total=total)))
    if rapport:
        dire("info", "Rapport avec le détail technique : " + lien(propre(str(rapport)), rapport))
    v = piste_suivie(data) or {}
    l, h = int(v.get("width", 0) or 0), int(v.get("height", 0) or 0)  # noqa: E741
    return Resultat(chemin, True, definition=f"{min(l, h)}p" if l and h else "audio", duree=duree,
                    taille=nombre(data.get("format", {}).get("size")) or float(chemin.stat().st_size),
                    temps=total, alertes=sum(e.statut in ("warn", "err") for e in etapes))


def tableau_session(resultats: Sequence[Resultat], place: int, style: Callable[[str, str], str] = sty) -> List[str]:
    lignes: List[List[Cellule]] = []
    for k, r in enumerate(resultats, 1):
        statut: Cellule = ((BADGES["err"], "err") if not r.ok else
                           (BADGES["warn"], "warn") if r.alertes else (BADGES["ok"], "ok"))
        lignes.append([str(k), propre(r.chemin.name), r.definition if r.ok else "-",
                       duree_texte(r.duree) if r.ok else "-", taille_texte(r.taille) if r.ok else "-",
                       secondes_texte(r.temps), statut])
    ok = sum(r.ok for r in resultats)
    pied: List[Cellule] = [
        "", f"TOTAL : {len(resultats)} fichier(s), {ok} OK, {len(resultats) - ok} en erreur", "",
        duree_texte(sum(r.duree for r in resultats)), taille_texte(sum(r.taille for r in resultats)),
        secondes_texte(sum(r.temps for r in resultats)),
        (BADGES["ok"], "ok") if ok == len(resultats) else (BADGES["warn"], "warn")]
    cols = [Colonne("#", ">", mini=1), Colonne("Fichier", souple=True, mini=12), Colonne("Défin.", mini=5),
            Colonne("Durée", ">"), Colonne("Taille", ">"), Colonne("Analyse", ">"), Colonne("Statut", "^", mini=6)]
    return tableau(cols, lignes, titre="RÉCAPITULATIF DE LA SESSION", place=place, plein=True, style=style,
                   pied=pied if resultats else None, vide="aucune vidéo analysée pour l'instant")

# ====================================================================
# PROGRAMME
# ====================================================================


def nettoyer_chemin(brut: str) -> str:
    """Accepte un chemin collé tel quel, entre guillemets, glissé-déposé dans PowerShell (& 'C:\\...'),
    une adresse file:///..., ou glissé dans le Terminal macOS/Linux (espaces échappés : Mon\\ film.mkv)."""
    brut = brut.strip()
    if brut.startswith("& "):
        brut = brut[2:].strip()
    brut = brut.strip('"').strip("'").strip()
    if brut.lower().startswith("file://"):
        u = urlparse(brut)
        p = unquote(u.path)
        if re.match(r"^/[A-Za-z]:", p):
            p = p[1:]
        brut = f"//{u.netloc}{p}" if u.netloc not in ("", "localhost") else p
    if os.name != "nt" and "\\" in brut and not os.path.exists(brut):
        sans = re.sub(r"\\(.)", r"\1", brut)
        if os.path.exists(sans):
            brut = sans
    return brut


def videos_du_dossier(dossier: Path) -> List[Path]:
    try:
        return sorted((p for p in dossier.iterdir() if p.suffix.lower() in EXTENSIONS_VIDEO and p.is_file()),
                      key=lambda p: p.name.lower())
    except OSError:
        return []


COMMANDES = (("q", "quitter (affiche le récapitulatif)"), ("?", "afficher cette aide"),
             ("r", "récapitulatif des vidéos déjà analysées"), ("m", "mesures complètes / mode rapide"))


def aide_commandes(place: int) -> List[str]:
    return tableau([Colonne("Touche", "^", mini=6), Colonne("Action", souple=True)],
                   [[k, a] for k, a in COMMANDES] + [["chemin", "analyser une vidéo, ou toutes celles d'un dossier"]],
                   titre="COMMANDES", place=min(place, 72), plein=True)


AIDE = f"""video_infos_optimise.py v{__version__} - toutes les informations d'un fichier vidéo
Script de {AUTEUR_SCRIPT}

Utilisation :
  python video_infos_optimise.py [options] [vidéo ou dossier ...]

Options :
  --rapide         ne pas parcourir tout le fichier (pas de mesures d'images ni de volume)
  --sans-couleur   désactiver les couleurs (ou variable d'environnement NO_COLOR=1)
  -h, --help       afficher cette aide

Sans argument, le script demande le chemin d'une vidéo (on peut la glisser dans la fenêtre).
Les rapports texte sont écrits dans : {DOSSIER_RAPPORTS}
"""


@dataclass
class Options:
    rapide: bool = False
    sans_couleur: bool = False
    aide: bool = False
    chemins: List[str] = field(default_factory=list)


def lire_arguments(argv: Sequence[str]) -> Options:
    opts, fin_options = Options(), False
    for a in argv:
        cle = a.lower()
        if not fin_options and cle == "--":
            fin_options = True
        elif not fin_options and cle in ("--rapide", "--fast"):
            opts.rapide = True
        elif not fin_options and cle in ("--sans-couleur", "--no-color"):
            opts.sans_couleur = True
        elif not fin_options and cle in ("-h", "--help", "/?", "--aide"):
            opts.aide = True
        else:
            opts.chemins.append(a)
    return opts


def bandeau(place: int, rapide: bool = False) -> None:
    if CONSOLE.ansi:
        sys.stdout.write("\033[2J\033[H")      # efface l'écran sans lancer de shell (au lieu de cls/clear)
    largeur_bandeau = place
    print("\n".join(cadre([("I N F O S   V I D É O" + f"   v{__version__}".rjust(largeur_bandeau - 27), "titre"),
                           ("Tout savoir sur un fichier vidéo - lecture seule, la vidéo n'est jamais modifiée",
                            "dim"),
                           (f"Script de {AUTEUR_SCRIPT}", "dim")], largeur_bandeau)))
    mode = "rapide (sans mesures)" if rapide else "complet (avec mesures)"
    dire("info", f"Colle ou glisse le chemin d'une vidéo ou d'un dossier.  Mode : {sty(mode, 'gras')}")
    dire("info", "Commandes : q quitter | ? aide | r récapitulatif | m changer de mode")


def attendre_entree() -> None:
    """Garde la fenêtre ouverte après un double-clic, sans planter sans clavier (EOF)."""
    if sys.stdin and sys.stdin.isatty():
        with contextlib.suppress(EOFError, KeyboardInterrupt):
            input("\n  Entrée pour quitter : ")


def ffmpeg_manquant(place: int) -> None:
    dire("err", sty("ffmpeg et ffprobe sont introuvables. Installe-les, puis rouvre le terminal :", "err"))
    print()
    print("\n".join(tableau([Colonne("Système", mini=8), Colonne("Commande", souple=True)],
                            [["Windows", "winget install Gyan.FFmpeg"], ["macOS", "brew install ffmpeg"],
                             ["Debian/Ubuntu", "sudo apt install ffmpeg"], ["Fedora", "sudo dnf install ffmpeg"]],
                            titre="INSTALLER FFMPEG", place=min(place, 72), plein=True)))


def demander(rapide: bool) -> Optional[str]:
    try:
        return input("\n  " + sty("[>>]", "info") + " " + sty("Vidéo ou dossier", "gras")
                     + sty(f" ({'rapide' if rapide else 'complet'}, q = quitter, ? = aide)", "dim") + " : ")
    except EOFError:
        return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    opts = lire_arguments(sys.argv[1:] if argv is None else argv)
    init_console(False if opts.sans_couleur else None)
    if opts.aide:
        print(AIDE)
        return 0
    place = largeur_ecran()
    bandeau(place, opts.rapide)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        ffmpeg_manquant(place)
        attendre_entree()
        return 2
    rapide = opts.rapide
    attente: List[Path] = []
    resultats: List[Resultat] = []

    def ajouter(brut: str, demander_confirmation: bool) -> None:
        p = Path(nettoyer_chemin(brut)).expanduser()
        if p.is_file():
            attente.append(p.resolve())
        elif p.is_dir():
            videos = videos_du_dossier(p)
            if not videos:
                dire("err", sty(f"Aucune vidéo dans ce dossier : {propre(str(p))}", "err"))
                return
            dire("info", f"{len(videos)} vidéo(s) trouvée(s) dans {propre(p.name or str(p))}")
            if demander_confirmation:
                try:
                    ok = input("  " + sty("[>>]", "info") + " Les analyser toutes ? [O/n] : ").strip().lower()
                except EOFError:
                    ok = "n"
                if ok not in ("", "o", "oui", "y", "yes"):
                    return
            attente.extend(v.resolve() for v in videos)
        else:
            dire("err", sty(f"Introuvable, vérifie le chemin : {propre(str(p))}", "err"))

    for a in opts.chemins:                      # vidéos ou dossiers glissés sur le script
        ajouter(a, demander_confirmation=False)
    try:
        while True:
            if attente:
                chemin = attente.pop(0)
            else:
                reponse = demander(rapide)
                if reponse is None:
                    break
                commande = nettoyer_chemin(reponse).lower()
                if commande in ("q", "quit", "exit", "quitter", ":q"):
                    break
                if not commande:
                    continue
                if commande in ("?", "h", "aide", "help"):
                    print("\n".join(aide_commandes(place)))
                    continue
                if commande in ("r", "recap", "récap"):
                    print("\n".join(tableau_session(resultats, largeur_ecran())))
                    continue
                if commande == "m":
                    rapide = not rapide
                    dire("ok", f"Mode {'rapide (sans mesures)' if rapide else 'complet (avec mesures)'}")
                    continue
                ajouter(reponse, demander_confirmation=True)
                continue
            if not chemin.is_file():
                dire("err", sty(f"Ce n'est plus un fichier : {propre(str(chemin))}", "err"))
                continue
            try:
                resultats.append(traiter(chemin, rapide))
            except OSError as e:            # fichier disparu, disque débranché... : la session continue
                dire("err", sty(f"Lecture impossible : {propre(str(e.strerror or e))}", "err"))
                resultats.append(Resultat(chemin, False, message=str(e)))
    finally:
        if len(resultats) >= 2:
            print()
            print("\n".join(tableau_session(resultats, largeur_ecran())))
    print()
    dire("info", sty("Au revoir.", "dim"))
    print()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n\n  " + sty("[INFO] Au revoir.", "dim") + "\n")
        sys.exit(130)
