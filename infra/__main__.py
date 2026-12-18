"""
Pulumi program for the Arbutus project behind the shared reverse-proxy; see DEPLOYMENT.md.

The VMs (reverse-proxy, FiveX, DietNet) and their network already exist and are only
looked up. This program owns what is around them:
  - the security groups and their rules (security_groups.py), adopted via `importIds`;
  - which groups each VM port is in (`enforce=True`, so never `default`);
  - DietNet's data volume and its attachment (storage.py), adopted and protected;
  - DietNet's bootstrap script (secret output `dietnet_bootstrap`).

Auth: an Application Credential in clouds.yaml (OS_CLIENT_CONFIG_FILE, OS_CLOUD) --
never a personal password, never committed.
"""
import pulumi
import pulumi_openstack as openstack

from compute import attach_security_groups, render_dietnet_bootstrap
from security_groups import create_security_groups
from storage import data_volume

config = pulumi.Config()
proxy_ip = config.require("proxyIp")
services = config.require_object("services")  # {name: {ip, port, label, ruleDescription}}; needs "dietnet"

network_id = openstack.networking.get_network(name=config.require("networkName")).id
sg = create_security_groups(config, proxy_ip, services)

assignments = {proxy_ip: [sg["web-public"], sg["admin-ssh-public"]]}
for name, s in services.items():
    assignments[s["ip"]] = [sg[f"app-{name}"], sg["admin-ssh-private"]]
ports = attach_security_groups(network_id, assignments)

volume = data_volume(config, ports[services["dietnet"]["ip"]].device_id)
bootstrap = render_dietnet_bootstrap(config, proxy_ip, volume)

pulumi.export("security_group_ids", {name: g.id for name, g in sg.items()})
pulumi.export("data_volume_id", volume.id)
pulumi.export("dietnet_bootstrap", bootstrap)
pulumi.export("app_url", f"https://{config.require('dietnetDomain')}")
