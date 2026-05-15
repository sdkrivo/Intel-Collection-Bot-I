@echo off
setlocal enabledelayedexpansion

echo ============================================================
echo  INTEL Bundle Builder
echo ============================================================
echo.

:: Verify we are in the project root
if not exist bootstrap.bat (
    echo [ERROR] Run bundle.bat from the project root directory.
    exit /b 1
)

if not exist .venv\Scripts\python.exe (
    echo [ERROR] .venv not found. Run bootstrap.bat first.
    exit /b 1
)

:: Download all wheels for offline installation
echo [1/3] Downloading dependency wheels for offline install...
if not exist wheels mkdir wheels
.venv\Scripts\pip.exe download -r requirements.txt -d wheels\ --quiet
if %errorlevel% neq 0 (
    echo [ERROR] Failed to download wheels. Check your internet connection.
    exit /b 1
)
echo [OK] Wheels downloaded to wheels\

:: Stage files to a temporary directory, then zip
echo [2/3] Staging files...
set STAGE=%TEMP%\intel-stage
if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%"

:: Copy everything except runtime/secret/generated directories
robocopy "." "%STAGE%" /E /XD .venv data outputs .git .claude .pytest_cache .mypy_cache .ruff_cache htmlcov __pycache__ /XF config.yaml .coverage *.pyc *.pyo /NFL /NDL /NJH /NJS /NC /NS >nul
if %errorlevel% GEQ 8 (
    echo [ERROR] robocopy staging failed (exit code %errorlevel%).
    exit /b 1
)
echo [OK] Files staged.

:: Create the zip from staged directory
echo [3/3] Creating zip archive...
set BUNDLE=intel-bundle.zip
if exist "%BUNDLE%" del "%BUNDLE%"

powershell -NoProfile -Command ^
    "Compress-Archive -Path '%STAGE%\*' -DestinationPath '.\%BUNDLE%' -Force; ^
     $size = [math]::Round((Get-Item '.\%BUNDLE%').Length / 1MB, 1); ^
     Write-Host \"[OK] Bundle created: %BUNDLE% ($size MB)\""

:: Clean up staging directory
rmdir /s /q "%STAGE%"

echo.
echo ============================================================
echo  Bundle complete: %BUNDLE%
echo ============================================================
echo.
echo To deploy on a new machine:
echo   1. Copy %BUNDLE% to the target machine
echo   2. Unzip to a folder of your choice
echo   3. Run bootstrap.bat  (installs from local wheels/, no internet needed)
echo   4. Edit config.yaml with your API keys
echo   5. Run: .venv\Scripts\python.exe -m intel.cli manage init
echo   6. Add sources and watch lists, then run --full
echo.
