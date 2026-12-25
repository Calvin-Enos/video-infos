#!/usr/bin/env bash
# Installation d'INFOS VIDÉO (Linux / macOS) : vérifie Python 3.9+ et ffmpeg/ffprobe, crée ou répare .venv.
# Runtime : 100 % bibliothèque standard Python, aucun paquet pip.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo
echo "  ==== Installation d'INFOS VIDÉO ===="
echo

# ---- 1. Python 3.9 ou plus récent ----
PY=""
for candidat in python3 python; do
    if command -v "$candidat" >/dev/null 2>&1 &&
       "$candidat" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
        PY="$candidat"
        break
    fi
done
if [ -z "$PY" ]; then
    echo "  [ERREUR] Python 3.9 ou plus récent est introuvable, ou la version installée est trop ancienne." >&2
    echo "           Debian/Ubuntu : sudo apt install python3 python3-venv" >&2
    echo "           Fedora        : sudo dnf install python3" >&2
    echo "           macOS         : brew install python" >&2
    exit 1
fi
echo "  [OK] Python $("$PY" -c 'import sys; print(sys.version.split()[0])')  -  commande : $PY"

# ---- 2. ffmpeg et ffprobe : simple avertissement, l'installation continue ----
if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
    echo "  [OK] ffmpeg et ffprobe trouvés"
else
    echo "  [ATTENTION] ffmpeg ou ffprobe est introuvable : le script en a besoin pour analyser les vidéos."
    echo "              Debian/Ubuntu : sudo apt install ffmpeg"
    echo "              Fedora        : sudo dnf install ffmpeg"
    echo "              macOS         : brew install ffmpeg"
    echo "              L'installation de Python continue quand même."
fi

# ---- 3. Environnement .venv : créé s'il manque, recréé s'il est cassé ----
if [ -e .venv ] && ! { [ -x .venv/bin/python ] && .venv/bin/python -c 'import sys' >/dev/null 2>&1; }; then
    echo "  [INFO] .venv est abîmé : il est recréé."
    rm -rf .venv
fi
if [ ! -x .venv/bin/python ]; then
    echo "  [...] Création de l'environnement .venv"
    if ! "$PY" -m venv .venv; then
        rm -rf .venv
        echo "  [ERREUR] Impossible de créer .venv. Debian/Ubuntu : sudo apt install python3-venv" >&2
        exit 1
    fi
fi
echo "  [OK] Environnement .venv prêt"

# ---- 4. Aucun paquet pip : le script n'utilise que la bibliothèque standard ----
echo "  [OK] Runtime 100 % stdlib : aucune dépendance pip à installer"
echo
echo "  Installation terminée. Lance : ./run.sh   (ou ./run.sh \"/chemin/de/la/video.mkv\")"
echo
