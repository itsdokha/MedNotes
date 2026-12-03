@echo off
setlocal
py -3.10 -m pip install -r requirements-build.txt
if errorlevel 1 exit /b 1
py -3.10 -m PyInstaller --noconfirm --clean --windowed --onedir --name MedNotes --collect-all PIL run_mednotes.py
if errorlevel 1 exit /b 1
echo Готово: dist\MedNotes\MedNotes.exe
