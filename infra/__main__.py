"""
Pulumi program for the Arbutus deploy behind the shared reverse-proxy; see DEPLOYMENT.md.

The four VMs (reverse-proxy, DietNet, FiveX, Metabolomics) and their network already
exist. This program only manages what is around them: one security group per role,
which groups each VM port is in, and DietNet's encrypted data volume. It also renders
DietNet's bootstrap script (secret output `dietnet_bootstrap`).

Auth: an Application Credential in clouds.yaml, referenced through `openstack:cloud`
(see infra/clouds.yaml.example) -- never a personal password, never committed.
"""
import pulumi

from compute import attach_data_volume, attach_security_groups, render_dietnet_bootstrap
from network import get_or_create_network
from security_groups import create_security_groups
from storage import create_data_volume

config = pulumi.Config()
proxy_ip = config.require("proxyIp")
services = config.require_object("services")  # {name: {ip, port}}; must include "dietnet"

network_id, _subnet_id, _external_network_id, _router_iface = get_or_create_network(config)
proxy_sg, service_sgs = create_security_groups(config, services)
ports = attach_security_groups(network_id, proxy_ip, proxy_sg, services, service_sgs)

data_volume = create_data_volume(config)
attach_data_volume(ports["dietnet"].device_id, data_volume)

pulumi.export("proxy_sg_id", proxy_sg.id)
pulumi.export("service_sg_ids", {name: sg.id for name, sg in service_sgs.items()})
pulumi.export("data_volume_id", data_volume.id)
bootstrap = render_dietnet_bootstrap(config, proxy_ip, data_volume)
pulumi.export("dietnet_bootstrap", bootstrap)
pulumi.export("app_url", f"https://{config.require('dietnetDomain')}")
