#!/usr/bin/env bash
# Mette su HTTPS la verifica OAuth del bot: Caddy (certificato Let's Encrypt
# automatico) davanti al web server del bot sulla porta 8080.
# Da lanciare UNA VOLTA SOLA, dentro la VM, dopo aver puntato il dominio sulla VM:
#     bash ~/MATRIX-B0T/setup-verify-https.sh verify.matrixofsiege.com
# Servono anche le porte 80 e 443 aperte nella Security List di Oracle.
set -e

# -n: senza terminale (lanciato dal bot) sudo non deve fermarsi a chiedere la password.
sudo() { command sudo -n "$@"; }

DOMINIO="$1"
if [ -z "$DOMINIO" ]; then
    echo "Uso: bash ~/MATRIX-B0T/setup-verify-https.sh verify.tuodominio.com"
    exit 1
fi

echo "== Apro le porte 80 e 443 nel firewall della VM..."
# Le immagini Ubuntu di Oracle rifiutano tutto tranne SSH: aggiungo le due porte in cima.
for porta in 80 443; do
    sudo iptables -C INPUT -p tcp --dport "$porta" -j ACCEPT 2>/dev/null \
        || sudo iptables -I INPUT 1 -p tcp --dport "$porta" -j ACCEPT
done
sudo netfilter-persistent save >/dev/null 2>&1 || true

if ! command -v caddy >/dev/null; then
    echo "== Installo Caddy..."
    sudo apt-get install -y -q debian-keyring debian-archive-keyring apt-transport-https curl gpg >/dev/null
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
        | sudo gpg --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
        | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
    sudo apt-get update -q >/dev/null
    sudo apt-get install -y -q caddy >/dev/null
fi

echo "== Configuro Caddy per $DOMINIO..."
sudo tee /etc/caddy/Caddyfile >/dev/null <<CADDY
$DOMINIO {
    reverse_proxy localhost:8080
}
CADDY
sudo systemctl enable --now caddy >/dev/null
sudo systemctl reload caddy

echo "== Aspetto il certificato HTTPS..."
for _ in $(seq 1 12); do
    if curl -fsS --max-time 5 "https://$DOMINIO/" >/dev/null 2>&1; then
        echo "== OK: https://$DOMINIO risponde."
        echo "   Redirect da mettere su Discord e in .env:  https://$DOMINIO/verify/callback"
        exit 0
    fi
    sleep 5
done
echo "== ERRORE: https://$DOMINIO non risponde ancora. Controlla:"
echo "   - il record DNS di $DOMINIO punta all'IP della VM"
echo "   - le porte 80 e 443 sono aperte nella Security List di Oracle"
echo "   Log di Caddy:  journalctl -u caddy -n 30 --no-pager"
exit 1
