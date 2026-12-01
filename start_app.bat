@echo off
REM Start the Smart Demand Prediction & Optimization System on Windows (double-click this file).
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (set PY=.venv\Scripts\python.exe) else (set PY=python)
%PY% -m common.preflight
if errorlevel 1 (
  echo Preflight checks failed. Fix the items marked FAIL above, then try again.
  pause
  exit /b 1
)
REM Offline, this PC only, no usage statistics, dark theme.
%PY% -m streamlit run app.py --server.address localhost --server.port 8501 --browser.gatherUsageStats false --client.toolbarMode minimal --theme.base dark --theme.primaryColor "#2563C9"
