@echo off
chcp 65001 >nul
title Kozos ugynok
cd /d "%~dp0"
set "PATH=%PATH%;%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\OpenAI\Codex\bin"
if not exist .venv\Scripts\python.exe (
  echo Elso inditas: telepites, ez eltarthat par percig...
  py -m venv .venv || goto hiba
)
.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt || goto hiba

where claude >nul 2>nul && goto codex
echo.
echo Hianyzik a Claude Code, az Anthropic hivatalos programja.
choice /c IN /m "Telepitsem"
if errorlevel 2 goto hiba
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://claude.ai/install.ps1 | iex"

:codex
where codex >nul 2>nul && goto futtatas
echo.
echo Hianyzik a Codex, az OpenAI hivatalos programja.
choice /c IN /m "Telepitsem"
if errorlevel 2 goto hiba
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://chatgpt.com/codex/install.ps1 | iex"

:futtatas
.venv\Scripts\python.exe -m duo
pause
exit /b
:hiba
echo.
echo Nem sikerult elindulni. Telepitve van a Python, es van internet?
pause
