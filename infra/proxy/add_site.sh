#!/bin/bash
# Get a Let's Encrypt certificate for a site file's server_name, then enable the site.
#   sudo ./add_site.sh nginx/conf.d/dietnet.conf admin@example.org
# The hostname's DNS A record must already point to this VM's floating IP.
set -euo pipefail
CONF="${1:?usage: add_site.sh <site.conf> <acme-email>}"
EMAIL="${2:?usage: add_site.sh <site.conf> <acme-email>}"
HOST=$(awk '$1=="server_name"{sub(";","",$2); print $2; exit}' "$CONF")
case "$HOST" in *example.org) echo "edit $CONF first: $HOST is a placeholder" >&2; exit 1;; esac

certbot certonly --webroot -w /var/www/letsencrypt -d "$HOST" \
  --email "$EMAIL" --agree-tos --non-interactive --keep-until-expiring
install -m 0644 "$CONF" /etc/nginx/conf.d/
nginx -t || { rm -f "/etc/nginx/conf.d/$(basename "$CONF")"; exit 1; }
systemctl reload nginx
echo "enabled https://$HOST"
