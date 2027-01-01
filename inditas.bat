@echo off
chcp 65001 >nul
title Kozos ugynok
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Elso inditas: telepites, ez eltarthat par percig...
  py -m venv .venv || goto hiba
)
.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt || goto hiba
if not exist .env (
  copy .env.example .env >nul
  echo Ird be a ket kulcsot a megnyilo fajlba, mentsd el, es zard be.
  notepad .env
)
.venv\Scripts\python.exe -m duo
pause
exit /b
:hiba
echo.
echo Nem sikerult. Telepitve van a Python, es van internet?
pause
