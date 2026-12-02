#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR"

# Ensure Homebrew is on PATH on both Apple Silicon and Intel Macs
if [ -x /opt/homebrew/bin/brew ]; then
  eval "$(/opt/homebrew/bin/brew shellenv)"
elif [ -x /usr/local/bin/brew ]; then
  eval "$(/usr/local/bin/brew shellenv)"
fi

if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew is not installed yet."
  echo "Install it from https://brew.sh, then double-click this file again."
  read -r -p "Press Enter to close..."
  exit 1
fi

for pkg in fluid-synth ffmpeg; do
  if ! brew list "$pkg" >/dev/null 2>&1; then
    echo "Installing $pkg via Homebrew..."
    brew install "$pkg"
  fi
done

PYTHON_BIN=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PYTHON_BIN="$candidate"
    break
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "Installing Python via Homebrew..."
  brew install python@3.12
  PYTHON_BIN="$(brew --prefix python@3.12)/bin/python3.12"
fi

if [ ! -d ".venv" ]; then
  echo "Setting up virtual environment..."
  "$PYTHON_BIN" -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate

if ! python -c "import PySide6, mido, numpy, OpenGL" >/dev/null 2>&1; then
  echo "Installing Python dependencies (first run only)..."
  pip install --upgrade pip
  pip install -e .
fi

echo "Starting MIDI Studio..."
python -m midi_studio.main