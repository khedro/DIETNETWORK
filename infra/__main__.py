"""
Pulumi program for DietNet on Arbutus, behind the shared reverse-proxy; see DEPLOYMENT.md.

The VMs and their network already exist and belong to the infra team's setup. This
program touches only the DietNet VM: it puts its port in the infra team's security
groups (`admin-ssh-private`, `app-dietnet`), creates and attaches the encrypted data
volume, and renders DietNet's bootstrap script (secret output `dietnet_bootstrap`).

Auth: an Application Credential in clouds.yaml, referenced through `openstack:cloud`
(see infra/clouds.yaml.example) -- never a personal password, never committed.
"""
import pulumi

from compute import attach_data_volume, attach_security_groups, render_dietnet_bootstrap
from network import get_or_create_network
from security_groups import lookup_dietnet_security_groups
from storage import create_data_volume

config = pulumi.Config()
proxy_ip = config.require("proxyIp")
dietnet_ip = config.require("dietnetIp")

network_id, _subnet_id, _external_network_id, _router_iface = get_or_create_network(config)
dietnet_port = attach_security_groups(network_id, dietnet_ip, lookup_dietnet_security_groups(config))

data_volume = create_data_volume(config)
attach_data_volume(dietnet_port.device_id, data_volume)

bootstrap = render_dietnet_bootstrap(config, proxy_ip, data_volume)
pulumi.export("data_volume_id", data_volume.id)
pulumi.export("dietnet_bootstrap", bootstrap)
pulumi.export("app_url", f"https://{config.require('dietnetDomain')}")
