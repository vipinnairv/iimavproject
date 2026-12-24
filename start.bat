@echo off
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if not errorlevel 1 goto run
echo This app needs a free tool named uv, from astral.sh. It will be installed for your user only.
choice /m "Install it now"
if errorlevel 2 goto end
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
where uv >nul 2>nul
if errorlevel 1 (
  echo uv could not be installed. Please ask IT to install it, then open this file again.
  goto end
)
:run
echo Starting. The first time takes a few minutes. Keep this window open while you use the app.
uv run --no-dev python -m api
:end
pause
