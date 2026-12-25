# Infos vidéo

Outil Python en console pour afficher **toutes les informations d’un fichier vidéo** : synthèse, pistes, fichier, conteneur, codecs, mesures et volume. La vidéo n’est jamais modifiée. Un rapport texte conserve le détail technique, et un récapitulatif de session résume toutes les analyses.

**Calvin Enos (@Calvin-Enos)**

## Fonctionnalités

- **Tableaux ASCII adaptatifs** : `SYNTHÈSE`, `PISTES`, `FICHIER`, `BILAN DE L'ANALYSE` et `RÉCAPITULATIF DE LA SESSION`. Les colonnes s’ajustent à la largeur du terminal ; un écran trop étroit passe en fiches.
- **100 % bibliothèque standard** : aucune dépendance pip. Python 3.9+ suffit, avec `ffmpeg` et `ffprobe`.
- **Mesures en une passe** : `volumedetect` lit toutes les pistes audio en une seule lecture, en parallèle du parcours des paquets (images clés, cadence, débit le plus haut).
- **Champs `Auteur` et `Origine` toujours affichés** : étiquettes du conteneur, flux Windows `Zone.Identifier`, attributs Linux `xattr` (`user.xdg.origin.url`), métadonnée macOS `kMDItemWhereFroms`.
- **Assainissement ANSI et bidi** : les noms de fichiers et les étiquettes ne peuvent pas réécrire le terminal.
- **Rapports atomiques, sans écrasement** : écriture temporaire puis remplacement. Deux fichiers de même nom, venus de dossiers différents, reçoivent des rapports distincts (`film.mkv.txt`, `film.mkv (2).txt`).
- **Scan de dossier** : un chemin de dossier analyse toutes les vidéos reconnues.
- **Mode interactif et options** : coller ou glisser un chemin, commandes `q` / `?` / `r` / `m`, options `--rapide`, `--sans-couleur`, `-h` / `--help`.
- **Scripts clé en main** : `setup.bat` / `run.bat` sous Windows, `setup.sh` / `run.sh` sous Linux et macOS.

## Prérequis

| Outil | Rôle | Installation |
|---|---|---|
| **Python 3.9+** | Exécuter le script | Windows : `winget install Python.Python.3.13` (ou [python.org](https://www.python.org/downloads/), en cochant « Add python.exe to PATH »). Debian/Ubuntu : `sudo apt install python3 python3-venv`. macOS : `brew install python`. |
| **FFmpeg** et **ffprobe** | Lire le conteneur, les pistes et le volume | Windows : `winget install Gyan.FFmpeg`. Debian/Ubuntu : `sudo apt install ffmpeg`. macOS : `brew install ffmpeg`. |

Le runtime n’installe aucun paquet Python. `requirements.txt` le rappelle en commentaire ; `pytest` n’est utile que pour lancer les tests.

## Installation et lancement clé en main

Clone le dépôt, puis place-toi à sa racine.

### Windows

1. Double-clique sur `run.bat`. Au premier lancement, l’environnement `.venv` est créé.
2. Colle ou glisse le chemin d’une vidéo ou d’un dossier.

Autres façons de lancer :

- glisser une vidéo ou un dossier sur `run.bat` : l’analyse démarre directement ;
- `setup.bat` : installe ou répare l’environnement sans rien lancer.

### Linux / macOS

```bash
chmod +x setup.sh run.sh   # si les droits d’exécution ont été perdus
./setup.sh                 # installe ou répare l’environnement, sans rien lancer
./run.sh                   # installe .venv au premier lancement, puis ouvre le mode interactif
./run.sh "/chemin/de/la/video.mkv"
```

Le dossier `.venv` n’est pas fourni dans le dépôt : il dépend du système et est créé sur ta machine. Pour le réparer, supprime `.venv` et relance `run.bat` ou `./run.sh`.

## Utilisation en ligne de commande

Après installation de l’environnement :

```bash
# Windows
run.bat
run.bat film.mkv
run.bat --rapide "D:\Vidéos"
run.bat --sans-couleur film.mkv
run.bat --help

# Linux / macOS
./run.sh
./run.sh film.mkv
./run.sh --rapide "/chemin/des/vidéos"
./run.sh --sans-couleur film.mkv
./run.sh --help
```

Appel direct du script Python (l’environnement `.venv` doit déjà exister) :

```bash
.venv/bin/python video_infos_optimise.py --help
.venv/bin/python video_infos_optimise.py --rapide film.mkv
```

Sous Windows, l’interpréteur de l’environnement est `.venv\Scripts\python.exe`.

| Option | Effet |
|---|---|
| `--rapide` | N’analyse pas le fichier en entier (pas de mesures d’images ni de volume) |
| `--sans-couleur` | Désactive les couleurs (équivalent à `NO_COLOR=1`) |
| `-h`, `--help` | Affiche l’aide complète |

Sans argument, le script demande un chemin. Les rapports sont écrits dans le dossier `infos video`, à côté du script.

### Mode interactif

| Commande | Action |
|---|---|
| chemin | Analyser une vidéo, ou toutes celles d’un dossier |
| `m` | Basculer mesures complètes / mode rapide |
| `r` | Afficher le récapitulatif des vidéos déjà analysées |
| `?` | Afficher l’aide des commandes |
| `q` | Quitter (affiche le récapitulatif de session) |

## Tests

Installe pytest dans un environnement, puis lance la suite :

```bash
python3 -m venv .venv
# Windows : .venv\Scripts\activate
source .venv/bin/activate
python -m pip install pytest
python -m pytest test_video_infos.py
```

Les tests d’intégration génèrent de petites vidéos avec FFmpeg. Ils sont ignorés si `ffmpeg` ou `ffprobe` est absent. Les comparaisons avec le script d’origine (`nb2/original.py` ou `$VIDEO_INFOS_ORIGINAL`) sont ignorées si ce fichier n’est pas présent.

## Structure du projet

```
.
├── video_infos_optimise.py   # Script principal
├── test_video_infos.py       # Tests pytest
├── requirements.txt          # Runtime stdlib ; pytest facultatif pour les tests
├── setup.bat / run.bat       # Installation et lancement Windows
├── setup.sh / run.sh         # Installation et lancement Linux / macOS
├── README.md
├── .gitignore
└── .gitattributes
```

Fichiers et dossiers créés à l’usage, non versionnés : `.venv/`, `infos video/`, caches pytest et bytecode Python.
