@echo off
REM Construit dist\SHADOWSCAN.exe (un seul fichier, sans console, avec icone).
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller -r requirements-gui.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name SHADOWSCAN ^
  --icon assets\shadowscan.ico --add-data "assets\shadowscan.ico;assets" ^
  --add-data "src\webui;src\webui" --hidden-import src.gui --hidden-import src.webapi ^
  --collect-all customtkinter shadowscan_app.py
echo.
if exist dist\SHADOWSCAN.exe (
  echo Termine : %cd%\dist\SHADOWSCAN.exe
) else (
  echo ECHEC : voir les messages ci-dessus.
)
pause
