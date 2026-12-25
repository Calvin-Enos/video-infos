@echo off
setlocal EnableExtensions
chcp 65001 >nul

rem  Lance INFOS VIDÉO. Double-clic, vidéo glissée sur ce fichier, ou :
rem    run.bat film.mkv     run.bat --rapide "D:\Vidéos"     run.bat --sans-couleur film.mkv     run.bat --help
rem  Au premier lancement, setup.bat est exécuté automatiquement.

set "ICI=%CD%"
cd /d "%~dp0"
set "VPY=%~dp0.venv\Scripts\python.exe"

if not exist "%VPY%" goto :installer
"%VPY%" -c "import sys" >nul 2>&1 || goto :installer
goto :lancer

:installer
echo   Premier lancement : installation de l'environnement Python...
call "%~dp0setup.bat" --no-pause
if errorlevel 1 goto :setup_echec
if not exist "%VPY%" goto :setup_echec

:lancer
rem  retour au dossier de départ : les chemins relatifs passés en argument restent valables
cd /d "%ICI%"
"%VPY%" "%~dp0video_infos_optimise.py" %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
if "%RC%"=="130" exit /b 130
echo.
echo   [ERREUR] Le script s'est arrêté avec le code %RC%. Lis le message ci-dessus.
pause
exit /b %RC%

:setup_echec
echo.
echo   [ERREUR] L'installation n'a pas abouti : lis les messages ci-dessus, corrige, puis relance run.bat.
pause
exit /b 1
