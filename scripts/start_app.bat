@echo off
REM Start the Smart Demand Prediction & Optimization System on Windows.
REM Run from the project folder after installing requirements (see README.md).
cd /d "%~dp0\.."
if exist ".venv\Scripts\python.exe" (set PY=.venv\Scripts\python.exe) else (set PY=python)
%PY% scripts\preflight.py
if errorlevel 1 (
  echo Preflight checks failed. Fix the items marked FAIL above, then try again.
  pause
  exit /b 1
)
%PY% -m streamlit run app\main.py
