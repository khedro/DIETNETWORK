"""
DietNet uses the infra team's security groups; this program creates none.
  - admin-ssh-private: SSH administration (from the reverse-proxy / bastion).
  - app-dietnet: application traffic from the reverse-proxy (Caddy, port 8443).

The names come from config (`dietnetSecurityGroups`) and are looked up, so a missing
group fails `pulumi preview` instead of being created with guessed rules. compute.py
makes them the DietNet port's only groups (`enforce=True`), which also takes it out of
OpenStack's `default` group -- `default` admits all traffic between its members.

The reverse-proxy, FiveX and Metabolomics VMs and their groups are not touched.
"""
import pulumi
import pulumi_openstack as openstack


def lookup_dietnet_security_groups(config: pulumi.Config) -> list:
    names = config.get_object("dietnetSecurityGroups") or ["admin-ssh-private", "app-dietnet"]
    return [openstack.networking.get_sec_group(name=n).id for n in names]
