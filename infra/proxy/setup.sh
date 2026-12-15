#!/bin/bash
# One-time hardening + Nginx base setup for the reverse-proxy / SSH bastion VM (Ubuntu).
# Run as root from a checkout of this folder:
#   sudo ./setup.sh "203.0.113.4/32,198.51.100.0/24"     # admin CIDRs allowed to SSH
# Then enable each site with ./add_site.sh (see DEPLOYMENT.md).
set -euo pipefail
cd "$(dirname "$0")"
ADMIN_CIDRS="${1:?usage: setup.sh <admin-cidr>[,<admin-cidr>...]}"

# Refuse to lock out the current SSH session: its source IP must be in ADMIN_CIDRS.
if [ -n "${SSH_CLIENT:-}" ]; then
  python3 - "${SSH_CLIENT%% *}" "$ADMIN_CIDRS" <<'PY'
import ipaddress, sys
ip = ipaddress.ip_address(sys.argv[1])
if not any(ip in ipaddress.ip_network(c.strip(), strict=False) for c in sys.argv[2].split(",")):
    sys.exit(f"refusing: your SSH source {ip} is not in {sys.argv[2]}")
PY
fi

export DEBIAN_FRONTEND=noninteractive
echo iptables-persistent iptables-persistent/autosave_v4 boolean false | debconf-set-selections
echo iptables-persistent iptables-persistent/autosave_v6 boolean false | debconf-set-selections
apt-get update
apt-get install -y nginx certbot ssl-cert fail2ban unattended-upgrades iptables-persistent

# --- SSH: keys only, no root; forwarding stays on (ProxyJump to the backends needs it) ---
cat > /etc/ssh/sshd_config.d/01-hardening.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
AllowTcpForwarding yes
X11Forwarding no
AllowAgentForwarding no
MaxAuthTries 3
CONF
sshd -t
systemctl reload ssh

# --- Host firewall (defence in depth behind proxy-sg) ---
iptables -P INPUT ACCEPT   # never drop the live SSH session mid-flush
iptables -F INPUT
iptables -A INPUT -i lo -j ACCEPT
iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A INPUT -m conntrack --ctstate INVALID -j DROP
iptables -A INPUT -p udp --sport 67 --dport 68 -j ACCEPT   # DHCP lease renewals
iptables -A INPUT -p icmp -j ACCEPT
iptables -A INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT
IFS=, read -ra cidrs <<< "$ADMIN_CIDRS"
for c in "${cidrs[@]}"; do iptables -A INPUT -p tcp --dport 22 -s "$c" -j ACCEPT; done
iptables -P INPUT DROP

ip6tables -P INPUT ACCEPT
ip6tables -F INPUT
ip6tables -A INPUT -i lo -j ACCEPT
ip6tables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
ip6tables -A INPUT -p ipv6-icmp -j ACCEPT
ip6tables -A INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT
ip6tables -P INPUT DROP
netfilter-persistent save

# --- Nginx: shared snippets + catch-all default; sites are added by add_site.sh ---
mkdir -p /var/www/letsencrypt /etc/nginx/upstream-ca
install -m 0644 nginx/snippets/*.conf /etc/nginx/snippets/
install -m 0644 nginx/conf.d/00-default.conf /etc/nginx/conf.d/
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

# Reload Nginx whenever certbot's timer renews a certificate.
install -d /etc/letsencrypt/renewal-hooks/deploy
printf '#!/bin/sh\nsystemctl reload nginx\n' > /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh
chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh

systemctl enable --now fail2ban unattended-upgrades
iptables -S INPUT
echo "Proxy base setup done. Next: ./add_site.sh nginx/conf.d/<site>.conf <acme-email>"
