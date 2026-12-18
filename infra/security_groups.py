"""
The project's security groups, one per role (DEPLOYMENT.md, "Network security"):
  - web-public:        80/443 from anywhere                 (reverse-proxy)
  - admin-ssh-public:  22 from each admin's IP              (reverse-proxy, the bastion)
  - admin-ssh-private: 22 from the reverse-proxy only       (every backend)
  - app-<service>:     the service's port, from the proxy   (that backend)
No group admits its own members, so the backends cannot reach each other.

Most of these existed before this program (created by hand); `importIds` in the stack
config maps each logical name below to the existing OpenStack ID, so the first
`pulumi up` adopts them instead of creating duplicates. An import only succeeds when
the code matches the live resource exactly -- names and descriptions included.
"""
import pulumi
import pulumi_openstack as openstack


def _opts(import_ids: dict, name: str, protect: bool = False) -> pulumi.ResourceOptions:
    return pulumi.ResourceOptions(import_=import_ids.get(name), protect=protect)


def _group(name, description, import_ids):
    # protect: deleting a group in use would cut that VM off.
    return openstack.networking.SecGroup(
        name, name=name, description=description, opts=_opts(import_ids, name, protect=True)
    )


def _tcp_in(name, sg, port, cidr, description, import_ids):
    return openstack.networking.SecGroupRule(
        name,
        security_group_id=sg.id,
        direction="ingress",
        ethertype="IPv4",
        protocol="tcp",
        port_range_min=port,
        port_range_max=port,
        remote_ip_prefix=cidr,
        description=description,
        opts=_opts(import_ids, name),
    )


def create_security_groups(config: pulumi.Config, proxy_ip: str, services: dict) -> dict:
    """Returns {group name: SecGroup}."""
    ids = config.get_object("importIds") or {}
    admins = config.require_object("adminSshCidrs")  # [{cidr, description}]
    if not admins or any(a["cidr"] in ("0.0.0.0/0", "::/0") for a in admins):
        raise ValueError("adminSshCidrs must list admin IPs, never 0.0.0.0/0")
    proxy = f"{proxy_ip}/32"

    web = _group("web-public", "Public HTTP and HTTPS access to Nginx reverse proxy", ids)
    _tcp_in("web-public-80", web, 80, "0.0.0.0/0", "", ids)
    _tcp_in("web-public-443", web, 443, "0.0.0.0/0", "", ids)

    ssh_public = _group("admin-ssh-public", "Public SSH access for authorized MHI-OMICS administrators", ids)
    for a in admins:
        _tcp_in(f"admin-ssh-public-{a['cidr']}", ssh_public, 22, a["cidr"], a.get("description", ""), ids)

    ssh_private = _group("admin-ssh-private", "SSH access to backend VMs through the reverse proxy", ids)
    _tcp_in("admin-ssh-private-22", ssh_private, 22, proxy, "SSH through the reverse proxy", ids)

    groups = {"web-public": web, "admin-ssh-public": ssh_public, "admin-ssh-private": ssh_private}
    for svc, s in services.items():
        g = _group(f"app-{svc}", f"{s['label']} application access from reverse proxy", ids)
        _tcp_in(f"app-{svc}-{s['port']}", g, int(s["port"]), proxy, s["ruleDescription"], ids)
        groups[f"app-{svc}"] = g
    return groups
