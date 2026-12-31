@echo off
REM Construit SHADOWSCAN.exe dans ce dossier (un seul fichier, sans console, avec icone).
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller -r requirements-gui.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name SHADOWSCAN --distpath . ^
  --icon assets\shadowscan.ico --add-data "assets\shadowscan.ico;assets" ^
  --add-data "src\webui;src\webui" --hidden-import src.gui --hidden-import src.webapi ^
  --collect-all customtkinter shadowscan_app.py
if errorlevel 1 (
  echo.
  echo ECHEC : voir les messages ci-dessus. Si SHADOWSCAN est ouvert, fermez-le et recommencez.
) else (
  echo.
  echo Termine : %cd%\SHADOWSCAN.exe
)
pause
