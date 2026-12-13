@echo off
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  python -m venv .venv || goto error
  .venv\Scripts\python -m pip install -r requirements.txt || goto error
  .venv\Scripts\python -m city serve --open %*
) else (
  uv run --frozen --no-dev python -m city serve --open %*
)
if not errorlevel 1 exit /b
:error
pause
