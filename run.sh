#!/bin/bash
# Script de ejecucion diaria - Corre a las 8:00 AM via launchd
# Trae los eventos del dia anterior y los sube a Google Sheets

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_DIR="$HOME/Library/Logs/CalendariosEquipo"
mkdir -p "$LOG_DIR"

LOG_FILE="$LOG_DIR/extraccion_$(date +%Y%m%d_%H%M%S).log"
PYTHON=/usr/local/bin/python3

echo "🕗 $(date '+%Y-%m-%d %H:%M:%S') - Iniciando extraccion diaria..." | tee -a "$LOG_FILE"
echo "📅 Rango: $(date -v-1d '+%Y-%m-%d') 00:00 a $(date '+%Y-%m-%d') 00:00" | tee -a "$LOG_FILE"

cd "$SCRIPT_DIR"
$PYTHON extraccion_data_completa.py >> "$LOG_FILE" 2>&1

EXIT_CODE=$?
if [ $EXIT_CODE -eq 0 ]; then
    echo "✅ $(date '+%Y-%m-%d %H:%M:%S') - Ejecucion exitosa" | tee -a "$LOG_FILE"
else
    echo "❌ $(date '+%Y-%m-%d %H:%M:%S') - Error (codigo $EXIT_CODE)" | tee -a "$LOG_FILE"
fi

# Limpiar logs de mas de 30 dias
find "$LOG_DIR" -name "*.log" -mtime +30 -delete

exit $EXIT_CODE
