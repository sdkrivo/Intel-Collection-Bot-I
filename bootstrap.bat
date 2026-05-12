@echo off
setlocal enabledelayedexpansion

echo ============================================================
echo  INTEL Bootstrap Script (Windows)
echo ============================================================
echo.

:: Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found. Install Python 3.11+ from https://python.org
    exit /b 1
)

for /f "tokens=2" %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo [OK] Python %PYVER% found.

:: Create virtual environment
if not exist .venv (
    echo Creating virtual environment...
    python -m venv .venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create virtual environment.
        exit /b 1
    )
    echo [OK] Virtual environment created.
) else (
    echo [OK] Virtual environment already exists.
)

:: Install dependencies
echo Installing dependencies (this may take a few minutes)...
.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
if exist wheels\ (
    echo Installing from local wheels/ folder (offline mode)...
    .venv\Scripts\pip.exe install --no-index --find-links=wheels -r requirements.txt
) else (
    .venv\Scripts\pip.exe install -r requirements.txt
)
if %errorlevel% neq 0 (
    echo [ERROR] pip install failed.
    exit /b 1
)
echo [OK] Dependencies installed.

:: Download spaCy model
echo Downloading spaCy model...
.venv\Scripts\python.exe -m spacy download en_core_web_sm --quiet
echo [OK] spaCy model ready.

:: Create runtime directories
if not exist data mkdir data
if not exist outputs mkdir outputs
echo [OK] Runtime directories ready.

:: Copy config if not present
if not exist config.yaml (
    copy config.yaml.example config.yaml >nul
    echo [OK] Created config.yaml from example.
    echo      IMPORTANT: Edit config.yaml and add your Anthropic API key.
) else (
    echo [OK] config.yaml already exists.
)

echo.
echo ============================================================
echo  Bootstrap complete!
echo ============================================================
echo.
echo Next steps:
echo   1. Edit config.yaml and set anthropic_api_key
echo   2. .venv\Scripts\python.exe -m intel.cli manage init
echo   3. .venv\Scripts\python.exe -m intel.cli --help
echo.
