#!/usr/bin/env bash
# Aggiorna il bot sulla VM Oracle: scarica l'ultimo codice da GitHub,
# aggiorna le dipendenze se servono e riavvia il servizio.
# Uso (dentro la VM):  bash ~/MATRIX-B0T/deploy.sh
set -e

REPO="/home/ubuntu/MATRIX-B0T"
cd "$REPO"

echo "== Versione attuale: $(grep -m1 '_BOT_VERSION' main.py | cut -d'"' -f2)"
echo "== Scarico gli aggiornamenti da GitHub..."
git fetch origin main
git reset --hard origin/main

# Se requirements.txt e' cambiato con l'ultimo pull, reinstallo le dipendenze
if git diff --name-only HEAD@{1} HEAD 2>/dev/null | grep -q '^requirements.txt$'; then
    echo "== requirements.txt cambiato: aggiorno le dipendenze..."
    "$REPO/venv/bin/pip" install --quiet -r requirements.txt
fi

echo "== Riavvio il bot..."
sudo systemctl restart matrix-bot.service
sleep 3

echo "== Nuova versione: $(grep -m1 '_BOT_VERSION' main.py | cut -d'"' -f2)"
systemctl is-active --quiet matrix-bot.service \
    && echo "== OK: il bot e' online." \
    || { echo "== ERRORE: il bot non e' partito. Ultimi log:"; journalctl -u matrix-bot.service -n 30 --no-pager; exit 1; }
