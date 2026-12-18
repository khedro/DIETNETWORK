#!/bin/bash
# Host firewall for a backend VM (DietNet, FiveX, Metabolomics), defence in depth behind
# its security group: only the reverse-proxy may connect in, and this VM may not open
# connections to any other VM on the private network. Internet egress stays open.
#   sudo ./backend_firewall.sh <proxy-ip> <subnet-cidr> <app-port> [<app-port>...]
#   sudo ./backend_firewall.sh 192.168.52.179 192.168.52.0/24 8443
# Re-runnable. Run it after Docker is installed, on Docker hosts.
set -euo pipefail
PROXY="${1:?usage: backend_firewall.sh <proxy-ip> <subnet-cidr> <app-port>...}"
SUBNET="${2:?usage: backend_firewall.sh <proxy-ip> <subnet-cidr> <app-port>...}"
shift 2
PORTS=("${@:?give at least one app port}")
EXT_IF=$(ip route show default | awk '{print $5; exit}')

if ! command -v netfilter-persistent >/dev/null; then
  echo iptables-persistent iptables-persistent/autosave_v4 boolean false | debconf-set-selections
  echo iptables-persistent iptables-persistent/autosave_v6 boolean false | debconf-set-selections
  DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent unattended-upgrades
fi

# --- In: SSH and the app ports, from the proxy only ---
iptables -P INPUT ACCEPT   # never drop the live SSH session mid-flush
iptables -F INPUT
iptables -A INPUT -i lo -j ACCEPT
iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A INPUT -m conntrack --ctstate INVALID -j DROP
iptables -A INPUT -p udp --sport 67 --dport 68 -j ACCEPT   # DHCP lease renewals
iptables -A INPUT -p tcp --dport 22 -s "$PROXY" -j ACCEPT
for p in "${PORTS[@]}"; do iptables -A INPUT -p tcp --dport "$p" -s "$PROXY" -j ACCEPT; done
iptables -A INPUT -p icmp -s "$PROXY" -j ACCEPT
iptables -P INPUT DROP

# --- Out: nothing new to other VMs on the subnet, except the proxy, DNS and DHCP ---
iptables -F OUTPUT
iptables -A OUTPUT -o lo -j ACCEPT
iptables -A OUTPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A OUTPUT -d "$PROXY" -j ACCEPT
iptables -A OUTPUT -d "$SUBNET" -p udp --dport 53 -j ACCEPT
iptables -A OUTPUT -d "$SUBNET" -p tcp --dport 53 -j ACCEPT
iptables -A OUTPUT -p udp --sport 68 --dport 67 -j ACCEPT
iptables -A OUTPUT -d "$SUBNET" -m conntrack --ctstate NEW -j REJECT

ip6tables -P INPUT ACCEPT
ip6tables -F INPUT
ip6tables -A INPUT -i lo -j ACCEPT
ip6tables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
ip6tables -A INPUT -p ipv6-icmp -j ACCEPT
ip6tables -P INPUT DROP

# --- Docker: published ports and container traffic go through FORWARD, not INPUT/OUTPUT,
# so ufw-style INPUT rules don't cover them. DOCKER-USER is the chain Docker leaves to us.
if iptables -nL DOCKER-USER >/dev/null 2>&1; then
  iptables -F DOCKER-USER
  # In: new connections from outside reach containers only from the proxy.
  iptables -A DOCKER-USER -i "$EXT_IF" -m conntrack --ctstate NEW ! -s "$PROXY" -j DROP
  # Out: containers may not open connections to other VMs on the subnet.
  iptables -A DOCKER-USER -d "$PROXY" -j RETURN
  iptables -A DOCKER-USER -d "$SUBNET" -m conntrack --ctstate NEW -j REJECT
  iptables -A DOCKER-USER -j RETURN
fi
netfilter-persistent save

# Self-check: the rules that matter are in place.
iptables -C INPUT -p tcp --dport 22 -s "$PROXY" -j ACCEPT
iptables -C OUTPUT -d "$SUBNET" -m conntrack --ctstate NEW -j REJECT
[ "$(iptables -S INPUT | head -1)" = "-P INPUT DROP" ]
if iptables -nL DOCKER-USER >/dev/null 2>&1; then
  iptables -C DOCKER-USER -i "$EXT_IF" -m conntrack --ctstate NEW ! -s "$PROXY" -j DROP
fi
iptables -S
echo "backend firewall OK: only $PROXY may connect in; no new connections to $SUBNET"
