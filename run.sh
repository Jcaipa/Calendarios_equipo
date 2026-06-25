#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PYTHON:-python}"
cd "$SCRIPT_DIR"

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Iniciando extraccion..."
$PYTHON extraccion_data_completa.py
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Finalizado."
