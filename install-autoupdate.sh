#!/usr/bin/env bash
# Installa l'aggiornamento automatico del bot sulla VM Oracle.
# Da lanciare UNA VOLTA SOLA, dentro la VM:
#     bash ~/MATRIX-B0T/install-autoupdate.sh
# Da quel momento la VM controlla GitHub ogni 2 minuti e, se trova commit
# nuovi su main, scarica il codice e riavvia il bot da sola.
set -e

REPO="/home/ubuntu/MATRIX-B0T"
chmod +x "$REPO/autoupdate.sh" "$REPO/deploy.sh"

# deploy.sh riavvia il servizio con sudo: senza questa riga il timer, che gira
# senza terminale, si fermerebbe a chiedere la password.
echo "ubuntu ALL=(ALL) NOPASSWD: /bin/systemctl restart matrix-bot.service" \
    | sudo tee /etc/sudoers.d/matrix-bot-restart >/dev/null
sudo chmod 440 /etc/sudoers.d/matrix-bot-restart

sudo tee /etc/systemd/system/matrix-autoupdate.service >/dev/null <<UNIT
[Unit]
Description=Aggiorna Matrix Bot dall'ultimo codice su GitHub
After=network-online.target

[Service]
Type=oneshot
User=ubuntu
WorkingDirectory=$REPO
ExecStart=/usr/bin/bash $REPO/autoupdate.sh
UNIT

sudo tee /etc/systemd/system/matrix-autoupdate.timer >/dev/null <<'UNIT'
[Unit]
Description=Controlla GitHub ogni 2 minuti per aggiornare Matrix Bot

[Timer]
OnBootSec=2min
OnUnitActiveSec=2min
Unit=matrix-autoupdate.service

[Install]
WantedBy=timers.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now matrix-autoupdate.timer

echo
echo "== Fatto. Da ora il bot si aggiorna da solo entro 2 minuti da ogni push."
echo "   Stato del timer:  systemctl list-timers matrix-autoupdate.timer"
echo "   Log:              journalctl -u matrix-autoupdate.service -n 30 --no-pager"
