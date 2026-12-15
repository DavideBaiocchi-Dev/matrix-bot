#!/usr/bin/env bash
# Controlla se su GitHub (branch main) c'e' codice piu' nuovo di quello che
# gira sulla VM. Se si', lancia deploy.sh; altrimenti non fa nulla.
# Non va eseguito a mano: ci pensa il timer matrix-autoupdate.timer.
set -e

REPO="/home/ubuntu/MATRIX-B0T"
cd "$REPO"

git fetch --quiet origin main
LOCALE="$(git rev-parse HEAD)"
REMOTO="$(git rev-parse origin/main)"

if [ "$LOCALE" = "$REMOTO" ]; then
    echo "Gia' aggiornato ($(git rev-parse --short HEAD))."
    exit 0
fi

echo "Nuovo codice su GitHub: $(git rev-parse --short "$LOCALE") -> $(git rev-parse --short "$REMOTO")"
bash "$REPO/deploy.sh"
