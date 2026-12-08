#!/bin/bash
# Daily Padova check: ONE request with the batch's normal client (no browser disguise).
# Prints "STILL_BLOCKED <code>" or "OPEN <code>". Exit 0 = open, 3 = still blocked, 4 = network/other error.
# If open, run the Padova-only batch yourself:
#   python3 run_batch.py --hours 3 --workers 8 --archive "Archivio di Stato di Padova" > batch_padova.log 2>&1
URL='https://archiviodistato.provincia.padova.it/inventari/inventario_31.pdf'
UA='InventoryCipherFinder/1.0 (research; polite)'
code=$(curl -sS -m 60 -L -r 0-1023 -o /dev/null -w '%{http_code}' -A "$UA" "$URL" 2>/dev/null)
echo "$(date -u +%FT%TZ) padova $URL -> $code" >> padova_retry.log
case "$code" in
  200|206) echo "OPEN $code"; exit 0;;
  403|401|429) echo "STILL_BLOCKED $code"; exit 3;;
  *) echo "ERROR $code"; exit 4;;
esac
