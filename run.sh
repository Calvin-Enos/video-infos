#!/usr/bin/env bash
# Lance INFOS VIDÉO (Linux / macOS). Au premier lancement, setup.sh est exécuté automatiquement.
#   ./run.sh    ./run.sh film.mkv    ./run.sh --rapide "/chemin/vidéos"    ./run.sh --help
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VPY="$SCRIPT_DIR/.venv/bin/python"

if [ ! -x "$VPY" ] || ! "$VPY" -c 'import sys' >/dev/null 2>&1; then
    echo "  Premier lancement : installation de l'environnement Python..."
    "$SCRIPT_DIR/setup.sh"
fi

# pas de cd : les chemins relatifs passés en argument restent valables
exec "$VPY" "$SCRIPT_DIR/video_infos_optimise.py" "$@"
