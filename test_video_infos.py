"""Tests de video_infos_optimise.py (pytest).

Lancer :  python -m pytest -q test_video_infos.py
Les tests d'intégration génèrent de petites vidéos avec ffmpeg (ignorés si ffmpeg est absent).
La parité est vérifiée contre le script d'origine (nb2/original.py ou $VIDEO_INFOS_ORIGINAL).
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, List

import pytest

Json = Dict[str, Any]

ICI = Path(__file__).resolve().parent
SCRIPT = ICI / "video_infos_optimise.py"
ORIGINAL = Path(os.environ.get("VIDEO_INFOS_ORIGINAL", ICI / "nb2" / "original.py"))
ECHANTILLON = ICI / "nb2" / "echantillon_tableaux.txt"
FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
besoin_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg/ffprobe absents")


def charger(nom: str, chemin: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(nom, chemin)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


vi = charger("video_infos_optimise", SCRIPT)


@pytest.fixture(scope="session")
def orig() -> ModuleType:
    if not ORIGINAL.exists():
        pytest.skip("script d'origine absent")
    return charger("video_infos_original", ORIGINAL)


@pytest.fixture(autouse=True)
def isoler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Jamais de rapport écrit à côté du script pendant les tests ; console sans couleurs ni TTY."""
    dossier = tmp_path / "rapports"
    monkeypatch.setattr(vi, "DOSSIER_RAPPORTS", dossier)
    monkeypatch.setattr(vi, "CONSOLE", vi.EtatConsole())
    monkeypatch.setenv("COLUMNS", "100")
    return dossier


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def blocs_tableaux(texte: str) -> List[List[str]]:
    """Découpe une sortie en tableaux (suites de lignes commençant par + ou |)."""
    blocs: List[List[str]] = []
    courant: List[str] = []
    for ligne in ANSI.sub("", texte).splitlines():
        if ligne.startswith(("+", "|")):
            courant.append(ligne)
        elif courant:
            blocs.append(courant)
            courant = []
    if courant:
        blocs.append(courant)
    return blocs


def verifier_tableau(lignes: List[str]) -> None:
    """Toutes les lignes ont la même largeur affichée, les bords sont en ASCII pur."""
    lignes = [ANSI.sub("", ligne) for ligne in lignes]
    largeurs = {vi.largeur(ligne) for ligne in lignes}
    assert len(largeurs) == 1, f"largeurs différentes {largeurs}:\n" + "\n".join(lignes)
    for ligne in lignes:
        assert ligne[0] in "+|" and ligne[-1] in "+|", ligne
        if ligne.startswith("+"):
            assert set(ligne) <= set("+-="), ligne       # filets 100 % ASCII
        assert not re.search("[\u2500-\u257f\u2580-\u259f]", ligne), "caractère de cadre Unicode"


# ====================================================================
# TABLEAUX ASCII
# ====================================================================

COLS = [vi.Colonne("Nom"), vi.Colonne("Valeur", ">"), vi.Colonne("Commentaire", souple=True)]


@pytest.mark.parametrize("place", [40, 60, 80, 100, 140])
def test_tableau_aligne_toutes_largeurs(place: int) -> None:
    lignes = [["film.mkv", "4,74 Mo", "un commentaire assez long pour devoir revenir à la ligne " * 3],
              ["日本語のタイトル.mkv", "12", "emoji 🎬 et accents combinés e\u0301te\u0301"],
              ["x" * 80, "1 234 567", ""]]
    rendu = vi.tableau(COLS, lignes, titre="TITRE", note="note", place=place, plein=True, style=vi.sans_style)
    verifier_tableau(rendu)
    assert vi.largeur(rendu[0]) == place


def test_tableau_nombres_alignes_a_droite_et_texte_a_gauche() -> None:
    rendu = vi.tableau(COLS, [["a", "1", "x"], ["bb", "12 345", "y"]], place=60, style=vi.sans_style)
    corps = [ligne for ligne in rendu if ligne.startswith("| a") or ligne.startswith("| bb")]
    cellules = [ligne.split("|")[2] for ligne in corps]
    assert cellules[0].rstrip().endswith("1") and cellules[0].startswith(" " * 5)
    assert cellules[1].strip() == "12 345"
    assert corps[0].startswith("| a ") and corps[1].startswith("| bb ")


def test_tableau_troncature_ascii() -> None:
    cols = [vi.Colonne("Nom", maxi=10), vi.Colonne("Autre")]
    rendu = vi.tableau(cols, [["un nom vraiment trop long", "ok"]], place=40, style=vi.sans_style)
    verifier_tableau(rendu)
    assert any("| un nom...  |" in ligne for ligne in rendu)
    assert "…" not in "".join(rendu)


def test_tableau_retour_a_la_ligne_colonne_souple() -> None:
    rendu = vi.tableau(COLS, [["a", "1", "mot " * 40]], place=50, style=vi.sans_style)
    verifier_tableau(rendu)
    assert len(rendu) > 8                       # la ligne s'étale sur plusieurs rangées
    assert "".join(rendu).count("mot") == 40    # rien n'est perdu


def test_tableau_vide() -> None:
    rendu = vi.tableau(COLS, [], titre="VIDE", place=50, style=vi.sans_style, vide="rien à afficher")
    verifier_tableau(rendu)
    assert any("rien à afficher" in ligne for ligne in rendu)


def test_tableau_pied_total_et_titre_trop_long() -> None:
    rendu = vi.tableau(COLS, [["a", "1", "b"]], titre="T" * 200, note="n" * 50, place=45,
                       pied=["TOTAL", "1", ""], style=vi.sans_style)
    verifier_tableau(rendu)
    assert sum(set(ligne) <= set("+=") for ligne in rendu) == 2   # sous les entêtes et avant le total
    assert any(ligne.startswith("| TOTAL") for ligne in rendu)


def test_tableau_largeur_minuscule_ne_plante_pas() -> None:
    rendu = vi.tableau(COLS, [["abc", "123", "def"]], place=5, style=vi.sans_style)
    verifier_tableau(rendu)


def test_tableau_avec_couleurs_reste_aligne(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vi, "CONSOLE", vi.EtatConsole(couleurs=True))
    rendu = vi.tableau(COLS, [["a", "1", ("[OK]", "ok")]], titre="T", place=50)
    assert "\x1b[" in "".join(rendu)
    verifier_tableau(rendu)


def test_tableau_neutralise_les_sequences_de_controle() -> None:
    rendu = vi.tableau(COLS, [["\x1b[2J\x1b]0;pirate\x07nom", "1", "a\u202eb"]], place=60, style=vi.sans_style)
    texte = "".join(rendu)
    assert "\x1b" not in texte and "\x07" not in texte and "\u202e" not in texte
    verifier_tableau(rendu)


def test_cadre_et_champs() -> None:
    verifier_tableau(vi.cadre([("TITRE", "titre"), ("sous-titre " * 20, "dim")], 50, vi.sans_style))
    verifier_tableau(vi.tableau_champs("SECTION", [("Champ très très long qui dépasse", "v" * 300)], 70,
                                       vi.sans_style))


def test_largeur_affichee() -> None:
    assert vi.largeur("abc") == 3
    assert vi.largeur("日本") == 4
    assert vi.largeur("e\u0301") == 1           # accent combiné (noms macOS en NFD)
    assert vi.largeur("🎬") == 2


def test_couper_et_tronquer() -> None:
    assert vi.couper("un deux trois", 7) == ["un deux", "trois"]
    assert vi.couper("abcdefghij", 4) == ["abcd", "efgh", "ij"]
    assert vi.couper("日本語日本語", 3) == ["日", "本", "語", "日", "本", "語"]
    assert vi.couper("", 5) == [""]
    assert vi.tronquer("abcdefghij", 6) == "abc..."
    assert vi.tronquer("abc", 6) == "abc"
    assert vi.tronquer("abcdef", 2) == ".."
    for n in range(1, 12):
        assert all(vi.largeur(b) <= max(n, 2) for b in vi.couper("日本語 mélangé abcdefghijkl", n))


def test_progression_ascii() -> None:
    ligne = ANSI.sub("", vi.Progression("Mesures").ligne(0.5, 100))
    assert ligne.isascii()
    assert re.search(r"\[#+-+\]\s+50,0 %", ligne)
    assert not re.search("[\u2580-\u259f\u2800-\u28ff]", ligne)   # ni blocs ni braille


def test_badges_ascii() -> None:
    assert all(b.isascii() for b in vi.BADGES.values())
    assert set(vi.BADGES.values()) >= {"[OK]", "[!]", "[ERR]", "[INFO]", "[>>]"}


# ====================================================================
# CONSOLE
# ====================================================================

class FauxTTY(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize(("env", "attendu"), [
    ({}, True), ({"NO_COLOR": "1"}, False), ({"TERM": "dumb"}, False),
    ({"NO_COLOR": "1", "FORCE_COLOR": "1"}, False), ({"NO_COLOR": ""}, True), ({"FORCE_COLOR": "0"}, False)])
def test_couleurs_voulues_tty(env: Dict[str, str], attendu: bool) -> None:
    assert vi.couleurs_voulues(FauxTTY(), env) is attendu


def test_couleurs_desactivees_hors_terminal() -> None:
    assert vi.couleurs_voulues(io.StringIO(), {}) is False
    assert vi.couleurs_voulues(io.StringIO(), {"FORCE_COLOR": "1"}) is True


def test_propre() -> None:
    assert vi.propre("normal") == "normal"
    assert vi.propre("a\x1b[31mb\tc\nd") == "a[31mb c d"
    assert vi.propre("\u2066x\u2069\u202ey") == "xy"


# ====================================================================
# MISE EN FORME
# ====================================================================

def test_formats_nombres() -> None:
    assert vi.virgule(23.976, 3) == "23,976"
    assert vi.virgule(25.0, 3) == "25"
    assert vi.virgule(-0.001, 1) == "0,0"
    assert vi.milliers(4966804) == "4 966 804"
    assert vi.duree_texte(3725) == "1:02:05"
    assert vi.duree_texte(-0.6) == "-0:00:01"      # l'original affichait -1:59:59
    assert vi.duree_texte(-1) == "-0:00:01"
    assert vi.taille_texte(812) == "812 o"
    assert vi.taille_texte(4966804) == "4,74 Mo"
    assert vi.taille_texte(150416604) == "143 Mo"
    assert vi.taille_texte(25 * 1024 ** 3) == "25 Go"
    assert vi.taille_texte(3 * 1024 ** 5) == "3072 To"
    assert vi.debit_texte(6_600_000) == "6,6 Mb/s"
    assert vi.debit_texte(69_000) == "69 kb/s"
    assert vi.secondes_texte(0.001) == "< 0,01 s"
    assert vi.secondes_texte(75) == "0:01:15"


@pytest.mark.parametrize(("valeur", "attendu"), [
    ("24000/1001", 23.976023976023978), ("12.5", 12.5), ("N/A", 0.0), ("0/0", 0.0), (None, 0.0), (7, 7.0), ("", 0.0)])
def test_nombre(valeur: Any, attendu: float) -> None:
    assert vi.nombre(valeur) == pytest.approx(attendu)


def test_proportions() -> None:
    assert vi.proportions({"display_aspect_ratio": "16:9"}, 1920, 1080) == "16:9"
    assert vi.proportions({"display_aspect_ratio": "37:20"}, 1998, 1080) == "1,85:1 (37:20)"
    assert vi.proportions({"display_aspect_ratio": "0:1"}, 1920, 800) == "2,4:1"   # sans « (0:1) » parasite
    assert vi.proportions({}, 0, 0) == ""
    assert vi.proportions({"display_aspect_ratio": "a:b"}, 10, 5) == ""        # l'original plantait


def test_proportions_parite(orig: ModuleType) -> None:
    for s, w, h in [({"display_aspect_ratio": "71:40"}, 1, 1), ({}, 1280, 536), ({"display_aspect_ratio": "4:3"}, 1, 1)]:
        assert vi.proportions(s, w, h) == orig.proportions(s, w, h)


def test_bits_couleur() -> None:
    assert vi.bits_couleur({"pix_fmt": "yuv420p10le"}) == "10"
    assert vi.bits_couleur({"pix_fmt": "p010le"}) == "10"          # l'original disait 8
    assert vi.bits_couleur({"pix_fmt": "gray12le"}) == "12"
    assert vi.bits_couleur({"pix_fmt": "yuv420p"}) == "8"
    assert vi.bits_couleur({"pix_fmt": "yuv420p", "bits_per_raw_sample": "10"}) == "10"


def test_mode_encodage_et_niveau(orig: ModuleType) -> None:
    for r in ("cabac=1 ref=3 rc=crf crf=23.0 qcomp=0.60", "rc=abr bitrate=2500 ratetol=1.0", "", "crf=18"):
        assert vi.mode_encodage(r) == orig.mode_encodage(r)
    for s in ({"codec_name": "h264", "level": 41}, {"codec_name": "hevc", "level": 120}, {"codec_name": "vp9"}):
        assert vi.niveau(s) == orig.niveau(s)


def test_langue_et_classe() -> None:
    assert vi.langue("fre") == "français"
    assert vi.langue("und") == "non indiquée"
    assert vi.langue("nld") == "néerlandais"
    assert vi.langue("xyz") == "xyz"
    assert [vi.classe_definition(w, h) for w, h in ((3840, 2160), (1920, 1080), (1920, 1040), (1280, 720),
                                                     (640, 360), (0, 0))] == \
        ["4K UHD", "Full HD", "Full HD", "HD", "SD", ""]


# ====================================================================
# LECTURE : paquets, volume, sonde
# ====================================================================

LIGNES_PAQUETS = [b"0|0.000000|5000|K__\n", b"1|0.000000|300|K__\n", b"0|0.040000|1200|___\n",
                  b"0|N/A|100|___\n", b"garbage\n", b"2|1.5|abc|K_\n", b"0|1.080000|4000|K__\n",
                  b"0|0.080000|900|___\n"]


def test_lire_flux_paquets() -> None:
    res = vi.Paquets(piste=0)
    vi.lire_flux_paquets(LIGNES_PAQUETS, res)
    assert res.nombre == {0: 5, 1: 1, 2: 1}
    assert res.octets == {0: 11200, 1: 300, 2: 0}
    assert sorted(res.instants) == [0.0, 0.04, 0.08, 1.08]
    assert res.cles == [0.0, 1.08]
    assert res.par_seconde == {0: 7100, 1: 4000}
    assert res.position == 0.08


def test_lire_flux_paquets_parite(orig: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    import random
    alea = random.Random(1)
    lignes = [f"{alea.choice([0, 0, 1, 2])}|{i * 0.04:.6f}|{alea.randint(10, 9000)}|{'K__' if i % 50 == 0 else '___'}\n"
              .encode() for i in range(20000)]
    monkeypatch.setattr(orig, "suivre", lambda cmd, recevoir: [recevoir(ligne.decode().strip()) for ligne in lignes])
    monkeypatch.setattr(orig, "progression", lambda *a: None)
    attendu = orig.lire_paquets(Path("x"), 800.0)
    res = vi.Paquets(piste=0)
    vi.lire_flux_paquets(lignes, res)
    assert res.nombre == attendu.nombre and res.octets == attendu.octets
    assert res.instants == attendu.instants[0] and res.cles == attendu.cles[0]
    assert res.par_seconde == attendu.par_seconde[0]
    s = {"index": 0}
    nouv, anc = vi.section_mesures(s, res, 800.0), orig.section_mesures(s, attendu, 800.0)
    poids = ("Poids de l'image", "Poids du reste")    # seul l'arrondi des tailles change (43 Mo -> 42,5 Mo)
    assert [x for x in nouv[1] if x[0] not in poids] == [x for x in anc[1] if x[0] not in poids]


def test_lire_flux_paquets_plus_rapide_que_original(orig: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    lignes = [f"{i % 3}|{i * 0.01:.6f}|{1000 + i % 500}|{'K__' if i % 250 == 0 else '___'}\n".encode()
              for i in range(150000)]
    monkeypatch.setattr(orig, "suivre", lambda cmd, recevoir: [recevoir(ligne.decode().strip()) for ligne in lignes])
    monkeypatch.setattr(orig, "progression", lambda *a: None)
    t = time.perf_counter()
    orig.lire_paquets(Path("x"), 1500.0)
    t_orig = time.perf_counter() - t
    t = time.perf_counter()
    vi.lire_flux_paquets(lignes, vi.Paquets(piste=0))
    t_new = time.perf_counter() - t
    assert t_new < t_orig


def test_commande_volume_une_seule_passe() -> None:
    cmd = vi.commande_volume(Path("/v/film.mkv"), [0, 1, 2])
    assert cmd.count("-i") == 1
    graphe = cmd[cmd.index("-filter_complex") + 1]
    assert graphe == "[0:a:0]volumedetect@p0[o0];[0:a:1]volumedetect@p1[o1];[0:a:2]volumedetect@p2[o2]"
    assert cmd.count("null") == 3


def test_lire_volumes() -> None:
    trouves: Dict[int, Dict[str, str]] = {}
    vi.lire_volumes([b"[volumedetect@p1 @ 0x55] mean_volume: -21.1 dB\n", b"[volumedetect@p1 @ 0x55] max_volume: -0.0 dB\n",
                     b"[volumedetect@p0 @ 0x7f] mean_volume: -30.5 dB\n", b"bruit\n"], trouves)
    assert trouves == {1: {"mean": "-21,1 dB", "max": "-0,0 dB"}, 0: {"mean": "-30,5 dB"}}


def test_sonder_delai_depasse(monkeypatch: pytest.MonkeyPatch) -> None:
    def lent(*a: Any, **k: Any) -> Any:
        raise subprocess.TimeoutExpired("ffprobe", 1)
    monkeypatch.setattr(vi.subprocess, "run", lent)
    data, erreur = vi.sonder(Path("x"), delai=1)
    assert data == {} and "n'a pas répondu" in erreur


def test_sonder_ffprobe_absent_et_json_invalide(monkeypatch: pytest.MonkeyPatch) -> None:
    def absent(*a: Any, **k: Any) -> Any:
        raise FileNotFoundError(2, "No such file")
    monkeypatch.setattr(vi.subprocess, "run", absent)
    assert vi.sonder(Path("x"))[1].startswith("ffprobe ne peut pas être lancé")
    monkeypatch.setattr(vi.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, b"{pas du json", b""))
    assert vi.sonder(Path("x")) == ({}, "aucune piste trouvée")
    monkeypatch.setattr(vi.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"[1, 2]", b""))
    assert vi.sonder(Path("x")) == ({}, "aucune piste trouvée")


def test_reglages_encodage(tmp_path: Path) -> None:
    f = tmp_path / "x.bin"
    f.write_bytes(b"\x00" * 100 + b"x264 - core 164 r3108 - H.264/MPEG-4 AVC codec - options: cabac=1 rc=crf crf=20.0\x00")
    assert vi.reglages_encodage(f) == ("x264 version 164", "cabac=1 rc=crf crf=20.0")
    f.write_bytes(b"\x00" * 1000)
    assert vi.reglages_encodage(f) == ("", "")
    assert vi.reglages_encodage(tmp_path / "absent") == ("", "")


# ====================================================================
# SECTIONS ET PARITÉ AVEC L'ORIGINAL
# ====================================================================

def normaliser(texte: str) -> str:
    return texte.replace("×", "x").replace(" — ", " - ").replace(" · ", " ; ").replace("…", "...")


DIFFERENCES_VOULUES = {"Taille", "Créé sur ce disque le", "Poids de l'image", "Poids du reste", "Définition",
                       "Codec", "Format", "Auteur", "Origine", "Origine relevée par", "Page d'origine",
                       "Provenance", "Téléchargé depuis"}


def comparer_sections(nouvelles: List[Any], anciennes: List[Any]) -> None:
    anciennes = [s for s in anciennes if not s[0].startswith("CHAPITRES")]   # tableau dédié désormais
    assert [t for t, _ in nouvelles] == [t for t, _ in anciennes]
    for (titre, a), (_, b) in zip(nouvelles, anciennes):
        da, db = dict(a), {vi.propre(c): vi.propre(normaliser(v)) for c, v in b}   # étiquettes piégées neutralisées
        for champ in set(da) | set(db):
            if champ in DIFFERENCES_VOULUES:
                continue
            assert da.get(champ) == db.get(champ), (titre, champ)


@pytest.fixture(scope="session")
def videos(tmp_path_factory: pytest.TempPathFactory) -> Dict[str, Path]:
    if not FFMPEG:
        pytest.skip("ffmpeg absent")
    d = tmp_path_factory.mktemp("videos")
    (d / "meta.txt").write_text(";FFMETADATA1\ntitle=Mon film\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1500\n"
                                "title=Ouverture\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=1500\nEND=3000\n"
                                "title=Générique de fin très long pour tester le retour à la ligne\n", encoding="utf-8")
    (d / "s.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nBonjour\n", encoding="utf-8")
    run = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)   # noqa: E731
    run("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24000/1001", "-f", "lavfi", "-i", "sine=frequency=440",
        "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000", "-i", str(d / "s.srt"), "-i", str(d / "meta.txt"),
        "-t", "3", "-map", "0", "-map", "1", "-map", "2", "-map", "3", "-map_metadata", "4", "-map_chapters", "4",
        "-c:v", "libx264", "-preset", "ultrafast", "-g", "24", "-c:a", "aac", "-c:s", "srt",
        "-metadata:s:a:0", "language=fre", "-metadata:s:a:1", "language=eng",
        "-metadata", "comment=\x1b[2J\x1b[31mPIRATE\x07", str(d / "film.mkv"))
    run("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25", "-f", "lavfi", "-i", "sine", "-t", "2",
        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(d / "simple.mp4"))
    run("-f", "lavfi", "-i", "sine", "-t", "2", "-c:a", "libmp3lame", str(d / "son.mp3"))
    (d / "casse.mp4").write_bytes(os.urandom(4096))
    autre = d / "autre"
    autre.mkdir()
    shutil.copy(d / "simple.mp4", autre / "film.mkv")        # même nom, autre dossier
    return {p.stem if p.parent == d else "autre": p for p in [d / "film.mkv", d / "simple.mp4", d / "son.mp3",
                                                               d / "casse.mp4", autre / "film.mkv"]}


@besoin_ffmpeg
def test_mesures_identiques_a_l_original(orig: ModuleType, videos: Dict[str, Path],
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    chemin = videos["film"]
    data, _ = vi.sonder(chemin)
    duree = vi.nombre(data["format"]["duration"])
    mesures = vi.mesurer(chemin, data, duree)
    assert not mesures.avertissements and mesures.paquets
    monkeypatch.setattr(orig, "progression", lambda *a: None)
    attendu_paquets = orig.lire_paquets(chemin, duree)
    assert mesures.paquets.nombre == attendu_paquets.nombre and mesures.paquets.octets == attendu_paquets.octets
    for rang, s in enumerate(x for x in data["streams"] if x["codec_type"] == "audio"):
        assert mesures.volumes[s["index"]] == orig.mesurer_volume(chemin, rang, duree)


@besoin_ffmpeg
def test_sections_paritaires_avec_original(orig: ModuleType, videos: Dict[str, Path],
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(orig, "progression", lambda *a: None)
    for nom in ("film", "simple", "son"):
        chemin = videos[nom]
        data, _ = vi.sonder(chemin)
        mesures = vi.mesurer(chemin, data, vi.nombre(data["format"]["duration"]))
        comparer_sections(vi.construire(chemin, data, mesures), orig.construire(chemin, data))
        ancien, nouveau = orig.resume(data).split(" · "), vi.resume(data).split(" | ")
        assert [ancien[0], ancien[1], ancien[3:]] == [nouveau[0], nouveau[1], nouveau[3:]]   # [2] = taille arrondie


def test_section_video_robuste() -> None:
    s = {"index": 0, "codec_type": "video", "width": 720, "height": 576, "sample_aspect_ratio": "16:0",
         "display_aspect_ratio": "x:y", "pix_fmt": "yuv420p", "side_data_list": [{"rotation": -90}]}
    titre, lignes = vi.section_video(s, "VIDÉO", ("", ""), None, 0)
    d = dict(lignes)
    assert d["Rotation"] == "-90°" and d["Orientation"] == "verticale"
    assert d["Affichée en"] == ""                     # 16:0 : l'original levait ZeroDivisionError


def test_construire_lit_les_reglages_une_seule_fois(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    appels: List[Path] = []

    def compter(chemin: Path) -> Any:
        appels.append(chemin)
        return ("x264 version 1", "crf=20")
    monkeypatch.setattr(vi, "reglages_encodage", compter)
    f = tmp_path / "v.mkv"
    f.write_bytes(b"0")
    data = {"format": {"duration": "10"}, "streams": [
        {"index": i, "codec_type": "video", "width": 10, "height": 10} for i in range(3)]}
    sections = vi.construire(f, data, vi.Mesures())
    assert len(appels) == 1 and sum(t.startswith("VIDÉO") for t, _ in sections) == 3


def test_section_fichier_sans_fausse_date_de_creation(tmp_path: Path) -> None:
    f = tmp_path / "a.mkv"
    f.write_bytes(b"x" * 2048)
    d = dict(vi.section_fichier(f)[1])
    assert d["Taille"] == "2 Ko (2 048 octets)"
    if os.name != "nt" and not hasattr(os.stat(f), "st_birthtime"):
        assert d["Créé sur ce disque le"] == ""


def test_origine_zone_identifier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "v.mp4"
    f.write_bytes(b"0")
    Path(f"{f}:Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\nHostUrl=https://exemple.fr/v.mp4\n")
    d = dict(vi.section_fichier(f)[1])
    assert d["Provenance"] == "Internet" and d["Origine"] == "https://exemple.fr/v.mp4"
    assert d["Origine relevée par"] == "Windows (Zone.Identifier)"


# ====================================================================
# MESURES : repli, interruption
# ====================================================================

@besoin_ffmpeg
def test_mesurer_repli_piste_par_piste(videos: Dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    reel = vi.commande_volume

    def commande(chemin: Path, rangs: Any) -> List[str]:
        rangs = list(rangs)
        return ["ffmpeg", "-option-inconnue"] if len(rangs) > 1 else reel(chemin, rangs)
    monkeypatch.setattr(vi, "commande_volume", commande)
    data, _ = vi.sonder(videos["film"])
    m = vi.mesurer(videos["film"], data, 3.0)
    assert len(m.volumes) == 2 and all(v[0].endswith("dB") for v in m.volumes.values())


@besoin_ffmpeg
def test_mesurer_interrompu_par_ctrl_c(videos: Dict[str, Path]) -> None:
    class Interrompre:
        def maj(self, part: float) -> None:
            raise KeyboardInterrupt

        def fin(self) -> None:
            pass
    data, _ = vi.sonder(videos["film"])
    m = vi.mesurer(videos["film"], data, 3.0, Interrompre())  # type: ignore[arg-type]
    assert m.interrompues and m.paquets is None and m.volumes == {}


# ====================================================================
# RAPPORT
# ====================================================================

@besoin_ffmpeg
def test_rapport_ascii_et_noms_en_collision(videos: Dict[str, Path], isoler: Path, capsys: Any) -> None:
    r1 = vi.traiter(videos["film"])
    r2 = vi.traiter(videos["autre"])          # même nom de fichier, autre dossier
    r3 = vi.traiter(videos["film"])          # même vidéo : même rapport, mis à jour
    assert r1.ok and r2.ok and r3.ok
    noms = sorted(p.name for p in isoler.iterdir())
    assert noms == ["film.mkv (2).txt", "film.mkv.txt"]        # l'original écrasait le premier rapport
    texte = (isoler / "film.mkv.txt").read_text(encoding="utf-8-sig")
    assert texte.startswith(f"INFOS VIDÉO - {videos['film']}")
    assert "\x1b" not in texte and "DONNÉES BRUTES" in texte and "Réglages complets" in texte
    for bloc in blocs_tableaux(texte.split("DONNÉES BRUTES")[0]):
        verifier_tableau(bloc)
        assert vi.largeur(bloc[0]) == vi.LARGEUR_RAPPORT


def test_rapport_impossible(tmp_path: Path) -> None:
    bloque = tmp_path / "fichier"
    bloque.write_text("x")
    data = {"format": {}, "streams": [{"index": 0, "codec_type": "audio"}]}
    chemin, erreur = vi.ecrire_rapport(Path("/v/a.mkv"), data, [], vi.Mesures(), [], dossier=bloque / "sous")
    assert chemin is None and erreur


# ====================================================================
# ÉCRAN : rendu complet et échantillon
# ====================================================================

@besoin_ffmpeg
def test_rendu_ecran_complet_aligne(videos: Dict[str, Path], capsys: Any) -> None:
    resultats = [vi.traiter(videos[n]) for n in ("film", "casse", "son")]
    print()
    print("\n".join(vi.tableau_session(resultats, vi.largeur_ecran())))
    sortie = capsys.readouterr().out
    assert "\x1b" not in sortie                                  # pas de TTY : pas de codes ANSI
    assert "PIRATE" in sortie and "\x07" not in sortie           # étiquette piégée neutralisée
    blocs = blocs_tableaux(sortie)
    assert len(blocs) >= 12
    for bloc in blocs:
        verifier_tableau(bloc)
    for titre in ("SYNTHÈSE", "PISTES (4)", "CHAPITRES (2)", "BILAN DE L'ANALYSE", "RÉCAPITULATIF DE LA SESSION",
                  "ERREUR"):
        assert titre in sortie
    assert [r.ok for r in resultats] == [True, False, True]
    assert "TOTAL : 3 fichier(s), 2 OK, 1 en erreur" in sortie
    if ECHANTILLON.parent.is_dir():
        ECHANTILLON.write_text(sortie, encoding="utf-8")


@besoin_ffmpeg
def test_mode_rapide(videos: Dict[str, Path], capsys: Any) -> None:
    r = vi.traiter(videos["film"], rapide=True)
    sortie = capsys.readouterr().out
    assert r.ok and "[--]" in sortie and "ignorées (mode rapide)" in sortie and "MESURES" not in sortie


@pytest.mark.parametrize("colonnes", ["44", "50", "80", "200"])
@besoin_ffmpeg
def test_rendu_s_adapte_au_terminal(videos: Dict[str, Path], capsys: Any, monkeypatch: pytest.MonkeyPatch,
                                    colonnes: str) -> None:
    monkeypatch.setenv("COLUMNS", colonnes)
    vi.traiter(videos["film"], rapide=True)
    sortie = capsys.readouterr().out
    if int(colonnes) <= 50:            # trop étroit pour 7-8 colonnes : synthèse et pistes passent en fiches
        assert "| Définition" in sortie and "| Type" in sortie
    for bloc in blocs_tableaux(sortie):
        verifier_tableau(bloc)
        assert vi.largeur(bloc[0]) == max(40, min(int(colonnes) - 4, vi.LARGEUR_ECRAN_MAX))


def test_tableau_session_vide() -> None:
    rendu = vi.tableau_session([], 80, vi.sans_style)
    verifier_tableau(rendu)
    assert any("aucune vidéo analysée" in ligne for ligne in rendu)


# ====================================================================
# PROGRAMME : arguments, chemins, boucle principale
# ====================================================================

@pytest.mark.parametrize(("brut", "attendu"), [
    ('  "C:\\Vidéos\\film.mkv"  ', "C:\\Vidéos\\film.mkv"), ("& 'C:\\a b\\c.mp4'", "C:\\a b\\c.mp4"),
    ("'/home/x/film.mkv'", "/home/x/film.mkv"), ("file:///home/x/Mon%20film.mkv", "/home/x/Mon film.mkv"),
    ("file:///C:/V/f.mkv", "C:/V/f.mkv"), ("file://serveur/partage/f.mkv", "//serveur/partage/f.mkv")])
def test_nettoyer_chemin(brut: str, attendu: str) -> None:
    assert vi.nettoyer_chemin(brut) == attendu


@pytest.mark.skipif(os.name == "nt", reason="échappement du Terminal macOS/Linux")
def test_nettoyer_chemin_espaces_echappes(tmp_path: Path) -> None:
    f = tmp_path / "Mon film (2).mkv"
    f.write_bytes(b"0")
    brut = str(f).replace(" ", "\\ ").replace("(", "\\(").replace(")", "\\)")
    assert vi.nettoyer_chemin(brut + " ") == str(f)


def test_nettoyer_chemin_parite(orig: ModuleType) -> None:
    for brut in ('"a b.mkv"', "& 'C:\\x.mp4'", "  plain  "):
        assert vi.nettoyer_chemin(brut) == orig.nettoyer_chemin(brut)


def test_lire_arguments() -> None:
    o = vi.lire_arguments(["--rapide", "--SANS-COULEUR", "a.mkv", "--", "--rapide"])
    assert o.rapide and o.sans_couleur and o.chemins == ["a.mkv", "--rapide"] and not o.aide
    assert vi.lire_arguments(["/?"]).aide


def test_videos_du_dossier(tmp_path: Path) -> None:
    for nom in ("b.MKV", "a.mp4", "notes.txt", "c.avi"):
        (tmp_path / nom).write_bytes(b"0")
    (tmp_path / "dossier.mp4").mkdir()
    assert [p.name for p in vi.videos_du_dossier(tmp_path)] == ["a.mp4", "b.MKV", "c.avi"]
    assert vi.videos_du_dossier(tmp_path / "absent") == []


def test_ffmpeg_absent(monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    monkeypatch.setattr(vi.shutil, "which", lambda nom: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert vi.main([]) == 2
    sortie = capsys.readouterr().out
    assert "winget install Gyan.FFmpeg" in sortie and "brew install ffmpeg" in sortie
    for bloc in blocs_tableaux(sortie):
        verifier_tableau(bloc)


def test_aide(capsys: Any) -> None:
    assert vi.main(["--help"]) == 0
    assert "--rapide" in capsys.readouterr().out


def lancer(*args: str, entree: str = "q\n", **env: str) -> subprocess.CompletedProcess:  # type: ignore[type-arg]
    environnement = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TERM")}
    environnement.update({"COLUMNS": "100", **env})
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=entree, capture_output=True, text=True,
                          encoding="utf-8", timeout=120, env=environnement, check=False)


@besoin_ffmpeg
def test_bout_en_bout_dossier_et_commandes(videos: Dict[str, Path], tmp_path: Path) -> None:
    dossier = videos["film"].parent
    # pas de rapport à côté du script : on lance une copie du script depuis un dossier temporaire
    copie = tmp_path / "video_infos_optimise.py"
    shutil.copy(SCRIPT, copie)
    entree = "?\nm\n" + str(videos["simple"]) + "\nr\nintrouvable.mkv\nq\n"
    p = subprocess.run([sys.executable, str(copie), "--sans-couleur", str(dossier)], input=entree,
                       capture_output=True, text=True, encoding="utf-8", timeout=180, check=False,
                       env={**{k: v for k, v in os.environ.items() if k != "FORCE_COLOR"}, "COLUMNS": "100"})
    assert p.returncode == 0, p.stderr
    out = p.stdout
    assert "\x1b[3" not in out and "\x1b[1" not in out
    assert "3 vidéo(s) trouvée(s)" in out and "COMMANDES" in out and "Mode rapide" in out
    assert "Introuvable, vérifie le chemin" in out and out.count("RÉCAPITULATIF DE LA SESSION") == 2
    assert "TOTAL : 4 fichier(s), 3 OK, 1 en erreur" in out
    for bloc in blocs_tableaux(out):
        verifier_tableau(bloc)
    assert sorted(p.name for p in (tmp_path / "infos video").iterdir()) == \
        ["film.mkv.txt", "simple.mp4.txt"]


@besoin_ffmpeg
def test_bout_en_bout_eof_sans_clavier(videos: Dict[str, Path]) -> None:
    p = lancer("--rapide", str(videos["son"]), entree="")
    assert p.returncode == 0 and "Au revoir" in p.stdout and "Traceback" not in p.stderr


@besoin_ffmpeg
def test_bout_en_bout_couleurs_forcees(videos: Dict[str, Path]) -> None:
    p = lancer("--rapide", str(videos["son"]), FORCE_COLOR="1")
    assert "\x1b[" in p.stdout
    for bloc in blocs_tableaux(p.stdout):
        verifier_tableau(bloc)
    p = lancer("--rapide", str(videos["son"]), FORCE_COLOR="1", NO_COLOR="1")
    assert "\x1b[" not in p.stdout


def test_le_script_ne_fait_plus_appel_au_shell() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    assert "os.system" not in source and "shell=True" not in source


def test_sortie_100_pourcent_ascii_hors_texte() -> None:
    """Hors texte français (accents), aucun caractère de cadre, de bloc, de braille ou d'emoji dans le script."""
    source = SCRIPT.read_text(encoding="utf-8")
    interdits = re.findall("[\u2500-\u25ff\u2800-\u28ff\u2190-\u21ff\U0001F300-\U0001FAFF\u2026\u00d7\u2014]", source)
    assert interdits == []


def test_json_rapport_lisible(tmp_path: Path) -> None:
    data = {"format": {"duration": "1"}, "streams": [{"index": 0, "codec_type": "audio", "tags": {"title": "é"}}]}
    chemin, _ = vi.ecrire_rapport(tmp_path / "a.mp3", data, [], vi.Mesures(), [], dossier=tmp_path)
    assert chemin
    brut = chemin.read_text(encoding="utf-8-sig").split("DONNÉES BRUTES (ffprobe)")[1]
    assert json.loads(brut) == data


# ====================================================================
# AUTEUR, ORIGINE ET SIGNATURE
# ====================================================================

def test_signature_auteur_du_script() -> None:
    assert vi.AUTEUR_SCRIPT == "Calvin Enos (@Calvin-Enos)" == vi.__author__
    assert vi.AUTEUR_SCRIPT.isascii()
    assert "Calvin Enos" in vi.AIDE


def test_signature_dans_le_bandeau(capsys: Any) -> None:
    vi.bandeau(80)
    sortie = capsys.readouterr().out
    assert "Script de Calvin Enos (@Calvin-Enos)" in sortie
    verifier_tableau([ligne for ligne in sortie.splitlines() if ligne.startswith(("+", "|"))])


def test_signature_dans_le_bilan() -> None:
    rendu = vi.tableau_bilan([vi.Etape("Lecture", 0.1, "ok", "x")], 100, vi.sans_style, total=0.1)
    verifier_tableau(rendu)
    assert "par Calvin Enos (@Calvin-Enos)" in rendu[1]


@pytest.mark.parametrize(("tags", "attendu"), [
    ({"format": {"tags": {"artist": "Nafiac", "title": "x"}}}, ("Nafiac", "artist")),
    ({"format": {"tags": {"ARTIST": "B", "AUTHOR": "A"}}}, ("A", "author")),          # author passe avant artist
    ({"format": {}, "streams": [{"tags": {"uploader": "Chaîne X"}}]}, ("Chaîne X", "uploader")),
    ({"format": {"tags": {"copyright": "(c) 2024 Studio", "publisher": "Ed"}}}, ("(c) 2024 Studio", "copyright")),
    ({"format": {"tags": {"channel": "Ma chaîne"}}}, ("Ma chaîne", "channel")),
    ({"format": {"tags": {"artist": "  "}}}, ("", "")),
    ({}, ("", ""))])
def test_detecter_auteur(tags: Json, attendu: Any) -> None:
    assert vi.detecter_auteur(tags) == attendu


def test_auteur_assaini_et_texte() -> None:
    data = {"format": {"tags": {"artist": "\x1b[31mPirate\x07\u202eX"}}}
    assert vi.detecter_auteur(data)[0] == "[31mPirateX"
    assert vi.texte_auteur({}) == "Inconnu"
    assert vi.texte_auteur({"format": {"tags": {"author": "Jean"}}}, detail=True) == "Jean [auteur]"


def test_etiquettes_traduites() -> None:
    traduites = dict(vi.etiquettes({"author": "a", "uploader": "u", "creator": "c", "purl": "p", "copyright": "d"}))
    assert traduites == {"Auteur": "a", "Publié par": "u", "Créateur": "c", "URL d'origine": "p",
                         "Droits d'auteur": "d"}


def fichier_vide(tmp_path: Path) -> Path:
    f = tmp_path / "v.mkv"
    f.write_bytes(b"0")
    return f


def test_origine_windows_zone_identifier(tmp_path: Path) -> None:
    f = fichier_vide(tmp_path)
    Path(f"{f}:Zone.Identifier").write_text(
        "[ZoneTransfer]\nZoneId=3\nReferrerUrl=https://x.com/page\nHostUrl=https://cdn.x.com/v.mp4\n")
    o = vi.detecter_origine(f)
    assert (o.url, o.page, o.provenance, o.source) == \
        ("https://cdn.x.com/v.mp4", "https://x.com/page", "Internet", "Windows (Zone.Identifier)")


def test_origine_windows_about_blank_bascule_sur_la_page(tmp_path: Path) -> None:
    f = fichier_vide(tmp_path)
    Path(f"{f}:Zone.Identifier").write_text("ZoneId=3\nHostUrl=about:internet\nReferrerUrl=https://site.fr/\n")
    o = vi.detecter_origine(f)
    assert o.url == "https://site.fr/" and o.page == ""


def faux_xattr(valeurs: Dict[str, bytes]) -> Any:
    def lire(chemin: str, nom: str) -> bytes:
        if nom not in valeurs:
            raise OSError(61, "No data available")
        return valeurs[nom]
    return lire


def test_origine_linux_xattr_simule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vi.os, "getxattr", faux_xattr({
        "user.xdg.origin.url": b"https://video.example/film.mkv",
        "user.xdg.referrer.url": b"https://video.example/page\x1b[2J"}), raising=False)
    o = vi.detecter_origine(fichier_vide(tmp_path))
    assert o.url == "https://video.example/film.mkv"
    assert o.page == "https://video.example/page[2J"          # séquence ANSI neutralisée
    assert o.source == "attributs étendus (user.xdg)"


def test_origine_macos_plist_simule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import plistlib
    brut = plistlib.dumps(["https://cdn.site/v.mp4", "https://site/page"], fmt=plistlib.FMT_BINARY)
    monkeypatch.setattr(vi.os, "getxattr", faux_xattr({"com.apple.metadata:kMDItemWhereFroms": brut}), raising=False)
    o = vi.detecter_origine(fichier_vide(tmp_path))
    assert (o.url, o.page, o.source) == ("https://cdn.site/v.mp4", "https://site/page", "macOS (kMDItemWhereFroms)")


def test_origine_macos_plist_corrompu(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vi.os, "getxattr", faux_xattr({"com.apple.metadata:kMDItemWhereFroms": b"pas un plist"}),
                        raising=False)
    assert vi.origine_macos(fichier_vide(tmp_path)) == []


def test_origine_sans_xattr_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(vi.os, "getxattr", raising=False)      # Windows : pas d'attributs étendus
    f = fichier_vide(tmp_path)
    assert vi.origine_linux(f) == {} and vi.origine_macos(f) == []
    assert vi.detecter_origine(f).texte() == "Non renseigné"


@pytest.mark.parametrize(("tags", "attendu"), [
    ({"PURL": "https://www.youtube.com/watch?v=abc"}, ("https://www.youtube.com/watch?v=abc", "purl")),
    ({"comment": "Téléchargé depuis https://x.com/a/status/1."}, ("https://x.com/a/status/1", "comment")),
    ({"comment": "juste un commentaire"}, ("", "")),
    ({"website": "exemple.fr", "comment": "https://a.b/c"}, ("exemple.fr", "website")),
    ({"source": "Blu-ray"}, ("Blu-ray", "source")),
    ({"url": "https://u.rl/x", "purl": "https://p.url/y"}, ("https://p.url/y", "purl"))])
def test_origine_etiquettes(tags: Dict[str, str], attendu: Any) -> None:
    assert vi.origine_etiquettes({"format": {"tags": tags}}) == attendu


def test_origine_os_prioritaire_sur_etiquettes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = fichier_vide(tmp_path)
    data = {"format": {"tags": {"purl": "https://depuis.tag/v"}}}
    monkeypatch.delattr(vi.os, "getxattr", raising=False)
    o = vi.detecter_origine(f, data)
    assert o.url == "https://depuis.tag/v" and o.source == "étiquette de la vidéo (purl)"
    monkeypatch.setattr(vi.os, "getxattr", faux_xattr({"user.xdg.origin.url": b"https://depuis.os/v"}), raising=False)
    assert vi.detecter_origine(f, data).url == "https://depuis.os/v"


def test_section_fichier_auteur_et_origine_toujours_visibles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(vi.os, "getxattr", raising=False)
    f = fichier_vide(tmp_path)
    data: Json = {"format": {}, "streams": []}
    titre, lignes = vi.construire(f, data, vi.Mesures())[0]
    d = dict(lignes)
    assert titre == "FICHIER" and d["Auteur"] == "Inconnu" and d["Origine"] == "Non renseigné"
    assert "Origine relevée par" not in d                         # les détails vides restent masqués
    data = {"format": {"tags": {"artist": "Nafiac", "purl": "https://x.com/Nafiac1/status/1"}}, "streams": []}
    d = dict(vi.construire(f, data, vi.Mesures())[0][1])
    assert d["Auteur"] == "Nafiac [artiste]" and d["Origine"] == "https://x.com/Nafiac1/status/1"
    assert d["Origine relevée par"] == "étiquette de la vidéo (purl)"


DATA_SYNTHESE: Json = {"format": {"duration": "60", "size": "1000000", "bit_rate": "133000",
                                  "tags": {"artist": "Nafiac", "purl": "https://x.com/Nafiac1/status/1625367347430031361"}},
                       "streams": [{"index": 0, "codec_type": "video", "codec_name": "h264", "width": 1920,
                                    "height": 1080, "avg_frame_rate": "30/1"},
                                   {"index": 1, "codec_type": "audio", "codec_name": "aac"}]}


@pytest.mark.parametrize("place", [40, 46, 60, 80, 100, 118, 140])
def test_synthese_auteur_origine_alignes(place: int) -> None:
    rendu = vi.synthese(DATA_SYNTHESE, place, vi.sans_style, nom="film.mkv")
    verifier_tableau(rendu)
    assert vi.largeur(rendu[0]) == place
    texte = "\n".join(rendu)
    valeurs = "".join(ligne.split("|")[2].strip() for ligne in rendu if ligne.count("|") == 3)
    assert "| Auteur" in texte and "| Origine" in texte and "Nafiac" in valeurs
    assert "https://x.com/Nafiac1/status/1625367347430031361" in valeurs      # l'adresse revient à la ligne sans perte


def test_synthese_vide_affiche_non_renseigne(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(vi.os, "getxattr", raising=False)
    data: Json = {"format": {}, "streams": [{"index": 0, "codec_type": "audio", "codec_name": "mp3"}]}
    rendu = vi.synthese(data, 90, vi.sans_style, chemin=fichier_vide(tmp_path))
    verifier_tableau(rendu)
    assert any(re.match(r"\| Auteur +\| Inconnu +\|$", ligne) for ligne in rendu)
    assert any(re.match(r"\| Origine +\| Non renseigné +\|$", ligne) for ligne in rendu)
    # le filet de raccord porte les jonctions des deux tableaux
    raccord = rendu[-4]
    assert set(raccord) <= set("+-") and raccord.count("+") > 3


def test_synthese_avec_couleurs_reste_alignee(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vi, "CONSOLE", vi.EtatConsole(couleurs=True))
    rendu = vi.synthese(DATA_SYNTHESE, 90, nom="film.mkv")
    assert "\x1b[" in "".join(rendu)
    verifier_tableau(rendu)


@besoin_ffmpeg
def test_video_reelle_avec_auteur_et_purl(tmp_path: Path, isoler: Path, capsys: Any,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(vi.os, "getxattr", raising=False)      # seule l'étiquette de la vidéo compte ici
    f = tmp_path / "x.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25", "-t", "1",
                    "-c:v", "libx264", "-preset", "ultrafast", "-metadata", "artist=Nafiac (@Nafiac1)",
                    "-metadata", "PURL=https://x.com/Nafiac1/status/1625367347430031361", str(f)], check=True)
    assert vi.traiter(f, rapide=True).ok
    sortie = capsys.readouterr().out
    for bloc in blocs_tableaux(sortie):
        verifier_tableau(bloc)
    assert sortie.count("Nafiac (@Nafiac1)") >= 2 and "https://x.com/Nafiac1/status/1625367347430031361" in sortie
    assert "par Calvin Enos (@Calvin-Enos)" in sortie
    rapport = (isoler / "x.mkv.txt").read_text(encoding="utf-8-sig")
    lignes = rapport.splitlines()
    assert "script de Calvin Enos (@Calvin-Enos)" in lignes[1]
    assert "-- Rapport généré par video_infos v" in rapport and "Calvin Enos (@Calvin-Enos) --" in rapport
    assert "| Auteur" in rapport and "| Origine" in rapport
    if ECHANTILLON_AUTEUR.parent.is_dir():
        ECHANTILLON_AUTEUR.write_text(sortie, encoding="utf-8")


ECHANTILLON_AUTEUR = ICI / "nb2" / "echantillon_auteur_origine.txt"
