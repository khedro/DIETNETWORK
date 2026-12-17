#!/bin/bash
# Add DietNet to the shared reverse-proxy without touching the other sites:
#   sudo ./add_site.sh nginx/conf.d/dietnet.conf <acme-email>
# 1. installs our snippets under /etc/nginx/snippets/dietnet/ (never over anyone else's),
# 2. serves the ACME challenge for the hostname from a temporary port-80 block,
# 3. gets the Let's Encrypt certificate, 4. enables the site.
# If `nginx -t` fails, our files are removed and Nginx is left as it was.
# Needs: the hostname's DNS A record pointing to the proxy, and DietNet's Caddy root at
# /etc/nginx/upstream-ca/dietnet-root.crt (DEPLOYMENT.md).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CONF="$(cd "$(dirname "${1:?usage: add_site.sh <site.conf> <acme-email>}")" && pwd)/$(basename "$1")"
EMAIL="${2:?usage: add_site.sh <site.conf> <acme-email>}"
HOST=$(awk '$1=="server_name"{sub(";","",$2); print $2; exit}' "$CONF")
case "$HOST" in ""|*example.org) echo "edit $CONF first: server_name '$HOST' is a placeholder" >&2; exit 1;; esac
SITE=/etc/nginx/conf.d/$(basename "$CONF")
TMP=/etc/nginx/conf.d/zz-acme-$HOST.conf

nginx -t   # refuse to start from a broken config
mkdir -p /var/www/letsencrypt /etc/nginx/snippets/dietnet
install -m 0644 "$HERE"/nginx/snippets/dietnet/*.conf /etc/nginx/snippets/dietnet/

printf 'server {\n\tlisten 80;\n\tserver_name %s;\n\tinclude snippets/dietnet/acme.conf;\n}\n' "$HOST" > "$TMP"
trap 'rm -f "$TMP"; nginx -t && systemctl reload nginx' EXIT
nginx -t && systemctl reload nginx

certbot certonly --webroot -w /var/www/letsencrypt -d "$HOST" \
  --email "$EMAIL" --agree-tos --non-interactive --keep-until-expiring

install -m 0644 "$CONF" "$SITE"
rm -f "$TMP"
nginx -t || { rm -f "$SITE"; echo "nginx -t failed: $SITE removed" >&2; exit 1; }
echo "enabled https://$HOST"
