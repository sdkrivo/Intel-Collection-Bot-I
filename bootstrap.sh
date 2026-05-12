#!/usr/bin/env bash
set -euo pipefail

echo "============================================================"
echo " INTEL Bootstrap Script (macOS / Linux)"
echo "============================================================"
echo

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "[ERROR] python3 not found. Install Python 3.11+ and retry."
    exit 1
fi
echo "[OK] $(python3 --version) found."

# Create venv
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
    echo "[OK] Virtual environment created."
else
    echo "[OK] Virtual environment already exists."
fi

# Install dependencies
echo "Installing dependencies (this may take a few minutes)..."
.venv/bin/pip install --upgrade pip --quiet
if [ -d "wheels/" ]; then
    echo "Installing from local wheels/ folder (offline mode)..."
    .venv/bin/pip install --no-index --find-links=wheels -r requirements.txt
else
    .venv/bin/pip install -r requirements.txt
fi
echo "[OK] Dependencies installed."

# spaCy model
echo "Downloading spaCy model..."
.venv/bin/python -m spacy download en_core_web_sm --quiet
echo "[OK] spaCy model ready."

# Runtime dirs
mkdir -p data outputs
echo "[OK] Runtime directories ready."

# Config
if [ ! -f "config.yaml" ]; then
    cp config.yaml.example config.yaml
    echo "[OK] Created config.yaml from example."
    echo "     IMPORTANT: Edit config.yaml and add your Anthropic API key."
else
    echo "[OK] config.yaml already exists."
fi

echo
echo "============================================================"
echo " Bootstrap complete!"
echo "============================================================"
echo
echo "Next steps:"
echo "  1. Edit config.yaml and set anthropic_api_key"
echo "  2. .venv/bin/python -m intel.cli manage init"
echo "  3. .venv/bin/python -m intel.cli --help"
echo
